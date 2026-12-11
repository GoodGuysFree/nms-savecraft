"""Pasting stacks: the outlines (a dashed lining just inside
where a selected slot's box is; green on the stacks copied while they are on the clipboard; blue
on the cells a paste fills, red where it cannot, without the selection box), the empty slots
from the slot picked onward, and Alt+V, with Alt held showing where it puts them; then Shift
for Alt (Alt was flaky; Shift+V pastes into empty slots).
Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import inventory_edits as ie
from nms_savecraft import itemclip

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click, pages_inventory
from .test_inventory_paste import _ctrl_click, _key, _page, _ship, _stacks
from .test_items import slot
from .test_itemclip import SOURCE, _clip, _inv, _pasted, _root, _where


# --- empty slots are searched from the place the user selected -----------------------------

def test_empty_slots_are_taken_from_the_slot_picked_onward():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 0), slot("SODIUM", 5, 2)))
    ship = ie.inventory(root, _where(root, "ship"))
    clip = _clip(root)                                          # three stacks
    assert itemclip.spots(ship, (3, 0), clip, True) == [(3, 0), (4, 0), (0, 1)]
    assert itemclip.spots(ship, (2, 1), clip, True) == [(2, 1), (3, 1), (4, 1)]
    assert itemclip.spots(ship, (4, 1), clip, True) == [(4, 1), (1, 0), (3, 0)]   # wraps round
    assert itemclip.spots(ship, (2, 0), clip, True) == [(3, 0), (4, 0), (0, 1)]   # a stack there
    assert itemclip.spots(ship, None, clip, True) == [(1, 0), (3, 0), (4, 0)]
    edit = itemclip.paste(root, _where(root, "ship"), (2, 1), clip, None, same_save=False,
                          empty_only=True, most=lambda *a: 9999)
    assert set(_pasted(edit, root, _where(root, "ship"))) == {(2, 1), (3, 1), (4, 1)}


def test_the_hint_names_shift_v():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 1)))
    try:
        itemclip.paste(root, _where(root, "ship"), (0, 0), _clip(root), None, same_save=False,
                       most=lambda *a: 9999)
    except itemclip.EditError as exc:
        assert "Shift+V puts them in the empty slots instead" in str(exc)
    else:
        raise AssertionError("the paste onto a stack was not refused")


# --- the outlines ------------------------------------------------------------------------

def _rects(page, tag):
    """Each cell's lining with ``tag``: (its box, its colour, dashed) - drawn as short lines,
    the same dashes on every system (Tk's own dash pattern draws dots on Windows)."""
    cv, out = page.canvas, {}
    for i in cv.find_withtag(tag):
        cell = next(t for t in cv.gettags(i) if t.startswith("lining"))
        out.setdefault(cell, []).append(i)
    found = []
    for cell, items in out.items():
        box = cv.bbox(*items)
        found.append((box, cv.itemcget(items[0], "fill"), len(items) > 4))
    return found


def _copied(app):
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    return page, (a, b)


def test_the_stacks_copied_are_lined_green_while_on_the_clipboard(editable):
    app, _asked, _live = editable
    page, cells = _copied(app)
    lined = _rects(page, "clip_source")
    assert len(lined) == 2 and all(o == app.p["ok"] and d for _c, o, d in lined), lined
    page = _ship(app)                                   # another inventory: not here
    assert not _rects(page, "clip_source")
    app.clipboard.clear()
    page = _page(app)
    page.draw()
    assert not _rects(page, "clip_source")              # off the clipboard: no lining


def test_a_destination_is_lined_blue_inside_without_the_selection_box(editable):
    app, _asked, _live = editable
    _copied(app)
    page = _ship(app)
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    _click(page, *free[0])
    ok = _rects(page, "paste_ok")
    assert ok and all(o == app.p["accent"] and d for _c, o, d in ok), ok
    assert not page.canvas.find_withtag("picked")       # the lining alone, no box
    step, cell = page.cell + pages_inventory.GAP, page.cell
    x, y = free[0]
    (x0, y0, x1, y1), _o, _d = next(r for r in ok if abs(r[0][0] - x * step) < cell)
    inset = x0 - x * step                               # its outer edge: inside the box's 1-4
    assert 3 <= inset <= max(7, cell // 8) and abs((x * step + cell - x1) - inset) <= 1, (
        inset, x0, x1)


# --- Shift+V, and Shift held (Alt at first) ----------------------------------------------

def test_shift_v_is_the_key_alt_v_is_not(editable):
    app, _asked, _live = editable
    _page(app)                                          # the page built: its keys bound
    for seq in ("<Shift-V>", "<Shift-v>"):
        assert app.bind_all(seq), seq
    for seq in ("<Alt-v>", "<Alt-V>", "<KeyPress-Alt_L>", "<KeyRelease-Alt_L>"):
        # Tk's own on Windows alone: Alt is its menu key (why Alt was flaky)
        assert app.bind_all(seq).strip() in ("", "tk::WinMenuKey %W %N"), seq


def test_shift_v_pastes_into_the_empty_slots(editable):
    app, _asked, _live = editable
    _copied(app)
    page = _ship(app)
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    _click(page, *free[0])
    first = app.snapshot
    assert page.key_paste_empty(_key(page)) == "break"
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert len(app.held.changes) == 1


def test_holding_shift_shows_where_shift_v_would_put_them(editable):
    app, _asked, _live = editable
    _copied(app)
    page = _ship(app)
    taken = set(_stacks(page))
    picked = next((x, 0) for x in range(5) if (x, 0) not in taken)
    _click(page, *picked)
    step = page.cell + pages_inventory.GAP

    def cells():
        return sorted((int(c[0] // step), int(c[1] // step)) for c, _o, _d
                      in _rects(page, "paste_ok") + _rects(page, "paste_bad"))
    arranged = cells()
    page.key_shift(SimpleNamespace(widget=page.canvas), True)
    held = cells()
    want = itemclip.spots(page.container, picked, page._items_clip().payload, True)
    assert held == sorted(want) and held != arranged or held == sorted(want)
    page.key_shift(SimpleNamespace(widget=page.canvas), False)
    assert cells() == arranged                          # released: the arrangement again


def test_shift_for_a_capital_in_a_text_box_shows_nothing(editable):
    import tkinter as tk
    app, _asked, _live = editable
    page = _page(app)
    entry = tk.Entry(page)
    page.key_shift(SimpleNamespace(widget=entry), True)
    assert not page._shift
