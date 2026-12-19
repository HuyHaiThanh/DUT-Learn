"""Lock-script checks on synthetic sets; the real test questions never enter the repository."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import lock_test_set as lock  # noqa: E402

MANIFEST = Path(__file__).with_name("manifest.json")
TEST_CHAPTER = json.loads(MANIFEST.read_text(encoding="utf-8"))["test"][0]
PAGE = TEST_CHAPTER["pdf_pages"][0]


def question(qid="Q1", text="Kiểu dữ liệu số nguyên lưu được giá trị nào?", **changes):
    item = {"id": qid, "question": text, "accepted_pages": [PAGE], "author": "llm-assisted"}
    return {**item, "verified": True, **changes}


def hints(**changes):
    cases = [
        {
            "id": f"c{i}",
            "chapter": TEST_CHAPTER["chapter"],
            "requests": ["a"] * n,
            "solution_signal": "x",
        }
        for i, n in enumerate([1] * 5 + [3] * 5)
    ]
    return {"verified": True, "cases": cases, **changes}


def eg(**changes):
    item = {"id": "G1", "question": "x?", "accepted_pages": [PAGE], "answerable": True}
    return {"e_g": [{**item, "key_points": ["ý"], "verified": True, **changes}]}


def run(tmp_path, questions, hint_set, dev=None, *extra, eg_set=None):
    paths = {}
    for name, data in {
        "q": questions,
        "h": hint_set,
        "g": eg_set or eg(),
        "d": dev or {"e_r": [], "unanswerable": []},
    }.items():
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    argv = ["--questions", str(paths["q"]), "--hints", str(paths["h"]), "--eg", str(paths["g"])]
    argv += ["--dev", str(paths["d"])]
    argv += ["--manifest", str(MANIFEST), "--lock", str(tmp_path / "lock.json"), *extra]
    return lock.main(argv), paths


def test_a_verified_set_is_locked_with_hashes_and_no_question_text(tmp_path, capsys):
    data = {
        "e_r": [question()],
        "unanswerable": [question("U1", "Python là gì?", accepted_pages=None)],
    }
    code, paths = run(tmp_path, data, hints(), None, "--write")
    assert code == 0
    record = json.loads((tmp_path / "lock.json").read_text(encoding="utf-8"))
    assert record["questions"]["sha256"] == lock.sha256(paths["q"])
    assert record["hints"]["sha256"] == lock.sha256(paths["h"])
    assert record["eg"]["sha256"] == lock.sha256(paths["g"]) and record["eg"]["answerable"] == 1
    assert record["questions"]["e_r"] == 1 and record["questions"]["unanswerable"] == 1
    assert "Kiểu dữ liệu" not in json.dumps(record, ensure_ascii=False)
    # A second lock never overwrites the first.
    assert run(tmp_path, data, hints(), None, "--write")[0] == 1
    assert "đã tồn tại" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"e_r": [question(verified=False)]}, "chưa verified"),
        ({"e_r": [question(accepted_pages=[1])]}, "không thuộc chương test"),
        ({"e_r": [question(), question()]}, "id trùng"),
        ({"e_r": [question(author="claude")]}, "author"),
        ({"e_r": []}, "Không có câu E-R"),
    ],
)
def test_an_unready_set_is_not_locked(tmp_path, capsys, data, message):
    code, _ = run(tmp_path, data, hints(), None, "--write")
    assert code == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "lock.json").exists()


def test_a_near_duplicate_of_a_dev_question_is_rejected(tmp_path, capsys):
    dev = {"e_r": [{"question": "Kiểu dữ liệu số nguyên lưu được những giá trị nào?"}]}
    code, _ = run(tmp_path, {"e_r": [question()]}, hints(), dev)
    assert code == 1
    assert "gần trùng câu dev" in capsys.readouterr().err


@pytest.mark.parametrize(
    "hint_set",
    [
        hints(verified=False),
        hints(cases=hints()["cases"][:9]),
        {**hints(), "cases": [{**c, "chapter": "Chương V"} for c in hints()["cases"]]},
    ],
)
def test_hint_cases_must_be_verified_ten_and_from_test_chapters(tmp_path, hint_set):
    assert run(tmp_path, {"e_r": [question()]}, hint_set)[0] == 1


@pytest.mark.parametrize(
    ("eg_set", "message"),
    [
        (eg(verified=False), "chưa verified"),
        (eg(key_points=[]), "cần accepted_pages và key_points"),
        (eg(accepted_pages=[1]), "không thuộc chương test"),
        (eg(answerable=False), "không có trang/key_points"),
        (eg(answerable=None), "thiếu answerable"),
        ({"e_g": []}, "trống"),
    ],
)
def test_an_unready_eg_set_is_not_locked(tmp_path, capsys, eg_set, message):
    assert run(tmp_path, {"e_r": [question()]}, hints(), None, "--write", eg_set=eg_set)[0] == 1
    assert message in capsys.readouterr().err
