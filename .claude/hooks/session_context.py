"""SessionStart hook (matcher "compact"): restore working context after compaction.

Prints the current branch, recent commits, uncommitted files and the rules that
must survive a long session. Claude Code adds this output to the context.
"""

from __future__ import annotations

import os
import subprocess
import sys


def git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=10, cwd=os.environ.get("CLAUDE_PROJECT_DIR") or ".",
        ).stdout.rstrip()  # keep the leading column of `git status --short`
    except Exception:
        return ""


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    status = git("status", "--short")
    lines = [
        "Ngữ cảnh sau khi nén (hook session_context.py):",
        f"- Nhánh: {git('branch', '--show-current') or '?'}",
        "- 5 commit gần nhất:",
        *("  " + c for c in git("log", "--oneline", "-5").splitlines()),
        "- Chưa commit: " + (", ".join(s[3:] for s in status.splitlines()[:15]) or "không có"),
        "- Nhắc lại: quyền kiểm ở máy chủ theo docs/engineering/CONTRACT_V0.md (I1-I7); "
        "thay đổi chạm quyền/truy xuất cần test quyền; không báo xong khi chưa chạy kiểm tra thật; "
        "không commit private/, data/, .env; không push khi người thực hiện chưa yêu cầu.",
    ]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
