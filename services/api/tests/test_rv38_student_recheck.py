"""RV38: student writes re-check access under locks held through commit (I1)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_practice import MCQ
from test_rv1_races import wait_for_blocked
from test_tutor import tutor as tutor

from app.assignments import service as assignments
from app.assignments.models import Assignment, SubmissionVersion
from app.assignments.schemas import SubmissionCreate
from app.auth.models import User
from app.courses.models import Class, ClassMember
from app.practice import service as practice
from app.practice.models import PracticeAttempt, PracticeQuestion
from app.practice.schemas import AttemptCreate
from app.progress.models import LearningEvent


def published_question(world) -> PracticeQuestion:
    question = PracticeQuestion(
        **MCQ,
        class_id=world.classes[0].id,
        created_by=world.users[1].id,
        origin="lecturer",
        status="published",
    )
    world.db.add(question)
    world.db.commit()
    return question


@pytest.mark.parametrize("operation", ["practice", "submission"])
@pytest.mark.parametrize("loss, expected", [("removed", 404), ("closed", 404), ("inactive", 403)])
def test_student_write_rechecks_after_wait(tutor, test_engine, operation, loss, expected):
    db = tutor.db
    student_id, class_id = tutor.users[0].id, tutor.classes[0].id
    question = published_question(tutor)
    item = Assignment(
        class_id=class_id,
        created_by=tutor.users[1].id,
        title="Bài 1",
        instructions="",
        criteria="",
        status="published",
    )
    db.add(item)
    db.commit()
    question_id, assignment_id = question.id, item.id
    before = {
        model: set(db.scalars(select(model.id)))
        for model in (PracticeAttempt, SubmissionVersion, LearningEvent)
    }
    ready = Barrier(2)
    pids: list[int] = []

    def writer():
        with Session(test_engine) as worker:
            worker.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(worker.scalar(text("SELECT pg_backend_pid()")))
            actor = worker.get(User, student_id)
            # The route dependencies (target lock + access read) run before the loss.
            if operation == "practice":
                target = practice.question_for_member(worker, actor, question_id)
            else:
                target = assignments.assignment(worker, actor, assignment_id, "student")
            ready.wait(timeout=10)
            try:
                if operation == "practice":
                    practice.submit_attempt(
                        worker, actor, target, AttemptCreate(response="1", idempotency_key="k" * 12)
                    )
                else:
                    assignments.submit(
                        worker,
                        actor,
                        target,
                        SubmissionCreate(content="Bài làm", idempotency_key="k" * 12),
                    )
            except HTTPException as error:
                worker.rollback()
                return error.status_code
            pytest.fail("Student write committed after access loss")

    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        # Hold the account row so the writer waits at its first re-check lock.
        account = blocker.scalar(select(User).where(User.id == student_id).with_for_update())
        job = pool.submit(writer)
        try:
            ready.wait(timeout=10)
            wait_for_blocked(blocker, pids[0])
            if loss == "inactive":
                account.is_active = False
            elif loss == "closed":
                blocker.scalar(
                    select(Class).where(Class.id == class_id).with_for_update()
                ).status = "closed"
            else:
                blocker.delete(
                    blocker.scalar(
                        select(ClassMember).where(
                            ClassMember.class_id == class_id, ClassMember.user_id == student_id
                        )
                    )
                )
            blocker.commit()
        finally:
            blocker.rollback()
        assert job.result(timeout=15) == expected
    db.expire_all()
    for model, ids in before.items():
        assert set(db.scalars(select(model.id))) == ids


def test_attempt_time_is_taken_after_locks(tutor, test_engine):
    """An attempt whose transaction began earlier but committed later is the latest."""
    question = published_question(tutor)
    student_id, question_id = tutor.users[0].id, question.id
    with Session(test_engine) as early:
        # Start the transaction (fixing PostgreSQL now()) before the other attempt.
        early.scalar(text("SELECT now()"))
        with Session(test_engine) as other:
            actor = other.get(User, student_id)
            target = practice.question_for_member(other, actor, question_id)
            practice.submit_attempt(
                other, actor, target, AttemptCreate(response="0", idempotency_key="a" * 12)
            )
        actor = early.get(User, student_id)
        target = practice.question_for_member(early, actor, question_id)
        practice.submit_attempt(
            early, actor, target, AttemptCreate(response="1", idempotency_key="b" * 12)
        )
    db = tutor.db
    db.expire_all()
    rows = db.scalars(
        select(PracticeAttempt)
        .where(PracticeAttempt.question_id == question_id)
        .order_by(PracticeAttempt.submitted_at, PracticeAttempt.id)
    ).all()
    assert [row.response for row in rows] == ["0", "1"]


@pytest.mark.parametrize("operation", ["event", "position"])
@pytest.mark.parametrize("loss, expected", [("removed", 404), ("closed", 404), ("inactive", 403)])
def test_reading_writes_recheck_after_wait(tutor, test_engine, operation, loss, expected):
    from app.progress import service as progress
    from app.progress.models import ReadingPosition
    from app.progress.router import PositionInput, save_position
    from app.progress.schemas import EventInput

    db = tutor.db
    student_id, class_id = tutor.users[0].id, tutor.classes[0].id
    material_id, version_id = tutor.materials[0].id, tutor.versions[0].id
    tutor.versions[0].page_count = 3
    db.commit()

    def snapshot():
        return (
            set(db.scalars(select(LearningEvent.id))),
            set(db.execute(select(ReadingPosition.user_id, ReadingPosition.material_id)).all()),
        )

    before = snapshot()
    ready = Barrier(2)
    pids: list[int] = []

    def writer():
        with Session(test_engine) as worker:
            worker.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(worker.scalar(text("SELECT pg_backend_pid()")))
            actor = worker.get(User, student_id)
            ready.wait(timeout=10)
            try:
                if operation == "event":
                    progress.receive_event(
                        worker,
                        actor,
                        EventInput(class_id=class_id, type="material_opened", ref_id=material_id),
                    )
                else:
                    save_position(
                        PositionInput(material_id=material_id, version_id=version_id, page_index=1),
                        worker,
                        actor,
                    )
            except HTTPException as error:
                worker.rollback()
                return error.status_code
            pytest.fail("Reading write committed after access loss")

    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        # Hold the row the real admin write holds (class for closure, membership for
        # removal, account for deactivation), so the writer waits behind it.
        if loss == "closed":
            held = blocker.scalar(select(Class).where(Class.id == class_id).with_for_update())
        elif loss == "removed":
            held = blocker.scalar(
                select(ClassMember)
                .where(ClassMember.class_id == class_id, ClassMember.user_id == student_id)
                .with_for_update()
            )
        else:
            held = blocker.scalar(select(User).where(User.id == student_id).with_for_update())
        job = pool.submit(writer)
        try:
            ready.wait(timeout=10)
            wait_for_blocked(blocker, pids[0])
            if loss == "inactive":
                held.is_active = False
            elif loss == "closed":
                held.status = "closed"
            else:
                blocker.delete(held)
            blocker.commit()
        finally:
            blocker.rollback()
        assert job.result(timeout=15) == expected
    db.expire_all()
    assert snapshot() == before


def test_event_and_admin_removing_own_membership_do_not_deadlock(tutor, test_engine, monkeypatch):
    """Admin membership writers hold the member row, then share-lock their account."""
    from app.admin import router as admin_router
    from app.admin import service as admin
    from app.progress import service as progress
    from app.progress.schemas import EventInput

    admin_id, class_id = tutor.users[4].id, tutor.classes[0].id
    material_id = tutor.materials[0].id
    tutor.db.add(ClassMember(class_id=class_id, user_id=admin_id, role="student"))
    tutor.db.commit()
    ready, pids = Barrier(2), []
    original = admin.recheck_admin

    def after_member_lock(db, actor):
        ready.wait(timeout=10)
        wait_for_blocked(db, pids[0])
        original(db, actor)

    monkeypatch.setattr(admin, "recheck_admin", after_member_lock)

    def event():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(db.scalar(text("SELECT pg_backend_pid()")))
            actor = db.get(User, admin_id)
            ready.wait(timeout=10)
            try:
                progress.receive_event(
                    db,
                    actor,
                    EventInput(class_id=class_id, type="material_opened", ref_id=material_id),
                )
            except HTTPException as error:
                return error.status_code
            return 204

    with Session(test_engine) as db, ThreadPoolExecutor(max_workers=1) as pool:
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        job = pool.submit(event)
        admin_router.delete_member(class_id, admin_id, db, db.get(User, admin_id))
        assert job.result(timeout=15) == 404
    tutor.db.expire_all()
    assert (
        tutor.db.scalar(
            select(ClassMember.id).where(
                ClassMember.class_id == class_id, ClassMember.user_id == admin_id
            )
        )
        is None
    )


def test_reading_position_and_publication_do_not_deadlock(tutor, test_engine, monkeypatch):
    """Publication locks the class before the material; saving a position must too."""
    from app.materials import publication
    from app.materials.models import MaterialVersion
    from app.progress.router import PositionInput, save_position

    student_id, lecturer_id = tutor.users[0].id, tutor.users[1].id
    material_id, old_id = tutor.materials[0].id, tutor.versions[0].id
    tutor.versions[0].page_count = 3
    new = MaterialVersion(
        material_id=material_id,
        version_no=2,
        status="ready",
        storage_key="synthetic-2.txt",
        checksum_sha256="1" * 64,
        created_by=lecturer_id,
        page_count=3,
    )
    tutor.db.add(new)
    tutor.db.commit()
    new_id = new.id
    ready, pids = Barrier(2), []
    original = publication.lock_material

    def after_class_lock(db, user, material_id):
        ready.wait(timeout=10)
        wait_for_blocked(db, pids[0])
        return original(db, user, material_id)

    monkeypatch.setattr(publication, "lock_material", after_class_lock)

    def reader():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(db.scalar(text("SELECT pg_backend_pid()")))
            actor = db.get(User, student_id)
            ready.wait(timeout=10)
            try:
                save_position(
                    PositionInput(material_id=material_id, version_id=old_id, page_index=1),
                    db,
                    actor,
                )
            except HTTPException as error:
                return error.status_code
            return 204

    with Session(test_engine) as db, ThreadPoolExecutor(max_workers=1) as pool:
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        job = pool.submit(reader)
        publication.change_publication(
            db, db.get(User, lecturer_id), db.get(MaterialVersion, new_id), publish=True
        )
        # The old version was superseded while the reader waited for the class.
        assert job.result(timeout=15) == 404
    tutor.db.expire_all()
    assert tutor.db.get(MaterialVersion, new_id).status == "published"
