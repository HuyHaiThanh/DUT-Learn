import importlib.util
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
KEY_NAME = "tiếng Việt.txt"
KEY = "materials/" + KEY_NAME


@pytest.fixture
def mocked_backup(tmp_path: Path):
    data = tmp_path / "data" / "materials"
    data.mkdir(parents=True)
    (data / "tiếng Việt.txt").write_text("Học liệu", encoding="utf-8")
    (data / "upload.tmp").write_text("chưa xong", encoding="utf-8")
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.side_effect = ["snapshot", "0001"]
    rows = [(KEY, ops.digest(data / KEY_NAME))]
    connection.execute.return_value.__iter__.side_effect = lambda: iter(rows)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        if "psql" in argv:
            return subprocess.CompletedProcess(argv, 0, b"123\trestore_test\n", b"")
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


def sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def create_with(tmp_path: Path, files: dict[str, str], rows: list[tuple[str, str]], data=None):
    data = data or tmp_path / "data"
    for name, content in files.items():
        (data / "materials" / name).parent.mkdir(parents=True, exist_ok=True)
        (data / "materials" / name).write_text(content, encoding="utf-8")
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.side_effect = ["snapshot", "0001"]
    connection.execute.return_value.__iter__.side_effect = lambda: iter(rows)

    def fake_run(argv, **kwargs):
        if "pg_dump" in argv:
            kwargs["stdout"].write(b"PGDMP-test")
        return subprocess.CompletedProcess(argv, 0, b"a" * 40, b"")

    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops, "counts", return_value=dict.fromkeys(ops.TABLES, 0)),
        patch.object(ops.subprocess, "run", side_effect=fake_run),
    ):
        return ops.create(tmp_path / "backups", URL, data)


@pytest.mark.parametrize(
    ("files", "rows", "message"),
    [
        ({}, [("materials/m/v.pdf", sha("x"))], "Thiếu tệp học liệu: materials/m/v.pdf"),
        ({"m/v.pdf": "khác"}, [("materials/m/v.pdf", sha("x"))], "sai mã băm: materials/m/v.pdf"),
        ({"m/v.pdf": "x"}, [("../v.pdf", sha("x"))], "không hợp lệ"),
    ],
)
def test_backup_refuses_missing_or_altered_material(tmp_path, files, rows, message):
    (tmp_path / "data").mkdir()
    with pytest.raises(ops.BackupError, match=message):
        create_with(tmp_path, files, rows)
    assert not (tmp_path / "backups").exists() or not any((tmp_path / "backups").iterdir())


def test_backup_wrong_data_dir_fails_when_db_has_versions(tmp_path):
    empty = tmp_path / "wrong"
    empty.mkdir()
    with pytest.raises(ops.BackupError, match="Thiếu tệp học liệu"):
        create_with(tmp_path, {}, [("materials/m/v.pdf", sha("x"))], data=empty)


def test_backup_archives_only_referenced_files(tmp_path, capsys):
    (tmp_path / "data").mkdir()
    path = create_with(
        tmp_path,
        {"m/v.pdf": "x", "m/orphan.pdf": "y", "m/.tmp-upload": "z"},
        [("materials/m/v.pdf", sha("x"))],
    )
    listed = subprocess.CompletedProcess([], 0, b"", b"")
    with patch.object(ops.subprocess, "run", return_value=listed):
        manifest = ops.verify(path)
    assert manifest["materials"] == {"materials/m/v.pdf": sha("x")}
    assert manifest["unreferenced_files"] == 2 and manifest["material_files"] == 1
    with zipfile.ZipFile(path / "materials.zip") as archive:
        assert archive.namelist() == ["m/v.pdf"]
    assert "Bỏ qua 2 tệp" in capsys.readouterr().out


