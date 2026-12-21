"""UX8: gradebook and CSV export (lecturers of the class only)."""

import csv
import io

import pytest

from app.progress.gradebook import student_code
from tests.test_assignments import auth, create, submit, write
from tests.test_assignments import data as data


def graded(client, data):
    """Assignment with: student graded 8 then resubmitted with a draft 9; student_b drafted 6."""
    item = create(client, data)
    auth(client, data, "student")
    first = submit(client, item)
    auth(client, data, "lecturer")
    path = f"/submission-versions/{first['version_id']}/grades"
    draft = write(client, "POST", path, {"grade": 8, "comment": "Tốt"})
    write(
        client,
        "POST",
        f"/grade-revisions/{draft['revision_id']}/publish",
        {"grade": 8, "comment": "Tốt"},
    )
    auth(client, data, "student")
    second = submit(client, item, "Lần hai")
    auth(client, data, "lecturer")
    write(
        client,
        "POST",
        f"/submission-versions/{second['version_id']}/grades",
        {"grade": 9, "comment": "Nháp"},
    )
    auth(client, data, "student_b")
    other = submit(client, item, "B")
    auth(client, data, "lecturer")
    write(
        client,
        "POST",
        f"/submission-versions/{other['version_id']}/grades",
        {"grade": 6, "comment": "Nháp B"},
    )
    return item


@pytest.mark.parametrize(
    "actor,status",
    [
        (None, 401),
        ("student", 403),
        ("other_lecturer", 404),
        ("other_student", 404),
        ("admin", 404),
    ],
)
def test_gradebook_permissions(db_client, data, actor, status):
    if actor:
        auth(db_client, data, actor)
    else:
        db_client.cookies.clear()
    cid = data["class"].id
    assert db_client.get(f"/api/classes/{cid}/gradebook").status_code == status
    assert db_client.get(f"/api/classes/{cid}/gradebook.csv").status_code == status


def test_gradebook_cells(db_client, data):
    item = graded(db_client, data)
    auth(db_client, data, "lecturer")
    book = db_client.get(f"/api/classes/{data['class'].id}/gradebook").json()
    column = next(i for i, a in enumerate(book["assignments"]) if a["id"] == item)
    rows = {r["full_name"]: r["cells"][column] for r in book["rows"]}
    assert set(rows) == {"student", "student_b", "unsubmitted"}  # students of this class only
    assert rows["student"] == {
        "assignment_id": item,
        "status": "submitted",  # resubmitted after grading
        "is_late": True,
        "grade": 8.0,  # the published grade stays
        "draft_grade": 9.0,
        "version_no": 2,
    }
    assert rows["student_b"]["grade"] is None and rows["student_b"]["draft_grade"] == 6.0
    assert rows["unsubmitted"]["status"] == "not_submitted"
    assert "rank" not in str(book).lower()


def rows_of(text):
    return {r["ho_ten"]: r for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff")))}


def test_csv_hides_drafts_unless_asked(db_client, data):
    graded(db_client, data)
    auth(db_client, data, "lecturer")
    path = f"/api/classes/{data['class'].id}/gradebook.csv"
    response = db_client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8")
    assert text.startswith("\ufeffma_sv,ho_ten,email")
    assert "nháp" not in text.splitlines()[0]
    rows = rows_of(text)
    assert rows["student"]["Bài tập"] == "8"
    assert rows["student"]["Bài tập (trạng thái)"] == "đã nộp, muộn"
    assert rows["student_b"]["Bài tập"] == ""  # draft 6 not exported
    assert "9" not in rows["student"].values() and "6" not in rows["student_b"].values()
    drafts = rows_of(db_client.get(path, params={"include_drafts": True}).content.decode("utf-8"))
    column = "Bài tập (điểm nháp, chưa công bố)"
    assert drafts["student_b"][column] == "6" and drafts["student"][column] == "9"


def test_csv_neutralises_formulas(db_client, data):
    auth(db_client, data, "lecturer")
    item = write(
        db_client,
        "POST",
        f"/classes/{data['class'].id}/assignments",
        {"title": "=HYPERLINK(1)", "instructions": "x", "criteria": "y"},
        201,
    )
    write(db_client, "PATCH", f"/assignments/{item['id']}", {"status": "published"})
    header = db_client.get(f"/api/classes/{data['class'].id}/gradebook.csv").content.decode()
    assert "'=HYPERLINK(1)" in header.splitlines()[0]


def test_student_code():
    assert student_code("102220108@sv1.dut.udn.vn") == "102220108"
    assert student_code("sv.thao@demo.dutlearn.local") == ""


def test_csv_neutralises_formula_names(db_client, data):
    from app.auth.models import User

    db = data["db"]
    db.get(User, data["users"]["student_b"]).full_name = "=cmd|' /C calc'!A0"
    db.commit()
    auth(db_client, data, "lecturer")
    text = db_client.get(f"/api/classes/{data['class'].id}/gradebook.csv").content.decode()
    assert "'=cmd" in text and ",=cmd" not in text
