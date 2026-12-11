"""What the user reads names no design or to-do id ("DESIGN S19" means nothing to the
user). Every string in the app that is not a
docstring is checked."""
from __future__ import annotations

import ast
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft"
IDS = re.compile(r"DESIGN|\((?:[SG]\d+[a-z]?|R\d+[a-z]?(?:-\d+)?|response \d+)\)|\bS\d\d\)|to-do \d")


def _shown(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(n.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and id(node) not in docs:
            yield node.lineno, node.value


def test_no_string_the_user_reads_names_a_design_id():
    found = [f"{p.relative_to(SRC)}:{line} {text[:60]!r}" for p in SRC.rglob("*.py")
             for line, text in _shown(p) if IDS.search(text)]
    assert not found, found
