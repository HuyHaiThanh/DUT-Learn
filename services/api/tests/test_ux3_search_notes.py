"""UX3: keyword search in readable materials, personal notes and bookmarks."""

from uuid import UUID

import pytest
from sqlalchemy import select
from test_materials import CSRF, account, class_id, publish, upload
from test_materials import material_db as material_db

from app.courses.models import Class
from app.ingest import queue
from app.materials.models import Chunk, MaterialVersion
from app.search.router import search_terms, snippet_for


@pytest.fixture(autouse=True)
def _no_ingest(monkeypatch):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)


def add_chunk(db, version_id, text, page_index=0, ordinal=0):
    db.add(
        Chunk(
            version_id=version_id,
            ordinal=ordinal,
            kind="text",
            page_index=page_index,
            page_index_end=page_index,
            page_label=str(page_index + 1),
            char_start=0,
            char_end=len(text),
            text=text,
            token_count=len(text.split()),
            embedding=[0.0] * 384,
        )
    )
    db.commit()


def published(client, db, text, title="Bài học", **fields):
    account(client, db)
    result = upload(client, db, title=title, **fields)
    assert result.status_code == 201, result.text
    material, version = publish(db, result.json())
    add_chunk(db, version.id, text)
    return material, version


def search(client, db, q, code="KTLT-01", **params):
    return client.get(f"/api/classes/{class_id(db, code)}/search", params={"q": q, **params})


def test_snippet_marks_the_match():
    text = "Hàm đệ quy là hàm gọi lại chính nó. " * 3 + "Ví dụ: tính giai thừa bằng đệ quy."
    snippet, marks = snippet_for(text, search_terms("đệ quy"))
    assert len(snippet) <= 242
    assert marks and all(snippet[a:b].casefold() in {"đệ", "quy"} for a, b in marks)
    assert search_terms("Stack::push a_b") == ["stack::push", "a_b"]


def test_student_finds_only_readable_material(db_client, material_db):
    material, version = published(db_client, material_db, "Hàm đệ quy gọi lại chính nó")
    hidden, _ = published(
        db_client, material_db, "Đệ quy đuôi chỉ dành cho giảng viên", visibility="lecturers"
    )
    account(db_client, material_db, "sv1")
    hits = search(db_client, material_db, "đệ quy").json()
    assert [h["material_id"] for h in hits] == [str(material.id)]
    assert hits[0]["version_id"] == str(version.id) and hits[0]["marks"]
    # A lecturer-only material id is 404 for a student; the lecturer sees both.
    assert search(db_client, material_db, "đệ quy", material_id=str(hidden.id)).status_code == 404
    account(db_client, material_db)
    assert len(search(db_client, material_db, "đệ quy").json()) == 2


def test_revoked_and_replaced_versions_are_not_searched(db_client, material_db):
    material, version = published(db_client, material_db, "Con trỏ hàm và mảng")
    account(db_client, material_db, "sv1")
    assert len(search(db_client, material_db, "con trỏ").json()) == 1
    version.status = "revoked"
    material_db.commit()
    assert search(db_client, material_db, "con trỏ").json() == []
    version.status = "superseded"
    replacement = MaterialVersion(
        material_id=material.id,
        version_no=2,
        status="published",
        storage_key="x",
        original_filename="b.pdf",
        checksum_sha256="0" * 64,
        size_bytes=1,
        page_count=1,
        created_by=version.created_by,
    )
    material_db.add(replacement)
    material_db.flush()
    material.active_version_id = replacement.id
    material_db.commit()
    add_chunk(material_db, replacement.id, "Tham chiếu và biến")
    assert search(db_client, material_db, "con trỏ").json() == []
    assert len(search(db_client, material_db, "tham chiếu").json()) == 1


