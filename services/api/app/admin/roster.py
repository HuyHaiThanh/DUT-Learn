"""UX8: import a class roster from CSV (admin only).

The file is parsed and planned row by row; ``dry_run`` returns the plan, otherwise the plan
is applied in one transaction and only when no row has an error. New accounts get a random
temporary password that is returned once and never stored in clear text or logged.
"""

import csv
import io
import secrets
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.admin.service import ADMIN_SET_LOCK
from app.auth.models import AuditEvent, User
from app.auth.security import hash_password
from app.courses.locking import recheck_admin
from app.courses.models import Class, ClassMember
from app.errors import APIError

MAX_BYTES = 1024 * 1024
MAX_ROWS = 500
PASSWORD_LENGTH = 12
# No look-alike characters (0/O, 1/l/I) so a password read aloud or printed survives.
TEMP_CHARS = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"

Action = Literal["create_user", "enroll", "already_member", "error"]
Role = Literal["student", "lecturer"]


class RosterRow(BaseModel):
    row: int
    email: str
    full_name: str
    role: Role | None
    action: Action
    message: str


class Credential(BaseModel):
    email: str
    temp_password: str


class ImportResult(BaseModel):
    dry_run: bool
    rows: list[RosterRow]
    created: int
    enrolled: int
    already_member: int
    errors: int
    # Only after a real import, and only this once.
    credentials: list[Credential] = []


async def read_csv(request: Request) -> bytes:
    try:
        form = await request.form(max_files=1, max_fields=5)
    except StarletteHTTPException as exc:
        raise APIError(422, "csv_invalid", "Chỉ gửi một tệp CSV.") from exc
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise APIError(422, "csv_missing", "Chọn tệp CSV danh sách lớp.")
    data = await upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise APIError(422, "csv_too_big", "Tệp CSV tối đa 1 MB.")
    return data


