"""Exercise history/citation policy without a database or model runtime."""

from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.auth.models import User
from app.errors import APIError
from app.tutor import service
from app.tutor.models import ChatMessage, ChatSession, Citation


@pytest.mark.parametrize("viewer", ["student", "lecturer"])
@pytest.mark.parametrize("asker", ["student", "lecturer"])
@pytest.mark.parametrize("has_citation", [False, True])
def test_asker_role_history_policy(monkeypatch, viewer, asker, has_citation):
    db = Mock(spec=Session)
    user = User(id=uuid4())
    session = ChatSession(id=uuid4(), user_id=user.id, class_id=uuid4())
    message = ChatMessage(
        id=uuid4(),
        session_id=session.id,
        role="assistant",
        asker_role=asker,
        mode="answer",
        model="fake",
        content="Private answer",
        status="ok",
        created_at=datetime.now(UTC),
    )
    citation = Citation(id=uuid4(), message_id=message.id, version_id=uuid4())
    db.scalars.side_effect = [[message], [citation] if has_citation else []]
    monkeypatch.setattr(service, "owned_session", lambda *args: session)
    monkeypatch.setattr(service, "class_role", lambda *args: viewer)
    monkeypatch.setattr(service, "versions_still_valid", lambda *args, **kw: kw["version_ids"])
    rendered = Mock()
    monkeypatch.setattr(service, "citation_response", rendered)
    # Use the real response constructor when a visible citation is included.
    rendered.return_value = service.CitationResponse(
        id=citation.id,
        ordinal=1,
        material_id=uuid4(),
        material_title="Visible",
        version_id=citation.version_id,
        page_index=0,
        page_label=None,
        excerpt="Visible",
    )
    response = service.list_messages(db, user, session.id)[0]
    if viewer == "student" and asker == "lecturer":
        assert response.content is None and response.status == "source_withdrawn"
        assert response.citations == [] and response.notice
        rendered.assert_not_called()
    else:
        assert response.content == "Private answer" and response.status == "ok"
        assert len(response.citations) == int(has_citation)
    assert message.content == "Private answer"


def test_student_cannot_open_lecturer_message_citation(monkeypatch):
    db = Mock(spec=Session)
    user = User(id=uuid4())
    session = ChatSession(id=uuid4(), user_id=user.id, class_id=uuid4())
    citation = Citation(id=uuid4(), message_id=uuid4(), version_id=uuid4())
    message = ChatMessage(session_id=session.id, asker_role="lecturer", role="assistant")
    db.get.side_effect = [citation, message]
    monkeypatch.setattr(service, "owned_session", lambda *args: session)
    monkeypatch.setattr(service, "class_role", lambda *args: "student")
    with pytest.raises(APIError) as error:
        service.open_citation(db, user, citation.id)
    assert error.value.status_code == 410 and error.value.code == "source_revoked"


@pytest.mark.parametrize("has_citation", [False, True])
def test_uncited_prompt_version_is_revalidated_without_db(monkeypatch, has_citation):
    db = Mock(spec=Session)
    user = User(id=uuid4())
    session = ChatSession(id=uuid4(), user_id=user.id, class_id=uuid4())
    cited, uncited = uuid4(), uuid4()
    message = ChatMessage(
        id=uuid4(),
        session_id=session.id,
        role="assistant",
        asker_role="student",
        mode="answer",
        model="fake",
        content="Original",
        status="ok",
        created_at=datetime.now(UTC),
        source_version_ids=[uncited],
    )
    citation = Citation(id=uuid4(), message_id=message.id, version_id=cited)
    db.scalars.side_effect = [[message], [citation] if has_citation else []]
    monkeypatch.setattr(service, "owned_session", lambda *args: session)
    monkeypatch.setattr(service, "class_role", lambda *args: "student")
    valid = Mock(return_value={cited} if has_citation else set())
    monkeypatch.setattr(service, "versions_still_valid", valid)
    response = service.list_messages(db, user, session.id)[0]
    assert valid.call_args.kwargs["version_ids"] == (
        {cited, uncited} if has_citation else {uncited}
    )
    assert response.status == "source_withdrawn" and response.content is None
    assert response.citations == [] and message.content == "Original"
