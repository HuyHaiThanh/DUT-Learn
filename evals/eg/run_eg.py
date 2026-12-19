"""Run the E-G questions in answer mode against the real, authenticated HTTP API (RG3).

The retrieval configuration is chosen by the API process's environment (DUT_RETRIEVER and
the RG1/RG2 flags), so start the API once per configuration and pass the label it reports
as --config; the run stops as soon as a response names another configuration.

Dev questions are passed with --questions (git-ignored data/evals/dev/). Test questions
default to data/evals/test/eg_test_v1.json and run only when their SHA-256 matches
evals/test_lock.json (T18). Credentials come from DUT_EVAL_EMAIL / DUT_EVAL_PASSWORD and
are never written to artifacts.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[2]
TEST_QUESTIONS = ROOT / "data/evals/test/eg_test_v1.json"
LOCK = ROOT / "evals/test_lock.json"
CONFIG = re.compile(r"^[a-z0-9+_-]{1,40}$")


class ConfigMismatch(Exception):
    """The API answered with a retrieval configuration other than --config."""


def load_questions(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("e_g") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("Tệp E-G cần danh sách e_g không rỗng")
    ids = [item.get("id") for item in items]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        raise ValueError("id câu E-G phải là chuỗi không rỗng, không trùng")
    for item in items:
        question = item.get("question")
        if not isinstance(question, str) or not 0 < len(question.strip()) <= 2000:
            raise ValueError(f"{item['id']}: câu hỏi rỗng hoặc dài quá 2000 ký tự")
        answerable = item.get("answerable")
        pages, points = item.get("accepted_pages") or [], item.get("key_points") or []
        if answerable is True and not (pages and points):
            raise ValueError(f"{item['id']}: câu trả lời được cần accepted_pages và key_points")
        if answerable is False and (pages or points):
            raise ValueError(f"{item['id']}: câu không trả lời được không có trang/key_points")
        if answerable not in (True, False):
            raise ValueError(f"{item['id']}: thiếu answerable")
    return items


def check_locked(path: Path, lock: Path) -> None:
    if not lock.exists():
        raise ValueError(f"{lock.name} chưa có: khóa tập test bằng evals/lock_test_set.py trước")
    expected = json.loads(lock.read_text(encoding="utf-8"))["eg"]["sha256"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"{path.name} khác bản đã khóa trong {lock.name}")


def ask(client: httpx.Client, class_id: str, item: dict, config: str) -> dict:
    started = perf_counter()
    row = dict(
        id=item["id"],
        answerable=item["answerable"],
        status="error",
        answer=None,
        citations=[],
        limitation=None,
        retriever=None,
        model=None,
        latency_ms=0,
        request_id=None,
    )
    try:
        response = client.post(
            "/api/tutor/ask",
            json={"class_id": class_id, "mode": "answer", "question": item["question"]},
        )
        row["request_id"] = response.headers.get("X-Request-ID")
        row["http_status"] = response.status_code
        response.raise_for_status()
        body = response.json()
        if body["status"] not in {"ok", "insufficient_evidence"}:
            raise ValueError("Unexpected tutor status")
        row.update(
            {
                key: body.get(key)
                for key in ("status", "answer", "citations", "limitation", "retriever", "model")
            }
        )
        row["request_id"] = body.get("request_id") or row["request_id"]
    except (httpx.HTTPError, ValueError, KeyError) as error:
        # Record the error type and HTTP status only; never request bodies or credentials.
        row["status"] = "error"
        row["error"] = type(error).__name__
    row["latency_ms"] = round((perf_counter() - started) * 1000)
    if row["retriever"] is not None and row["retriever"] != config:
        raise ConfigMismatch(row["retriever"])
    return row


def run_questions(
    client: httpx.Client, items: list[dict], class_id: str, config: str, output: Path
) -> tuple[Counter, set[str]]:
    counts: Counter = Counter(total=0, ok=0, insufficient_evidence=0, errors=0)
    models: set[str] = set()
    with (output / "answers.jsonl").open("w", encoding="utf-8") as stream:
        for item in items:
            row = ask(client, class_id, item, config)
            counts["total"] += 1
            counts[row["status"] if row["status"] != "error" else "errors"] += 1
            if row["model"]:
                models.add(row["model"])
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
    return counts, models


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--class-id", required=True, type=UUID)
    parser.add_argument("--config", required=True, help="Label the API reports as retriever")
    parser.add_argument("--prompt-version", required=True, help="Manually verified prompt")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--questions", type=Path, help="Required for dev; test has a default")
    args = parser.parse_args(argv)
    if not CONFIG.match(args.config):
        parser.error("--config chỉ gồm chữ thường, số, +, _, -")
    path = args.questions or (TEST_QUESTIONS if args.split == "test" else None)
    if path is None:
        parser.error("Bộ dev cần --questions")
    try:
        if args.split == "test":
            check_locked(path, LOCK)
        items = load_questions(path)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    email, password = os.environ.get("DUT_EVAL_EMAIL"), os.environ.get("DUT_EVAL_PASSWORD")
    if not email or not password:
        parser.error("Set DUT_EVAL_EMAIL and DUT_EVAL_PASSWORD")
    started = datetime.now(UTC)
    output = ROOT / "evals/runs" / f"{started:%Y%m%d-%H%M}-eg-{args.split}-{args.config}"
    metadata = dict(
        config=args.config,
        split=args.split,
        questions_file=path.name,
        questions_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        prompt_version=args.prompt_version,
        prompt_version_source="manual",
        mode="answer",
        git_commit=git("rev-parse", "HEAD"),
        git_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
        started_at=started.isoformat(),
        base_url=args.base_url,
        model=None,
    )
    with httpx.Client(
        base_url=args.base_url.rstrip("/"),
        headers={"X-DUT-CSRF": "1"},
        timeout=180,
        follow_redirects=False,
    ) as client:
        client.post(
            "/api/auth/login", json={"email": email, "password": password}
        ).raise_for_status()
        output.mkdir(parents=True, exist_ok=False)
        metadata_path = output / "run.json"
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), "utf-8")
        status = 0
        counts: Counter = Counter()
        try:
            counts, models = run_questions(client, items, str(args.class_id), args.config, output)
            metadata.update(
                model=next(iter(models)) if len(models) == 1 else None,
                models=sorted(models),
                counts=dict(counts),
            )
        except ConfigMismatch as error:
            metadata["aborted"] = f"API trả retriever={error.args[0]}, khác --config"
            status = 2
        finally:
            metadata["finished_at"] = datetime.now(UTC).isoformat()
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), "utf-8")
    if status:
        print(metadata["aborted"])
        return status
    print("| Loại | Số câu |\n| --- | ---: |")
    for label in ("total", "ok", "insufficient_evidence", "errors"):
        print(f"| {label} | {counts[label]} |")
    print(f"Kết quả: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
