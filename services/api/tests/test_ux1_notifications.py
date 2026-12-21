"""UX1: class announcements and in-app notifications, with their access rules."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select
from test_materials import CSRF, account, class_id, upload
from test_materials import material_db as material_db

from app.courses.models import Class
from app.ingest import queue
from app.materials.models import Material, MaterialVersion
from app.notifications.models import Notification


@pytest.fixture(autouse=True)
def _no_ingest(monkeypatch):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)


def ready_upload(client, db, title="Bài 1", **fields):
    result = upload(client, db, title=title, **fields)
    assert result.status_code == 201, result.text
    version = db.get(MaterialVersion, UUID(result.json()["version"]["id"]))
    version.status = "ready"
    version.page_count = 3
    db.commit()
    return result.json()


def publish(client, version_id):
    response = client.post(f"/api/material-versions/{version_id}/publish", headers=CSRF)
    assert response.status_code == 200, response.text


def notes(client):
    response = client.get("/api/me/notifications")
    assert response.status_code == 200, response.text
    return response.json()


def test_publishing_material_notifies_students_only_and_target_follows_access(
    db_client, material_db
):
    account(db_client, material_db)
    item = ready_upload(db_client, material_db)
    publish(db_client, item["version"]["id"])
    assert notes(db_client)["items"] == []  # the lecturer who published
    account(db_client, material_db, "sv1")
    body = notes(db_client)
    assert body["unread_count"] == 1
    [note] = body["items"]
    assert note["type"] == "material_published"
    assert note["title"].startswith("Học liệu mới")
    assert note["target"]["version_id"] == item["version"]["id"]
    account(db_client, material_db, "sv3")  # other class
    assert notes(db_client)["items"] == []
    # Revoking hides the destination, not the notice.
    account(db_client, material_db)
    db_client.post(f"/api/material-versions/{item['version']['id']}/revoke", headers=CSRF)
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"][0]["target"] is None


def test_lecturer_only_material_does_not_notify_students(db_client, material_db):
    account(db_client, material_db)
    item = ready_upload(db_client, material_db, visibility="lecturers")
    publish(db_client, item["version"]["id"])
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"] == []


def test_material_made_lecturer_only_after_notice_has_no_target(db_client, material_db):
    account(db_client, material_db)
    item = ready_upload(db_client, material_db)
    publish(db_client, item["version"]["id"])
    material = material_db.get(Material, UUID(item["material"]["id"]))
    material.visibility = "lecturers"
    material_db.commit()
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"][0]["target"] is None


def test_mark_read_touches_only_my_notifications(db_client, material_db):
    account(db_client, material_db)
    publish(db_client, ready_upload(db_client, material_db)["version"]["id"])
    mine = material_db.scalars(select(Notification)).all()
    assert len(mine) == 2  # sv1, sv2
    account(db_client, material_db, "sv1")
    ids = [str(n.id) for n in mine]
    response = db_client.post("/api/me/notifications/read", headers=CSRF, json={"ids": ids})
    assert response.status_code == 204
    material_db.expire_all()
    read = {n.user_id: n.read_at for n in material_db.scalars(select(Notification))}
    assert sum(v is not None for v in read.values()) == 1
    account(db_client, material_db, "sv2")
    assert notes(db_client)["unread_count"] == 1
    db_client.post("/api/me/notifications/read", headers=CSRF, json={"all": True})
    assert notes(db_client)["unread_count"] == 0


def test_announcement_access(db_client, material_db):
    classroom = class_id(material_db)
    url = f"/api/classes/{classroom}/announcements"
    account(db_client, material_db, "sv1")
    assert db_client.post(url, headers=CSRF, json={"title": "x"}).status_code == 403
    account(db_client, material_db)
    created = db_client.post(url, headers=CSRF, json={"title": " Nghỉ học ", "body": "Thứ 5"})
    assert created.status_code == 201, created.text
    assert created.json()["title"] == "Nghỉ học"
    aid = created.json()["id"]
    account(db_client, material_db, "sv1")
    listed = db_client.get(url).json()
    assert [a["title"] for a in listed] == ["Nghỉ học"]
    assert notes(db_client)["items"][0]["type"] == "announcement"
    assert (
        db_client.patch(
            f"/api/announcements/{aid}", headers=CSRF, json={"pinned": True}
        ).status_code
        == 403
    )
    assert db_client.delete(f"/api/announcements/{aid}", headers=CSRF).status_code == 403
    for name in ("sv3", "gv2", "admin"):
        account(db_client, material_db, name)
        assert db_client.get(url).status_code == 404
        assert (
            db_client.patch(
                f"/api/announcements/{aid}", headers=CSRF, json={"pinned": True}
            ).status_code
            == 404
        )
        assert notes(db_client)["items"] == []
    account(db_client, material_db)
    assert db_client.patch(f"/api/announcements/{aid}", headers=CSRF, json={"pinned": True}).json()[
        "pinned"
    ]
    assert db_client.delete(f"/api/announcements/{aid}", headers=CSRF).status_code == 204
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"][0]["target"] is None


def test_closed_class_hides_notifications_from_students(db_client, material_db):
    account(db_client, material_db)
    publish(db_client, ready_upload(db_client, material_db)["version"]["id"])
    classroom = material_db.get(Class, class_id(material_db))
    classroom.status = "closed"
    material_db.commit()
    account(db_client, material_db, "sv1")
    body = notes(db_client)
    assert body["items"] == [] and body["unread_count"] == 0


def test_assignment_publish_grade_and_due_soon(db_client, material_db):
    classroom = class_id(material_db)
    account(db_client, material_db)
    due = (datetime.now(UTC) + timedelta(hours=5)).isoformat()
    created = db_client.post(
        f"/api/classes/{classroom}/assignments",
        headers=CSRF,
        json={"title": "Lab 1", "due_at": due},
    ).json()
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"] == []  # draft: nobody told
    account(db_client, material_db)
    db_client.patch(f"/api/assignments/{created['id']}", headers=CSRF, json={"status": "published"})
    account(db_client, material_db, "sv1")
    body = notes(db_client)
    assert [n["type"] for n in body["items"]] == ["assignment_published"]
    assert [n["title"] for n in body["due_soon"]] == ["Lab 1"]
    submitted = db_client.post(
        f"/api/assignments/{created['id']}/submissions",
        headers=CSRF,
        json={"content": "bài làm", "idempotency_key": "ux1-key-0001"},
    )
    assert submitted.status_code in {200, 201}, submitted.text
    assert notes(db_client)["due_soon"] == []
    version_id = submitted.json()["id"]
    account(db_client, material_db)
    draft = db_client.post(
        f"/api/submission-versions/{version_id}/grades",
        headers=CSRF,
        json={"grade": "9", "comment": "Tốt"},
    )
    assert draft.status_code in {200, 201}, draft.text
    published = db_client.post(
        f"/api/grade-revisions/{draft.json()['revision_id']}/publish",
        headers=CSRF,
        json={"grade": "9", "comment": "Tốt"},
    )
    assert published.status_code == 200, published.text
    account(db_client, material_db, "sv1")
    assert notes(db_client)["items"][0]["type"] == "grade_published"
    account(db_client, material_db, "sv2")
    assert all(n["type"] != "grade_published" for n in notes(db_client)["items"])


def test_notices_of_a_closed_class_do_not_fill_the_page(db_client, material_db):
    from app.notifications.models import Notification as N

    open_class = class_id(material_db)
    closed = class_id(material_db, "KTLT-CLOSED")
    sv1 = material_db.scalars(select(N.user_id)).first()  # none yet
    assert sv1 is None
    from app.auth.models import User

    student = material_db.scalars(select(User).where(User.email == "sv1@dutlearn.local")).one()
    base = datetime.now(UTC)
    material_db.add(
        N(
            user_id=student.id,
            class_id=open_class,
            type="announcement",
            ref_type="announcement",
            ref_id=student.id,
            title="cũ",
            created_at=base - timedelta(days=1),
        )
    )
    for i in range(5):
        material_db.add(
            N(
                user_id=student.id,
                class_id=closed,
                type="announcement",
                ref_type="announcement",
                ref_id=student.id,
                title=f"đóng {i}",
                created_at=base - timedelta(minutes=i),
            )
        )
    material_db.commit()
    account(db_client, material_db, "sv1")
    body = db_client.get("/api/me/notifications?limit=3").json()
    assert [n["title"] for n in body["items"]] == ["cũ"]
    assert body["unread_count"] == 1


def test_blank_title_on_update_is_422(db_client, material_db):
    account(db_client, material_db)
    url = f"/api/classes/{class_id(material_db)}/announcements"
    aid = db_client.post(url, headers=CSRF, json={"title": "A"}).json()["id"]
    response = db_client.patch(f"/api/announcements/{aid}", headers=CSRF, json={"title": "   "})
    assert response.status_code == 422


def test_removed_student_no_longer_sees_old_notices(db_client, material_db):
    from app.courses.models import ClassMember

    account(db_client, material_db)
    publish(db_client, ready_upload(db_client, material_db)["version"]["id"])
    from app.auth.models import User

    student = material_db.scalars(select(User).where(User.email == "sv1@dutlearn.local")).one()
    member = material_db.scalars(
        select(ClassMember).where(
            ClassMember.user_id == student.id, ClassMember.class_id == class_id(material_db)
        )
    ).one()
    material_db.delete(member)
    material_db.commit()
    account(db_client, material_db, "sv1")
    body = notes(db_client)
    assert body["items"] == [] and body["unread_count"] == 0
