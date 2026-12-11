"""Add item starts at the most that fit in a stack there: each item chosen sets the amount to its
stack limit in that inventory, the box's top follows; an item whose limit is unknown keeps the
amount typed. Made-up saves and game data; the window is never on the screen."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import pages_inventory

from .test_gui import app, editable, world  # noqa: F401 - the fixtures
from .test_add_item_context import _page
from .test_gui_edge_cases import _hidden_toplevels


def _widgets(win, kind):
    found, out = [win], []
    while found:
        w = found.pop()
        found.extend(w.winfo_children())
        if isinstance(w, kind):
            out.append(w)
    return out


def _drive(app, monkeypatch, most, picks):
    """Open the window, choose each of ``picks`` (row numbers) in turn, noting the amount
    shown and the box's top after each; then Add. Returns (notes, result)."""
    made = _hidden_toplevels(monkeypatch)
    notes = []

    def act():
        win = made[-1]
        (tree,) = _widgets(win, ttk.Treeview)
        (spin,) = _widgets(win, ttk.Spinbox)
        rows = tree.get_children("")
        for n in picks:
            tree.selection_set(rows[n])
            tree.event_generate("<<TreeviewSelect>>")
            win.update()
            notes.append((tree.set(rows[n], "name"), int(spin.get()), int(float(spin.cget("to")))))
        (add,) = [b for b in _widgets(win, ttk.Button) if b.cget("text") == "Add"]
        add.invoke()
    app.after(50, act)
    result = pages_inventory.add_item_dialog(app, app, app.snapshot.data, None, most=most)
    return notes, result


def _by_row(app, limits):
    """A finder giving the first rows' items these limits (the select event can come twice)."""
    items = pages_inventory.catalog(app.snapshot.data, None)
    table = {items[n][1]: top for n, top in enumerate(limits)}
    return lambda item, kind: table.get(item)


def test_each_item_chosen_starts_at_its_stack_limit(app, monkeypatch):
    notes, result = _drive(app, monkeypatch, _by_row(app, [250, 9999]), [0, 1])
    assert [(n[1], n[2]) for n in notes] == [(250, 250), (9999, 9999)]
    assert result is not None and result[2] == 9999


def test_an_unknown_limit_keeps_the_amount_and_the_usual_top(app, monkeypatch):
    notes, result = _drive(app, monkeypatch, _by_row(app, [40, None]), [0, 1])
    assert [(n[1], n[2]) for n in notes] == [(40, 40), (40, ie.SUBSTANCE_CAP)]
    assert result[2] == 40


def test_without_a_limit_finder_it_starts_at_one(app, monkeypatch):
    notes, result = _drive(app, monkeypatch, None, [0])
    assert notes[0][1] == 1 and result[2] == 1


def test_the_inventories_page_offers_the_limit_the_edit_would_use(editable, monkeypatch):
    """The page's finder (from the read it already holds) says what ie.add_item allows."""
    from nms_savecraft import writer
    app = editable[0]
    page = _page(editable, tech=False)              # one slot made free
    seen = {}

    def dialog(_parent, _app, data, inv, most=None):
        items = pages_inventory.catalog(data, inv)
        root = writer.root_now(app.held, page._place())
        for _name, item, kind, _icon in items[:5]:
            seen[item] = (most(item, kind), ie.known_max(root, inv, item, kind, data))
        return None
    monkeypatch.setattr(pages_inventory, "add_item_dialog", dialog)
    page._add()
    assert seen and all(a == b for a, b in seen.values()), seen
