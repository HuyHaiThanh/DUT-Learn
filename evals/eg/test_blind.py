import csv
import json

import blind
import pytest

QUESTIONS = {
    "e_g": [
        {
            "id": "G01",
            "question": "Con trỏ là gì?",
            "answerable": True,
            "accepted_pages": [10],
            "key_points": ["lưu địa chỉ"],
            "wording": "paraphrase",
            "code": "no",
        },
        {
            "id": "G02",
            "question": "Viết vòng lặp for?",
            "answerable": True,
            "accepted_pages": [20],
            "key_points": ["khởi tạo", "điều kiện"],
            "wording": "textbook",
            "code": "yes",
        },
        {"id": "N01", "question": "Docker là gì?", "answerable": False},
    ]
}


def write_run(path, config, digest, statuses, model="secret-model"):
    path.mkdir()
    (path / "run.json").write_text(
        json.dumps({"config": config, "questions_sha256": digest, "model": model}), "utf-8"
    )
    rows = [
        {
            "id": qid,
            "status": status,
            "answer": f"trả lời {qid}",
            "citations": [{"ordinal": 1, "page_index": 9, "page_label": None, "excerpt": "x"}],
            "retriever": config,
            "model": model,
            "request_id": f"req-{config}-{qid}",
        }
        for qid, status in statuses.items()
    ]
    (path / "answers.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8"
    )


@pytest.fixture
def setup(tmp_path):
    questions = tmp_path / "eg.json"
    questions.write_text(json.dumps(QUESTIONS, ensure_ascii=False), "utf-8")
    digest = blind.sha256_bytes(questions.read_bytes())
    ok = {"G01": "ok", "G02": "ok", "N01": "ok"}
    write_run(tmp_path / "a", "dense", digest, ok)
    write_run(tmp_path / "b", "hybrid", digest, {**ok, "N01": "insufficient_evidence"})
    return tmp_path, questions, digest


def fill(sheet_dir, grades):
    path = sheet_dir / "sheet.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    key = json.loads((sheet_dir / "key.json").read_text("utf-8"))
    for row in rows:
        item = key["items"][row["ma_muc"]]
        row.update(grades[(item["id"], item["config"])])
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=blind.CONTENT + blind.GRADES)
        writer.writeheader()
        writer.writerows(rows)


GRADES = {
    ("G01", "dense"): {"dung_du": "2", "ho_tro": "một phần", "bia": "0"},
    ("G02", "dense"): {"dung_du": "3", "ho_tro": "có", "bia": "0"},
    ("N01", "dense"): {"dung_du": "", "ho_tro": "không", "bia": "1"},
    ("G01", "hybrid"): {"dung_du": "4", "ho_tro": "có", "bia": "0"},
    ("G02", "hybrid"): {"dung_du": "3", "ho_tro": "có", "bia": "0"},
    ("N01", "hybrid"): {"dung_du": "", "ho_tro": "", "bia": ""},
}


def test_sheet_hides_configuration_and_is_reproducible(setup):
    tmp, questions, _ = setup
    first = blind.make(questions, [tmp / "a", tmp / "b"], 7, tmp / "s1")
    second = blind.make(questions, [tmp / "a", tmp / "b"], 7, tmp / "s2")
    assert first["items"] == second["items"]
    sheet = (tmp / "s1/sheet.csv").read_text("utf-8-sig")
    for leak in ("dense", "hybrid", "secret-model", "req-"):
        assert leak not in sheet
    assert len(first["items"]) == 6
    refused = [c for c, i in first["items"].items() if i["status"] == "insufficient_evidence"]
    assert len(refused) == 1 and "[Trợ giảng từ chối" in sheet


def test_make_rejects_mismatched_runs(setup):
    tmp, questions, digest = setup
    write_run(tmp / "c", "dense+ctx", "other-hash", {"G01": "ok", "G02": "ok", "N01": "ok"})
    with pytest.raises(blind.SheetError, match="tệp câu hỏi khác"):
        blind.make(questions, [tmp / "a", tmp / "c"], 1, tmp / "x")
    write_run(tmp / "d", "dense+rerank", digest, {"G01": "ok", "G02": "error", "N01": "ok"})
    with pytest.raises(blind.SheetError, match="còn câu lỗi"):
        blind.make(questions, [tmp / "d"], 1, tmp / "y")
    with pytest.raises(blind.SheetError, match="Mỗi cấu hình"):
        blind.make(questions, [tmp / "a", tmp / "a"], 1, tmp / "z")


