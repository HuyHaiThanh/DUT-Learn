import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.config import Settings
from app.courses.models import Class, ClassMember, Lesson
from app.deps import class_role, require_class_member
from app.errors import APIError
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.policy import can_read_version
from app.progress.events import record_event
from app.rag.embedder import EmbeddingUnavailable
from app.rag.llm import LLMClient, LLMError, LLMUnavailable
from app.rag.rerank import RerankerUnavailable
from app.rag.retriever import RetrievalResult, Retriever, config_label, retrieve_page
from app.rag.scope import versions_still_valid
from app.rag.threshold import gate_score, gate_threshold, passes_evidence_gate
from app.tutor.budget import fit_prompt
from app.tutor.citations import LIMITATION, parse_citations
from app.tutor.diacritics import restore_diacritics
from app.tutor.hint_guard import SENTINEL, enforce_hint
from app.tutor.models import AnswerFeedback, ChatMessage, ChatSession, Citation
from app.tutor.prompt import PROMPT_VERSION_ANSWER, PROMPT_VERSION_HINT
from app.tutor.schemas import (
    AskRequest,
    AskResponse,
    CitationOpenResponse,
    CitationResponse,
    MessageResponse,
    SessionResponse,
)

logger = logging.getLogger(__name__)
INSUFFICIENT = (
    "Học liệu của lớp chưa đủ căn cứ để trả lời câu hỏi này. "
    "Bạn có thể diễn đạt lại câu hỏi cụ thể hơn hoặc hỏi giảng viên."
)
WITHDRAWN = "Câu trả lời này dựa trên nguồn đã được thay thế hoặc thu hồi."


@dataclass
class AskOutcome:
    response: AskResponse | None
    retrieval: RetrievalResult
    timings_ms: dict[str, float]
    prompt_tokens_est: int
    prompt_eval_count: int | None
    error: APIError | LLMError | None = None


def require_open_class(db: Session, user: User, class_id: UUID) -> None:
    classroom = require_class_member(class_id, db, user)
    if classroom.status != "open":
        raise HTTPException(404)


def owned_session(db: Session, user: User, session_id: UUID) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(404)
    require_open_class(db, user, session.class_id)
    return session


def lock_answer_sources(
    db: Session, user: User, class_id: UUID, asker_role: str, version_ids: set[UUID]
) -> None:
    # Writers use the same order: account, class, membership, then sorted
    # materials. Hold these locks through persistence, never during the model call.
    active = db.scalar(select(User.is_active).where(User.id == user.id).with_for_update(read=True))
    status = db.scalar(select(Class.status).where(Class.id == class_id).with_for_update(read=True))
    role = db.scalar(
        select(ClassMember.role)
        .where(ClassMember.class_id == class_id, ClassMember.user_id == user.id)
        .with_for_update(read=True)
    )
    list(
        db.scalars(
            select(Material.id)
            .join(MaterialVersion, MaterialVersion.material_id == Material.id)
            .where(MaterialVersion.id.in_(version_ids))
            .order_by(Material.id)
            .with_for_update(read=True, of=Material)
        )
    )
    if (
        not active
        or status != "open"
        or role != asker_role
        or versions_still_valid(db, user=user, class_id=class_id, version_ids=version_ids)
        != version_ids
    ):
        raise APIError(
            409,
            "source_changed",
            "Học liệu hoặc quyền truy cập vừa thay đổi trong lúc trả lời. Hãy hỏi lại.",
        )


