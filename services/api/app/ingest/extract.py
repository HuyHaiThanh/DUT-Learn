"""Page text is the canonical NFC text used by chunk character offsets."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import pymupdf
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ExtractSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DUT_", env_file=".env", extra="ignore")
    space_gap_ratio: float = Field(default=0.15, ge=0)


@dataclass
class Line:
    text: str
    start: int = 0
    end: int = 0
    is_code: bool = False
    code_block_id: str | None = None


@dataclass
class Page:
    index: int
    label: str
    lines: list[Line]
    text: str = ""

    def __post_init__(self) -> None:
        offset = 0
        for line in self.lines:
            # RV93: some PDFs map a glyph to NUL, which PostgreSQL text cannot store.
            line.text = unicodedata.normalize("NFC", line.text.replace("\x00", ""))
            line.start = offset
            line.end = offset + len(line.text)
            offset = line.end + 1
        self.text = "\n".join(line.text for line in self.lines)


@dataclass
class OutlineEntry:
    """A heading of the material's own table of contents (PDF outline or Markdown heading)."""

    level: int
    title: str
    page_index: int


@dataclass
class Document:
    pages: list[Page]
    glued_tokens_before: int = 0
    glued_tokens_after: int = 0
    reading_order_warnings: list[int] = field(default_factory=list)
    outline: list[OutlineEntry] = field(default_factory=list)


_OUTLINE_LIMIT = 500
_MD_HEADING = re.compile(r"^(#{1,3})[ \t]+(.+?)[ \t#]*$")


# "Phần I.Tổng quan" in the demo PDF's bookmarks: a space after the heading's own number.
_HEADING_NUMBER = re.compile(
    r"^((?:phần|chương|bài|mục)\s+(?:[ivxlc]+|\d+)\.)(?=[^\W\d_])", re.IGNORECASE
)


def _outline_title(value: str) -> str:
    title = unicodedata.normalize("NFC", " ".join(value.replace("\x00", "").split()))
    return _HEADING_NUMBER.sub(r"\1 ", title)[:200]


