"""RV32: a membership removed between the access check and a later role read must not
widen what the caller sees (I1). The first check is stubbed to pass, as it did in the race."""

import pytest
from fastapi import HTTPException
from sqlalchemy import delete
from test_practice import MCQ
from test_tutor import tutor as tutor

from app.assignments import router as assignment_router
from app.assignments import service as assignments
from app.assignments.models import Assignment
from app.auth.models import User
from app.courses.models import ClassMember
from app.errors import APIError
from app.materials.models import MaterialVersion
from app.materials.publication import change_publication
from app.practice import service as practice
from app.practice.models import PracticeQuestion
from app.tutor import service as tutor_service
from app.tutor.models import Citation


def drop_membership(world, index):
    world.db.execute(
        delete(ClassMember).where(
            ClassMember.class_id == world.classes[0].id,
            ClassMember.user_id == world.users[index].id,
        )
    )
    world.db.commit()


def test_draft_assignment_hidden_after_membership_removed(tutor, monkeypatch):
    db, classroom = tutor.db, tutor.classes[0]
    draft = Assignment(
        class_id=classroom.id,
        lesson_id=tutor.lesson.id,
        title="Nháp",
        instructions="",
        criteria="",
        created_by=tutor.users[1].id,
    )
    db.add(draft)
    db.commit()
    monkeypatch.setattr(assignments, "access", lambda *args, **kwargs: None)
    drop_membership(tutor, 0)
    student = db.get(User, tutor.users[0].id)
    with pytest.raises(HTTPException) as listed:
        assignment_router.list_assignments(classroom.id, db, student)
    assert listed.value.status_code == 404
    with pytest.raises(HTTPException) as opened:
        assignments.assignment(db, student, draft.id)
    assert opened.value.status_code == 404


def test_draft_question_hidden_after_membership_removed(tutor, monkeypatch):
    db = tutor.db
    question = PracticeQuestion(
        **MCQ, class_id=tutor.classes[0].id, created_by=tutor.users[1].id, origin="lecturer"
    )
    db.add(question)
    db.commit()
    monkeypatch.setattr(practice, "require_class_member", lambda *args, **kwargs: None)
    drop_membership(tutor, 0)
    with pytest.raises(HTTPException) as caught:
        practice.question_for_member(db, db.get(User, tutor.users[0].id), question.id)
    assert caught.value.status_code == 404


def test_history_revalidates_after_membership_removed(tutor, monkeypatch):
    session_id = tutor.post().json()["session_id"]
    db = tutor.db
    change_publication(
        db,
        db.get(User, tutor.users[1].id),
        db.get(MaterialVersion, tutor.versions[1].id),
        publish=False,
    )
    monkeypatch.setattr(tutor_service, "require_open_class", lambda *args, **kwargs: None)
    drop_membership(tutor, 0)
    student = db.get(User, tutor.users[0].id)
    answer = [
        m for m in tutor_service.list_messages(db, student, session_id) if m.role == "assistant"
    ]
    assert answer and all(not m.citations for m in answer)


def test_lecturer_answer_source_closed_after_membership_removed(tutor, monkeypatch):
    tutor.actor[0] = 1
    body = tutor.post().json()
    db = tutor.db
    citation = db.get(Citation, body["citations"][0]["id"])
    monkeypatch.setattr(tutor_service, "require_open_class", lambda *args, **kwargs: None)
    db.execute(
        delete(ClassMember).where(
            ClassMember.class_id == tutor.classes[0].id,
            ClassMember.user_id == tutor.users[1].id,
        )
    )
    db.commit()
    with pytest.raises(APIError) as caught:
        tutor_service.open_citation(db, db.get(User, tutor.users[1].id), citation.id)
    assert caught.value.status_code == 410
