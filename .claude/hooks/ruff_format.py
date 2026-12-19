"""PostToolUse hook: after Claude edits a backend Python file, run ruff on it.

Applies `ruff format` and the safe import-order fix to files under services/api,
matching what scripts/check.ps1 enforces, so formatting never shows up as a
separate failure later. Remaining lint errors are reported back to Claude.
Never blocks: any failure to run ruff is ignored.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    file_path = (data.get("tool_input") or {}).get("file_path") or ""
    if not file_path.endswith((".py", ".pyi")):
        return
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".").resolve()
    api = root / "services" / "api"
    path = Path(file_path).resolve()
    if not path.is_file() or api not in path.parents:
        return

    env = {**os.environ}
    env.setdefault("UV_CACHE_DIR", "D:/uv-cache")  # C: is short on space

    def ruff(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["uv", "run", "--quiet", "ruff", *args, str(path)],
            cwd=api, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60,
        )

    try:
        ruff("check", "--fix", "--select", "I", "--quiet")
        ruff("format", "--quiet")
        result = ruff("check", "--quiet", "--output-format", "concise")
    except Exception:
        return
    if result.returncode != 0 and result.stdout.strip():
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "ruff check còn lỗi sau khi định dạng:\n"
                + result.stdout.strip()[:2000],
            }
        }))


if __name__ == "__main__":
    main()
