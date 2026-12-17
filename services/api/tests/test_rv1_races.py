"""RV1 serialization regressions: real PostgreSQL sessions and bounded waits."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_tutor import tutor as tutor

from app.admin import service as admin
from app.admin.schemas import ClassUpdate, MemberUpdate, UserUpdate
from app.assignments import service as assignments
from app.assignments.models import Assignment, GradeRevision, Submission, SubmissionVersion
from app.assignments.schemas import GradeCreate, GradePublish
from app.auth.models import User
from app.courses.models import Class, ClassMember
from app.materials.models import Material, MaterialVersion
from app.materials.publication import change_publication, patch_material
from app.materials.schemas import MaterialUpdate
from app.materials.service import ValidatedFile, save_upload
from app.materials.storage import LocalStorage
from app.practice import service as practice
from app.practice.generate import generate_questions
from app.practice.models import PracticeQuestion
from app.practice.schemas import GenerateRequest
from app.rag.embedder import FakeEmbedder
from app.rag.fake_llm import FakeLLMClient
from app.rag.retriever import DenseRetriever
from app.tutor import service as tutor_service
from app.tutor.models import ChatMessage
from app.tutor.schemas import AskRequest


def wait_for_blocked(db, pid):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if db.scalar(text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"), {"pid": pid}):
            return
        Event().wait(0.01)
    pytest.fail("Writer never waited for the target lock")


def warm_world_ids(world):
    # The fixture Session belongs to the main thread. Load expired identities
    # before worker threads read them, so no fixture SQL crosses thread bounds.
    for records in (world.users, world.classes, world.materials, world.versions):
        for record in records:
            assert record.id is not None


def mutate(db, world, change):
    lecturer = db.get(User, world.users[1].id)
    actor = db.get(User, world.users[4].id)
    if change == "revoke":
        change_publication(
            db, lecturer, db.get(MaterialVersion, world.versions[1].id), publish=False
        )
    elif change == "visibility":
        patch_material(db, lecturer, world.materials[1].id, MaterialUpdate(visibility="lecturers"))
    elif change == "close":
        admin.patch_record(
            db, actor, db.get(Class, world.classes[0].id), ClassUpdate(status="closed")
        )
    elif change == "inactive":
        admin.update_user(db, actor, world.users[0].id, UserUpdate(is_active=False))
    else:
        member = db.scalar(
            select(ClassMember).where(
                ClassMember.class_id == world.classes[0].id,
                ClassMember.user_id == world.users[0].id,
            )
        )
        if change == "role":
            admin.update_member(
                db, actor, member.class_id, member.user_id, MemberUpdate(role="lecturer")
            )
        else:
            admin.audit_deleted(db, actor, member.id, "class_member")
            db.delete(member)
            db.commit()


def ask_in_session(db, world, llm=None):
    db.execute(text("SET LOCAL lock_timeout = '10s'"))
    return tutor_service.ask(
        db,
        user=db.get(User, world.users[0].id),
        data=AskRequest(class_id=world.classes[0].id, question="needle"),
        retriever=DenseRetriever(FakeEmbedder(), world.settings),
        llm=llm or FakeLLMClient("Nội dung [1]"),
        settings=world.settings,
        request_id=f"rv1-race-{world.users[0].id}",
    )


@pytest.mark.parametrize("change", ["revoke", "visibility", "close", "remove", "role", "inactive"])
def test_answer_locks_hold_until_commit(tutor, test_engine, monkeypatch, change):
    warm_world_ids(tutor)
    checked = Barrier(2)
    release = Event()
    original = tutor_service.lock_answer_sources

    def pause_after_check(*args):
        original(*args)
        checked.wait(timeout=10)
        assert release.wait(timeout=10)

    monkeypatch.setattr(tutor_service, "lock_answer_sources", pause_after_check)

    def answer():
        with Session(test_engine) as db:
            return ask_in_session(db, tutor)

    def writer():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '300ms'"))
            try:
                mutate(db, tutor, change)
            except OperationalError as error:
                assert error.orig.sqlstate == "55P03"  # Real lock contention, not a timing guess.
                db.rollback()
                return "blocked"
            pytest.fail("Writer committed between final source check and answer commit")

    with ThreadPoolExecutor(max_workers=2) as pool:
        answer_job = pool.submit(answer)
        try:
            checked.wait(timeout=10)
            assert pool.submit(writer).result(timeout=10) == "blocked"
        finally:
            release.set()
        outcome = answer_job.result(timeout=10)
    assert outcome.error is None and outcome.response is not None
    # The exact same writer can finish after the answer commits.
    with Session(test_engine) as db:
        db.execute(text("SET LOCAL lock_timeout = '10s'"))
        mutate(db, tutor, change)
    tutor.db.expire_all()
    stored = tutor.db.get(ChatMessage, outcome.response.message_id)
    assert stored.content == "Nội dung [1]"
    assert set(stored.source_version_ids) == {v.id for v in tutor.versions}


@pytest.mark.parametrize("change", ["revoke", "visibility", "close", "remove", "role", "inactive"])
def test_writer_finishes_during_generation_answer_is_discarded(tutor, test_engine, change):
    warm_world_ids(tutor)
    generated = Barrier(2)
    changed = Event()

    def generate(messages):
        generated.wait(timeout=10)
        assert changed.wait(timeout=10)
        return "Nội dung không được lưu [1]"

    def answer():
        with Session(test_engine) as db:
            return ask_in_session(db, tutor, FakeLLMClient(generate))

    with ThreadPoolExecutor(max_workers=2) as pool:
        job = pool.submit(answer)
        try:
            generated.wait(timeout=10)
            with Session(test_engine) as db:
                db.execute(text("SET LOCAL lock_timeout = '10s'"))
                mutate(db, tutor, change)
        finally:
            changed.set()
        outcome = job.result(timeout=10)
    assert outcome.error is not None and outcome.error.code == "source_changed"
    assert outcome.response is None
    tutor.db.expire_all()
    request_id = f"rv1-race-{tutor.users[0].id}"
    stored = tutor.db.scalar(select(ChatMessage).where(ChatMessage.request_id == request_id))
    assert stored is not None
    assert not tutor.db.scalar(
        select(ChatMessage.id).where(
            ChatMessage.request_id == request_id,
            ChatMessage.content == "Nội dung không được lưu [1]",
        )
    )


@pytest.mark.parametrize("change", ["revoke", "visibility", "close", "remove", "role", "inactive"])
def test_answer_revalidates_after_waiting_for_writer(tutor, test_engine, change):
    warm_world_ids(tutor)
    generated = Barrier(2)
    writer_pid = []

    def generate(messages):
        generated.wait(timeout=10)
        return "Nội dung không được lưu [1]"

    def answer():
        with Session(test_engine) as db:
            writer_pid.append(db.scalar(text("SELECT pg_backend_pid()")))
            return ask_in_session(db, tutor, FakeLLMClient(generate))

    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        if change in {"revoke", "visibility"}:
            material = blocker.scalar(
                select(Material).where(Material.id == tutor.materials[1].id).with_for_update()
            )
            if change == "visibility":
                material.visibility = "lecturers"
            else:
                material.active_version_id = None
                blocker.get(MaterialVersion, tutor.versions[1].id).status = "revoked"
        elif change == "close":
            blocker.scalar(
                select(Class).where(Class.id == tutor.classes[0].id).with_for_update()
            ).status = "closed"
        elif change == "inactive":
            blocker.scalar(
                select(User).where(User.id == tutor.users[0].id).with_for_update()
            ).is_active = False
        else:
            member = blocker.scalar(
                select(ClassMember)
                .where(
                    ClassMember.class_id == tutor.classes[0].id,
                    ClassMember.user_id == tutor.users[0].id,
                )
                .with_for_update()
            )
            if change == "role":
                member.role = "lecturer"
            else:
                blocker.delete(member)
        blocker.flush()
        job = pool.submit(answer)
        try:
            generated.wait(timeout=10)  # No finalization lock was held during generation.
            wait_for_blocked(blocker, writer_pid[0])
        finally:
            blocker.commit()
        outcome = job.result(timeout=10)
    assert outcome.response is None and outcome.error.code == "source_changed"


@pytest.mark.parametrize("actor_kind", ["admin", "lecturer"])
def test_permission_lost_while_waiting_for_target(tutor, test_engine, monkeypatch, actor_kind):
    from app.materials import publication

    ready = Barrier(2)
    waiting = Event()
    writer_pid = []
    actor_id = tutor.users[4 if actor_kind == "admin" else 1].id
    class_id = tutor.classes[0].id
    member_id = tutor.db.scalar(
        select(ClassMember.id).where(
            ClassMember.class_id == class_id, ClassMember.user_id == tutor.users[0].id
        )
    )
    material_id = tutor.materials[0].id

    def waiting_writer():
        with Session(test_engine) as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            writer_pid.append(db.scalar(text("SELECT pg_backend_pid()")))
            actor = db.get(User, actor_id)  # Deliberately cache the old authorization.
            if actor_kind == "lecturer":
                original = publication.lecturer_material

                def prechecked(*args):
                    result = original(*args)
                    ready.wait(timeout=10)
                    return result

                monkeypatch.setattr(publication, "lecturer_material", prechecked)
            else:
                ready.wait(timeout=10)
            waiting.set()
            try:
                if actor_kind == "admin":
                    admin.update_member(
                        db, actor, class_id, tutor.users[0].id, MemberUpdate(role="lecturer")
                    )
                else:
                    patch_material(db, actor, material_id, MaterialUpdate(title="Forbidden"))
            except HTTPException as error:
                db.rollback()
                return error.status_code
            pytest.fail("Stale actor wrote after losing permission")

    # Hold the target while revoking permission in a second session. The writer
    # can only reach its authorization recheck after this transaction commits.
    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        model, target_id = (
            (ClassMember, member_id) if actor_kind == "admin" else (Material, material_id)
        )
        blocker.scalar(select(model).where(model.id == target_id).with_for_update())
        job = pool.submit(waiting_writer)
        ready.wait(timeout=10)
        assert waiting.wait(timeout=10)
        wait_for_blocked(blocker, writer_pid[0])
        if actor_kind == "admin":
            actor = blocker.get(User, actor_id)
            actor.system_role = "user"
        else:
            member = blocker.scalar(
                select(ClassMember)
                .where(ClassMember.class_id == class_id, ClassMember.user_id == actor_id)
                .with_for_update()
            )
            blocker.delete(member)
        blocker.commit()
        assert job.result(timeout=10) == (403 if actor_kind == "admin" else 404)
    tutor.db.expire_all()
    assert tutor.db.get(ClassMember, member_id).role == "student"
    assert tutor.db.get(Material, material_id).title != "Forbidden"


@pytest.mark.parametrize(
    "operation",
    [
        "create_user",
        "create_class",
        "create_member",
        "update_user",
        "update_class",
        "update_member",
        "delete_class",
        "delete_member",
        "password",
    ],
)
@pytest.mark.parametrize("loss", ["demoted", "inactive"])
def test_stale_admin_rejected_on_every_write(tutor, test_engine, operation, loss):
    db = tutor.db
    actor = tutor.users[4]
    actor_id = actor.id
    class_id, user_id = tutor.classes[0].id, tutor.users[0].id
    with Session(test_engine) as other:
        current = other.get(User, actor_id)
        if loss == "inactive":
            current.is_active = False
        else:
            current.system_role = "user"
        other.commit()
    with pytest.raises(HTTPException) as denied:
        if operation == "create_user":
            admin.save_created(
                db,
                actor,
                User(email=f"{uuid4()}@test.invalid", full_name="Denied", password_hash="unused"),
                "user",
            )
        elif operation == "create_class":
            admin.save_created(
                db,
                actor,
                Class(course_id=db.get(Class, class_id).course_id, code=str(uuid4()), term="test"),
                "class",
            )
        elif operation == "create_member":
            admin.save_created(
                db,
                actor,
                ClassMember(class_id=class_id, user_id=tutor.users[2].id, role="student"),
                "class_member",
            )
        elif operation == "update_user":
            admin.update_user(db, actor, user_id, UserUpdate(full_name="Denied"))
        elif operation == "password":
            admin.reset_password(db, actor, user_id, "Denied")
        elif operation == "update_class":
            admin.patch_record(db, actor, db.get(Class, class_id), ClassUpdate(status="closed"))
        elif operation == "delete_class":
            admin.delete_record(db, actor, db.get(Class, class_id))
        elif operation == "update_member":
            admin.update_member(db, actor, class_id, user_id, MemberUpdate(role="lecturer"))
        else:
            member = db.scalar(
                select(ClassMember).where(
                    ClassMember.class_id == class_id, ClassMember.user_id == user_id
                )
            )
            admin.audit_deleted(db, actor, member.id, "class_member")
            db.delete(member)
            db.commit()
    assert denied.value.status_code == 403
    db.rollback()
    assert db.get(User, user_id).full_name == "Synthetic"
    assert db.get(Class, class_id).status == "open"


@pytest.mark.parametrize(
    "operation",
    [
        "publish",
        "revoke",
        "visibility",
        "upload",
        "approve",
        "practice_publish",
        "retire",
        "save_grade",
        "publish_grade",
        "generate",
    ],
)
@pytest.mark.parametrize("loss", ["demoted", "removed", "inactive"])
def test_stale_lecturer_rejected_on_every_write(tutor, test_engine, tmp_path, operation, loss):
    db = tutor.db
    actor, student = tutor.users[1], tutor.users[0]
    class_id, actor_id = tutor.classes[0].id, actor.id
    question = PracticeQuestion(
        class_id=class_id,
        created_by=actor_id,
        kind="short",
        stem="Q",
        answer_key="A",
        explanation="E",
        origin="ai",
        status="published" if operation == "retire" else "draft",
    )
    if operation == "practice_publish":
        question.status = "approved"
    assignment = Assignment(
        class_id=class_id,
        title="A",
        instructions="I",
        criteria="C",
        status="published",
        created_by=actor_id,
    )
    db.add_all([question, assignment])
    db.flush()
    submission = Submission(assignment_id=assignment.id, student_id=student.id)
    db.add(submission)
    db.flush()
    version = SubmissionVersion(submission_id=submission.id, version_no=1, content="Answer")
    db.add(version)
    db.flush()
    grade = GradeRevision(
        submission_version_id=version.id,
        revision_no=1,
        criteria_snapshot="C",
        comment="Draft",
        created_by=actor_id,
        status="draft",
    )
    db.add(grade)
    tutor.chunks[0].token_count = 60
    if operation == "publish":
        tutor.materials[0].active_version_id = None
        tutor.versions[0].status = "ready"
    db.commit()
    # Retain the authenticated User instance after its credentials were loaded.
    assert actor.is_active
    with Session(test_engine) as other:
        if loss == "inactive":
            other.get(User, actor_id).is_active = False
        else:
            member = other.scalar(
                select(ClassMember).where(
                    ClassMember.class_id == class_id, ClassMember.user_id == actor_id
                )
            )
            if loss == "removed":
                other.delete(member)
            else:
                member.role = "student"
        other.commit()
    material_id = tutor.materials[0].id
    with pytest.raises(HTTPException) as denied:
        if operation in {"publish", "revoke"}:
            change_publication(db, actor, tutor.versions[0], publish=operation == "publish")
        elif operation == "visibility":
            patch_material(db, actor, material_id, MaterialUpdate(visibility="lecturers"))
        elif operation == "upload":
            save_upload(
                db,
                actor,
                tutor.materials[0],
                ValidatedFile("new.txt", "txt", "text", b"Test", "0" * 64),
                LocalStorage(tmp_path),
                new_material=False,
            )
        elif operation in {"approve", "practice_publish", "retire"}:
            practice.transition(
                db, actor, question, "publish" if operation == "practice_publish" else operation
            )
        elif operation == "save_grade":
            assignments.save_grade(db, actor, version.id, GradeCreate(grade=8))
        elif operation == "publish_grade":
            assignments.publish_grade(
                db, actor, grade.id, GradePublish(grade=grade.grade, comment=grade.comment)
            )
        else:
            generate_questions(
                db,
                actor,
                class_id,
                GenerateRequest(material_id=material_id, page_from=1, page_to=1, count=1),
                FakeLLMClient("KHONG_DU_CAN_CU"),
                "rv1-permission",
            )
    assert denied.value.status_code in {403, 404}
    db.rollback()
    assert db.get(GradeRevision, grade.id).status == "draft"
    assert db.get(Material, material_id).visibility == "students"


@pytest.mark.parametrize(
    "operation", ["create", "update_draft", "update_published", "delete", "reprocess"]
)
@pytest.mark.parametrize("loss, expected", [("removed", 404), ("demoted", 403), ("inactive", 403)])
def test_rv3_permission_lost_during_wait(
    tutor, test_engine, monkeypatch, operation, loss, expected
):
    from app.materials.router import reprocess_version
    from app.practice.schemas import QuestionCreate, QuestionPatch

    db = tutor.db
    actor_id, class_id = tutor.users[1].id, tutor.classes[0].id
    question = PracticeQuestion(
        class_id=class_id,
        created_by=actor_id,
        kind="short",
        stem="Original",
        answer_key="A",
        explanation="E",
        origin="lecturer",
        status="published" if operation == "update_published" else "draft",
    )
    db.add(question)
    version_id = tutor.versions[0].id
    if operation == "reprocess":
        tutor.materials[0].active_version_id = None
        tutor.versions[0].status = "failed"
    db.commit()
    question_id = question.id
    epoch = db.get(Class, class_id).content_version
    original_ids = set(db.scalars(select(PracticeQuestion.id)))
    ready = Barrier(2)
    pids, enqueued = [], []
    monkeypatch.setattr("app.ingest.queue.enqueue_ingest", enqueued.append)

    def writer():
        with Session(test_engine) as worker:
            worker.execute(text("SET LOCAL lock_timeout = '10s'"))
            pids.append(worker.scalar(text("SELECT pg_backend_pid()")))
            actor = worker.get(User, actor_id)
            target = None
            if operation not in {"create", "reprocess"}:
                target = practice.lecturer_question(worker, actor, question_id)
            ready.wait(timeout=10)
            try:
                if operation == "create":
                    practice.create_question(
                        worker,
                        actor,
                        class_id,
                        QuestionCreate(
                            kind="short", stem="Forbidden", answer_key="B", explanation="E"
                        ),
                    )
                elif operation == "delete":
                    practice.delete_question(worker, actor, target)
                elif operation == "reprocess":
                    reprocess_version(version_id, worker, actor)
                else:
                    practice.update_question(worker, actor, target, QuestionPatch(stem="Forbidden"))
            except HTTPException as error:
                worker.rollback()
                return error.status_code
            pytest.fail("Write committed after permission loss")

    with Session(test_engine) as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        blocker.execute(text("SET LOCAL lock_timeout = '10s'"))
        if operation == "reprocess":
            blocker.execute(
                select(Material.id).where(Material.id == tutor.materials[0].id).with_for_update()
            )
        else:
            blocker.execute(
                select(Class.id).where(Class.id == class_id).with_for_update(key_share=True)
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
    unchanged = db.get(PracticeQuestion, question_id)
    assert unchanged.stem == "Original"
    assert unchanged.status == ("published" if operation == "update_published" else "draft")
    assert set(db.scalars(select(PracticeQuestion.id))) == original_ids
    assert db.get(Class, class_id).content_version == epoch
    if operation == "reprocess":
        assert db.get(MaterialVersion, version_id).status == "failed"
    assert enqueued == []