_GLUED = re.compile(r"[ảẳẩẻểỉỏổởủửỷãẵẫẽễĩõỗỡũữỹ][bdđfjklqrsvwxz]", re.IGNORECASE)
_C_KEYWORD = re.compile(
    r"^\s*(?:#|(?:int|char|float|double|long|short|unsigned|signed|void|struct|typedef|"
    r"const|static|extern|enum|union|volatile|for|while|do|if|else|switch|case|default|"
    r"return|break|continue)\b)"
)
_C_CALL = re.compile(r"\b[A-Za-z_][A-Za-z_0-9]*\s*\([^)]*\)")
_FOOTER = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")
_C_STRING = re.compile(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' """, re.VERBOSE)


def _c_signal(text: str) -> bool:
    if any(marker in text for marker in (";", "{", "}", "/*", "*/", "//")):
        return True
    # Accented Vietnamese explanations can contain keywords and calls, e.g. max(a, b).
    if any(char.isalpha() and not char.isascii() for char in text):
        return False
    return bool(_C_KEYWORD.search(text) or _C_CALL.search(text))


def _comment_continues(text: str, in_comment: bool) -> bool:
    # Quoted comment markers and // comments must not open a multiline comment.
    for marker in re.finditer(r"/\*|\*/|//", _C_STRING.sub("", text)):
        if marker[0] == "//" and not in_comment:
            break
        if marker[0] == "/*":
            in_comment = True
        elif marker[0] == "*/":
            in_comment = False
    return in_comment


def glued_tokens(text: str) -> int:
    return len(_GLUED.findall(unicodedata.normalize("NFC", text)))


def _column_band_split(
    blocks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """One XY-cut step: (leading bands, ordered parts, trailing bands in reading order).

    Parts is either two groups still to order, or one group that is already final.
    """
    leading: list[dict[str, Any]] = []
    trailing: list[dict[str, Any]] = []
    by_y = sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    # Preserve heading-first precedence and recompute width after every band.
    while len(by_y) >= 2:
        width = max(b["bbox"][2] for b in by_y) - min(b["bbox"][0] for b in by_y)
        first, last = by_y[0], by_y[-1]
        if first["bbox"][2] - first["bbox"][0] > 0.7 * width and (
            first["bbox"][3] <= min(b["bbox"][1] for b in by_y[1:]) + 2
        ):
            leading.append(first)
            by_y = by_y[1:]
        elif last["bbox"][2] - last["bbox"][0] > 0.7 * width and (
            last["bbox"][1] >= max(b["bbox"][3] for b in by_y[:-1]) - 2
        ):
            trailing.append(last)
            by_y = by_y[:-1]
        else:
            break
    if len(by_y) >= 2:
        for axis in (0, 1):
            ordered = sorted(by_y, key=lambda b: b["bbox"][axis])
            edge = ordered[0]["bbox"][axis + 2]
            for i in range(1, len(ordered)):
                if ordered[i]["bbox"][axis] > edge + 2:
                    return leading, [ordered[:i], ordered[i:]], trailing[::-1]
                edge = max(edge, ordered[i]["bbox"][axis + 2])
    return leading, [by_y], trailing[::-1]


def _column_order(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """XY cut: whole columns before moving right; headers form bands.

    Uses an explicit stack, so pages with thousands of blocks cannot exceed
    Python's recursion limit.
    """
    result: list[dict[str, Any]] = []
    # Items are ("order", group) to split further or ("emit", blocks) to output.
    stack: list[tuple[str, list[dict[str, Any]]]] = [("order", blocks)]
    while stack:
        kind, group = stack.pop()
        if kind == "emit":
            result.extend(group)
            continue
        leading, parts, trailing = _column_band_split(group)
        stack.append(("emit", trailing))
        if len(parts) == 2:
            stack.append(("order", parts[1]))
            stack.append(("order", parts[0]))
        else:
            stack.append(("emit", parts[0]))
        stack.append(("emit", leading))
    return result


def _overlap_warning(blocks: list[dict[str, Any]]) -> bool:
    for i, first in enumerate(blocks):
        a = first["bbox"]
        for second in blocks[i + 1 :]:
            b = second["bbox"]
            if min(a[2], b[2]) - max(a[0], b[0]) > 2 and (min(a[3], b[3]) - max(a[1], b[1]) > 2):
                return True
    return False


# Page counters such as "12/199" sit in the header/footer band; the same text in the
# body (a fraction on its own line) is content and must be kept.
_COUNTER_BAND = 0.1


def _is_page_counter(text: str, bbox: Sequence[float], page: Any) -> bool:
    if not _FOOTER.fullmatch(text):
        return False
    # rawdict boxes are unrotated; compare in the rotated page as displayed.
    box = pymupdf.Rect(bbox) * page.rotation_matrix  # type: ignore[no-untyped-call]
    height = float(page.rect.height)
    if height <= 0:
        return False
    return bool(box.y1 <= height * _COUNTER_BAND or box.y0 >= height * (1 - _COUNTER_BAND))


# Symbol and Wingdings glyphs reach the text layer as U+F020-U+F0FF (0xF000 + the font's own
# code). Decode them one character for one, so offsets keep their meaning. Adobe Symbol
# encoding, limited to codes whose meaning is unambiguous in lecture slides.
_SYMBOL = dict(
    zip(
        b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖαβχδεφγηιϕκλμνοπθρστυϖωξψζ",
        strict=True,
    )
)
_SYMBOL.update(
    {
        0x22: "∀", 0x24: "∃", 0x27: "∋", 0x2A: "∗", 0x2D: "−", 0x40: "≅", 0x5E: "⊥",
        0xA2: "′", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑", 0xAE: "→",
        0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×", 0xB5: "∝",
        0xB6: "∂", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xBC: "…",
        0xC4: "⊗", 0xC5: "⊕", 0xC6: "∅", 0xC7: "∩", 0xC8: "∪", 0xC9: "⊃", 0xCA: "⊇",
        0xCB: "⊄", 0xCC: "⊂", 0xCD: "⊆", 0xCE: "∈", 0xCF: "∉", 0xD0: "∠", 0xD1: "∇",
        0xD5: "∏", 0xD6: "√", 0xD7: "⋅", 0xD8: "¬", 0xD9: "∧", 0xDA: "∨", 0xDB: "⇔",
        0xDC: "⇐", 0xDD: "⇑", 0xDE: "⇒", 0xDF: "⇓", 0xE0: "◊", 0xE1: "〈", 0xE5: "∑",
        0xE6: "⎛", 0xE7: "⎜", 0xE8: "⎝", 0xE9: "⎡", 0xEA: "⎢", 0xEB: "⎣", 0xEC: "⎧",
        0xED: "⎨", 0xEE: "⎩", 0xEF: "⎪", 0xF1: "〉", 0xF2: "∫", 0xF6: "⎞", 0xF7: "⎟",
        0xF8: "⎠", 0xF9: "⎤", 0xFA: "⎥", 0xFB: "⎦", 0xFC: "⎫", 0xFD: "⎬", 0xFE: "⎭",
    }
)  # fmt: skip
# Wingdings fonts are decorations: arrows stay arrows, a tick stays a tick, the rest are bullets.
_DINGBAT = {0xE0: "→", 0xE8: "→", 0xFC: "✓"}
# Vietnamese text set with a broken font map: U+01A2/U+01A3 (Latin "Oi") instead of Ư/ư.
_VIETNAMESE_FIX = {"Ƣ": "Ư", "ƣ": "ư"}


# RV87: LibreOffice without the Symbol/Wingdings fonts (the Linux image) draws both with
# OpenSymbol and keeps the private code, so the font no longer says which table applies.
# Wingdings codes used as list bullets, read as bullets only where a bullet stands: first
# on the line. Everything else is read with the Symbol table (≠, ≥, ∈, Greek…).
_BULLET_CODES = frozenset({0x6C, 0x6E, 0x70, 0x71, 0x75, 0x76, 0x9F, 0xA7, 0xA8, 0xD8})


def _decode_glyph(value: str, font: str, line_start: bool = False) -> str:
    if value in _VIETNAMESE_FIX:
        return _VIETNAMESE_FIX[value]
    code = ord(value) - 0xF000 if len(value) == 1 else -1
    if not 0x20 <= code <= 0xFF:
        return value
    family = re.sub(r"^[A-Z]{6}\+", "", font).lower()
    if family.startswith("symbol"):
        # Symbol keeps ASCII digits and punctuation at their ASCII codes.
        return _SYMBOL.get(code, chr(code) if code < 0x7F else value)
    if family.startswith(("wingdings", "webdings")):
        return _DINGBAT.get(code, "•")
    if family.startswith("opensymbol"):
        if line_start and (code in _BULLET_CODES or code in _DINGBAT):
            return _DINGBAT.get(code, "•")
        return _SYMBOL.get(code, chr(code) if code < 0x7F else value)
    return value  # An unknown font's private glyph: keep it rather than guess.


_BULLET_ONLY = re.compile(r"\s*[•◦▪▫‣⁃∙·○●■□◆◇➢➤►▶▸▹✓✔\-–—]\s*")


def _pdf_line(raw: dict[str, Any], ratio: float) -> tuple[Line, str]:
    restored: list[str] = []
    original: list[str] = []
    previous: dict[str, Any] | None = None
    mono = total = 0
    for span in raw["spans"]:
        is_mono = bool(span["flags"] & 8) or bool(
            re.search("Courier|Mono|Consol", span["font"], re.IGNORECASE)
        )
        for char in span["chars"]:
            original.append(char["c"])
            value = _decode_glyph(char["c"], span["font"], line_start=total == 0)
            if (
                previous is not None
                and restored
                and not restored[-1].isspace()
                and (
                    not value.isspace()
                    and char["bbox"][0] - previous["bbox"][2] > ratio * span["size"]
                )
            ):
                restored.append(" ")
            restored.append(value)
            if not value.isspace():
                total += 1
                mono += is_mono
            previous = char
    return Line("".join(restored), is_code=bool(total and mono > total / 2)), "".join(original)


def _mark_pdf_code(pages: list[Page]) -> None:
    lines = [line for page in pages for line in page.lines]
    candidates = []
    in_comment = False
    for line in lines:
        candidate = line.is_code or in_comment or _c_signal(line.text)
        candidates.append(candidate)
        if candidate:
            in_comment = _comment_continues(line.text, in_comment)
    run: list[Line] = []
    # Look ahead over blank lines; a weak signature/loop can start a run when
    # followed by another C line. Keep comment bodies and all C signals in that run.
    sentinel = Line("")
    for line, candidate in zip([*lines, sentinel], [*candidates, False], strict=True):
        if candidate or (run and not line.text.strip() and line is not sentinel):
            run.append(line)
        else:
            while run and not run[-1].text.strip():
                run.pop()
            if sum(bool(item.text.strip()) for item in run) >= 2 or any(
                item.is_code for item in run
            ):
                for item in run:
                    item.is_code = True
            run = []
    block = 0
    in_code = False
    for line in lines:
        if line.is_code:
            if not in_code:
                block += 1
            line.code_block_id = f"pdf-code-{block}"
        in_code = line.is_code


class UnreadableMaterial(ValueError):
    """A known reason a file cannot be used; the text is fixed and safe to show the lecturer."""


def extract_pdf(data: bytes, *, gap_ratio: float | None = None) -> Document:
    if not data.startswith(b"%PDF"):
        raise ValueError("Tệp PDF không hợp lệ.")
    ratio = ExtractSettings().space_gap_ratio if gap_ratio is None else gap_ratio
    pages: list[Page] = []
    before = 0
    warnings: list[int] = []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass:
            raise UnreadableMaterial(
                "PDF được đặt mật khẩu. Hãy bỏ mật khẩu (hoặc in lại thành PDF) rồi tải lên."
            )
        for index, page in enumerate(pdf):
            # Disable MuPDF's synthetic spaces: measure gaps ourselves, retaining real spaces.
            raw = page.get_text(
                "rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT | pymupdf.TEXT_INHIBIT_SPACES
            )
            # MuPDF can group two distant columns on the same baseline into one block.
            # Preserve its lines, but allow the column cut to separate such a block.
            blocks = [
                {"bbox": line["bbox"], "lines": [line]}
                for block in raw["blocks"]
                if block["type"] == 0
                for line in block["lines"]
            ]
            if _overlap_warning(blocks):
                warnings.append(index)
            lines = []
            for block in _column_order(blocks):
                for raw_line in block["lines"]:
                    line, original = _pdf_line(raw_line, ratio)
                    if _is_page_counter(line.text, raw_line["bbox"], page):
                        continue  # Filter before Page calculates canonical character offsets.
                    if _BULLET_ONLY.fullmatch(line.text):
                        # Slides converted to PDF put each list bullet on its own line;
                        # an empty "•" line carries nothing for the reader or retrieval.
                        continue
                    before += glued_tokens(original)
                    lines.append(line)
            pages.append(Page(index, page.get_label() or str(index + 1), lines))
        # Entries without a target page (-1) or outside the file are dropped, not guessed.
        # The outline is optional: a malformed bookmark tree must not fail the version.
        try:
            toc = pdf.get_toc(simple=True)
        except Exception:
            toc = []
        outline = [
            OutlineEntry(level, _outline_title(title), number - 1)
            for level, title, number, *_ in toc
            if 1 <= number <= len(pages) and _outline_title(title)
        ][:_OUTLINE_LIMIT]
    _mark_pdf_code(pages)
    return Document(pages, before, sum(glued_tokens(p.text) for p in pages), warnings, outline)


def extract_text(data: bytes, *, page_chars: int = 3000) -> Document:
    text = (
        unicodedata.normalize("NFC", data.decode("utf-8-sig"))
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    if page_chars <= 0:
        raise ValueError("Kích thước trang phải dương.")
    # Prefer paragraph boundaries, with a line/word fallback for oversized paragraphs.
    parts: list[str] = []
    pagination_fenced = False
    while len(text) > page_chars:
        cut = text.rfind("\n\n", 0, page_chars + 1)
        if cut < page_chars // 2:
            cut = text.rfind("\n", 0, page_chars + 1)
        if cut < page_chars // 2:
            word_cut = text.rfind(" ", 0, page_chars + 1)
            in_code = pagination_fenced
            for value in text[: max(0, word_cut)].split("\n"):
                if re.match(r"^\s*```", value):
                    in_code = not in_code
            if not in_code:
                cut = word_cut
        if cut < 1:
            # Never cut a code line or a word silently; an oversized code line fails chunking.
            cut = text.find("\n", page_chars)
            if cut < 0:
                cut = len(text)
        for value in text[:cut].split("\n"):
            if re.match(r"^\s*```", value):
                pagination_fenced = not pagination_fenced
        parts.append(text[:cut])
        text = text[cut:]
        if text.startswith("\n"):
            text = text[1:]
    parts.append(text)
    pages = []
    outline: list[OutlineEntry] = []
    fenced = False
    block = 0
    for index, part in enumerate(parts):
        lines = []
        for value in part.split("\n"):
            fence = bool(re.match(r"^\s*```", value))
            if fence:
                fenced = not fenced
                if fenced:
                    block += 1
            # Markdown headings (# to ###) outside code fences; a C `#include` has no space.
            heading = None if fenced or fence else _MD_HEADING.match(value)
            if heading and _outline_title(heading.group(2)) and len(outline) < _OUTLINE_LIMIT:
                outline.append(
                    OutlineEntry(len(heading.group(1)), _outline_title(heading.group(2)), index)
                )
            lines.append(
                Line(
                    value,
                    is_code=fenced and not fence,
                    code_block_id=f"fence-{block}" if fenced and not fence else None,
                )
            )
        pages.append(Page(index, str(index + 1), lines))
    count = sum(glued_tokens(p.text) for p in pages)
    return Document(pages, count, count, outline=outline)
