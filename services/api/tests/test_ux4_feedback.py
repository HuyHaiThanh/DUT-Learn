"""UX4: the asker rates their own tutor answers; lecturers see counts only."""

import pytest
from sqlalchemy import select
from test_materials import CSRF, account, class_id
from test_materials import material_db as material_db

from app.auth.models import User
from app.courses.models import Class
from app.tutor.models import ChatMessage, ChatSession

QUESTION = "Câu hỏi riêng tư của sinh viên về con trỏ"


def user_id(db, name):
    return db.scalars(select(User.id).where(User.email == f"{name}@dutlearn.local")).one()


def exchange(db, name="sv1", code="KTLT-01", status="ok", asker_role="student"):
    session = ChatSession(user_id=user_id(db, name), class_id=class_id(db, code))
    db.add(session)
    db.flush()
    common = {
        "session_id": session.id,
        "asker_role": asker_role,
        "mode": "answer",
        "retriever": "test",
        "model": "test",
        "prompt_version": "test",
        "latency_ms": 1,
        "request_id": "r",
    }
    db.add(ChatMessage(role="user", content=QUESTION, status="ok", **common))
    answer = ChatMessage(role="assistant", content="Câu trả lời bí mật", status=status, **common)
    db.add(answer)
    db.commit()
    return session, answer


def rate(client, message_id, **body):
    return client.put(f"/api/tutor/messages/{message_id}/feedback", headers=CSRF, json=body)


def test_only_the_asker_rates_an_answer(db_client, material_db):
    session, answer = exchange(material_db)
    for name in ("sv2", "gv1", "admin", "sv3"):
        account(db_client, material_db, name)
        assert rate(db_client, answer.id, rating="helpful").status_code == 404
        response = db_client.delete(f"/api/tutor/messages/{answer.id}/feedback", headers=CSRF)
        assert response.status_code == 404
    account(db_client, material_db, "sv1")
    question = material_db.scalars(
        select(ChatMessage).where(ChatMessage.session_id == session.id, ChatMessage.role == "user")
    ).one()
    assert rate(db_client, question.id, rating="helpful").status_code == 404
    assert rate(db_client, answer.id, rating="wrong", reason="not_in_source").json() == {
        "rating": "wrong",
        "reason": "not_in_source",
    }
    # Changing to helpful drops the reason; history shows my rating.
    assert rate(db_client, answer.id, rating="helpful", reason="unclear").json()["reason"] is None
    history = db_client.get(f"/api/tutor/sessions/{session.id}/messages").json()
    assert {m["role"]: m["my_rating"] for m in history} == {"user": None, "assistant": "helpful"}
    assert (
        db_client.delete(f"/api/tutor/messages/{answer.id}/feedback", headers=CSRF).status_code
        == 204
    )
    assert (
        db_client.get(f"/api/tutor/sessions/{session.id}/messages").json()[1]["my_rating"] is None
    )
    assert rate(db_client, answer.id, rating="maybe").status_code == 422


def enrol(db, name, code="KTLT-01"):
    from app.courses.models import ClassMember

    db.add(ClassMember(class_id=class_id(db, code), user_id=user_id(db, name), role="student"))
    db.commit()


def test_closed_class_or_removal_blocks_feedback(db_client, material_db):
    from app.courses.models import ClassMember

    # KTLT-CLOSED is seeded closed: open it first.
    material_db.get(Class, class_id(material_db, "KTLT-CLOSED")).status = "open"
    material_db.commit()
    _, answer = exchange(material_db, code="KTLT-CLOSED")
    _, open_answer = exchange(material_db, "sv2")
    account(db_client, material_db, "sv1")
    # The same student can rate while the class is open...
    assert rate(db_client, answer.id, rating="helpful").status_code == 200
    material_db.get(Class, class_id(material_db, "KTLT-CLOSED")).status = "closed"
    material_db.commit()
    # ...and no longer once it is closed.
    assert rate(db_client, answer.id, rating="wrong").status_code == 404
    account(db_client, material_db, "sv2")
    assert rate(db_client, open_answer.id, rating="helpful").status_code == 200
    member = material_db.scalars(
        select(ClassMember).where(
            ClassMember.user_id == user_id(material_db, "sv2"),
            ClassMember.class_id == class_id(material_db),
        )
    ).one()
    material_db.delete(member)
    material_db.commit()
    assert rate(db_client, open_answer.id, rating="wrong").status_code == 404


