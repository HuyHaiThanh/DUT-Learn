"""UX6: assignment and submission files, archive, submission comments."""

import io
import zipfile
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_assignments import CSRF, auth, create, write  # noqa: F401
from test_assignments import data as data

from app.assignments.files import clean_filename
from app.assignments.models import Assignment, SubmissionFile
from app.config import get_settings
from app.notifications.models import Notification


@pytest.fixture(autouse=True)
def _storage(tmp_path, monkeypatch):
    monkeypatch.setenv("DUT_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def stored(data, id):
    from app.assignments.models import Submission, SubmissionVersion

    data["db"].expire_all()
    return (
        data["db"]
        .scalars(
            select(SubmissionFile)
            .join(SubmissionVersion, SubmissionVersion.id == SubmissionFile.submission_version_id)
            .join(Submission, Submission.id == SubmissionVersion.submission_id)
            .where(Submission.assignment_id == id)
        )
        .all()
    )


def send(client, id, files, content="Bài làm", key=None):
    return client.post(
        f"/api/assignments/{id}/submissions",
        headers=CSRF,
        data={"content": content, "idempotency_key": key or str(uuid4())},
        files=[("files", f) for f in files],
    )


MAIN = ("main.cpp", b"int main() { return 0; }", "text/x-c")


def test_student_submits_files_and_only_owner_and_lecturer_download(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    sent = send(db_client, id, [MAIN, ("bao cao.pdf", b"%PDF-1.7", "application/pdf")])
    assert sent.status_code == 200, sent.text
    files = sent.json()["files"]
    assert [f["filename"] for f in files] == ["bao cao.pdf", "main.cpp"]
    got = db_client.get(f"/api/submission-files/{files[1]['id']}")
    assert got.status_code == 200 and got.content == MAIN[1]
    assert got.headers["content-disposition"].startswith("attachment;")
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-type"] == "application/octet-stream"
    assert "no-store" in got.headers["cache-control"]
    for actor in ("student_b", "other_student", "other_lecturer", "admin"):
        auth(db_client, data, actor)
        assert db_client.get(f"/api/submission-files/{files[0]['id']}").status_code == 404
    auth(db_client, data, "lecturer")
    assert db_client.get(f"/api/submission-files/{files[0]['id']}").status_code == 200
    archive = db_client.get(f"/api/submission-versions/{sent.json()['version_id']}/archive")
    assert archive.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert sorted(names) == ["bao cao.pdf", "main.cpp", "noi-dung.md"]
    auth(db_client, data, "student")
    # The owner already knows the submission exists: 403, as for /submission-versions/{id}.
    archive = db_client.get(f"/api/submission-versions/{sent.json()['version_id']}/archive")
    assert archive.status_code == 403
    history = db_client.get(f"/api/assignments/{id}/submissions/me").json()
    assert [f["filename"] for f in history[0]["files"]] == ["bao cao.pdf", "main.cpp"]


@pytest.mark.parametrize(
    ("files", "code"),
    [
        ([("virus.exe", b"MZ", "application/octet-stream")], "file_type_not_allowed"),
        ([("big.zip", b"0" * (10 * 1024 * 1024 + 1), "application/zip")], "file_too_big"),
        ([(f"f{i}.py", b"x", "text/plain") for i in range(6)], "too_many_files"),
    ],
)
def test_file_limits(db_client, data, files, code):
    id = create(db_client, data)
    auth(db_client, data, "student")
    response = send(db_client, id, files)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert stored(data, id) == []


def test_files_only_and_empty_submissions(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    assert send(db_client, id, [MAIN], content="").status_code == 200
    empty = send(db_client, id, [], content="  ")
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "empty_submission"


def test_same_key_same_files_replays_other_files_conflict(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    key = str(uuid4())
    first = send(db_client, id, [MAIN], key=key)
    again = send(db_client, id, [MAIN], key=key)
    assert again.status_code == 200 and again.json()["version_id"] == first.json()["version_id"]
    other = send(db_client, id, [("main.cpp", b"int main() { return 1; }", "text/x-c")], key=key)
    assert other.status_code == 409
    # The replay stored no second copy.
    assert len(stored(data, id)) == 1


def test_closed_assignment_refuses_files(db_client, data):
    id = create(db_client, data)
    write(db_client, "PATCH", f"/assignments/{id}", {"status": "closed"})
    auth(db_client, data, "student")
    response = send(db_client, id, [MAIN])
    assert response.status_code == 409
    assert stored(data, id) == []


def test_assignment_files_follow_the_assignment(db_client, data):
    id = create(db_client, data, published=False)
    files = [("files", ("de.pdf", b"%PDF-1.7", "application/pdf"))]
    added = db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=files)
    assert added.status_code == 201, added.text
    file_id = added.json()[0]["id"]
    assert db_client.get(f"/api/assignment-files/{file_id}").status_code == 200
    auth(db_client, data, "student")
    # Draft: the student sees nothing, not even the file.
    assert db_client.get(f"/api/assignment-files/{file_id}").status_code == 404
    response = db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=files)
    assert response.status_code in (403, 404)
    auth(db_client, data, "lecturer")
    write(db_client, "PATCH", f"/assignments/{id}", {"status": "published"})
    auth(db_client, data, "student")
    assert db_client.get(f"/api/assignment-files/{file_id}").status_code == 200
    listed = db_client.get(f"/api/assignments/{id}").json()["files"]
    assert [f["filename"] for f in listed] == ["de.pdf"]
    for actor in ("other_student", "admin", "other_lecturer"):
        auth(db_client, data, actor)
        assert db_client.get(f"/api/assignment-files/{file_id}").status_code == 404
    auth(db_client, data, "lecturer")
    assert db_client.delete(f"/api/assignment-files/{file_id}", headers=CSRF).status_code == 204
    assert db_client.get(f"/api/assignment-files/{file_id}").status_code == 404


def test_comments_are_between_owner_and_lecturer(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    version = send(db_client, id, [MAIN]).json()["version_id"]
    path = f"/api/submission-versions/{version}/comments"
    posted = db_client.post(path, headers=CSRF, json={"body": "Em đã sửa lỗi biên."})
    assert posted.status_code == 201
    for actor in ("student_b", "other_student", "other_lecturer", "admin"):
        auth(db_client, data, actor)
        assert db_client.get(path).status_code == 404
        assert db_client.post(path, headers=CSRF, json={"body": "x"}).status_code == 404
    auth(db_client, data, "lecturer")
    assert [c["body"] for c in db_client.get(path).json()] == ["Em đã sửa lỗi biên."]
    assert db_client.post(path, headers=CSRF, json={"body": "Tốt."}).status_code == 201
    db = data["db"]
    db.expire_all()
    notices = db.scalars(select(Notification).where(Notification.type == "submission_comment"))
    targets = {n.user_id for n in notices}
    assert targets == {data["users"]["lecturer"], data["users"]["student"]}
    assert db.get(Assignment, id) is not None


def test_clean_filename():
    assert clean_filename("../../etc/passwd") == "passwd"
    assert clean_filename("C:\\Users\\a\\bài 1.cpp") == "bài 1.cpp"
    assert clean_filename("a\x00b<>.py") == "a_b__.py"
    assert clean_filename("...") == "tep"


def _remove(data, name):
    from app.courses.models import ClassMember

    db = data["db"]
    db.query(ClassMember).filter(
        ClassMember.user_id == data["users"][name], ClassMember.class_id == data["class"].id
    ).delete()
    db.commit()


def test_closed_class_or_removed_student_loses_downloads_and_comments(db_client, data):
    from app.courses.models import Class

    id = create(db_client, data)
    added = db_client.post(
        f"/api/assignments/{id}/files", headers=CSRF, files=[("files", MAIN)]
    ).json()
    auth(db_client, data, "student")
    sent = send(db_client, id, [MAIN]).json()
    paths = [
        f"/api/assignment-files/{added[0]['id']}",
        f"/api/submission-files/{sent['files'][0]['id']}",
        f"/api/submission-versions/{sent['version_id']}/comments",
    ]
    assert all(db_client.get(p).status_code == 200 for p in paths)
    db = data["db"]
    db.get(Class, data["class"].id).status = "closed"
    db.commit()
    assert [db_client.get(p).status_code for p in paths] == [404, 404, 404]
    comment = db_client.post(paths[2], headers=CSRF, json={"body": "x"})
    assert comment.status_code == 404
    db.get(Class, data["class"].id).status = "open"
    db.commit()
    _remove(data, "student")
    assert [db_client.get(p).status_code for p in paths] == [404, 404, 404]


def test_archive_and_assignment_files_are_lecturer_only(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    version = send(db_client, id, [MAIN]).json()["version_id"]
    for actor in ("student_b", "other_lecturer", "admin"):
        auth(db_client, data, actor)
        assert db_client.get(f"/api/submission-versions/{version}/archive").status_code == 404
    auth(db_client, data, "lecturer")
    one = [("files", MAIN)]
    first = db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=one).json()
    auth(db_client, data, "student")
    assert (
        db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=one).status_code == 403
    )
    deleted = db_client.delete(f"/api/assignment-files/{first[0]['id']}", headers=CSRF)
    assert deleted.status_code == 403
    auth(db_client, data, "other_student")
    assert (
        db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=one).status_code == 404
    )
    auth(db_client, data, "lecturer")
    four = [("files", (f"f{i}.py", b"x", "text/plain")) for i in range(4)]
    assert (
        db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=four).status_code == 201
    )
    sixth = db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=one)
    assert sixth.status_code == 422 and sixth.json()["error"]["code"] == "too_many_files"
    write(db_client, "PATCH", f"/assignments/{id}", {"status": "closed"})
    closed = db_client.post(f"/api/assignments/{id}/files", headers=CSRF, files=one)
    assert closed.status_code == 409


