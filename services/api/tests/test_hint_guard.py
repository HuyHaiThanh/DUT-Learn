"""Pure syntax guard tests, including the verbatim T17 production regression."""

import pytest

from app.tutor.citations import parse_citations
from app.tutor.hint_guard import EMPTIED, REMOVED, enforce_hint


def test_real_regression_verbatim():
    original = """Để viết hàm đệ quy tính giai thừa, bạn cần định nghĩa hai phần chính như sau [2]:

1. Phần dừng: Điều kiện dừng của hàm đệ quy, thường là trường hợp đơn giản nhất. Trong trường hợp này, phần dừng là khi n=0, ta có 0! = 1 [2].

2. Phần đệ quy: Đây là phần thực hiện gọi lại hàm chính để tiếp tục tính toán. Trong trường hợp này, nếu n > 0, ta sẽ có n! = n * (n-1)! [2].

Với hai phần này, bạn có thể viết hàm đệ quy tính giai thừa như sau:

```c
unsigned int giaithua_dequy(int n)
{
    if (n == 0)
        return 1; // Phần dừng
    else
        return n * giaithua_dequy(n - 1); // Phần đệ quy
}
```"""  # noqa: E501
    result = enforce_hint(original)
    assert REMOVED in result.text
    assert not any(token in result.text for token in ("return", "#include", "{"))
    assert result.actions == ["fenced_code"]


@pytest.mark.parametrize(
    "code",
    [
        "```python def f(): return 1```",
        "```python\ndef f():\n    return 1",
        "````python\n```\nreturn 1\n````",
        "~~~c\nint f() { return 1; }\n~~~",
        "~~~python\nreturn 1",
    ],
)
def test_fences(code):
    result = enforce_hint("Hãy tự tìm điều kiện dừng [1].\n" + code)
    assert REMOVED in result.text
    assert "return" not in result.text and "```" not in result.text
    assert result.actions == ["fenced_code"]


def test_adjacent_fences_are_collapsed():
    result = enforce_hint("Hãy tự thử.\n```a```\n\n~~~b~~~\n```c```")
    assert result.text.count(REMOVED) == 1


@pytest.mark.parametrize(
    "code",
    [
        "int f(int n) {\n    if (n < 2) return 1;\n    return n*f(n-1);\n}",
        "1. def f(n):\n2.     if n <= 1:\n3.         return 1\n4.     return n * f(n-1)",
        "for i in range(1, n+1):\n    kq = kq * i\nprint(kq)",
        "Gợi ý 2: def f(n): return 1 if n < 2 else n*f(n-1)",
        "**Gợi ý 2:** def f(n): return 1",
        "- int f(int n) { return n; }",
        "x = lambda n: n + 1",
        'printf("Tiếng Việt có dấu");\nreturn 1;',
        "Bước 1: import math\nBước 2: print(math.pi)",
        # RV27: return types missing from the C type list let whole functions through.
        "bool is_even(int n) { return n % 2 == 0; }",
        "size_t len(const char *s) { size_t n = 0; while (s[n]) n++; return n; }",
        "uint32_t sq(uint32_t x) {\n    return x * x;\n}",
        "Gợi ý 2: bool la_chan(int n) { return n % 2 == 0; }",
    ],
)
def test_unfenced(code):
    result = enforce_hint("Hãy tự tìm điều kiện dừng [1].\n" + code)
    assert REMOVED in result.text and "unfenced_code" in result.actions
    assert not any(token in result.text for token in ("return", "lambda", "printf", "{"))
    if "Gợi ý 2:" in code:
        assert "Gợi ý 2: " + REMOVED in result.text
    if "Bước" not in code:
        assert result.text.count(REMOVED) == 1


@pytest.mark.parametrize(
    "code",
    [
        "f=lambda n: 1 if n<2 else n*f(n-1)",
        "x" * 61,
        "a;b;c",
        "for x in xs",
        "printf(x)",
        "scanf(x)",
        "#include <x>",
        "for (;;)",
        "while (x)",
        "return x",
        "def f()",
    ],
)
def test_inline_restricted(code):
    result = enforce_hint(f"Hãy tự thử `{code}` [1].")
    assert result.text == f"Hãy tự thử `…` [1].\n{REMOVED}"
    assert result.actions == ["inline_code"]


def test_inline_note_once_and_after_step_cut():
    hints = "\n".join(f"Gợi ý {n}: thử `printf(\"{n}\");` [1]." for n in range(1, 5))
    result = enforce_hint(hints)
    assert result.text.count(REMOVED) == 1 and result.text.endswith(REMOVED)
    assert "Gợi ý 4" not in result.text and "printf" not in result.text
    fenced = enforce_hint("Gợi ý 1: thử `printf(\"a\");`.\n```c\nint main(){}\n```")
    assert fenced.text.count(REMOVED) == 1
    only_code = enforce_hint("`printf(\"a\");`")
    assert only_code.actions[-1] == "emptied"


@pytest.mark.parametrize(
    "prefix", ["Gợi ý {}:", "Bước {}:", "{}.", "{})", "-", "*", "**Gợi ý {}:**"]
)
def test_three_steps_and_continuations(prefix):
    text = "Cùng suy nghĩ nhé.\n" + "\n".join(
        f"{prefix.format(i)} Hãy xét trường hợp {i} [1].\nDòng tiếp nối {i}." for i in range(1, 6)
    )
    result = enforce_hint(text)
    assert result.actions == ["too_many_steps"]
    assert result.text.startswith("Cùng suy nghĩ nhé.")
    assert "Dòng tiếp nối 3." in result.text
    assert "trường hợp 4" not in result.text


