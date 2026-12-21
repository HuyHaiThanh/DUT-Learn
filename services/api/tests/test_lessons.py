from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.auth.models import AuditEvent, SessionToken, User
from app.auth.security import token_hash
from app.courses.models import Class, ClassMember, Course, Lesson
from app.courses.schemas import LessonCreate, LessonUpdate

CSRF = {"X-DUT-CSRF": "1"}


@pytest.fixture
def lesson_data(test_engine: Engine):
    with Session(test_engine) as db:
        course = Course(code=f"T07-{uuid4().hex}", name="Kỹ thuật lập trình")
        db.add(course)
        db.flush()
        classroom = Class(course_id=course.id, code="T07", term="2026-2027.1")
        other = Class(course_id=course.id, code="OTHER", term="2026-2027.1")
        db.add_all([classroom, other])
        db.flush()
        tokens = {}
        actors = {}
        for name, role, target in [
            ("lecturer", "lecturer", classroom),
            ("student", "student", classroom),
            ("other_lecturer", "lecturer", other),
            ("other_student", "student", other),
            ("admin", None, None),
        ]:
            user = User(
                email=f"{uuid4().hex}@example.test",
                full_name=name,
                password_hash="unused",
                system_role="admin" if name == "admin" else "user",
            )
            db.add(user)
            db.flush()
            if role:
                db.add(ClassMember(class_id=target.id, user_id=user.id, role=role))
            token = uuid4().hex
            db.add(
                SessionToken(
                    user_id=user.id,
                    token_hash=token_hash(token),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
            tokens[name] = token
            actors[name] = user.id
        published = Lesson(
            class_id=classroom.id,
            title="Đã công bố",
            position=2,
            is_published=True,
            created_at=datetime.now(UTC) - timedelta(days=1),
        )
        draft = Lesson(class_id=classroom.id, title="Nháp", position=2, is_published=False)
        foreign = Lesson(class_id=other.id, title="Lớp khác", position=0, is_published=True)
        db.add_all([published, draft, foreign])
        db.commit()
        yield db, classroom, published, draft, foreign, tokens, actors


def authenticate(client, data, actor):
    client.cookies.clear()
    if actor:
        client.cookies.set("dut_session", data[5][actor])


@pytest.mark.parametrize(
    "actor,read,write",
    [
        ("lecturer", 200, 200),
        ("student", 200, 403),
        ("other_lecturer", 404, 404),
        ("other_student", 404, 404),
        ("admin", 404, 404),
        (None, 401, 401),
    ],
)
def test_permission_matrix(db_client: TestClient, lesson_data, actor, read, write):
    authenticate(db_client, lesson_data, actor)
    classroom, lesson = lesson_data[1:3]
    assert db_client.get(f"/api/classes/{classroom.id}").status_code == read
    assert db_client.post(
        f"/api/classes/{classroom.id}/lessons", headers=CSRF, json={"title": "Mới"}
    ).status_code == (201 if write == 200 else write)
    assert (
        db_client.patch(
            f"/api/lessons/{lesson.id}", headers=CSRF, json={"title": "Sửa"}
        ).status_code
        == write
    )


@pytest.mark.parametrize(
    "actor", ["lecturer", "student", "other_lecturer", "other_student", "admin", None]
)
def test_csrf_required(db_client, lesson_data, actor):
    authenticate(db_client, lesson_data, actor)
    assert (
        db_client.post(
            f"/api/classes/{lesson_data[1].id}/lessons", json={"title": "Mới"}
        ).status_code
        == 403
    )
    assert (
        db_client.patch(
            f"/api/lessons/{lesson_data[2].id}", json={"is_published": False}
        ).status_code
        == 403
    )


def test_detail_visibility_and_fields(db_client, lesson_data):
    _, classroom, published, draft, *_ = lesson_data
    for actor, expected in [("student", [published.id]), ("lecturer", [published.id, draft.id])]:
        authenticate(db_client, lesson_data, actor)
        response = db_client.get(f"/api/classes/{classroom.id}")
        assert response.status_code == 200
        data = response.json()
        assert {
            "id",
            "course_id",
            "code",
            "term",
            "status",
            "content_version",
            "role",
            "course_code",
            "course_name",
            "lessons",
            "lecturers",
        } == set(data)
        assert data["role"] == actor and data["course_name"] == "Kỹ thuật lập trình"
        assert [item["id"] for item in data["lessons"]] == [str(i) for i in expected]


def test_foreign_missing_and_closed(db_client, lesson_data):
    db, classroom, lesson, _, foreign, *_ = lesson_data
    authenticate(db_client, lesson_data, "lecturer")
    for lesson_id in [foreign.id, uuid4()]:
        assert (
            db_client.patch(
                f"/api/lessons/{lesson_id}", headers=CSRF, json={"title": "Không được"}
            ).status_code
            == 404
        )
    classroom.status = "closed"
    db.commit()
    authenticate(db_client, lesson_data, "student")
    assert db_client.get(f"/api/classes/{classroom.id}").status_code == 404
    assert (
        db_client.post(
            f"/api/classes/{classroom.id}/lessons", headers=CSRF, json={"title": "Không được"}
        ).status_code
        == 404
    )
    assert (
        db_client.patch(
            f"/api/lessons/{lesson.id}", headers=CSRF, json={"title": "Không được"}
        ).status_code
        == 404
    )
    authenticate(db_client, lesson_data, "lecturer")
    assert db_client.get(f"/api/classes/{classroom.id}").status_code == 200
    assert (
        db_client.post(
            f"/api/classes/{classroom.id}/lessons", headers=CSRF, json={"title": "Lớp đóng"}
        ).status_code
        == 201
    )
    assert (
        db_client.patch(
            f"/api/lessons/{lesson.id}", headers=CSRF, json={"title": "Vẫn sửa"}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "a" * 201},
        {"title": None},
        {"title": "X", "position": -1},
    ],
)
def test_validation(db_client, lesson_data, body):
    authenticate(db_client, lesson_data, "lecturer")
    assert (
        db_client.post(
            f"/api/classes/{lesson_data[1].id}/lessons", headers=CSRF, json=body
        ).status_code
        == 422
    )
    assert (
        db_client.patch(f"/api/lessons/{lesson_data[2].id}", headers=CSRF, json=body).status_code
        == 422
    )


def test_create_update_order_and_audit(db_client, lesson_data):
    db, classroom, _, _, _, _, actors = lesson_data
    authenticate(db_client, lesson_data, "lecturer")
    created = []
    for title in ["  Bài mới  ", "Bài tiếp"]:
        response = db_client.post(
            f"/api/classes/{classroom.id}/lessons", headers=CSRF, json={"title": title}
        )
        assert response.status_code == 201
        created.append(response.json())
    assert [item["position"] for item in created] == [3, 4]
    assert created[0]["title"] == "Bài mới" and not created[0]["is_published"]
    response = db_client.patch(
        f"/api/lessons/{created[0]['id']}",
        headers=CSRF,
        json={"title": "  Đổi tên  ", "position": 0, "is_published": True},
    )
    assert response.status_code == 200
    assert response.json() == {
        **created[0],
        "title": "Đổi tên",
        "position": 0,
        "is_published": True,
    }
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.actor_id == actors["lecturer"])
        .order_by(AuditEvent.created_at)
    ).all()
    assert [event.action for event in events] == ["lesson.create", "lesson.create", "lesson.update"]
    assert events[0].detail == {"title": "Bài mới", "position": 3, "is_published": False}
    assert events[-1].detail == {"title": "Đổi tên", "position": 0, "is_published": True}
    assert all(event.target_type == "lesson" for event in events)
    response = db_client.patch(
        f"/api/lessons/{created[0]['id']}", headers=CSRF, json={"is_published": False}
    )
    assert response.status_code == 200
    authenticate(db_client, lesson_data, "student")
    assert created[0]["id"] not in [
        item["id"] for item in db_client.get(f"/api/classes/{classroom.id}").json()["lessons"]
    ]