def test_seven_files_get_the_documented_error(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    response = send(db_client, id, [(f"f{i}.py", b"x", "text/plain") for i in range(7)])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "too_many_files"


def test_json_and_multipart_without_files_share_the_key(db_client, data):
    id = create(db_client, data)
    auth(db_client, data, "student")
    key = str(uuid4())
    first = write(
        db_client,
        "POST",
        f"/assignments/{id}/submissions",
        {"content": "Bài làm", "idempotency_key": key},
    )
    again = send(db_client, id, [], content="Bài làm", key=key)
    assert again.status_code == 200 and again.json()["version_id"] == first["version_id"]


def test_files_leave_the_disk_on_failure_and_on_delete(db_client, data, tmp_path, monkeypatch):
    from app.assignments import service

    id = create(db_client, data)
    auth(db_client, data, "student")

    def broken(*args, **kwargs):
        raise RuntimeError("event store down")

    with monkeypatch.context() as patch:
        patch.setattr(service, "record_event", broken)
        # The app turns the unexpected error into a 500; the bytes must not stay behind.
        assert send(db_client, id, [MAIN]).status_code == 500
    assert not any(p.is_file() for p in (tmp_path / "submissions").rglob("*"))
    assert stored(data, id) == []
    auth(db_client, data, "lecturer")
    draft = create(db_client, data, published=False)
    db_client.post(f"/api/assignments/{draft}/files", headers=CSRF, files=[("files", MAIN)])
    assert any(p.is_file() for p in (tmp_path / "assignments").rglob("*"))
    assert db_client.delete(f"/api/assignments/{draft}", headers=CSRF).status_code == 204
    assert not any(p.is_file() for p in (tmp_path / "assignments").rglob("*"))


def test_clean_filename_drops_format_characters():
    assert clean_filename("bai\u202efdp.py") == "baifdp.py"
