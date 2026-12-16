"""Compare migrated PostgreSQL with ORM metadata, including CHECK names."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, inspect

from app.db import Base


def test_migrated_metadata_parity(test_engine):
    # test_engine upgrades an isolated schema to head before yielding.
    with test_engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []
        inspector = inspect(connection)
        for table in Base.metadata.sorted_tables:
            actual = {item["name"] for item in inspector.get_check_constraints(table.name)}
            expected = {
                item.name for item in table.constraints if isinstance(item, CheckConstraint)
            }
            assert actual == expected, table.name