def test_first_and_explicit_position(db_client, lesson_data):
    db, classroom, *_ = lesson_data
    empty = Class(course_id=classroom.course_id, code="EMPTY", term="2026")
    db.add(empty)
    db.flush()
    db.add(ClassMember(class_id=empty.id, user_id=lesson_data[6]["lecturer"], role="lecturer"))
    db.commit()
    authenticate(db_client, lesson_data, "lecturer")
    for body, position in [
        ({"title": "Đầu"}, 0),
        ({"title": "Chỉ định", "position": 8}, 8),
        ({"title": "Tiếp"}, 9),
    ]:
        response = db_client.post(f"/api/classes/{empty.id}/lessons", headers=CSRF, json=body)
        assert response.status_code == 201 and response.json()["position"] == position


@pytest.mark.parametrize("schema", [LessonCreate, LessonUpdate])
@pytest.mark.parametrize("title", ["", "   ", "x" * 201, None])
def test_title_schema_without_db(schema, title):
    with pytest.raises(ValidationError):
        schema(title=title)


def test_patch_schema_without_db():
    assert LessonCreate(title="  Bài học  ").title == "Bài học"
    assert LessonUpdate().model_fields_set == set()
    for field in ["title", "position", "is_published"]:
        with pytest.raises(ValidationError):
            LessonUpdate(**{field: None})


@pytest.mark.parametrize(
    "actor,status",
    [
        (None, 401),
        ("student", 403),
        ("other_lecturer", 404),
        ("other_student", 404),
        ("admin", 404),
        ("lecturer", 204),
    ],
)
def test_delete_lesson_permission_and_success(db_client, lesson_data, actor, status):
    authenticate(db_client, lesson_data, actor)
    path = f"/api/lessons/{lesson_data[3].id}"
    assert db_client.delete(path).status_code == 403
    assert db_client.delete(path, headers=CSRF).status_code == status
    if status == 204:
        assert db_client.delete(path, headers=CSRF).status_code == 404


