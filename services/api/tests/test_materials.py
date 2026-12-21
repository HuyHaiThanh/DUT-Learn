import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.auth.models import AuditEvent, SessionToken, User
from app.auth.security import token_hash
from app.config import get_settings
from app.courses.models import Class, Lesson
from app.errors import APIError
from app.ingest import queue
from app.main import app
from app.materials.models import Material, MaterialVersion
from app.materials.policy import can_read_version
from app.materials.router import get_storage
from app.materials.service import validate_file
from app.materials.storage import LocalStorage
from app.seed import seed

CSRF = {"X-DUT-CSRF": "1"}
PDF = b"%PDF-1.7\nT08 test"


@pytest.fixture
def material_db(test_engine: Engine, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DUT_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    with Session(test_engine) as db:
        db.execute(text("TRUNCATE users, courses CASCADE"))
        db.commit()
        seed(db)
        yield db
    get_settings.cache_clear()


def account(client, db, name="gv1"):
    client.cookies.clear()
    if name is None:
        return
    user = db.scalars(select(User).where(User.email == f"{name}@dutlearn.local")).one()
    raw = f"materials-test-{name}"
    existing = db.scalar(select(SessionToken).where(SessionToken.token_hash == token_hash(raw)))
    if existing is None:
        db.add(
            SessionToken(
                user_id=user.id,
                token_hash=token_hash(raw),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()
    client.cookies.set("dut_session", raw)


def class_id(db, code="KTLT-01"):
    return db.scalars(select(Class).where(Class.code == code)).one().id


def upload(client, db, filename="lesson.pdf", content=PDF, **fields):
    return client.post(
        f"/api/classes/{class_id(db)}/materials",
        headers=CSRF,
        data={"title": "Bài học", **fields},
        files={"file": (filename, content)},
    )


def create(client, db):
    account(client, db)
    response = upload(client, db)
    assert response.status_code == 201, response.text
    return response.json()


def publish(db, result):
    version = db.get(MaterialVersion, UUID(result["version"]["id"]))
    material = db.get(Material, UUID(result["material"]["id"]))
    version.status = "published"
    version.page_count = 4
    material.active_version_id = version.id
    db.commit()
    return material, version


@pytest.mark.parametrize(
    "actor,status",
    [(None, 401), ("sv1", 403), ("gv2", 404), ("sv3", 404), ("admin", 404), ("gv1", 204)],
)
def test_delete_material_permission_and_csrf(db_client, material_db, actor, status):
    result = create(db_client, material_db)
    account(db_client, material_db, actor)
    path = f"/api/materials/{result['material']['id']}"
    assert db_client.delete(path).status_code == 403
    assert db_client.delete(path, headers=CSRF).status_code == status


@pytest.mark.parametrize(
    "state,published",
    [
        ("uploaded", False),
        ("failed", False),
        ("ready", False),
        ("revoked", False),
        ("processing", False),
        ("revoked", True),
        ("superseded", True),
        ("published", True),
    ],
)
def test_delete_material_status_and_published_history(db_client, material_db, state, published):
    result = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    version = material_db.get(MaterialVersion, vid)
    version.status = state
    version.published_at = datetime.now(UTC) if published else None
    material_db.commit()
    items = db_client.get(f"/api/classes/{class_id(material_db)}/materials").json()
    assert next(m for m in items if m["id"] == str(mid))["has_published_versions"] is published
    patched = db_client.patch(f"/api/materials/{mid}", headers=CSRF, json={"title": "Edit"})
    assert patched.json()["has_published_versions"] is published
    response = db_client.delete(f"/api/materials/{mid}", headers=CSRF)
    assert response.status_code == (409 if published or state == "processing" else 204)
    if response.status_code == 409:
        assert response.json()["error"]["code"] == "material_in_use"


def cr_chunk(db, version_id):
    from app.materials.models import Chunk

    chunk = Chunk(
        version_id=version_id,
        ordinal=0,
        page_index=0,
        page_index_end=0,
        char_start=0,
        char_end=4,
        text="Test",
        token_count=1,
        embedding=[1.0] + [0.0] * 383,
    )
    db.add(chunk)
    db.flush()
    return chunk


@pytest.mark.parametrize(
    "edge", ["chat", "citation_version", "citation_chunk", "practice_version", "practice_chunk"]
)
def test_delete_material_each_reference(db_client, material_db, edge):
    from app.practice.models import PracticeQuestion
    from app.tutor.models import ChatMessage, ChatSession, Citation

    result = create(db_client, material_db)
    # Cross-material edges prove that both version_id and chunk_id are checked independently.
    other = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    other_vid = UUID(other["version"]["id"])
    chunk, other_chunk = cr_chunk(material_db, vid), cr_chunk(material_db, other_vid)
    uid = material_db.scalar(select(User.id).where(User.email == "gv1@dutlearn.local"))
    cid = class_id(material_db)
    if edge == "chat":
        material_db.add(ChatSession(user_id=uid, class_id=cid, material_id=mid))
    elif edge.startswith("practice"):
        material_db.add(
            PracticeQuestion(
                class_id=cid,
                kind="short",
                stem="Q",
                answer_key="A",
                explanation="E",
                origin="lecturer",
                created_by=uid,
                source_version_id=vid if edge == "practice_version" else other_vid,
                source_chunk_id=chunk.id if edge == "practice_chunk" else other_chunk.id,
            )
        )
    else:
        session = ChatSession(user_id=uid, class_id=cid)
        material_db.add(session)
        material_db.flush()
        message = ChatMessage(
            session_id=session.id,
            role="assistant",
            asker_role="lecturer",
            mode="answer",
            content="Test",
            status="ok",
            retriever="dense",
            model="test",
            prompt_version="test",
            latency_ms=1,
            request_id="test",
        )
        material_db.add(message)
        material_db.flush()
        material_db.add(
            Citation(
                message_id=message.id,
                ordinal=1,
                page_index=0,
                excerpt="Test",
                version_id=vid if edge == "citation_version" else other_vid,
                chunk_id=chunk.id if edge == "citation_chunk" else other_chunk.id,
            )
        )
    material_db.commit()
    response = db_client.delete(f"/api/materials/{mid}", headers=CSRF)
    assert response.status_code == 409 and response.json()["error"]["code"] == "material_in_use"


@pytest.mark.parametrize("file_state", ["exists", "missing", "error"])
def test_delete_material_cleans_db_before_files(
    db_client, material_db, tmp_path, monkeypatch, test_engine, file_state
):
    from app.materials.models import Chunk
    from app.progress.models import LearningEvent, ReadingPosition

    result = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    cr_chunk(material_db, vid)
    material = material_db.get(Material, mid)
    version = material_db.get(MaterialVersion, vid)
    material.active_version_id = vid  # Exercise clearing the circular FK, even for a legacy row.
    uid = version.created_by
    key = version.storage_key
    material_db.add(ReadingPosition(user_id=uid, material_id=mid, version_id=vid, page_index=0))
    event = LearningEvent(
        user_id=uid,
        class_id=material.class_id,
        type="material_opened",
        ref_id=mid,
        ref_type="material",
    )
    material_db.add(event)
    material_db.commit()
    before = material_db.get(Class, material.class_id).content_version
    if file_state == "missing":
        LocalStorage(tmp_path).delete(key)
    calls = []
    original = LocalStorage.delete

    def cleanup(storage, file_key):
        with Session(test_engine) as independent:
            assert independent.get(Material, mid) is None
            assert independent.get(MaterialVersion, vid) is None
        calls.append(file_key)
        if file_state == "error":
            raise OSError("cleanup failed")
        original(storage, file_key)

    monkeypatch.setattr(LocalStorage, "delete", cleanup)
    assert db_client.delete(f"/api/materials/{mid}", headers=CSRF).status_code == 204
    assert calls == [key]
    material_db.expire_all()
    assert material_db.scalar(select(Chunk.id).where(Chunk.version_id == vid)) is None
    assert (
        material_db.scalar(
            select(ReadingPosition.user_id).where(ReadingPosition.material_id == mid)
        )
        is None
    )
    assert material_db.get(LearningEvent, event.id) is not None
    assert material_db.get(Class, class_id(material_db)).content_version == before
    if file_state != "error":
        assert not LocalStorage(tmp_path).exists(key)


def test_delete_material_rollback_preserves_file(material_db, db_client, tmp_path, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from app.materials.publication import delete_material

    result = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    version = material_db.get(MaterialVersion, vid)
    key = version.storage_key
    user = material_db.get(User, version.created_by)

    def reject_commit():
        raise IntegrityError("DELETE", {}, Exception("concurrent foreign key"))

    monkeypatch.setattr(material_db, "commit", reject_commit)
    with pytest.raises(APIError) as error:
        delete_material(material_db, user, mid, LocalStorage(tmp_path))
    assert error.value.code == "material_in_use"
    assert material_db.get(Material, mid) is not None
    assert material_db.get(MaterialVersion, vid) is not None
    assert LocalStorage(tmp_path).exists(key)


@pytest.mark.parametrize(
    "key", ["../outside.txt", "/outside.txt", "a/../../outside", "C:/outside", "a\\b"]
)
def test_storage_delete_rejects_traversal_without_db(tmp_path, key):
    storage = LocalStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.delete(key)


def test_storage_delete_missing_and_existing_without_db(tmp_path):
    storage = LocalStorage(tmp_path)
    storage.put("materials/test.txt", b"test")
    storage.delete("materials/test.txt")
    storage.delete("materials/test.txt")
    assert not storage.exists("materials/test.txt")


def test_material_history_includes_older_revoked_versions(db_client, material_db):
    result = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    version = material_db.get(MaterialVersion, vid)
    version.status = "revoked"
    version.published_at = datetime.now(UTC)
    material_db.commit()
    added = db_client.post(
        f"/api/materials/{mid}/versions", headers=CSRF, files={"file": ("new.pdf", PDF)}
    )
    assert added.status_code == 201
    assert added.json()["material"]["has_published_versions"] is True
    assert added.json()["version"]["status"] == "uploaded"
    listing = db_client.get(f"/api/classes/{class_id(material_db)}/materials").json()
    assert next(m for m in listing if m["id"] == str(mid))["has_published_versions"] is True
    assert db_client.delete(f"/api/materials/{mid}", headers=CSRF).status_code == 409


def test_lecturer_listing_page_count_is_the_published_version(db_client, material_db):
    result = create(db_client, material_db)
    mid = result["material"]["id"]

    def listed():
        listing = db_client.get(f"/api/classes/{class_id(material_db)}/materials")
        assert listing.status_code == 200
        return next(m for m in listing.json() if m["id"] == mid)

    material_db.get(MaterialVersion, UUID(result["version"]["id"])).page_count = 9
    material_db.commit()
    assert listed()["page_count"] is None  # nothing published yet
    publish(material_db, result)
    added = db_client.post(
        f"/api/materials/{mid}/versions", headers=CSRF, files={"file": ("new.pdf", PDF)}
    )
    assert added.status_code == 201
    newer = material_db.get(MaterialVersion, UUID(added.json()["version"]["id"]))
    newer.status, newer.page_count = "ready", 30
    newer.quality_report = {"page_count": 30}
    material_db.commit()
    item = listed()
    assert item["page_count"] == 4
    assert item["quality_report"]["page_count"] == 30


@pytest.mark.parametrize("edge", ["material_id", "version_id"])
def test_delete_reading_position_edges_and_keep_polymorphic_history(db_client, material_db, edge):
    from app.idempotency import IdempotencyKey
    from app.progress.models import LearningEvent, ReadingPosition

    target = create(db_client, material_db)
    other = create(db_client, material_db)
    mid, vid = UUID(target["material"]["id"]), UUID(target["version"]["id"])
    other_mid, other_vid = UUID(other["material"]["id"]), UUID(other["version"]["id"])
    uid = material_db.get(MaterialVersion, vid).created_by
    position = ReadingPosition(
        user_id=uid,
        material_id=mid if edge == "material_id" else other_mid,
        version_id=vid if edge == "version_id" else other_vid,
        page_index=0,
    )
    event = LearningEvent(
        user_id=uid,
        class_id=class_id(material_db),
        type="material_opened",
        ref_type="material",
        ref_id=mid,
    )
    stored = IdempotencyKey(
        user_id=uid,
        operation="practice_attempt",
        key="cr-history-key",
        payload_hash="0" * 64,
        response_ref_type="material",
        response_ref_id=mid,
    )
    audit_event = AuditEvent(
        actor_id=uid, action="test", target_type="material", target_id=mid, detail={}
    )
    material_db.add_all([position, event, stored, audit_event])
    material_db.commit()
    ids = (event.id, stored.id, audit_event.id)
    assert db_client.delete(f"/api/materials/{mid}", headers=CSRF).status_code == 204
    material_db.expire_all()
    assert material_db.scalar(select(ReadingPosition.user_id)) is None
    assert material_db.get(Material, other_mid) is not None
    assert material_db.get(MaterialVersion, other_vid) is not None
    for model, record_id in zip((LearningEvent, IdempotencyKey, AuditEvent), ids, strict=True):
        assert material_db.get(model, record_id) is not None


@pytest.mark.parametrize("operation", ["publish", "version", "claim"])
@pytest.mark.parametrize("first", ["delete", "other"])
def test_material_delete_concurrent_operations(
    db_client, material_db, tmp_path, test_engine, monkeypatch, operation, first
):
    from threading import Event

    from fastapi import HTTPException

    from app.ingest.worker import IngestWorker
    from app.materials import publication, service
    from app.materials.service import ValidatedFile

    result = create(db_client, material_db)
    mid, vid = UUID(result["material"]["id"]), UUID(result["version"]["id"])
    version = material_db.get(MaterialVersion, vid)
    version.status = "ready" if operation == "publish" else "uploaded"
    uid = version.created_by
    material_db.commit()
    locked, release, other_started = Event(), Event(), Event()
    original_lock = publication.lock_material

    def controlled_lock(db, user, material_id):
        material = original_lock(db, user, material_id)
        if db.info.get("hold") and operation == "publish" and db.info.get("publishing"):
            locked.set()
            assert release.wait(timeout=10)
        return material

    monkeypatch.setattr(publication, "lock_material", controlled_lock)

    def remove(hold):
        with Session(test_engine) as db:
            db.info["hold"] = hold
            if hold:
                original_scalars = db.scalars

                def locked_versions(*args, **kwargs):
                    result = original_scalars(*args, **kwargs)
                    locked.set()
                    assert release.wait(timeout=10)
                    return result

                monkeypatch.setattr(db, "scalars", locked_versions)
            user = db.get(User, uid)
            if not hold:
                other_started.set()
            try:
                publication.delete_material(db, user, mid, LocalStorage(tmp_path))
                return 204
            except (APIError, HTTPException) as error:
                return error.status_code

    def other(hold):
        with Session(test_engine) as db:
            db.info["hold"] = hold
            db.info["publishing"] = True
            user, material = db.get(User, uid), db.get(Material, mid)
            cached_version = db.get(MaterialVersion, vid)
            if not hold:
                other_started.set()
            try:
                if operation == "publish":
                    publication.change_publication(db, user, cached_version, publish=True)
                elif operation == "version":
                    # Pause after obtaining the exact parent lock used for version allocation.
                    if hold:
                        db.scalar(select(Material).where(Material.id == mid).with_for_update())
                        locked.set()
                        assert release.wait(timeout=10)
                    service.save_upload(
                        db,
                        user,
                        material,
                        ValidatedFile(
                            "new.pdf", "pdf", "pdf", PDF, hashlib.sha256(PDF).hexdigest()
                        ),
                        LocalStorage(tmp_path),
                        new_material=False,
                    )
                else:
                    # Hold the version update uncommitted so DELETE must wait and reread its status.
                    if hold:
                        from sqlalchemy import update

                        db.execute(
                            update(MaterialVersion)
                            .where(MaterialVersion.id == vid)
                            .values(status="processing")
                        )
                        locked.set()
                        assert release.wait(timeout=10)
                        db.commit()
                        return 200
                    worker = IngestWorker(
                        lambda: Session(test_engine), storage=LocalStorage(tmp_path)
                    )
                    return 200 if worker.claim(vid) is not None else 404
                return 200
            except (APIError, HTTPException) as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_job = pool.submit(remove if first == "delete" else other, True)
        assert locked.wait(timeout=10)
        next_job = pool.submit(other if first == "delete" else remove, False)
        assert other_started.wait(timeout=10)
        release.set()
        statuses = [first_job.result(timeout=15), next_job.result(timeout=15)]
    assert set(statuses) <= {200, 204, 404, 409}
    material_db.expire_all()
    survivor = material_db.get(Material, mid)
    if first == "delete":
        assert statuses == [204, 404] and survivor is None
    elif operation in {"publish", "claim"}:
        assert statuses == [200, 409] and survivor is not None
    else:
        assert statuses == [200, 204] and survivor is None


@pytest.mark.parametrize(
    "filename,content",
    [("lesson.pdf", PDF), ("lesson.txt", "Nội dung".encode()), ("lesson.md", b"# Lesson")],
)
def test_upload_persisted_before_enqueue(
    db_client, material_db, tmp_path, monkeypatch, test_engine, filename, content
):
    calls = []

    def enqueue(version_id):
        # A separate connection can see the version only after upload committed.
        with Session(test_engine) as other:
            version = other.get(MaterialVersion, version_id)
            assert version is not None and version.status == "uploaded"
            assert (
                other.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(
                        AuditEvent.target_id == version_id,
                        AuditEvent.action == "material_version.create",
                    )
                )
                == 1
            )
        calls.append(version_id)

    monkeypatch.setattr(queue, "enqueue_ingest", enqueue)
    account(db_client, material_db)
    response = upload(
        db_client, material_db, filename, content, source_note="Nguồn", license_note="CC BY"
    )
    assert response.status_code == 201, response.text
    result = response.json()
    version = material_db.get(MaterialVersion, UUID(result["version"]["id"]))
    assert calls == [version.id]
    assert version.version_no == 1 and version.status == "uploaded"
    assert version.original_filename == filename and version.size_bytes == len(content)
    assert version.checksum_sha256 == hashlib.sha256(content).hexdigest()
    assert version.storage_key == (
        f"materials/{result['material']['id']}/{version.id}.{filename.rsplit('.', 1)[1]}"
    )
    assert (tmp_path / version.storage_key).read_bytes() == content
    assert material_db.get(User, version.created_by).email == "gv1@dutlearn.local"
    assert (
        material_db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.action == "material.create")
        )
        == 1
    )
    listing = db_client.get(f"/api/classes/{class_id(material_db)}/materials").json()
    assert listing[0]["versions"][0]["id"] == str(version.id)
    detail = db_client.get(f"/api/material-versions/{version.id}").json()
    assert detail["status"] == "uploaded" and detail["quality_report"] is None
    downloaded = db_client.get(f"/api/material-versions/{version.id}/file")
    assert downloaded.status_code == 200 and downloaded.content == content
    expected_type = {"pdf": "application/pdf", "txt": "text/plain", "md": "text/markdown"}
    assert downloaded.headers["content-type"].startswith(expected_type[filename.split(".")[-1]])


@pytest.mark.parametrize(
    "filename,content,limit,status,code",
    [
        ("fake.pdf", b"not PDF", 100, 415, "unsupported_media_type"),
        ("bad.txt", b"\xff", 100, 415, "unsupported_media_type"),
        ("bad.md", b"\xfe", 100, 415, "unsupported_media_type"),
        ("big.pdf", PDF, 5, 413, "file_too_large"),
        ("../../x.pdf", PDF, 100, 422, "invalid_filename"),
        ("..\\x.pdf", PDF, 100, 422, "invalid_filename"),
        ("file.exe", b"MZ", 100, 415, "unsupported_media_type"),
    ],
)
def test_invalid_upload_has_no_side_effects(
    db_client, material_db, tmp_path, monkeypatch, filename, content, limit, status, code
):
    monkeypatch.setenv("DUT_MAX_UPLOAD_BYTES", str(limit))
    calls = []
    monkeypatch.setattr(queue, "enqueue_ingest", calls.append)
    account(db_client, material_db)
    response = upload(db_client, material_db, filename, content)
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    for model in (Material, MaterialVersion, AuditEvent):
        assert material_db.scalar(select(func.count()).select_from(model)) == 0
    assert not list(tmp_path.rglob("*")) and not calls


@pytest.mark.parametrize(
    "actor,write_status,read_status,file_status",
    [
        ("gv1", 201, 200, 200),
        ("sv1", 403, 403, 200),
        ("gv2", 404, 404, 404),
        ("sv3", 404, 404, 404),
        ("admin", 404, 404, 404),
        (None, 401, 401, 401),
    ],
)
def test_permission_matrix_all_endpoints(
    db_client, material_db, actor, write_status, read_status, file_status
):
    result = create(db_client, material_db)
    material, version = publish(material_db, result)
    account(db_client, material_db, actor)
    assert upload(db_client, material_db).status_code == write_status
    assert (
        db_client.post(
            f"/api/materials/{material.id}/versions", headers=CSRF, files={"file": ("new.pdf", PDF)}
        ).status_code
        == write_status
    )
    assert db_client.get(f"/api/material-versions/{version.id}").status_code == read_status
    assert db_client.get(f"/api/material-versions/{version.id}/file").status_code == file_status
    list_status = 200 if actor in {"gv1", "sv1"} else (401 if actor is None else 404)
    assert (
        db_client.get(f"/api/classes/{class_id(material_db)}/materials").status_code == list_status
    )


def test_csrf_on_both_uploads(db_client, material_db):
    result = create(db_client, material_db)
    for path in (
        f"/api/classes/{class_id(material_db)}/materials",
        f"/api/materials/{result['material']['id']}/versions",
    ):
        response = db_client.post(path, data={"title": "Lesson"}, files={"file": ("x.pdf", PDF)})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_required"
    assert material_db.scalar(select(func.count()).select_from(MaterialVersion)) == 1


@pytest.mark.parametrize(
    "state",
    [
        "uploaded",
        "processing",
        "ready",
        "failed",
        "superseded",
        "revoked",
        "inactive",
        "lecturers",
        "closed",
        "published",
    ],
)
def test_student_visibility_and_policy(db_client, material_db, state):
    result = create(db_client, material_db)
    material, version = publish(material_db, result)
    if state in {"uploaded", "processing", "ready", "failed", "superseded", "revoked"}:
        version.status = state
    elif state == "inactive":
        material.active_version_id = None
    elif state == "lecturers":
        material.visibility = "lecturers"
    elif state == "closed":
        material_db.get(Class, material.class_id).status = "closed"
    version.error = "private processing error"
    version.quality_report = {"sample": "private sample"}
    material_db.commit()
    account(db_client, material_db, "sv1")
    user = material_db.scalars(select(User).where(User.email == "sv1@dutlearn.local")).one()
    assert can_read_version(material_db, user, version) == (state == "published")
    response = db_client.get(f"/api/material-versions/{version.id}/file")
    assert response.status_code == (200 if state == "published" else 404)
    listing = db_client.get(f"/api/classes/{material.class_id}/materials")
    if state == "closed":
        assert listing.status_code == 404
    elif state != "published":
        assert listing.json() == []
    else:
        assert response.content == PDF
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-disposition"] == "inline; filename*=UTF-8''lesson.pdf"
        assert response.headers["content-type"] == "application/pdf"
        assert set(listing.json()[0]) == {
            "id",
            "title",
            "lesson_id",
            "kind",
            "active_version_id",
            "page_count",
            "source_note",
            "license_note",
            "source_format",
            "published_at",
            "opened",
            "last_page",
        }
        assert listing.json()[0]["page_count"] == 4
        assert "private" not in listing.text


def test_sequential_versions_and_kind(db_client, material_db, monkeypatch):
    calls = []
    monkeypatch.setattr(queue, "enqueue_ingest", calls.append)
    result = create(db_client, material_db)
    path = f"/api/materials/{result['material']['id']}/versions"
    for number in (2, 3):
        response = db_client.post(path, headers=CSRF, files={"file": ("new.pdf", PDF)})
        assert response.status_code == 201, response.text
        assert response.json()["version"]["version_no"] == number
    mismatch = db_client.post(path, headers=CSRF, files={"file": ("new.txt", b"text")})
    assert mismatch.status_code == 422 and len(calls) == 3
    assert material_db.scalar(select(func.count()).select_from(MaterialVersion)) == 3


def test_concurrent_versions(db_client, material_db):
    result = create(db_client, material_db)
    cookie = db_client.cookies.get("dut_session")

    def add_version(_):
        with TestClient(app) as client:
            client.cookies.set("dut_session", cookie)
            return client.post(
                f"/api/materials/{result['material']['id']}/versions",
                headers=CSRF,
                files={"file": ("new.pdf", PDF)},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(add_version, range(2)))
    assert [response.status_code for response in responses] == [201, 201]
    assert sorted(response.json()["version"]["version_no"] for response in responses) == [2, 3]


def test_lesson_scope_and_form_validation(db_client, material_db, tmp_path):
    account(db_client, material_db)
    other = Lesson(class_id=class_id(material_db, "KTLT-02"), title="Other")
    own = Lesson(class_id=class_id(material_db), title="Own")
    material_db.add_all([other, own])
    material_db.commit()
    assert upload(db_client, material_db, lesson_id=str(other.id)).status_code == 404
    for title in ("", " " * 3, "x" * 201):
        assert upload(db_client, material_db, title=title).status_code == 422
    assert upload(db_client, material_db, visibility="public").status_code == 422
    assert not list(tmp_path.rglob("*"))
    result = upload(db_client, material_db, lesson_id=str(own.id))
    assert result.status_code == 201 and result.json()["material"]["lesson_id"] == str(own.id)


def test_storage_failure_rolls_back_and_does_not_enqueue(db_client, material_db, monkeypatch):
    class BrokenStorage(LocalStorage):
        def put(self, key, data):
            raise OSError("disk full")

    calls = []
    monkeypatch.setattr(queue, "enqueue_ingest", calls.append)
    app.dependency_overrides[get_storage] = BrokenStorage
    try:
        account(db_client, material_db)
        assert upload(db_client, material_db).status_code == 500
        assert not calls
        assert material_db.scalar(select(func.count()).select_from(Material)) == 0
        assert material_db.scalar(select(func.count()).select_from(MaterialVersion)) == 0
    finally:
        app.dependency_overrides.pop(get_storage, None)


@pytest.mark.parametrize("key", ["../x", "/x", "a/../../x", "C:/x", "a\\x", "", "."])
def test_storage_rejects_escaping_keys(tmp_path, key):
    storage = LocalStorage(tmp_path)
    for operation in (
        lambda: storage.put(key, b"x"),
        lambda: storage.open(key),
        lambda: storage.exists(key),
    ):
        with pytest.raises(ValueError):
            operation()
    assert not list(tmp_path.rglob("*"))


def test_storage_atomic_replace(tmp_path, monkeypatch):
    storage = LocalStorage(tmp_path)
    storage.put("materials/m/v.pdf", PDF)
    import app.materials.storage as module

    def fail_replace(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        storage.put("materials/m/v.pdf", b"replacement")
    with storage.open("materials/m/v.pdf") as stream:
        assert stream.read() == PDF
    assert storage.exists("materials/m/v.pdf")
    assert [path.name for path in (tmp_path / "materials/m").iterdir()] == ["v.pdf"]


def test_validation_stops_reading_at_limit(monkeypatch):
    monkeypatch.setenv("DUT_MAX_UPLOAD_BYTES", "5")
    stream = BytesIO(b"%PDF-" + b"x" * 100)
    with pytest.raises(APIError) as error:
        validate_file(UploadFile(filename="test.pdf", file=stream))
    assert error.value.status_code == 413 and stream.tell() == 6


def test_validation_accepts_exact_limit(monkeypatch):
    monkeypatch.setenv("DUT_MAX_UPLOAD_BYTES", "5")
    assert validate_file(UploadFile(filename="test.pdf", file=BytesIO(b"%PDF-"))).data == b"%PDF-"


def test_corrupt_pdf_page_text_returns_invalid_state(db_client, material_db, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app.ingest.worker import IngestWorker
    from app.rag.embedder import FakeEmbedder

    result = create(db_client, material_db)
    version_id = UUID(result["version"]["id"])
    worker = IngestWorker(
        session_factory=sessionmaker(bind=material_db.get_bind()),
        storage=LocalStorage(),
        embedder=FakeEmbedder(),
    )
    assert worker.process(version_id) is False
    material_db.expire_all()
    assert material_db.get(MaterialVersion, version_id).status == "failed"

    def must_not_extract(*args):
        pytest.fail("Failed versions must not be extracted again")

    monkeypatch.setattr("app.materials.router.canonical_document", must_not_extract)
    response = db_client.get(f"/api/material-versions/{version_id}/pages/0/text")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


@pytest.mark.parametrize("status", ["uploaded", "ready"])
def test_corrupt_pdf_extraction_error_returns_invalid_state(db_client, material_db, status):
    result = create(db_client, material_db)
    version_id = UUID(result["version"]["id"])
    material_db.get(MaterialVersion, version_id).status = status
    material_db.commit()
    response = db_client.get(f"/api/material-versions/{version_id}/pages/0/text")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


def test_nul_material_title_returns_validation_error(db_client, material_db):
    result = create(db_client, material_db)
    material_id = result["material"]["id"]
    response = db_client.patch(
        f"/api/materials/{material_id}", headers=CSRF, json={"title": "bad\x00title"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    material_db.expire_all()
    assert "\x00" not in material_db.get(Material, UUID(material_id)).title


@pytest.mark.parametrize("state", ["expired", "revoked", "inactive", "invalid_token"])
def test_upload_invalid_session_never_parses(db_client, material_db, monkeypatch, state):
    from starlette.formparsers import MultiPartParser

    account(db_client, material_db)
    token = db_client.cookies["dut_session"]
    stored = material_db.scalar(
        select(SessionToken).where(SessionToken.token_hash == token_hash(token))
    )
    if state == "expired":
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    elif state == "revoked":
        stored.revoked_at = datetime.now(UTC)
    elif state == "inactive":
        material_db.get(User, stored.user_id).is_active = False
    else:
        db_client.cookies.clear()
        db_client.cookies.set("dut_session", "invalid")
    material_db.commit()

    def forbidden_parser(*args, **kwargs):
        pytest.fail("Multipart parser must not run for invalid sessions")

    monkeypatch.setattr(MultiPartParser, "parse", forbidden_parser)
    response = upload(db_client, material_db, content=PDF * 10000)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
