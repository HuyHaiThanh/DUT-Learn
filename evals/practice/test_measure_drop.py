"""Offline checks of the drop classifier; these do not measure real model quality."""

import json

import pytest
from measure_drop import classify, dev_pages, passage_refs, spread


def draft(options, explanation="Vì đoạn nói vậy.", answer=0):
    return json.dumps(
        {"cau_hoi": "Câu hỏi?", "lua_chon": options, "dap_an": answer, "giai_thich": explanation},
        ensure_ascii=False,
    )


META = "Học xong chương này, sinh viên sẽ nắm gì?"
GOOD = ["Biến cục bộ", "Biến toàn cục", "Hằng số", "Con trỏ hàm"]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (draft(GOOD), "kept"),
        ("KHONG_DU_CAN_CU", "insufficient"),
        ("Đây là câu hỏi của bạn", "not_json"),
        ("{hỏng", "not_json"),
        (draft(GOOD, explanation="Phương án 2 đúng vì đoạn nói vậy."), "explanation_position_ref"),
        (draft([*GOOD[:3], "Đáp án B"]), "option_position_ref"),
        (draft([*GOOD[:3], "Tất cả các phương án trên"]), "option_cross_ref"),
        (draft([*GOOD[:3], "A và B đều đúng"]), "option_letter_combo"),
        (
                draft(["Biến cục bộ và hằng số", "Hằng số, biến cục bộ", "Biến toàn cục", "Hằng"]),
                "duplicate_options",
            ),
        (draft(GOOD, answer=7), "schema"),
        (draft(GOOD).replace("Câu hỏi?", META), "objectives_stem"),
        (json.dumps({"cau_hoi": "x", "lua_chon": "abc"}), "schema"),
    ],
)
def test_classify_names_the_rejecting_check(text, reason):
    assert classify(text) == reason


def test_spread_keeps_order_and_count():
    assert spread(list(range(10)), 4) == [0, 2, 5, 7]
    assert spread([1, 2], 5) == [1, 2]


def test_dev_pages_exclude_test_chapters():
    pages = dev_pages()
    assert {5, 20, 99, 115, 176} <= pages
    assert not pages & {30, 47, 62, 98, 116, 131, 151, 177, 194}


def test_passage_refs_only_on_kept_drafts():
    assert passage_refs(draft(GOOD)) == (False, False)
    stem = json.loads(draft(GOOD))
    # The parser already renames "theo đoạn học liệu"; what it misses is still counted.
    stem["cau_hoi"] = "Theo đoạn học liệu, biến nào?"
    stem["giai_thich"] = "Như đoạn này nói rõ."
    assert passage_refs(json.dumps(stem, ensure_ascii=False)) == (False, True)
    stem["giai_thich"] = "Trong đoạn mã trên, p là con trỏ."
    assert passage_refs(json.dumps(stem, ensure_ascii=False)) == (False, False)
    assert passage_refs("KHONG_DU_CAN_CU") == (False, False)
