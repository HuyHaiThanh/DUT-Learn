# Exercise only the output guard, never robocopy, DB access or a real build.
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
