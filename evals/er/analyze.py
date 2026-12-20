"""Summarise an E-R retrieval run: chunk-rank Hit@5/MRR@10 by slice (RV13 definition,
shared with app.rag.retriever), rank-weighted context precision CP@5 (RG3), question-level
bootstrap CI, first-failing-layer labels for misses, threshold sweeps on all / verified questions, and an optional paired
comparison with another run of the same questions (bootstrap per metric, exact McNemar on Hit@5).

Run from services/api with PYTHONPATH=. (needs app.rag):
  uv run python ../../evals/er/analyze.py --questions <dev.json> --run <evals/runs/ID>
      [--compare <evals/runs/OTHER>] [--relabel]
Writes <run>/summary.json, <run>/misses.jsonl and, with --compare, <run>/compare.json.
Exits 2 if trace ids or the dataset hash do not match. Prints no question text beyond ids.
"""

import argparse
import hashlib
import json
import random
import sys
from dataclasses import asdict
from io import TextIOWrapper
from pathlib import Path

from app.rag.retriever import context_precision, first_relevant_rank
from app.rag.threshold import sweep_thresholds

# Same exact McNemar as E-G (plan K7: the main paired test on binary outcomes).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eg"))
from eg_stats import mcnemar_exact  # noqa: E402

BOOTSTRAP = 10_000
SEED = 42


def ranked_pages(hits: list[dict]) -> list[int]:
    """Unique 1-based PDF pages in first-occurrence order (cross-page chunks count each page)."""
    return list(
        dict.fromkeys(
            page + 1 for h in hits for page in range(h["page_index"], h["page_index_end"] + 1)
        )
    )


def first_rank(hits: list[dict], accepted: list[int]) -> int | None:
    return first_relevant_rank([(h["page_index"], h["page_index_end"]) for h in hits], accepted)


def candidate_rank(spans: list[list[int]] | None, accepted: list[int]) -> int | None:
    """First relevant position among all reranked candidates (RG2), uncapped."""
    for rank, (start, end) in enumerate(spans or [], 1):
        if any(start + 1 <= page <= end + 1 for page in accepted):
            return rank
    return None


def miss_layer(rank: int | None, before: int | None) -> str:
    """Earliest layer a trace shows for a miss (no relevant chunk in the top 5)."""
    if rank is None:
        return "rerank" if before is not None else "retrieve"
    return "rerank" if before is not None and before <= 5 else "rank"


def cp5(hits: list[dict], accepted: list[int]) -> float:
    return context_precision([(h["page_index"], h["page_index_end"]) for h in hits], accepted, 5)


def ci(values: list[float], rng: random.Random) -> list[float] | None:
    if not values:
        return None
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(BOOTSTRAP))
    return [round(means[int(0.025 * BOOTSTRAP)], 4), round(means[int(0.975 * BOOTSTRAP) - 1], 4)]


def summarise(rows: list[dict], rng: random.Random) -> dict:
    hit = [r["hit5"] for r in rows]
    rr = [r["rr10"] for r in rows]
    cp = [r["cp5"] for r in rows]
    return {
        "n": len(rows),
        "hit5": round(sum(hit) / len(hit), 4) if hit else None,
        "hit5_ci95": ci(hit, rng),
        "mrr10": round(sum(rr) / len(rr), 4) if rr else None,
        "mrr10_ci95": ci(rr, rng),
        "cp5": round(sum(cp) / len(cp), 4) if cp else None,
        "cp5_ci95": ci(cp, rng),
    }


def sweep(pos: list[float], neg: list[float]) -> dict:
    if None in pos or None in neg:
        return {
            "threshold": None,
            "warning": "Không hiệu chỉnh ngưỡng: có câu không có đoạn (top_cosine=null).",
        }
    result = asdict(sweep_thresholds(pos, neg))
    best = next(r for r in result["rows"] if r["threshold"] == result["threshold"])
    return {
        "threshold": result["threshold"],
        "true_refusal": best["true_refusal"],
        "false_refusal": best["false_refusal"],
        "auroc": result["auroc"],
        "n_pos": len(pos),
        "n_neg": len(neg),
        "warning": result["warning"],
    }


