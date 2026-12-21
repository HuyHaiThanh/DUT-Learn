"""RV86: Symbol/Wingdings glyphs and the broken Ư/ư font map in lecturer PDFs."""

from typing import Any

import pytest

from app.ingest.extract import _decode_glyph, _pdf_line


@pytest.mark.parametrize(
    ("char", "font", "expected"),
    [
        ("\uf051", "SymbolMT", "Θ"),  # Θ(n) in algorithm slides
        ("\uf057", "Symbol", "Ω"),
        ("\uf061", "Symbol", "α"),
        ("\uf0a3", "SymbolMT", "≤"),
        ("\uf0ce", "ABCDEF+SymbolMT", "∈"),  # subset prefix of an embedded font
        ("\uf0a5", "SymbolMT", "∞"),
        ("\uf02b", "SymbolMT", "+"),  # Symbol keeps ASCII punctuation at ASCII codes
        ("\uf033", "SymbolMT", "3"),
        ("\uf0e0", "Wingdings", "→"),  # "A → Z" in the compilers textbook
        ("\uf0fc", "Wingdings", "✓"),
        ("\uf0a2", "Wingdings2", "•"),
        ("\uf075", "Wingdings3", "•"),
        ("\uf06e", "Wingdings-Regular", "•"),
        ("\uf041", "CIDFont+F4", "\uf041"),  # unknown font: never guess
        ("\uf0ff", "SymbolMT", "\uf0ff"),  # unmapped Symbol code stays as it was
        ("ƣ", "Times New Roman,Bold", "ư"),
        ("Ƣ", "Arial", "Ư"),
        ("a", "SymbolMT", "a"),  # ordinary characters are untouched in any font
        ("ư", "SymbolMT", "ư"),
    ],
)
def test_decode_glyph(char: str, font: str, expected: str) -> None:
    assert _decode_glyph(char, font) == expected


def _span(text: str, font: str, x: float) -> dict[str, Any]:
    chars = [{"c": c, "bbox": (x + 6 * i, 0, x + 6 * i + 5, 10)} for i, c in enumerate(text)]
    return {"font": font, "flags": 0, "size": 10, "chars": chars}


def test_pdf_line_decodes_per_span_font_and_keeps_one_char_per_glyph() -> None:
    raw = {
        "spans": [
            _span("\uf075", "Wingdings3", 0),
            _span(" T(n) = ", "TrebuchetMS", 6),
            _span("\uf051", "SymbolMT", 54),
            _span("(n), ch", "TrebuchetMS", 60),
            _span("ƣ", "TimesNewRoman", 102),
            _span("ơng", "TimesNewRoman", 108),
        ]
    }
    line, original = _pdf_line(raw, 0.15)
    assert line.text == "• T(n) = Θ(n), chương"
    # The raw text keeps the PDF's glyphs (used for the glued-token statistic only).
    assert original == "\uf075 T(n) = \uf051(n), chƣơng"
    assert len(line.text) == len(original)


@pytest.mark.parametrize(
    "code,line_start,expected",
    [
        (0x70, True, "•"),  # Wingdings ◆ bullet drawn with OpenSymbol
        (0x6E, True, "•"),
        (0xE8, True, "→"),
        (0x70, False, "π"),  # mid-line: Symbol π
        (0xB9, True, "≠"),
        (0xB3, False, "≥"),
        (0xCE, False, "∈"),
        (0x3D, False, "="),
    ],
)
def test_opensymbol_fallback_from_libreoffice(code, line_start, expected):
    # RV87: LibreOffice in the Linux image has no Symbol/Wingdings and draws both with
    # OpenSymbol, keeping the private code.
    assert _decode_glyph(chr(0xF000 + code), "ABCDEF+OpenSymbol", line_start) == expected
