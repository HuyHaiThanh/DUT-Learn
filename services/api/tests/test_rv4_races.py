"""RV4 regressions requiring real PostgreSQL locks and independent sessions."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_rv1_races import wait_for_blocked
from test_tutor import tutor as tutor

from app.admin import service as admin
from app.admin.schemas import ClassUpdate
from app.assignments import service as assignments
from app.assignments.models import Assignment
from app.assignments.router import delete_assignment
from app.assignments.schemas import AssignmentCreate, AssignmentUpdate
from app.auth.models import AuditEvent, User
from app.courses import service as courses
from app.courses.models import Class, ClassMember, Lesson
from app.courses.schemas import LessonCreate, LessonUpdate
from app.errors import APIError
from app.practice import service as practice
from app.practice.schemas import QuestionCreate
from app.progress import service as progress
from app.progress.models import LearningEvent
from app.progress.schemas import EventInput

OPERATIONS = [
    "assignment_create",
    "assignment_publish",
    "assignment_close",
    "assignment_reopen",
    "assignment_lesson",
    "assignment_delete",
    "lesson_create",
    "lesson_title",
    "lesson_publish",
    "lesson_unpublish",
    "lesson_order",
    "lesson_delete",
]


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("loss, expected", [("removed", 404), ("demoted", 403), ("inactive", 403)])
def test_privileged_write_rechecks_after_wait(tutor, test_engine, operation, loss, expected):
    db = tutor.db
    actor_id, class_id = tutor.users[1].id, tutor.classes[0].id
    lesson = Lesson(
        class_id=class_id,
        title="Original",
        position=7,
        is_published=operation == "lesson_unpublish",
    )
    item = Assignment(
        class_id=class_id,
        created_by=actor_id,
        title="Original",
        instructions="",
        criteria="",
        status={"assignment_close": "published", "assignment_reopen": "closed"}.get(
            operation, "draft"
        ),
    )
    db.add_all([lesson, item])
    db.commit()
    lesson_id, assignment_id = lesson.id, item.id
    initial_status, initial_published = item.status, lesson.is_published
    assignment_ids = set(db.scalars(select(Assignment.id)))
    lesson_ids = set(db.scalars(select(Lesson.id)))
    audit_ids = set(db.scalars(select(AuditEvent.id)))
    ready = Barrier(2)
    pids = []

    def writer():
        with Session(test_engine) as worker:
            worker.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(worker.scalar(text("SELECT pg_backend_pid()")))
            actor = worker.get(User, actor_id)
            target = worker.get(Lesson, lesson_id)
            classroom = worker.get(Class, class_id)
            # Cache dependency reads before permission changes in the other session.
            assignments.access(worker, actor, class_id, "lecturer")
            ready.wait(timeout=10)
            try:
                if operation == "assignment_create":
                    assignments.create_assignment(
                        worker,
                        actor,
                        class_id,
                        AssignmentCreate(title="Forbidden", lesson_id=lesson_id),
                    )
                elif operation == "assignment_delete":
                    delete_assignment(assignment_id, worker, actor)
                elif operation.startswith("assignment_"):
                    values = (
                        {"lesson_id": lesson_id}
                        if operation == "assignment_lesson"
                        else {
                            "status": "closed" if operation == "assignment_close" else "published"
                        }
                    )
                    assignments.update_assignment(
                        worker, actor, assignment_id, AssignmentUpdate(**values)
                    )
                elif operation == "lesson_create":
                    courses.create_lesson(worker, actor, classroom, LessonCreate(title="Forbidden"))
                elif operation == "lesson_delete":
                    courses.delete_lesson(worker, actor, target)
                else:
                    values = {
                        "lesson_title": {"title": "Forbidden"},
                        "lesson_publish": {"is_published": True},
                        "lesson_unpublish": {"is_published": False},
                        "lesson_order": {"position": 99},
                    }[operation]
                    courses.update_lesson(worker, actor, target, LessonUpdate(**values))
            except HTTPException as error:
                worker.rollback()
                return error.status_code
            pytest.fail("Write committed after permission loss")

    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        # Assignment reads already lock their target before checking access.
        # Block the subsequent class lock so authorization has been read before
        # the wait; blocking the assignment itself would also pass on old code.
        model, target_id = (
            (Class, class_id)
            if operation.endswith("create") or operation.startswith("assignment_")
            else (Lesson, lesson_id)
        )
        blocker.execute(
            select(model.id)
            .where(model.id == target_id)
            .with_for_update(
                key_share=operation.startswith("assignment_") and not operation.endswith("create")
            )
        )
        job = pool.submit(writer)
        try:
            ready.wait(timeout=10)
            wait_for_blocked(blocker, pids[0])
            if loss == "inactive":
                blocker.get(User, actor_id).is_active = False
            else:
                member = blocker.scalar(
                    select(ClassMember).where(
                        ClassMember.class_id == class_id, ClassMember.user_id == actor_id
                    )
                )
                if loss == "removed":
                    blocker.delete(member)
                else:
                    member.role = "student"
            blocker.commit()
        finally:
            blocker.rollback()
        assert job.result(timeout=15) == expected
    db.expire_all()
    assert set(db.scalars(select(Assignment.id))) == assignment_ids
    assert set(db.scalars(select(Lesson.id))) == lesson_ids
    assert set(db.scalars(select(AuditEvent.id))) == audit_ids
    assert db.get(Assignment, assignment_id).status == initial_status
    assert db.get(Assignment, assignment_id).lesson_id is None
    stored = db.get(Lesson, lesson_id)
    assert (stored.title, stored.position, stored.is_published) == (
        "Original",
        7,
        initial_published,
    )


@pytest.mark.parametrize("repeat", range(5))
def test_admin_member_close_and_event_do_not_deadlock(tutor, test_engine, monkeypatch, repeat):
    actor_id, class_id = tutor.users[4].id, tutor.classes[0].id
    material_id = tutor.materials[0].id
    tutor.db.add(ClassMember(class_id=class_id, user_id=actor_id, role="lecturer"))
    tutor.db.commit()
    ready = Barrier(2)
    pids = []
    original = admin.recheck_admin

    def after_class_lock(db, actor):
        ready.wait(timeout=10)
        wait_for_blocked(db, pids[0])
        original(db, actor)

    monkeypatch.setattr(admin, "recheck_admin", after_class_lock)

    def event():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(db.scalar(text("SELECT pg_backend_pid()")))
            actor = db.get(User, actor_id)
            ready.wait(timeout=10)
            progress.receive_event(
                db, actor, EventInput(class_id=class_id, type="material_opened", ref_id=material_id)
            )

    with Session(test_engine) as db, ThreadPoolExecutor(max_workers=1) as pool:
        # Hold the class before starting the event; recheck_admin releases the barrier.
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        classroom = db.scalar(select(Class).where(Class.id == class_id).with_for_update())
        actor = db.get(User, actor_id)
        job = pool.submit(event)
        admin.patch_record(db, actor, classroom, ClassUpdate(status="closed"))
        job.result(timeout=15)
    tutor.db.expire_all()
    assert tutor.db.get(Class, class_id).status == "closed"
    assert (
        tutor.db.scalar(
            select(LearningEvent.id).where(
                LearningEvent.user_id == actor_id, LearningEvent.ref_id == material_id
            )
        )
        is not None
    )


@pytest.mark.parametrize("writer", ["practice", "assignment"])
@pytest.mark.parametrize("lesson_op", ["patch", "delete"])
def test_lesson_write_and_lesson_child_insert_do_not_deadlock(
    tutor, test_engine, monkeypatch, writer, lesson_op
):
    """A child insert holds the class, then takes a FK key-share lock on the lesson.

    A lesson writer that waits for the class while holding a lock which
    conflicts with FOR KEY SHARE would close a cycle (40P01).
    """
    actor_id, class_id = tutor.users[1].id, tutor.classes[0].id
    lesson = Lesson(class_id=class_id, title="Shared", position=11, is_published=False)
    tutor.db.add(lesson)
    tutor.db.commit()
    lesson_id = lesson.id
    held, pids = Event(), []
    module = practice if writer == "practice" else assignments
    original = module.recheck_class_role

    def pause_after_class_lock(db, actor, cid):
        original(db, actor, cid)
        held.set()
        deadline = monotonic() + 5
        while not pids and monotonic() < deadline:
            Event().wait(0.01)
        wait_for_blocked(db, pids[0])

    monkeypatch.setattr(module, "recheck_class_role", pause_after_class_lock)

    def child_insert():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            actor = db.get(User, actor_id)
            if writer == "practice":
                practice.create_question(
                    db,
                    actor,
                    class_id,
                    QuestionCreate(kind="short", stem="Q", answer_key="A", lesson_id=lesson_id),
                )
            else:
                assignments.create_assignment(
                    db, actor, class_id, AssignmentCreate(title="A", lesson_id=lesson_id)
                )

    with ThreadPoolExecutor(max_workers=1) as pool, Session(test_engine) as db:
        job = pool.submit(child_insert)
        assert held.wait(timeout=10)
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        actor = db.get(User, actor_id)
        record = db.get(Lesson, lesson_id)
        if lesson_op == "patch":
            courses.update_lesson(db, actor, record, LessonUpdate(title="Renamed"))
            outcome = None
        else:
            with pytest.raises(APIError) as caught:
                courses.delete_lesson(db, actor, record)
            outcome = caught.value
        job.result(timeout=15)
    tutor.db.expire_all()
    if lesson_op == "patch":
        assert tutor.db.get(Lesson, lesson_id).title == "Renamed"
    else:
        assert outcome is not None and outcome.status_code == 409
        assert tutor.db.get(Lesson, lesson_id) is not None


@pytest.mark.parametrize("repeat", range(3))
def test_lesson_delete_holding_class_and_assignment_create_do_not_deadlock(
    tutor, test_engine, monkeypatch, repeat
):
    actor_id, class_id = tutor.users[1].id, tutor.classes[0].id
    lesson = Lesson(class_id=class_id, title="Gone", position=12, is_published=False)
    tutor.db.add(lesson)
    tutor.db.commit()
    lesson_id = lesson.id
    held, pids = Event(), []
    original = courses.recheck_class_role

    def pause_after_class_lock(db, actor, cid):
        original(db, actor, cid)
        held.set()
        deadline = monotonic() + 5
        while not pids and monotonic() < deadline:
            Event().wait(0.01)
        wait_for_blocked(db, pids[0])

    monkeypatch.setattr(courses, "recheck_class_role", pause_after_class_lock)

    def delete():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            courses.delete_lesson(db, db.get(User, actor_id), db.get(Lesson, lesson_id))

    with ThreadPoolExecutor(max_workers=1) as pool, Session(test_engine) as db:
        job = pool.submit(delete)
        assert held.wait(timeout=10)
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        with pytest.raises(HTTPException) as caught:
            assignments.create_assignment(
                db,
                db.get(User, actor_id),
                class_id,
                AssignmentCreate(title="A", lesson_id=lesson_id),
            )
        job.result(timeout=15)
    assert caught.value.status_code == 404
    tutor.db.expire_all()
    assert tutor.db.get(Lesson, lesson_id) is None