def ask(
    db: Session,
    *,
    user: User,
    data: AskRequest,
    retriever: Retriever,
    llm: LLMClient,
    settings: Settings,
    request_id: str,
) -> AskOutcome:
    started = perf_counter()
    require_open_class(db, user, data.class_id)
    asker_role = class_role(db, user, data.class_id)
    if asker_role is None:
        raise HTTPException(404)
    if data.lesson_id is not None:
        lesson = db.get(Lesson, data.lesson_id)
        if (
            lesson is None
            or lesson.class_id != data.class_id
            or (asker_role == "student" and not lesson.is_published)
        ):
            raise HTTPException(404)
    if data.material_id is not None:
        material = db.get(Material, data.material_id)
        version = (
            db.get(MaterialVersion, material.active_version_id)
            if material and material.active_version_id
            else None
        )
        if (
            material is None
            or material.class_id != data.class_id
            or version is None
            or not can_read_version(db, user, version)
        ):
            raise HTTPException(404)
    if data.session_id is not None:
        session = owned_session(db, user, data.session_id)
        if session.class_id != data.class_id:
            raise HTTPException(404)
    else:
        session = ChatSession(
            user_id=user.id,
            class_id=data.class_id,
            lesson_id=data.lesson_id,
            material_id=data.material_id,
        )
    user_created = datetime.now(UTC)
    question = restore_diacritics(data.question, llm)
    retrieved_at = perf_counter()
    try:
        if data.focus == "page" and data.material_id is not None and data.page_index is not None:
            retrieval = retrieve_page(
                db,
                user=user,
                class_id=data.class_id,
                material_id=data.material_id,
                page_index=data.page_index,
                asker_role=asker_role,
            )
        else:
            retrieval = retriever.retrieve(
                db,
                user=user,
                class_id=data.class_id,
                query=question,
                k=settings.top_k,
                asker_role=asker_role,
                prefer_material_id=data.material_id,
                prefer_page_index=data.page_index,
            )
    except EmbeddingUnavailable as exc:
        raise APIError(
            503, "embedding_unavailable", "Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau."
        ) from exc
    except RerankerUnavailable as exc:
        raise APIError(
            503, "reranker_unavailable", "Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau."
        ) from exc

    timings = {"retrieve": (perf_counter() - retrieved_at) * 1000, "llm": 0.0, "total": 0.0}
    prompt_version = PROMPT_VERSION_HINT if data.mode == "hint" else PROMPT_VERSION_ANSWER
    if data.focus == "page":
        prompt_version += "+page"
    answer = INSUFFICIENT
    status = "insufficient_evidence"
    error: APIError | LLMError | None = None
    tokens = 0
    prompt_eval_count = None
    ordinals: list[int] = []
    model = settings.llm_model
    limitation = None
    source_version_ids: set[UUID] = set()
    threshold = gate_threshold(retrieval, settings)
    if passes_evidence_gate(retrieval, threshold):
        try:
            retrieval, messages, tokens = fit_prompt(retrieval, question, data.mode, settings)
            # RV8: re-check the gate on the chunks kept after the budget cut, with the
            # same kind of score the gate used.
            used_scores = [
                score
                for h in retrieval.hits
                if h.used_in_prompt and (score := gate_score(h, retrieval.gate_kind)) is not None
            ]
            if used_scores and max(used_scores) >= threshold:
                source_version_ids = {h.version_id for h in retrieval.hits if h.used_in_prompt}
                llm_started = perf_counter()
                try:
                    result = llm.generate(
                        messages, temperature=0, seed=42, max_tokens=settings.llm_max_tokens
                    )
                finally:
                    timings["llm"] = (perf_counter() - llm_started) * 1000
                if not result.text.strip():
                    # An empty answer is a model failure, not a grounded reply.
                    raise LLMUnavailable()
                model = result.model
                prompt_eval_count = result.prompt_tokens
                logger.info(
                    "tutor request_id=%s prompt_eval_count=%s", request_id, prompt_eval_count
                )
                used = [h for h in retrieval.hits if h.used_in_prompt]
                if not result.text.lstrip().startswith("KHONG_DU_CAN_CU"):
                    generated = result.text
                    # The model sometimes answers and then appends the sentinel; never
                    # show it, and treat the reply as a refusal unless it cites a source.
                    self_refused = SENTINEL.search(generated) is not None
                    if self_refused:
                        generated = "\n".join(
                            SENTINEL.sub("", line).rstrip() for line in generated.splitlines()
                        ).strip()
                    if data.mode == "hint":
                        guarded = enforce_hint(generated)
                        generated = guarded.text
                        if guarded.actions:
                            logger.info(
                                "tutor hint_guard request_id=%s actions=%s",
                                request_id,
                                guarded.actions,
                            )
                    answer, ordinals = parse_citations(generated, len(used))
                    if self_refused and not ordinals:
                        answer, ordinals = INSUFFICIENT, []
                    else:
                        status = "ok"
                        if not ordinals:
                            limitation = LIMITATION
                lock_answer_sources(db, user, data.class_id, asker_role, source_version_ids)
        except (APIError, LLMError) as exc:
            error = exc
            status = "error"
    # Delaying the insert also avoids holding FK row locks throughout generation.
    db.add(session)
    db.flush()
    metadata = dict(
        session_id=session.id,
        asker_role=asker_role,
        mode=data.mode,
        retriever=config_label(retrieval),
        model=model,
        prompt_version=prompt_version,
        latency_ms=0,
        request_id=request_id,
    )
    user_message = ChatMessage(
        **metadata, role="user", content=data.question, status="ok", created_at=user_created
    )
    db.add(user_message)
    assistant = ChatMessage(
        **metadata,
        role="assistant",
        content=None if error else answer,
        status=status,
        error_code=error.code if error else None,
        source_version_ids=sorted(source_version_ids),
        created_at=datetime.now(UTC),
    )
    db.add(assistant)
    db.flush()
    citations: list[CitationResponse] = []
    used = [h for h in retrieval.hits if h.used_in_prompt]
    if error is None:
        for ordinal in ordinals:
            hit = used[ordinal - 1]
            citation = Citation(
                message_id=assistant.id,
                chunk_id=hit.chunk_id,
                version_id=hit.version_id,
                page_index=hit.page_index,
                excerpt=hit.text[:300],
                ordinal=ordinal,
            )
            db.add(citation)
            db.flush()
            citations.append(
                CitationResponse(
                    id=citation.id,
                    ordinal=ordinal,
                    material_id=hit.material_id,
                    material_title=hit.material_title,
                    version_id=hit.version_id,
                    page_index=hit.page_index,
                    page_label=hit.page_label,
                    excerpt=citation.excerpt,
                )
            )
    # Measure the full service path, including persistence work before the final commit.
    total = int((perf_counter() - started) * 1000)
    user_message.latency_ms = assistant.latency_ms = total
    response = (
        None
        if error
        else AskResponse(
            session_id=session.id,
            message_id=assistant.id,
            status="ok" if status == "ok" else "insufficient_evidence",
            answer=answer,
            citations=citations,
            limitation=limitation,
            understood_as=question if question != data.question else None,
            retriever=config_label(retrieval),
            model=model,
            latency_ms=total,
            request_id=request_id,
        )
    )
    if error is None:
        # Counts refusals too: asking is learning activity, not answer quality.
        record_event(db, user.id, data.class_id, "question_asked", "chat_message", assistant.id)
    db.commit()
    timings["total"] = (perf_counter() - started) * 1000
    return AskOutcome(response, retrieval, timings, tokens, prompt_eval_count, error)


