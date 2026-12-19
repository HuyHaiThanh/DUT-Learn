"""Offline runner checks with a mocked HTTP API; these do not measure model quality."""

import hashlib
import json

import httpx
import pytest
import run_eg

ITEMS = [
    {
        "id": "G01",
        "question": "Con trỏ là gì?",
        "answerable": True,
        "accepted_pages": [3],
        "key_points": ["địa chỉ"],
    },
    {"id": "N01", "question": "Docker là gì?", "answerable": False},
    {
        "id": "G02",
        "question": "Mảng là gì?",
        "answerable": True,
        "accepted_pages": [4],
        "key_points": ["dãy"],
    },
]


def client(handler):
    return httpx.Client(
        base_url="http://offline.invalid",
        transport=httpx.MockTransport(handler),
        headers={"X-DUT-CSRF": "1"},
    )


def test_load_questions_validates_items(tmp_path):
    path = tmp_path / "eg.json"
    path.write_text(json.dumps({"e_g": ITEMS}, ensure_ascii=False), "utf-8")
    assert [i["id"] for i in run_eg.load_questions(path)] == ["G01", "N01", "G02"]
    bad = [{**ITEMS[0], "key_points": []}]
    path.write_text(json.dumps({"e_g": bad}), "utf-8")
    with pytest.raises(ValueError, match="key_points"):
        run_eg.load_questions(path)
    path.write_text(json.dumps({"e_g": [ITEMS[0], ITEMS[0]]}), "utf-8")
    with pytest.raises(ValueError, match="trùng"):
        run_eg.load_questions(path)


def test_test_split_needs_matching_lock(tmp_path):
    path, lock = tmp_path / "eg_test_v1.json", tmp_path / "test_lock.json"
    path.write_text(json.dumps({"e_g": ITEMS}), "utf-8")
    with pytest.raises(ValueError, match="chưa có"):
        run_eg.check_locked(path, lock)
    lock.write_text(
        json.dumps({"eg": {"sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}), "utf-8"
    )
    run_eg.check_locked(path, lock)
    path.write_text(json.dumps({"e_g": ITEMS[:1]}), "utf-8")
    with pytest.raises(ValueError, match="khác bản đã khóa"):
        run_eg.check_locked(path, lock)


def test_answer_mode_records_errors_without_retry(tmp_path):
    calls = []

    def handle(request):
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload["mode"] == "answer" and "session_id" not in payload
        if len(calls) == 2:
            return httpx.Response(503, headers={"X-Request-ID": "r2"})
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "answer": "Con trỏ lưu địa chỉ [1].",
                "citations": [{"ordinal": 1, "page_index": 2}],
                "limitation": None,
                "retriever": "hybrid",
                "model": "fake",
                "request_id": f"r{len(calls)}",
            },
        )

    with client(handle) as http:
        counts, models = run_eg.run_questions(http, ITEMS, "class", "hybrid", tmp_path)
    assert len(calls) == 3
    assert counts["ok"] == 2 and counts["errors"] == 1 and models == {"fake"}
    rows = [
        json.loads(line) for line in (tmp_path / "answers.jsonl").read_text("utf-8").splitlines()
    ]
    assert rows[1]["status"] == "error" and rows[1]["http_status"] == 503
    assert all("password" not in json.dumps(r) for r in rows)


def test_configuration_mismatch_stops_the_run(tmp_path):
    def handle(request):
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "answer": "x",
                "citations": [],
                "retriever": "dense",
                "model": "m",
            },
        )

    with client(handle) as http, pytest.raises(run_eg.ConfigMismatch):
        run_eg.run_questions(http, ITEMS, "class", "hybrid+ctx", tmp_path)


def test_cli_rejects_bad_config_and_missing_dev_questions(monkeypatch, capsys):
    base = ["--base-url", "http://x", "--class-id", "00000000-0000-0000-0000-000000000001"]
    with pytest.raises(SystemExit):
        run_eg.main([*base, "--config", "Hybrid Ctx", "--prompt-version", "answer-v2"])
    with pytest.raises(SystemExit):
        run_eg.main([*base, "--config", "hybrid", "--prompt-version", "answer-v2"])
    capsys.readouterr()
