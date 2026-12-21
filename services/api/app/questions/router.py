"""Class Q&A (UX5): students ask the lecturer, privately or for the whole class."""

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import recheck_class_role, recheck_student
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, require_class_member, require_user
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.policy import can_read_version
from app.notifications.service import notify_class_lecturers, notify_users
from app.questions.models import ClassQuestion, QuestionReply, QuestionVote
from app.questions.policy import viewer_role
from app.questions.schemas import (
    QuestionCreate,
    QuestionDetail,
    QuestionSummary,
    QuestionUpdate,
    ReplyCreate,
    ReplyOut,
    SnapshotSource,
    TutorSnapshot,
)
from app.tutor.models import ChatMessage, ChatSession, Citation

router = APIRouter(prefix="/api", tags=["questions"])

ANONYMOUS = "Một sinh viên"
Filter = Literal["mine", "open", "answered", "all"]


def _name(db: Session, user_id: UUID) -> str:
    return db.scalar(select(User.full_name).where(User.id == user_id)) or "Người dùng"


def _author_name(db: Session, question: ClassQuestion, viewer: str) -> str:
    # Anonymity hides the author from other students only; the lecturer always sees it.
    if question.anonymous and viewer == "student":
        return ANONYMOUS
    return _name(db, question.author_id)


def _readable(db: Session, user: User, version_id: UUID | None, cache: dict[UUID, bool]) -> bool:
    if version_id is None:
        return False
    if version_id not in cache:
        version = db.get(MaterialVersion, version_id)
        cache[version_id] = version is not None and can_read_version(db, user, version)
    return cache[version_id]


def _summary(
    db: Session, user: User, question: ClassQuestion, viewer: str, cache: dict[UUID, bool]
) -> QuestionSummary:
    votes = db.scalar(
        select(func.count())
        .select_from(QuestionVote)
        .where(QuestionVote.question_id == question.id)
    )
    voted = db.scalar(
        select(QuestionVote.id).where(
            QuestionVote.question_id == question.id, QuestionVote.user_id == user.id
        )
    )
    replies = db.scalar(
        select(func.count())
        .select_from(QuestionReply)
        .where(QuestionReply.question_id == question.id)
    )
    # The attached material's title only while the viewer may read it.
    title = (
        db.scalar(select(Material.title).where(Material.id == question.material_id))
        if _readable(db, user, question.version_id, cache)
        else None
    )
    return QuestionSummary(
        id=question.id,
        class_id=question.class_id,
        title=question.title,
        status=question.status,
        visibility=question.visibility,
        anonymous=question.anonymous,
        pinned=question.pinned,
        hidden=question.hidden,
        author_name=_author_name(db, question, viewer),
        mine=question.author_id == user.id,
        material_id=question.material_id if title is not None else None,
        material_title=title,
        page_index=question.page_index if title is not None else None,
        votes=votes or 0,
        voted=voted is not None,
        reply_count=replies or 0,
        created_at=question.created_at,
        answered_at=question.answered_at,
    )


def _snapshot(
    db: Session, user: User, data: dict[str, Any] | None, cache: dict[UUID, bool]
) -> TutorSnapshot | None:
    if not data:
        return None
    sources = []
    for source in data.get("sources", []):
        version_id = UUID(source["version_id"])
        available = _readable(db, user, version_id, cache)
        # A source the viewer cannot read reveals nothing: no id, title or page.
        sources.append(
            SnapshotSource(
                version_id=version_id if available else None,
                material_title=source.get("material_title") if available else None,
                page_index=source["page_index"] if available else None,
                page_label=source.get("page_label") if available else None,
                available=available,
            )
        )
    # Same rule as the tutor history: an answer built on a source the viewer can no
    # longer read is withdrawn as a whole (I2), its text included.
    prompt_versions = [UUID(v) for v in data.get("source_version_ids", [])]
    withdrawn = not all(s.available for s in sources) or not all(
        _readable(db, user, v, cache) for v in prompt_versions
    )
    return TutorSnapshot(content=None if withdrawn else data.get("content"), sources=sources)