def list_sessions(db: Session, user: User, class_id: UUID) -> list[SessionResponse]:
    require_open_class(db, user, class_id)
    sessions = db.scalars(
        select(ChatSession)
        .where(ChatSession.user_id == user.id, ChatSession.class_id == class_id)
        .order_by(ChatSession.created_at.desc(), ChatSession.id)
    )
    counts = dict(
        db.execute(
            select(ChatMessage.session_id, func.count())
            .join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(ChatSession.user_id == user.id, ChatSession.class_id == class_id)
            .group_by(ChatMessage.session_id)
        ).all()
    )
    ranked = (
        select(
            ChatMessage.session_id,
            ChatMessage.content,
            func.row_number()
            .over(
                partition_by=ChatMessage.session_id,
                order_by=(ChatMessage.created_at.desc(), ChatMessage.id.desc()),
            )
            .label("position"),
        )
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatSession.user_id == user.id,
            ChatSession.class_id == class_id,
            ChatMessage.role == "user",
            ChatMessage.content != "",
        )
        .subquery()
    )
    questions: dict[UUID, str] = dict(
        db.execute(
            select(ranked.c.session_id, ranked.c.content).where(ranked.c.position == 1)
        ).all()
    )
    response = []
    for session in sessions:
        question = questions.get(session.id)
        response.append(
            SessionResponse(
                id=session.id,
                lesson_id=session.lesson_id,
                material_id=session.material_id,
                created_at=session.created_at,
                last_question=question[:120] if question else None,
                message_count=counts.get(session.id, 0),
            )
        )
    return response


def citation_response(db: Session, citation: Citation) -> CitationResponse:
    version = db.get(MaterialVersion, citation.version_id)
    assert version is not None
    material = db.get(Material, version.material_id)
    chunk = db.get(Chunk, citation.chunk_id)
    assert material is not None and chunk is not None
    return CitationResponse(
        id=citation.id,
        ordinal=citation.ordinal,
        material_id=material.id,
        material_title=material.title,
        version_id=citation.version_id,
        page_index=citation.page_index,
        page_label=chunk.page_label,
        excerpt=citation.excerpt,
    )


