"""UX8: lecturer workbench counts only this class's pending items."""

from uuid import uuid4

import pytest

from app.courses.models import Class
from app.practice.models import PracticeQuestion
from app.progress.models import LearningEvent
from app.questions.models import ClassQuestion
from tests.test_assignments import auth, create, submit, write
from tests.test_assignments import data as data


def add_items(db, class_id, author):
    db.add_all(
        [
            PracticeQuestion(
                class_id=class_id,
                kind="mcq",
                stem="AI?",
                options=["a", "b"],
                answer_key="0",
                explanation="",
                origin="ai",
                status="draft",
                created_by=author,
            ),
            ClassQuestion(
                class_id=class_id, author_id=author, title="Thầy ơi?", visibility="class"
            ),
            ClassQuestion(class_id=class_id, author_id=author, title="Ẩn", hidden=True),
        ]
    )
    db.commit()


@pytest.mark.parametrize(
    "actor,status", [(None, 401), ("student", 403), ("other_lecturer", 404), ("admin", 404)]
)
def test_workbench_permissions(db_client, data, actor, status):
    if actor:
        auth(db_client, data, actor)
    else:
        db_client.cookies.clear()
    assert db_client.get(f"/api/classes/{data['class'].id}/workbench").status_code == status


def test_workbench_counts(db_client, data):
    db, classroom, users = data["db"], data["class"], data["users"]
    other = db.query(Class).filter(Class.code == "Other", Class.id != classroom.id).first()
    add_items(db, classroom.id, users["student"])
    add_items(db, other.id, users["other_student"])  # must not be counted
    item = create(db_client, data)
    auth(db_client, data, "student")
    version = submit(db_client, item)
    auth(db_client, data, "student_b")
    submit(db_client, item)
    db.add(
        LearningEvent(
            user_id=users["student"],
            class_id=classroom.id,
            type="material_opened",
            ref_type="material",
            ref_id=uuid4(),
        )
    )
    db.commit()
    auth(db_client, data, "lecturer")
    path = f"/api/classes/{classroom.id}/workbench"
    body = db_client.get(path).json()
    assert body["ungraded"] == [{"assignment_id": item, "title": "Bài tập", "count": 2}]
    assert (body["open_questions"], body["ai_drafts"], body["open_reports"]) == (1, 1, 0)
    assert body["week"]["active_students"] == 2 and body["week"]["students"] == 3
    # grading one removes it; a resubmission after grading brings it back
    grades = f"/submission-versions/{version['version_id']}/grades"
    draft = write(db_client, "POST", grades, {"grade": 7, "comment": "Ổn"})
    assert db_client.get(path).json()["ungraded"][0]["count"] == 2  # a draft is still pending
    publish = f"/grade-revisions/{draft['revision_id']}/publish"
    write(db_client, "POST", publish, {"grade": 7, "comment": "Ổn"})
    assert db_client.get(path).json()["ungraded"][0]["count"] == 1
    auth(db_client, data, "student")
    submit(db_client, item, "Lần hai")
    auth(db_client, data, "lecturer")
    assert db_client.get(path).json()["ungraded"][0]["count"] == 2
    assert "Thầy ơi" not in db_client.get(path).text  # counts only, no titles of questions
