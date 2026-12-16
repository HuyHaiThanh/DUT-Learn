[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$BackupDir,
    [Parameter(Mandatory)][string]$DatabaseUrl,
    [Parameter(Mandatory)][string]$DataDir,
    [string]$Container,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
if ($BackupDir) { $BackupDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupDir) }
if ($DataDir) { $DataDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($DataDir) }
$arguments = @('run', 'python', '-m', 'app.ops.backup', 'restore', $BackupDir,
    '--database-url', $DatabaseUrl, '--data-dir', $DataDir)
if ($Container) { $arguments += @('--container', $Container) }
if ($Force) { $arguments += '--force' }
Push-Location (Join-Path $PSScriptRoot '../services/api')
try { & uv @arguments; $result = $LASTEXITCODE }
finally { Pop-Location }
exit $result