def load_run(run, data, dataset_hash, relabel, parser):
    entries = [json.loads(line) for line in (run / "trace.jsonl").read_text("utf-8").splitlines()]
    ids = [t["id"] for t in entries]
    expected = {q["id"] for q in data["e_r"] + data["unanswerable"]}
    missing, extra = sorted(expected - set(ids)), sorted(set(ids) - expected)
    duplicate = sorted({i for i in ids if ids.count(i) > 1})
    if missing or extra or duplicate:
        parser.error(
            f"{run}: ID trong trace không khớp bộ câu hỏi "
            f"(thiếu={missing}; thừa={extra}; trùng={duplicate})"
        )
    trace_hash = None
    for name in ("run.json", "thresholds.json"):
        if (run / name).exists():
            trace_hash = json.loads((run / name).read_text("utf-8")).get("dataset_sha256")
            if trace_hash:
                break
    if trace_hash is None:
        print(f"Cảnh báo: {run} không ghi hash bộ câu hỏi của lượt chạy.", file=sys.stderr)
    elif trace_hash != dataset_hash and not relabel:
        parser.error(
            f"{run}: trace được sinh từ bộ câu hỏi khác (hash {trace_hash[:12]}…, "
            f"đang chấm bằng {dataset_hash[:12]}…). Dùng --relabel nếu cố ý chấm lại bằng nhãn đã sửa."
        )
    return {t["id"]: t for t in entries}, trace_hash


def gate_value(trace):
    """Gate score of one trace: top_score when recorded (RG2), else top_cosine."""
    return trace["top_score"] if "top_score" in trace else trace["top_cosine"]


