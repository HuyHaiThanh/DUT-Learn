"""RG1: outline section paths, retrieval-only context headers, backfill, scope with the flag."""

from dataclasses import replace
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from test_hybrid import retrieve as hybrid_retrieve
from test_ingest_worker import chunks_for
from test_ingest_worker import job as job  # noqa: F401
from test_materials import material_db as material_db  # noqa: F401
from test_retrieval import world as world  # noqa: F401
from test_tutor import tutor as tutor  # noqa: F401

from app.config import Settings
from app.courses.models import Class
from app.ingest.backfill_context import backfill_version
from app.ingest.chunk import ChunkDraft, chunk_document
from app.ingest.context import (
    LIMIT,
    context_passage,
    header,
    heading_offsets,
    join_path,
    lexical_text,
    section_paths,
)
from app.ingest.extract import Document, Line, OutlineEntry, Page, extract_text
from app.main import app
from app.materials.models import Chunk
from app.materials.storage import LocalStorage
from app.rag import retriever as module
from app.rag.bm25 import cache
from app.rag.embedder import FakeEmbedder
from app.rag.retriever import DenseRetriever, HybridRetriever, config_label
from app.tutor.router import tutor_retriever

CTX = Settings(chunk_context=True)


def draft(page: int, start: int, text: str = "x") -> ChunkDraft:
    return ChunkDraft("text", page, page, str(page + 1), start, start + len(text), text, 3)


def page(index: int, text: str) -> Page:
    return Page(index=index, label=str(index + 1), lines=[Line(t) for t in text.split("\n")])


def test_two_headings_on_one_page_split_the_page():
    pages = [
        page(0, "Mở đầu\nChương 1. Biến\nNội dung biến.\n1.1 Hằng số\nNội dung hằng."),
        page(1, "Tiếp theo của hằng số."),
    ]
    outline = [OutlineEntry(1, "Chương 1. Biến", 0), OutlineEntry(2, "1.1 Hằng số", 0)]
    document = Document(pages, outline=outline)
    text = pages[0].text
    drafts = [
        draft(0, 0),  # before the first heading
        draft(0, text.index("Nội dung biến")),
        draft(0, text.index("Nội dung hằng")),
        draft(1, 0),
    ]
    assert section_paths(document, drafts) == [
        [],
        ["Chương 1. Biến"],
        ["Chương 1. Biến", "1.1 Hằng số"],
        ["Chương 1. Biến", "1.1 Hằng số"],
    ]


def test_three_levels_case_and_spacing_and_missing_title():
    pages = [page(0, "CHƯƠNG  II\nPhần A\nMục 1\nthân"), page(1, "trang hai"), page(2, "ba")]
    outline = [
        OutlineEntry(1, "Chương II", 0),
        OutlineEntry(2, "Phần A", 0),
        OutlineEntry(3, "Mục 1", 0),
        OutlineEntry(2, "Phần không có trong văn bản", 2),
    ]
    document = Document(pages, outline=outline)
    paths = section_paths(document, [draft(0, pages[0].text.index("thân")), draft(2, 0)])
    assert paths == [["Chương II", "Phần A", "Mục 1"], ["Chương II", "Phần không có trong văn bản"]]
    assert section_paths(Document(pages), [draft(0, 0)]) == [[]]


def test_heading_not_found_keeps_outline_order_on_its_page():
    pages = [page(0, "Mục A\nthân A\nthân B")]
    outline = [OutlineEntry(1, "Mục A", 0), OutlineEntry(1, "Mục B (tiêu đề khác)", 0)]
    paths = section_paths(Document(pages, outline=outline), [draft(0, 10)])
    # B cannot be located: it keeps A's offset and, coming later in the outline, wins.
    assert paths == [["Mục B (tiêu đề khác)"]]


