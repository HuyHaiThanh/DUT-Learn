"""RV58: the material's own table of contents, under the same read rule as page text (I1)."""

import pymupdf
from test_materials import account
from test_materials import material_db as material_db
from test_publish import post, ready

from app.ingest.extract import OutlineEntry, extract_pdf, extract_text

MD = (
    "# Chương 1. Con trỏ\n\nCon trỏ chứa địa chỉ.\n\n## Khai báo\n\n```c\n# not a heading\n"
    "#include <stdio.h>\nint *p;\n```\n\n## Phép toán ###\n\nCộng trừ địa chỉ.\n"
).encode()


def pdf_with_outline() -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for n in range(4):
        doc.new_page().insert_text((72, 72), f"Trang {n + 1}")
    doc.set_toc(
        [[1, "Phần I.Tổng quan", 1], [2, "Chương 1", 2], [2, "Chương 2", 4], [1, "Lạc", -1]]
    )
    data: bytes = doc.tobytes()
    return data


def test_pdf_outline_keeps_targets_inside_the_file():
    outline = extract_pdf(pdf_with_outline()).outline
    assert outline == [
        OutlineEntry(1, "Phần I. Tổng quan", 0),
        OutlineEntry(2, "Chương 1", 1),
        OutlineEntry(2, "Chương 2", 3),
    ]


def test_broken_outline_leaves_the_pages_readable(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("bad outline tree")

    monkeypatch.setattr(pymupdf.Document, "get_toc", broken)
    document = extract_pdf(pdf_with_outline())
    assert document.outline == [] and len(document.pages) == 4


def test_markdown_headings_outside_code_fences():
    outline = extract_text(MD).outline
    assert outline == [
        OutlineEntry(1, "Chương 1. Con trỏ", 0),
        OutlineEntry(2, "Khai báo", 0),
        OutlineEntry(2, "Phép toán", 0),
    ]
    assert extract_text(b"#include <stdio.h>\nint main;\n").outline == []


def test_outline_endpoint_ranges_and_read_rule(db_client, material_db):
    _, version = ready(db_client, material_db, filename="lesson.pdf", content=pdf_with_outline())
    path = f"/api/material-versions/{version.id}/outline"
    account(db_client, material_db, "sv1")
    assert db_client.get(path).status_code == 404  # Not published yet.
    account(db_client, material_db, "gv1")
    response = db_client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["entries"] == [
        {"level": 1, "title": "Phần I. Tổng quan", "page_index": 0, "page_end": 3},
        {"level": 2, "title": "Chương 1", "page_index": 1, "page_end": 2},
        {"level": 2, "title": "Chương 2", "page_index": 3, "page_end": 3},
    ]
    assert post(db_client, version, "publish").status_code == 200
    account(db_client, material_db, "sv1")
    assert db_client.get(path).status_code == 200
    account(db_client, material_db, "sv3")  # Not in this class.
    assert db_client.get(path).status_code == 404
    account(db_client, material_db, "gv2")  # Lecturer of another class.
    assert db_client.get(path).status_code == 404
    account(db_client, material_db, "gv1")
    assert post(db_client, version, "revoke").status_code == 200
    assert db_client.get(path).status_code == 200  # Lecturers keep reviewing history.
    account(db_client, material_db, "sv1")
    assert db_client.get(path).status_code == 404


def test_outline_of_failed_and_missing_versions(db_client, material_db):
    _, version = ready(db_client, material_db)
    version.status = "failed"
    material_db.commit()
    account(db_client, material_db, "gv1")
    assert db_client.get(f"/api/material-versions/{version.id}/outline").status_code == 409
    missing = "00000000-0000-0000-0000-000000000000"
    assert db_client.get(f"/api/material-versions/{missing}/outline").status_code == 404


def test_text_material_without_headings_has_an_empty_outline(db_client, material_db):
    _, version = ready(db_client, material_db)
    account(db_client, material_db, "gv1")
    response = db_client.get(f"/api/material-versions/{version.id}/outline")
    assert response.status_code == 200 and response.json() == {"entries": []}


def test_outline_title_spacing():
    from app.ingest.extract import _outline_title

    assert _outline_title("Phần II.Ngôn ngữ  C") == "Phần II. Ngôn ngữ C"
    assert _outline_title("Chương 3.Con trỏ") == "Chương 3. Con trỏ"
    assert _outline_title("2.6.1. Mục tiêu") == "2.6.1. Mục tiêu"
    assert _outline_title("Bài 1.1 Giới thiệu") == "Bài 1.1 Giới thiệu"
    assert _outline_title("Mục 2.3.1") == "Mục 2.3.1"
    assert _outline_title("Mục tiêu.Bài tập") == "Mục tiêu.Bài tập"
