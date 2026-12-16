# Exercise source preflight and output guards without robocopy or DB access.
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath "$PSScriptRoot\..\..").Path
$source = Get-Content -LiteralPath "$PSScriptRoot\build_space.ps1" -Raw -Encoding UTF8
$guardSource = ($source -split '\r?\nfunction Copy-Tree', 2)[0]
$guardSource = $guardSource.Replace('$PSScriptRoot', $PSScriptRoot)
$guard = [ScriptBlock]::Create($guardSource)
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('dut-space-guard-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null

function Assert-Refused([string]$path) {
    $refused = $false
    try { & $guard -Out $path } catch { $refused = $true }
    if (-not $refused) { throw "Đường dẫn phải bị từ chối: $path" }
}

Assert-Refused $repoRoot
Assert-Refused (Join-Path $repoRoot 'data\unsafe-space')
Assert-Refused (Split-Path $repoRoot -Parent)
Assert-Refused ([IO.Path]::GetPathRoot($repoRoot))
Assert-Refused $HOME

$unmarked = Join-Path $scratch 'unmarked'
New-Item -ItemType Directory -Path $unmarked | Out-Null
Set-Content -LiteralPath (Join-Path $unmarked 'keep.txt') -Value 'keep'
Assert-Refused $unmarked
if (-not (Test-Path -LiteralPath (Join-Path $unmarked 'keep.txt'))) { throw 'Đã xóa dữ liệu không có dấu.' }

$owned = Join-Path $scratch 'owned'
& $guard -Out $owned
if (-not (Test-Path -LiteralPath (Join-Path $owned '.dutlearn-space'))) { throw 'Thiếu dấu.' }
New-Item -ItemType Directory -Path (Join-Path $owned '.git') | Out-Null
Set-Content -LiteralPath (Join-Path $owned 'old.txt') -Value 'old'
& $guard -Out $owned
if (Test-Path -LiteralPath (Join-Path $owned 'old.txt')) { throw 'Không dọn đầu ra cũ.' }
if (-not (Test-Path -LiteralPath (Join-Path $owned '.git'))) { throw 'Đã xóa .git.' }

$empty = Join-Path $scratch 'empty'
New-Item -ItemType Directory -Path $empty | Out-Null
& $guard -Out $empty
if (-not (Test-Path -LiteralPath (Join-Path $empty '.dutlearn-space'))) { throw 'Không nhận thư mục rỗng.' }
Write-Host 'Đạt: 9 ca guard thư mục Space; giữ thư mục tạm để kiểm tra.'

# Use isolated source fixtures, never add links in the real repository.
$fixture = Join-Path $scratch 'source'
foreach ($relative in @('services\api', 'apps\web', 'deploy\hf-space')) {
    New-Item -ItemType Directory -Path (Join-Path $fixture $relative) -Force | Out-Null
}
$fixtureSource = $guardSource -replace '(?m)^\$repo = .*$', ('$repo = ' + [char]39 + $fixture + [char]39)
$fixtureGuard = [ScriptBlock]::Create($fixtureSource)
$secret = Join-Path $scratch 'sensitive'
New-Item -ItemType Directory -Path $secret | Out-Null
Set-Content -LiteralPath (Join-Path $secret 'secret.txt') -Value 'fixture only'
function Assert-SourceRefused([string]$link) {
    foreach ($existing in @($false, $true)) {
        $destination = Join-Path $scratch ([Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $destination | Out-Null
        if ($existing) {
            Set-Content -LiteralPath (Join-Path $destination '.dutlearn-space') -Value 'DUTLearn Space build output v1'
            Set-Content -LiteralPath (Join-Path $destination 'keep.txt') -Value 'keep'
        }
        $before = @(Get-ChildItem -LiteralPath $destination -Force | ForEach-Object { $_.Name + ':' + (Get-Content -LiteralPath $_.FullName -Raw) })
        $failure = $null
        try { & $fixtureGuard -Out $destination } catch { $failure = $_ }
        if (-not $failure -or -not $failure.Exception.Message.Contains($link)) { throw "Phải từ chối và nêu đường dẫn: $link" }
        $after = @(Get-ChildItem -LiteralPath $destination -Force | ForEach-Object { $_.Name + ':' + (Get-Content -LiteralPath $_.FullName -Raw) })
        if (($before -join "`n") -cne ($after -join "`n")) { throw 'Đích đã thay đổi khi nguồn bị từ chối.' }
    }
}
$junction = Join-Path $fixture 'services\api\local-cache'
New-Item -ItemType Junction -Path $junction -Target $secret | Out-Null
Assert-SourceRefused $junction
# Delete only the junction itself, without traversing its target.
[IO.Directory]::Delete($junction)
Write-Host 'Đạt: junction nguồn bị từ chối; giữ nguyên đích rỗng và đích đã có dữ liệu.'
$fileLink = Join-Path $fixture 'apps\web\linked.txt'
$created = $false
try {
    New-Item -ItemType SymbolicLink -Path $fileLink -Target (Join-Path $secret 'secret.txt') -ErrorAction Stop | Out-Null
    $created = $true
} catch { Write-Host "Bỏ qua: không được phép tạo file symlink: $($_.Exception.Message)" }
if ($created) {
    Assert-SourceRefused $fileLink
    [IO.File]::Delete($fileLink)
    Write-Host 'Đạt: file symlink nguồn bị từ chối trước khi thay đổi đích.'
}
