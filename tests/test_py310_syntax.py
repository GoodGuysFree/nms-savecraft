"""The source reads on Python 3.10 and 3.11 too (pyproject: >=3.10), not only on the kit's 3.12:
an f-string's replacement field holds no string in the f-string's own quotes and no backslash
(one Undo message once nested the same quotes, a SyntaxError
before 3.12). Read with 3.12's tokenizer, which splits f-strings into parts."""
from __future__ import annotations

import io
import pathlib
import sys
import tokenize

import pytest

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"


def _quote(text: str) -> str:
    body = text.lstrip("rRbBuUfF")
    return body[:3] if body[:3] in ('"""', "'''") else body[:1]


def problems(source: str) -> list[int]:
    """The lines of f-strings that Python 3.10 and 3.11 refuse."""
    found, outer = [], []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if outer and tok.type in (tokenize.STRING, tokenize.FSTRING_START):
            inner = _quote(tok.string)
            if any(inner.startswith(q) for q in outer) or "\\" in tok.string:
                found.append(tok.start[0])
        if tok.type == tokenize.FSTRING_START:
            outer.append(_quote(tok.string))
        elif tok.type == tokenize.FSTRING_END:
            outer.pop()
    return found


@pytest.mark.skipif(sys.version_info < (3, 12), reason="older Pythons check this by compiling")
def test_no_f_string_needs_python_3_12():
    assert problems('x = f"{a["b"]}"\n') == [1]                 # the check finds one
    assert problems("x = f\"{a['b']}\"\n") == []
    bad = []
    for path in sorted(SRC.rglob("*.py")):
        bad += [f"{path.name}:{n}" for n in problems(path.read_text(encoding="utf-8"))]
    assert bad == []
