"""No module defines one top-level name twice: the second silently replaces the first, and
every caller of the first then calls the second (a ship card's Take the look of another
ship... once called the player's look, 2026-11-10)."""
from __future__ import annotations

import ast
import collections
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft"


def test_no_module_defines_a_top_level_name_twice():
    twice = []
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = collections.Counter(
            node.name for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
        twice += [f"{path.relative_to(SOURCE)}: {n}" for n, c in names.items() if c > 1]
    assert not twice
