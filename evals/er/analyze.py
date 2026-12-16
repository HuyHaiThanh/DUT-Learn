"""Summarise an E-R retrieval run (T14c): page-level metrics by slice, bootstrap CI,
first-failing-layer labels for misses, and threshold sweeps on all / verified questions.

Run from services/api (needs app.rag.threshold):
  uv run python ../../evals/er/analyze.py --questions <dev.json> --run <evals/runs/ID>
Writes <run>/summary.json and <run>/misses.jsonl. Prints no question text beyond ids.
"""

import argparse
import hashlib
import json
import random
import sys
from dataclasses import asdict
from io import TextIOWrapper
from pathlib import Path

from app.rag.threshold import sweep_thresholds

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
    ranks = [r for r, p in enumerate(ranked_pages(hits), 1) if p in accepted]
    return min(ranks, default=None)


def ci(values: list[float], rng: random.Random) -> list[float] | None:
    if not values:
        return None
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(BOOTSTRAP))
    return [round(means[int(0.025 * BOOTSTRAP)], 4), round(means[int(0.975 * BOOTSTRAP) - 1], 4)]


def summarise(rows: list[dict], rng: random.Random) -> dict:
    hit = [r["hit5"] for r in rows]
    rr = [r["rr10"] for r in rows]
    return {
        "n": len(rows),
        "hit5": round(sum(hit) / len(hit), 4) if hit else None,
        "hit5_ci95": ci(hit, rng),
        "mrr10": round(sum(rr) / len(rr), 4) if rr else None,
        "mrr10_ci95": ci(rr, rng),
    }


def sweep(pos: list[float], neg: list[float]) -> dict:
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


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()

    payload = args.questions.read_bytes()
    data = json.loads(payload)
    traces = {
        t["id"]: t
        for t in map(json.loads, (args.run / "trace.jsonl").read_text("utf-8").splitlines())
    }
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
            "top_cosine": traces[q["id"]]["top_cosine"],
        }
        answerable.append(row)
        if not row["hit5"]:
            # Earliest layer with evidence of failure that the trace alone can show;
            # extract/chunk must be confirmed by reading the chunks (see REPORT).
            layer = "rank" if rank is not None else "retrieve"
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
    pos_all = [r["top_cosine"] for r in answerable]
    neg_all = [n["top_cosine"] for n in negatives]
    pos_v = [r["top_cosine"] for r in answerable if r["verified"]]
    neg_v = [n["top_cosine"] for n in negatives if n["verified"]]
    summary = {
        "dataset_sha256": hashlib.sha256(payload).hexdigest(),
        "bootstrap": {"unit": "question", "resamples": BOOTSTRAP, "seed": SEED},
        "metrics": {name: summarise(rows, rng) for name, rows in slices.items()},
        "layers": {
            layer: sum(m["auto_layer"] == layer for m in misses) for layer in ("rank", "retrieve")
        },
        "threshold_all": sweep(pos_all, neg_all),
        "threshold_verified_only": sweep(pos_v, neg_v),
        "negatives": negatives,
        "positive_cosine_range": [min(pos_all), max(pos_all)],
    }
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