def test_search_outsiders_and_other_classes(db_client, material_db):
    material, _ = published(db_client, material_db, "Cấu trúc dữ liệu ngăn xếp")
    for name in ("sv3", "gv2", "admin"):
        account(db_client, material_db, name)
        assert search(db_client, material_db, "ngăn xếp").status_code == 404
    # A material of another class is 404 even for a member of that class.
    account(db_client, material_db, "sv3")
    response = search(db_client, material_db, "ngăn xếp", "KTLT-02", material_id=str(material.id))
    assert response.status_code == 404
    account(db_client, material_db, "sv1")
    assert search(db_client, material_db, "x").status_code == 422
    classroom = material_db.get(Class, class_id(material_db))
    classroom.status = "closed"
    material_db.commit()
    assert search(db_client, material_db, "ngăn xếp").status_code == 404
    account(db_client, material_db)
    assert search(db_client, material_db, "ngăn xếp").json() == []


def test_identifier_falls_back_to_substring(db_client, material_db):
    published(db_client, material_db, "void Stack::push(int x) { data[top++] = x; }")
    account(db_client, material_db, "sv1")
    hits = search(db_client, material_db, "push(int").json()
    assert len(hits) == 1
    # LIKE wildcards in the query are literal: "p_sh" must not match "push".
    assert search(db_client, material_db, "p_sh").json() == []
    assert search(db_client, material_db, "%%").status_code == 422


def note(client, version_id, **fields):
    return client.post(
        "/api/me/notes",
        headers=CSRF,
        json={"version_id": str(version_id), "page_index": 1, **fields},
    )


def test_notes_are_private_to_their_owner(db_client, material_db):
    _, version = published(db_client, material_db, "Mảng hai chiều")
    account(db_client, material_db, "sv1")
    created = note(
        db_client, version.id, quote="Mảng hai chiều", body="Ôn kỹ", char_start=0, char_end=5
    )
    assert created.status_code == 201, created.text
    note_id = created.json()["id"]
    assert [n["id"] for n in db_client.get("/api/me/notes").json()] == [note_id]
    for name in ("sv2", "gv1", "admin"):
        account(db_client, material_db, name)
        assert db_client.get("/api/me/notes").json() == []
        assert (
            db_client.patch(
                f"/api/me/notes/{note_id}", headers=CSRF, json={"body": "x"}
            ).status_code
            == 404
        )
        assert db_client.delete(f"/api/me/notes/{note_id}", headers=CSRF).status_code == 404
    account(db_client, material_db, "sv1")
    assert (
        db_client.patch(f"/api/me/notes/{note_id}", headers=CSRF, json={"body": " Đã ôn "}).json()[
            "body"
        ]
        == "Đã ôn"
    )
    assert db_client.delete(f"/api/me/notes/{note_id}", headers=CSRF).status_code == 204
    assert db_client.get("/api/me/notes").json() == []


def test_note_needs_a_readable_version(db_client, material_db):
    _, hidden = published(db_client, material_db, "Chỉ GV", visibility="lecturers")
    _, version = published(db_client, material_db, "Cho SV")
    for name in ("sv1", "sv3"):
        account(db_client, material_db, name)
        assert note(db_client, hidden.id, body="x").status_code == 404
    account(db_client, material_db, "sv3")
    assert note(db_client, version.id, body="x").status_code == 404
    account(db_client, material_db, "sv1")
    assert note(db_client, version.id, body="x", page_index=99).status_code == 422
    assert note(db_client, version.id).status_code == 422  # empty note
    first = note(db_client, version.id, kind="bookmark")
    again = note(db_client, version.id, kind="bookmark")
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]


def test_revoked_source_keeps_my_words_but_hides_its_text(db_client, material_db):
    _, version = published(db_client, material_db, "Đệ quy")
    account(db_client, material_db, "sv1")
    assert note(db_client, version.id, quote="Đoạn trích", body="Ý của tôi").status_code == 201
    version.status = "revoked"
    material_db.commit()
    [item] = db_client.get("/api/me/notes").json()
    assert item["available"] is False
    assert item["quote"] is None and item["material_title"] is None
    assert item["body"] == "Ý của tôi"


