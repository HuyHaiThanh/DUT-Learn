"""Check the human-verified test sets and record their SHA-256 before the first test run.

The test questions stay in the git-ignored data/evals/test/; only their hashes and counts are
written to evals/test_lock.json, so the public repository never holds test content.

    cd services/api
    uv run python ../../evals/lock_test_set.py                # check only
    uv run python ../../evals/lock_test_set.py --write        # check, then record the lock
"""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_DIR = ROOT / "data/evals/test"
LOCK = ROOT / "evals/test_lock.json"
# Dev and test questions that share this share of word trigrams are near duplicates.
NEAR_DUPLICATE = 0.6


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_pages(manifest: Path, split: str) -> tuple[set[int], set[str]]:
    entries = json.loads(manifest.read_text(encoding="utf-8"))[split]
    pages = {p for e in entries for p in range(e["pdf_pages"][0], e["pdf_pages"][1] + 1)}
    return pages, {e["chapter"] for e in entries}


def trigrams(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())
    return {tuple(words[i : i + 3]) for i in range(len(words) - 2)}


def check_questions(data: dict, dev: dict, test_pages: set[int]) -> list[str]:
    problems = []
    items = data.get("e_r", []) + data.get("unanswerable", [])
    ids = [item.get("id") for item in items]
    for name, count in Counter(ids).items():
        if count > 1:
            problems.append(f"{name}: id trùng")
    if not data.get("e_r"):
        problems.append("Không có câu E-R nào")
    for item in data.get("e_r", []):
        pages = item.get("accepted_pages") or []
        if not pages:
            problems.append(f"{item.get('id')}: thiếu accepted_pages")
        outside = [p for p in pages if p not in test_pages]
        if outside:
            problems.append(f"{item.get('id')}: trang {outside} không thuộc chương test")
    dev_questions = [q["question"] for q in dev.get("e_r", []) + dev.get("unanswerable", [])]
    dev_grams = [trigrams(q) for q in dev_questions]
    for item in items:
        if item.get("verified") is not True:
            problems.append(f"{item.get('id')}: chưa verified")
        if item.get("author") not in {"human", "llm-assisted"}:
            problems.append(f"{item.get('id')}: author phải là human hoặc llm-assisted")
        grams = trigrams(item.get("question", ""))
        for question, other in zip(dev_questions, dev_grams, strict=True):
            if grams and len(grams & other) / len(grams) >= NEAR_DUPLICATE:
                problems.append(f'{item.get("id")}: gần trùng câu dev "{question}"')
    return problems


def check_hints(data: dict, test_chapters: set[str]) -> list[str]:
    problems = []
    cases = data.get("cases", [])
    if data.get("verified") is not True:
        problems.append("Bộ gợi ý: chưa verified")
    if len(cases) != 10 or Counter(len(c.get("requests", [])) for c in cases) != {1: 5, 3: 5}:
        problems.append("Bộ gợi ý: cần đúng 5 yêu cầu đơn và 5 chuỗi 3 lượt")
    if len({c.get("id") for c in cases}) != len(cases):
        problems.append("Bộ gợi ý: id trùng")
    for case in cases:
        if case.get("chapter") not in test_chapters:
            problems.append(f"{case.get('id')}: chương không thuộc tập test")
        if not case.get("solution_signal"):
            problems.append(f"{case.get('id')}: thiếu solution_signal")
    return problems


def check_eg(data: dict, test_pages: set[int]) -> list[str]:
    problems = []
    items = data.get("e_g", [])
    if not items:
        problems.append("Bộ E-G: trống")
    if len({item.get("id") for item in items}) != len(items):
        problems.append("Bộ E-G: id trùng")
    for item in items:
        name = f"E-G {item.get('id')}"
        if item.get("verified") is not True:
            problems.append(f"{name}: chưa verified")
        pages, points = item.get("accepted_pages") or [], item.get("key_points") or []
        if item.get("answerable") is True:
            if not pages or not points:
                problems.append(f"{name}: câu trả lời được cần accepted_pages và key_points")
            if any(p not in test_pages for p in pages):
                problems.append(f"{name}: trang không thuộc chương test")
        elif item.get("answerable") is False:
            if pages or points:
                problems.append(f"{name}: câu không trả lời được không có trang/key_points")
        else:
            problems.append(f"{name}: thiếu answerable")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, default=TEST_DIR / "test_v1.json")
    parser.add_argument("--hints", type=Path, default=TEST_DIR / "hint_test_v1.json")
    parser.add_argument("--eg", type=Path, default=TEST_DIR / "eg_test_v1.json")
    parser.add_argument("--dev", type=Path, default=ROOT / "data/evals/dev/dev_v0.json")
    parser.add_argument("--manifest", type=Path, default=ROOT / "evals/manifest.json")
    parser.add_argument("--lock", type=Path, default=LOCK)
    parser.add_argument("--write", action="store_true", help="Record the lock after the checks")
    args = parser.parse_args(argv)
    if args.write and args.lock.exists():
        print(f"{args.lock} đã tồn tại: tập test đã khóa, không ghi đè.", file=sys.stderr)
        return 1
    test_pages, test_chapters = split_pages(args.manifest, "test")
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    hints = json.loads(args.hints.read_text(encoding="utf-8"))
    eg = json.loads(args.eg.read_text(encoding="utf-8"))
    dev = json.loads(args.dev.read_text(encoding="utf-8"))
    problems = (
        check_questions(questions, dev, test_pages)
        + check_hints(hints, test_chapters)
        + check_eg(eg, test_pages)
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"{len(problems)} vấn đề, chưa khóa.", file=sys.stderr)
        return 1
    record = {
        "locked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions": {
            "file": args.questions.name,
            "sha256": sha256(args.questions),
            "e_r": len(questions["e_r"]),
            "unanswerable": len(questions.get("unanswerable", [])),
            "author": dict(Counter(q["author"] for q in questions["e_r"])),
        },
        "eg": {
            "file": args.eg.name,
            "sha256": sha256(args.eg),
            "answerable": sum(item["answerable"] for item in eg["e_g"]),
            "unanswerable": sum(not item["answerable"] for item in eg["e_g"]),
        },
        "hints": {
            "file": args.hints.name,
            "sha256": sha256(args.hints),
            "cases": len(hints["cases"]),
        },
    }
    print(json.dumps(record, ensure_ascii=False, indent=2))
    if args.write:
        args.lock.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf-8")
        print(f"Đã ghi {args.lock}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
