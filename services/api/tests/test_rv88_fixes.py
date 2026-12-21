"""RV88: fixes found while recording the role walkthroughs (21/12/2026)."""

import fitz
import pytest
from test_materials import account, class_id, publish, upload
from test_materials import material_db as material_db

from app.ingest import queue
from app.ingest.extract import extract_pdf
from app.ingest.formats import source_format


def slide_pdf() -> bytes:
    document = fitz.open()
    page = document.new_page()
    # A converted slide: each bullet glyph is its own line, far left of its text.
    for row, text in enumerate(["Quay lui", "•", "Thu tung lua chon", "  •  ", "-", "Lui lai"]):
        page.insert_text((72, 72 + 20 * row), text, fontname="helv")
    return document.tobytes()


def test_bullet_only_lines_are_dropped_and_offsets_stay_consistent():
    page = extract_pdf(slide_pdf()).pages[0]
    assert [line.text for line in page.lines] == ["Quay lui", "Thu tung lua chon", "Lui lai"]
    for line in page.lines:
        assert page.text[line.start : line.end] == line.text


def test_a_bullet_with_text_stays():
    document = fitz.open()
    document.new_page().insert_text((72, 72), "• Thu tung lua chon", fontname="helv")
    page = extract_pdf(document.tobytes()).pages[0]
    assert page.lines[0].text.endswith("Thu tung lua chon")


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("OOP3.pptx", "slides"),
        ("De cuong.DOCX", "document"),
        ("Stack.cpp", "code"),
        ("lab.ipynb", "notebook"),
        ("notes.md", "markdown"),
        ("readme.txt", "text"),
        ("giao-trinh.pdf", "pdf"),
        (None, None),
        ("noextension", None),
    ],
)
def test_source_format(filename, expected):
    assert source_format(filename) == expected


def test_material_lists_show_the_uploaded_format(db_client, material_db, monkeypatch):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)
    account(db_client, material_db)
    result = upload(db_client, material_db, "Stack.cpp", b"int main() { return 0; }")
    assert result.status_code == 201, result.text
    lecturer = db_client.get(f"/api/classes/{class_id(material_db)}/materials").json()
    assert lecturer[0]["source_format"] == "code"
    publish(material_db, result.json())
    account(db_client, material_db, "sv1")
    student = db_client.get(f"/api/classes/{class_id(material_db)}/materials").json()
    assert [m["source_format"] for m in student] == ["code"]