def rewrite_zip(path: Path, members: dict[str, bytes]):
    with zipfile.ZipFile(path / "materials.zip", "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)


def test_verify_detects_member_changed_with_consistent_file_hashes(mocked_backup):
    path, _ = mocked_backup
    rewrite_zip(path, {KEY_NAME: "Bị sửa".encode()})
    update_manifest(path)
    with pytest.raises(ops.BackupError, match="sai mã băm"):
        ops.verify(path)
    rewrite_zip(path, {"khác.txt": b"x"})
    update_manifest(path)
    with pytest.raises(ops.BackupError, match="ZIP thiếu tệp học liệu"):
        ops.verify(path)


def test_format_1_backup_still_verifies(mocked_backup):
    path, _ = mocked_backup
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = 1
    del manifest["materials"], manifest["unreferenced_files"]
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert ops.verify(path)["format"] == 1


def test_restore_rejects_file_directory_conflict_before_database(mocked_backup, tmp_path):
    path, _ = mocked_backup
    rewrite_zip(path, {KEY_NAME: "Học liệu".encode(), "a": b"1", "a/b.pdf": b"2"})
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    manifest["material_files"] = 3
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    update_manifest(path)
    with patch.object(ops, "create_engine") as engine:
        with pytest.raises(ops.BackupError, match="trùng tên với thư mục"):
            ops.restore(path, URL.replace("dutlearn", "restore_test"), tmp_path / "t", URL)
        engine.assert_not_called()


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
    assert manifest["format"] == 2
    assert set(manifest["materials"]) == {KEY} and manifest["unreferenced_files"] == 1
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
    restored_rows = [
        (KEY, sha("Học liệu")),
        ("materials/missing.pdf", "0" * 64),
    ]
    connection.execute.return_value.__iter__.side_effect = lambda: iter(restored_rows)
    connection.execute.return_value.one.return_value = ("123", "restore_test")
    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops.command, "upgrade") as upgrade,
    ):
        if not force:
            with pytest.raises(ops.BackupError, match="xung đột"):
                ops.restore(path, URL.replace("dutlearn", "restore_test"), materials.parent, URL)
            upgrade.assert_not_called()
            return
        with pytest.raises(ops.BackupError, match="1 tệp học liệu thiếu .*materials/missing.pdf"):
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
    # Without client tools on PATH, run them inside the test DB container (same server).
    container = os.environ.get("DUT_TEST_PG_CONTAINER")
    if not container and not all(shutil.which(tool) for tool in ("pg_dump", "pg_restore")):
        pytest.skip("Cần pg_dump/pg_restore trên PATH hoặc DUT_TEST_PG_CONTAINER.")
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
                ids = {name: uuid4() for name in ("user", "course", "class", "material", "version")}
                for statement in (
                    """INSERT INTO users (id,email,full_name,password_hash,system_role,is_active)
                    VALUES (:user,'backup@example.test','Kiểm thử','unused','user',true)""",
                    "INSERT INTO courses (id,code,name) VALUES (:course,'BK','Kiểm thử')",
                    """INSERT INTO classes (id,course_id,code,term,status)
                    VALUES (:class,:course,'L1','test','open')""",
                    """INSERT INTO materials (id,class_id,title,kind,visibility)
                    VALUES (:material,:class,'Học liệu','text','students')""",
                    """INSERT INTO material_versions
                    (id,material_id,version_no,status,storage_key,checksum_sha256,created_by)
                    VALUES (:version,:material,1,'ready',:key,:checksum,:user)""",
                ):
                    connection.execute(
                        text(statement),
                        {**ids, "key": "materials/học liệu.txt", "checksum": sha("Nội dung")},
                    )
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one()
            materials = tmp_path / "source" / "materials"
            materials.mkdir(parents=True)
            (materials / "học liệu.txt").write_text("Nội dung", encoding="utf-8")
            (materials / "mồ côi.txt").write_text("Không thuộc DB", encoding="utf-8")
            path = ops.create(tmp_path / "backups", urls[0], materials.parent, container)
            manifest = ops.verify(path, container)
            assert manifest["alembic_revision"] == revision
            assert manifest["counts"]["users"] == 1
            assert manifest["unreferenced_files"] == 1
            restored = tmp_path / "restored"
            ops.restore(path, urls[1], restored, urls[0], container=container)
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
            assert not (restored / "materials" / "mồ côi.txt").exists()
            with pytest.raises(ops.BackupError, match="không rỗng"):
                ops.restore(path, urls[1], restored, urls[0], container=container)
            ops.restore(path, urls[1], restored, urls[0], force=True, container=container)
            (restored / "materials" / "học liệu.txt").write_text("Bị sửa", encoding="utf-8")
            with pytest.raises(ops.BackupError, match="xung đột"):
                ops.restore(path, urls[1], restored, urls[0], container=container)
        finally:
            source.dispose()
    finally:
        with admin.connect() as connection:
            for name in created:
                connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("identity", [("999", "restore_test"), ("123", "other_db")])
