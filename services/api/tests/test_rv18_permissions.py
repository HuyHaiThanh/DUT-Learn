"""RV18: permission branches the endpoint-by-endpoint coverage audit found untested."""

import re
from uuid import uuid4

import pytest
from test_materials import account, class_id
from test_materials import material_db as material_db
from test_progress import results as results
from test_tutor import tutor as tutor

from app.main import app

CSRF = {"X-DUT-CSRF": "1"}
PUBLIC = {("GET", "/api/health"), ("POST", "/api/auth/login")}


def protected_routes() -> list[tuple[str, str]]:
    # The OpenAPI schema lists every mounted endpoint, including future ones.
    return [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if path.startswith("/api") and (method.upper(), path) not in PUBLIC
    ]


def concrete(path: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: "1" if m.group(1) == "page" else str(uuid4()), path)


def test_route_inventory_is_complete():
    # Guards the generic test below against silently matching nothing.
    assert len(protected_routes()) >= 60


@pytest.mark.parametrize(("method", "path"), protected_routes())
def test_every_protected_route_requires_a_session(db_client, method, path):
    db_client.cookies.clear()
    response = db_client.request(method, concrete(path), headers=CSRF)
    assert response.status_code == 401, (method, path, response.status_code, response.text)


# --- Closed class: a student gets 404 (not 403) on every lecturer action ---------


@pytest.fixture(params=["closed", "open"])
def closed_world(request, db_client, material_db):
    from sqlalchemy import select

    from app.auth.models import User
    from app.courses.models import Class, Lesson
    from app.materials.models import Material, MaterialVersion
    from app.practice.models import PracticeQuestion

    db = material_db
    cid = class_id(db, "KTLT-CLOSED")
    lecturer = db.scalars(select(User).where(User.email == "gv1@dutlearn.local")).one()
    lesson = Lesson(class_id=cid, title="Bài đóng", is_published=True)
    db.add(lesson)
    db.flush()
    material = Material(class_id=cid, lesson_id=lesson.id, title="Học liệu", kind="text")
    db.add(material)
    db.flush()
    version = MaterialVersion(
        material_id=material.id,
        version_no=1,
        status="ready",
        storage_key="closed.md",
        checksum_sha256="0" * 64,
        created_by=lecturer.id,
    )
    question = PracticeQuestion(
        class_id=cid,
        kind="mcq",
        stem="Câu",
        options=["A", "B"],
        answer_key="0",
        explanation="Vì",
        origin="lecturer",
        status="draft",
        created_by=lecturer.id,
    )
    db.add_all([version, question])
    if request.param == "open":
        # Control: the same request in an open class is a 403, so the 404 above
        # really comes from the closed-class rule, not from a wrong object id.
        db.get(Class, cid).status = "open"
    db.commit()
    account(db_client, db, "sv1")
    return {
        "expected": 404 if request.param == "closed" else 403,
        "class": cid,
        "lesson": lesson.id,
        "material": material.id,
        "version": version.id,
        "question": question.id,
    }


CLOSED_LECTURER_ACTIONS = [
    ("POST", "/api/classes/{class}/lessons", {"title": "Mới"}),
    ("PATCH", "/api/lessons/{lesson}", {"title": "Đổi"}),
    ("DELETE", "/api/lessons/{lesson}", None),
    ("PATCH", "/api/materials/{material}", {"title": "Đổi"}),
    ("DELETE", "/api/materials/{material}", None),
    ("GET", "/api/material-versions/{version}", None),
    ("POST", "/api/material-versions/{version}/publish", None),
    ("POST", "/api/material-versions/{version}/revoke", None),
    ("POST", "/api/material-versions/{version}/reprocess", None),
    ("POST", "/api/classes/{class}/practice", None),
    ("PATCH", "/api/practice/{question}", {"stem": "Đổi"}),
    ("DELETE", "/api/practice/{question}", None),
    ("POST", "/api/practice/{question}/approve", None),
    ("POST", "/api/practice/{question}/publish", None),
    ("POST", "/api/practice/{question}/retire", None),
    ("POST", "/api/classes/{class}/practice/generate", None),
    ("GET", "/api/classes/{class}/progress", None),
]


