import json

import layers
import pytest
import to_er

ANSWERABLE = {"id": "G", "answerable": True, "accepted_pages": [10]}
UNANSWERABLE = {"id": "N", "answerable": False}


def item(correct=3, refused=False, support="có"):
    return {"correct": correct, "refused": refused, "support": None if refused else support}


def trace(*pages, before=None):
    """Final hits on the given pages; before = candidate pages in retrieval order (RG2)."""
    result = {
        "hits": [
            {
                "page_index": p - 1,
                "page_index_end": p - 1,
                "rerank_score": 0.5 if before else None,
            }
            for p in pages
        ]
    }
    if before:
        result["candidate_spans"] = [[p - 1, p - 1] for p in before]
    return result


@pytest.mark.parametrize(
    ("question", "graded", "traced", "expected"),
    [
        (ANSWERABLE, item(4), trace(10), None),
        (ANSWERABLE, item(1), trace(1, 2, 3), "retrieve"),
        (ANSWERABLE, item(1), trace(1, 2, 3, 4, 5, 10), "rank"),
        # Reranked: blame the reranker only when retrieval had the page within k.
        (ANSWERABLE, item(1), trace(1, 2, 3, 4, 5, 10, before=[10, 1, 2]), "rerank"),
        (ANSWERABLE, item(1), trace(1, 2, 3, 4, 5, 10, before=[1, 2, 3, 4, 5, 6, 10]), "rank"),
        (ANSWERABLE, item(1), trace(1, 2, 3, before=[4, 10, 1, 2, 3]), "rerank"),
        (ANSWERABLE, item(1), trace(1, 2, 3, before=[1, 2, 3]), "retrieve"),
        (ANSWERABLE, item(0, refused=True), trace(10), "threshold"),
        (ANSWERABLE, item(2), trace(10), "generate"),
        (ANSWERABLE, item(4, support="một phần"), trace(10), "cite"),
        (ANSWERABLE, item(4, support="không có trích dẫn"), trace(10), "cite"),
        (ANSWERABLE, item(1), None, "unknown"),
        (UNANSWERABLE, item(None, refused=True), trace(10), None),
        (UNANSWERABLE, item(None), trace(10), "threshold"),
    ],
)
def test_earliest_failing_layer(question, graded, traced, expected):
    assert layers.label(question, graded, traced, 5) == expected


def test_cli_counts_one_configuration(tmp_path, capsys):
    questions = tmp_path / "eg.json"
    questions.write_text(
        json.dumps({"e_g": [{**ANSWERABLE, "question": "q"}, {**UNANSWERABLE, "question": "n"}]}),
        "utf-8",
    )
    rows = [
        {"id": "G", "config": "hybrid", **item(1), "note": "thiếu ý"},
        {"id": "N", "config": "hybrid", **item(None)},
        {"id": "G", "config": "dense", **item(4)},
    ]
    items = tmp_path / "items.jsonl"
    items.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8")
    run = tmp_path / "er"
    run.mkdir()
    (run / "trace.jsonl").write_text(json.dumps({"id": "G", **trace(1, 2)}), "utf-8")
    (run / "run.json").write_text(json.dumps({"retriever": "hybrid"}), "utf-8")
    args = ["--questions", str(questions), "--items", str(items), "--trace", str(run)]
    assert layers.main([*args, "--config", "hybrid"]) == 0
    result = json.loads((tmp_path / "layers-hybrid.json").read_text("utf-8"))
    assert result["items"] == 2 and result["layers"]["retrieve"] == 1
    assert result["layers"]["threshold"] == 1 and result["missing_trace"] == ["N"]
    with pytest.raises(SystemExit):
        layers.main([*args, "--config", "dense"])  # trace belongs to hybrid
    rows.append({"id": "G", "config": "hybrid+ctx", **item(1)})
    items.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8")
    with pytest.raises(SystemExit):
        layers.main([*args, "--config", "hybrid+ctx"])  # a plain hybrid trace
    (run / "run.json").write_text(json.dumps({"retriever": "hybrid", "chunk_context": True}))
    assert layers.main([*args, "--config", "hybrid+ctx"]) == 0
    with pytest.raises(SystemExit):
        layers.main([*args, "--config", "hybrid"])  # the trace ran with +ctx
    capsys.readouterr()


def test_trace_label_matches_config_label():
    assert layers.trace_label({"retriever": "dense"}) == "dense"
    run = {"retriever": "hybrid", "chunk_context": True, "reranker": "BAAI/bge-reranker-v2-m3"}
    assert layers.trace_label(run) == "hybrid+ctx+rerank"
    assert layers.trace_label({}) is None


def test_to_er_splits_answerable():
    data = {
        "e_g": [
            {
                "id": "G",
                "question": "q",
                "answerable": True,
                "accepted_pages": [3],
                "key_points": ["a"],
            },
            {"id": "N", "question": "n", "answerable": False},
        ]
    }
    assert to_er.convert(data) == {
        "e_r": [{"id": "G", "question": "q", "accepted_pages": [3]}],
        "unanswerable": [{"id": "N", "question": "n"}],
    }
