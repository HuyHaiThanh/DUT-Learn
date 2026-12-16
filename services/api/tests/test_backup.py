import json
import os
import shutil
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from alembic import command
from app.ops import backup as ops

URL = "postgresql+psycopg://dut:secret-password@127.0.0.1:5433/dutlearn"


@pytest.fixture
def mocked_backup(tmp_path: Path):
    data = tmp_path / "data" / "materials"
    data.mkdir(parents=True)
    (data / "tiếng Việt.txt").write_text("Học liệu", encoding="utf-8")
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.side_effect = ["snapshot", "0001"]
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        if "pg_dump" in argv:
            kwargs["stdout"].write(b"PGDMP-test")
        return subprocess.CompletedProcess(argv, 0, b"a" * 40, b"")

    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops, "counts", return_value=dict.fromkeys(ops.TABLES, 0)),
        patch.object(ops.subprocess, "run", side_effect=fake_run),
    ):
        path = ops.create(tmp_path / "backups", URL, data.parent)
        yield path, calls


def update_manifest(path: Path):
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    for name in ops.FILES:
        manifest["files"][name] = {
            "bytes": (path / name).stat().st_size,
            "sha256": ops.digest(path / name),
        }
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_manifest_and_verify(mocked_backup):
    path, calls = mocked_backup
    manifest = ops.verify(path)
    assert manifest["format"] == 1
    assert manifest["alembic_revision"] == "0001"
    assert manifest["material_files"] == 1
    assert set(manifest["counts"]) == set(ops.TABLES)
    assert datetime.fromisoformat(manifest["created_at"]).tzinfo == UTC
    assert path.name.endswith("Z")
    assert all(ops.digest(path / name) == manifest["files"][name]["sha256"] for name in ops.FILES)
    with zipfile.ZipFile(path / "materials.zip") as archive:
        assert archive.namelist() == ["tiếng Việt.txt"]
        assert archive.read("tiếng Việt.txt").decode() == "Học liệu"
    assert "secret-password" not in (path / "manifest.json").read_text(encoding="utf-8")
    assert all("secret-password" not in str(argv) for argv, _ in calls)
    dump_call = next(kwargs for argv, kwargs in calls if "pg_dump" in argv)
    assert dump_call["env"]["PGPASSWORD"] == "secret-password"


@pytest.mark.parametrize("container", [None, "dut_main-db-1"])
def test_password_environment(container):
    argv, env = ops.pg_command("pg_dump", URL, container)
    assert "secret-password" not in str(argv)
    assert env["PGPASSWORD"] == "secret-password"
    if container:
        assert argv[:6] == ["docker", "exec", "-i", "-e", "PGPASSWORD", container]


def test_tampered_byte(mocked_backup):
    path, _ = mocked_backup
    dump = path / "db.dump"
    original = dump.read_bytes()
    dump.write_bytes(b"X" + original[1:])
    with pytest.raises(ops.BackupError, match="mã băm"):
        ops.verify(path)


@pytest.mark.parametrize("name", ["../x", "/x", "C:/x", "..\\x", "//host/x", "a/../../x"])
def test_zip_slip(mocked_backup, name):
    path, _ = mocked_backup
    with zipfile.ZipFile(path / "materials.zip", "w") as archive:
        archive.writestr(name, "bad")
    update_manifest(path)
    with pytest.raises(ops.BackupError, match="không an toàn"):
        ops.verify(path)


def test_partial_cleanup(tmp_path: Path):
    with patch.object(ops, "create_engine", side_effect=RuntimeError("failed")):
        with pytest.raises(RuntimeError):
            ops.create(tmp_path / "backups", URL, tmp_path)
    assert list((tmp_path / "backups").iterdir()) == []


def test_existing_backup_never_overwritten(mocked_backup):
    path, _ = mocked_backup
    now = datetime.strptime(path.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    before = (path / "manifest.json").read_bytes()
    with patch.object(ops, "datetime") as clock:
        clock.now.return_value = now
        with pytest.raises(ops.BackupError, match="không ghi đè"):
            ops.create(path.parent, URL, path.parent)
    assert before == (path / "manifest.json").read_bytes()


def test_current_database_refused_even_with_different_credentials(mocked_backup, tmp_path):
    path, _ = mocked_backup
    with pytest.raises(ops.BackupError, match="trùng DB"):
        ops.restore(path, URL.replace("dut:secret-password", "other:new"), tmp_path, URL)


def test_unknown_revision_refused(mocked_backup, tmp_path):
    path, _ = mocked_backup
    manifest = ops.verify(path)
    manifest["alembic_revision"] = "revision_does_not_exist"
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ops.BackupError, match="Revision"):
        ops.restore(path, URL.replace("dutlearn", "restore_test"), tmp_path, URL)


