"""Outline section paths for chunks and their retrieval-only context headers (RG1).

The outline gives each heading's start page only. A heading's character offset on that
page is found by matching its normalised title against the normalised page text; a
heading that cannot be found keeps the previous heading's offset on the same page, so
headings of one page stay in outline order. A chunk belongs to the last heading that
starts at or before the chunk's (page, char_start); its path is that heading's chain of
ancestors (nearest earlier heading of a lower level) from the outermost level inward.

The header is prepended only to the text that is embedded or BM25-indexed; chunk text,
offsets and citation excerpts never change.
"""

import unicodedata
from collections.abc import Sequence

from app.ingest.chunk import ChunkDraft, passage_tokens
from app.ingest.extract import Document, OutlineEntry
from app.rag.embedder import Embedder

SEPARATOR = " › "
LIMIT = 512


def _fold(text: str) -> tuple[str, list[int]]:
    """Canonically decomposed, casefolded, whitespace-collapsed text with a map back to
    the index of the original character each output character came from."""
    out: list[str] = []
    origin: list[int] = []
    space = False
    for index, char in enumerate(text):
        if char.isspace():
            if out and not space:
                out.append(" ")
                origin.append(index)
            space = True
            continue
        space = False
        for piece in unicodedata.normalize("NFD", char).casefold():
            out.append(piece)
            origin.append(index)
    return "".join(out), origin


def heading_offsets(document: Document) -> list[int]:
    """Character offset of the line that starts each outline entry (outline order)."""
    folded = {}
    offsets: list[int] = []
    last: dict[int, tuple[int, int]] = {}  # page -> (folded search start, original offset)
    for entry in document.outline:
        page = entry.page_index
        if page not in folded:
            folded[page] = _fold(document.pages[page].text)
        text, origin = folded[page]
        title = _fold(entry.title)[0].strip()
        start, previous = last.get(page, (0, 0))
        found = text.find(title, start) if title else -1
        if found >= 0:
            # The heading starts its line ("# Chương 1", "1.1 Hằng số"): a chunk that
            # starts at that line belongs to the heading, not to the previous section.
            source = document.pages[page].text
            line_start = source.rfind("\n", 0, origin[found]) + 1
            offset = max(line_start, previous)
            last[page] = (found + len(title), offset)
        else:
            offset = previous
        offsets.append(offset)
    return offsets


def _ancestors(outline: Sequence[OutlineEntry], index: int) -> list[str]:
    path = [outline[index].title]
    level = outline[index].level
    for entry in reversed(outline[:index]):
        if entry.level < level:
            path.append(entry.title)
            level = entry.level
    return list(reversed(path))


def section_paths(document: Document, drafts: Sequence[ChunkDraft]) -> list[list[str]]:
    """The outline path of each draft, outermost level first; [] before the first heading."""
    outline = [entry for entry in document.outline if entry.title.strip()]
    if not outline:
        return [[] for _ in drafts]
    kept = Document(document.pages, outline=outline)
    offsets = heading_offsets(kept)
    starts = sorted(
        ((entry.page_index, offsets[i], i) for i, entry in enumerate(outline)),
    )
    result = []
    for draft in drafts:
        position = (draft.page_index, draft.char_start)
        current = None
        for page, offset, index in starts:
            if (page, offset) <= position:
                current = index
            else:
                break
        result.append([] if current is None else _ancestors(outline, current))
    return result


def join_path(path: Sequence[str]) -> str | None:
    return SEPARATOR.join(path) if path else None


def header(title: str, path: Sequence[str], text: str, embedder: Embedder) -> str:
    """The longest header that keeps "passage: header\\ntext" within the 512-token limit.

    Drops the outermost path levels first, then the material title, then the header.
    """
    candidates: list[list[str]] = [[title, *path[i:]] for i in range(len(path))]
    if path:
        candidates.append([path[-1]])
    candidates.append([title])
    for parts in candidates:
        value = SEPARATOR.join(p for p in parts if p.strip())
        if value and passage_tokens(embedder, f"{value}\n{text}") <= LIMIT:
            return value
    return ""


def context_passage(title: str, path: Sequence[str], text: str, embedder: Embedder) -> str:
    prefix = header(title, path, text, embedder)
    return f"{prefix}\n{text}" if prefix else text


def lexical_text(section_path: str | None, text: str) -> str:
    """BM25 document text with the section path (no title: it is the same on every chunk)."""
    return f"{section_path}\n{text}" if section_path else text
