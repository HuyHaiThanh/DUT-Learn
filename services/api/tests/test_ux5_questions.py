"""UX5: questions to the lecturer and class Q&A."""

import pytest
from sqlalchemy import select
from test_materials import CSRF, account, class_id
from test_materials import material_db as material_db
from test_ux3_search_notes import published
from test_ux4_feedback import exchange, user_id

from app.courses.models import Class
from app.ingest import queue
from app.notifications.models import Notification


@pytest.fixture(autouse=True)
def _no_ingest(monkeypatch):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)


def ask(client, db, code="KTLT-01", **body):
    payload = {"title": "Vì sao con trỏ null?", "body": "Em chưa hiểu.", **body}
    return client.post(f"/api/classes/{class_id(db, code)}/questions", headers=CSRF, json=payload)


def listing(client, db, **params):
    return client.get(f"/api/classes/{class_id(db)}/questions", params=params)


def test_private_question_is_for_author_and_lecturer(db_client, material_db):
    account(db_client, material_db, "sv1")
    created = ask(db_client, material_db)
    assert created.status_code == 201, created.text
    qid = created.json()["id"]
    assert created.json()["visibility"] == "private"
    for name, status in (("sv2", 404), ("admin", 404), ("gv2", 404), ("sv3", 404)):
        account(db_client, material_db, name)
        assert db_client.get(f"/api/questions/{qid}").status_code == status
    account(db_client, material_db, "sv2")
    assert listing(db_client, material_db).json() == []
    account(db_client, material_db, "gv1")
    assert [q["id"] for q in listing(db_client, material_db).json()] == [qid]
    assert db_client.get(f"/api/questions/{qid}").json()["author_name"] == "Sinh viên 1"
    # The lecturer was notified; the notice target re-checks visibility.
    notices = db_client.get("/api/me/notifications").json()["items"]
    assert any(n["type"] == "question_new" and n["target"]["id"] == qid for n in notices)