def test_glued_number_mentions_and_running_headers_are_not_the_heading():
    running = "Chương 2. Mảng"
    pages = [
        page(0, f"{running} 10\nxem mục 1.1 Hằng số ở dưới\ncuối 1.0\n## 1.1Hằng số\nthân hằng"),
        page(1, f"{running} 11\n{running}\nthân mảng"),
        page(2, f"{running} 12\ntiếp"),
    ]
    outline = [
        OutlineEntry(1, "1.0 Mở đầu", 0),
        OutlineEntry(2, "1.1 Hằng số", 0),
        OutlineEntry(1, "Chương 2. Mảng", 1),
    ]
    document = Document(pages, outline=outline)
    first, second = pages[0].text, pages[1].text
    offsets = heading_offsets(document)
    # The glued "1.1Hằng số" line is found (after its "## " marker), past the mention.
    assert offsets[1] == first.index("## 1.1Hằng số")
    # The running header (first line of three pages) is skipped for the real heading.
    assert offsets[2] == second.index(f"\n{running}\n") + 1
    paths = section_paths(
        document,
        [draft(0, first.index("cuối 1.0")), draft(1, 0), draft(1, second.index("thân mảng"))],
    )
    # The outline omits the printed number; a later body line starting with the title
    # does not win over the numbered heading line.
    numbered = Document(
        [page(0, "đầu\n1.1 Hằng số\nHằng số là giá trị\n1.2 Biến\nthân")],
        outline=[OutlineEntry(2, "Hằng số", 0), OutlineEntry(2, "Biến", 0)],
    )
    body = numbered.pages[0].text
    assert heading_offsets(numbered) == [body.index("1.1 Hằng"), body.index("1.2 Biến")]
    # A titled page that also repeats as a running header elsewhere keeps its own
    # heading when no later line holds the title alone ("Bài tập 1." is not alone).
    pages5 = [page(0, "Bài tập\nx"), page(1, "Bài tập\ny"), page(2, "Bài tập\nBài tập 1.\nz")]
    titled = Document(pages5, outline=[OutlineEntry(1, "Bài tập", 2)])
    assert heading_offsets(titled) == [0]
    # A heading that opens each page it starts on is not a running header.
    exercises = [page(i, f"Bài tập\nbài {i}") for i in range(3)]
    marked = Document(exercises, outline=[OutlineEntry(1, "Bài tập", i) for i in range(3)])
    assert heading_offsets(marked) == [0, 0, 0]
    assert paths == [
        ["1.0 Mở đầu"],  # not yet 1.1: the mention in the text is not the heading
        ["1.0 Mở đầu", "1.1 Hằng số"],  # running header above the real chapter heading
        ["Chương 2. Mảng"],
    ]


def test_header_is_trimmed_to_the_token_limit():
    embedder = FakeEmbedder()  # whitespace tokens + 2 specials; "passage:" is one more
    title, path = "Giáo trình", ["Chương VII", "Mục 3 con trỏ"]
    assert header(title, path, "ngắn", embedder) == "Giáo trình › Chương VII › Mục 3 con trỏ"
    body = " ".join(["từ"] * (LIMIT - 3 - 4))  # leaves room for four header tokens
    trimmed = header(title, path, body, embedder)
    assert trimmed == "Mục 3 con trỏ"
    full = " ".join(["từ"] * (LIMIT - 3))
    assert header(title, path, full, embedder) == ""
    assert context_passage(title, path, full, embedder) == full
    assert context_passage(title, [], "a", embedder) == "Giáo trình\na"
    assert join_path([]) is None and join_path(["A", "B"]) == "A › B"
    assert lexical_text(None, "t") == "t" and lexical_text("A › B", "t") == "A › B\nt"


def test_chunk_boundaries_do_not_change():
    data = "# Chương 1\nCon trỏ lưu địa chỉ. " * 40
    document = extract_text(data.encode())
    first = chunk_document(document, FakeEmbedder())
    second = chunk_document(document, FakeEmbedder())
    assert first == second
    paths = section_paths(document, first)
    assert all(path == ["Chương 1"] for path in paths[1:])


@pytest.fixture
def outlined(db_client, material_db, tmp_path, test_engine):  # noqa: F811
    from test_materials import account, upload

    from app.ingest.worker import IngestWorker

    account(db_client, material_db)
    content = "# Chương 1. Biến\nBiến lưu giá trị.\n## 1.1 Hằng\nHằng không đổi.\n".encode()
    result = upload(db_client, material_db, "outline.md", content)
    assert result.status_code == 201, result.text
    version_id = UUID(result.json()["version"]["id"])
    storage = LocalStorage(tmp_path)
    worker = IngestWorker(sessionmaker(test_engine), storage, FakeEmbedder())
    assert worker.process(version_id)
    return version_id, storage, sessionmaker(test_engine)


def test_worker_stores_paths_and_both_embeddings(outlined, material_db):  # noqa: F811
    version_id, _, _ = outlined
    chunks = chunks_for(material_db, version_id)
    assert chunks and all(c.embedding_ctx is not None for c in chunks)
    assert chunks[-1].section_path in {"Chương 1. Biến › 1.1 Hằng", "Chương 1. Biến"}
    assert any(list(c.embedding) != list(c.embedding_ctx) for c in chunks)


def test_backfill_fills_only_context_columns(outlined, material_db):  # noqa: F811
    version_id, storage, factory = outlined
    before = chunks_for(material_db, version_id)
    snapshot = {c.id: (list(c.embedding), c.text, c.char_start, c.section_path) for c in before}
    for chunk in before:
        chunk.section_path, chunk.embedding_ctx = None, None
    material_db.commit()
    classroom = material_db.scalar(select(Class).order_by(Class.created_at.desc()))
    epoch = material_db.scalar(select(Class.content_version).where(Class.id == classroom.id))
    outcome = backfill_version(factory, storage, FakeEmbedder(), version_id)
    assert (outcome.code, outcome.chunks) == ("ok", len(before))
    after = chunks_for(material_db, version_id)
    assert {c.id for c in after} == set(snapshot)
    for chunk in after:
        embedding, text, start, path = snapshot[chunk.id]
        assert (list(chunk.embedding), chunk.text, chunk.char_start) == (embedding, text, start)
        assert chunk.section_path == path and chunk.embedding_ctx is not None
    material_db.expire_all()
    assert material_db.scalar(select(Class.content_version).where(Class.id == classroom.id)) > epoch


