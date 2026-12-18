"""Deterministic syntax filtering; semantic solution leakage requires human review."""

import re
from dataclasses import dataclass

from app.tutor.citations import code_spans

REMOVED = "(Đã lược bỏ đoạn mã — chế độ gợi ý không đưa mã hoàn chỉnh.)"
EMPTIED = (
    "Chế độ gợi ý không đưa lời giải hoàn chỉnh. Hãy hỏi cụ thể bước bạn đang vướng "
    "(ví dụ: điều kiện dừng, cách gọi lại hàm) để nhận gợi ý."
)
LABEL = re.compile(r"Gợi ý\s+\d+\s*:", re.IGNORECASE)
PREFIX = re.compile(r"^(?:(?:Gợi ý|Bước)\s+\d+\s*:|\d+[.)]|[-*])\s*", re.IGNORECASE)
STEP = re.compile(
    r"^\s*(?:\*\*)?(?:(?:Gợi ý|Bước)\s+\d+\b|\d+[.)])|^\s*(?:-|\*(?!\*))",
    re.IGNORECASE,
)
QUOTED = re.compile(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' """, re.VERBOSE)
# Vietnamese letters, including decomposed combining accents.
VIETNAMESE = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
ACCENTED = re.compile(f"[{VIETNAMESE}{VIETNAMESE.upper()}\u0300-\u036f]")
KEYWORD = re.compile(
    r"^(?:#include\b|def\s|return\b|for\s|while\s|if\s|elif\s|else\b|"
    r"(?:int|long|void|float|double|char|struct|import)\s|(?:print|printf|scanf)\(|"
    # Newer type names count only with declaration syntax, so English prose such as
    # "size_t represents the size" is not mistaken for code (Codex review of RV28).
    r"(?:bool|_Bool|size_t|unsigned|short|[A-Za-z_]\w*_t)\s+\**\s*[A-Za-z_]\w*\s*[=;(\[,])"
)
EXPRESSION = re.compile(r"^[A-Za-z_]\w*\s*(?:=(?!=).+|\(.*\)\s*;?)$")
SENTINEL = re.compile(r"[ \t]*\bKHONG_DU_CAN_CU\b[.:]?")
# C return types include bool/size_t and typedef'd *_t names (uint32_t), seen as gaps in RV27.
C_TYPE = r"(?:int|void|long|float|double|char|bool|_Bool|size_t|unsigned|short|[A-Za-z_]\w*_t)"
FUNCTION = re.compile(rf"^(?:def\s|{C_TYPE}\s*\**\s*\w+\s*\(.*\).*\{{)")
C_FUNCTION = re.compile(
    r"^[ \t]*(?:(?:static|inline|extern|const|volatile|void|int|char|float|double|"
    r"unsigned|signed|long|short|bool|_Bool|size_t|[A-Za-z_]\w*_t|struct\s+[A-Za-z_]\w*)\b"
    r"(?:\s+|\s*(?=\*)))+"
    r"(?:\*\s*(?:(?:const|volatile)\s+)*)*[A-Za-z_]\w*\s*\([^;{}]*\)\s*\{",
    re.MULTILINE,
)
C_LITERAL = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/', re.DOTALL)


def _function_lines(values: list[str]) -> set[int]:
    text = "\n".join(values)
    # Preserve offsets/newlines while ignoring braces in comments and literals.
    masked = C_LITERAL.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
    removed: set[int] = set()
    for match in C_FUNCTION.finditer(masked):
        depth = 1
        for end in range(match.end(), len(masked)):
            depth += (masked[end] == "{") - (masked[end] == "}")
            if depth == 0:
                removed.update(
                    range(text.count("\n", 0, match.start()), text.count("\n", 0, end) + 1)
                )
                break
    return removed


@dataclass
class HintGuardResult:
    text: str
    actions: list[str]


def _tilde_spans(text: str) -> list[tuple[int, int]]:
    runs = list(re.finditer(r"~{3,}", text))
    spans = []
    index = 0
    while index < len(runs):
        opening = runs[index]
        closing = next(
            (i for i in range(index + 1, len(runs)) if len(runs[i][0]) >= len(opening[0])),
            None,
        )
        spans.append((opening.start(), len(text) if closing is None else runs[closing].end()))
        if closing is None:
            break
        index = closing + 1
    return spans


def _normalized(line: str) -> tuple[str, str]:
    value = line.strip().replace("**", "")
    label = ""
    while match := PREFIX.match(value):
        if LABEL.fullmatch(match[0].strip()):
            label = match[0].strip()
        value = value[match.end() :].lstrip()
    return value, label


def _is_code(value: str) -> bool:
    return not ACCENTED.search(QUOTED.sub("", value)) and bool(
        KEYWORD.match(value) or EXPRESSION.fullmatch(value) or value == "}"
    )


def enforce_hint(text: str) -> HintGuardResult:
    actions: list[str] = []
    # Live qwen2.5 output (T17 dev run) sometimes appends the insufficiency sentinel after
    # the hints; the service only treats it as a refusal at the start. Strip it first so
    # text sharing a line with it still goes through every rule below.
    if SENTINEL.search(text):
        text = "\n".join(SENTINEL.sub("", line).rstrip() for line in text.splitlines())
        actions.append("stray_sentinel")
    spans = [(start, end) for start, end in code_spans(text) if text[start:end].startswith("```")]
    # Merge overlapping fences so mixed delimiters cannot leave pieces of code behind.
    merged: list[tuple[int, int]] = []
    for start, end in sorted([*spans, *_tilde_spans(text)]):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    if merged:
        for start, end in reversed(merged):
            text = text[:start] + "\n" + REMOVED + "\n" + text[end:]
        text = re.sub(rf"{re.escape(REMOVED)}(?:\s*{re.escape(REMOVED)})+", REMOVED, text)
        actions.append("fenced_code")

    inline_changed = False
    for start, end in reversed(list(code_spans(text))):
        span = text[start:end].strip("`")
        if (
            len(span) > 60
            or any(
                token in span
                for token in (
                    "def ",
                    "lambda",
                    "return",
                    "#include",
                    "printf(",
                    "scanf(",
                    "for (",
                    "while (",
                )
            )
            or re.search(r"\bfor\s+.+?\s+in\s", span)
            or span.count(";") >= 2
            # A brace pair is a body: `void inc(int *p) { ++*p; }` is a whole function.
            or ("{" in span and "}" in span)
        ):
            text = text[:start] + "`…`" + text[end:]
            inline_changed = True
    if inline_changed:
        actions.append("inline_code")

    lines = text.splitlines()
    normalized = [_normalized(line) for line in lines]
    run: list[int] = []
    removed = _function_lines([value for value, _ in normalized])

    def flush() -> None:
        if len(run) >= 2 or (
            run and (FUNCTION.match(normalized[run[0]][0]) or "lambda" in normalized[run[0]][0])
        ):
            removed.update(run)
        run.clear()

    for index, (value, _) in enumerate(normalized):
        if index in removed:
            flush()
            continue
        if not value:
            continue
        if _is_code(value):
            run.append(index)
        else:
            flush()
    flush()
    if removed:
        for index in removed:
            label = normalized[index][1]
            lines[index] = f"{label} {REMOVED}" if label else REMOVED
        text = "\n".join(lines)
        # One placeholder per removed block; labelled lines ("Gợi ý n: ...") stay separate.
        text = re.sub(rf"{re.escape(REMOVED)}(?:\s*{re.escape(REMOVED)})+", REMOVED, text)
        actions.append("unfenced_code")

    lines = text.splitlines()
    steps = [index for index, line in enumerate(lines) if STEP.match(line)]
    if steps:
        intro = "\n".join(lines[: steps[0]])
        shortened = len(intro) > 300
        if len(steps) > 3 or shortened:
            lines = lines[: steps[3]] if len(steps) > 3 else lines
            if shortened:
                first_sentence = re.split(r"(?<=[.!?])\s+", intro.strip(), maxsplit=1)[0]
                lines = [first_sentence, *lines[steps[0] :]]
            text = "\n".join(lines)
            actions.append("too_many_steps")

    # A bare `…` does not tell the student that code was hidden on purpose: say it once,
    # after the step cut so the note is never trimmed away.
    if inline_changed and REMOVED not in text:
        text = f"{text.rstrip()}\n{REMOVED}"
    if actions:
        text = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text).strip()
    remainder = text.replace(REMOVED, "")
    remainder = "\n".join(_normalized(line)[0] for line in remainder.splitlines())
    if not any(char.isalpha() for char in remainder):
        text = EMPTIED
        actions.append("emptied")
    return HintGuardResult(text, actions)
