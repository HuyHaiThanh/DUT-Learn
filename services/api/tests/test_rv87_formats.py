"""RV87: lecturers upload PowerPoint/Word, source code and notebooks through the normal flow."""

import hashlib
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from uuid import UUID

import fitz
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_materials import CSRF, account, class_id, upload
from test_materials import material_db as material_db

from app.ingest import formats, queue
from app.ingest.formats import (
    OfficeConversionError,
    check_upload,
    code_markdown,
    extract_document,
    material_kind,
    notebook_markdown,
)
from app.ingest.worker import IngestWorker
from app.materials import service
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.storage import LocalStorage
from app.rag.embedder import FakeEmbedder

PPTX = b"PK\x03\x04 fake pptx package"


def pdf_bytes(*pages: str) -> bytes:
    document = fitz.open()
    for text in pages:
        document.new_page().insert_text((72, 72), text)
    return document.tobytes()


def minimal_docx(text: str) -> bytes:
    """A real, tiny Word document written by hand, so the test needs no docx library."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'  # noqa: E501
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'  # noqa: E501
            "</Types>",
        )
        package.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'  # noqa: E501
            "</Relationships>",
        )
        package.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
    return buffer.getvalue()


# --- formats, no database ---------------------------------------------------------------


@pytest.mark.parametrize(
    "extension,kind",
    [("pdf", "pdf"), ("pptx", "pdf"), ("doc", "pdf"), ("md", "text"), ("cpp", "text")]
    + [("ipynb", "text"), ("txt", "text")],
)
def test_material_kind(extension, kind):
    assert material_kind(extension) == kind


@pytest.mark.parametrize(
    "extension,data,ok",
    [
        ("pdf", b"%PDF-1.7", True),
        ("pdf", b"PK\x03\x04", False),
        ("pptx", PPTX, True),
        ("docx", b"%PDF-1.7", False),
        ("ppt", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", True),
        ("doc", PPTX, False),
        ("cpp", "int main() { return 0; } // chào".encode(), True),
        ("cpp", "chào".encode("cp1258"), False),
        ("ipynb", json.dumps({"cells": []}).encode(), True),
        ("ipynb", b"{not json", False),
        ("ipynb", b"[1, 2]", False),
        ("ipynb", b'{"cells": [1]}', False),
    ],
)
def test_check_upload(extension, data, ok):
    assert (check_upload(extension, data) is None) is ok


def test_code_fence_inside_source_cannot_close_the_block():
    source = 'const char* s = "x";\n```\n# not a heading\n'
    markdown = code_markdown(source, "cpp")
    document = extract_document(markdown.encode(), "md")
    assert document.outline == []  # the fake heading stayed inside the code block
    document = extract_document(source.encode(), "cpp")
    assert document.outline == [] and "# not a heading" in document.pages[0].text


def test_source_file_becomes_code_chunks():
    source = "\n".join(f"int f{i}(int x) {{ return x * {i}; }}" for i in range(40))
    document = extract_document(source.encode(), "cpp")
    from app.ingest.chunk import chunk_document

    drafts = chunk_document(document, FakeEmbedder())
    assert drafts and {draft.kind for draft in drafts} == {"code"}


def test_notebook_keeps_markdown_and_code_drops_outputs():
    notebook = {
        "metadata": {"kernelspec": {"language": "python"}},
        "cells": [
            {"cell_type": "markdown", "source": ["# Hồi quy tuyến tính\n", "Giới thiệu."]},
            {
                "cell_type": "code",
                "source": "import numpy as np\nprint(np.pi)",
                "outputs": [{"output_type": "stream", "text": ["SECRET_OUTPUT 3.14159"]}],
            },
        ],
    }
    markdown = notebook_markdown(json.dumps(notebook))
    assert "```python\nimport numpy as np" in markdown
    assert "SECRET_OUTPUT" not in markdown
    document = extract_document(json.dumps(notebook).encode(), "ipynb")
    assert [heading.title for heading in document.outline] == ["Hồi quy tuyến tính"]


def test_office_input_is_never_extracted_directly():
    with pytest.raises(ValueError):
        extract_document(PPTX, "pptx")


# --- upload validation --------------------------------------------------------------------


def test_unsupported_extension_is_415(db_client, material_db):
    account(db_client, material_db)
    response = upload(db_client, material_db, "grades.xlsx", PPTX)
    assert response.status_code == 415
    assert "PowerPoint" in response.json()["error"]["message"]


def test_office_upload_without_converter_is_503_and_leaves_nothing(
    db_client, material_db, tmp_path, monkeypatch
):
    monkeypatch.setattr(service, "soffice_path", lambda: None)
    calls = []
    monkeypatch.setattr(queue, "enqueue_ingest", calls.append)
    account(db_client, material_db)
    response = upload(db_client, material_db, "OOP3.pptx", PPTX)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "office_converter_unavailable"
    assert material_db.scalar(select(Material.id)) is None
    assert not list(tmp_path.rglob("*.pptx")) and not calls


def test_office_upload_requires_lecturer(db_client, material_db, monkeypatch):
    monkeypatch.setattr(service, "soffice_path", lambda: "soffice")
    account(db_client, material_db, "sv1")
    assert upload(db_client, material_db, "OOP3.pptx", PPTX).status_code == 403
    account(db_client, material_db, "gv2")
    assert upload(db_client, material_db, "OOP3.pptx", PPTX).status_code == 404


def test_new_version_keeps_the_page_or_text_family(db_client, material_db, monkeypatch):
    monkeypatch.setattr(service, "soffice_path", lambda: "soffice")
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)
    account(db_client, material_db)
    slides = upload(db_client, material_db, "OOP3.pdf", pdf_bytes("x")).json()
    code = upload(db_client, material_db, "main.cpp", b"int main() {}").json()
    assert slides["material"]["kind"] == "pdf" and code["material"]["kind"] == "text"

    def new_version(result, name, data):
        return db_client.post(
            f"/api/materials/{result['material']['id']}/versions",
            headers=CSRF,
            files={"file": (name, data)},
        ).status_code

    assert new_version(slides, "OOP3.pptx", PPTX) == 201
    assert new_version(slides, "main.cpp", b"int main() {}") == 422
    assert new_version(code, "main.py", b"print(1)") == 201
    assert new_version(code, "OOP3.pptx", PPTX) == 422


# --- worker conversion --------------------------------------------------------------------


@pytest.fixture
def pptx_job(db_client, material_db, tmp_path, test_engine, monkeypatch):
    monkeypatch.setenv("DUT_INGEST_WORKER", "0")
    monkeypatch.setattr(service, "soffice_path", lambda: "soffice")
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)
    account(db_client, material_db)
    result = upload(db_client, material_db, "OOP3_Ke_thua.pptx", PPTX)
    assert result.status_code == 201, result.text
    assert result.json()["material"]["kind"] == "pdf"
    version_id = UUID(result.json()["version"]["id"])
    storage = LocalStorage(tmp_path)
    worker = IngestWorker(sessionmaker(test_engine), storage, FakeEmbedder())
    original_key = material_db.get(MaterialVersion, version_id).storage_key
    return worker, storage, version_id, original_key


def test_worker_converts_office_and_pdf_replaces_the_upload(
    pptx_job, db_client, material_db, monkeypatch
):
    worker, storage, version_id, original_key = pptx_job
    converted = pdf_bytes("Ke thua trong C++", "Da hinh va ham ao")
    seen = []
    monkeypatch.setattr(
        "app.ingest.worker.convert_office",
        lambda data, extension: seen.append((data, extension)) or converted,
    )
    assert worker.process(version_id)
    assert seen == [(PPTX, "pptx")]
    material_db.expire_all()
    version = material_db.get(MaterialVersion, version_id)
    assert version.status == "ready" and version.page_count == 2
    stem = original_key.removesuffix(".pptx")
    assert version.storage_key.startswith(stem + ".") and version.storage_key.endswith(".pdf")
    assert version.checksum_sha256 == hashlib.sha256(converted).hexdigest()
    with storage.open(version.storage_key) as stream:
        assert stream.read() == converted
    with pytest.raises(FileNotFoundError):
        storage.open(original_key)
    chunks = material_db.scalars(select(Chunk).where(Chunk.version_id == version_id)).all()
    assert {chunk.page_index for chunk in chunks} == {0, 1}

    file = db_client.get(f"/api/material-versions/{version_id}/file")
    assert file.status_code == 200 and file.content == converted
    assert file.headers["content-type"] == "application/pdf"
    assert file.headers["content-disposition"].endswith("OOP3_Ke_thua.pdf")
    # A later re-run (recovery, re-ingest) reads the stored PDF and needs no converter.
    monkeypatch.setattr("app.ingest.worker.convert_office", lambda *_: pytest.fail("again"))
    version.status = "uploaded"
    material_db.commit()
    assert worker.process(version_id)


@pytest.mark.parametrize("failure", ["convert", "extract"])
def test_worker_conversion_failure_keeps_upload_and_drops_pdf(
    pptx_job, material_db, monkeypatch, failure
):
    worker, storage, version_id, original_key = pptx_job

    def convert(data, extension):
        if failure == "convert":
            raise OfficeConversionError("LibreOffice timed out")
        return b"%PDF-1.7 truncated"  # converted, but unreadable

    monkeypatch.setattr("app.ingest.worker.convert_office", convert)
    assert not worker.process(version_id)
    material_db.expire_all()
    version = material_db.get(MaterialVersion, version_id)
    assert version.status == "failed" and version.storage_key == original_key
    assert ("PowerPoint/Word" in version.error) is (failure == "convert")
    assert "LibreOffice" not in version.error
    with storage.open(original_key) as stream:
        assert stream.read() == PPTX
    assert pdfs_beside(storage, original_key) == []


def pdfs_beside(storage, key):
    folder = storage.root / key.rsplit("/", 1)[0]
    return sorted(path.name for path in folder.glob("*.pdf"))


def test_failed_cleanup_after_commit_keeps_the_pdf(pptx_job, material_db, monkeypatch):
    # Review RV87: deleting the original (e.g. still open for download on Windows) failed
    # after the commit, and the error path then deleted the PDF the ready version uses.
    worker, storage, version_id, original_key = pptx_job
    converted = pdf_bytes("Quay lui")
    monkeypatch.setattr("app.ingest.worker.convert_office", lambda *_: converted)
    real_delete = storage.delete

    def delete(key):
        if key == original_key:
            raise PermissionError("file is open")
        real_delete(key)

    monkeypatch.setattr(storage, "delete", delete)
    assert worker.process(version_id)
    material_db.expire_all()
    version = material_db.get(MaterialVersion, version_id)
    assert version.status == "ready"
    with storage.open(version.storage_key) as stream:
        assert stream.read() == converted


def test_stale_claim_never_deletes_a_newer_runs_pdf(
    pptx_job, material_db, test_engine, monkeypatch
):
    # Review RV87: every run wrote <version>.pdf, so a claim that lost the version (stale
    # recovery + reprocess elsewhere) overwrote and then deleted the newer run's PDF.
    worker, storage, version_id, original_key = pptx_job
    other_worker = IngestWorker(sessionmaker(test_engine), storage, FakeEmbedder())
    newer = pdf_bytes("newer run")
    calls = []

    def convert(data, extension):
        calls.append(extension)
        if len(calls) == 1:
            # While this run converts, recovery fails its claim and another run finishes.
            with Session(test_engine) as other:
                other.get(MaterialVersion, version_id).status = "failed"
                other.commit()
            assert other_worker.process(version_id)
            return pdf_bytes("stale run")
        return newer

    monkeypatch.setattr("app.ingest.worker.convert_office", convert)
    assert not worker.process(version_id)
    material_db.expire_all()
    version = material_db.get(MaterialVersion, version_id)
    assert version.status == "ready"
    with storage.open(version.storage_key) as stream:
        assert stream.read() == newer
    assert pdfs_beside(storage, original_key) == [version.storage_key.rsplit("/", 1)[1]]


def test_unconverted_office_file_is_lecturer_only_download(pptx_job, db_client, material_db):
    _worker, _storage, version_id, _key = pptx_job
    lecturer = db_client.get(f"/api/material-versions/{version_id}/file")
    assert lecturer.status_code == 200 and lecturer.content == PPTX
    assert lecturer.headers["content-type"] == "application/octet-stream"
    assert lecturer.headers["x-content-type-options"] == "nosniff"
    account(db_client, material_db, "sv1")
    assert db_client.get(f"/api/material-versions/{version_id}/file").status_code == 404


def test_source_and_notebook_uploads_are_served_as_text(
    db_client, material_db, tmp_path, test_engine, monkeypatch
):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)
    account(db_client, material_db)
    worker = IngestWorker(sessionmaker(test_engine), LocalStorage(tmp_path), FakeEmbedder())
    for name, data in [
        ("Stack.cpp", b"#include <stack>\nint main() { std::stack<int> s; s.push(1); }"),
        ("lab.ipynb", json.dumps({"cells": [{"cell_type": "code", "source": "x = 1"}]}).encode()),
    ]:
        result = upload(db_client, material_db, name, data)
        assert result.status_code == 201, result.text
        version_id = UUID(result.json()["version"]["id"])
        assert worker.process(version_id)
        file = db_client.get(f"/api/material-versions/{version_id}/file")
        assert file.headers["content-type"] == "text/plain; charset=utf-8"
        assert file.headers["x-content-type-options"] == "nosniff"
        assert file.content == data
        chunks = material_db.scalars(select(Chunk).where(Chunk.version_id == version_id)).all()
        assert chunks and all(chunk.kind == "code" for chunk in chunks)
    assert class_id(material_db)


def test_converter_gets_no_secrets_and_its_children_die_on_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("DUT_SECRET_KEY", "do-not-leak")
    report = tmp_path / "env.json"
    formats._run_isolated(
        [
            sys.executable,
            "-c",
            f"import json, os; open({str(report)!r}, 'w').write(json.dumps(dict(os.environ)))",
        ],
        tmp_path,
        30,
    )
    env = json.loads(report.read_text())
    assert not any(key.upper().startswith("DUT_") for key in env)
    assert env["HOME"] == str(tmp_path)

    pid_file = tmp_path / "child.pid"
    child = f"import os, time; open({str(pid_file)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    parent = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        formats._run_isolated([sys.executable, "-c", parent], tmp_path, 5)
    child_pid = int(pid_file.read_text())
    for _ in range(50):
        if not alive(child_pid):
            break
        time.sleep(0.1)
    assert not alive(child_pid)


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        listing = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False
        )
        return str(pid) in listing.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# --- real LibreOffice -----------------------------------------------------------------------


@pytest.mark.skipif(formats.soffice_path() is None, reason="LibreOffice is not installed")
def test_real_libreoffice_converts_word_to_pdf():
    pdf = formats.convert_office(minimal_docx("Xin chào DUTLearn: kế thừa và đa hình"), "docx")
    assert pdf.startswith(b"%PDF-")
    document = extract_document(pdf, "pdf")
    assert "Xin chào DUTLearn" in document.pages[0].text
    with pytest.raises(OfficeConversionError):
        formats.convert_office(b"PK\x03\x04 not really a document", "docx")