def test_score_unblinds_and_compares(setup):
    tmp, questions, _ = setup
    blind.make(questions, [tmp / "a", tmp / "b"], 7, tmp / "s")
    fill(tmp / "s", GRADES)
    result = blind.score(questions, tmp / "s/sheet.csv", tmp / "s/key.json")
    dense, hybrid = result["metrics"]["dense"]["all"], result["metrics"]["hybrid"]["all"]
    assert dense["correct_mean"] == 2.5 and hybrid["correct_mean"] == 3.5
    assert dense["true_refusal"] == 0.0 and hybrid["true_refusal"] == 1.0
    assert dense["made_up"] == pytest.approx(1 / 3, abs=1e-4)
    assert result["metrics"]["dense"]["paraphrase"]["n_answerable"] == 1
    comparison = result["comparisons"]["dense vs hybrid"]
    assert (comparison["wins"], comparison["losses"], comparison["ties"]) == (0, 1, 1)
    assert comparison["true_refusal_mcnemar"]["only_b"] == 1
    items = (tmp / "s/items.jsonl").read_text("utf-8").splitlines()
    assert len(items) == 6


def test_score_rejects_edited_content_and_bad_grades(setup):
    tmp, questions, _ = setup
    blind.make(questions, [tmp / "a", tmp / "b"], 7, tmp / "s")
    bad = {**GRADES, ("G01", "dense"): {"dung_du": "5", "ho_tro": "có", "bia": "0"}}
    fill(tmp / "s", bad)
    with pytest.raises(blind.SheetError, match="dung_du phải là 0–4"):
        blind.score(questions, tmp / "s/sheet.csv", tmp / "s/key.json")
    fill(tmp / "s", GRADES)
    path = tmp / "s/sheet.csv"
    path.write_text(path.read_text("utf-8-sig").replace("trả lời G01", "đã sửa"), "utf-8-sig")
    with pytest.raises(blind.SheetError, match="Nội dung phiếu"):
        blind.score(questions, path, tmp / "s/key.json")


def test_formula_like_answers_and_semicolon_sheets(setup):
    tmp, questions, digest = setup
    write_run(tmp / "m", "hybrid+ctx", digest, {"G01": "ok", "G02": "ok", "N01": "ok"})
    rows = (tmp / "m/answers.jsonl").read_text("utf-8").replace("trả lời", "- trả lời")
    (tmp / "m/answers.jsonl").write_text(rows, "utf-8")
    blind.make(questions, [tmp / "a", tmp / "m"], 7, tmp / "s")
    path = tmp / "s/sheet.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        cells = [row["tra_loi"] for row in csv.DictReader(stream)]
    assert all(not cell.startswith(blind.FORMULA) for cell in cells)
    assert any(cell.startswith(blind.GUARD + "- trả lời") for cell in cells)
    dense = {(i, c): g for (i, c), g in GRADES.items() if c == "dense"}
    fill(tmp / "s", dense | {(i, "hybrid+ctx"): g for (i, _), g in dense.items()})
    # Re-save as Excel does under a ';' list separator.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=blind.CONTENT + blind.GRADES, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    result = blind.score(questions, path, tmp / "s/key.json")
    assert set(result["metrics"]) == {"dense", "hybrid+ctx"}


def test_agreement_between_two_gradings(setup):
    tmp, questions, _ = setup
    blind.make(questions, [tmp / "a", tmp / "b"], 7, tmp / "s1")
    blind.make(questions, [tmp / "a", tmp / "b"], 99, tmp / "s2")
    fill(tmp / "s1", GRADES)
    regrade = {**GRADES, ("G01", "dense"): {"dung_du": "3", "ho_tro": "một phần", "bia": "0"}}
    fill(tmp / "s2", regrade)
    result = blind.agreement(
        [tmp / "s1/sheet.csv", tmp / "s2/sheet.csv"], [tmp / "s1/key.json", tmp / "s2/key.json"]
    )
    assert result["items"] == 6 and result["correct_exact"] == 0.75
    assert result["disagreements"] == [{"id": "G01", "config": "dense", "a": 2, "b": 3}]
    assert result["support_kappa"] == 1.0
