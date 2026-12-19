# Installs a git pre-commit hook that runs .claude/hooks/guard_commit.py --git-hook,
# so commits made by hand or from VS Code get the same public-repo checks as Claude's.
# Linked worktrees share this hook. Run once per clone: ./scripts/install-git-hooks.ps1
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$hooksDir = git -C $repo rev-parse --path-format=absolute --git-path hooks
$target = Join-Path $hooksDir 'pre-commit'
if ((Test-Path $target) -and -not ((Get-Content $target -Raw) -match 'guard_commit\.py')) {
    throw "A different pre-commit hook already exists at $target; merge it by hand."
}
$body = @'
#!/bin/sh
# Installed by scripts/install-git-hooks.ps1
# Use this checkout's guard; a worktree on an older branch falls back to the main checkout's.
f="$(git rev-parse --show-toplevel)/.claude/hooks/guard_commit.py"
[ -f "$f" ] || f="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/.claude/hooks/guard_commit.py"
[ -f "$f" ] || exit 0
exec python "$f" --git-hook

'@
[IO.File]::WriteAllText($target, $body, (New-Object Text.UTF8Encoding $false))
Write-Output "Installed $target"