def compare_rows(rows, other, rng):
    output = {"n": len(rows)}
    for key, name in (("hit5", "hit5"), ("rr10", "mrr10"), ("cp5", "cp5")):
        a = [r[key] for r in rows]
        b = [other[r["id"]][key] for r in rows]
        diffs = [x - y for x, y in zip(a, b)]
        output[name] = {
            "a": round(sum(a) / len(a), 4) if a else None,
            "b": round(sum(b) / len(b), 4) if b else None,
            "diff": round(sum(diffs) / len(diffs), 4) if diffs else None,
            "diff_ci95": ci(diffs, rng),
        }
    output["hit5"]["mcnemar"] = mcnemar_exact(
        [bool(r["hit5"]) for r in rows], [bool(other[r["id"]]["hit5"]) for r in rows]
    )
    for name in ("wins", "losses", "ties"):
        output[name] = 0
    for row in rows:
        a, b = row["rank"] or 11, other[row["id"]]["rank"] or 11
        output["wins" if a < b else "losses" if a > b else "ties"] += 1
    return output


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--relabel", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()

    payload = args.questions.read_bytes()
    data = json.loads(payload)
    dataset_hash = hashlib.sha256(payload).hexdigest()
    traces, trace_hash = load_run(args.run, data, dataset_hash, args.relabel, parser)
    other_traces = None
    if args.compare:
        other_traces, other_hash = load_run(args.compare, data, dataset_hash, args.relabel, parser)
        if other_hash != trace_hash:
            parser.error("Hai lượt so sánh được sinh từ hai bộ câu hỏi khác nhau.")
    rng = random.Random(SEED)

    answerable, misses = [], []
    for q in data["e_r"]:
        hits = traces[q["id"]]["hits"]
        rank = first_rank(hits, q["accepted_pages"])
        row = {
            "id": q["id"],
            "verified": bool(q.get("verified")),
            "wording": q.get("wording"),
            "code": q.get("code"),
            "rank": rank,
            "hit5": float(rank is not None and rank <= 5),
            "rr10": 1 / rank if rank is not None and rank <= 10 else 0.0,
            "cp5": cp5(hits, q["accepted_pages"]),
            "top_cosine": traces[q["id"]]["top_cosine"],
            "top_score": gate_value(traces[q["id"]]),
        }
        answerable.append(row)
        if not row["hit5"]:
            # Earliest layer with evidence of failure that the trace alone can show;
            # extract/chunk must be confirmed by reading the chunks (see REPORT).
            before = candidate_rank(traces[q["id"]].get("candidate_spans"), q["accepted_pages"])
            layer = miss_layer(rank, before)
            misses.append(
                {
                    **row,
                    "accepted_pages": q["accepted_pages"],
                    "auto_layer": layer,
                    "top_pages": ranked_pages(hits)[:10],
                }
            )

    negatives = [
        {
            "id": q["id"],
            "verified": bool(q.get("verified")),
            "kind": q.get("negative_kind"),
            "top_cosine": traces[q["id"]]["top_cosine"],
            "top_score": gate_value(traces[q["id"]]),
        }
        for q in data["unanswerable"]
    ]

    slices = {
        "all": answerable,
        "verified": [r for r in answerable if r["verified"]],
        "unverified": [r for r in answerable if not r["verified"]],
        "textbook": [r for r in answerable if r["wording"] == "textbook"],
        "paraphrase": [r for r in answerable if r["wording"] == "paraphrase"],
        "code_yes": [r for r in answerable if r["code"] == "yes"],
        "code_no": [r for r in answerable if r["code"] == "no"],
    }
    # The gate reads top_score (the rerank score under RG2, else top cosine).
    pos_all = [r["top_score"] for r in answerable]
    neg_all = [n["top_score"] for n in negatives]
    pos_v = [r["top_score"] for r in answerable if r["verified"]]
    neg_v = [n["top_score"] for n in negatives if n["verified"]]
    gate_kinds = {t.get("gate_kind", "cosine") for t in traces.values()}
    valid_pos = [r["top_cosine"] for r in answerable if r["top_cosine"] is not None]
    summary = {
        "dataset_sha256": dataset_hash,
        "trace_dataset_sha256": trace_hash,
        "metric": {
            "unit": "chunk",
            "k": 10,
            "rule": "first retrieved chunk whose page span intersects accepted_pages",
            "answerable_only": True,
        },
        "no_hits": {
            "answerable": sum(not traces[q["id"]]["hits"] for q in data["e_r"]),
            "unanswerable": sum(not traces[q["id"]]["hits"] for q in data["unanswerable"]),
        },
        "bootstrap": {"unit": "question", "resamples": BOOTSTRAP, "seed": SEED},
        "metrics": {name: summarise(rows, rng) for name, rows in slices.items()},
        "layers": {
            layer: sum(m["auto_layer"] == layer for m in misses)
            for layer in ("rank", "rerank", "retrieve")
        },
        "gate_kind": gate_kinds.pop() if len(gate_kinds) == 1 else sorted(gate_kinds),
        "threshold_all": sweep(pos_all, neg_all),
        "threshold_verified_only": sweep(pos_v, neg_v),
        # Same hits, cosine gate: the comparison RG2 reports next to the rerank gate.
        "threshold_all_cosine": sweep(
            [r["top_cosine"] for r in answerable], [n["top_cosine"] for n in negatives]
        ),
        "negatives": negatives,
        "positive_cosine_range": [min(valid_pos), max(valid_pos)] if valid_pos else None,
    }
    if other_traces is not None:
        other = {}
        for q in data["e_r"]:
            rank = first_rank(other_traces[q["id"]]["hits"], q["accepted_pages"])
            other[q["id"]] = {
                "rank": rank,
                "hit5": float(rank is not None and rank <= 5),
                "rr10": 1 / rank if rank else 0.0,
                "cp5": cp5(other_traces[q["id"]]["hits"], q["accepted_pages"]),
            }
        comparison = {
            "other_run": str(args.compare),
            **{
                name: compare_rows(slices[name], other, random.Random(SEED))
                for name in ("all", "verified")
            },
        }
        comparison["bootstrap"] = {
            "unit": "question",
            "paired": True,
            "resamples": BOOTSTRAP,
            "seed": SEED,
        }
        (args.run / "compare.json").write_text(
            json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (args.run / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (args.run / "misses.jsonl").open("w", encoding="utf-8") as out:
        for m in misses:
            out.write(json.dumps(m, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k != "negatives"}, ensure_ascii=False, indent=1
        )
    )
    for m in misses:
        print(json.dumps(m, ensure_ascii=False))


if __name__ == "__main__":
    main()
