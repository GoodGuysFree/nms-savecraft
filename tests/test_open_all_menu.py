"""Open all slots in the slot menu wherever the user right-clicks, while a slot could still be
opened (user need 32: a C-class ship's technology was opened to its 30, then raised to S
class, most 60; no right-click offered it, only the button on top: the option appears in the
menu if any slot could be opened, not only on a closed slot). Made-up saves."""
from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from types import SimpleNamespace

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import pages_inventory, widgets

from .test_gui import app, editable, pump, world  # noqa: F401 - the fixtures


def _limits(monkeypatch, most):
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 10, "max_height": 6, "max_slots": most(inv)})


def _offered(page, monkeypatch, x, y, invoke=None) -> dict[str, str]:
    """The menu's commands for cell (x, y): label -> its state; ``invoke`` runs that one."""
    shown = {}

    def popup(menu, *_a):
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "command":
                shown[menu.entrycget(i, "label")] = widgets.entry_state(menu, i)
                if menu.entrycget(i, "label") == invoke:
                    menu.invoke(i)
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0))
    return shown


def _cells(page):
    width, height = page._shape(page.container)
    return [(x, y) for y in range(height) for x in range(width)]


def _shown(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    return app, page


def test_every_slot_drawn_is_open_yet_more_may_open_now(editable, monkeypatch):
    """Every cell drawn is open (no closed cell to right-click), but the class raised the most:
    every cell's menu offers Open all slots - a stack, an empty slot, any."""
    app, page = _shown(editable)
    c = page.container
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 10)
    width, height = page._shape(c)
    page.container = c = replace(c, valid=tuple((x, y) for y in range(height) for x in range(width)))
    assert ie.closed_slots(c, page._data(), page._model())
    assert not [xy for xy in _cells(page) if xy not in set(c.valid)]     # none drawn closed
    stack = next(s for s in c.slots if s.item)
    empty = next(xy for xy in c.valid if not any((s.x, s.y) == xy and s.item for s in c.slots))
    for xy in [(stack.x, stack.y), empty, *_cells(page)]:
        assert _offered(page, monkeypatch, *xy).get("Open all slots") == "normal", xy


def test_open_all_slots_from_a_stack_s_menu_opens_them(editable, monkeypatch):
    app, page = _shown(editable)
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 3)
    c = page.container
    stack = next(s for s in c.slots if s.item)
    first = app.snapshot
    assert "Open all slots" in _offered(page, monkeypatch, stack.x, stack.y, invoke="Open all slots")
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what.startswith("open 3 slots ")


def test_with_every_slot_open_no_menu_offers_it(editable, monkeypatch):
    """Only where it makes sense: nothing to open, not offered."""
    app, page = _shown(editable)
    _limits(monkeypatch, lambda inv: len(set(inv.valid)))
    for xy in _cells(page):
        assert "Open all slots" not in _offered(page, monkeypatch, *xy), xy


def test_a_closed_slot_s_menu_keeps_open_this_slot_and_the_last_one_needs_no_open_all(
        editable, monkeypatch):
    app, page = _shown(editable)
    c = page.container
    page.container = c = replace(c, width=10, height=6)                 # drawn whole
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 5)
    closed = ie.closed_slots(c, page._data(), page._model())
    labels = list(_offered(page, monkeypatch, *closed[0]))
    assert labels.count("Open all slots") == 1
    assert labels.index("Open this slot") < labels.index("Open all slots")
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 1)
    only = [xy for xy in _cells(page) if xy not in set(c.valid)]
    page.container = c = replace(c, valid=(*c.valid, *only[1:]))         # one cell still closed
    assert ie.closed_slots(c, page._data(), page._model()) == [only[0]]
    labels = _offered(page, monkeypatch, *only[0])
    assert "Open this slot" in labels and "Open all slots" not in labels    # the one: Open this slot
    assert "Open all slots" in _offered(page, monkeypatch, *c.valid[0])     # elsewhere: offered


def test_an_exocraft_never_offers_it(editable, monkeypatch):
    app, page = _shown(editable)
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 10)
    page.container = replace(page.container, owner="exocraft")
    for xy in _cells(page):
        assert "Open all slots" not in _offered(page, monkeypatch, *xy), xy


def test_read_only_it_is_greyed(editable, monkeypatch):
    app, page = _shown(editable)
    _limits(monkeypatch, lambda inv: len(set(inv.valid)) + 10)
    c = page.container
    monkeypatch.setattr(type(app), "read_only", property(lambda _s: True), raising=False)
    stack = next(s for s in c.slots if s.item)
    assert _offered(page, monkeypatch, stack.x, stack.y).get("Open all slots") == "disabled"
