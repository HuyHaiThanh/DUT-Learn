"""RV14: hot read endpoints issue a fixed number of SQL statements, whatever the row count.

Each test measures an endpoint, grows the data it lists, and measures again: the count must not
change. Key response fields are asserted too, so a test cannot pass on an empty response.
"""

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from uuid import UUID, uuid4

import pytest
from query_count import count_queries
from test_tutor import tutor as tutor

from app.assignments.models import Assignment, GradeRevision, Submission, SubmissionVersion
from app.auth.models import User
from app.courses.models import ClassMember
from app.deps import get_current_user
from app.main import app
from app.materials.models import Material, MaterialVersion
from app.practice.models import PracticeQuestion
from app.progress.models import LearningEvent
from app.tutor.models import ChatMessage, Citation

SERIAL = count(1)


@pytest.fixture
def world(tutor):
    # Assignment routes authenticate through get_current_user rather than require_user.
    app.dependency_overrides[get_current_user] = lambda: tutor.users[tutor.actor[0]]
    tutor.class_id = tutor.classes[0].id
    return tutor


def measure(world, engine, path):
    with count_queries(engine) as queries:
        response = world.client.get(path)
    assert response.status_code == 200, response.text
    return queries.count, response.json()


def flat(world, engine, path, grow, times=3):
    grow()
    before, first = measure(world, engine, path)
    for _ in range(times):
        grow()
    after, second = measure(world, engine, path)
    assert before == after, f"{path}: {before} statements, then {after} after growing"
    return first, second


def new_student(world) -> User:
    user = User(
        email=f"{uuid4()}@test.invalid",
        full_name=f"Synthetic {next(SERIAL):03d}",
        password_hash="unused",
        system_role="user",
        is_active=True,
    )
    world.db.add(user)
    world.db.flush()
    world.db.add(ClassMember(class_id=world.class_id, user_id=user.id, role="student"))
    world.db.flush()
    return user


def new_assignment(world, title=None) -> Assignment:
    item = Assignment(
        class_id=world.class_id,
        title=title or f"Synthetic {next(SERIAL):03d}",
        instructions="Synthetic",
        criteria="Synthetic",
        status="published",
        created_by=world.users[1].id,
    )
    world.db.add(item)
    world.db.flush()
    return item


def submit(world, assignment, student_id, version_no=1, grades=(Decimal("7"),), draft=False):
    submission = world.db.query(Submission).filter_by(
        assignment_id=assignment.id, student_id=student_id
    ).one_or_none() or Submission(assignment_id=assignment.id, student_id=student_id)
    world.db.add(submission)
    world.db.flush()
    version = SubmissionVersion(
        submission_id=submission.id, version_no=version_no, content="Synthetic"
    )
    world.db.add(version)
    world.db.flush()
    for revision_no, grade in enumerate(grades, 1):
        world.db.add(
            GradeRevision(
                submission_version_id=version.id,
                revision_no=revision_no,
                grade=grade,
                comment="Synthetic",
                criteria_snapshot="Synthetic",
                created_by=world.users[1].id,
                status="published",
                published_at=datetime.now(UTC),
                published_by=world.users[1].id,
            )
        )
    if draft:  # a newer, unpublished revision that students must not see
        world.db.add(
            GradeRevision(
                submission_version_id=version.id,
                revision_no=len(grades) + 1,
                grade=Decimal("1"),
                comment="Draft",
                criteria_snapshot="Synthetic",
                created_by=world.users[1].id,
                status="draft",
            )
        )
    world.db.flush()
    return version


def test_class_progress_is_flat(world, test_engine):
    world.actor[0] = 1
    added: list[UUID] = []

    def grow():
        student = new_student(world)
        assignment = new_assignment(world)
        submit(world, assignment, student.id)
        world.db.add(
            LearningEvent(
                user_id=student.id,
                class_id=world.class_id,
                type="material_opened",
                ref_type="material",
                ref_id=world.materials[0].id,
            )
        )
        world.db.commit()
        added.append(student.id)

    first, second = flat(world, test_engine, f"/api/classes/{world.class_id}/progress", grow)
    assert len(second) == len(first) + 3
    rows = {row["user_id"]: row for row in second}
    newest = rows[str(added[-1])]
    assert newest["activity"]["materials_opened"] == 1
    assert [g["grade"] for g in newest["results"]["grades"]] == [7.0]
    assert newest["results"]["assignments_available"] == 4


