[CmdletBinding()]
param(
    [ValidateSet('create', 'verify')][string]$Action = 'create',
    [string]$BackupDir,
    [string]$Out = $(if ($env:DUT_BACKUP_DIR) { $env:DUT_BACKUP_DIR } else { 'D:\DUTLearn-backups' }),
    [string]$Container
)
$ErrorActionPreference = 'Stop'
if ($Out) { $Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out) }
if ($BackupDir) { $BackupDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupDir) }
$arguments = @('run', 'python', '-m', 'app.ops.backup', $Action)
if ($Action -eq 'create') { $arguments += @('--out', $Out) }
elseif ($BackupDir) { $arguments += $BackupDir }
else { throw 'Cần chỉ định -BackupDir khi kiểm tra bản sao lưu.' }
if ($Container) { $arguments += @('--container', $Container) }
Push-Location (Join-Path $PSScriptRoot '../services/api')
try { & uv @arguments; $result = $LASTEXITCODE }
finally { Pop-Location }
exit $result
