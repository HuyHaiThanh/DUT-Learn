"""UX8: gradebook of one class for its lecturers (no ranking, T23).

Rows are the class's students; columns are its published and closed assignments. A cell
holds the student's status on the assignment, the published grade (as on the student's own
progress page) and, for the lecturer only, the grade still in draft on the latest version.
"""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assignments.models import Assignment, GradeRevision, Submission, SubmissionVersion
from app.auth.models import User
from app.courses.models import ClassMember
from app.progress.service import class_progress

CellStatus = Literal["not_submitted", "submitted", "graded"]


class Column(BaseModel):
    id: UUID
    title: str
    due_at: datetime | None
    status: Literal["published", "closed"]


class Cell(BaseModel):
    assignment_id: UUID
    status: CellStatus
    is_late: bool
    grade: float | None
    draft_grade: float | None
    version_no: int | None


class Row(BaseModel):
    user_id: UUID
    full_name: str
    email: str
    student_code: str
    cells: list[Cell]
    practice_attempted: int
    practice_mcq_correct_last: int
    practice_mcq_attempted: int


class Gradebook(BaseModel):
    assignments: list[Column]
    rows: list[Row]


def student_code(email: str) -> str:
    """DUT student accounts are `<mã sv>@…`; other accounts have no code."""
    local = email.split("@", 1)[0]
    return local if re.fullmatch(r"\d{6,12}", local) else ""


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def build(db: Session, class_id: UUID) -> Gradebook:
    students = db.scalars(
        select(User)
        .join(ClassMember, ClassMember.user_id == User.id)
        .where(ClassMember.class_id == class_id, ClassMember.role == "student")
        .order_by(User.full_name, User.id)
    ).all()
    ids = [s.id for s in students]
    assignments = db.scalars(
        select(Assignment)
        .where(Assignment.class_id == class_id, Assignment.status.in_(["published", "closed"]))
        .order_by(Assignment.due_at.nulls_last(), Assignment.created_at, Assignment.id)
    ).all()
    versions: dict[tuple[UUID, UUID], list[SubmissionVersion]] = {}
    for version, student_id, assignment_id in db.execute(
        select(SubmissionVersion, Submission.student_id, Submission.assignment_id)
        .join(Submission, Submission.id == SubmissionVersion.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.class_id == class_id, Submission.student_id.in_(ids))
        .order_by(SubmissionVersion.version_no.desc())
    ):
        versions.setdefault((student_id, assignment_id), []).append(version)
    # Newest revision of each version, and newest published revision of each version.
    latest: dict[UUID, GradeRevision] = {}
    published: dict[UUID, GradeRevision] = {}
    for revision in db.scalars(
        select(GradeRevision)
        .join(SubmissionVersion, SubmissionVersion.id == GradeRevision.submission_version_id)
        .join(Submission, Submission.id == SubmissionVersion.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.class_id == class_id, Submission.student_id.in_(ids))
        .order_by(GradeRevision.revision_no.desc())
    ):
        latest.setdefault(revision.submission_version_id, revision)
        if revision.status == "published":
            published.setdefault(revision.submission_version_id, revision)
    progress = class_progress(db, class_id, ids)
    rows = []
    for student in students:
        cells = []
        for item in assignments:
            own = versions.get((student.id, item.id), [])
            if not own:
                cells.append(
                    Cell(
                        assignment_id=item.id,
                        status="not_submitted",
                        is_late=False,
                        grade=None,
                        draft_grade=None,
                        version_no=None,
                    )
                )
                continue
            newest = own[0]
            shown = next((published[v.id] for v in own if v.id in published), None)
            current = latest.get(newest.id)
            cells.append(
                Cell(
                    assignment_id=item.id,
                    status="graded" if newest.id in published else "submitted",
                    is_late=item.due_at is not None and newest.submitted_at > item.due_at,
                    grade=_number(shown.grade) if shown else None,
                    draft_grade=_number(current.grade)
                    if current is not None and current.status == "draft"
                    else None,
                    version_no=newest.version_no,
                )
            )
        results = progress[student.id].results
        rows.append(
            Row(
                user_id=student.id,
                full_name=student.full_name,
                email=student.email,
                student_code=student_code(student.email),
                cells=cells,
                practice_attempted=results.practice_attempted,
                practice_mcq_correct_last=results.practice_mcq_correct_last,
                practice_mcq_attempted=results.practice_mcq_attempted,
            )
        )
    return Gradebook(
        assignments=[
            Column(id=a.id, title=a.title, due_at=a.due_at, status=a.status)  # type: ignore[arg-type]
            for a in assignments
        ],
        rows=rows,
    )


STATUS_TEXT = {"not_submitted": "chưa nộp", "submitted": "đã nộp", "graded": "đã chấm"}


def _safe(value: str) -> str:
    # Spreadsheet formula injection: a cell starting with = + - @ is shown as text.
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _grade(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def to_csv(book: Gradebook, include_drafts: bool) -> str:
    header = ["ma_sv", "ho_ten", "email"]
    for column in book.assignments:
        header += [column.title, f"{column.title} (trạng thái)"]
        if include_drafts:
            header.append(f"{column.title} (điểm nháp, chưa công bố)")
    header += ["luyen_tap_da_lam", "trac_nghiem_dung_lan_cuoi", "trac_nghiem_da_lam"]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([_safe(h) for h in header])
    for row in book.rows:
        line = [row.student_code, row.full_name, row.email]
        for cell in row.cells:
            status = STATUS_TEXT[cell.status] + (", muộn" if cell.is_late else "")
            line += [_grade(cell.grade), status]
            if include_drafts:
                line.append(_grade(cell.draft_grade))
        line += [
            str(row.practice_attempted),
            str(row.practice_mcq_correct_last),
            str(row.practice_mcq_attempted),
        ]
        writer.writerow([_safe(v) for v in line])
    return "\ufeff" + out.getvalue()