@pytest.mark.parametrize(
    "text",
    [
        "size_t represents the size of an object.\nbool represents a truth value.",
        "bool represents a truth value.\nx = 1;",
    ],
)
def test_type_names_in_prose_are_kept(text):
    result = enforce_hint(text)
    assert result.text == text and result.actions == []


def test_valid_text_is_byte_identical():
    text = (
        "  Cùng suy nghĩ nhé.\n\nGợi ý 1: Hãy xét điều kiện dừng [1];\n"
        "Gợi ý 2: Hãy nghĩ về `n * f(n-1)` [1];\n"
        "Gợi ý 3: Tự thử một trường hợp nhỏ [1].\n\n\n\n"
    )
    result = enforce_hint(text)
    assert result.text.encode() == text.encode()
    assert result.actions == []


def test_bold_intro_is_not_a_step():
    text = "**Cùng suy nghĩ nhé.**\n" + "\n".join(
        f"Gợi ý {i}: Hãy tự thử [1]." for i in range(1, 4)
    )
    result = enforce_hint(text)
    assert result.text == text and result.actions == []


def test_intro_shortened_only_when_steps_exist():
    intro = "Hãy suy nghĩ. " + "Nội dung dài. " * 30
    result = enforce_hint(intro + "\nGợi ý 1: Hãy tự thử [1].")
    assert result.text == "Hãy suy nghĩ.\nGợi ý 1: Hãy tự thử [1]."
    assert result.actions == ["too_many_steps"]
    assert enforce_hint(intro).text == intro


@pytest.mark.parametrize("text", ["```c\nreturn 1;\n```", "Gợi ý 2: def f(): return 1", ""])
def test_empty_fallback(text):
    result = enforce_hint(text)
    assert result.text == EMPTIED
    assert result.actions[-1] == "emptied"


def test_stray_sentinel_after_hints_is_dropped():
    # Shape seen in the T17 dev run: hints, a fenced block, then the sentinel on its own line.
    text = (
        "Gợi ý 1: Xác định cấu trúc điểm.\nGợi ý 2: Viết hàm tính khoảng cách.\n\n\n"
        "```c\nstruct P { float x, y; };\n```\n\n\nKHONG_DU_CAN_CU"
    )
    result = enforce_hint(text)
    assert "KHONG_DU_CAN_CU" not in result.text
    assert result.actions == ["stray_sentinel", "fenced_code"]
    assert "\n\n\n" not in result.text
    assert result.text.endswith(REMOVED)
    inline = enforce_hint("Gợi ý 1: Xem ví dụ trong nguồn [3]. KHONG_DU_CAN_CU")
    assert inline.text == "Gợi ý 1: Xem ví dụ trong nguồn [3]."
    assert inline.actions == ["stray_sentinel"]


def test_code_sharing_a_line_with_the_sentinel_is_still_filtered():
    # Codex review: stripping the sentinel last let this function through.
    result = enforce_hint(
        "Gợi ý 1: Hãy tự thử [1].\nKHONG_DU_CAN_CU def f(n): return 1 if n<2 else n*f(n-1)"
    )
    assert "def f" not in result.text and "unfenced_code" in result.actions
    steps = "\n".join(f"Gợi ý {n}: Bước {n} [1]." for n in range(1, 4))
    result = enforce_hint(steps + "\nKHONG_DU_CAN_CU Gợi ý 4: Bước 4 [1].")
    assert "Bước 4" not in result.text and "too_many_steps" in result.actions


def test_short_inline_function_body_is_removed():
    result = enforce_hint("Gợi ý 1: Hãy thử `void inc(int *p) { ++*p; }` [1]")
    assert "++*p" not in result.text and result.actions == ["inline_code"]
    kept = "Gợi ý 1: Gọi `inc(&x)` rồi in `x` [1]."
    assert enforce_hint(kept).text == kept


def test_removed_citations_are_not_parsed():
    result = enforce_hint("Gợi ý 1: Hãy tự thử [1].\n```c\nreturn 1; [2]\n```")
    assert parse_citations(result.text, 2)[1] == [1]
    assert parse_citations(enforce_hint("```[2]```").text, 2)[1] == []


@pytest.mark.parametrize(
    "signature",
    [
        "int static f(int n)",
        "unsigned static long g(void)",
        "const char *static_name(void)",
        "static int f(int n)",
        "inline int f(int n)",
        "extern int f(int n)",
        "const unsigned long f(int n)",
        "signed short f(int n)",
        "struct Node *f(int n)",
        "int* f(int n)",
        "char*g(void)",
        "struct node* make(int v)",
        "int *f(int n)",
        "char **g(int n)",
        "static\ninline\nunsigned long long\nf(\nint n\n)",
    ],
)
@pytest.mark.parametrize("multiline", [False, True])
def test_qualified_c_functions_are_removed(signature, multiline):
    body = (
        "{\n  if (n) { ++n; }\n  /* dấu } không kết thúc hàm */\n  return n;\n}"
        if multiline
        else "{ if (n) { ++n; } return n; }"
    )
    result = enforce_hint("Gợi ý 1: Hãy tìm điều kiện dừng [1].\n" + signature + " " + body)
    assert "unfenced_code" in result.actions and REMOVED in result.text
    assert not any(token in result.text for token in ("return", "++n", "{", "}", "static"))


@pytest.mark.parametrize(
    "text",
    [
        "Gợi ý 1: Xem phần tử `a[i]` [1].",
        "Gợi ý 1: Kiểm tra liên kết `p->next` [1].",
        "Consider the unsigned integer and the long function name.",
        "The words int static describe declaration specifiers.",
        "Gợi ý 1: Hàm static có phạm vi trong tệp; hãy tự xét điều kiện dừng [1].",
    ],
)
def test_qualified_function_guard_keeps_prose_and_short_inline(text):
    result = enforce_hint(text)
    assert result.text == text and result.actions == []
