"""Add item's search box, typed into: the window lists the items it matches. It listed none
whenever some items matched and others did not (their rank, None, was sorted beside a number).
Made-up saves and game data; the window is never on the screen."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft.gui import pages_inventory

from .test_add_item_most import _widgets
from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_gui_edge_cases import _hidden_toplevels


def _typed(app, monkeypatch, words: str) -> tuple[list, list]:
    """The names listed before and after ``words`` are typed into the box."""
    made = _hidden_toplevels(monkeypatch)
    seen: dict = {"errors": []}
    # an error in the window's own callbacks is noted, never shown in a box (it would wait)
    monkeypatch.setattr(app, "report_callback_exception",
                        lambda *exc: seen["errors"].append(exc[1]))

    def act():
        win = made[-1]
        try:
            (tree,) = _widgets(win, ttk.Treeview)
            (entry,) = [w for w in _widgets(win, ttk.Entry) if not isinstance(w, ttk.Spinbox)]
            seen["before"] = [tree.set(i, "name") for i in tree.get_children("")]
            for letter in words:
                entry.insert("end", letter)
                win.update()
            seen["after"] = [tree.set(i, "name") for i in tree.get_children("")]
        finally:
            win.destroy()
    app.after(50, act)
    pages_inventory.add_item_dialog(app, app, app.snapshot.data, None)
    assert not seen["errors"], seen["errors"]
    return seen.get("before"), seen.get("after")


def test_typing_lists_the_items_it_matches(app, monkeypatch):
    names = [row[0] for row in pages_inventory.catalog(app.snapshot.data, None)]
    word = names[0][:3].casefold()
    wanted = [n for n in names if pages_inventory.add_item_rank(word, n, "") is not None]
    assert 0 < len(wanted) < len(names), "the made-up data must have items that do not match"
    before, after = _typed(app, monkeypatch, word)
    assert before == names
    assert sorted(after) == sorted(wanted)


def test_words_nothing_matches_list_nothing(app, monkeypatch):
    _before, after = _typed(app, monkeypatch, "zzqqxx")
    assert after == []
