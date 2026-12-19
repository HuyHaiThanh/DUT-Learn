"""PreToolUse hook: refuse a git commit that would publish private material.

The repository is public. Before Claude runs `git commit`, this checks what the
commit would contain and denies the call when it finds:
  - paths that must never be committed (private/, data/, .env, local settings,
    model weights);
  - added lines that look like credentials;
  - terms listed one per line in private/tools/commit_forbidden_terms.txt
    (kept out of Git so the list itself is not published).

It also denies `git add -f/--force` on ignored private paths.

Run with `--git-hook` from .git/hooks/pre-commit (see scripts/install-git-hooks.ps1)
to apply the same checks to commits made outside Claude: it prints the reason
and exits 1.
Fails open (allows) if git or the hook input is unreadable, so it never blocks
unrelated work.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_PATH = re.compile(
    r"^(private/|data/|REVIEW/|\.codex-build/)"
    r"|(^|/)\.env(\.(?!example$)[^/]+)?$"
    r"|(^|/)CLAUDE\.local\.md$"
    r"|(^|/)settings\.local\.json$"
    r"|\.(gguf|safetensors|onnx|pt|pth|ckpt)$",
)

SECRET = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{20,}"
    r"|sk-[A-Za-z0-9]{32,}"
    r"|gh[pousr]_[A-Za-z0-9]{30,}"
    r"|ATTA[0-9a-fA-F]{60,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----",
)
# Generic "key = '...'" assignments: checked only outside test code, and not for
# obvious placeholder values, so fake credentials in tests do not block commits.
ASSIGNED_SECRET = re.compile(
    r"(?i)(trello_(api_key|token)|api[_-]?key|secret|password|token)\s*[:=]\s*['\"]([^'\"\s$]{12,})['\"]"
)
PLACEHOLDER = re.compile(
    r"(?i)test|e2e|example|fake|dummy|sample|changeme|password|placeholder|local|dev"
)
TEST_PATH = re.compile(r"(^|/)(tests?|e2e|fixtures|evals)/|\.test\.[jt]sx?$|(^|/)test_[^/]*\.py$")

GIT_COMMIT = re.compile(r"\bgit\b[^|;&]*\bcommit\b")
GIT_ADD_FORCE = re.compile(r"\bgit\b[^|;&]*\badd\b[^|;&]*(\s-f\b|\s--force\b)")


def git(root: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=20,
    )
    return out.stdout


GIT_HOOK_MODE = "--git-hook" in sys.argv


def deny(reason: str) -> None:
    if GIT_HOOK_MODE:
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
        print("pre-commit (guard_commit.py): " + reason, file=sys.stderr)
        sys.exit(1)
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    sys.exit(0)


def forbidden_terms(root: Path) -> list[str]:
    # A linked worktree has no private/; read the list from the main checkout.
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    candidates = [root, Path(common).parent] if common else [root]
    rel = Path("private") / "tools" / "commit_forbidden_terms.txt"
    f = next((c / rel for c in candidates if (c / rel).is_file()), None)
    if f is None:
        return []
    lines = f.read_text(encoding="utf-8").splitlines()
    return [t.strip().lower() for t in lines if t.strip() and not t.startswith("#")]


def main() -> None:
    if GIT_HOOK_MODE:
        data: dict[str, object] = {"cwd": ".", "tool_input": {"command": "git commit"}}
    else:
        try:
            data = json.load(sys.stdin)
        except Exception:
            return
    tool_input = data.get("tool_input")
    command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
    root = Path(str(data.get("cwd") or "."))
    try:
        root = Path(git(root, "rev-parse", "--show-toplevel").strip() or root)
    except Exception:
        return

    if GIT_ADD_FORCE.search(command) and re.search(r"private/|data/|\.env\b|REVIEW", command):
        deny("Không được `git add -f` tài liệu riêng (private/, data/, .env, REVIEW/): "
             "repo là công khai.")

    if not GIT_COMMIT.search(command):
        return

    commit_all = re.search(r"\scommit\b[^|;&]*\s(-a\b|--all\b|-[a-zA-Z]*a[a-zA-Z]*\b)", command)
    diff_args = ["diff", "HEAD"] if commit_all else ["diff", "--cached"]
    try:
        names = git(root, *diff_args, "--name-only", "--diff-filter=ACMR").splitlines()
        patch = git(root, *diff_args, "--diff-filter=ACMR", "-U0", "--no-color")
    except Exception:
        return

    bad_paths = [n for n in names if FORBIDDEN_PATH.search(n.replace("\\", "/"))]
    if bad_paths:
        deny("Commit chứa đường dẫn không được công khai: " + ", ".join(bad_paths[:10])
             + ". Bỏ khỏi stage (`git restore --staged <file>`).")

    added: list[str] = []
    secrets: list[str] = []
    current = ""
    for ln in patch.splitlines():
        if ln.startswith("+++ "):
            current = ln[6:] if ln.startswith("+++ b/") else ""
            continue
        if not ln.startswith("+"):
            continue
        line = ln[1:]
        added.append(line)
        if SECRET.search(line):
            secrets.append(line.strip()[:60])
        elif not TEST_PATH.search(current):
            m = ASSIGNED_SECRET.search(line)
            if m and not PLACEHOLDER.search(m.group(3)):
                secrets.append(line.strip()[:60])
    if secrets:
        deny("Commit có dòng giống khóa bí mật (ví dụ: `" + secrets[0] + "…`). "
             "Chuyển giá trị vào .env; nếu là dữ liệu giả trong test "
             "thì đổi để không khớp mẫu khóa.")

    terms = forbidden_terms(root)
    if terms:
        text = "\n".join(added).lower() + "\n" + "\n".join(names).lower()
        hits = sorted({t for t in terms if t in text})
        if hits:
            deny(f"Commit nhắc {len(hits)} từ trong danh sách cấm công khai "
                 "(private/tools/commit_forbidden_terms.txt). Sửa nội dung trước khi commit.")


if __name__ == "__main__":
    main()