def test_progress_skips_version_whose_latest_published_revision_has_no_grade(world):
    world.actor[0] = 0
    assignment = new_assignment(world)
    student = world.users[0].id
    submit(world, assignment, student, 1, grades=(Decimal("6"),))
    # Version 2: an older published grade, then a newer published feedback-only revision.
    submit(world, assignment, student, 2, grades=(Decimal("9"), None))
    world.db.commit()
    data = world.client.get(f"/api/classes/{world.class_id}/progress/me").json()
    assert [g["grade"] for g in data["results"]["grades"]] == [6.0]


def test_progress_falls_back_when_latest_version_has_only_a_draft_grade(world):
    world.actor[0] = 0
    assignment = new_assignment(world)
    student = world.users[0].id
    submit(world, assignment, student, 1, grades=(Decimal("6"),))
    submit(world, assignment, student, 2, grades=(), draft=True)
    world.db.commit()
    data = world.client.get(f"/api/classes/{world.class_id}/progress/me").json()
    assert [g["grade"] for g in data["results"]["grades"]] == [6.0]


def test_tutor_history_and_sessions_are_flat(world, test_engine):
    world.actor[0] = 0
    session_id = world.post().json()["session_id"]

    def grow_messages():
        assert world.post(session_id=session_id).status_code == 200

    first, second = flat(
        world, test_engine, f"/api/tutor/sessions/{session_id}/messages", grow_messages
    )
    assert len(second) == len(first) + 6
    assert all(len(m["citations"]) == 2 for m in second if m["role"] == "assistant")

    asked: list[str] = []

    def grow_sessions():
        asked.append(f"needle {next(SERIAL)}")
        assert world.post(question=asked[-1]).status_code == 200

    path = f"/api/tutor/sessions?class_id={world.class_id}"
    first, second = flat(world, test_engine, path, grow_sessions)
    assert len(second) == len(first) + 3
    by_id = {s["id"]: s for s in second}
    assert by_id[session_id]["message_count"] == 10
    assert by_id[session_id]["last_question"] == "needle"
    assert {s["last_question"] for s in second if s["id"] != session_id} == set(asked)
    long_question = "needle " + "x" * 200
    assert world.post(session_id=session_id, question=long_question).status_code == 200
    after = {s["id"]: s for s in world.client.get(path).json()}
    assert after[session_id]["message_count"] == 12
    assert after[session_id]["last_question"] == long_question[:120]


def test_history_withdraws_only_the_answer_whose_source_was_revoked(world):
    world.actor[0] = 0
    session_id = UUID(world.post().json()["session_id"])
    ids = []
    for index in [0, 1, 0]:
        message = ChatMessage(
            session_id=session_id,
            role="assistant",
            asker_role="student",
            mode="answer",
            content=f"Answer {len(ids)}",
            status="ok",
            retriever="dense",
            model="fake",
            prompt_version="test",
            latency_ms=1,
            request_id=str(uuid4()),
            source_version_ids=[world.versions[index].id],
        )
        world.db.add(message)
        world.db.flush()
        world.db.add(
            Citation(
                message_id=message.id,
                chunk_id=world.chunks[index].id,
                version_id=world.versions[index].id,
                page_index=index,
                excerpt="Synthetic",
                ordinal=1,
            )
        )
        ids.append(str(message.id))
    world.versions[1].status = "revoked"
    world.materials[1].active_version_id = None
    world.db.commit()
    history = {m["id"]: m for m in world.messages(session_id).json()}
    assert [history[i]["status"] for i in ids] == ["ok", "source_withdrawn", "ok"]
    assert history[ids[1]]["content"] is None and history[ids[1]]["citations"] == []
    assert history[ids[0]]["citations"][0]["material_title"] == world.materials[0].title
    assert history[ids[2]]["content"] == "Answer 2"


