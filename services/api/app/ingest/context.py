"""Outline section paths for chunks and their retrieval-only context headers (RG1).

The outline gives each heading's start page only. A heading's character offset on that
page is found by matching its normalised title (whitespace ignored) against the
normalised page text, preferring a match that starts its line (after markers or a
section number) over a mention mid-line or a running page header; a heading that
cannot be found keeps the previous heading's offset on the same page, so headings of
one page stay in outline order. A chunk belongs to the last heading that
starts at or before the chunk's (page, char_start); its path is that heading's chain of
ancestors (nearest earlier heading of a lower level) from the outermost level inward.

The header is prepended only to the text that is embedded or BM25-indexed; chunk text,
offsets and citation excerpts never change.
"""

import re
import unicodedata
from collections.abc import Sequence

from app.ingest.chunk import ChunkDraft, passage_tokens
from app.ingest.extract import Document, OutlineEntry
from app.rag.embedder import Embedder

SEPARATOR = " › "
LIMIT = 512


def _fold(text: str) -> tuple[str, list[int]]:
    """Canonically decomposed, casefolded text without whitespace, with a map back to the
    index of the original character each output character came from. Whitespace is
    dropped, not collapsed, so "1.1Hằng số" in a page still matches the outline title
    "1.1 Hằng số" (RV72 inserts that space in titles only)."""
    out: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        if char.isspace():
            continue
        for piece in unicodedata.normalize("NFD", char).casefold():
            out.append(piece)
            origin.append(index)
    return "".join(out), origin


_MARKERS = " \t#*-•·>"
# A section number printed before a title the outline gives without it.
_NUMBERING = re.compile(r"(?:(?:phần|chương|bài|mục)\s*)?(?:[ivxlc]+|\d+)(?:\.\d+)*\.?")
_DIGITS = str.maketrans("", "", "0123456789")


def _first_line(text: str) -> tuple[int, str]:
    """Start offset and text of the first non-empty line."""
    start = 0
    for line in text.split("\n"):
        if line.strip():
            return start, line
        start += len(line) + 1
    return 0, ""


def _running_headers(document: Document) -> dict[int, int]:
    """Page -> offset of its first line when that line is a running header: the same line
    (page numbers aside) opens at least two pages that have no outline entry with that
    title. A heading that opens every page it starts on ("Bài tập") is not one."""
    firsts = {i: _first_line(page.text) for i, page in enumerate(document.pages)}
    keys = {i: _fold(line)[0].translate(_DIGITS) for i, (_, line) in firsts.items()}
    titled: dict[int, set[str]] = {}
    for entry in document.outline:
        titled.setdefault(entry.page_index, set()).add(_fold(entry.title)[0].translate(_DIGITS))
    counts: dict[str, int] = {}
    for i, key in keys.items():
        if key and key not in titled.get(i, set()):
            counts[key] = counts.get(key, 0) + 1
    return {i: firsts[i][0] for i, key in keys.items() if key and counts.get(key, 0) >= 2}


def heading_offsets(document: Document) -> list[int]:
    """Character offset of the line that starts each outline entry (outline order).

    Among the occurrences of a title after the previous heading of the same page, the
    first one that starts its line (only list/heading markers or a section number such
    as "1.1" or "Chương 2." before it) wins; when that line is a running header and the
    title also stands alone on a later line, the later line wins. With no such
    occurrence the first one is used; with none at all, the previous offset.
    """
    folded: dict[int, tuple[str, list[int]]] = {}
    running = _running_headers(document)
    offsets: list[int] = []
    last: dict[int, tuple[int, int]] = {}  # page -> (folded search start, original offset)
    for entry in document.outline:
        page = entry.page_index
        if page not in folded:
            folded[page] = _fold(document.pages[page].text)
        text, origin = folded[page]
        source = document.pages[page].text
        title = _fold(entry.title)[0]
        start, previous = last.get(page, (0, 0))
        first = -1
        anchored: list[tuple[int, int, bool]] = []  # (folded index, line start, whole line)
        found = text.find(title, start) if title else -1
        while found >= 0:
            if first < 0:
                first = found
            line_start = source.rfind("\n", 0, origin[found]) + 1
            prefix = source[line_start : origin[found]].strip(_MARKERS)
            if not prefix or _NUMBERING.fullmatch(prefix.casefold()):
                end = origin[found + len(title) - 1] + 1
                line_end = source.find("\n", end)
                rest = source[end : len(source) if line_end < 0 else line_end]
                anchored.append((found, line_start, not rest.strip(" \t.:")))
            found = text.find(title, found + 1)
        chosen = first
        if anchored:
            chosen = anchored[0][0]
            if anchored[0][1] == running.get(page):
                alone = [hit for hit in anchored[1:] if hit[2]]
                if alone:
                    chosen = alone[0][0]
        if chosen >= 0:
            # A chunk that starts at the heading's line belongs to the heading.
            line_start = source.rfind("\n", 0, origin[chosen]) + 1
            offset = max(line_start, previous)
            last[page] = (chosen + len(title), offset)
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
