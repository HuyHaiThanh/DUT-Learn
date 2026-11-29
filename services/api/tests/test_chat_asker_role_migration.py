"""Backfill real pre-0007 messages in an isolated PostgreSQL schema."""

from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command


def test_asker_role_backfill_roundtrip(test_engine):
    schema = "asker_role_" + uuid4().hex
    with test_engine.begin() as connection:
        original = connection.scalar(text("SHOW search_path"))
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "0006_assignments_practice_events")
        course_id = connection.scalar(
            text("INSERT INTO courses (code, name) VALUES ('C', 'Course') RETURNING id")
        )
        class_ids = [
            connection.scalar(
                text(
                    "INSERT INTO classes (course_id, code, term) "
                    "VALUES (:course, :code, '1') RETURNING id"
                ),
                {"course": course_id, "code": str(i)},
            )
            for i in range(2)
        ]
        user_id = connection.scalar(
            text(
                "INSERT INTO users (email, full_name, password_hash) "
                "VALUES ('migration@example.test', 'Synthetic', 'unused') RETURNING id"
            )
        )
        # The same user has different roles per class: backfill must join on both
        # user_id and class_id. A third user is no longer a member anywhere.
        for cid, role in zip(class_ids, ["student", "lecturer"], strict=True):
            connection.execute(
                text(
                    "INSERT INTO class_members (class_id, user_id, role) VALUES (:cid, :uid, :role)"
                ),
                {"cid": cid, "uid": user_id, "role": role},
            )
        removed_id = connection.scalar(
            text(
                "INSERT INTO users (email, full_name, password_hash) "
                "VALUES ('removed@example.test', 'Removed', 'unused') RETURNING id"
            )
        )
        expected = {}
        for cid, uid, asker in [
            (class_ids[0], user_id, "student"),
            (class_ids[1], user_id, "lecturer"),
            (class_ids[0], removed_id, "lecturer"),
        ]:
            sid = connection.scalar(
                text(
                    "INSERT INTO chat_sessions (class_id, user_id) VALUES (:cid, :uid) RETURNING id"
                ),
                {"cid": cid, "uid": uid},
            )
            for role in ["user", "assistant"]:
                mid = connection.scalar(
                    text(
                        "INSERT INTO chat_messages "
                        "(session_id, role, mode, content, status, retriever, model, "
                        "prompt_version, "
                        "latency_ms, request_id) VALUES "
                        "(:sid, :role, 'answer', 'Original', 'ok', 'dense', "
                        "'fake', 'v1', 0, 'req') "
                        "RETURNING id"
                    ),
                    {"sid": sid, "role": role},
                )
                expected[mid] = asker
        for cycle in range(2):
            command.upgrade(config, "head")
            rows = connection.execute(
                text("SELECT id, asker_role, content FROM chat_messages")
            ).all()
            assert {row.id: row.asker_role for row in rows} == expected
            assert all(row.content == "Original" for row in rows)
            column = next(
                c
                for c in inspect(connection).get_columns("chat_messages", schema=schema)
                if c["name"] == "asker_role"
            )
            assert column["nullable"] is False
            for invalid in [None, "admin"]:
                with pytest.raises(IntegrityError), connection.begin_nested():
                    connection.execute(
                        text("UPDATE chat_messages SET asker_role = :role"), {"role": invalid}
                    )
            if cycle == 0:
                command.downgrade(config, "0006_assignments_practice_events")
                assert "asker_role" not in {
                    c["name"]
                    for c in inspect(connection).get_columns("chat_messages", schema=schema)
                }
                assert connection.scalar(text("SELECT count(*) FROM chat_messages")) == 6
        connection.execute(text(f"SET LOCAL search_path TO {original}"))
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
