import hashlib
import logging
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from threading import Event, Thread
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.ingest.chunk import chunk_document
from app.ingest.context import context_passage, join_path, section_paths
from app.ingest.extract import UnreadableMaterial
from app.ingest.formats import OFFICE, OfficeConversionError, convert_office, extract_document
from app.ingest.quality import quality_report
from app.ingest.queue import wakeup
from app.materials.models import Chunk, Material, MaterialVersion
from app.materials.storage import LocalStorage, Storage
from app.rag.embedder import E5Embedder, Embedder

logger = logging.getLogger(__name__)

NO_TEXT = (
    "Tệp không có lớp chữ (thường là bản scan hoặc ảnh chụp). Hãy dùng bản PDF/Word/PowerPoint "
    "gốc có thể bôi đen được chữ."
)
INTERRUPTED = "Xử lý quá 30 phút hoặc bị gián đoạn, hãy xử lý lại."


def embed_all(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    """Embed passages in batches of 32 and reject malformed vectors."""
    vectors: list[list[float]] = []
    for offset in range(0, len(texts), 32):
        vectors.extend(embedder.embed_passages(texts[offset : offset + 32]))
    if len(vectors) != len(texts) or any(
        len(v) != 384
        or not all(math.isfinite(x) for x in v)
        or not math.isclose(sum(x * x for x in v), 1.0, abs_tol=1e-4)
        for v in vectors
    ):
        raise ValueError("Vector embedding không hợp lệ.")
    return vectors


class IngestWorker:
    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        storage: Storage | None = None,
        embedder: Embedder | None = None,
        *,
        poll_seconds: float = 30,
    ) -> None:
        self.session_factory = session_factory
        self.storage = storage if storage is not None else LocalStorage()
        self.embedder = embedder if embedder is not None else E5Embedder()
        self.poll_seconds = poll_seconds
        self._stop = Event()
        self._thread: Thread | None = None

    def _discard(self, key: str) -> None:
        """Delete a file no version points at; a failure only leaves an orphan behind."""
        try:
            self.storage.delete(key)
        except OSError:
            logger.warning("Could not delete unreferenced file %s", key)

    def recover_stale(self) -> int:
        with self.session_factory() as db, db.begin():
            claims = db.execute(
                select(MaterialVersion.id, MaterialVersion.processing_started_at).where(
                    MaterialVersion.status == "processing",
                    MaterialVersion.processing_started_at
                    < datetime.now(UTC) - timedelta(minutes=30),
                )
            ).all()
            recovered = 0
            for version_id, claimed_at in claims:
                changed = db.scalar(
                    update(MaterialVersion)
                    .where(
                        MaterialVersion.id == version_id,
                        MaterialVersion.status == "processing",
                        MaterialVersion.processing_started_at == claimed_at,
                    )
                    .values(status="failed", error=INTERRUPTED)
                    .returning(MaterialVersion.id)
                )
                if changed is not None:
                    db.execute(delete(Chunk).where(Chunk.version_id == version_id))
                    recovered += 1
        return recovered

    def claim(self, version_id: UUID) -> datetime | None:
        with self.session_factory() as db, db.begin():
            return db.scalar(
                update(MaterialVersion)
                .where(
                    MaterialVersion.id == version_id,
                    MaterialVersion.status.in_(["uploaded", "failed"]),
                )
                .values(status="processing", processing_started_at=func.now(), error=None)
                .returning(MaterialVersion.processing_started_at)
            )

    def process(self, version_id: UUID) -> bool:
        claimed_at = self.claim(version_id)
        if claimed_at is None:
            return False
        started = perf_counter()
        converted_key: str | None = None
        try:
            with self.session_factory() as db:
                version = db.get(MaterialVersion, version_id)
                if version is None:
                    return False  # Deleted after a superseded claim.
                material = db.get(Material, version.material_id)
                if material is None:
                    return False
                with self.storage.open(version.storage_key) as stream:
                    data = stream.read()
                if hashlib.sha256(data).hexdigest() != version.checksum_sha256:
                    raise ValueError("Mã kiểm tra tệp không khớp.")
                upload_key = version.storage_key
                title = material.title
            extension = PurePosixPath(upload_key).suffix.lower().lstrip(".")
            if extension in OFFICE:
                # RV87: the PDF becomes the version's file once the chunks are committed.
                data = convert_office(data, extension)
                # A name of its own per run: a stale claim cleaning up its PDF must never
                # delete the PDF a newer run of the same version committed.
                stem = PurePosixPath(upload_key).with_suffix("")
                converted_key = f"{stem}.{uuid4().hex[:12]}.pdf"
                self.storage.put(converted_key, data)
                extension = "pdf"
            document = extract_document(data, extension)
            drafts = chunk_document(document, self.embedder)
            if not drafts:
                raise UnreadableMaterial(NO_TEXT)
            paths = section_paths(document, drafts)
            vectors = embed_all(self.embedder, [draft.text for draft in drafts])
            # RG1: a second, retrieval-only embedding with the outline header.
            context_vectors = embed_all(
                self.embedder,
                [
                    context_passage(title, path, draft.text, self.embedder)
                    for draft, path in zip(drafts, paths, strict=True)
                ],
            )
            report = quality_report(
                document,
                drafts,
                getattr(self.embedder, "model_name", type(self.embedder).__name__),
                int((perf_counter() - started) * 1000),
            )
            with self.session_factory() as db, db.begin():
                version = db.scalar(
                    select(MaterialVersion)
                    .where(
                        MaterialVersion.id == version_id,
                        MaterialVersion.status == "processing",
                        MaterialVersion.processing_started_at == claimed_at,
                    )
                    .with_for_update()
                )
                if version is None:
                    if converted_key is not None:
                        self._discard(converted_key)
                    return False  # A recovery/revocation superseded this claim.
                db.execute(delete(Chunk).where(Chunk.version_id == version_id))
                for ordinal, (draft, vector, path, context_vector) in enumerate(
                    zip(drafts, vectors, paths, context_vectors, strict=True)
                ):
                    db.add(
                        Chunk(
                            version_id=version_id,
                            ordinal=ordinal,
                            embedding=vector,
                            section_path=join_path(path),
                            embedding_ctx=context_vector,
                            **vars(draft),
                        )
                    )
                version.page_count = len(document.pages)
                version.quality_report = report
                if converted_key is not None:
                    version.storage_key = converted_key
                    version.checksum_sha256 = hashlib.sha256(data).hexdigest()
                version.status = "ready"
                version.error = None
            if converted_key is not None:
                converted_key = None  # Committed: the PDF is the version's file from here on.
                self._discard(upload_key)
            logger.info(
                "Ingest ready version=%s pages=%d duration_ms=%d",
                version_id,
                len(document.pages),
                report["duration_ms"],
            )
            return True
        except Exception as error:
            if converted_key is not None:
                self._discard(converted_key)
            # Never persist exception strings: parsers/providers may include source content.
            # UnreadableMaterial is ours and carries only fixed sentences.
            with self.session_factory() as db, db.begin():
                changed = db.scalar(
                    update(MaterialVersion)
                    .where(
                        MaterialVersion.id == version_id,
                        MaterialVersion.status == "processing",
                        MaterialVersion.processing_started_at == claimed_at,
                    )
                    .values(
                        status="failed",
                        error=(
                            "Không chuyển được tệp PowerPoint/Word sang PDF. Hãy lưu tệp "
                            "thành PDF rồi tải lên."
                            if isinstance(error, OfficeConversionError)
                            else str(error)
                            if isinstance(error, UnreadableMaterial)
                            else "Không thể xử lý học liệu, hãy kiểm tra tệp và thử lại."
                        ),
                    )
                    .returning(MaterialVersion.id)
                )
                if changed is not None:
                    db.execute(delete(Chunk).where(Chunk.version_id == version_id))
            logger.warning("Ingest failed version=%s code=ingest_failed", version_id)
            return False

    def scan_once(self) -> None:
        self.recover_stale()
        with self.session_factory() as db:
            ids = db.scalars(
                select(MaterialVersion.id)
                .where(MaterialVersion.status == "uploaded")
                .order_by(MaterialVersion.created_at)
            ).all()
        for version_id in ids:
            if self._stop.is_set():
                break
            self.process(version_id)

    def _run(self) -> None:
        while not self._stop.is_set():
            wakeup.clear()
            try:
                self.scan_once()
            except Exception:
                logger.warning("Ingest scan failed code=ingest_scan_failed")
            wakeup.wait(self.poll_seconds)

    def start(self) -> None:
        if self._thread is not None:
            return
        self.recover_stale()
        self._stop.clear()
        self._thread = Thread(target=self._run, name="dut-ingest", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        wakeup.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
