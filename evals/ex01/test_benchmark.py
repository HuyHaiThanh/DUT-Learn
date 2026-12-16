import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("benchmark", Path(__file__).with_name("benchmark.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def test_summary():
    rows = [
        dict(ok=True, warm=True, total_s=2, gen_tok_per_s=None),
        dict(ok=True, warm=True, total_s=4, gen_tok_per_s=10),
        dict(ok=False, warm=True, total_s=100, gen_tok_per_s=0),
    ]
    result = b.summarize(rows)
    assert result["n_failed"] == 1
    assert result["warm_p95_total_s"] == 4
    assert result["warm_mean_tok_per_s"] == 10
    assert b.summarize([])["warm_mean_tok_per_s"] is None


def test_sampler():
    values = iter([2, None, 9, 3])
    sampler = b.GPUSampler(measure=lambda: next(values))
    for _ in range(4):
        sampler.sample()
    assert max(sampler.samples) == 9
    assert len(sampler.samples) == 3


class _Stream:
    def __init__(self, lines):
        self.lines = [__import__("json").dumps(x).encode() for x in lines]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_lines(self):
        return iter(self.lines)


def _patch_stream(monkeypatch, lines):
    monkeypatch.setattr(b.requests, "post", lambda *a, **k: _Stream(lines))


def test_stream_error_marks_failed(monkeypatch):
    _patch_stream(monkeypatch, [{"message": {"content": "partial"}}, {"error": "model crashed"}])
    result = b.safe_ask({"question": "q", "passages": ["p"]})
    assert result["ok"] is False and "model crashed" in result["error"]


def test_stream_without_done_marks_failed(monkeypatch):
    _patch_stream(monkeypatch, [{"message": {"content": "partial"}, "done": False}])
    assert b.safe_ask({"question": "q", "passages": ["p"]})["ok"] is False


def test_complete_stream_is_ok(monkeypatch):
    _patch_stream(
        monkeypatch,
        [
            {"message": {"content": "Trả lời [1]"}, "done": False},
            {"message": {"content": ""}, "done": True, "eval_count": 20, "eval_duration": 10**9},
        ],
    )
    result = b.safe_ask({"question": "q", "passages": ["p"]})
    assert result["ok"] is True and result["answer"] == "Trả lời [1]"
    assert result["gen_tok_per_s"] == 20.0


def test_summary_without_ok_runs_has_no_division_error():
    result = b.summarize([dict(ok=False, warm=False), dict(ok=False, warm=True)])
    assert result["n_ok"] == 0 and result["warm_p50_total_s"] is None
    assert result["cold_first_total_s"] is None
