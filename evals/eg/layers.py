"""Earliest failing layer for each graded E-G item (RG3, plan K8).

Joins the graded items of one configuration (blind.py score → items.jsonl) with the E-R
retrieval trace of the same configuration over the same question ids (trace.jsonl from
python -m app.rag.retriever --out), then labels each answerable failure and each
unanswerable question that was answered:

  retrieve   no relevant chunk in the traced top-10
  rank       relevant chunk in the top-10 but below the prompt's k
  rerank     reranked trace (candidate_spans): retrieval had a relevant chunk within
             k (or among the candidates, when none is left in the top-10) and the
             reranker moved it below k
  threshold  unanswerable question that passed the evidence gate and was answered,
             or answerable question refused although a relevant chunk was within k
  generate   relevant chunk within k, answered, but scored 0–2
  cite       scored 3–4 but its citations do not fully support it
  unknown    no trace for the id

Run from the repository root:
  python evals/eg/layers.py --questions <eg.json> --items <sheet dir>/items.jsonl \
      --config hybrid --trace <evals/runs/ER-RUN> [--prompt-k 5]
"""

import argparse
import json
import sys
from collections import Counter
from io import TextIOWrapper
from pathlib import Path

LAYERS = ("retrieve", "rank", "rerank", "threshold", "generate", "cite", "unknown")


def first_rank(hits: list[dict], accepted: list[int], limit: int = 10) -> int | None:
    # Same rule as app.rag.retriever.first_relevant_rank (RV13), kept import-free so this
    # script runs from the repository root without the API package.
    for rank, hit in enumerate(hits[:limit], 1):
        if any(hit["page_index"] + 1 <= p <= hit["page_index_end"] + 1 for p in accepted):
            return rank
    return None


def label(question: dict, item: dict, trace: dict | None, prompt_k: int) -> str | None:
    """The earliest failing layer, or None when the item did not fail."""
    if not question["answerable"]:
        return "threshold" if not item["refused"] else None
    if item["correct"] >= 3 and (item["refused"] or item["support"] in ("có", None)):
        return None
    if trace is None:
        return "unknown"
    accepted = question["accepted_pages"]
    rank = first_rank(trace["hits"], accepted)
    # Reranked traces (RG2) list every candidate's span in retrieval order.
    spans = trace.get("candidate_spans")
    before = (
        first_rank([{"page_index": a, "page_index_end": b} for a, b in spans], accepted, len(spans))
        if spans
        else None
    )
    if rank is None:
        # The reranker had a relevant candidate and pushed it out of the top 10.
        return "rerank" if before is not None else "retrieve"
    if rank > prompt_k:
        # Rerank is to blame only when retrieval alone had put it within prompt_k.
        return "rerank" if before is not None and before <= prompt_k else "rank"
    if item["refused"]:
        return "threshold"
    if item["correct"] <= 2:
        return "generate"
    return "cite"


def trace_label(run: dict) -> str | None:
    """The configuration label of an E-R run.json, as the API reports it (config_label)."""
    if not run.get("retriever"):
        return None
    return (
        run["retriever"]
        + ("+ctx" if run.get("chunk_context") else "")
        + ("+rerank" if run.get("reranker") else "")
    )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--items", type=Path, required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--prompt-k", type=int, default=5)
    args = parser.parse_args(argv)
    questions = {q["id"]: q for q in json.loads(args.questions.read_text("utf-8"))["e_g"]}
    items = [
        row
        for row in map(json.loads, args.items.read_text("utf-8").splitlines())
        if row["config"] == args.config
    ]
    if not items:
        parser.error(f"items.jsonl không có cấu hình {args.config}")
    traces = {
        row["id"]: row
        for row in map(json.loads, (args.trace / "trace.jsonl").read_text("utf-8").splitlines())
    }
    run = args.trace / "run.json"
    traced_config = trace_label(json.loads(run.read_text("utf-8"))) if run.exists() else None
    if traced_config is not None and traced_config != args.config:
        parser.error(f"Trace là của cấu hình {traced_config}, không phải {args.config}")
    rows = []
    for item in items:
        layer = label(questions[item["id"]], item, traces.get(item["id"]), args.prompt_k)
        if layer is not None:
            rows.append({"id": item["id"], "layer": layer, "note": item.get("note", "")})
    counts = Counter(row["layer"] for row in rows)
    result = {
        "config": args.config,
        "items": len(items),
        "failures": len(rows),
        "layers": {name: counts.get(name, 0) for name in LAYERS},
        "missing_trace": sorted(i["id"] for i in items if i["id"] not in traces),
        "rows": rows,
    }
    out = args.items.parent / f"layers-{args.config}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(
        json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=1)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
