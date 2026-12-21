"""Personal notes and bookmarks (UX3). Only the owner reads or changes them."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.locking import lock_actor
from app.courses.models import Class, ClassMember
from app.db import get_db
from app.deps import require_user
from app.materials.models import Material, MaterialVersion
from app.materials.policy import can_read_version
from app.notes.models import Note
from app.notes.schemas import NoteCreate, NoteOut, NoteUpdate
from app.tutor.models import ChatMessage, ChatSession

router = APIRouter(prefix="/api", tags=["notes"])

MAX_NOTES = 5000


def _out(
    db: Session,
    user: User,
    note: Note,
    readable: dict[UUID, bool],
    titles: dict[UUID, str | None] | None = None,
) -> NoteOut:
    if note.version_id not in readable:
        version = db.get(MaterialVersion, note.version_id)
        readable[note.version_id] = version is not None and can_read_version(db, user, version)
    available = readable[note.version_id]
    titles = {} if titles is None else titles
    if available and note.material_id not in titles:
        titles[note.material_id] = db.scalar(
            select(Material.title).where(Material.id == note.material_id)
        )
    title = titles.get(note.material_id)
    # Words the student wrote stay theirs; text and title of a source they can no
    # longer read do not come back (a revoked or replaced version, a removed class).
    return NoteOut(
        id=note.id,
        class_id=note.class_id,
        material_id=note.material_id,
        version_id=note.version_id,
        material_title=title if available else None,
        page_index=note.page_index,
        char_start=note.char_start,
        char_end=note.char_end,
        quote=note.quote if available else None,
        body=note.body,
        kind=note.kind,
        available=available,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.get("/me/notes", response_model=list[NoteOut])
def my_notes(
    response: Response,
    class_id: UUID | None = None,
    material_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> list[NoteOut]:
    response.headers["Cache-Control"] = "private, no-store"
    statement = select(Note).where(Note.user_id == user.id)
    if class_id is not None:
        statement = statement.where(Note.class_id == class_id)
    if material_id is not None:
        statement = statement.where(Note.material_id == material_id)
    rows = db.scalars(
        statement.order_by(Note.material_id, Note.page_index, Note.created_at).limit(500)
    )
    readable: dict[UUID, bool] = {}
    titles: dict[UUID, str | None] = {}
    return [_out(db, user, note, readable, titles) for note in rows]


@router.post("/me/notes", response_model=NoteOut, status_code=201)
def create_note(
    data: NoteCreate,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> NoteOut:
    # Same lock order and read rule as the reading position (RV38): the source must be
    # readable by the caller at the moment the note is written.
    material_id = db.scalar(
        select(MaterialVersion.material_id).where(MaterialVersion.id == data.version_id)
    )
    class_id = db.scalar(select(Material.class_id).where(Material.id == material_id))
    if class_id is None:
        raise HTTPException(404)
    db.execute(select(Class.id).where(Class.id == class_id).with_for_update(read=True))
    material = db.scalar(
        select(Material).where(Material.id == material_id).with_for_update(read=True)
    )
    version = db.scalar(
        select(MaterialVersion)
        .where(MaterialVersion.id == data.version_id)
        .with_for_update(read=True)
    )
    db.execute(
        select(ClassMember.id)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user.id)
        .with_for_update(read=True)
    )
    lock_actor(db, user)
    if material is None or version is None or not can_read_version(db, user, version):
        raise HTTPException(404)
    if version.page_count is None or data.page_index >= version.page_count:
        raise HTTPException(422)
    if data.source_message_id is not None:
        message = db.get(ChatMessage, data.source_message_id)
        session = db.get(ChatSession, message.session_id) if message is not None else None
        if (
            message is None
            or message.role != "assistant"
            or session is None
            or session.user_id != user.id
            or session.class_id != class_id
        ):
            raise HTTPException(404)
    if data.kind == "bookmark":
        existing = db.scalar(
            select(Note).where(
                Note.user_id == user.id,
                Note.version_id == version.id,
                Note.page_index == data.page_index,
                Note.kind == "bookmark",
            )
        )
        if existing is not None:
            response.status_code = 200
            return _out(db, user, existing, {version.id: True})
    count = db.scalar(select(func.count()).select_from(Note).where(Note.user_id == user.id))
    if (count or 0) >= MAX_NOTES:
        raise HTTPException(409, "Đã đạt giới hạn số ghi chú.")
    values = {
        "user_id": user.id,
        "class_id": class_id,
        "material_id": material.id,
        "version_id": version.id,
        **data.model_dump(exclude={"version_id"}),
    }
    statement = insert(Note).values(**values)
    if data.kind == "bookmark":
        # A concurrent request for the same page may have added it since the check above.
        statement = statement.on_conflict_do_nothing(
            index_elements=[Note.user_id, Note.version_id, Note.page_index],
            index_where=Note.kind == "bookmark",
        )
    note_id = db.scalar(statement.returning(Note.id))
    db.commit()
    if note_id is None:
        existing = db.scalar(
            select(Note).where(
                Note.user_id == user.id,
                Note.version_id == version.id,
                Note.page_index == data.page_index,
                Note.kind == "bookmark",
            )
        )
        assert existing is not None
        response.status_code = 200
        return _out(db, user, existing, {})
    note = db.get(Note, note_id)
    assert note is not None
    return _out(db, user, note, {version.id: True})


def _own(db: Session, user: User, note_id: UUID) -> Note:
    note = db.scalar(
        select(Note).where(Note.id == note_id, Note.user_id == user.id).with_for_update()
    )
    if note is None:
        raise HTTPException(404)
    return note


@router.patch("/me/notes/{note_id}", response_model=NoteOut)
def update_note(
    note_id: UUID,
    data: NoteUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> NoteOut:
    note = _own(db, user, note_id)
    if note.kind == "bookmark":
        raise HTTPException(422)
    # The note must keep text the owner can still see: the quote is hidden once the
    # source is no longer readable, so clearing the body then would leave nothing.
    version = db.get(MaterialVersion, note.version_id)
    quote_visible = (
        note.quote is not None and version is not None and can_read_version(db, user, version)
    )
    if not (data.body or quote_visible):
        raise HTTPException(422)
    note.body = data.body
    db.commit()
    db.refresh(note)
    return _out(db, user, note, {})


@router.delete("/me/notes/{note_id}", status_code=204)
def delete_note(
    note_id: UUID, db: Session = Depends(get_db), user: User = Depends(require_user)
) -> Response:
    db.delete(_own(db, user, note_id))
    db.commit()
    return Response(status_code=204)
