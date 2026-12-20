import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("er_analyze", Path(__file__).with_name("analyze.py"))
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)


def test_chunk_rank_examples():
    def span(a, b):
        return {"page_index": a, "page_index_end": b}

    assert analyze.first_rank([span(0, 1)] + [span(2, 2)] * 8 + [span(9, 9)], [10]) == 10
    assert analyze.first_rank([span(0, 0)] * 4 + [span(9, 9)], [10]) == 5
    assert analyze.first_rank([], [1]) is None


def test_empty_score_sweep():
    assert analyze.sweep([None], [0.2])["threshold"] is None


def test_paired_self_comparison():
    rows = [{"id": "p", "rank": 5, "hit5": 1.0, "rr10": 0.2, "cp5": 0.2}]
    result = analyze.compare_rows(rows, {"p": rows[0]}, analyze.random.Random(42))
    assert result["hit5"]["diff_ci95"] == [0, 0]
    assert result["mrr10"]["diff"] == 0
    assert result["cp5"]["diff"] == 0


def test_cp5_is_rank_weighted():
    def span(a):
        return {"page_index": a, "page_index_end": a}

    assert analyze.cp5([span(2), span(0), span(2)], [3]) == (1 + 2 / 3) / 2
    assert analyze.cp5([span(0)] * 5 + [span(2)], [3]) == 0.0


import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402

import pytest  # noqa: E402

DATA = {
    "e_r": [
        {"id": "a1", "question": "PRIVATE Q1", "accepted_pages": [3], "verified": True},
        {"id": "a2", "question": "PRIVATE Q2", "accepted_pages": [7], "verified": False},
    ],
    "unanswerable": [{"id": "n1", "question": "PRIVATE N1", "verified": True}],
}


def hit(page, end=None):
    return {"page_index": page - 1, "page_index_end": (end or page) - 1, "version_id": "v1"}


def write_run(path, data_hash, hits, *, hash_file="run.json"):
    path.mkdir(parents=True, exist_ok=True)
    rows = [
        {"id": qid, "top_cosine": (0.9 - 0.1 * i) if h else None, "hits": h}
        for i, (qid, h) in enumerate(hits.items())
    ]
    (path / "trace.jsonl").write_text("\n".join(json.dumps(r) for r in rows), "utf-8")
    if hash_file:
        (path / hash_file).write_text(json.dumps({"dataset_sha256": data_hash}), "utf-8")
    return path


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "dev.json"
    path.write_text(json.dumps(DATA), "utf-8")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["analyze.py", *map(str, args)])
    analyze.main()


GOOD = {"a1": [hit(1), hit(2, 3)], "a2": [hit(7)], "n1": [hit(9)]}


def test_summary_records_metric_and_hashes(tmp_path, dataset, monkeypatch, capsys):
    questions, digest = dataset
    run = write_run(tmp_path / "run", digest, GOOD)
    run_cli(monkeypatch, "--questions", questions, "--run", run)
    summary = json.loads((run / "summary.json").read_text("utf-8"))
    assert summary["metric"]["unit"] == "chunk"
    assert summary["dataset_sha256"] == summary["trace_dataset_sha256"] == digest
    assert summary["metrics"]["all"]["hit5"] == 1.0
    assert summary["metrics"]["all"]["mrr10"] == 0.75  # ranks 2 and 1
    assert "PRIVATE" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "hits",
    [
        {"a1": GOOD["a1"], "n1": GOOD["n1"]},  # missing a2
        {**GOOD, "x9": [hit(1)]},  # extra id
    ],
)
def test_trace_ids_must_match_questions(tmp_path, dataset, monkeypatch, capsys, hits):
    questions, digest = dataset
    run = write_run(tmp_path / "run", digest, hits)
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--questions", questions, "--run", run)
    assert exc.value.code == 2
    assert "không khớp" in capsys.readouterr().err
    assert not (run / "summary.json").exists()


def test_duplicate_trace_id_is_rejected(tmp_path, dataset, monkeypatch):
    questions, digest = dataset
    run = write_run(tmp_path / "run", digest, GOOD)
    with (run / "trace.jsonl").open("a", encoding="utf-8") as stream:
        stream.write("\n" + json.dumps({"id": "a1", "top_cosine": 0.5, "hits": []}))
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--questions", questions, "--run", run)
    assert exc.value.code == 2


@pytest.mark.parametrize("hash_file", ["run.json", "thresholds.json"])
def test_hash_mismatch_needs_relabel(tmp_path, dataset, monkeypatch, hash_file):
    questions, digest = dataset
    run = write_run(tmp_path / "run", "0" * 64, GOOD, hash_file=hash_file)
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--questions", questions, "--run", run)
    assert exc.value.code == 2
    run_cli(monkeypatch, "--questions", questions, "--run", run, "--relabel")
    summary = json.loads((run / "summary.json").read_text("utf-8"))
    assert summary["dataset_sha256"] == digest and summary["trace_dataset_sha256"] == "0" * 64


def test_missing_run_hash_warns(tmp_path, dataset, monkeypatch, capsys):
    questions, _ = dataset
    run = write_run(tmp_path / "run", None, GOOD, hash_file=None)
    run_cli(monkeypatch, "--questions", questions, "--run", run)
    assert "Cảnh báo" in capsys.readouterr().err
    assert json.loads((run / "summary.json").read_text("utf-8"))["trace_dataset_sha256"] is None


