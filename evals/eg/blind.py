"""Blind grading sheets for E-G answers (RG3).

  make       merge several run_eg.py runs of the same questions into one shuffled sheet
             without configuration labels, plus a separate key
  score      unblind a filled sheet and compute per-configuration metrics and paired
             comparisons (bootstrap on the 0-4 score, exact McNemar on binary outcomes)
  agreement  compare two gradings of the same runs (re-grading after three days, K10)

Run from the repository root:
  python evals/eg/blind.py make --questions <eg.json> --runs <run1> <run2> --seed 7 --out <dir>
  python evals/eg/blind.py score --questions <eg.json> --sheet <dir>/sheet.csv --key <dir>/key.json
  python evals/eg/blind.py agreement --sheets <a>/sheet.csv <b>/sheet.csv \
      --keys <a>/key.json <b>/key.json

Refusals are taken from the answer status (insufficient_evidence), not from the grader.
The sheet shows whether a question is answerable and its key points, because the grader
scores against them; it never shows the configuration, model, latency or request id.
"""

import argparse
import csv
import hashlib
import json
import random
import sys
from io import TextIOWrapper
from itertools import combinations
from pathlib import Path

from eg_stats import (
    bootstrap_ci,
    cohen_kappa,
    mcnemar_exact,
    mean,
    paired_diff,
    rounded,
    weighted_kappa,
)

CONTENT = ["ma_muc", "tra_loi_duoc", "cau_hoi", "y_chinh", "tra_loi", "nguon"]
GRADES = ["dung_du", "ho_tro", "bia", "ghi_chu"]
SUPPORT = ("có", "một phần", "không", "không có trích dẫn")
REFUSED = "insufficient_evidence"


class SheetError(ValueError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_run(run: Path) -> tuple[dict, dict[str, dict]]:
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (run / "answers.jsonl").read_text("utf-8").splitlines()]
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise SheetError(f"{run}: id trùng trong answers.jsonl")
    if meta.get("aborted"):
        raise SheetError(f"{run}: lượt chạy bị dừng giữa chừng")
    return meta, by_id


def sources(row: dict) -> str:
    parts = []
    for citation in row.get("citations") or []:
        page = citation.get("page_label") or str(citation.get("page_index", 0) + 1)
        parts.append(f"[{citation['ordinal']}] tr. {page}: {citation.get('excerpt', '')}")
    return "\n\n".join(parts)


def answer_text(row: dict) -> str:
    text = row.get("answer") or ""
    if row["status"] == REFUSED:
        return "[Trợ giảng từ chối: thiếu căn cứ] " + text
    return text


# Excel turns a cell starting with one of these into a formula (#NAME? for "- ý"); an
# invisible zero-width space in front keeps it text. Stripped again before hashing.
FORMULA = ("=", "+", "-", "@", "\t", "\r")
GUARD = "\u200b"


def guard(value: str) -> str:
    return GUARD + value if value.startswith(FORMULA) else value


def unguard(value: str) -> str:
    return value[1:] if value.startswith(GUARD) else value


def content_hash(rows: list[dict]) -> str:
    """Hash of the read-only columns; graders fill the others, spreadsheets may re-quote."""
    canonical = [
        [unguard(str(row[c])).replace("\r\n", "\n").replace("\r", "\n") for c in CONTENT]
        for row in rows
    ]
    return sha256_bytes(json.dumps(canonical, ensure_ascii=False).encode("utf-8"))


