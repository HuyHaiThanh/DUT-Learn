# Assemble the Hugging Face Space folder for the hosted demo.
# Usage (repo root): ./deploy/hf-space/build_space.ps1 [-Out D:\Documents\DUT_LEARN\dutlearn-space]
# Copies only what the image needs. Never copies .env, private/, evals data or student data.
param(
    [string]$Out = 'D:\Documents\DUT_LEARN\dutlearn-space',
    [string[]]$Classes = @()
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath "$PSScriptRoot\..\..").Path.TrimEnd('\')
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$Out = [IO.Path]::GetFullPath($Out)
# Reject links on every existing ancestor before resolving or deleting.
$ancestor = $Out
while ($ancestor) {
    if ((Test-Path -LiteralPath $ancestor) -and
        ((Get-Item -LiteralPath $ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Từ chối: đường dẫn đích chứa liên kết hoặc junction.'
    }
    $ancestor = Split-Path -Path $ancestor -Parent
}
if (Test-Path -LiteralPath $Out) { $Out = (Resolve-Path -LiteralPath $Out).Path }
$target = $Out.TrimEnd('\')
$homePath = [IO.Path]::GetFullPath($HOME).TrimEnd('\')
if ($target -eq [IO.Path]::GetPathRoot($Out).TrimEnd('\') -or $target -eq $homePath -or
    $target -eq $repo -or $target.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase) -or
    $repo.StartsWith($target + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Từ chối: đích phải ngoài repo, không phải gốc ổ hoặc thư mục người dùng.'
}
$marker = Join-Path $Out '.dutlearn-space'
$markerValue = 'DUTLearn Space build output v1'

if (Test-Path -LiteralPath $Out) {
    if (-not (Test-Path -LiteralPath $Out -PathType Container)) { throw 'Đích không phải thư mục.' }
    $children = @(Get-ChildItem -LiteralPath $Out -Force)
    if ($children.Count -gt 0 -and
        (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or
         (Get-Content -LiteralPath $marker -Raw -Encoding UTF8).Trim() -ne $markerValue)) {
        throw 'Từ chối: thư mục không rỗng thiếu dấu .dutlearn-space hợp lệ.'
    }
    # Check all descendants before any recursive deletion.
    if (@(Get-ChildItem -LiteralPath $Out -Recurse -Force |
        Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count) {
        throw 'Từ chối: thư mục đích chứa liên kết.'
    }
    # Keep the Space's own .git so the folder can be pushed again.
    foreach ($child in $children) {
        if ($child.Name -eq '.git') { continue }
        $childPath = [IO.Path]::GetFullPath($child.FullName)
        if ((Split-Path $childPath -Parent) -ne $Out.TrimEnd('\')) { throw 'Đích xóa không hợp lệ.' }
        Remove-Item -LiteralPath $childPath -Recurse -Force
    }
} else {
    New-Item -ItemType Directory -Path $Out | Out-Null
}
Set-Content -LiteralPath $marker -Value $markerValue -Encoding UTF8

function Copy-Tree($from, $to, [string[]]$excludeDirs, [string[]]$excludeFiles) {
    $args = @($from, $to, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP')
    if ($excludeDirs) { $args += '/XD'; $args += $excludeDirs }
    if ($excludeFiles) { $args += '/XF'; $args += $excludeFiles }
    & robocopy @args | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Sao chép thất bại: $from" }
}

Copy-Tree "$repo\services\api" "$Out\services\api" @('.venv', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'tests', '.codex-build') @('.env', '.env.*')
Copy-Tree "$repo\apps\web" "$Out\apps\web" @('node_modules', 'dist', '.codex-build', 'e2e', 'playwright-report', 'test-results', 'coverage', '__pycache__') @('.env', '.env.*', '*.test.ts', '*.test.tsx', 'playwright.config.ts')
Copy-Tree "$repo\deploy\hf-space" "$Out\deploy\hf-space" @('__pycache__') @('test_*.ps1', 'test_*.py')
Push-Location "$repo\services\api"
try {
    $exportArgs = @('run', 'python', "$PSScriptRoot\export_materials.py", '--out', "$Out\data")
    if ($Classes.Count) { $exportArgs += '--classes'; $exportArgs += $Classes }
    & uv @exportArgs
    if ($LASTEXITCODE -ne 0) { throw 'Xuất học liệu được phép thất bại.' }
} finally { Pop-Location }
Copy-Item "$repo\deploy\hf-space\Dockerfile" "$Out\Dockerfile"
Copy-Item "$repo\deploy\hf-space\README.md" "$Out\README.md"
Set-Content -Path "$Out\.gitattributes" -Value '*.pdf filter=lfs diff=lfs merge=lfs -text' -Encoding ascii

# Guard: nothing secret or private may be in the Space folder.
$bad = Get-ChildItem $Out -Recurse -Force -File | Where-Object {
    $_.FullName -notmatch '\\\.git\\' -and ($_.Name -like '.env*' -or $_.FullName -match '\\private\\|\\evals\\')
}
if ($bad) { throw "Từ chối: có tệp nhạy cảm trong thư mục Space: $($bad.FullName -join ', ')" }
$size = (Get-ChildItem $Out -Recurse -File | Where-Object { $_.FullName -notmatch '\\\.git\\' } | Measure-Object Length -Sum).Sum
Write-Host ("Thư mục Space đã sẵn sàng: {0} ({1:N1} MB)" -f $Out, ($size / 1MB))
exit 0
