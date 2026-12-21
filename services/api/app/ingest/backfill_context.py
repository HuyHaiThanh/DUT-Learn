"""Fill chunks.section_path and chunks.embedding_ctx for versions ingested before RG1.

  uv run python -m app.ingest.backfill_context --all
  uv run python -m app.ingest.backfill_context --version-id <UUID>

The source file is re-extracted and re-chunked; the result must match the stored chunks
field by field (ordinal, kind, pages, offsets, text), otherwise the version is skipped
and nothing is written for it. Only the two RG1 columns change: chunk ids, text, offsets
and the original embedding stay as they are, so stored citations remain valid. The class
content_version is bumped so cached BM25 indexes are rebuilt. Prints ids and codes only.
"""

import argparse
import hashlib
import sys
from collections.abc import Callable
from dataclasses import dataclass
from io import TextIOWrapper
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.courses.models import Class
from app.db import SessionLocal
from app.ingest.chunk import chunk_document
from app.ingest.context import context_passage, join_path, section_paths
from app.ingest.formats import extract_document
from app.ingest.worker import embed_all
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.publication import bump_content
from app.materials.storage import LocalStorage, Storage
from app.rag.embedder import E5Embedder, Embedder

FIELDS = ("kind", "page_index", "page_index_end", "char_start", "char_end", "text")


@dataclass(frozen=True)
class Outcome:
    version_id: UUID
    code: str
    chunks: int = 0


def backfill_version(
    session_factory: Callable[[], Session],
    storage: Storage,
    embedder: Embedder,
    version_id: UUID,
) -> Outcome:
    with session_factory() as db:
        version = db.get(MaterialVersion, version_id)
        if version is None:
            return Outcome(version_id, "not_found")
        material = db.get(Material, version.material_id)
        assert material is not None
        stored = list(
            db.scalars(select(Chunk).where(Chunk.version_id == version_id).order_by(Chunk.ordinal))
        )
        if not stored:
            return Outcome(version_id, "no_chunks")
        with storage.open(version.storage_key) as stream:
            data = stream.read()
        if hashlib.sha256(data).hexdigest() != version.checksum_sha256:
            return Outcome(version_id, "checksum_mismatch")
        title, material_id = material.title, material.id
        extension = PurePosixPath(version.storage_key).suffix.lower()[1:]
        class_id = material.class_id
        snapshot = [(c.id, c.ordinal, tuple(getattr(c, f) for f in FIELDS)) for c in stored]
    document = extract_document(data, extension)
    drafts = chunk_document(document, embedder)
    if len(drafts) != len(snapshot) or any(
        ordinal != i or fields != tuple(getattr(draft, f) for f in FIELDS)
        for i, (draft, (_, ordinal, fields)) in enumerate(zip(drafts, snapshot, strict=False))
    ):
        # Extraction or chunking changed since ingest: re-ingest instead of guessing.
        return Outcome(version_id, "chunk_mismatch")
    paths = section_paths(document, drafts)
    vectors = embed_all(
        embedder,
        [
            context_passage(title, path, draft.text, embedder)
            for draft, path in zip(drafts, paths, strict=True)
        ],
    )
    with session_factory() as db, db.begin():
        # Same order as publication (lock_publication_class): class NO KEY UPDATE before the
        # material, so an ask holding class SHARE then waiting on the material cannot deadlock.
        db.execute(select(Class.id).where(Class.id == class_id).with_for_update(key_share=True))
        locked = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
        if locked is None:
            return Outcome(version_id, "not_found")
        current = list(
            db.scalars(
                select(Chunk.id).where(Chunk.version_id == version_id).order_by(Chunk.ordinal)
            )
        )
        if current != [chunk_id for chunk_id, _, _ in snapshot]:
            return Outcome(version_id, "chunks_changed")
        for (chunk_id, _, _), path, vector in zip(snapshot, paths, vectors, strict=True):
            db.execute(
                update(Chunk)
                .where(Chunk.id == chunk_id)
                .values(section_path=join_path(path), embedding_ctx=vector)
            )
        bump_content(db, locked)
    return Outcome(version_id, "ok", len(snapshot))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--version-id", type=UUID)
    target.add_argument("--all", action="store_true", help="Mọi version ready/published")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        ids = (
            [args.version_id]
            if args.version_id
            else list(
                db.scalars(
                    select(MaterialVersion.id)
                    .where(MaterialVersion.status.in_(("ready", "published")))
                    .order_by(MaterialVersion.created_at)
                )
            )
        )
    storage, embedder = LocalStorage(), E5Embedder()
    failed = 0
    for version_id in ids:
        outcome = backfill_version(SessionLocal, storage, embedder, version_id)
        failed += outcome.code != "ok"
        print(f"version={outcome.version_id} code={outcome.code} chunks={outcome.chunks}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