def _detail(db: Session, user: User, question: ClassQuestion, viewer: str) -> QuestionDetail:
    cache: dict[UUID, bool] = {}
    summary = _summary(db, user, question, viewer, cache)
    rows = db.scalars(
        select(QuestionReply)
        .where(QuestionReply.question_id == question.id)
        .order_by(QuestionReply.created_at, QuestionReply.id)
    ).all()
    replies = []
    for reply in rows:
        by_lecturer = class_role(db, User(id=reply.author_id), question.class_id) == "lecturer"
        if reply.author_id == question.author_id:
            by_lecturer = False
            name = _author_name(db, question, viewer)
        else:
            name = _name(db, reply.author_id)
        replies.append(
            ReplyOut(
                id=reply.id,
                author_name=name,
                by_lecturer=by_lecturer,
                mine=reply.author_id == user.id,
                body=reply.body,
                is_endorsed=reply.is_endorsed,
                created_at=reply.created_at,
            )
        )
    available = _readable(db, user, question.version_id, cache)
    return QuestionDetail(
        **summary.model_dump(),
        body=question.body,
        quote=question.quote if available else None,
        version_id=question.version_id if available else None,
        source_available=available,
        tutor_snapshot=_snapshot(db, user, question.tutor_snapshot, cache),
        replies=replies,
        viewer=viewer,  # type: ignore[arg-type]
    )


def _lock_question(db: Session, question: ClassQuestion) -> None:
    """After the role locks: hold the question row so edits, replies and status changes
    are serialised (an edit cannot land after a reply), then re-read it."""
    db.execute(
        select(ClassQuestion.id).where(ClassQuestion.id == question.id).with_for_update()
    )
    db.refresh(question)


def _visible(db: Session, user: User, question_id: UUID) -> tuple[ClassQuestion, str]:
    question = db.get(ClassQuestion, question_id)
    viewer = viewer_role(db, user, question) if question is not None else None
    if question is None or viewer is None:
        raise HTTPException(404)
    return question, viewer