def test_restore_container_identity_mismatch(mocked_backup, tmp_path, force, identity):
    path, calls = mocked_backup
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.one.return_value = identity
    with (
        patch.object(ops, "create_engine", return_value=engine),
        patch.object(ops.command, "upgrade") as upgrade,
    ):
        with pytest.raises(ops.BackupError, match="không trùng instance"):
            ops.restore(
                path,
                URL.replace("dutlearn", "restore_test"),
                tmp_path / "target",
                URL,
                force=force,
                container="restore-db",
            )
    upgrade.assert_not_called()
    assert not any("--single-transaction" in argv for argv, _ in calls)
    assert not (tmp_path / "target").exists()
    argv, kwargs = next((a, k) for a, k in calls if "psql" in a)
    assert "-X" in argv and "ON_ERROR_STOP=1" in argv
    assert "secret-password" not in str(argv)
    assert kwargs["env"]["PGPASSWORD"] == "secret-password"


@pytest.fixture(scope="module")
def exporter():
    spec = importlib.util.spec_from_file_location(
        "export_materials", ops.REPO_ROOT / "deploy/hf-space/export_materials.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def export_source(tmp_path):
    engine = create_engine("sqlite://")
    with engine.begin() as db:
        db.execute(text("CREATE TABLE classes (id TEXT, status TEXT)"))
        db.execute(
            text(
                "CREATE TABLE materials (id TEXT, class_id TEXT, title TEXT, "
                "license_note TEXT, visibility TEXT, active_version_id TEXT)"
            )
        )
        db.execute(
            text(
                "CREATE TABLE material_versions (id TEXT, material_id TEXT, "
                "status TEXT, storage_key TEXT)"
            )
        )
        for class_id, status in [("open-a", "open"), ("open-b", "open"), ("closed", "closed")]:
            db.execute(
                text("INSERT INTO classes VALUES (:id, :status)"),
                {"id": class_id, "status": status},
            )
        data = tmp_path / "source"
        (data / "materials").mkdir(parents=True)

        def add(
            name,
            status="published",
            visibility="students",
            classroom="open-a",
            active=True,
            license_note="CC BY 3.0",
            key=None,
        ):
            key = key or f"materials/{name}.txt"
            db.execute(
                text(
                    "INSERT INTO materials VALUES (:id, :class_id, :title, "
                    ":license, :visibility, :active)"
                ),
                {
                    "id": name,
                    "class_id": classroom,
                    "title": name,
                    "license": license_note,
                    "visibility": visibility,
                    "active": name if active else None,
                },
            )
            db.execute(
                text("INSERT INTO material_versions VALUES (:id, :material_id, :status, :key)"),
                {"id": name, "material_id": name, "status": status, "key": key},
            )
            if key.startswith("materials/"):
                (data / key).write_text("Học liệu tiếng Việt", encoding="utf-8")

        yield db, data, tmp_path / "out", add
    engine.dispose()


@pytest.mark.parametrize(
    "classes, expected", [([], {"hợp-lệ", "lớp-B"}), (["open-a"], {"hợp-lệ"}), (["unknown"], set())]
)
def test_allowlist(export_source, exporter, classes, expected, capsys):
    db, data, out, add = export_source
    add("hợp-lệ")
    add("lớp-B", classroom="open-b")
    add("riêng", visibility="lecturers", license_note=None)
    add("đóng", classroom="closed")
    add("không-active", active=False)
    for status in ("uploaded", "processing", "ready", "failed", "superseded", "revoked"):
        add(status, status=status)
    exporter.export_materials(db, data, out, classes)
    assert {p.stem for p in (out / "materials").iterdir()} == expected
    output = capsys.readouterr().out
    for name in expected:
        assert f"{name} | CC BY 3.0" in output
        assert (out / "materials" / f"{name}.txt").read_text(
            encoding="utf-8"
        ) == "Học liệu tiếng Việt"
    assert "riêng" not in output


@pytest.mark.parametrize("license_note", [None, "", "   "])
def test_missing_license_fails_before_copy(export_source, exporter, license_note):
    db, data, out, add = export_source
    add("a-licensed")
    add("z-unlicensed", license_note=license_note)
    with pytest.raises(exporter.BackupError, match="thiếu giấy phép"):
        exporter.export_materials(db, data, out, [])
    assert not out.exists()


@pytest.mark.parametrize("key", ["../private.txt", "private/secret.txt", "materials/../../secret"])
def test_unsafe_storage_key(export_source, exporter, key):
    db, data, out, add = export_source
    # Insert unsafe keys without creating a corresponding file.
    add("unsafe", key="private/placeholder")
    db.execute(text("UPDATE material_versions SET storage_key=:key"), {"key": key})
    with pytest.raises(exporter.BackupError):
        exporter.export_materials(db, data, out, [])
    assert not out.exists()
