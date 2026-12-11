"""Savecraft starts faster (reading the save took 3 seconds):

1. The vault's history is read after the saves are shown, not meanwhile: the two reads shared
   one Python, and the Inventories page's read of the save took three times as long.
2. The inventory grid is drawn at once and its icons come right after, a few at a time, the
   cells in view first: a first draw no longer waits for every icon to be read and scaled.

Made-up saves."""
from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

import pytest

from nms_savecraft.gui import app as app_module
from nms_savecraft.gui import loader, pages_inventory

from .test_gui import close, editable, open_app, pump, world  # noqa: F401 - the fixtures


# --- 1. the history after the saves ------------------------------------------------------------

def _first_start(world, tmp_path, monkeypatch, deliver=None):
    live, settings, cache = world
    shown, calls = [], []
    real_load = loader.load

    def load(settings, cache, **kw):
        calls.append((kw.get("history"), len(shown)))
        return real_load(settings, cache, **kw)
    monkeypatch.setattr(loader, "load", load)
    real_deliver = app_module.App._deliver

    def delivered(page, snap):
        if deliver is not None:
            deliver()
        ok = real_deliver(page, snap)
        shown.append(snap)
        return ok
    monkeypatch.setattr(app_module.App, "_deliver", staticmethod(delivered))
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=True,
                      watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    return window, calls


def test_the_vault_history_is_read_only_after_the_saves_are_shown(world, tmp_path, monkeypatch):
    window, calls = _first_start(world, tmp_path, monkeypatch)
    try:
        assert pump(window, lambda: len(calls) == 2 and not window._loading)
        (saves, history) = calls
        assert saves == (False, 0)                  # the saves alone, first
        assert history[0] is True
        assert history[1] > 0, "the history was read before the saves were shown"
    finally:
        close(window)


def test_a_window_that_fails_to_show_the_saves_still_gets_the_history(world, tmp_path,
                                                                      monkeypatch):
    """The history waits for the saves to be shown, never for ever."""
    def broken():
        raise RuntimeError("a page broke")
    window, calls = _first_start(world, tmp_path, monkeypatch, deliver=broken)
    try:
        assert pump(window, lambda: len(calls) == 2, seconds=20)
        assert calls[1][0] is True
    finally:
        close(window)


# --- 2. the grid at once, its icons right after ------------------------------------------------

@pytest.fixture
def grid(editable, monkeypatch):
    """The Inventories page with every item given an icon file that is not read yet."""
    import tkinter as tk
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    data = app.snapshot.data
    real_item = data.item

    def item(item_id, kind=None):
        found = real_item(item_id, kind)
        return replace(found, icon=Path(f"{item_id}.png")) if found is not None else None
    monkeypatch.setattr(data, "item", item)
    blank = tk.PhotoImage(master=app, width=4, height=4)
    read, ready = [], set()

    def icon(path, size, grow=False):
        read.append(path)
        ready.add(path)
        return blank
    monkeypatch.setattr(app, "icon", icon)
    monkeypatch.setattr(app, "icon_ready", lambda path, size, grow=False: path in ready)
    filled = [s for s in page.container.slots if s.item]
    assert filled
    return app, page, read, ready, filled


def _icons(cv, s):
    return cv.find_withtag(f"icon{s.x}_{s.y}")


def test_the_grid_is_drawn_at_once_and_its_icons_come_right_after(grid):
    app, page, read, _ready, filled = grid
    page.draw()
    cv = page.canvas
    assert read == []                               # no icon read before the grid is drawn
    for s in filled:                                # every name and square is there at once
        assert cv.find_withtag(f"name{s.x}_{s.y}") and cv.find_withtag(f"cell{s.x}_{s.y}")
        assert not _icons(cv, s)
    assert pump(app, lambda: all(_icons(cv, s) for s in filled), seconds=10)
    order = cv.find_all()
    for s in filled:
        (icon,) = _icons(cv, s)
        (square,) = cv.find_withtag(f"cell{s.x}_{s.y}")
        names = cv.find_withtag(f"name{s.x}_{s.y}")
        # over its square, under its name: as the grid drew it before
        assert order.index(square) < order.index(icon) < min(order.index(n) for n in names)


def test_an_icon_already_read_is_drawn_with_the_grid(grid):
    app, page, read, ready, filled = grid
    ready.update(Path(f"{s.item}.png") for s in filled)
    page.draw()
    cv = page.canvas
    assert all(_icons(cv, s) for s in filled)
    assert getattr(page, "_icon_job", None) is None     # nothing left to come


def test_the_icons_come_a_few_at_a_time(grid, monkeypatch):
    app, page, read, _ready, filled = grid
    monkeypatch.setattr(pages_inventory, "GRID_ICON_BATCH", 1)
    page.draw()
    page._next_icons(page._icon_gen, list(page._icon_queue), page._icon_size)
    assert len(read) == 1                           # one batch: one icon, the rest after


def test_a_new_draw_drops_the_icons_still_coming_for_the_old_one(grid):
    app, page, read, _ready, filled = grid
    page.draw()
    page.draw()                                     # again, before any icon came
    cv = page.canvas
    assert pump(app, lambda: all(_icons(cv, s) for s in filled), seconds=10)
    time.sleep(0.05)
    app.update()
    assert all(len(_icons(cv, s)) == 1 for s in filled)     # never two on one cell


def test_the_cells_in_view_get_their_icons_first():
    cells = [(x, y) for y in range(5) for x in range(3)]
    # the view shows rows 3 and 4 (cells 50 px, 5 px apart), all three columns
    first = pages_inventory.icon_order(cells, view=(0, 165, 200, 300), step=55, cell=50)
    assert first[:6] == [(0, 3), (1, 3), (2, 3), (0, 4), (1, 4), (2, 4)]
    assert first[6:] == [(x, y) for y in range(3) for x in range(3)]
    # a narrow view: column 2 only, rows 0 and 1
    first = pages_inventory.icon_order(cells, view=(110, 0, 160, 105), step=55, cell=50)
    assert first[:2] == [(2, 0), (2, 1)]
