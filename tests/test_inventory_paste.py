"""Copy and paste of stacks on the Inventories page (user need 26):
Ctrl+click picks several stacks, Ctrl+C copies them, Ctrl+V pastes them from the
cell picked keeping their arrangement, Ctrl+Shift+V into the empty slots in order; the cells a
paste would fill are outlined first, blue where it can go, red where not; a paste that cannot
go is refused, saying why, nothing pasted. Made-up saves (tests/test_gui.py)."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import itemclip
from nms_savecraft.gui import dots

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click

CTRL, SHIFT = 0x0004, 0x0001


def _page(app):
    page = app.show("inventories")
    app.update()
    assert page.container is not None
    return page


def _ctrl_click(page, x, y):
    from .test_inventory_grid import pages_inventory
    step = page.cell + pages_inventory.GAP
    at = SimpleNamespace(x=x * step + 10, y=y * step + 10, state=CTRL)
    page._press(at)
    page._release(at)


def _key(page, state=0):
    return SimpleNamespace(widget=page.canvas, state=state)


def _stacks(page):
    return sorted((s.x, s.y) for s in page.container.slots if s.item)


def _ship(app):
    place = app.pages["inventories"]._place()
    app.open_inventory(place, "base", "ship", 0)
    app.update()
    page = app.pages["inventories"]
    assert page.container.owner == "ship"
    return page


def test_ctrl_click_picks_more_stacks_and_again_lets_one_go(editable):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a, b}
    assert len(page.canvas.find_withtag("picked")) == 2          # both boxed in blue
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a}
    _click(page, *b)                                             # a plain click: that one only
    assert page.picked_cells() == {b}


def test_ctrl_c_copies_the_stacks_picked(editable):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    assert page.key_copy(_key(page)) == "break"
    clip = app.clipboard.clip
    assert clip is not None and clip.kind == itemclip.KIND and len(clip.payload.stacks) == 2
    assert "2 stacks" in app.clipboard.describe()


def test_ctrl_v_pastes_them_in_their_arrangement_and_dots_the_cells(editable):
    app, asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    at = free[0]
    _click(page, *at)
    first = app.snapshot
    assert page.key_paste(_key(page)) == "break"
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert len(app.held.changes) == 1 and app.held.changes[0].what.startswith("paste 2 stacks")
    marks = dots.Marks(app.held)
    where = tuple(page.container.where)
    dx = b[0] - a[0]
    assert marks.cell(page._place(), where, at[0], at[1]) == dots.NEW
    assert marks.cell(page._place(), where, at[0] + dx, at[1]) == dots.NEW


def test_a_paste_onto_a_stack_is_refused_saying_why(editable):
    app, asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    _click(page, *a)
    page.key_copy(_key(page))
    page = _ship(app)
    taken = _stacks(page)[0]
    _click(page, *taken)
    n = len(asked)
    page.key_paste(_key(page))
    app.update()
    assert len(asked) > n and "holds a stack" in asked[-1]
    assert len(app.held) == 0


def test_ctrl_shift_v_pastes_into_the_empty_slots_in_order(editable):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    first = app.snapshot
    page.key_paste(_key(page, SHIFT | CTRL))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert len(app.held.changes) == 1


def test_the_cells_a_paste_would_fill_are_outlined_blue_or_red(editable):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    taken = _stacks(page)[0]
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    _click(page, *free[0])
    assert page.canvas.find_withtag("paste_ok") and not page.canvas.find_withtag("paste_bad")
    left = (taken[0] - (b[0] - a[0]), taken[1])
    if left[0] >= 0 and left not in set(_stacks(page)):
        _click(page, *left)                     # the second stack would land on the one there
        assert page.canvas.find_withtag("paste_bad")


def test_the_slot_menu_offers_copy_and_paste(editable, monkeypatch):
    from .test_inventory_grid import _menu
    app, _asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    labels = _menu(page, monkeypatch, *a)
    assert "Copy to clipboard" in labels
    assert any(label.startswith("Paste here") for label in labels)       # greyed: nothing held
    _click(page, *a)
    page.key_copy(_key(page))
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    labels = _menu(page, monkeypatch, *free[0])
    assert "Paste here" in labels and "Paste into empty slots" in labels


def test_keys_in_a_text_box_are_its_own(editable):
    from tkinter import ttk
    app, _asked, _live = editable
    page = _page(app)
    entry = ttk.Entry(page)
    try:
        assert page.key_copy(SimpleNamespace(widget=entry, state=0)) is None
        assert page.key_paste(SimpleNamespace(widget=entry, state=0)) is None
    finally:
        entry.destroy()
    assert app.clipboard.clip is None