def test_query_without_hits_does_not_crash(tmp_path, dataset, monkeypatch):
    questions, digest = dataset
    run = write_run(tmp_path / "run", digest, {**GOOD, "a2": []})
    run_cli(monkeypatch, "--questions", questions, "--run", run)
    summary = json.loads((run / "summary.json").read_text("utf-8"))
    assert summary["no_hits"] == {"answerable": 1, "unanswerable": 0}
    assert summary["metrics"]["all"]["hit5"] == 0.5
    assert summary["layers"]["retrieve"] == 1
    assert summary["threshold_all"]["threshold"] is None
    assert "top_cosine=null" in summary["threshold_all"]["warning"]
    assert summary["positive_cosine_range"] == [0.9, 0.9]


def test_compare_is_paired_and_checks_inputs(tmp_path, dataset, monkeypatch):
    questions, digest = dataset
    run = write_run(tmp_path / "a", digest, GOOD)
    worse = write_run(tmp_path / "b", digest, {**GOOD, "a1": [hit(9)] * 5 + [hit(3)]})
    run_cli(monkeypatch, "--questions", questions, "--run", run, "--compare", worse)
    comparison = json.loads((run / "compare.json").read_text("utf-8"))["all"]
    assert comparison["n"] == 2 and comparison["wins"] == 1 and comparison["ties"] == 1
    assert comparison["hit5"] == {
        "a": 1.0,
        "b": 0.5,
        "diff": 0.5,
        "diff_ci95": [0.0, 1.0],
        "mcnemar": {"only_a": 1, "only_b": 0, "discordant": 1, "p_value": 1.0},
    }
    run_cli(monkeypatch, "--questions", questions, "--run", run, "--compare", run)
    self_cmp = json.loads((run / "compare.json").read_text("utf-8"))["all"]
    assert self_cmp["mrr10"]["diff"] == 0 and self_cmp["mrr10"]["diff_ci95"] == [0, 0]
    other_ids = write_run(tmp_path / "c", digest, {"a1": GOOD["a1"], "n1": GOOD["n1"]})
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--questions", questions, "--run", run, "--compare", other_ids)
    assert exc.value.code == 2
    other_hash = write_run(tmp_path / "d", "1" * 64, GOOD)
    with pytest.raises(SystemExit) as exc:
        run_cli(
            monkeypatch,
            "--questions",
            questions,
            "--run",
            run,
            "--compare",
            other_hash,
            "--relabel",
        )
    assert exc.value.code == 2


def test_rerank_trace_sweeps_top_score_and_reports_cosine(tmp_path, dataset, monkeypatch):
    questions, digest = dataset
    run = write_run(tmp_path / "run", digest, GOOD)
    rows = [json.loads(line) for line in (run / "trace.jsonl").read_text("utf-8").splitlines()]
    # Cosines are 0.9/0.8/0.7; the chosen thresholds show which score each sweep read.
    scores = {"a1": 0.95, "a2": 0.6, "n1": 0.1}
    for row in rows:
        row.update(gate_kind="rerank", top_score=scores[row["id"]])
    (run / "trace.jsonl").write_text("\n".join(json.dumps(r) for r in rows), "utf-8")
    run_cli(monkeypatch, "--questions", questions, "--run", run)
    summary = json.loads((run / "summary.json").read_text("utf-8"))
    assert summary["gate_kind"] == "rerank"
    assert summary["threshold_all"]["auroc"] == 1.0
    assert summary["threshold_all"]["threshold"] == 0.6
    assert summary["threshold_all_cosine"]["auroc"] == 1.0
    assert summary["threshold_all_cosine"]["threshold"] == 0.8
    assert summary["positive_cosine_range"] == [0.8, 0.9]


def test_miss_layer_blames_rerank_only_with_candidate_evidence():
    assert analyze.candidate_rank([[0, 0], [9, 9]], [10]) == 2
    assert analyze.candidate_rank(None, [10]) is None
    assert analyze.miss_layer(None, None) == "retrieve"
    assert analyze.miss_layer(None, 12) == "rerank"  # reranker dropped it from the top 10
    assert analyze.miss_layer(7, 3) == "rerank"
    assert analyze.miss_layer(7, 6) == "rank"
    assert analyze.miss_layer(7, None) == "rank"


def test_compare_reports_exact_mcnemar_on_hit5():
    """RV85: plan K7 makes exact McNemar on Hit@5 the main paired test."""
    def row(i, hit):
        return {"id": f"q{i}", "rank": 1 if hit else None, "hit5": float(hit), "rr10": 0, "cp5": 0}

    a = [row(i, i < 6) for i in range(8)]
    b = {f"q{i}": row(i, i in (0, 7)) for i in range(8)}
    test = analyze.compare_rows(a, b, analyze.random.Random(42))["hit5"]["mcnemar"]
    # q1..q5 only in a, q7 only in b: 6 discordant, p = 2 * P(X <= 1 | n=6) = 2 * 7/64.
    assert (test["only_a"], test["only_b"], test["discordant"]) == (5, 1, 6)
    assert test["p_value"] == round(14 / 64, 6)
