"""Offline checks of the drop classifier; these do not measure real model quality."""

import json

import pytest
from measure_drop import classify, spread


def draft(options, explanation="Vì đoạn nói vậy.", answer=0):
    return json.dumps(
        {"cau_hoi": "Câu hỏi?", "lua_chon": options, "dap_an": answer, "giai_thich": explanation},
        ensure_ascii=False,
    )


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
        (draft([*GOOD[:3], "cục bộ Biến"]), "duplicate_options"),
        (draft(GOOD, answer=7), "schema"),
        (json.dumps({"cau_hoi": "x", "lua_chon": "abc"}), "schema"),
    ],
)
def test_classify_names_the_rejecting_check(text, reason):
    assert classify(text) == reason


def test_spread_keeps_order_and_count():
    assert spread(list(range(10)), 4) == [0, 2, 5, 7]
    assert spread([1, 2], 5) == [1, 2]