@router.get("/classes/{class_id}/questions", response_model=list[QuestionSummary])
def list_questions(
    response: Response,
    filter: Filter = Query("all"),
    material_id: UUID | None = None,
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> list[QuestionSummary]:
    response.headers["Cache-Control"] = "private, no-store"
    role = class_role(db, user, classroom.id)
    statement = select(ClassQuestion).where(ClassQuestion.class_id == classroom.id)
    if role != "lecturer":
        statement = statement.where(
            or_(
                ClassQuestion.author_id == user.id,
                (ClassQuestion.visibility == "class") & ClassQuestion.hidden.is_(False),
            )
        )
    if filter == "mine":
        statement = statement.where(ClassQuestion.author_id == user.id)
    elif filter == "open":
        statement = statement.where(ClassQuestion.status == "open")
    elif filter == "answered":
        statement = statement.where(ClassQuestion.status != "open")
    if material_id is not None:
        # A student may filter only by a material they can read (no probing hidden ones).
        if role != "lecturer":
            material = db.get(Material, material_id)
            active = (
                db.get(MaterialVersion, material.active_version_id)
                if material is not None and material.active_version_id is not None
                else None
            )
            if (
                material is None
                or material.class_id != classroom.id
                or active is None
                or not can_read_version(db, user, active)
            ):
                return []
        statement = statement.where(ClassQuestion.material_id == material_id)
    rows = db.scalars(
        statement.order_by(ClassQuestion.pinned.desc(), ClassQuestion.created_at.desc()).limit(200)
    ).all()
    cache: dict[UUID, bool] = {}
    result = []
    for question in rows:
        viewer = viewer_role(db, user, question)
        if viewer is not None:
            result.append(_summary(db, user, question, viewer, cache))
    return result


def _tutor_snapshot(db: Session, user: User, class_id: UUID, message_id: UUID) -> dict[str, Any]:
    message = db.get(ChatMessage, message_id)
    session = db.get(ChatSession, message.session_id) if message is not None else None
    if (
        message is None
        or message.role != "assistant"
        or message.status not in ("ok", "insufficient_evidence")
        or session is None
        or session.user_id != user.id
        or session.class_id != class_id
    ):
        raise HTTPException(404)
    rows = db.execute(
        select(Citation, Material.title, Chunk.page_label)
        .join(MaterialVersion, MaterialVersion.id == Citation.version_id)
        .join(Material, Material.id == MaterialVersion.material_id)
        .outerjoin(Chunk, Chunk.id == Citation.chunk_id)
        .where(Citation.message_id == message.id)
        .order_by(Citation.ordinal)
    ).all()
    cache: dict[UUID, bool] = {}
    versions = {c.version_id for c, *_ in rows} | set(message.source_version_ids or [])
    # Only an answer whose sources I can still read may be shared.
    if not all(_readable(db, user, v, cache) for v in versions):
        raise HTTPException(409, "Câu trả lời này dựa trên học liệu đã thay đổi.")
    return {
        "content": message.content,
        "source_version_ids": [str(v) for v in sorted(versions, key=str)],
        "sources": [
            {
                "version_id": str(c.version_id),
                "material_title": title,
                "page_index": c.page_index,
                "page_label": label,
            }
            for c, title, label in rows
        ],
    }


@router.post("/classes/{class_id}/questions", response_model=QuestionDetail, status_code=201)
def create_question(
    class_id: UUID,
    data: QuestionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> QuestionDetail:
    require_class_member(class_id, db, user)
    # RV38: account, class, membership held through commit; then the source.
    recheck_student(db, user, class_id)
    material_id = None
    if data.version_id is not None:
        # Same order as notes and reading position: class (above) → material → version.
        owner = db.scalar(
            select(MaterialVersion.material_id).where(MaterialVersion.id == data.version_id)
        )
        material = (
            db.scalar(
                select(Material).where(Material.id == owner).with_for_update(read=True)
            )
            if owner is not None
            else None
        )
        version = (
            db.scalar(
                select(MaterialVersion)
                .where(MaterialVersion.id == data.version_id)
                .with_for_update(read=True)
            )
            if material is not None
            else None
        )
        if (
            version is None
            or material is None
            or material.class_id != class_id
            or not can_read_version(db, user, version)
        ):
            raise HTTPException(404)
        if data.page_index is not None and (
            version.page_count is None or data.page_index >= version.page_count
        ):
            raise HTTPException(422)
        material_id = material.id
    snapshot = (
        _tutor_snapshot(db, user, class_id, data.tutor_message_id)
        if data.tutor_message_id is not None
        else None
    )
    question = ClassQuestion(
        class_id=class_id,
        author_id=user.id,
        title=data.title,
        body=data.body,
        visibility=data.visibility,
        anonymous=data.anonymous,
        material_id=material_id,
        version_id=data.version_id,
        page_index=data.page_index if data.version_id is not None else None,
        quote=data.quote if data.version_id is not None else None,
        tutor_snapshot=snapshot,
    )
    db.add(question)
    db.flush()
    notify_class_lecturers(
        db, class_id, "question_new", "question", question.id, data.title, actor_id=user.id
    )
    db.commit()
    db.refresh(question)
    return _detail(db, user, question, "author")


@router.get("/questions/{question_id}", response_model=QuestionDetail)
def get_question(
    question_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> QuestionDetail:
    response.headers["Cache-Control"] = "private, no-store"
    question, viewer = _visible(db, user, question_id)
    return _detail(db, user, question, viewer)


@router.post("/questions/{question_id}/replies", response_model=QuestionDetail, status_code=201)
def reply(
    question_id: UUID,
    data: ReplyCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> QuestionDetail:
    question, viewer = _visible(db, user, question_id)
    if viewer == "student":
        raise HTTPException(403, "Chỉ giảng viên và người hỏi được trả lời.")
    if viewer == "lecturer":
        db.execute(
            select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
        )
        recheck_class_role(db, user, question.class_id)
    else:
        recheck_student(db, user, question.class_id)
    _lock_question(db, question)
    db.add(QuestionReply(question_id=question.id, author_id=user.id, body=data.body))
    if viewer == "lecturer":
        if question.status == "open":
            question.status = "answered"
        question.answered_at = datetime.now(UTC)
        if question.author_id != user.id:
            notify_users(
                db,
                [question.author_id],
                question.class_id,
                "question_answered",
                "question",
                question.id,
                question.title,
            )
    else:
        # A follow-up from the asker reopens the question for the lecturer.
        question.status = "open"
        notify_class_lecturers(
            db,
            question.class_id,
            "question_new",
            "question",
            question.id,
            question.title,
            actor_id=user.id,
        )
    db.commit()
    db.refresh(question)
    return _detail(db, user, question, viewer)


@router.patch("/questions/{question_id}", response_model=QuestionDetail)
def update_question(
    question_id: UUID,
    data: QuestionUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> QuestionDetail:
    question, viewer = _visible(db, user, question_id)
    fields = data.model_dump(exclude_unset=True)
    moderation = {"status", "pinned", "hidden"} & fields.keys()
    editing = {"title", "body"} & fields.keys()
    if viewer == "lecturer":
        if editing:
            raise HTTPException(403, "Giảng viên không sửa nội dung câu hỏi.")
        db.execute(
            select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
        )
        recheck_class_role(db, user, question.class_id)
        _lock_question(db, question)
    elif viewer == "author":
        if moderation:
            raise HTTPException(403, "Chỉ giảng viên đổi trạng thái, ghim hoặc ẩn.")
        recheck_student(db, user, question.class_id)
        _lock_question(db, question)
        has_reply = db.scalar(
            select(QuestionReply.id).where(QuestionReply.question_id == question.id).limit(1)
        )
        if has_reply is not None:
            raise HTTPException(409, "Câu hỏi đã có trả lời, không sửa được nữa.")
    else:
        raise HTTPException(403)
    if data.title is not None:
        if not data.title:
            raise HTTPException(422)
        question.title = data.title
    if data.body is not None:
        question.body = data.body
    for key in ("status", "pinned", "hidden"):
        value = getattr(data, key)
        if value is not None:
            setattr(question, key, value)
    db.commit()
    db.refresh(question)
    return _detail(db, user, question, viewer)


def _votable(db: Session, user: User, question_id: UUID) -> ClassQuestion:
    question, viewer = _visible(db, user, question_id)
    if viewer == "lecturer":
        raise HTTPException(403)
    if question.visibility != "class":
        raise HTTPException(409, "Chỉ câu hỏi chung của lớp mới có “Tôi cũng thắc mắc”.")
    recheck_student(db, user, question.class_id)
    return question


@router.post("/questions/{question_id}/vote", status_code=204)
def vote(
    question_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    question = _votable(db, user, question_id)
    db.execute(
        insert(QuestionVote)
        .values(question_id=question.id, user_id=user.id)
        .on_conflict_do_nothing(constraint="uq_question_votes")
    )
    db.commit()
    return Response(status_code=204)


@router.delete("/questions/{question_id}/vote", status_code=204)
def unvote(
    question_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    question = _votable(db, user, question_id)
    found = db.scalar(
        select(QuestionVote).where(
            QuestionVote.question_id == question.id, QuestionVote.user_id == user.id
        )
    )
    if found is not None:
        db.delete(found)
    db.commit()
    return Response(status_code=204)


@router.post("/replies/{reply_id}/endorse", response_model=QuestionDetail)
def endorse(
    reply_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> QuestionDetail:
    found = db.get(QuestionReply, reply_id)
    if found is None:
        raise HTTPException(404)
    question, viewer = _visible(db, user, found.question_id)
    if viewer != "lecturer":
        raise HTTPException(403)
    db.execute(
        select(Class.id).where(Class.id == question.class_id).with_for_update(key_share=True)
    )
    recheck_class_role(db, user, question.class_id)
    _lock_question(db, question)
    db.refresh(found)
    found.is_endorsed = not found.is_endorsed
    db.commit()
    db.refresh(question)
    return _detail(db, user, question, viewer)
