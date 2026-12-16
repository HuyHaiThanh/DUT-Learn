"""CR integration tests use the migrated PostgreSQL schema, never SQLite or mocked locks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_auth import CSRF, PASSWORD, class_id, login, use_cookie
from test_auth import auth_db as auth_db

from app.admin.schemas import UserUpdate
from app.admin.service import update_user
from app.assignments.models import Assignment, Submission
from app.auth.models import AuditEvent, User
from app.courses.models import Class, ClassMember, Course, Lesson
from app.errors import APIError
from app.materials.models import Material, MaterialVersion
from app.practice.models import PracticeQuestion
from app.progress.models import LearningEvent
from app.tutor.models import ChatSession


def user_id(db, account="sv1"):
    return db.scalar(select(User.id).where(User.email == f"{account}@dutlearn.local"))


def operations(db):
    uid, cid = user_id(db), class_id(db)
    course = db.scalar(select(Course.id))
    return [
        ("PATCH", f"/admin/users/{uid}", {"full_name": "Changed"}),
        ("POST", f"/admin/users/{uid}/password", {"password": "new-password"}),
        ("PATCH", f"/admin/courses/{course}", {"name": "Changed"}),
        ("DELETE", f"/admin/courses/{course}", None),
        ("PATCH", f"/admin/classes/{cid}", {"status": "closed"}),
        ("DELETE", f"/admin/classes/{cid}", None),
        ("PATCH", f"/admin/classes/{cid}/members/{uid}", {"role": "lecturer"}),
    ]


@pytest.mark.parametrize("actor,status", [(None, 401), ("sv1", 403), ("gv1", 403)])
def test_new_admin_permissions(db_client, auth_db, actor, status):
    if actor:
        assert login(db_client, actor).status_code == 200
    for method, path, body in operations(auth_db):
        assert (
            db_client.request(method, "/api" + path, json=body, headers=CSRF).status_code == status
        )


def test_new_admin_csrf(db_client, auth_db):
    login(db_client, "admin")
    for method, path, body in operations(auth_db):
        response = db_client.request(method, "/api" + path, json=body)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_required"


def test_user_lock_reset_and_audit(db_client, auth_db):
    login(db_client)
    old_cookie = db_client.cookies["dut_session"]
    login(db_client, "admin")
    uid = user_id(auth_db)
    path = f"/api/admin/users/{uid}"
    response = db_client.patch(
        path, headers=CSRF, json={"full_name": "New name", "is_active": False}
    )
    assert response.status_code == 200 and response.json()["is_active"] is False
    admin_cookie = db_client.cookies["dut_session"]
    use_cookie(db_client, old_cookie)
    assert db_client.get("/api/auth/me").status_code == 401
    use_cookie(db_client, admin_cookie)
    assert db_client.patch(path, headers=CSRF, json={"is_active": True}).status_code == 200
    use_cookie(db_client, old_cookie)
    assert db_client.get("/api/auth/me").status_code == 401
    db_client.cookies.clear()
    assert login(db_client).status_code == 200
    old_cookie = db_client.cookies["dut_session"]
    use_cookie(db_client, admin_cookie)
    assert (
        db_client.post(
            path + "/password", headers=CSRF, json={"password": "replacement"}
        ).status_code
        == 204
    )
    use_cookie(db_client, old_cookie)
    assert db_client.get("/api/auth/me").status_code == 401
    assert login(db_client, password=PASSWORD).status_code == 401
    assert login(db_client, password="replacement").status_code == 200
    events = auth_db.scalars(
        select(AuditEvent).where(AuditEvent.target_id == uid).order_by(AuditEvent.created_at)
    ).all()
    assert [e.action for e in events] == ["update", "update", "reset_password"]
    assert events[0].detail == {"full_name": True, "is_active": True}
    assert events[-1].detail == {"password": True}
    assert all(PASSWORD not in str(e.detail) and "replacement" not in str(e.detail) for e in events)


@pytest.mark.parametrize("body", [{"system_role": "user"}, {"is_active": False}])
def test_self_lockout(db_client, auth_db, body):
    login(db_client, "admin")
    response = db_client.patch(
        f"/api/admin/users/{user_id(auth_db, 'admin')}", headers=CSRF, json=body
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "self_lockout"


def test_last_admin_guard_and_stale_actor(test_engine, auth_db):
    # No authorized actor can remove the sole active admin: self_lockout takes precedence.
    actor = auth_db.get(User, user_id(auth_db, "gv1"))
    actor.system_role = "admin"
    auth_db.commit()
    target = user_id(auth_db, "admin")
    # Exercise the final guard with a stale target-independent actor after refresh.
    update_user(auth_db, actor, target, UserUpdate(system_role="user"))
    with pytest.raises(APIError) as error:
        update_user(auth_db, actor, actor.id, UserUpdate(is_active=False))
    assert error.value.code == "self_lockout"
    auth_db.rollback()
    with Session(test_engine) as other:
        old_admin = other.get(User, target)
        with pytest.raises(HTTPException) as denied:
            update_user(other, old_admin, actor.id, UserUpdate(is_active=False))
        assert denied.value.status_code == 403


def test_admin_demotion_same_cookie(db_client, auth_db):
    login(db_client, "admin")
    first_cookie = db_client.cookies["dut_session"]
    uid = user_id(auth_db, "gv1")
    assert (
        db_client.patch(
            f"/api/admin/users/{uid}", headers=CSRF, json={"system_role": "admin"}
        ).status_code
        == 200
    )
    login(db_client, "gv1")
    second_cookie = db_client.cookies["dut_session"]
    use_cookie(db_client, first_cookie)
    assert (
        db_client.patch(
            f"/api/admin/users/{uid}", headers=CSRF, json={"system_role": "user"}
        ).status_code
        == 200
    )
    use_cookie(db_client, second_cookie)
    assert db_client.get("/api/admin/users").status_code == 403


def test_course_and_class_updates_conflicts_deletes(db_client, auth_db):
    login(db_client, "admin")
    course = db_client.post(
        "/api/admin/courses", headers=CSRF, json={"code": "CR", "name": "CRUD"}
    ).json()
    path = f"/api/admin/courses/{course['id']}"
    assert (
        db_client.patch(path, headers=CSRF, json={"code": "CR2", "name": "Changed"}).json()["code"]
        == "CR2"
    )
    existing = auth_db.scalar(select(Course.code).where(Course.id != course["id"]))
    assert db_client.patch(path, headers=CSRF, json={"code": existing}).status_code == 409
    classroom = db_client.post(
        "/api/admin/classes",
        headers=CSRF,
        json={"course_id": course["id"], "code": "CR", "term": "1"},
    ).json()
    cpath = f"/api/admin/classes/{classroom['id']}"
    assert db_client.delete(path, headers=CSRF).json()["error"]["code"] == "course_in_use"
    for body, version in [
        ({"code": "EDIT", "term": "2"}, 0),
        ({"status": "closed"}, 1),
        ({"status": "closed"}, 1),
        ({"status": "open"}, 2),
    ]:
        response = db_client.patch(cpath, headers=CSRF, json=body)
        assert response.status_code == 200 and response.json()["content_version"] == version
    db_client.post(
        "/api/admin/classes",
        headers=CSRF,
        json={"course_id": course["id"], "code": "DUP", "term": "2"},
    )
    assert db_client.patch(cpath, headers=CSRF, json={"code": "DUP"}).status_code == 409
    assert db_client.patch(cpath, headers=CSRF, json={"course_id": str(uuid4())}).status_code == 422
    assert db_client.delete(cpath, headers=CSRF).status_code == 204
    # Delete the remaining empty class, then its course.
    second = auth_db.scalar(select(Class).where(Class.code == "DUP"))
    assert db_client.delete(f"/api/admin/classes/{second.id}", headers=CSRF).status_code == 204
    assert db_client.delete(path, headers=CSRF).status_code == 204
    assert db_client.delete(path, headers=CSRF).status_code == 404


@pytest.mark.parametrize(
    "edge", ["member", "lesson", "material", "assignment", "practice", "chat", "event"]
)
def test_class_in_use_each_reference(db_client, auth_db, edge):
    login(db_client, "admin")
    course = auth_db.scalar(select(Course))
    classroom = Class(course_id=course.id, code="CR-empty", term="1")
    auth_db.add(classroom)
    auth_db.flush()
    cid, uid = classroom.id, user_id(auth_db)
    refs = {
        "member": lambda: ClassMember(class_id=cid, user_id=uid, role="student"),
        "lesson": lambda: Lesson(class_id=cid, title="Lesson"),
        "material": lambda: Material(class_id=cid, title="M", kind="text"),
        "assignment": lambda: Assignment(
            class_id=cid, title="A", instructions="I", criteria="C", created_by=uid
        ),
        "practice": lambda: PracticeQuestion(
            class_id=cid,
            kind="short",
            stem="Q",
            answer_key="A",
            explanation="E",
            origin="lecturer",
            created_by=uid,
        ),
        "chat": lambda: ChatSession(class_id=cid, user_id=uid),
        "event": lambda: LearningEvent(class_id=cid, user_id=uid, type="question_asked"),
    }
    auth_db.add(refs[edge]())
    auth_db.commit()
    response = db_client.delete(f"/api/admin/classes/{cid}", headers=CSRF)
    assert response.status_code == 409 and response.json()["error"]["code"] == "class_in_use"


def test_member_changes_recheck_same_cookie(db_client, auth_db):
    cid = class_id(auth_db)
    uid = user_id(auth_db, "gv1")
    material = Material(class_id=cid, title="Lecturers", kind="text", visibility="lecturers")
    auth_db.add(material)
    auth_db.flush()
    version = MaterialVersion(
        material_id=material.id,
        version_no=1,
        status="published",
        published_at=datetime.now(UTC),
        storage_key="unused.txt",
        checksum_sha256="a" * 64,
        created_by=uid,
    )
    assignment = Assignment(class_id=cid, title="A", instructions="I", criteria="C", created_by=uid)
    auth_db.add_all([version, assignment])
    auth_db.flush()
    auth_db.add(Submission(assignment_id=assignment.id, student_id=user_id(auth_db)))
    material.active_version_id = version.id
    auth_db.commit()
    login(db_client, "gv1")
    cookie = db_client.cookies["dut_session"]
    assert db_client.get(f"/api/assignments/{assignment.id}/submissions").status_code == 200
    login(db_client, "admin")
    path = f"/api/admin/classes/{cid}/members/{uid}"
    before = auth_db.get(Class, cid).content_version
    response = db_client.patch(path, headers=CSRF, json={"role": "student"})
    assert response.status_code == 200
    use_cookie(db_client, cookie)
    assert db_client.get(f"/api/material-versions/{version.id}/file").status_code == 404
    assert db_client.get(f"/api/assignments/{assignment.id}/submissions").status_code == 403
    login(db_client, "admin")
    assert db_client.patch(path, headers=CSRF, json={"role": "lecturer"}).status_code == 200
    auth_db.add(ChatSession(user_id=uid, class_id=cid))
    auth_db.commit()
    response = db_client.patch(path, headers=CSRF, json={"role": "student"})
    assert response.status_code == 200
    auth_db.expire_all()
    assert auth_db.get(Class, cid).content_version == before
    assert (
        db_client.patch(
            f"/api/admin/classes/{cid}/members/{uuid4()}", headers=CSRF, json={"role": "student"}
        ).status_code
        == 404
    )


def test_concurrent_admin_demotions_keep_an_admin(test_engine, auth_db):
    ids = [user_id(auth_db, "admin"), user_id(auth_db, "gv1")]
    auth_db.get(User, ids[1]).system_role = "admin"
    auth_db.commit()
    barrier = Barrier(2)

    def demote(index):
        with Session(test_engine) as db:
            actor = db.get(User, ids[index])
            barrier.wait(timeout=10)
            try:
                update_user(db, actor, ids[1 - index], UserUpdate(system_role="user"))
                return 200
            except (APIError, HTTPException) as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(demote, [0, 1]))
    assert sorted(statuses) == [200, 403]
    assert (
        auth_db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.system_role == "admin", User.is_active.is_(True))
        )
        >= 1
    )


def test_last_admin_defensive_guard_without_db():
    from unittest.mock import Mock

    # With two valid actors the count is at least two; retain a unit test for the
    # defensive count guard independently of the earlier self_lockout check.
    actor = User(id=uuid4(), email="actor@example.test", system_role="admin", is_active=True)
    target = User(id=uuid4(), email="target@example.test", system_role="admin", is_active=True)
    db = Mock(spec=Session)
    db.get.return_value = target
    db.scalar.side_effect = [target, actor, 1]
    with pytest.raises(APIError) as error:
        update_user(db, actor, target.id, UserUpdate(system_role="user"))
    assert error.value.code == "last_admin"
    db.commit.assert_not_called()


def test_cr_patch_validation_without_db():
    from pydantic import ValidationError

    from app.admin.schemas import ClassUpdate, CourseUpdate, MemberUpdate
    from app.auth.schemas import PasswordChange, PasswordInput

    for schema, body in [
        (UserUpdate, {"email": "changed@example.test"}),
        (UserUpdate, {"full_name": "   "}),
        (UserUpdate, {"is_active": None}),
        (CourseUpdate, {"code": None}),
        (ClassUpdate, {"course_id": str(uuid4())}),
        (ClassUpdate, {"status": "unknown"}),
        (MemberUpdate, {"role": "admin"}),
        (PasswordInput, {"password": ""}),
        (PasswordInput, {"password": "x" * 1025}),
        (PasswordChange, {"current_password": "x", "new_password": ""}),
    ]:
        with pytest.raises(ValidationError):
            schema.model_validate(body)
    assert UserUpdate(full_name="  Name  ").full_name == "Name"


def test_closed_class_via_admin_blocks_and_reopens_every_student_surface(
    db_client, auth_db, tmp_path, monkeypatch
):
    from app.config import get_settings
    from app.main import app
    from app.materials.models import Chunk
    from app.materials.storage import LocalStorage
    from app.rag.embedder import FakeEmbedder
    from app.rag.fake_llm import FakeLLMClient
    from app.rag.llm import get_llm_client
    from app.rag.retriever import DenseRetriever
    from app.tutor.models import ChatMessage, Citation
    from app.tutor.router import tutor_retriever

    monkeypatch.setenv("DUT_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    cid, uid = class_id(auth_db), user_id(auth_db)
    lecturer = user_id(auth_db, "gv1")
    material = Material(class_id=cid, title="Published", kind="text", visibility="students")
    assignment = Assignment(
        class_id=cid,
        title="A",
        instructions="I",
        criteria="C",
        created_by=lecturer,
        status="published",
    )
    question = PracticeQuestion(
        class_id=cid,
        kind="short",
        stem="Q",
        answer_key="A",
        explanation="E",
        created_by=lecturer,
        origin="lecturer",
        status="published",
    )
    session = ChatSession(user_id=uid, class_id=cid)
    auth_db.add_all([material, assignment, question, session])
    auth_db.flush()
    version = MaterialVersion(
        material_id=material.id,
        version_no=1,
        status="published",
        storage_key="materials/cr.txt",
        checksum_sha256="0" * 64,
        created_by=lecturer,
        published_at=datetime.now(UTC),
        page_count=1,
    )
    message = ChatMessage(
        session_id=session.id,
        role="assistant",
        asker_role="student",
        mode="answer",
        content="Test",
        status="ok",
        retriever="dense",
        model="test",
        prompt_version="test",
        latency_ms=1,
        request_id="test",
    )
    auth_db.add_all([version, message])
    auth_db.flush()
    material.active_version_id = version.id
    chunk = Chunk(
        version_id=version.id,
        ordinal=0,
        page_index=0,
        page_index_end=0,
        char_start=0,
        char_end=4,
        text="Test",
        token_count=1,
        embedding=[1.0] + [0.0] * 383,
    )
    auth_db.add(chunk)
    auth_db.flush()
    citation = Citation(
        message_id=message.id,
        version_id=version.id,
        chunk_id=chunk.id,
        page_index=0,
        excerpt="Test",
        ordinal=1,
    )
    auth_db.add(citation)
    auth_db.commit()
    LocalStorage(tmp_path).put(version.storage_key, b"Test")
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient("Test [1]")
    app.dependency_overrides[tutor_retriever] = lambda: DenseRetriever(
        FakeEmbedder(), get_settings()
    )
    login(db_client)
    student_cookie = db_client.cookies["dut_session"]
    reads = [
        f"/api/classes/{cid}",
        f"/api/classes/{cid}/materials",
        f"/api/tutor/sessions?class_id={cid}",
        f"/api/tutor/sessions/{session.id}/messages",
        f"/api/citations/{citation.id}/open",
        f"/api/material-versions/{version.id}/file",
        f"/api/classes/{cid}/assignments",
        f"/api/assignments/{assignment.id}",
        f"/api/classes/{cid}/practice",
        f"/api/classes/{cid}/progress/me",
        f"/api/assignments/{assignment.id}/submissions/me",
        f"/api/practice/{question.id}/attempts/me",
    ]
    assert all(db_client.get(path).status_code == 200 for path in reads)
    login(db_client, "admin")
    admin_cookie = db_client.cookies["dut_session"]
    baseline = auth_db.get(Class, cid).content_version
    closed = db_client.patch(f"/api/admin/classes/{cid}", headers=CSRF, json={"status": "closed"})
    assert closed.status_code == 200 and closed.json()["content_version"] == baseline + 1
    use_cookie(db_client, student_cookie)
    for path in reads:
        assert db_client.get(path).status_code == 404, path
    response = db_client.post(
        "/api/tutor/ask", headers=CSRF, json={"class_id": cid, "question": "Test?"}
    )
    assert response.status_code == 404
    use_cookie(db_client, admin_cookie)
    reopened = db_client.patch(f"/api/admin/classes/{cid}", headers=CSRF, json={"status": "open"})
    assert reopened.json()["content_version"] == baseline + 2
    # Admin membership is still required, even though this actor can manage the class.
    assert db_client.get(f"/api/classes/{cid}").status_code == 404
    use_cookie(db_client, student_cookie)
    for path in reads:
        assert db_client.get(path).status_code == 200, path


def test_admin_missing_targets(db_client, auth_db):
    login(db_client, "admin")
    uid = uuid4()
    for method, path, body in [
        ("PATCH", f"/users/{uid}", {"full_name": "X"}),
        ("POST", f"/users/{uid}/password", {"password": "new-password"}),
        ("PATCH", f"/courses/{uid}", {"name": "X"}),
        ("DELETE", f"/courses/{uid}", None),
        ("PATCH", f"/classes/{uid}", {"code": "X"}),
        ("DELETE", f"/classes/{uid}", None),
    ]:
        response = db_client.request(method, "/api/admin" + path, headers=CSRF, json=body)
        assert response.status_code == 404