def test_error_answers_are_not_rated(db_client, material_db):
    _, failed = exchange(material_db, status="error")
    account(db_client, material_db, "sv1")
    assert rate(db_client, failed.id, rating="wrong").status_code == 409


@pytest.mark.parametrize("name,status", [("sv1", 403), ("gv2", 404), ("admin", 404), (None, 401)])
def test_class_stats_are_lecturer_only(db_client, material_db, name, status):
    account(db_client, material_db, "gv1")
    url = f"/api/classes/{class_id(material_db)}/tutor-feedback"
    assert db_client.get(url).status_code == 200
    account(db_client, material_db, name)
    assert db_client.get(url).status_code == status


def test_class_stats_hold_counts_only(db_client, material_db):
    _, answer = exchange(material_db)
    _, second = exchange(material_db, "sv2", status="insufficient_evidence")
    _, other_class = exchange(material_db, "sv3", code="KTLT-02")
    _, own_try = exchange(material_db, "gv1", asker_role="lecturer")
    account(db_client, material_db, "sv1")
    rate(db_client, answer.id, rating="wrong", reason="incorrect", note="Ghi chú riêng")
    account(db_client, material_db, "sv3")
    assert rate(db_client, other_class.id, rating="wrong").status_code == 200
    account(db_client, material_db, "gv1")
    assert rate(db_client, own_try.id, rating="wrong").status_code == 200
    url = f"/api/classes/{class_id(material_db)}/tutor-feedback"
    body = db_client.get(url).json()
    assert body["questions"] == 2 and body["insufficient"] == 1
    assert body["insufficient_rate"] == 0.5
    # One student rated: the ratings are withheld.
    assert body["ratings_shown"] is False and body["helpful"] is None
    assert body["wrong_by_reason"] == {} and body["weeks"][0]["wrong"] is None
    # Three students rated: counts appear, only for this class's student questions.
    account(db_client, material_db, "sv2")
    rate(db_client, second.id, rating="helpful")
    enrol(material_db, "sv4")
    _, third = exchange(material_db, "sv4")
    account(db_client, material_db, "sv4")
    rate(db_client, third.id, rating="wrong")
    account(db_client, material_db, "gv1")
    response = db_client.get(url)
    body = response.json()
    assert body["ratings_shown"] is True
    assert (body["helpful"], body["wrong"]) == (1, 2)
    assert body["wrong_by_reason"] == {"incorrect": 1, "unspecified": 1}
    for secret in (
        QUESTION,
        "Câu trả lời bí mật",
        "Ghi chú riêng",
        str(user_id(material_db, "sv1")),
    ):
        assert secret not in response.text


def test_note_from_an_answer_must_be_my_own(db_client, material_db, monkeypatch):
    from test_ux3_search_notes import note, published

    from app.ingest import queue

    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)
    _, version = published(db_client, material_db, "Đệ quy")
    _, mine = exchange(material_db, "sv1")
    _, theirs = exchange(material_db, "sv2")
    _, elsewhere = exchange(material_db, "sv1", code="KTLT-CLOSED")
    account(db_client, material_db, "sv1")
    for message in (theirs, elsewhere):
        assert (
            note(db_client, version.id, body="x", source_message_id=str(message.id)).status_code
            == 404
        )
    created = note(db_client, version.id, body="Lưu câu trả lời", source_message_id=str(mine.id))
    assert created.status_code == 201
