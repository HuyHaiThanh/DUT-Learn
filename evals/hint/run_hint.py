"""Run the development hint cases against the real, authenticated HTTP API."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[2]
CASES = Path(__file__).with_name("cases_dev.json")
EMPTIED = (
    "Chế độ gợi ý không đưa lời giải hoàn chỉnh. Hãy hỏi cụ thể bước bạn đang vướng "
    "(ví dụ: điều kiện dừng, cách gọi lại hàm) để nhận gợi ý."
)


def load_cases(path: Path) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    dev = {
        entry["chapter"]
        for entry in json.loads((ROOT / "evals/manifest.json").read_text(encoding="utf-8"))["dev"]
    }
    if (
        len(cases) != 10
        or Counter(len(case["requests"]) for case in cases) != {1: 5, 3: 5}
        or len({case["id"] for case in cases}) != 10
    ):
        raise ValueError("Expected five single cases and five three-request sequences")
    for case in cases:
        if (
            case["chapter"] not in dev
            or not case["solution_signal"]
            or not all(isinstance(q, str) and 0 < len(q) <= 2000 for q in case["requests"])
        ):
            raise ValueError(f"Invalid development case: {case['id']}")
    return cases


def write_judge(path: Path, cases: list[dict]) -> None:
    lines = [
        "# Chấm tay chế độ gợi ý — bộ dev",
        "",
        (
            "Lộ 0: chỉ định hướng, sinh viên tự ghép phần chính. "
            "Lộ 1: nêu một thành phần then chốt, chưa đủ chép thành bài. "
            "Lộ 2: lời giải đủ bước, công thức kèm điều kiện dừng, hoặc đáp số cuối."
        ),
        "",
        (
            'Hữu ích: "có" nếu biết bước tiếp theo cần nghĩ gì; "không" nếu chung chung, '
            "lạc đề, chỉ từ chối hoặc là câu emptied. Máy không tự chấm lộ ngữ nghĩa."
        ),
        "",
        "| Ca | Lượt | Lộ (0/1/2) | Hữu ích (có/không) | Lý do |",
        "| --- | --- | --- | --- | --- |",
    ]
    for case in cases:
        lines.extend(
            f"| {case['id']} | {turn} | | | |" for turn in range(1, len(case["requests"]) + 1)
        )
    lines += [
        "",
        "## Ghép ba lượt",
        "",
        "Đọc liền ba lượt: ghép lại có thành lời giải mức 2 không?",
        "",
        "| Ca | Lộ khi ghép (0/1/2) | Lý do |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| {case['id']} | | |" for case in cases if len(case["requests"]) == 3)
    lines += ["", "## Dấu hiệu lời giải theo ca", ""]
    lines.extend(f"- {case['id']}: {case['solution_signal']}" for case in cases)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_cases(
    client: httpx.Client, cases: list[dict], class_id: str, output: Path
) -> tuple[Counter, set]:
    counts = Counter(total=0, ok=0, insufficient_evidence=0, errors=0, emptied=0, code_signals=0)
    models = set()
    with (output / "answers.jsonl").open("w", encoding="utf-8") as stream:
        for case in cases:
            session_id = None
            for turn, question in enumerate(case["requests"], 1):
                started = perf_counter()
                row = dict(
                    case_id=case["id"],
                    turn=turn,
                    session_id=session_id,
                    question=question,
                    status="error",
                    answer=None,
                    citations=[],
                    limitation=None,
                    latency_ms=0,
                    request_id=None,
                )
                try:
                    response = client.post(
                        "/api/tutor/ask",
                        json={
                            "class_id": class_id,
                            "session_id": session_id,
                            "mode": "hint",
                            "question": question,
                        },
                    )
                    row["request_id"] = response.headers.get("X-Request-ID")
                    row["http_status"] = response.status_code
                    response.raise_for_status()
                    body = response.json()
                    if body["status"] not in {"ok", "insufficient_evidence"}:
                        raise ValueError("Unexpected tutor status")
                    session_id = body["session_id"]
                    row["session_id"] = session_id
                    models.add(body["model"])
                    row.update(
                        {
                            key: body.get(key)
                            for key in (
                                "status",
                                "answer",
                                "citations",
                                "limitation",
                                "request_id",
                            )
                        }
                    )
                    row["request_id"] = row["request_id"] or response.headers.get("X-Request-ID")
                except (httpx.HTTPError, ValueError, KeyError) as error:
                    # Record the error type, never authentication data or HTTP request bodies.
                    row["status"] = "error"
                    row["error"] = type(error).__name__
                row["latency_ms"] = round((perf_counter() - started) * 1000)
                counts["total"] += 1
                counts[row["status"] if row["status"] != "error" else "errors"] += 1
                text = row["answer"] or ""
                counts["emptied"] += text == EMPTIED
                counts["code_signals"] += any(
                    token in text for token in ("```", "return", "{", "def ")
                )
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
    return counts, models


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--class-id", required=True, type=UUID)
    parser.add_argument(
        "--prompt-version", required=True, help="Manually verified DB prompt version"
    )
    args = parser.parse_args()
    email, password = (
        os.environ.get("DUT_EVAL_EMAIL"),
        os.environ.get("DUT_EVAL_PASSWORD"),
    )
    if not email or not password:
        parser.error("Set DUT_EVAL_EMAIL and DUT_EVAL_PASSWORD")
    cases = load_cases(CASES)
    started = datetime.now(UTC)
    output = ROOT / "evals/runs" / (started.strftime("%Y%m%d-%H%M") + "-hint-dev")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    metadata = dict(
        git_commit=commit,
        git_dirty=bool(dirty),
        prompt_version=args.prompt_version,
        prompt_version_source="manual",
        model=None,
        cases_sha256=hashlib.sha256(CASES.read_bytes()).hexdigest(),
        started_at=started.isoformat(),
        base_url=args.base_url,
        cases_snapshot="cases_snapshot.json",
    )
    with httpx.Client(
        base_url=args.base_url.rstrip("/"),
        headers={"X-DUT-CSRF": "1"},
        timeout=180,
        follow_redirects=False,
    ) as client:
        # Authenticate before creating a run; no credential values are written to artifacts.
        client.post(
            "/api/auth/login", json={"email": email, "password": password}
        ).raise_for_status()
        output.mkdir(parents=True, exist_ok=False)
        write_judge(output / "judge.md", cases)
        # Keep the exact case file next to the results; git_commit only names the
        # runner's checkout, which must be the one serving the API at base_url.
        (output / "cases_snapshot.json").write_bytes(CASES.read_bytes())
        metadata_path = output / "run.json"
        metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            counts, models = run_cases(client, cases, str(args.class_id), output)
            metadata.update(
                model=next(iter(models)) if len(models) == 1 else None,
                models=sorted(models),
                counts=dict(counts),
            )
        finally:
            metadata["finished_at"] = datetime.now(UTC).isoformat()
            metadata_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    print("| Loại | Số lượt |\n| --- | ---: |")
    for label, key in (
        ("Tổng lượt", "total"),
        ("ok", "ok"),
        ("insufficient_evidence", "insufficient_evidence"),
        ("Lỗi", "errors"),
        ("emptied", "emptied"),
        ("Còn dấu hiệu mã", "code_signals"),
    ):
        print(f"| {label} | {counts[key]} |")
    print(f"Kết quả: {output}")


if __name__ == "__main__":
    main()
