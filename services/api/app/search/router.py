"""Keyword search in a class's readable materials (UX3). No LLM, no chat record."""

import re
import unicodedata
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import ColumnElement, and_, func, literal_column
from sqlalchemy.orm import Session

from app.auth.models import User
from app.courses.models import Class
from app.db import get_db
from app.deps import class_role, require_class_member, require_user
from app.materials.models import Chunk, Material
from app.rag.scope import scoped_chunks

router = APIRouter(prefix="/api", tags=["search"])

SNIPPET = 240
_SIMPLE: ColumnElement[str] = literal_column("'simple'::regconfig")
_WORD = re.compile(r"[\w.:#+-]+", re.UNICODE)


class SearchHit(BaseModel):
    material_id: UUID
    version_id: UUID
    material_title: str
    page_index: int
    page_label: str | None
    char_start: int
    char_end: int
    snippet: str
    # Matched spans inside `snippet`, as [start, end) offsets: the client highlights them.
    marks: list[tuple[int, int]]
    # First match as code point offsets into the page text (the reader's `hl=start-end`).
    hl_start: int | None
    hl_end: int | None


def search_terms(q: str) -> list[str]:
    words = [w.strip(".:-") for w in _WORD.findall(q.casefold())]
    return [w for w in dict.fromkeys(words) if w]


def snippet_for(text: str, terms: list[str]) -> tuple[str, list[tuple[int, int]]]:
    folded = text.casefold()
    hits = sorted(
        (m.start(), m.end()) for term in terms for m in re.finditer(re.escape(term), folded)
    )
    first = hits[0][0] if hits else 0
    start = max(0, min(first - SNIPPET // 3, len(text) - SNIPPET))
    end = min(len(text), start + SNIPPET)
    # Do not cut a word in half at either edge.
    if start > 0:
        space = text.find(" ", start, first if hits else end)
        start = space + 1 if space != -1 else start
    if end < len(text):
        space = text.rfind(" ", max(start, first), end)
        end = space if space > start else end
    prefix = "…" if start > 0 else ""
    body = re.sub(r"\s+", " ", text[start:end])
    snippet = prefix + body + ("…" if end < len(text) else "")
    # Recompute marks on the snippet text (whitespace was collapsed).
    marks: list[tuple[int, int]] = []
    folded_snippet = snippet.casefold()
    for term in terms:
        marks.extend((m.start(), m.end()) for m in re.finditer(re.escape(term), folded_snippet))
    return snippet, sorted(set(marks))


def first_match(text: str, terms: list[str], phrase: str = "") -> tuple[int, int] | None:
    folded = text.casefold()
    whole = re.sub(r"\s+", " ", phrase.casefold()).strip()
    if whole and len(folded) == len(text) and (i := folded.find(whole)) != -1:
        return (i, i + len(whole))
    found = [(i, i + len(t)) for t in terms if (i := folded.find(t)) != -1]
    # casefold can change lengths (ß -> ss); then the offsets no longer fit the text.
    if not found or len(folded) != len(text):
        return None
    return min(found)


def _escape_like(word: str) -> str:
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/classes/{class_id}/search", response_model=list[SearchHit])
def search_class(
    response: Response,
    q: str = Query(min_length=2, max_length=200),
    material_id: UUID | None = None,
    limit: int = Query(20, ge=1, le=50),
    classroom: Class = Depends(require_class_member),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> list[SearchHit]:
    response.headers["Cache-Control"] = "private, no-store"
    q = unicodedata.normalize("NFC", q).strip()
    terms = search_terms(q)
    if len(q) < 2 or not terms:
        raise HTTPException(422)
    if material_id is not None:
        material = db.get(Material, material_id)
        role = class_role(db, user, classroom.id)
        if (
            material is None
            or material.class_id != classroom.id
            or (role != "lecturer" and material.visibility != "students")
        ):
            raise HTTPException(404)
    # I2: only chunks of the active, published version the caller may read.
    base = scoped_chunks(db, user=user, class_id=classroom.id)
    if material_id is not None:
        base = base.where(Material.id == material_id)
    columns = base.with_only_columns(Chunk, Material.id, Material.title)
    vector = func.to_tsvector(_SIMPLE, Chunk.text)
    query = func.websearch_to_tsquery(_SIMPLE, q)
    rows = db.execute(
        columns.where(vector.op("@@")(query))
        .order_by(func.ts_rank(vector, query).desc(), Material.title, Chunk.ordinal)
        .limit(limit)
    ).all()
    if not rows:
        # Identifiers (Stack::push, a_b) are split differently by the text parser.
        rows = db.execute(
            columns.where(
                and_(*(Chunk.text.ilike(f"%{_escape_like(t)}%", escape="\\") for t in terms))
            )
            .order_by(Material.title, Chunk.ordinal)
            .limit(limit)
        ).all()
    hits = []
    for chunk, mid, title in rows:
        snippet, marks = snippet_for(chunk.text, terms)
        # Offsets are only known to fit the start page when the chunk stays on it.
        first = (
            first_match(chunk.text, terms, q) if chunk.page_index_end == chunk.page_index else None
        )
        hits.append(
            SearchHit(
                material_id=mid,
                version_id=chunk.version_id,
                material_title=title,
                page_index=chunk.page_index,
                page_label=chunk.page_label,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                snippet=snippet,
                marks=marks,
                hl_start=chunk.char_start + first[0] if first else None,
                hl_end=chunk.char_start + first[1] if first else None,
            )
        )
    return hits