@pytest.mark.parametrize("edge", ["material", "assignment", "practice", "chat"])
def test_delete_lesson_in_use_each_reference(db_client, lesson_data, edge):
    from app.assignments.models import Assignment
    from app.materials.models import Material
    from app.practice.models import PracticeQuestion
    from app.tutor.models import ChatSession

    db, classroom, _, lesson, _, _, actors = lesson_data
    uid = actors["lecturer"]
    refs = {
        "material": lambda: Material(
            class_id=classroom.id, lesson_id=lesson.id, title="M", kind="text"
        ),
        "assignment": lambda: Assignment(
            class_id=classroom.id,
            lesson_id=lesson.id,
            title="A",
            instructions="I",
            criteria="C",
            created_by=uid,
        ),
        "practice": lambda: PracticeQuestion(
            class_id=classroom.id,
            lesson_id=lesson.id,
            kind="short",
            stem="Q",
            answer_key="A",
            explanation="E",
            origin="lecturer",
            created_by=uid,
        ),
        "chat": lambda: ChatSession(class_id=classroom.id, lesson_id=lesson.id, user_id=uid),
    }
    db.add(refs[edge]())
    db.commit()
    authenticate(db_client, lesson_data, "lecturer")
    response = db_client.delete(f"/api/lessons/{lesson.id}", headers=CSRF)
    assert response.status_code == 409 and response.json()["error"]["code"] == "lesson_in_use"


def test_deleted_lesson_cannot_be_reused_or_patched(db_client, lesson_data):
    authenticate(db_client, lesson_data, "lecturer")
    classroom, lesson = lesson_data[1], lesson_data[3]
    path = f"/api/lessons/{lesson.id}"
    assert db_client.delete(path, headers=CSRF).status_code == 204
    created = db_client.post(
        f"/api/classes/{classroom.id}/practice",
        headers=CSRF,
        json={
            "lesson_id": str(lesson.id),
            "kind": "short",
            "stem": "Question",
            "answer_key": "Answer",
            "explanation": "Explanation",
        },
    )
    assert created.status_code in {404, 409}, created.text
    patched = db_client.patch(path, headers=CSRF, json={"title": "Old editor"})
    assert patched.status_code in {404, 409}, patched.text


@pytest.mark.parametrize("operation", ["practice", "patch"])
def test_lesson_deleted_between_validation_and_write(
    db_client, lesson_data, test_engine, monkeypatch, operation
):
    from sqlalchemy import delete

    from app.courses import router as courses_router
    from app.courses import service as courses
    from app.practice import service as practice

    authenticate(db_client, lesson_data, "lecturer")
    classroom, lesson = lesson_data[1], lesson_data[3]
    lesson_id = lesson.id

    def delete_in_other_transaction():
        with test_engine.begin() as connection:
            connection.execute(delete(Lesson).where(Lesson.id == lesson_id))

    if operation == "practice":
        original = practice.validate_lesson

        def validate_then_delete(db, class_id, lid):
            original(db, class_id, lid)
            delete_in_other_transaction()

        monkeypatch.setattr(practice, "validate_lesson", validate_then_delete)
        response = db_client.post(
            f"/api/classes/{classroom.id}/practice",
            headers=CSRF,
            json={
                "lesson_id": str(lesson_id),
                "kind": "short",
                "stem": "Question",
                "answer_key": "Answer",
                "explanation": "Explanation",
            },
        )
    else:
        original = courses.update_lesson

        def delete_then_update(db, actor, record, data):
            delete_in_other_transaction()
            return original(db, actor, record, data)

        monkeypatch.setattr(courses_router, "update_lesson", delete_then_update)
        response = db_client.patch(
            f"/api/lessons/{lesson_id}", headers=CSRF, json={"title": "Old editor"}
        )
        # RV4: the lesson row is locked and re-read before the write, so a lesson
        # deleted meanwhile is reported as gone (I1), not as a generic conflict.
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "not_found"
        return
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "conflict"
    assert response.json()["error"]["message"] == (
        "Dữ liệu liên quan vừa thay đổi. Vui lòng tải lại trang."
    )


@pytest.mark.parametrize("later_role,closed", [(None, False), ("student", True)])
def test_detail_membership_change_after_check_is_404(
    db_client, lesson_data, monkeypatch, later_role, closed
):
    """RV17: losing access between the dependency check and the reread is a 404, not 500."""
    from app.courses import service

    db, classroom, *_ = lesson_data
    if closed:
        classroom.status = "closed"
        db.commit()
    authenticate(db_client, lesson_data, "lecturer")
    monkeypatch.setattr(service, "class_role", lambda *_args: later_role)
    assert db_client.get(f"/api/classes/{classroom.id}").status_code == 404
