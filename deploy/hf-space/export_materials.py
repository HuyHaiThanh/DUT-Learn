"""Export licensed current student materials; run with uv from services/api.

This packaging allowlist is separate from retrieval's scoped_chunks boundary.
Stop source writes during packaging, as with backup creation.
"""

from __future__ import annotations

import argparse
import shutil
import stat
import sys
from pathlib import Path

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Connection

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))
from app.config import Settings  # noqa: E402
from app.ops.backup import BackupError, safe_member  # noqa: E402


def export_materials(connection: Connection, data_dir: Path, out: Path, classes: list[str]) -> None:
    query = """
        SELECT m.title, m.license_note, v.storage_key
        FROM materials m
        JOIN material_versions v ON v.id = m.active_version_id AND v.material_id = m.id
        JOIN classes c ON c.id = m.class_id
        WHERE v.status = 'published' AND m.visibility = 'students' AND c.status = 'open'
    """
    if classes:
        query += " AND CAST(c.id AS text) IN :classes"
    statement = text(query + " ORDER BY m.title, v.storage_key")
    if classes:
        statement = statement.bindparams(bindparam("classes", expanding=True))
    rows = connection.execute(statement, {"classes": classes} if classes else {}).mappings().all()
    source_root = (data_dir / "materials").resolve()
    files = []
    # Validate the complete allowlist before copying any source bytes.
    for row in rows:
        if not row["license_note"] or not row["license_note"].strip():
            raise BackupError(f"Học liệu thiếu giấy phép: {row['title']}")
        relative = safe_member(row["storage_key"])
        if len(relative.parts) < 2 or relative.parts[0] != "materials":
            raise BackupError("Đường dẫn học liệu không nằm trong materials/.")
        source = data_dir / relative
        if (
            not source.resolve().is_relative_to(source_root)
            or not source.is_file()
            or any(
                p.is_symlink()
                or bool(
                    getattr(p.lstat(), "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                )
                for p in (source, *source.parents)
            )
        ):
            raise BackupError("Tệp học liệu không tồn tại hoặc chứa liên kết không an toàn.")
        destination = out / relative
        if not destination.resolve().is_relative_to(out.resolve()):
            raise BackupError("Đường dẫn xuất không an toàn.")
        files.append((source, destination, row))
    (out / "materials").mkdir(parents=True, exist_ok=True)
    for source, destination, row in files:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        print(f"Đã chép: {row['title']} | {row['license_note']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Xuất học liệu được phép cho demo")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--classes", nargs="+", default=[])
    args = parser.parse_args()
    settings = Settings()
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            export_materials(connection, settings.data_dir.resolve(), args.out, args.classes)
        return 0
    except BackupError as error:
        print(f"Lỗi: {error}", file=sys.stderr)
    except Exception:
        # Never echo database URLs, credentials or connection diagnostics.
        print("Lỗi: không thể xuất học liệu; kiểm tra DB, cấu hình và quyền.", file=sys.stderr)
    finally:
        engine.dispose()
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
