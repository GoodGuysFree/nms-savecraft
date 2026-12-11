"""The same thing said the same way on every page, where that makes as much sense on the page
(consistent, but never at the price of making less sense on the page they are on). Made-up saves only; no real dialog."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft import copies, present

from .test_gui import app, world  # noqa: F401 - the fixtures


def _texts(widget) -> list[str]:
    out, todo = [], [widget]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if isinstance(w, ttk.Label):
            out.append(str(w.cget("text")))
    return out


def test_what_storage_keeps_is_said_whole():
    """Kinds used to be left out; storage kept in the vault keeps every kind a file holds
    and a move took before: the greyed reason and the guide name each one."""
    from pathlib import Path

    from nms_savecraft import storage
    from nms_savecraft.gui import itemactions
    guide = (Path(__file__).resolve().parents[1] / "docs" / "using.md").read_text(encoding="utf-8")
    section = guide.split("## Storage", 1)[1].split("\n## ", 1)[0].lower()
    words = {"ship": "ship", "corvette": "corvette", "multitool": "multi-tool", "pilot": "pilot",
             "companion": "companion", "frigate": "frigate", "egg": "egg"}
    assert set(words) == storage.PARKABLE
    for word in words.values():
        assert word in itemactions.NOT_PARKED and word in section, word


def _prompts() -> list[tuple[str, int, str]]:
    """Every text in the windows' code that tells the user to pick something (no docstring)."""
    import ast
    from pathlib import Path

    from nms_savecraft.gui import widgets
    out = []
    for f in sorted(Path(widgets.__file__).parent.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                out.append((f.name, n.lineno, n.value))
    return out


def test_a_page_asks_to_select_in_one_word(app):
    """The status and empty-page words mixed Select, Click, Pick and Choose for the
    same thing: selecting a row (or a slot) first."""
    odd = [(f, n, t) for f, n, t in _prompts()
           if t.startswith(("Pick ", "Click a ", "Choose the "))]
    assert not odd, odd


def test_every_save_box_is_labelled(app):
    """The save box was labelled "Save:" on Outfits, Unlocks and Ship slots, not on
    History or Inventories."""
    for key in ("history", "inventories", "outfits", "rewards", "shipslots"):
        assert "Save:" in _texts(app.show(key)), key


def test_clear_sort_sits_in_one_place_on_every_page(app):
    """Clear sort was on the left on Find items and Saves, on the right on Assets,
    Storage and Unlocks; the Inventories list sorts but had none."""
    for key in ("assets", "items", "inventories", "saves", "storage", "rewards", "problems"):
        todo, found = [app.show(key)], []
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if isinstance(w, ttk.Button) and str(w.cget("text")) == "Clear sort":
                found.append(w)
        assert found, key
        assert all(str(b.pack_info()["side"]) == "right" for b in found), key


def test_one_name_for_each_thing_done(app):
    """A filter was cleared by "Clear Filter" on Assets' bar, "Show all again" in
    its menu and "Clear filter" on Unlocks; a parked thing came back by "Fetch back..." on Assets
    and Storage, "Fetch back to another save..." on Inventories."""
    texts = {t for _f, _n, t in _prompts()}
    for odd in ("Show all again", "Clear filter", "Fetch back to another save..."):
        assert odd not in texts, odd
