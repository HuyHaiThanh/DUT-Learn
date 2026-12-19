"""Create, verify and restore portable PostgreSQL/material backups."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path, PureWindowsPath
from typing import Any, BinaryIO, Never

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, make_url

from alembic import command
from app.config import Settings

API_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = API_ROOT.parents[1]
TABLES = (
    "users",
    "classes",
    "class_members",
    "materials",
    "material_versions",
    "chunks",
    "submissions",
    "submission_versions",
    "grade_revisions",
    "practice_questions",
    "practice_attempts",
    "chat_messages",
    "learning_events",
)
FILES = ("db.dump", "materials.zip")


class BackupError(Exception):
    """An operational error safe to display without secrets."""


class VietnameseParser(argparse.ArgumentParser):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("add_help", False)
        kwargs.setdefault("usage", "%(prog)s <lệnh> [tùy chọn]")
        super().__init__(*args, **kwargs)
        self._positionals.title = "Tham số"
        self._optionals.title = "Tùy chọn"
        self.add_argument("-h", "--help", action="help", help="Hiển thị hướng dẫn")

    def error(self, message: str) -> Never:
        # Do not echo invalid arguments, which could contain a secret URL.
        self.exit(1, "Lỗi: tham số không hợp lệ; dùng --help để xem hướng dẫn.\n")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(
    argv: list[str],
    *,
    env: dict[str, str] | None = None,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> bytes:
    # Never forward child diagnostics: tools may echo credentials or data.
    try:
        result = subprocess.run(
            argv,
            env=env,
            stdin=stdin,
            stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except OSError:
        raise BackupError(
            "Không khởi chạy được công cụ cần thiết; kiểm tra PATH và quyền."
        ) from None
    if result.returncode:
        raise BackupError("Công cụ thực thi thất bại; kiểm tra kết nối và quyền truy cập.")
    return result.stdout or b""


def pg_command(tool: str, url: str, container: str | None) -> tuple[list[str], dict[str, str]]:
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql" or parsed.query:
        raise BackupError("Cần URL PostgreSQL không có tham số truy vấn.")
    env = os.environ.copy()
    env["PGPASSWORD"] = parsed.password or env.get("PGPASSWORD", "")
    argv = [
        tool,
        "--no-password",
        "-h",
        "127.0.0.1" if container else parsed.host or "localhost",
        "-p",
        str(5432 if container else parsed.port or 5432),
        "-U",
        parsed.username or "postgres",
        "-d",
        parsed.database or "postgres",
    ]
    if container:
        argv = ["docker", "exec", "-i", "-e", "PGPASSWORD", container, *argv]
    return argv, env


def counts(connection: Connection) -> dict[str, int]:
    # TABLES is a module constant, never user input.
    return {
        name: int(connection.execute(text(f'SELECT count(*) FROM public."{name}"')).scalar_one())  # noqa: S608
        for name in TABLES
    }


def validate_output(out: Path) -> None:
    target = out.resolve()
    if target.is_relative_to(REPO_ROOT):
        relative = target.relative_to(REPO_ROOT)
        if not relative.parts or relative.parts[0].lower() in {"apps", "services", "docs"}:
            raise BackupError("Không được lưu bản sao lưu trong apps/, services/ hoặc docs/.")
        try:
            result = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "check-ignore", "--quiet", str(target) + os.sep],
                capture_output=True,
                check=False,
            )
        except OSError:
            raise BackupError("Không xác minh được thư mục đích đã bị Git bỏ qua.") from None
        if result.returncode != 0:
            raise BackupError("Thư mục sao lưu trong repo phải được Git bỏ qua.")


def create(out: Path, url: str, data_dir: Path, container: str | None = None) -> Path:
    validate_output(out)
    now = datetime.now(UTC)
    target = out.resolve() / now.strftime("%Y%m%dT%H%M%SZ")
    partial = target.with_name(target.name + ".partial")
    out.mkdir(parents=True, exist_ok=True)
    if target.exists() or partial.exists():
        raise BackupError("Bản sao lưu hoặc thư mục tạm đã tồn tại; không ghi đè.")
    partial.mkdir()
    try:
        engine = create_engine(url, isolation_level="REPEATABLE READ")
        try:
            with engine.connect() as connection, connection.begin():
                snapshot: str = connection.execute(text("SELECT pg_export_snapshot()")).scalar_one()
                revision: str = connection.execute(
                    text("SELECT version_num FROM public.alembic_version")
                ).scalar_one()
                # Same snapshot as the dump: the archive holds exactly what the dump references.
                materials: dict[str, str] = {
                    str(key): str(checksum)
                    for key, checksum in connection.execute(
                        text(
                            "SELECT storage_key, checksum_sha256 FROM public.material_versions "
                            "ORDER BY storage_key"
                        )
                    )
                }
                row_counts = counts(connection)
                argv, env = pg_command("pg_dump", url, container)
                with (partial / "db.dump").open("wb") as stream:
                    run(
                        [*argv, "-Fc", "--no-owner", "--no-acl", "--snapshot", snapshot],
                        env=env,
                        stdout=stream,
                    )
        finally:
            engine.dispose()
        material_files = 0
        source = data_dir.resolve() / "materials"
        with zipfile.ZipFile(partial / "materials.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            if source.is_symlink():
                raise BackupError("Thư mục học liệu không được là liên kết.")
            for key, checksum in materials.items():
                path = checked_material(data_dir, key, checksum)
                archive.write(path, path.relative_to(source).as_posix())
                material_files += 1
        unreferenced = sum(
            path.is_file() and "materials/" + path.relative_to(source).as_posix() not in materials
            for path in (source.rglob("*") if source.is_dir() else [])
        )
        if unreferenced:
            print(f"Bỏ qua {unreferenced} tệp trong materials/ không được DB tham chiếu.")
        try:
            commit: str | None = (
                run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"]).decode().strip()
            )
            if commit is None or not re.fullmatch(r"[0-9a-f]{40,64}", commit):
                commit = None
        except BackupError:
            commit = None
        manifest = {
            "format": 2,
            "materials": materials,
            "unreferenced_files": unreferenced,
            "created_at": now.isoformat(),
            "alembic_revision": revision,
            "app_commit": commit,
            "counts": row_counts,
            "material_files": material_files,
            "files": {
                name: {"bytes": (partial / name).stat().st_size, "sha256": digest(partial / name)}
                for name in FILES
            },
        }
        (partial / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        # rename refuses an existing destination on Windows; check explicitly elsewhere too.
        if target.exists():
            raise BackupError("Bản sao lưu đã tồn tại; không ghi đè.")
        partial.rename(target)
        return target
    except BaseException:
        shutil.rmtree(partial)
        raise


def checked_material(data_dir: Path, key: str, checksum: str) -> Path:
    """Return the stored file for a version, refusing a missing, unsafe or altered file."""
    root = data_dir.resolve()
    try:
        relative = safe_member(key)
    except BackupError:
        raise BackupError(f"Đường dẫn học liệu không hợp lệ: {key}") from None
    path = root / relative
    if relative.parts[0] != "materials" or any(
        parent.is_symlink()
        for parent in (path, *path.parents)
        if parent.is_relative_to(root) and parent != root
    ):
        raise BackupError(f"Đường dẫn học liệu không an toàn: {key}")
    if not path.resolve().is_relative_to(root) or not path.is_file():
        raise BackupError(f"Thiếu tệp học liệu: {key}")
    try:
        actual = digest(path)
    except OSError:
        raise BackupError(f"Không đọc được tệp học liệu: {key}") from None
    if actual != checksum:
        raise BackupError(f"Tệp học liệu sai mã băm: {key}")
    return path


def safe_member(name: str) -> Path:
    windows = PureWindowsPath(name)
    if (
        not name
        or "\\" in name
        or windows.drive
        or windows.root
        or ":" in name
        or name.startswith("/")
        or any(p in {"..", "."} for p in name.split("/"))
        or any(p.endswith((" ", ".")) for p in name.split("/") if p)
    ):
        raise BackupError("ZIP chứa đường dẫn không an toàn.")
    return Path(name)


def zip_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    seen: set[str] = set()
    members = archive.infolist()
    for entry in members:
        path = safe_member(entry.filename)
        key = path.as_posix().casefold()
        if key in seen or stat.S_ISLNK(entry.external_attr >> 16):
            raise BackupError("ZIP chứa tên trùng hoặc liên kết không an toàn.")
        seen.add(key)
    files = {Path(entry.filename).as_posix().casefold() for entry in members if not entry.is_dir()}
    for entry in members:
        if any(parent.as_posix().casefold() in files for parent in Path(entry.filename).parents):
            raise BackupError("ZIP chứa tệp trùng tên với thư mục.")
    if archive.testzip() is not None:
        raise BackupError("ZIP bị hỏng.")
    return members


def verify(backup: Path, container: str | None = None) -> dict[str, Any]:
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("format") not in (1, 2)
        or set(manifest.get("files", {})) != set(FILES)
        or set(manifest.get("counts", {})) != set(TABLES)
        or any(type(value) is not int or value < 0 for value in manifest["counts"].values())
        or type(manifest.get("material_files")) is not int
        or not isinstance(manifest.get("alembic_revision"), str)
    ):
        raise BackupError("Manifest không đúng định dạng phiên bản 1.")
    print("Tệp\tSố byte\tKiểm tra")
    for name in FILES:
        path = backup / name
        if path.is_symlink() or not path.is_file():
            raise BackupError("Thiếu tệp hoặc có liên kết trong bản sao lưu.")
        info = manifest["files"][name]
        if path.stat().st_size != info["bytes"] or digest(path) != info["sha256"]:
            raise BackupError("Kích thước hoặc mã băm không khớp manifest.")
        print(f"{name}\t{info['bytes']}\tĐạt")
    with zipfile.ZipFile(backup / "materials.zip") as archive:
        members = zip_members(archive)
        if manifest["format"] == 2:
            materials = manifest.get("materials")
            if not isinstance(materials, dict):
                raise BackupError("Manifest thiếu danh sách học liệu.")
            names = set(archive.namelist())
            for key, checksum in materials.items():
                relative = safe_member(key)
                if relative.parts[0] != "materials" or len(relative.parts) < 2:
                    raise BackupError(f"Đường dẫn học liệu không hợp lệ: {key}")
                name = Path(*relative.parts[1:]).as_posix()
                if name not in names:
                    raise BackupError(f"ZIP thiếu tệp học liệu: {key}")
                hasher = hashlib.sha256()
                with archive.open(name) as stream:
                    while block := stream.read(1024 * 1024):
                        hasher.update(block)
                if hasher.hexdigest() != checksum:
                    raise BackupError(f"Tệp học liệu trong ZIP sai mã băm: {key}")
        if sum(not entry.is_dir() for entry in members) != manifest["material_files"]:
            raise BackupError("Số tệp học liệu không khớp manifest.")
    argv = ["pg_restore", "--list"]
    if container:
        argv = ["docker", "exec", "-i", container, *argv]
    with (backup / "db.dump").open("rb") as stream:
        run(argv, stdin=stream)
    return dict(manifest)


def database_identity(url: str) -> tuple[str, int, str]:
    parsed = make_url(url)
    host = (parsed.host or "localhost").lower()
    if host in {"127.0.0.1", "::1"}:
        host = "localhost"
    return host, parsed.port or 5432, parsed.database or "postgres"


def migration_config() -> Config:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    return config


def restore(
    backup: Path,
    url: str,
    data_dir: Path,
    current_url: str,
    force: bool = False,
    container: str | None = None,
) -> None:
    manifest = verify(backup, container)
    if not force and database_identity(url) == database_identity(current_url):
        raise BackupError("DB đích trùng DB đang chạy; cần --force để tiếp tục.")
    config = migration_config()
    try:
        revision = ScriptDirectory.from_config(config).get_revision(manifest["alembic_revision"])
    except Exception:
        raise BackupError("Revision sao lưu không tồn tại trong mã hiện tại.") from None
    if revision is None:
        raise BackupError("Revision sao lưu không tồn tại trong mã hiện tại.")
    root = data_dir.resolve() / "materials"
    with zipfile.ZipFile(backup / "materials.zip") as archive:
        members = zip_members(archive)
        for entry in members:
            destination = root / safe_member(entry.filename)
            if not destination.resolve().is_relative_to(root.resolve()) or root.is_symlink():
                raise BackupError("Đích giải nén chứa liên kết không an toàn.")
            for parent in (destination, *destination.parents):
                if parent == root.parent:
                    break
                if parent.is_symlink():
                    raise BackupError("Đích giải nén chứa liên kết không an toàn.")
                if parent != destination and parent.exists() and not parent.is_dir():
                    raise BackupError("Thư mục học liệu đích xung đột với tệp hiện có.")
            if entry.is_dir() and destination.exists() and not destination.is_dir():
                raise BackupError("Thư mục học liệu đích xung đột với tệp hiện có.")
            if destination.exists() and not entry.is_dir():
                with archive.open(entry) as stream:
                    hasher = hashlib.sha256()
                    while block := stream.read(1024 * 1024):
                        hasher.update(block)
                    checksum = hasher.hexdigest()
                if not destination.is_file() or (digest(destination) != checksum and not force):
                    raise BackupError("Tệp học liệu đích xung đột; cần --force để ghi đè.")
        engine = create_engine(url)
        try:
            with engine.connect() as connection:
                if container:
                    identity_sql = (
                        "SELECT system_identifier::text, current_database() "
                        "FROM pg_control_system()"
                    )
                    expected = tuple(connection.execute(text(identity_sql)).one())
                    argv, env = pg_command("psql", url, container)
                    observed_identity = (
                        run(
                            [
                                *argv,
                                "-X",
                                "-A",
                                "-t",
                                "-F",
                                "\t",
                                "-v",
                                "ON_ERROR_STOP=1",
                                "-c",
                                identity_sql,
                            ],
                            env=env,
                        )
                        .decode("utf-8")
                        .strip()
                        .split("\t")
                    )
                    if len(observed_identity) != 2 or tuple(observed_identity) != expected:
                        raise BackupError(
                            "DB trong container không trùng instance và database của URL đích."
                        )
                occupied: bool = connection.execute(
                    text("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                        WHERE n.nspname='public' AND c.relkind IN ('r','p','f')
                        AND NOT EXISTS (SELECT 1 FROM pg_depend d
                            WHERE d.classid='pg_class'::regclass AND d.objid=c.oid
                            AND d.deptype='e')
                    )
                """)
                ).scalar_one()
            if occupied and not force:
                raise BackupError("DB đích không rỗng; cần --force để khôi phục.")
            argv, env = pg_command("pg_restore", url, container)
            argv += ["--no-owner", "--no-acl", "--exit-on-error", "--single-transaction"]
            if force:
                argv += ["--clean", "--if-exists"]
            with (backup / "db.dump").open("rb") as stream:
                run(argv, env=env, stdin=stream)
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            for entry in members:
                destination = root / safe_member(entry.filename)
                if entry.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, destination.open("wb") as target:
                        shutil.copyfileobj(source, target)
            with engine.connect() as connection:
                actual = counts(connection)
                differences = {
                    name: (manifest["counts"][name], actual[name])
                    for name in TABLES
                    if manifest["counts"][name] != actual[name]
                }
                if differences:
                    print("Bảng\tMong đợi\tThực tế")
                    for name, (expected, observed) in differences.items():
                        print(f"{name}\t{expected}\t{observed}")
                    raise BackupError("Số dòng sau khôi phục không khớp.")
                failures: list[str] = []
                for row_key, row_checksum in connection.execute(
                    text("SELECT storage_key, checksum_sha256 FROM public.material_versions")
                ):
                    try:
                        checked_material(data_dir, str(row_key), str(row_checksum))
                    except BackupError:
                        failures.append(str(row_key))
                if failures:
                    raise BackupError(
                        f"{len(failures)} tệp học liệu thiếu hoặc sai mã băm sau khôi phục: "
                        + ", ".join(failures[:20])
                    )
        finally:
            engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = VietnameseParser(description="Sao lưu và khôi phục DUTLearn")
    sub = parser.add_subparsers(dest="action", required=True)
    create_parser = sub.add_parser("create", help="Tạo bản sao lưu")
    create_parser.add_argument(
        "--out", type=Path, default=Path(os.environ.get("DUT_BACKUP_DIR", r"D:\DUTLearn-backups"))
    )
    for name in ("verify", "restore"):
        child = sub.add_parser(name, help="Kiểm tra" if name == "verify" else "Khôi phục")
        child.add_argument("backup", type=Path)
        if name == "restore":
            child.add_argument("--database-url", required=True)
            child.add_argument("--data-dir", type=Path, required=True)
            child.add_argument("--force", action="store_true")
    for child in sub.choices.values():
        child.add_argument(
            "--container",
            nargs="?",
            const="dut_main-db-1",
            help="Dùng công cụ PostgreSQL trong container (mặc định: dut_main-db-1)",
        )
    args = parser.parse_args(argv)
    try:
        if args.action == "create":
            settings = Settings()
            path = create(args.out, settings.database_url, settings.data_dir, args.container)
            print(f"Đã tạo bản sao lưu: {path}")
        elif args.action == "verify":
            verify(args.backup, args.container)
            print("Bản sao lưu hợp lệ.")
        else:
            restore(
                args.backup,
                args.database_url,
                args.data_dir,
                Settings().database_url,
                args.force,
                args.container,
            )
            print("Đã khôi phục bản sao lưu.")
        return 0
    except BackupError as error:
        print(f"Lỗi: {error}", file=sys.stderr)
    except Exception:
        print("Lỗi: thao tác thất bại; kiểm tra cấu hình, tệp và quyền truy cập.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    for output in (sys.stdout, sys.stderr):
        if isinstance(output, TextIOWrapper):
            output.reconfigure(encoding="utf-8")
    sys.exit(main())
