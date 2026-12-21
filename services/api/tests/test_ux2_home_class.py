"""UX2: per-student reading state in the material list, and the class's lecturer names."""

from uuid import UUID

import pytest
from sqlalchemy import select
from test_materials import CSRF, account, class_id, publish, upload
from test_materials import material_db as material_db

from app.auth.models import User
from app.ingest import queue
from app.materials.models import Material, MaterialVersion
from app.progress.models import LearningEvent, ReadingPosition


@pytest.fixture(autouse=True)
def _no_ingest(monkeypatch):
    monkeypatch.setattr(queue, "enqueue_ingest", lambda _id: None)


def user_id(db, name):
    return db.scalars(select(User.id).where(User.email == f"{name}@dutlearn.local")).one()


def listing(client):
    return client.get(f"/api/classes/{class_id_cache['id']}/materials").json()


class_id_cache: dict[str, UUID] = {}


def test_opened_and_last_page_are_the_callers_own(db_client, material_db):
    class_id_cache["id"] = class_id(material_db)
    account(db_client, material_db)
    result = upload(db_client, material_db)
    publish(material_db, result.json())
    material_id = UUID(result.json()["material"]["id"])
    version_id = UUID(result.json()["version"]["id"])
    sv1 = user_id(material_db, "sv1")
    material_db.add(
        LearningEvent(
            user_id=sv1,
            class_id=class_id_cache["id"],
            type="material_opened",
            ref_type="material",
            ref_id=material_id,
        )
    )
    material_db.add(
        ReadingPosition(user_id=sv1, material_id=material_id, version_id=version_id, page_index=2)
    )
    material_db.commit()
    account(db_client, material_db, "sv1")
    [mine] = listing(db_client)
    assert mine["opened"] is True and mine["last_page"] == 2
    account(db_client, material_db, "sv2")
    [theirs] = listing(db_client)
    assert theirs["opened"] is False and theirs["last_page"] is None


def test_last_page_of_a_replaced_version_is_not_offered(db_client, material_db):
    class_id_cache["id"] = class_id(material_db)
    account(db_client, material_db)
    first = upload(db_client, material_db).json()
    publish(material_db, first)
    sv1 = user_id(material_db, "sv1")
    material_db.add(
        ReadingPosition(
            user_id=sv1,
            material_id=UUID(first["material"]["id"]),
            version_id=UUID(first["version"]["id"]),
            page_index=3,
        )
    )
    material_db.commit()
    second = db_client.post(
        f"/api/materials/{first['material']['id']}/versions",
        headers=CSRF,
        files={"file": ("v2.pdf", b"%PDF-1.4 v2")},
    )
    assert second.status_code == 201, second.text
    old = material_db.get(MaterialVersion, UUID(first["version"]["id"]))
    old.status = "superseded"
    new = material_db.get(MaterialVersion, UUID(second.json()["version"]["id"]))
    new.status = "published"
    material_db.get(Material, UUID(first["material"]["id"])).active_version_id = new.id
    material_db.commit()
    account(db_client, material_db, "sv1")
    assert listing(db_client)[0]["last_page"] is None


def test_class_detail_lists_lecturer_names_only(db_client, material_db):
    classroom = class_id(material_db)
    account(db_client, material_db, "sv1")
    body = db_client.get(f"/api/classes/{classroom}").json()
    assert body["lecturers"] == ["Giảng viên 1"]
    assert "gv1@dutlearn.local" not in str(body)
    account(db_client, material_db, "sv3")
    assert db_client.get(f"/api/classes/{classroom}").status_code == 404


def test_hidden_material_reading_state_does_not_appear(db_client, material_db):
    classroom = class_id(material_db)
    account(db_client, material_db)
    hidden = upload(db_client, material_db, visibility="lecturers")
    publish(material_db, hidden.json())
    material_id = UUID(hidden.json()["material"]["id"])
    version_id = UUID(hidden.json()["version"]["id"])
    sv1 = user_id(material_db, "sv1")
    material_db.add(
        LearningEvent(
            user_id=sv1,
            class_id=classroom,
            type="material_opened",
            ref_type="material",
            ref_id=material_id,
        )
    )
    material_db.add(
        ReadingPosition(user_id=sv1, material_id=material_id, version_id=version_id, page_index=1)
    )
    material_db.commit()
    account(db_client, material_db, "sv1")
    response = db_client.get(f"/api/classes/{classroom}/materials")
    assert response.json() == [] and str(material_id) not in response.text
    # The lecturer view carries no per-student reading state.
    account(db_client, material_db)
    [row] = db_client.get(f"/api/classes/{classroom}/materials").json()
    assert "opened" not in row and "last_page" not in row


def test_inactive_lecturer_is_not_listed(db_client, material_db):
    classroom = class_id(material_db)
    gv1 = material_db.scalars(select(User).where(User.email == "gv1@dutlearn.local")).one()
    gv1.is_active = False
    material_db.commit()
    account(db_client, material_db, "sv1")
    assert db_client.get(f"/api/classes/{classroom}").json()["lecturers"] == []
    account(db_client, material_db, "admin")
    assert db_client.get(f"/api/classes/{classroom}").status_code == 404