def _citation_view(
    citation: Citation, material_id: UUID | None, title: str | None, page_label: str | None
) -> CitationResponse:
    assert material_id is not None and title is not None
    return CitationResponse(
        id=citation.id,
        ordinal=citation.ordinal,
        material_id=material_id,
        material_title=title,
        version_id=citation.version_id,
        page_index=citation.page_index,
        page_label=page_label,
        excerpt=citation.excerpt,
    )


def list_messages(db: Session, user: User, session_id: UUID) -> list[MessageResponse]:
    session = owned_session(db, user, session_id)
    # Fail closed: a membership removed meanwhile gets the student view, not the lecturer one.
    student = class_role(db, user, session.class_id) != "lecturer"
    messages = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at, ChatMessage.id)
        )
    )
    # Outer joins: every stored citation counts towards revalidation even if its metadata row
    # is missing; such a citation is only dereferenced when the message is shown.
    citation_rows = db.execute(
        select(Citation, Material.id, Material.title, Chunk.page_label)
        .outerjoin(MaterialVersion, MaterialVersion.id == Citation.version_id)
        .outerjoin(Material, Material.id == MaterialVersion.material_id)
        .outerjoin(Chunk, Chunk.id == Citation.chunk_id)
        .where(Citation.message_id.in_([m.id for m in messages]))
        .order_by(Citation.ordinal)
    ).all()
    by_message: dict[UUID, list[tuple[Citation, UUID | None, str | None, str | None]]] = {}
    for citation, material_id, title, page_label in citation_rows:
        by_message.setdefault(citation.message_id, []).append(
            (citation, material_id, title, page_label)
        )
    source_ids = {
        m.id: set(m.source_version_ids or []) | {c.version_id for c, *_ in by_message.get(m.id, [])}
        for m in messages
    }
    union = set().union(*(source_ids[m.id] for m in messages if m.role == "assistant"))
    valid = (
        versions_still_valid(db, user=user, class_id=session.class_id, version_ids=union)
        if student
        else set()
    )
    ratings: dict[UUID, str] = {
        message_id: rating
        for message_id, rating in db.execute(
            select(AnswerFeedback.message_id, AnswerFeedback.rating).where(
                AnswerFeedback.user_id == user.id,
                AnswerFeedback.message_id.in_([m.id for m in messages]),
            )
        ).all()
    }
    response = []
    for message in messages:
        withdrawn = (
            message.role == "assistant"
            and student
            and (message.asker_role != "student" or not source_ids[message.id] <= valid)
        )
        citations = [] if withdrawn else by_message.get(message.id, [])
        response.append(
            MessageResponse(
                id=message.id,
                role=message.role,
                model=message.model if message.role == "assistant" else None,
                mode=message.mode,
                content=None if withdrawn else message.content,
                status="source_withdrawn" if withdrawn else message.status,
                error_code=message.error_code,
                created_at=message.created_at,
                citations=[_citation_view(*row) for row in citations],
                notice=WITHDRAWN if withdrawn else None,
                # Same rule as when answering: an ok answer with no valid citation.
                limitation=LIMITATION
                if message.role == "assistant"
                and not withdrawn
                and message.status == "ok"
                and not citations
                else None,
                my_rating=(
                    "helpful"
                    if ratings.get(message.id) == "helpful"
                    else "wrong"
                    if ratings.get(message.id) == "wrong"
                    else None
                ),
            )
        )
    return response


def open_citation(db: Session, user: User, citation_id: UUID) -> CitationOpenResponse:
    citation = db.get(Citation, citation_id)
    if citation is None:
        raise HTTPException(404)
    message = db.get(ChatMessage, citation.message_id)
    assert message is not None
    session = owned_session(db, user, message.session_id)
    ids = {citation.version_id}
    if (
        class_role(db, user, session.class_id) != "lecturer" and message.asker_role != "student"
    ) or versions_still_valid(db, user=user, class_id=session.class_id, version_ids=ids) != ids:
        raise APIError(410, "source_revoked", "Nguồn học liệu đã được thay thế hoặc thu hồi.")
    chunk = db.get(Chunk, citation.chunk_id)
    version = db.get(MaterialVersion, citation.version_id)
    assert chunk is not None and version is not None
    return CitationOpenResponse(
        version_id=version.id,
        material_id=version.material_id,
        page_index=citation.page_index,
        page_label=chunk.page_label,
        excerpt=citation.excerpt,
        char_start=chunk.char_start,
        char_end=chunk.char_end,
    )