def parse(data: bytes) -> list[tuple[int, dict[str, str]]]:
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise APIError(422, "csv_encoding", "Tệp phải mã hóa UTF-8.") from None
    if "\x00" in content:
        raise APIError(422, "csv_invalid", "Tệp CSV không hợp lệ.")
    first = content.split("\n", 1)[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.reader(io.StringIO(content, newline=""), delimiter=delimiter)
    try:
        header = next(reader, None)
        if header is None:
            raise APIError(422, "csv_empty", "Tệp CSV trống.")
        names = [h.strip().lower() for h in header]
        if "email" not in names or "full_name" not in names:
            raise APIError(422, "csv_header", "Dòng đầu phải có cột email và full_name.")
        rows: list[tuple[int, dict[str, str]]] = []
        for line_no, values in enumerate(reader, start=2):
            if not any(v.strip() for v in values):
                continue
            if len(rows) >= MAX_ROWS:
                raise APIError(422, "csv_too_many_rows", f"Tối đa {MAX_ROWS} dòng mỗi lần nhập.")
            rows.append(
                (
                    line_no,
                    {
                        n: (values[i].strip() if i < len(values) else "")
                        for i, n in enumerate(names)
                    },
                )
            )
    except csv.Error:
        raise APIError(422, "csv_invalid", "Tệp CSV không hợp lệ.") from None
    if not rows:
        raise APIError(422, "csv_empty", "Tệp CSV không có dòng dữ liệu.")
    return rows


def _row_error(line: int, email: str, name: str, message: str) -> RosterRow:
    return RosterRow(
        row=line, email=email, full_name=name, role=None, action="error", message=message
    )


def plan(db: Session, class_id: UUID, rows: list[tuple[int, dict[str, str]]]) -> list[RosterRow]:
    emails = [values.get("email", "").lower() for _, values in rows]
    users = {u.email: u for u in db.scalars(select(User).where(User.email.in_(emails)))}
    members = {
        user_id: role
        for user_id, role in db.execute(
            select(ClassMember.user_id, ClassMember.role).where(ClassMember.class_id == class_id)
        )
    }
    seen: set[str] = set()
    result: list[RosterRow] = []
    for line, values in rows:
        email = values.get("email", "").lower()
        name = values.get("full_name", "")
        role_text = (values.get("role") or "student").lower()
        if not email or "@" not in email or any(c.isspace() for c in email) or len(email) > 320:
            result.append(_row_error(line, email, name, "Email không hợp lệ."))
            continue
        if email in seen:
            result.append(_row_error(line, email, name, "Email trùng với một dòng phía trên."))
            continue
        seen.add(email)
        if role_text not in ("student", "lecturer"):
            result.append(_row_error(line, email, name, "Vai trò phải là student hoặc lecturer."))
            continue
        role: Role = "lecturer" if role_text == "lecturer" else "student"
        user = users.get(email)
        if user is None:
            if not 1 <= len(name) <= 200:
                result.append(
                    _row_error(line, email, name, "Cần họ tên (1–200 ký tự) cho tài khoản mới.")
                )
                continue
            result.append(
                RosterRow(
                    row=line,
                    email=email,
                    full_name=name,
                    role=role,
                    action="create_user",
                    message="Tạo tài khoản và ghi danh.",
                )
            )
            continue
        if not user.is_active:
            result.append(
                _row_error(
                    line,
                    email,
                    user.full_name,
                    "Tài khoản đang bị khóa; mở khóa trước khi ghi danh.",
                )
            )
        elif user.system_role == "admin":
            result.append(
                _row_error(
                    line, email, user.full_name, "Tài khoản quản trị không ghi danh vào lớp."
                )
            )
        elif user.id in members:
            current = "giảng viên" if members[user.id] == "lecturer" else "sinh viên"
            result.append(
                RosterRow(
                    row=line,
                    email=email,
                    full_name=user.full_name,
                    role=members[user.id],
                    action="already_member",
                    message=f"Đã là {current} của lớp; không đổi.",
                )
            )
        else:
            result.append(
                RosterRow(
                    row=line,
                    email=email,
                    full_name=user.full_name,
                    role=role,
                    action="enroll",
                    message="Ghi danh tài khoản sẵn có.",
                )
            )
    return result


def _summary(rows: list[RosterRow], dry_run: bool, credentials: list[Credential]) -> ImportResult:
    count = {
        a: sum(r.action == a for r in rows)
        for a in ("create_user", "enroll", "already_member", "error")
    }
    return ImportResult(
        dry_run=dry_run,
        rows=rows,
        created=count["create_user"],
        enrolled=count["enroll"],
        already_member=count["already_member"],
        errors=count["error"],
        credentials=credentials,
    )


def temp_password() -> str:
    return "".join(secrets.choice(TEMP_CHARS) for _ in range(PASSWORD_LENGTH))


def import_roster(
    db: Session, actor: User, class_id: UUID, data: bytes, dry_run: bool
) -> ImportResult:
    rows = parse(data)
    if not dry_run:
        # Same lock as other account changes; then the admin is re-read under a shared lock.
        db.execute(text(ADMIN_SET_LOCK))
        recheck_admin(db, actor)
    classroom = (
        db.scalar(select(Class).where(Class.id == class_id).with_for_update(read=True))
        if not dry_run
        else db.get(Class, class_id)
    )
    if classroom is None:
        raise HTTPException(404)
    planned = plan(db, class_id, rows)
    if dry_run:
        return _summary(planned, True, [])
    if any(r.action == "error" for r in planned):
        db.rollback()
        raise APIError(
            409,
            "import_has_errors",
            "Tệp còn dòng lỗi; chưa ghi gì. Sửa các dòng lỗi rồi nhập lại.",
            {"rows": ", ".join(str(r.row) for r in planned if r.action == "error")},
        )
    credentials: list[Credential] = []
    users = {
        u.email: u
        for u in db.scalars(select(User).where(User.email.in_([r.email for r in planned])))
    }
    try:
        for r in planned:
            if r.action == "already_member":
                continue
            if r.action == "create_user":
                password = temp_password()
                user = User(
                    email=r.email, full_name=r.full_name, password_hash=hash_password(password)
                )
                db.add(user)
                db.flush()
                db.add(
                    AuditEvent(
                        actor_id=actor.id,
                        action="create",
                        target_type="user",
                        target_id=user.id,
                        detail={"via": "roster_import"},
                    )
                )
                credentials.append(Credential(email=r.email, temp_password=password))
            else:
                user = users[r.email]
            member = ClassMember(class_id=class_id, user_id=user.id, role=r.role)
            db.add(member)
            db.flush()
            db.add(
                AuditEvent(
                    actor_id=actor.id,
                    action="create",
                    target_type="class_member",
                    target_id=member.id,
                    detail={"via": "roster_import"},
                )
            )
        summary = _summary(planned, False, credentials)
        db.add(
            AuditEvent(
                actor_id=actor.id,
                action="import_members",
                target_type="class",
                target_id=class_id,
                detail={
                    "created": str(summary.created),
                    "enrolled": str(summary.enrolled),
                    "already_member": str(summary.already_member),
                },
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise APIError(
            409, "conflict", "Danh sách vừa thay đổi; hãy xem trước và nhập lại."
        ) from None
    return summary