@pytest.mark.parametrize("force", [False, True])
def test_restore_conflicting_materials(mocked_backup, tmp_path, force, capsys):
    path, calls = mocked_backup
    materials = tmp_path / "target" / "materials"
    materials.mkdir(parents=True)
    (materials / "tiếng Việt.txt").write_text("Xung đột", encoding="utf-8")
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = False
    connection.execute.return_value.scalars.return_value = ["materials/missing.pdf"]
    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops.command, "upgrade") as upgrade,
    ):
        if not force:
            with pytest.raises(ops.BackupError, match="xung đột"):
                ops.restore(path, URL.replace("dutlearn", "restore_test"), materials.parent, URL)
            upgrade.assert_not_called()
            return
        ops.restore(
            path,
            URL.replace("dutlearn", "restore_test"),
            materials.parent,
            URL,
            force=True,
            container="restore-db",
        )
        upgrade.assert_called_once()
    assert (materials / "tiếng Việt.txt").read_text(encoding="utf-8") == "Học liệu"
    argv, kwargs = next((a, k) for a, k in calls if "--clean" in a)
    assert "--if-exists" in argv
    assert "--single-transaction" in argv
    assert "secret-password" not in str(argv)
    assert kwargs["env"]["PGPASSWORD"] == "secret-password"
    assert "Cảnh báo: thiếu tệp học liệu materials/missing.pdf" in capsys.readouterr().out


def test_restore_nonempty_database(mocked_backup, tmp_path):
    path, calls = mocked_backup
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = True
    with patch.object(ops, "create_engine", return_value=engine):
        with pytest.raises(ops.BackupError, match="không rỗng"):
            ops.restore(path, URL.replace("dutlearn", "restore_test"), tmp_path, URL)
    assert not any("--single-transaction" in argv for argv, _ in calls)


def test_restore_count_mismatch(mocked_backup, tmp_path, capsys):
    path, _ = mocked_backup
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = False
    different = dict.fromkeys(ops.TABLES, 0)
    different["users"] = 1
    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops.command, "upgrade"),
        patch.object(ops, "counts", return_value=different),
    ):
        with pytest.raises(ops.BackupError, match="Số dòng"):
            ops.restore(path, URL.replace("dutlearn", "restore_test"), tmp_path, URL)
    assert "users\t0\t1" in capsys.readouterr().out


def test_child_error_does_not_leak_password(capsys):
    with patch.object(
        ops.subprocess,
        "run",
        return_value=subprocess.CompletedProcess(
            ["pg_dump"],
            1,
            b"",
            b"secret-password",
        ),
    ):
        with pytest.raises(ops.BackupError) as error:
            ops.run(["pg_dump"])
    assert "secret-password" not in str(error.value)
    assert "secret-password" not in str(capsys.readouterr())


@pytest.mark.parametrize("directory", ["apps/backups", "services/backups", "docs/backups"])
def test_forbidden_output(directory):
    with pytest.raises(ops.BackupError):
        ops.validate_output(ops.REPO_ROOT / directory)


def test_invalid_manifest(mocked_backup):
    path, _ = mocked_backup
    manifest = ops.verify(path)
    manifest["files"]["../secret"] = {}
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ops.BackupError, match="định dạng"):
        ops.verify(path)


def test_real_database_roundtrip(tmp_path: Path):
    test_url = os.environ.get("DUT_TEST_DATABASE_URL")
    if not test_url:
        pytest.skip("DUT_TEST_DATABASE_URL chưa được đặt; cần PostgreSQL riêng để diễn tập.")
    if not all(shutil.which(tool) for tool in ("pg_dump", "pg_restore")):
        pytest.skip("Cần pg_dump và pg_restore trên PATH để kiểm tra bản dump thật.")
    parsed = make_url(test_url)
    assert parsed.database and parsed.database.endswith("_test")
    admin = create_engine(test_url, isolation_level="AUTOCOMMIT")
    databases = ["backup_" + uuid4().hex + "_test" for _ in range(2)]
    created = []
    try:
        with admin.connect() as connection:
            for name in databases:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
                created.append(name)
        urls = [
            parsed.set(database=name).render_as_string(hide_password=False) for name in databases
        ]
        source = create_engine(urls[0])
        try:
            with source.begin() as connection:
                config = ops.migration_config()
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                connection.execute(
                    text("""
                    INSERT INTO users (id,email,full_name,password_hash,system_role,is_active)
                    VALUES (:id,'backup@example.test','Kiểm thử','unused','user',true)
                """),
                    {"id": uuid4()},
                )
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one()
            materials = tmp_path / "source" / "materials"
            materials.mkdir(parents=True)
            (materials / "học liệu.txt").write_text("Nội dung", encoding="utf-8")
            path = ops.create(tmp_path / "backups", urls[0], materials.parent)
            manifest = ops.verify(path)
            assert manifest["alembic_revision"] == revision
            assert manifest["counts"]["users"] == 1
            restored = tmp_path / "restored"
            ops.restore(path, urls[1], restored, urls[0])
            target = create_engine(urls[1])
            try:
                with target.connect() as connection:
                    assert ops.counts(connection) == manifest["counts"]
                    assert (
                        connection.execute(
                            text("SELECT version_num FROM alembic_version")
                        ).scalar_one()
                        == revision
                    )
            finally:
                target.dispose()
            assert (restored / "materials" / "học liệu.txt").read_text(
                encoding="utf-8"
            ) == "Nội dung"
            with pytest.raises(ops.BackupError, match="không rỗng"):
                ops.restore(path, urls[1], restored, urls[0])
            ops.restore(path, urls[1], restored, urls[0], force=True)
        finally:
            source.dispose()
    finally:
        with admin.connect() as connection:
            for name in created:
                connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()
