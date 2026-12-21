"""UX8: CSV roster import (admin)."""

from uuid import uuid4

import pytest
from sqlalchemy import func, select
from test_auth import CSRF, class_id, login
from test_auth import auth_db as auth_db

from app.auth.models import AuditEvent, User
from app.auth.security import verify_password
from app.courses.models import ClassMember


def send(client, cid, body: bytes | str, dry_run=True):
    data = body.encode() if isinstance(body, str) else body
    return client.post(
        f"/api/admin/classes/{cid}/members/import",
        params={"dry_run": str(dry_run).lower()},
        headers=CSRF,
        files={"file": ("lop.csv", data, "text/csv")},
    )


GOOD = (
    "email,full_name,student_code,role\n"
    "new1@dutlearn.local,Sinh Viên Mới,102,\n"
    "sv3@dutlearn.local,ignored,,student\n"
    "sv1@dutlearn.local,ignored,,\n"
    "gvmoi@dutlearn.local,Giảng Viên Mới,,lecturer\n"
)


@pytest.mark.parametrize("actor,status", [(None, 401), ("sv1", 403), ("gv1", 403)])
def test_import_requires_admin(db_client, auth_db, actor, status):
    if actor:
        login(db_client, actor)
    assert send(db_client, class_id(auth_db), GOOD, dry_run=False).status_code == status
    assert auth_db.scalar(select(User).where(User.email == "new1@dutlearn.local")) is None


def test_dry_run_plans_without_writing(db_client, auth_db):
    login(db_client, "admin")
    before = auth_db.scalar(select(func.count()).select_from(ClassMember))
    body = send(db_client, class_id(auth_db), GOOD).json()
    assert [r["action"] for r in body["rows"]] == [
        "create_user",
        "enroll",
        "already_member",
        "create_user",
    ]
    assert body["rows"][3]["role"] == "lecturer"
    assert body["credentials"] == [] and body["dry_run"] is True
    assert auth_db.scalar(select(func.count()).select_from(ClassMember)) == before
    assert auth_db.scalar(select(User).where(User.email == "new1@dutlearn.local")) is None


def test_import_creates_enrolls_and_returns_passwords_once(db_client, auth_db):
    login(db_client, "admin")
    cid = class_id(auth_db)
    response = send(db_client, cid, "\ufeff" + GOOD.replace(",", ";"), dry_run=False)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["created"], body["enrolled"], body["already_member"]) == (2, 1, 1)
    assert "password_hash" not in response.text
    assert response.headers["cache-control"] == "private, no-store"
    creds = {c["email"]: c["temp_password"] for c in body["credentials"]}
    assert set(creds) == {"new1@dutlearn.local", "gvmoi@dutlearn.local"}
    auth_db.expire_all()
    new = auth_db.scalar(select(User).where(User.email == "new1@dutlearn.local"))
    assert new.system_role == "user" and new.full_name == "Sinh Viên Mới"
    assert len(creds[new.email]) == 12 and verify_password(creds[new.email], new.password_hash)
    assert creds[new.email] not in new.password_hash
    roles = dict(
        auth_db.execute(
            select(User.email, ClassMember.role)
            .join(ClassMember, ClassMember.user_id == User.id)
            .where(ClassMember.class_id == cid)
        ).all()
    )
    assert roles["gvmoi@dutlearn.local"] == "lecturer" and roles["sv3@dutlearn.local"] == "student"
    audits = auth_db.scalars(select(AuditEvent).where(AuditEvent.action == "import_members")).all()
    assert len(audits) == 1 and audits[0].detail["created"] == "2"
    assert not any(
        creds[new.email] in str(a.detail) for a in auth_db.scalars(select(AuditEvent)).all()
    )
    # the same file again changes nothing and returns no password
    again = send(db_client, cid, GOOD, dry_run=False).json()
    assert again["created"] == 0 and again["credentials"] == []


@pytest.mark.parametrize(
    "line,message",
    [
        ("not-an-email,Ai Đó,,", "Email"),
        ("x@dutlearn.local,,,", "họ tên"),
        ("y@dutlearn.local,Ai Đó,,teacher", "Vai trò"),
        ("new1@dutlearn.local,Lặp Lại,,", "trùng"),
        ("admin@dutlearn.local,Quản trị,,", "quản trị"),
    ],
)
def test_row_error_blocks_whole_import(db_client, auth_db, line, message):
    login(db_client, "admin")
    cid = class_id(auth_db)
    response = send(db_client, cid, GOOD + line + "\n", dry_run=False)
    assert response.status_code == 409 and response.json()["error"]["code"] == "import_has_errors"
    # nothing written, not even the valid rows before it
    assert auth_db.scalar(select(User).where(User.email == "new1@dutlearn.local")) is None
    preview = send(db_client, cid, GOOD + line + "\n").json()
    assert preview["errors"] == 1 and message in preview["rows"][-1]["message"]


def test_locked_account_is_a_row_error(db_client, auth_db):
    user = auth_db.scalar(select(User).where(User.email == "sv3@dutlearn.local"))
    user.is_active = False
    auth_db.commit()
    login(db_client, "admin")
    row = send(db_client, class_id(auth_db), GOOD).json()["rows"][1]
    assert row["action"] == "error" and "khóa" in row["message"]
    auth_db.refresh(user)
    assert user.is_active is False


@pytest.mark.parametrize(
    "body,code",
    [
        (b"email,full_name\n", "csv_empty"),
        (b"mail,name\na@b.c,X\n", "csv_header"),
        ("email,full_name\na@b.c,Ân\n".encode("cp1258"), "csv_encoding"),
        (b"email,full_name\n" + b"a@b.c,X\n" * 501, "csv_too_many_rows"),
        (b"email,full_name\n" + b"x" * (1024 * 1024), "csv_too_big"),
    ],
)
def test_file_checks(db_client, auth_db, body, code):
    login(db_client, "admin")
    response = send(db_client, class_id(auth_db), body)
    assert response.status_code == 422 and response.json()["error"]["code"] == code


def test_unknown_class_404(db_client, auth_db):
    login(db_client, "admin")
    assert send(db_client, uuid4(), GOOD).status_code == 404


def test_existing_member_role_unchanged(db_client, auth_db):
    login(db_client, "admin")
    cid = class_id(auth_db)
    body = send(
        db_client, cid, "email,full_name,role\nsv1@dutlearn.local,x,lecturer\n", dry_run=False
    )
    assert body.status_code == 200 and body.json()["rows"][0]["action"] == "already_member"
    sv1 = auth_db.scalar(select(User.id).where(User.email == "sv1@dutlearn.local"))
    auth_db.expire_all()
    role = auth_db.scalar(
        select(ClassMember.role).where(ClassMember.class_id == cid, ClassMember.user_id == sv1)
    )
    assert role == "student"


def test_gate_refuses_oversized_body(db_client, auth_db):
    login(db_client, "admin")
    big = b"email,full_name\n" + b"x" * (1024 * 1024 + 70 * 1024)
    response = send(db_client, class_id(auth_db), big)
    assert response.status_code == 413 and response.json()["error"]["code"] == "file_too_large"


def test_password_not_logged(db_client, auth_db, caplog):
    login(db_client, "admin")
    with caplog.at_level("DEBUG"):
        body = send(db_client, class_id(auth_db), GOOD, dry_run=False).json()
    for cred in body["credentials"]:
        assert cred["temp_password"] not in caplog.text