def test_backfill_refuses_when_stored_chunks_differ(outlined, material_db):  # noqa: F811
    version_id, storage, factory = outlined
    chunk = chunks_for(material_db, version_id)[0]
    chunk.text, chunk.section_path, chunk.embedding_ctx = "sửa tay", None, None
    material_db.commit()
    assert backfill_version(factory, storage, FakeEmbedder(), version_id).code == "chunk_mismatch"
    assert all(c.embedding_ctx is None for c in chunks_for(material_db, version_id)[:1])


@pytest.mark.parametrize("retriever", ["dense", "hybrid"])
@pytest.mark.parametrize(
    "scenario",
    [
        "published",
        "other_class",
        "lecturers",
        "superseded",
        "revoked",
        "closed",
        "outsider",
        "admin",
        "role_mismatch",
    ],
)
def test_scope_is_unchanged_with_context(world, retriever, scenario):  # noqa: F811
    db, users, classes, material = world
    mat, version, chunk = material()
    chunk.text, chunk.section_path = "needle", "Chương needle"
    chunk.embedding_ctx = list(chunk.embedding)
    if scenario == "other_class":
        mat.class_id = classes[1].id
    if scenario == "lecturers":
        mat.visibility = "lecturers"
    if scenario in {"superseded", "revoked"}:
        version.status = scenario
    if scenario == "closed":
        classes[0].status = "closed"
    db.flush()
    cls = DenseRetriever if retriever == "dense" else HybridRetriever
    user = users[2] if scenario == "outsider" else users[3] if scenario == "admin" else users[0]
    result = cls(FakeEmbedder(), CTX).retrieve(
        db,
        user=user,
        class_id=classes[0].id,
        query="needle",
        k=10,
        asker_role="lecturer" if scenario == "role_mismatch" else None,
    )
    assert result.chunk_context and config_label(result) == f"{retriever}+ctx"
    assert [h.chunk_id for h in result.hits] == ([chunk.id] if scenario == "published" else [])


def test_context_flag_has_its_own_bm25_index(world):  # noqa: F811
    db, users, classes, material = world
    _, _, chunk = material()
    chunk.text, chunk.section_path = "nội dung", "Chương needle"
    db.flush()
    plain = hybrid_retrieve(world)
    with_context = HybridRetriever(FakeEmbedder(), CTX).retrieve(
        db, user=users[0], class_id=classes[0].id, query="needle", k=10
    )
    assert plain.hits and plain.hits[0].bm25_score is None  # path not indexed without the flag
    assert with_context.hits[0].bm25_score is not None
    keys = {key[2] for key in cache.entries if key[0] == classes[0].id}
    assert {"student", "student+ctx"} <= keys


def test_lecturer_context_index_is_not_served_to_students(world):  # noqa: F811
    db, users, classes, material = world
    _, _, public = material()
    _, _, private = material(visibility="lecturers")
    public.text, public.section_path = "nội dung", "Chương chung"
    private.text, private.section_path = "nội dung", "Chương needle"
    db.flush()
    retriever = HybridRetriever(FakeEmbedder(), CTX)
    lecturer = retriever.retrieve(db, user=users[1], class_id=classes[0].id, query="needle", k=10)
    assert private.id in {h.chunk_id for h in lecturer.hits}
    student = retriever.retrieve(db, user=users[0], class_id=classes[0].id, query="needle", k=10)
    assert private.id not in {h.chunk_id for h in student.hits}
    assert all(h.bm25_score is None for h in student.hits)  # no lexical match from the path
    keys = {key[2] for key in cache.entries if key[0] == classes[0].id}
    assert {"lecturer+ctx", "student+ctx"} <= keys


def test_missing_context_vector_falls_back_to_plain_embedding(world):  # noqa: F811
    db, users, classes, material = world
    _, _, chunk = material(score=0.6)
    assert chunk.embedding_ctx is None
    plain = DenseRetriever(FakeEmbedder()).retrieve(
        db, user=users[0], class_id=classes[0].id, query="needle", k=5
    )
    context = DenseRetriever(FakeEmbedder(), CTX).retrieve(
        db, user=users[0], class_id=classes[0].id, query="needle", k=5
    )
    assert context.hits[0].cosine == pytest.approx(plain.hits[0].cosine)


def test_tutor_reports_context_configuration(tutor, monkeypatch):  # noqa: F811
    tutor.settings.retriever = "hybrid"
    tutor.settings.chunk_context = True
    monkeypatch.setattr(module, "get_embedder", lambda settings: FakeEmbedder())
    app.dependency_overrides.pop(tutor_retriever)
    response = tutor.post()
    assert response.status_code == 200, response.text
    assert response.json()["retriever"] == "hybrid+ctx"


def test_config_label():
    base = module.RetrievalResult([], "dense", None, {})
    assert config_label(base) == "dense"
    assert config_label(replace(base, retriever="hybrid", chunk_context=True)) == "hybrid+ctx"
    assert Chunk.__table__.c.embedding_ctx.nullable