@pytest.mark.parametrize("actor", [0, 1])
def test_assignment_list_is_flat(world, test_engine, actor):
    world.actor[0] = actor

    def grow():
        submit(world, new_assignment(world), world.users[0].id)
        world.db.commit()

    first, second = flat(world, test_engine, f"/api/classes/{world.class_id}/assignments", grow)
    assert len(second) == len(first) + 3
    if actor == 0:
        assert all(a["my_versions"] == 1 and a["my_grade_published"] for a in second)
    else:
        assert all(a["submission_count"] == 1 for a in second)


def test_roster_and_own_submissions_are_flat(world, test_engine):
    assignment = new_assignment(world)
    world.db.commit()
    world.actor[0] = 1

    roster_students: list[UUID] = []

    def grow_roster():
        student = new_student(world)
        submit(world, assignment, student.id, grades=(Decimal("4"),), draft=True)
        world.db.commit()
        roster_students.append(student.id)

    first, second = flat(
        world, test_engine, f"/api/assignments/{assignment.id}/submissions", grow_roster
    )
    assert len(second) == len(first) + 3
    rows = {row["student"]["id"]: row for row in second}
    for student_id in roster_students:
        row = rows[str(student_id)]
        assert [v["version_no"] for v in row["versions"]] == [1]
        # Lecturers see the newest revision, draft included.
        assert row["latest_grade"]["status"] == "draft"
        assert row["latest_grade"]["grade"] == 1.0

    world.actor[0] = 0
    versions = count(1)

    def grow_own():
        submit(
            world,
            assignment,
            world.users[0].id,
            next(versions),
            (Decimal("5"), Decimal("8")),
            draft=True,
        )
        world.db.commit()

    path = f"/api/assignments/{assignment.id}/submissions/me"
    first, second = flat(world, test_engine, path, grow_own)
    assert len(second) == len(first) + 3
    assert [v["version_no"] for v in second] == [1, 2, 3, 4]
    # Students see the newest published revision only, never the draft.
    assert all(v["grade"]["grade"] == 8.0 for v in second)


def test_lecturer_material_list_is_flat(world, test_engine):
    world.actor[0] = 1

    def grow():
        material = Material(
            class_id=world.class_id,
            title=f"Synthetic {next(SERIAL)}",
            kind="text",
            visibility="students",
        )
        world.db.add(material)
        world.db.flush()
        for version_no in (1, 2):
            world.db.add(
                MaterialVersion(
                    material_id=material.id,
                    version_no=version_no,
                    status="ready",
                    storage_key="synthetic.txt",
                    checksum_sha256="0" * 64,
                    created_by=world.users[1].id,
                    published_at=datetime.now(UTC) if version_no == 1 else None,
                )
            )
        world.db.commit()

    first, second = flat(world, test_engine, f"/api/classes/{world.class_id}/materials", grow)
    assert len(second) == len(first) + 3
    newest = second[-1]
    assert [v["version_no"] for v in newest["versions"]] == [1, 2]
    assert newest["has_published_versions"] is True


def test_lecturer_practice_list_is_flat(world, test_engine):
    world.actor[0] = 1

    def grow():
        world.db.add(
            PracticeQuestion(
                class_id=world.class_id,
                kind="mcq",
                stem=f"Synthetic {next(SERIAL)}",
                options=["A", "B", "C"],
                answer_key="0",
                explanation="Synthetic",
                source_chunk_id=world.chunks[0].id,
                source_version_id=world.versions[0].id,
                origin="ai",
                status="draft",
                created_by=world.users[1].id,
            )
        )
        world.db.commit()

    first, second = flat(world, test_engine, f"/api/classes/{world.class_id}/practice", grow)
    assert len(second) == len(first) + 3
    source = second[-1]["source"]
    assert source["version_id"] == str(world.versions[0].id) and source["is_current"] is True