def test_anonymous_class_question(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class", anonymous=True).json()["id"]
    account(db_client, material_db, "sv2")
    seen = db_client.get(f"/api/questions/{qid}")
    assert seen.status_code == 200
    assert seen.json()["author_name"] == "Một sinh viên" and "Sinh viên 1" not in seen.text
    account(db_client, material_db, "gv1")
    assert db_client.get(f"/api/questions/{qid}").json()["author_name"] == "Sinh viên 1"


def test_only_lecturer_and_author_reply(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class").json()["id"]
    account(db_client, material_db, "sv2")
    reply = {"body": "Mình nghĩ là…"}
    response = db_client.post(f"/api/questions/{qid}/replies", headers=CSRF, json=reply)
    assert response.status_code == 403
    account(db_client, material_db, "gv1")
    answered = db_client.post(
        f"/api/questions/{qid}/replies", headers=CSRF, json={"body": "Vì chưa cấp phát."}
    ).json()
    assert answered["status"] == "answered" and answered["replies"][0]["by_lecturer"] is True
    rid = answered["replies"][0]["id"]
    assert db_client.post(f"/api/replies/{rid}/endorse", headers=CSRF).json()["replies"][0][
        "is_endorsed"
    ]
    account(db_client, material_db, "sv1")
    assert db_client.post(f"/api/replies/{rid}/endorse", headers=CSRF).status_code == 403
    notices = db_client.get("/api/me/notifications").json()["items"]
    assert any(n["type"] == "question_answered" for n in notices)
    follow = db_client.post(
        f"/api/questions/{qid}/replies", headers=CSRF, json={"body": "Em hỏi thêm"}
    ).json()
    assert follow["status"] == "open" and follow["replies"][1]["by_lecturer"] is False
    # Editing is closed once someone replied.
    response = db_client.patch(f"/api/questions/{qid}", headers=CSRF, json={"title": "Mới"})
    assert response.status_code == 409


def test_hidden_question_and_moderation(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class").json()["id"]
    response = db_client.patch(f"/api/questions/{qid}", headers=CSRF, json={"hidden": True})
    assert response.status_code == 403
    account(db_client, material_db, "gv1")
    changed = db_client.patch(
        f"/api/questions/{qid}", headers=CSRF, json={"hidden": True, "pinned": True}
    ).json()
    assert changed["hidden"] and changed["pinned"]
    response = db_client.patch(f"/api/questions/{qid}", headers=CSRF, json={"title": "Sửa"})
    assert response.status_code == 403
    account(db_client, material_db, "sv2")
    assert db_client.get(f"/api/questions/{qid}").status_code == 404
    assert listing(db_client, material_db).json() == []
    account(db_client, material_db, "sv1")
    assert db_client.get(f"/api/questions/{qid}").status_code == 200


def test_votes_on_class_questions_only(db_client, material_db):
    account(db_client, material_db, "sv1")
    shared = ask(db_client, material_db, visibility="class").json()["id"]
    private = ask(db_client, material_db).json()["id"]
    account(db_client, material_db, "sv2")
    assert db_client.post(f"/api/questions/{shared}/vote", headers=CSRF).status_code == 204
    assert db_client.post(f"/api/questions/{shared}/vote", headers=CSRF).status_code == 204
    item = db_client.get(f"/api/questions/{shared}").json()
    assert item["votes"] == 1 and item["voted"] is True
    assert db_client.post(f"/api/questions/{private}/vote", headers=CSRF).status_code == 404
    assert db_client.delete(f"/api/questions/{shared}/vote", headers=CSRF).status_code == 204
    assert db_client.get(f"/api/questions/{shared}").json()["votes"] == 0


def test_attachments_must_be_readable_and_mine(db_client, material_db):
    _, hidden = published(db_client, material_db, "Chỉ GV", visibility="lecturers")
    _, version = published(db_client, material_db, "Đệ quy")
    _, theirs = exchange(material_db, "sv2")
    _, mine = exchange(material_db, "sv1")
    account(db_client, material_db, "sv1")
    assert ask(db_client, material_db, version_id=str(hidden.id)).status_code == 404
    assert ask(db_client, material_db, tutor_message_id=str(theirs.id)).status_code == 404
    created = ask(
        db_client,
        material_db,
        visibility="class",
        version_id=str(version.id),
        page_index=0,
        quote="Đoạn khó",
        tutor_message_id=str(mine.id),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["quote"] == "Đoạn khó" and body["tutor_snapshot"]["content"] == "Câu trả lời bí mật"
    # Revoking the source hides the quote for everyone without access, the author included.
    version.status = "revoked"
    material_db.commit()
    account(db_client, material_db, "sv2")
    seen = db_client.get(f"/api/questions/{body['id']}").json()
    assert seen["quote"] is None and seen["source_available"] is False
    assert seen["material_title"] is None


def test_lecturer_cannot_ask_and_closed_class_blocks(db_client, material_db):
    account(db_client, material_db, "gv1")
    assert ask(db_client, material_db).status_code == 403
    material_db.get(Class, class_id(material_db, "KTLT-CLOSED")).status = "open"
    material_db.commit()
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, "KTLT-CLOSED").json()["id"]
    material_db.get(Class, class_id(material_db, "KTLT-CLOSED")).status = "closed"
    material_db.commit()
    assert ask(db_client, material_db, "KTLT-CLOSED").status_code == 404
    assert db_client.get(f"/api/questions/{qid}").status_code == 404


def test_notice_target_follows_visibility(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class").json()["id"]
    material_db.add(
        Notification(
            user_id=user_id(material_db, "sv2"),
            class_id=class_id(material_db),
            type="question_answered",
            ref_type="question",
            ref_id=qid,
            title="x",
        )
    )
    material_db.commit()
    account(db_client, material_db, "gv1")
    db_client.patch(f"/api/questions/{qid}", headers=CSRF, json={"hidden": True})
    account(db_client, material_db, "sv2")
    [item] = [
        n for n in db_client.get("/api/me/notifications").json()["items"] if n["title"] == "x"
    ]
    assert item["target"] is None


def cited_answer(db, version, name="sv1", code="KTLT-01"):
    """An assistant answer of `name` that cites `version` (unlike UX4's bare exchange)."""
    from app.materials.models import Chunk
    from app.tutor.models import Citation

    _, answer = exchange(db, name, code)
    chunk = db.scalars(select(Chunk).where(Chunk.version_id == version.id)).first()
    answer.source_version_ids = [version.id]
    db.add(
        Citation(
            message_id=answer.id,
            chunk_id=chunk.id,
            version_id=version.id,
            page_index=0,
            excerpt="trích",
            ordinal=1,
        )
    )
    db.commit()
    return answer


def test_snapshot_is_withdrawn_when_its_source_is_not_readable(db_client, material_db):
    material, version = published(db_client, material_db, "Đệ quy")
    answer = cited_answer(material_db, version)
    account(db_client, material_db, "sv1")
    created = ask(db_client, material_db, visibility="class", tutor_message_id=str(answer.id))
    assert created.status_code == 201, created.text
    snapshot = created.json()["tutor_snapshot"]
    assert snapshot["content"] == "Câu trả lời bí mật"
    assert snapshot["sources"][0]["version_id"] == str(version.id)
    qid = created.json()["id"]
    material.visibility = "lecturers"
    material_db.commit()
    for name in ("sv2", "sv1"):
        account(db_client, material_db, name)
        seen = db_client.get(f"/api/questions/{qid}")
        assert seen.status_code == 200
        body = seen.json()["tutor_snapshot"]
        assert body["content"] is None
        assert body["sources"] == [
            {
                "version_id": None,
                "material_title": None,
                "page_index": None,
                "page_label": None,
                "available": False,
            }
        ]
        assert str(version.id) not in seen.text and "Câu trả lời bí mật" not in seen.text
    # The lecturer still reads the source, so it sees the answer.
    account(db_client, material_db, "gv1")
    lecturer_view = db_client.get(f"/api/questions/{qid}").json()["tutor_snapshot"]
    assert lecturer_view["content"] == "Câu trả lời bí mật"
    # Attaching an answer built on a source I can no longer read is refused.
    account(db_client, material_db, "sv1")
    late = ask(db_client, material_db, tutor_message_id=str(answer.id))
    assert late.status_code == 409


def test_only_my_answers_in_this_class_can_be_attached(db_client, material_db):
    from app.tutor.models import ChatMessage

    _, elsewhere = exchange(material_db, "sv1", "KTLT-CLOSED")
    _, failed = exchange(material_db, "sv1", status="error")
    _, mine = exchange(material_db, "sv1")
    own_question = material_db.scalars(
        select(ChatMessage).where(
            ChatMessage.session_id == mine.session_id, ChatMessage.role == "user"
        )
    ).one()
    account(db_client, material_db, "sv1")
    for message in (elsewhere, failed, own_question):
        assert ask(db_client, material_db, tutor_message_id=str(message.id)).status_code == 404


def test_attached_material_must_be_this_class_and_page_in_range(db_client, material_db):
    _, version = published(db_client, material_db, "Đệ quy")
    account(db_client, material_db, "sv3")
    other = ask(db_client, material_db, "KTLT-02", version_id=str(version.id), page_index=0)
    assert other.status_code == 404
    account(db_client, material_db, "sv1")
    assert ask(db_client, material_db, version_id=str(version.id), page_index=99).status_code == 422


def test_anonymous_author_stays_hidden_in_replies(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class", anonymous=True).json()["id"]
    db_client.post(f"/api/questions/{qid}/replies", headers=CSRF, json={"body": "Em hỏi thêm"})
    account(db_client, material_db, "sv2")
    seen = db_client.get(f"/api/questions/{qid}")
    assert seen.json()["replies"][0]["author_name"] == "Một sinh viên"
    assert "Sinh viên 1" not in seen.text


def test_vote_rules(db_client, material_db):
    account(db_client, material_db, "sv1")
    private = ask(db_client, material_db).json()["id"]
    hidden = ask(db_client, material_db, visibility="class").json()["id"]
    assert db_client.post(f"/api/questions/{private}/vote", headers=CSRF).status_code == 409
    account(db_client, material_db, "gv1")
    assert db_client.post(f"/api/questions/{hidden}/vote", headers=CSRF).status_code == 403
    assert db_client.post(f"/api/questions/{private}/vote", headers=CSRF).status_code == 403
    db_client.patch(f"/api/questions/{hidden}", headers=CSRF, json={"hidden": True})
    account(db_client, material_db, "sv2")
    assert db_client.post(f"/api/questions/{hidden}/vote", headers=CSRF).status_code == 404
    assert db_client.delete(f"/api/questions/{hidden}/vote", headers=CSRF).status_code == 404


def test_removed_student_and_admin_see_nothing(db_client, material_db):
    from app.courses.models import ClassMember

    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db, visibility="class").json()["id"]
    account(db_client, material_db, "admin")
    assert listing(db_client, material_db).status_code == 404
    member = material_db.scalars(
        select(ClassMember).where(
            ClassMember.user_id == user_id(material_db, "sv1"),
            ClassMember.class_id == class_id(material_db),
        )
    ).one()
    material_db.delete(member)
    material_db.commit()
    account(db_client, material_db, "sv1")
    assert db_client.get(f"/api/questions/{qid}").status_code == 404
    assert listing(db_client, material_db).status_code == 404
    assert ask(db_client, material_db).status_code == 404
    reply = {"body": "Em hỏi thêm"}
    assert (
        db_client.post(f"/api/questions/{qid}/replies", headers=CSRF, json=reply).status_code == 404
    )
    assert db_client.post(f"/api/questions/{qid}/vote", headers=CSRF).status_code == 404


def test_material_filter_ignores_unreadable_materials(db_client, material_db):
    material, version = published(db_client, material_db, "Đệ quy")
    account(db_client, material_db, "sv1")
    ask(db_client, material_db, visibility="class", version_id=str(version.id), page_index=0)
    account(db_client, material_db, "sv2")
    assert len(listing(db_client, material_db, material_id=str(material.id)).json()) == 1
    material.visibility = "lecturers"
    material_db.commit()
    assert listing(db_client, material_db, material_id=str(material.id)).json() == []
    account(db_client, material_db, "gv1")
    assert len(listing(db_client, material_db, material_id=str(material.id)).json()) == 1


def test_notice_for_someone_elses_private_question_has_no_target(db_client, material_db):
    account(db_client, material_db, "sv1")
    qid = ask(db_client, material_db).json()["id"]
    material_db.add(
        Notification(
            user_id=user_id(material_db, "sv2"),
            class_id=class_id(material_db),
            type="question_answered",
            ref_type="question",
            ref_id=qid,
            title="riêng",
        )
    )
    material_db.commit()
    account(db_client, material_db, "sv2")
    items = db_client.get("/api/me/notifications").json()["items"]
    [item] = [n for n in items if n["title"] == "riêng"]
    assert item["target"] is None
