"""Every window Savecraft opens closes on Esc, as its Cancel does: a function
that makes a ``tk.Toplevel`` binds ``<Escape>`` or calls ``closes_on_escape`` itself. A
borderless tooltip (``wm_overrideredirect``) is no window: it goes when the pointer leaves."""
from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft"


def _makes_window(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "Toplevel" for n in ast.walk(node))


def test_every_window_closes_on_escape():
    missing, found = [], 0
    for path in sorted(SOURCE.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _makes_window(node):
                body = ast.get_source_segment(text, node) or ""
                if "wm_overrideredirect(True)" in body:
                    continue            # a tooltip: it goes when the pointer leaves
                found += 1
                if "<Escape>" not in body and "closes_on_escape" not in body:
                    missing.append(f"{path.relative_to(SOURCE)}:{node.lineno} {node.name}")
    assert found >= 5 and not missing, (found, missing)