def make(questions_path: Path, runs: list[Path], seed: int, out: Path) -> dict:
    payload = questions_path.read_bytes()
    questions = {q["id"]: q for q in json.loads(payload)["e_g"]}
    digest = sha256_bytes(payload)
    loaded = [(run, *load_run(run)) for run in runs]
    configs = [meta["config"] for _, meta, _ in loaded]
    if len(set(configs)) != len(configs):
        raise SheetError("Mỗi cấu hình chỉ được một lượt chạy trong một phiếu")
    for run, meta, rows in loaded:
        if meta.get("questions_sha256") != digest:
            raise SheetError(f"{run}: được sinh từ tệp câu hỏi khác")
        if set(rows) != set(questions):
            raise SheetError(f"{run}: tập id không khớp tệp câu hỏi")
        errors = sorted(i for i, row in rows.items() if row["status"] == "error")
        if errors:
            raise SheetError(f"{run}: còn câu lỗi {errors}; chạy lại trước khi chấm")
    items = [(qid, meta["config"], rows[qid]) for _, meta, rows in loaded for qid in questions]
    random.Random(seed).shuffle(items)
    sheet, key = [], {}
    for n, (qid, config, row) in enumerate(items, 1):
        code = f"M{n:03d}"
        question = questions[qid]
        sheet.append(
            {
                "ma_muc": code,
                "tra_loi_duoc": "có" if question["answerable"] else "không",
                "cau_hoi": question["question"],
                "y_chinh": " | ".join(question.get("key_points") or []),
                "tra_loi": answer_text(row),
                "nguon": sources(row),
            }
        )
        key[code] = {"id": qid, "config": config, "status": row["status"]}
    out.mkdir(parents=True, exist_ok=False)
    with (out / "sheet.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CONTENT + GRADES)
        writer.writeheader()
        writer.writerows(
            {**{c: guard(v) for c, v in row.items()}, **dict.fromkeys(GRADES, "")}
            for row in sheet
        )
    record = {
        "seed": seed,
        "questions_sha256": digest,
        "content_sha256": content_hash(sheet),
        "runs": [{"config": meta["config"], "dir": str(run)} for run, meta, _ in loaded],
        "items": key,
    }
    (out / "key.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), "utf-8")
    return record


def read_sheet(sheet: Path, key: dict) -> dict[str, dict]:
    with sheet.open(encoding="utf-8-sig", newline="") as stream:
        header = stream.readline()
        stream.seek(0)
        # Excel with a Vietnamese list separator saves "CSV UTF-8" with ';'.
        delimiter = ";" if header.count(";") > header.count(",") else ","
        rows = list(csv.DictReader(stream, delimiter=delimiter))
    missing = [c for c in CONTENT + GRADES if rows and c not in rows[0]]
    if missing or not rows:
        raise SheetError(f"Phiếu thiếu cột {missing}")
    if content_hash(rows) != key["content_sha256"]:
        raise SheetError("Nội dung phiếu (không tính các cột chấm) khác bản đã tạo")
    if {row["ma_muc"] for row in rows} != set(key["items"]):
        raise SheetError("Mã mục của phiếu không khớp key")
    graded, problems = {}, []
    for row in rows:
        code = row["ma_muc"]
        answerable = row["tra_loi_duoc"] == "có"
        refused = key["items"][code]["status"] == REFUSED
        correct, support, made_up = (row[c].strip() for c in ("dung_du", "ho_tro", "bia"))
        if answerable and correct not in {"0", "1", "2", "3", "4"}:
            problems.append(f"{code}: dung_du phải là 0–4")
        if answerable and refused and correct not in {"", "0"}:
            problems.append(f"{code}: câu bị từ chối chấm dung_du = 0")
        if not answerable and correct:
            problems.append(f"{code}: câu không trả lời được để trống dung_du")
        if not refused and support not in SUPPORT:
            problems.append(f"{code}: ho_tro phải là một trong {SUPPORT}")
        if not refused and made_up not in {"0", "1"}:
            problems.append(f"{code}: bia phải là 0 hoặc 1")
        graded[code] = {
            "answerable": answerable,
            "refused": refused,
            "correct": int(correct)
            if answerable and correct.isdigit()
            else (0 if answerable else None),
            "support": None if refused else support,
            "made_up": None if refused else made_up == "1",
            "note": row["ghi_chu"],
        }
    if problems:
        raise SheetError("; ".join(problems))
    return graded


def config_metrics(items: list[dict], seed: int) -> dict:
    answerable = [i for i in items if i["answerable"]]
    unanswerable = [i for i in items if not i["answerable"]]
    answered = [i for i in items if not i["refused"]]
    scores = [float(i["correct"]) for i in answerable]
    good = [float(i["correct"] >= 3) for i in answerable]
    supported = [
        float(i["support"] == "có") for i in answered if i["support"] != "không có trích dẫn"
    ]
    return {
        "n_answerable": len(answerable),
        "n_unanswerable": len(unanswerable),
        "correct_mean": rounded(mean(scores)),
        "correct_ci95": bootstrap_ci(scores, seed),
        "correct_ge3": rounded(mean(good)),
        "correct_ge3_ci95": bootstrap_ci(good, seed),
        "support_yes": rounded(mean(supported)),
        "support_n": len(supported),
        "no_citation": sum(i["support"] == "không có trích dẫn" for i in answered),
        "made_up": rounded(mean([float(i["made_up"]) for i in answered])),
        "true_refusal": rounded(mean([float(i["refused"]) for i in unanswerable])),
        "false_refusal": rounded(mean([float(i["refused"]) for i in answerable])),
    }


def compare(a: dict[str, dict], b: dict[str, dict], ids: list[str], answerable: set[str]) -> dict:
    pos = [i for i in ids if i in answerable]
    neg = [i for i in ids if i not in answerable]
    wins = sum(a[i]["correct"] > b[i]["correct"] for i in pos)
    losses = sum(a[i]["correct"] < b[i]["correct"] for i in pos)
    return {
        "correct": paired_diff([a[i]["correct"] for i in pos], [b[i]["correct"] for i in pos]),
        "correct_ge3_mcnemar": mcnemar_exact(
            [a[i]["correct"] >= 3 for i in pos], [b[i]["correct"] >= 3 for i in pos]
        ),
        "true_refusal_mcnemar": mcnemar_exact(
            [a[i]["refused"] for i in neg], [b[i]["refused"] for i in neg]
        ),
        "false_refusal_mcnemar": mcnemar_exact(
            [a[i]["refused"] for i in pos], [b[i]["refused"] for i in pos]
        ),
        "wins": wins,
        "losses": losses,
        "ties": len(pos) - wins - losses,
    }


def score(questions_path: Path, sheet: Path, key_path: Path, seed: int = 42) -> dict:
    key = json.loads(key_path.read_text(encoding="utf-8"))
    payload = questions_path.read_bytes()
    if sha256_bytes(payload) != key["questions_sha256"]:
        raise SheetError("Tệp câu hỏi khác tệp dùng khi tạo phiếu")
    questions = {q["id"]: q for q in json.loads(payload)["e_g"]}
    graded = read_sheet(sheet, key)
    by_config: dict[str, dict[str, dict]] = {}
    for code, item in graded.items():
        meta = key["items"][code]
        by_config.setdefault(meta["config"], {})[meta["id"]] = {**item, "code": code}
    ids = sorted(questions)
    answerable = {i for i in ids if questions[i]["answerable"]}
    slices = {
        "all": ids,
        "textbook": [i for i in ids if questions[i].get("wording") == "textbook"],
        "paraphrase": [i for i in ids if questions[i].get("wording") == "paraphrase"],
        "code_yes": [i for i in ids if questions[i].get("code") == "yes"],
        "code_no": [i for i in ids if questions[i].get("code") == "no"],
    }
    result = {
        "questions_sha256": key["questions_sha256"],
        "bootstrap": {"unit": "question", "resamples": 10_000, "seed": seed},
        "metrics": {
            config: {
                name: config_metrics([items[i] for i in subset], seed)
                for name, subset in slices.items()
                if subset
            }
            for config, items in sorted(by_config.items())
        },
        "comparisons": {
            f"{x} vs {y}": compare(by_config[x], by_config[y], ids, answerable)
            for x, y in combinations(sorted(by_config), 2)
        },
    }
    out = sheet.parent
    (out / "score.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    with (out / "items.jsonl").open("w", encoding="utf-8") as stream:
        for config, items in sorted(by_config.items()):
            for qid in ids:
                stream.write(
                    json.dumps({"id": qid, "config": config, **items[qid]}, ensure_ascii=False)
                    + "\n"
                )
    return result


def agreement(sheets: list[Path], keys: list[Path]) -> dict:
    gradings = []
    for sheet, key_path in zip(sheets, keys, strict=True):
        key = json.loads(key_path.read_text(encoding="utf-8"))
        graded = read_sheet(sheet, key)
        gradings.append(
            {(key["items"][c]["id"], key["items"][c]["config"]): g for c, g in graded.items()}
        )
    first, second = gradings
    if set(first) != set(second):
        raise SheetError("Hai phiếu không chấm cùng các cặp (câu, cấu hình)")
    pairs = sorted(first)
    pos = [p for p in pairs if first[p]["answerable"]]
    answered = [p for p in pairs if not first[p]["refused"]]
    return {
        "items": len(pairs),
        "correct_exact": rounded(
            mean([float(first[p]["correct"] == second[p]["correct"]) for p in pos])
        ),
        "correct_weighted_kappa": weighted_kappa(
            [first[p]["correct"] for p in pos], [second[p]["correct"] for p in pos]
        ),
        "support_kappa": cohen_kappa(
            [first[p]["support"] for p in answered], [second[p]["support"] for p in answered]
        ),
        "made_up_kappa": cohen_kappa(
            [first[p]["made_up"] for p in answered], [second[p]["made_up"] for p in answered]
        ),
        "disagreements": [
            {"id": p[0], "config": p[1], "a": first[p]["correct"], "b": second[p]["correct"]}
            for p in pos
            if first[p]["correct"] != second[p]["correct"]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("--questions", type=Path, required=True)
    m.add_argument("--runs", type=Path, nargs="+", required=True)
    m.add_argument("--seed", type=int, required=True)
    m.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("score")
    s.add_argument("--questions", type=Path, required=True)
    s.add_argument("--sheet", type=Path, required=True)
    s.add_argument("--key", type=Path, required=True)
    a = sub.add_parser("agreement")
    a.add_argument("--sheets", type=Path, nargs=2, required=True)
    a.add_argument("--keys", type=Path, nargs=2, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "make":
            record = make(args.questions, args.runs, args.seed, args.out)
            print(
                f"{len(record['items'])} mục → {args.out / 'sheet.csv'}; "
                f"key: {args.out / 'key.json'}"
            )
        elif args.command == "score":
            print(
                json.dumps(
                    score(args.questions, args.sheet, args.key), ensure_ascii=False, indent=1
                )
            )
        else:
            print(json.dumps(agreement(args.sheets, args.keys), ensure_ascii=False, indent=1))
    except (SheetError, OSError, KeyError, json.JSONDecodeError) as error:
        print(f"Lỗi: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
