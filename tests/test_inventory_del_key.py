"""Del on the Inventories page: the item selected goes as the slot menu's Remove takes it - the
same question, the same refusals, one held change; a technology too, as Remove takes it (user
need 31); a text box, a dialog and the other pages keep their own Del. Made-up saves
(tests/test_gui.py); the questions are answered."""
from __future__ import annotations

from dataclasses import replace
from tkinter import ttk
from nms_savecraft.gui import messagebox
from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import inventory_edits as ie
from nms_savecraft import present

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click


def _page(app):
    page = app.show("inventories")
    app.update()
    assert page.container is not None
    return page


def _cargo(page):
    return next(s for s in page.container.slots if s.item and s.kind != "Technology")


def _del(page, widget=None):
    return page.key_delete(SimpleNamespace(widget=page.canvas if widget is None else widget))


def test_del_removes_the_item_selected_as_remove_does(editable):
    app, asked, live = editable
    page = _page(app)
    stack = _cargo(page)
    _click(page, stack.x, stack.y)
    assert page.sel == stack
    place, ref, data = page._place(), page._ref(stack), page._data()
    root = api.read_member(api.scan_save_dir(live).slots[place.slot].newest).root
    want = ie.delete(root, ref, data).what              # what Remove holds for it
    found = data.item(stack.item, stack.kind)
    name = found.name if found is not None else present.item_label(stack.item)
    first = app.snapshot
    assert _del(page) == "break"
    assert asked[-1] == f"Remove {name} from this inventory?"   # Remove's own question
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert [c.what for c in app.held.changes] == [want]          # one change, held
    after = api.read_member(api.scan_save_dir(live).slots[place.slot].newest).root
    assert after == root                                         # nothing written yet


def test_del_answered_no_or_while_the_game_runs_changes_nothing(editable, monkeypatch):
    app, asked, _live = editable
    page = _page(app)
    stack = _cargo(page)
    _click(page, stack.x, stack.y)
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) and False)
    _del(page)
    assert asked and len(app.held) == 0                 # asked, and the answer was no
    n = len(asked)
    app._running = True
    try:
        _del(page)
    finally:
        app._running = False
    assert len(asked) == n and len(app.held) == 0       # not asked: refused as Remove is
    assert "Close No Man's Sky" in app.status_text.get()


def test_del_on_a_technology_removes_it_as_remove_does(editable):
    """User need 31: Del on a technology slot removes the technology, as its menu's Remove."""
    app, asked, live = editable
    page = _page(app)
    stack = _cargo(page)
    tech = replace(stack, kind="Technology")
    page.container = replace(page.container, slots=tuple(
        tech if (s.x, s.y) == (tech.x, tech.y) else s for s in page.container.slots))
    _click(page, tech.x, tech.y)
    assert page.sel == tech
    place, ref, data = page._place(), page._ref(tech), page._data()
    root = api.read_member(api.scan_save_dir(live).slots[place.slot].newest).root
    want = ie.delete(root, ref, data).what
    first = app.snapshot
    assert _del(page) == "break"
    assert asked[-1].startswith("Remove ") and asked[-1].endswith(" from this inventory?")
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert [c.what for c in app.held.changes] == [want]          # one change, held


def test_del_on_an_empty_slot_does_nothing(editable):
    app, asked, _live = editable
    page = _page(app)
    free = ie.free_slots(page.container)
    assert free
    _click(page, *free[0])
    n = len(asked)
    assert _del(page) is None
    assert len(asked) == n and len(app.held) == 0


def test_del_in_a_text_box_or_a_dialog_is_left_to_it(editable):
    import tkinter as tk
    app, asked, _live = editable
    page = _page(app)
    stack = _cargo(page)
    _click(page, stack.x, stack.y)
    n = len(asked)
    entry = ttk.Entry(page)
    dialog = tk.Toplevel(app)
    inside = ttk.Frame(dialog)
    try:
        for widget in (entry, inside, dialog):
            assert _del(page, widget) is None
    finally:
        entry.destroy()
        dialog.destroy()
    assert len(asked) == n and len(app.held) == 0
    # the save list only picks: right after a save is picked the keyboard
    # is still in it, and Del is the page's, asking first
    assert _del(page, page.box) == "break" and len(asked) == n + 1


def test_del_on_another_page_does_nothing(editable):
    app, asked, _live = editable
    page = _page(app)
    stack = _cargo(page)
    _click(page, stack.x, stack.y)
    n = len(asked)
    saves = app.show("saves")
    app.update()
    assert _del(page, saves.tree) is None
    assert len(asked) == n and len(app.held) == 0


def test_del_and_the_keypad_s_del_are_bound_and_a_click_gives_the_grid_the_keys(editable,
                                                                                 monkeypatch):
    app, _asked, _live = editable
    page = _page(app)
    for key in ("<Delete>", "<KP_Delete>"):
        assert "key_delete" in app.bind_all(key)
    # the save just chosen in its box keeps the keys, and a box keeps its Del: a click on a
    # slot takes them (a hidden window records no focus, so the call is what is seen)
    focused = []
    monkeypatch.setattr(page.canvas, "focus_set", lambda: focused.append(page.canvas))
    stack = _cargo(page)
    _click(page, stack.x, stack.y)
    assert focused == [page.canvas]