def test_highlight_prefers_the_whole_phrase():
    from app.search.router import first_match

    text = "Hàm gọi lại: hàm đệ quy."
    assert first_match(text, ["đệ", "quy"], "đệ quy") == (17, 23)
    assert first_match(text, ["quy", "zzz"], "quy zzz") == (20, 23)


def test_substring_fallback_keeps_the_scope(db_client, material_db):
    published(db_client, material_db, "void Stack::push(int x);", visibility="lecturers")
    account(db_client, material_db, "sv1")
    assert search(db_client, material_db, "push(int").json() == []
    account(db_client, material_db)
    assert len(search(db_client, material_db, "push(int").json()) == 1


def test_removed_student_cannot_search_and_loses_note_sources(db_client, material_db):
    from app.auth.models import User
    from app.courses.models import ClassMember

    material, version = published(db_client, material_db, "Danh sách liên kết")
    account(db_client, material_db, "sv1")
    created = note(db_client, version.id, quote="Danh sách", body="Ôn")
    assert created.status_code == 201
    sv1 = material_db.scalars(select(User.id).where(User.email == "sv1@dutlearn.local")).one()
    member = material_db.scalars(
        select(ClassMember).where(
            ClassMember.class_id == class_id(material_db), ClassMember.user_id == sv1
        )
    ).one()
    material_db.delete(member)
    material_db.commit()
    assert search(db_client, material_db, "danh sách").status_code == 404
    [item] = db_client.get("/api/me/notes").json()
    assert item["available"] is False and item["quote"] is None and item["material_title"] is None
    # Editing my own words still works and still hides the source text.
    patched = db_client.patch(
        f"/api/me/notes/{created.json()['id']}", headers=CSRF, json={"body": "Ôn lại"}
    ).json()
    assert patched["body"] == "Ôn lại" and patched["quote"] is None
    # Clearing the body would leave nothing visible.
    response = db_client.patch(
        f"/api/me/notes/{created.json()['id']}", headers=CSRF, json={"body": ""}
    )
    assert response.status_code == 422
    assert (
        db_client.patch(f"/api/me/notes/{created.json()['id']}", headers=CSRF, json={}).status_code
        == 422
    )


def test_notes_on_replaced_or_hidden_sources(db_client, material_db):
    material, version = published(db_client, material_db, "Cây nhị phân")
    account(db_client, material_db, "sv1")
    assert note(db_client, version.id, quote="Cây", body="x").status_code == 201
    material.visibility = "lecturers"
    material_db.commit()
    [item] = db_client.get("/api/me/notes").json()
    assert item["available"] is False and item["quote"] is None
    material.visibility = "students"
    version.status = "superseded"
    material_db.commit()
    assert db_client.get("/api/me/notes").json()[0]["available"] is False
    assert note(db_client, version.id, body="y").status_code == 404
    account(db_client, material_db, "admin")
    assert note(db_client, version.id, body="y").status_code == 404


def test_fts_index_exists(material_db):
    from sqlalchemy import text

    definition = material_db.scalar(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_chunks_text_fts'")
    )
    assert (
        definition
        and "gin" in definition
        and "to_tsvector('simple'::regconfig, text)" in definition
    )


def test_one_bookmark_per_page_even_when_racing(material_db, db_client):
    from sqlalchemy.exc import IntegrityError

    from app.notes.models import Note

    _, version = published(db_client, material_db, "Hàng đợi")
    account(db_client, material_db, "sv1")
    created = note(db_client, version.id, kind="bookmark").json()
    row = material_db.get(Note, UUID(created["id"]))
    material_db.add(
        Note(
            user_id=row.user_id,
            class_id=row.class_id,
            material_id=row.material_id,
            version_id=row.version_id,
            page_index=row.page_index,
            kind="bookmark",
        )
    )
    with pytest.raises(IntegrityError):
        material_db.commit()
    material_db.rollback()
