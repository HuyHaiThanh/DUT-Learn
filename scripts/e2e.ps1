param()
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$saved = @{}
$names = @('COMPOSE_PROJECT_NAME', 'DUT_DB_PORT', 'DUT_DATABASE_URL', 'DUT_SEED_PASSWORD',
    'DUT_DATA_DIR', 'DUT_LLM_PROVIDER', 'DUT_LLM_BASE_URL', 'DUT_LLM_API_KEY', 'DUT_LLM_MODEL',
    'DUT_LLM_TIMEOUT_S', 'DUT_COOKIE_SECURE', 'HF_HOME', 'HF_HUB_OFFLINE',
    'DUT_RETRIEVER', 'DUT_MIN_SCORE_DENSE', 'DUT_MIN_SCORE_HYBRID', 'DUT_EMBED_MODEL')
foreach ($name in $names) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }

function Check-Exit([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step thất bại (exit $LASTEXITCODE)." }
}

# Validate any caller-provided URL BEFORE overriding it or touching Docker/SQL.
function Assert-E2EDatabase([string]$value) {
    if (-not $value.StartsWith('postgresql+psycopg://')) {
        throw 'Từ chối xóa schema: driver phải là postgresql+psycopg.'
    }
    $uri = [Uri]($value -replace '^postgresql\+psycopg:', 'postgresql:')
    if ($uri.Scheme -ne 'postgresql' -or $uri.Host -ne '127.0.0.1' -or
        $uri.Port -ne 5438 -or $uri.AbsolutePath -ne '/dutlearn' -or $uri.Query -or $uri.Fragment) {
        throw 'Từ chối xóa schema: DB phải là 127.0.0.1:5438/dutlearn, không có query/fragment.'
    }
}

if ($env:DUT_DATABASE_URL) { Assert-E2EDatabase $env:DUT_DATABASE_URL }
$database = 'postgresql+psycopg://dutlearn:dutlearn@127.0.0.1:5438/dutlearn'
Assert-E2EDatabase $database
$databaseStarted = $false
$failed = $false
$runStart = Get-Date
Push-Location $root
try {
    $env:COMPOSE_PROJECT_NAME = 'dut_e2e'
    $env:DUT_DB_PORT = '5438'
    $env:DUT_DATABASE_URL = $database
    $env:DUT_SEED_PASSWORD = 'e2e-only-password'
    $env:DUT_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) ('dut-e2e-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $env:DUT_DATA_DIR | Out-Null
    $env:DUT_LLM_PROVIDER = 'openai'
    $env:DUT_LLM_BASE_URL = 'http://127.0.0.1:11500/v1'
    $env:DUT_LLM_API_KEY = 'e2e'
    $env:DUT_LLM_MODEL = 'e2e-fake'
    $env:DUT_LLM_TIMEOUT_S = '5'
    $env:DUT_COOKIE_SECURE = 'false'
    $env:HF_HOME = 'D:/hf-cache'
    $env:HF_HUB_OFFLINE = '1'
    $env:DUT_EMBED_MODEL = 'intfloat/multilingual-e5-small'
    $env:DUT_RETRIEVER = 'dense'

    # Refuse occupied ports, including an unrelated Postgres on 5438.
    foreach ($port in @(5438, 8100, 11500, 5180)) {
        $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
        if ($listeners.Count -gt 0) { throw "Cổng $port đang được dùng. Dừng dịch vụ cũ trước khi chạy E2E." }
    }
    $databaseStarted = $true
    docker compose -f infra/docker-compose.yml up -d --wait db
    Check-Exit 'Docker DB E2E'
    # A fresh volume can report healthy during initdb's temporary server, which
    # then restarts. Require three consecutive successful queries over TCP.
    $ready = 0
    for ($i = 0; $i -lt 60 -and $ready -lt 3; $i++) {
        cmd /c 'docker compose -f infra/docker-compose.yml exec -T db psql -h 127.0.0.1 -U dutlearn -d dutlearn -tAc "SELECT 1" >NUL 2>&1'
        if ($LASTEXITCODE -eq 0) { $ready++ } else { $ready = 0 }
        Start-Sleep -Milliseconds 500
    }
    if ($ready -lt 3) { throw 'DB E2E chưa sẵn sàng sau 30 giây.' }
    Push-Location services/api
    try {
        uv sync --frozen
        Check-Exit 'uv sync'
        # Second guard lives in the SQL reset process itself.
        uv run python ../../apps/web/e2e/reset_db.py
        Check-Exit 'Reset schema E2E'
        uv run alembic upgrade head
        Check-Exit 'Migration'
        uv run python -m app.seed
        Check-Exit 'Seed'
        uv run python ../../apps/web/e2e/calibrate.py
        Check-Exit 'Đo cosine E5'
        $calibration = Get-Content -Raw -Encoding utf8 ../../apps/web/test-results/calibration.json | ConvertFrom-Json
        $env:DUT_MIN_SCORE_DENSE = [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0}', $calibration.threshold)
        $env:DUT_MIN_SCORE_HYBRID = $env:DUT_MIN_SCORE_DENSE
        Write-Host "Cosine câu đúng=$($calibration.answer); ngoài học liệu=$($calibration.outside); ngưỡng=$env:DUT_MIN_SCORE_DENSE"
    } finally { Pop-Location }
    Push-Location apps/web
    try {
        npm ci
        Check-Exit 'npm ci'
        npm run e2e
        Check-Exit 'Playwright'
    } finally { Pop-Location }
} catch {
    $failed = $true
    throw
} finally {
    # Playwright owns and stops its three webServer process trees. Keep evidence
    # and the temporary material directory for investigation; never delete dev data.
    if ($failed) {
        # Playwright empties test-results/browser and the API truncates api.log
        # on the next run, so copy this run's evidence where neither touches it.
        $web = Join-Path $root 'apps/web'
        $evidence = Join-Path $web ('test-results/runs/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        # Copy only files written by this run: a run that fails early (busy port,
        # Docker) must not present the previous run's artifacts as its evidence.
        $copied = 0
        foreach ($item in @('test-results/api.log', 'test-results/browser', 'playwright-report')) {
            $source = Join-Path $web $item
            if (-not (Test-Path $source)) { continue }
            $fresh = @(Get-ChildItem -Path $source -Recurse -File | Where-Object { $_.LastWriteTime -ge $runStart })
            if ($fresh.Count -eq 0) { continue }
            New-Item -ItemType Directory -Force -Path $evidence | Out-Null
            Copy-Item -Recurse -Force -Path $source -Destination $evidence
            $copied++
        }
        if ($copied -gt 0) {
            Write-Host "Bằng chứng lượt lỗi: $evidence (api.log, trace trong browser/, playwright-report/)."
            Write-Host "Xem trace: cd apps/web; npx playwright show-trace <đường dẫn trace.zip>. Đối chiếu header X-Request-ID trong trace với api.log."
        } else {
            Write-Host 'Lượt lỗi trước khi API/Playwright chạy: không có log hay trace mới để lưu.'
        }
        Write-Host "Thư mục học liệu tạm: $env:DUT_DATA_DIR"
    }
    if ($databaseStarted) {
        # Docker Desktop sometimes stops answering here; bound the wait instead of
        # hanging the whole run after the tests have already reported.
        $stop = Start-Process -FilePath 'docker' -NoNewWindow -PassThru -WorkingDirectory $root `
            -ArgumentList @('compose', '-f', 'infra/docker-compose.yml', 'stop', 'db')
        if (-not $stop.WaitForExit(90000)) {
            Write-Warning ('Docker không phản hồi lệnh dừng DB E2E sau 90 giây; kết quả test ở trên vẫn đúng. ' +
                'Khởi động lại Docker Desktop rồi chạy: docker compose -p dut_e2e -f infra/docker-compose.yml stop db')
        }
    }
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
    Pop-Location
}
