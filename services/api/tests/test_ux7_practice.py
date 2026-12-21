"""UX7: review schedule, own last attempt, question reports."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.courses.models import ClassMember
from app.notifications.models import Notification
from app.practice.models import PracticeAttempt
from app.practice.review import review_due
from tests.test_practice import CSRF, attempt, create, login
from tests.test_practice import practice_data as practice_data

T0 = datetime(2026, 12, 1, 8, tzinfo=UTC)


def at(days: int) -> datetime:
    return T0 + timedelta(days=days)


@pytest.mark.parametrize(
    "attempts,expected",
    [
        ([], None),
        ([(True, at(0))], None),
        ([(True, at(0)), (True, at(1))], None),
        ([(False, at(0))], at(1)),
        ([(False, at(0)), (True, at(2))], at(5)),
        ([(False, at(0)), (True, at(2)), (True, at(5))], at(12)),
        ([(False, at(0)), (True, at(2)), (True, at(5)), (True, at(12))], None),
        ([(False, at(0)), (True, at(2)), (False, at(3))], at(4)),
        ([(False, at(0)), (None, at(1))], at(1)),
        # order of input does not matter
        ([(True, at(2)), (False, at(0))], at(5)),
    ],
)
def test_review_due(attempts, expected):
    assert review_due(attempts) == expected


def backdate(db, question_id, student_id, days):
    db.execute(
        update(PracticeAttempt)
        .where(
            PracticeAttempt.question_id == question_id,
            PracticeAttempt.student_id == student_id,
        )
        .values(submitted_at=datetime.now(UTC) - timedelta(days=days))
    )
    db.commit()


def test_review_list_has_only_due_own_questions(db_client, practice_data):
    db, classroom, _, actors, _ = practice_data
    wrong = create(db_client, practice_data, publish=True)
    right = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    assert attempt(db_client, wrong, "0").json()["is_correct"] is False
    assert attempt(db_client, right, "1").json()["is_correct"] is True
    # just answered wrong: due tomorrow, not yet
    path = f"/api/classes/{classroom.id}/practice/review"
    assert db_client.get(path).json() == []
    backdate(db, wrong["id"], actors["student"], 2)
    body = db_client.get(path).json()
    assert [q["id"] for q in body] == [wrong["id"]]
    assert "answer_key" not in body[0] and "explanation" not in body[0]
    assert body[0]["my_last"]["is_correct"] is False
    # the peer never answered: nothing due for them
    login(db_client, practice_data, "peer")
    assert db_client.get(path).json() == []


@pytest.mark.parametrize(
    "actor,status",
    [(None, 401), ("lecturer", 403), ("other_student", 404), ("admin", 404), ("student", 200)],
)
def test_review_permissions(db_client, practice_data, actor, status):
    login(db_client, practice_data, actor)
    assert (
        db_client.get(f"/api/classes/{practice_data[1].id}/practice/review").status_code == status
    )


def test_list_shows_only_callers_last_attempt(db_client, practice_data):
    db, classroom, _, actors, _ = practice_data
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "peer")
    attempt(db_client, question, "0")
    login(db_client, practice_data, "student")
    row = next(
        q
        for q in db_client.get(f"/api/classes/{classroom.id}/practice").json()
        if q["id"] == question["id"]
    )
    assert row["my_last"] is None and row["review_due_at"] is None and row["my_attempts"] == 0
    attempt(db_client, question, "0")
    row = next(
        q
        for q in db_client.get(f"/api/classes/{classroom.id}/practice").json()
        if q["id"] == question["id"]
    )
    assert row["my_last"]["is_correct"] is False and row["review_due_at"] is not None


def report(client, question, reason="wrong_key", note=None):
    body = {"reason": reason}
    if note is not None:
        body["note"] = note
    return client.post(f"/api/practice/{question['id']}/reports", headers=CSRF, json=body)


def test_report_flow(db_client, practice_data):
    db, classroom, _, actors, _ = practice_data
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    response = report(db_client, question)
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_attempted"
    attempt(db_client, question, "0")
    response = report(db_client, question, note="  Đáp án phải là 1  ")
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["note"] == "Đáp án phải là 1"
    again = report(db_client, question, reason="unclear")
    assert again.status_code == 409 and again.json()["error"]["code"] == "report_exists"
    notes = db.scalars(
        select(Notification).where(
            Notification.type == "practice_reported", Notification.ref_id == question["id"]
        )
    ).all()
    assert {n.user_id for n in notes} == {actors["lecturer"]}

    # students cannot read reports; other class lecturer gets 404
    path = f"/api/classes/{classroom.id}/practice/reports"
    assert db_client.get(path).status_code == 403
    login(db_client, practice_data, "other_lecturer")
    assert db_client.get(path).status_code == 404
    resolve = f"/api/practice-reports/{created['id']}/resolve"
    assert db_client.post(resolve, headers=CSRF).status_code == 404
    login(db_client, practice_data, "student")
    assert db_client.post(resolve, headers=CSRF).status_code == 403

    login(db_client, practice_data, "lecturer")
    listed = db_client.get(path).json()
    assert [r["id"] for r in listed] == [created["id"]]
    assert listed[0]["student_name"] == "student"
    done = db_client.post(resolve, headers=CSRF)
    assert done.status_code == 200 and done.json()["resolved_at"] is not None
    assert db_client.get(path).json() == []
    assert len(db_client.get(path, params={"include_resolved": True}).json()) == 1

    # once resolved the student may report again
    login(db_client, practice_data, "student")
    assert report(db_client, question, reason="other").status_code == 201


@pytest.mark.parametrize(
    "actor,status", [(None, 401), ("other_student", 404), ("admin", 404), ("lecturer", 403)]
)
def test_report_permissions(db_client, practice_data, actor, status):
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, actor)
    assert report(db_client, question).status_code == status


def test_report_draft_question_hidden(db_client, practice_data):
    question = create(db_client, practice_data)
    login(db_client, practice_data, "student")
    assert report(db_client, question).status_code == 404


def test_report_validation(db_client, practice_data):
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    attempt(db_client, question, "1")
    assert report(db_client, question, reason="spam").status_code == 422
    assert report(db_client, question, note="x" * 501).status_code == 422
    response = db_client.post(
        f"/api/practice/{question['id']}/reports",
        headers=CSRF,
        json={"reason": "other", "extra": 1},
    )
    assert response.status_code == 422


def test_resolve_unknown_report(db_client, practice_data):
    login(db_client, practice_data, "lecturer")
    assert (
        db_client.post(f"/api/practice-reports/{uuid4()}/resolve", headers=CSRF).status_code == 404
    )


@pytest.mark.parametrize("how", ["retire", "patch"])
def test_report_retired_question_404(db_client, practice_data, how):
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    attempt(db_client, question, "0")
    login(db_client, practice_data, "lecturer")
    if how == "retire":
        path = f"/api/practice/{question['id']}/retire"
        assert db_client.post(path, headers=CSRF).status_code == 200
    else:
        body = {"stem": "1 + 1 = ?"}
        path = f"/api/practice/{question['id']}"
        assert db_client.patch(path, headers=CSRF, json=body).status_code == 200
    login(db_client, practice_data, "student")
    assert report(db_client, question).status_code == 404
    # nor is it due for review any more, even when overdue
    backdate(practice_data[0], question["id"], practice_data[3]["student"], 5)
    review = db_client.get(f"/api/classes/{practice_data[1].id}/practice/review").json()
    assert question["id"] not in [q["id"] for q in review]


def test_review_closed_class_404(db_client, practice_data):
    db, classroom, *_ = practice_data
    classroom.status = "closed"
    db.commit()
    login(db_client, practice_data, "student")
    assert db_client.get(f"/api/classes/{classroom.id}/practice/review").status_code == 404


def test_resolve_admin_retired_and_idempotent(db_client, practice_data):
    db, classroom, _, actors, _ = practice_data
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    attempt(db_client, question, "0")
    created = report(db_client, question).json()
    login(db_client, practice_data, "lecturer")
    assert db_client.post(f"/api/practice/{question['id']}/retire", headers=CSRF).status_code == 200
    resolve = f"/api/practice-reports/{created['id']}/resolve"
    login(db_client, practice_data, "admin")
    assert db_client.post(resolve, headers=CSRF).status_code == 404
    login(db_client, practice_data, "student")
    assert db_client.post(resolve, headers=CSRF).status_code == 403
    login(db_client, practice_data, "lecturer")
    first = db_client.post(resolve, headers=CSRF).json()
    second = db_client.post(resolve, headers=CSRF).json()
    assert first["resolved_at"] is not None and second["resolved_at"] == first["resolved_at"]


def test_report_notice_hidden_after_role_change(db_client, practice_data):
    db, classroom, _, actors, _ = practice_data
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    attempt(db_client, question, "0")
    assert report(db_client, question).status_code == 201
    login(db_client, practice_data, "lecturer")
    notices = [
        n
        for n in db_client.get("/api/me/notifications").json()["items"]
        if n["type"] == "practice_reported"
    ]
    assert notices and notices[0]["target"]["id"] == question["id"]
    db.execute(
        update(ClassMember)
        .where(ClassMember.class_id == classroom.id, ClassMember.user_id == actors["lecturer"])
        .values(role="student")
    )
    db.commit()
    kinds = [n["type"] for n in db_client.get("/api/me/notifications").json()["items"]]
    assert "practice_reported" not in kinds
