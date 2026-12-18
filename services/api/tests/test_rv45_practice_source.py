"""RV45: after answering an AI-drafted question, a student gets its source passage,
but only while the reader would let them open that version (I2/I3)."""

from uuid import UUID, uuid4

import pytest
from test_practice import CSRF, attempt, create, login
from test_practice import practice_data as practice_data
from test_practice_generate import generation as generation
from test_practice_generate import post

from app.materials.models import MaterialVersion
from app.practice.models import PracticeQuestion


def published_ai_question(world):
    client, data, *_ = world
    created = post(world, count=1).json()["created"][0]
    path = f"/api/practice/{created['id']}"
    assert client.post(path + "/approve", headers=CSRF).status_code == 200
    assert client.post(path + "/publish", headers=CSRF).status_code == 200
    return created


def test_student_gets_the_source_passage_after_answering(generation):
    client, data, material, version, chunks, _ = generation
    question = published_ai_question(generation)
    login(client, data, "student")
    key = str(uuid4())
    response = attempt(client, question, "0", key)
    assert response.status_code == 200, response.text
    source = response.json()["source"]
    saved = data[0].get(PracticeQuestion, UUID(question["id"]))
    chunk = next(c for c in chunks if c.id == saved.source_chunk_id)
    assert source == {
        "version_id": str(version.id),
        "material_title": material.title,
        "page_index": chunk.page_index,
        "page_label": chunk.page_label,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
    }
    # The replay of the same attempt and the attempt history carry it too.
    assert attempt(client, question, "0", key).json()["source"] == source
    history = client.get(f"/api/practice/{question['id']}/attempts/me").json()
    assert [h["source"] for h in history] == [source]


@pytest.mark.parametrize("loss", ["revoked", "superseded", "lecturers_only"])
def test_no_source_once_the_student_cannot_open_that_version(generation, loss):
    client, data, material, version, _, _ = generation
    question = published_ai_question(generation)
    db = data[0]
    if loss == "revoked":
        version.status = "revoked"
        material.active_version_id = None
    elif loss == "superseded":
        newer = MaterialVersion(
            material_id=material.id,
            version_no=2,
            status="published",
            storage_key="synthetic-2.txt",
            checksum_sha256="1" * 64,
            created_by=data[3]["lecturer"],
        )
        version.status = "superseded"
        db.add(newer)
        db.flush()
        material.active_version_id = newer.id
    else:
        material.visibility = "lecturers"
    db.commit()
    login(client, data, "student")
    response = attempt(client, question, "0")
    assert response.status_code == 200, response.text
    assert response.json()["source"] is None
    history = client.get(f"/api/practice/{question['id']}/attempts/me").json()
    assert [h["source"] for h in history] == [None]


def test_lecturer_written_question_has_no_source(db_client, practice_data):
    question = create(db_client, practice_data, publish=True)
    login(db_client, practice_data, "student")
    response = attempt(db_client, question)
    assert response.status_code == 200 and response.json()["source"] is None
