"""Schema checks Alembic's comparator misses, and a full migration round trip.

Alembic's `compare_metadata` ignores partial-index predicates, compares CHECK constraints by
name only and (by default) skips server defaults. Here the migrated schema is compared with a
schema built by `Base.metadata.create_all`, using PostgreSQL's own normalized definitions.
"""

import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import Engine

from alembic import command
from app.db import Base

CONSTRAINTS = """
SELECT cl.relname, con.contype, pg_get_constraintdef(con.oid)
FROM pg_constraint con
JOIN pg_class cl ON cl.oid = con.conrelid
JOIN pg_namespace n ON n.oid = cl.relnamespace
WHERE n.nspname = current_schema() AND cl.relname <> 'alembic_version'
"""
INDEXES = """
SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname = current_schema() AND tablename <> 'alembic_version'
"""
DEFAULTS = """
SELECT table_name, column_name, column_default FROM information_schema.columns
WHERE table_schema = current_schema() AND table_name <> 'alembic_version'
"""
TABLES = "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"


def _url() -> str:
    url = os.environ.get("DUT_TEST_DATABASE_URL")
    if not url:
        pytest.fail("Set DUT_TEST_DATABASE_URL to a dedicated PostgreSQL test database")
    return url


@pytest.fixture
def scratch_schema() -> Iterator[tuple[Engine, str]]:
    url = _url()
    schema = "rv14_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        yield engine, schema
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def _alembic(connection: Connection, action: str, target: str) -> None:
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    getattr(command, action)(config, target)


def _snapshot(connection: Connection, schema: str) -> dict[str, set[tuple[str, ...]]]:
    def rows(sql: str) -> set[tuple[str, ...]]:
        return {
            tuple(str(v).replace(f"{schema}.", "") for v in row)
            for row in connection.execute(text(sql))
        }

    return {
        "constraints": rows(CONSTRAINTS),
        "indexes": rows(INDEXES),
        "defaults": rows(DEFAULTS),
    }


def test_migrated_schema_matches_models_in_postgres_terms(
    test_engine: Engine, scratch_schema: tuple[Engine, str]
) -> None:
    engine, schema = scratch_schema
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        expected = _snapshot(connection, schema)
    with test_engine.connect() as connection:
        migrated_schema = connection.scalar(text("SELECT current_schema()"))
        assert migrated_schema is not None
        actual = _snapshot(connection, migrated_schema)
    for key in expected:
        assert actual[key] - expected[key] == set(), f"{key}: only in migrations"
        assert expected[key] - actual[key] == set(), f"{key}: only in models"
    # The one-published-version rule lives in a partial index predicate.
    assert any(
        name == "ux_material_versions_one_published" and "WHERE (status = 'published'" in sql
        for _, name, sql in actual["indexes"]
    )


def test_full_downgrade_and_upgrade_round_trip(scratch_schema: tuple[Engine, str]) -> None:
    engine, _ = scratch_schema
    with engine.begin() as connection:
        _alembic(connection, "upgrade", "head")
        tables = set(connection.scalars(text(TABLES)))
    with engine.begin() as connection:
        _alembic(connection, "downgrade", "base")
        assert set(connection.scalars(text(TABLES))) == {"alembic_version"}
        enums = connection.scalar(
            text(
                "SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
                "WHERE n.nspname = current_schema() AND t.typtype = 'e'"
            )
        )
        assert enums == 0
    with engine.begin() as connection:
        _alembic(connection, "upgrade", "head")
        assert set(connection.scalars(text(TABLES))) == tables
        head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == head
