"""RV91: diacritic restoration never changes the student's words."""

import pytest

from app.rag.fake_llm import FakeLLMClient
from app.rag.llm import LLMUnavailable
from app.tutor.diacritics import looks_unaccented, restore_diacritics


@pytest.mark.parametrize(
    ("typed", "proposal", "expected"),
    [
        ("ham de quy la gi", "Hàm đệ quy là gì?", "hàm đệ quy là gì"),
        ("ham de quy la gi", "Hàm lặp quy là gì", "hàm de quy là gì"),
        ("ham de quy la gi", "Hàm đệ quy là gi", "hàm đệ quy là gì"),
        ("Bien N va n khac nhau gi", "biến n và n khác nhau gì", "Biến N và n khác nhau gì"),
        ("bien gi va bien x la gi", "sai", "bien gi va bien x la gi"),
        ("ham de quy la gi", "Đệ quy là hàm tự gọi chính nó.", "ham de quy la gi"),
        ("lenh  printf dung de lam gi?", "Lệnh printf dùng để làm gì?", None),
    ],
)
def test_words_are_kept(typed, proposal, expected):
    if expected is None:
        expected = "lệnh  printf dùng để làm gì?"
    assert restore_diacritics(typed, FakeLLMClient(proposal)) == expected


@pytest.mark.parametrize(
    "question",
    [
        "Hàm đệ quy là gì?",
        "What is a pointer in C?",
        "int main() { return 0; }",
        "printf scanf",
        "needle",
        "ham de quy la gi\nint x;",
    ],
)
def test_other_questions_do_not_reach_the_model(question):
    llm = FakeLLMClient("unused")
    assert not looks_unaccented(question)
    assert restore_diacritics(question, llm) == question and llm.messages == []


def test_model_failure_keeps_the_question():
    def fail(messages):
        raise LLMUnavailable()

    assert restore_diacritics("ham de quy la gi", FakeLLMClient(fail)) == "ham de quy la gi"