@pytest.mark.parametrize(("method", "template", "body"), CLOSED_LECTURER_ACTIONS)
def test_closed_class_student_gets_404_on_lecturer_actions(
    db_client, closed_world, method, template, body
):
    path = template.format(**closed_world)
    if template == "/api/classes/{class}/practice":
        body = {"kind": "mcq", "stem": "C", "options": ["A", "B"], "answer_key": "0"}
    if template.endswith("/generate"):
        body = {"material_id": str(closed_world["material"]), "page_from": 1, "page_to": 1}
    response = db_client.request(method, path, headers=CSRF, json=body)
    assert response.status_code == closed_world["expected"], (
        method,
        path,
        response.status_code,
        response.text,
    )


def test_closed_class_student_cannot_upload(db_client, closed_world):
    response = db_client.post(
        f"/api/classes/{closed_world['class']}/materials",
        headers=CSRF,
        data={"title": "Bài"},
        files={"file": ("a.md", b"# A", "text/markdown")},
    )
    assert response.status_code == closed_world["expected"]
    response = db_client.post(
        f"/api/materials/{closed_world['material']}/versions",
        headers=CSRF,
        files={"file": ("a.md", b"# A", "text/markdown")},
    )
    assert response.status_code == closed_world["expected"]


# --- Page text of a withdrawn version ------------------------------------------


def test_page_text_denied_after_revoke_for_students_only(db_client, material_db):
    from test_publish import post, ready

    _, version = ready(db_client, material_db)
    assert post(db_client, version, "publish").status_code == 200
    path = f"/api/material-versions/{version.id}/pages/0/text"
    account(db_client, material_db, "sv1")
    assert db_client.get(path).status_code == 200
    account(db_client, material_db, "gv1")
    assert post(db_client, version, "revoke").status_code == 200
    assert db_client.get(path).status_code == 200  # Lecturers keep reviewing history.
    account(db_client, material_db, "sv1")
    assert db_client.get(path).status_code == 404


# --- POST /events: reference, membership and role branches ---------------------


def test_event_denials_by_membership_role_and_reference_class(tutor, results):
    from datetime import UTC, datetime

    from sqlalchemy import select
    from test_progress import event

    from app.courses.models import ClassMember

    db, material = tutor.db, tutor.materials[0]
    grade = results[3]
    grade.status, grade.published_at = "published", datetime.now(UTC)
    # Student 0 also joins class 1, so only the explicit reference-class check differs.
    db.add(ClassMember(class_id=tutor.classes[1].id, user_id=tutor.users[0].id, role="student"))
    db.commit()
    for actor in (2, 4):  # Student of another class; admin without membership.
        tutor.actor[0] = actor
        assert event(tutor, "material_opened", material.id).status_code == 404
    tutor.actor[0] = 1  # A lecturer has no own grade to view.
    assert event(tutor, "feedback_viewed", grade.id).status_code == 404
    tutor.actor[0] = 0
    assert event(tutor, "material_opened", material.id, tutor.classes[1].id).status_code == 404
    assert event(tutor, "feedback_viewed", grade.id, tutor.classes[1].id).status_code == 404
    assert event(tutor, "material_opened", material.id).status_code == 204
    assert event(tutor, "feedback_viewed", grade.id).status_code == 204
    # A student promoted to lecturer still owns the graded submission, but feedback
    # events are a student activity.
    member = db.scalar(
        select(ClassMember).where(
            ClassMember.class_id == tutor.classes[0].id, ClassMember.user_id == tutor.users[0].id
        )
    )
    member.role = "lecturer"
    db.commit()
    assert event(tutor, "feedback_viewed", grade.id).status_code == 404
    member.role = "student"
    tutor.classes[0].status = "closed"
    db.commit()
    assert event(tutor, "material_opened", material.id).status_code == 404
    assert event(tutor, "feedback_viewed", grade.id).status_code == 404
