"""The Ship slots page scrolls: the card grid and the side list
each scroll up and down when they do not fit, the mouse wheel scrolls the one under the pointer,
and dragging, wrapping, pictures and the look work as before. Made-up saves in temp folders,
the window shown at 1280x800; no real dialog opens."""
from __future__ import annotations

import dataclasses
import os
import tempfile
import time
from pathlib import Path
from nms_savecraft.gui import messagebox
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import pictures
from nms_savecraft.gui import actions
from nms_savecraft.gui import pages_shipslots as ps
from nms_savecraft.pictures import compose

from .test_corvettes import MINE, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, T1
from .test_shipslots_page import _page, window  # noqa: F401 - the window fixture


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No dialog opens and waits; pictures are tiny and fitted at once, as big as their box."""
    told: list = []
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: told.append(a))
    for name in ("askyesno", "askokcancel"):
        monkeypatch.setattr(messagebox, name, lambda *a, **k: False)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: None)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: None)
    tiny = compose.png_bytes(bytes([200, 50, 50, 255]) * 64, 8, 8)
    monkeypatch.setattr(pictures, "of_asset", lambda data, a, look: tiny)
    monkeypatch.setattr(pictures, "corvette_picture", lambda data, objects: tiny)
    monkeypatch.setattr(pictures, "fitted_png",
                        lambda png, w, h: compose.png_bytes(bytes(4 * w * h), w, h))
    return told


@pytest.fixture
def many_world(tmp_path):
    """One ship, eleven empty slots and five designs no ship uses."""
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    ships = [ship("Golden Vector", FIGHTER, 0x1)] + [empty_ship() for _ in range(11)]
    bases = [base("HomePlanetBase", MINE)] + [
        base("PlayerShipBase", MINE, n, parts=10 + n, ts=T1 + n) for n in range(6, 11)]
    testing.write_steam_save(live, 1, save("Lots", ships, bases), name="Lots",
                             saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _settle(window, page=None, rounds=12):
    """The window laid out, and the pictures drawn."""
    if page is not None:
        pump(window, lambda: page._job is None, seconds=20)
    for _ in range(rounds):
        window.update()
        time.sleep(0.01)


@pytest.fixture
def screen():
    """The screen to this test alone, while it asks the screen which window is under a point
    (a drag's hit-test): another test's window shown at once (pytest -n) would cover its
    window. A lock on a file, which the system lets go of if the test's process ends."""
    path = Path(tempfile.gettempdir()) / "nms-savecraft-tests-screen.lock"
    with open(path, "wb") as f:
        if os.name == "nt":
            import msvcrt
            deadline = time.monotonic() + 240
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def _shown(window, page, size="1280x800", on_top=False):
    """The window on the screen at ``size``; ``on_top``: above every other window, away from
    the screen's top left, where other tests' drags put their pictures."""
    window.deiconify()
    if on_top:
        w, h = (int(n) for n in size.split("x"))
        x = max(20, window.winfo_screenwidth() - w - 20)
        y = max(20, window.winfo_screenheight() - h - 60)
        window.geometry(f"{size}+{x}+{y}")
        window.attributes("-topmost", True)
        window.lift()
    else:
        window.geometry(f"{size}+20+20")
    _settle(window, page)
    pump(window, lambda: page.grid_view.canvas.winfo_height() > 100)
    _settle(window, page)


def _bottom(w) -> int:
    return w.winfo_rooty() + w.winfo_height()


def _top_of(view) -> float:
    return float(view.canvas.yview()[0])


def _centre(w) -> tuple[int, int]:
    return w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2


def _in_view(view, w) -> bool:
    canvas = view.canvas
    return w.winfo_rooty() >= canvas.winfo_rooty() and _bottom(w) <= _bottom(canvas)


def _wheel(widget, delta=-120, sideways=False):
    widget.event_generate("<Shift-MouseWheel>" if sideways else "<MouseWheel>", delta=delta)
    widget.update()


def _label_in(frame):
    todo = list(frame.winfo_children())
    while todo:
        w = todo.pop(0)
        if w.winfo_class() == "TLabel":
            return w
        todo.extend(w.winfo_children())
    raise AssertionError("no label")


def test_the_cards_scroll_up_and_down_when_their_rows_do_not_fit(window):
    """At 1280x800 the third row of cards was cut off, out of reach."""
    page = _page(window)
    _shown(window, page)
    grid = page.grid_view
    last = page.rings[11]
    assert not grid.fits() and grid.bar.winfo_ismapped()
    assert _bottom(last) > _bottom(grid.canvas)          # below the view at first
    grid.canvas.yview_moveto(1.0)
    _settle(window)
    assert _in_view(grid, last)
    grid.canvas.yview_moveto(0.0)
    _settle(window)
    assert _in_view(grid, page.rings[0])


def test_the_side_list_scrolls_and_its_designs_keep_their_height(many_world):
    """Five designs no ship uses were squeezed until they overlapped; the
    buttons stay in sight, under the list."""
    window = many_world
    page = _page(window)
    _shown(window, page)
    side = page.side_view
    assert len(page.rows) == 5
    assert not side.fits() and side.bar.winfo_ismapped()
    assert side.canvas.winfo_width() == side.winfo_width() - side.gutter
    rings = [page.side_rings[at] for at in sorted(page.side_rings)]
    for ring in rings:
        assert ring.winfo_height() >= ring.winfo_reqheight()
    for upper, lower in zip(rings, rings[1:]):
        assert upper.winfo_y() + upper.winfo_height() <= lower.winfo_y()
    # each design as wide as before: nothing of it is cut off by the scrollbar's room
    for ring in rings:
        assert ring.winfo_reqwidth() <= page.side_list.winfo_width()
    bar = page.side_bar
    assert bar.winfo_ismapped() and bar.winfo_y() + bar.winfo_height() <= page.side.winfo_height()
    assert _bottom(rings[-1]) > _bottom(side.canvas)
    side.canvas.yview_moveto(1.0)
    _settle(window)
    assert _in_view(side, rings[-1])


def test_a_list_that_fits_shows_no_scrollbar_and_the_wheel_leaves_it(window):
    page = _page(window, slot=2)                    # Other: every design belongs to a corvette
    _shown(window, page)
    side = page.side_view
    assert side.fits() and not side.bar.winfo_ismapped()
    # the scrollbar's room is kept: what is listed is as wide as when it shows (no rewrap)
    assert side.canvas.winfo_width() == side.winfo_width() - side.gutter
    _wheel(side.canvas)
    assert side.canvas.yview() == (0.0, 1.0)


def test_the_wheel_scrolls_the_part_under_the_pointer_and_only_that(many_world):
    """Tk on Windows sends the wheel's notches as multiples of 120; the sideways wheel comes as
    Shift and the wheel, and scrolls neither (nothing here is wider than its view)."""
    window = many_world
    page = _page(window)
    _shown(window, page)
    grid, side = page.grid_view, page.side_view
    assert not grid.fits() and not side.fits()
    card = _label_in(page.cards[0])
    row = _label_in(page.rows[min(page.rows)])
    _wheel(card)
    assert _top_of(grid) > 0 and _top_of(side) == 0
    _wheel(card, 120)
    assert _top_of(grid) == 0
    _wheel(row)
    assert _top_of(side) > 0 and _top_of(grid) == 0
    _wheel(row, 120)
    assert _top_of(side) == 0
    for w in (card, row, grid.canvas, side.canvas):
        _wheel(w, sideways=True)
        assert _top_of(grid) == 0 and _top_of(side) == 0
        assert grid.canvas.xview() == (0.0, 1.0) and side.canvas.xview() == (0.0, 1.0)
    _wheel(page.what)                                # the bar under the grid: not a list
    _wheel(page.side_note)                           # the side panel's words, over its list
    assert _top_of(grid) == 0 and _top_of(side) == 0


def test_a_notch_scrolls_as_far_as_inventories_and_over_the_scrollbar_too(many_world):
    """The same step as the Inventories grid: a notch a unit (a tenth of the view), two notches
    in one go two; over the scrollbar the same, not its own four."""
    window = many_world
    page = _page(window)
    _shown(window, page)
    grid = page.grid_view
    card = _label_in(page.cards[0])
    _wheel(card)
    one = grid.canvas.canvasy(0)
    assert one > 0
    grid.canvas.yview_moveto(0.0)
    _wheel(card, -240)
    assert abs(grid.canvas.canvasy(0) - 2 * one) <= 1          # a tenth of the view, rounded
    grid.canvas.yview_moveto(0.0)
    _wheel(grid.bar)
    assert grid.canvas.canvasy(0) == one


def test_a_drag_after_scrolling_lands_on_the_card_under_the_pointer(screen, window, monkeypatch):
    """Hit-testing asks the screen: after scrolling, a card is where it is shown, and one
    scrolled out of the view is under nothing. The second row's card is pressed where it shows:
    its middle is in view (since the bar under the cards has a fourth row at this width, as
    every menu entry has its button, and the second row's top is under the view's edge)."""
    page = _page(window)
    _shown(window, page, on_top=True)
    grid = page.grid_view
    grid.canvas.yview_moveto(1.0)
    _settle(window)
    dropped = []
    monkeypatch.setattr(page, "drop", lambda what, slot, **kw: dropped.append((what, slot)))
    assert _in_view(grid, page.rings[10])
    middle = _centre(page.cards[4])[1]
    assert grid.canvas.winfo_rooty() < middle < _bottom(grid.canvas)
    assert page._slot_at(*_centre(page.cards[4])) == 4
    assert page._slot_at(*_centre(page.cards[10])) == 10
    assert not _in_view(grid, page.cards[0])
    assert page._slot_at(*_centre(page.cards[0])) != 0
    x, y = _centre(page.cards[4])
    tx, ty = _centre(page.cards[10])
    page._press(SimpleNamespace(x_root=x, y_root=y), ("card", 4))
    page._motion(SimpleNamespace(x_root=tx, y_root=ty))
    assert str(page.rings[10].cget("highlightbackground")) == window.p["accent"]   # aimed at
    assert str(page.rings[9].cget("highlightbackground")) == window.p["border"]
    page._release(SimpleNamespace(x_root=tx, y_root=ty, state=0))
    assert dropped == [(("card", 4), 10)]


def test_the_wheel_scrolls_while_a_ship_is_dragged_to_a_row_out_of_view(screen, window,
                                                                        monkeypatch):
    """The first row's ship dragged to the third, out of view at first: the wheel, with the
    mouse button held, scrolls the cards, and the drop lands where the pointer is let go."""
    page = _page(window)
    _shown(window, page, on_top=True)
    grid = page.grid_view
    dropped = []
    monkeypatch.setattr(page, "drop", lambda what, slot, **kw: dropped.append((what, slot)))
    assert not _in_view(grid, page.cards[10])
    x, y = _centre(page.cards[0])
    page._press(SimpleNamespace(x_root=x, y_root=y), ("card", 0))
    page._motion(SimpleNamespace(x_root=x + 40, y_root=y + 40))
    under = _label_in(page.cards[4])
    # as many turns of the wheel as it takes: how far down the third row lies depends on the
    # layout (on a Mac the buttons above wrap to one more row, and the font size changes with
    # Ctrl+- / Ctrl++), so where card 10 is is looked at, never assumed
    for _ in range(60):
        if _in_view(grid, page.cards[10]):
            break
        under.event_generate("<MouseWheel>", delta=-120, state=0x0100)     # Button 1 held
        _settle(window)
    assert _top_of(grid) > 0 and _in_view(grid, page.cards[10])
    tx, ty = _centre(page.cards[10])
    page._motion(SimpleNamespace(x_root=tx, y_root=ty))
    page._release(SimpleNamespace(x_root=tx, y_root=ty, state=0x0100))
    assert dropped == [(("card", 0), 10)]


def test_a_design_dragged_from_the_scrolled_side_list_lands_on_a_card(screen, many_world,
                                                                      monkeypatch):
    window = many_world
    page = _page(window)
    _shown(window, page, on_top=True)
    page.side_view.canvas.yview_moveto(1.0)
    _settle(window)
    dropped = []
    monkeypatch.setattr(page, "drop", lambda what, slot, **kw: dropped.append((what, slot)))
    at = max(page.rows)
    assert _in_view(page.side_view, page.side_rings[at])
    x, y = _centre(page.rows[at])
    tx, ty = _centre(page.cards[1])
    page._press(SimpleNamespace(x_root=x, y_root=y), ("design", at))
    page._motion(SimpleNamespace(x_root=tx, y_root=ty))
    page._release(SimpleNamespace(x_root=tx, y_root=ty, state=0))
    assert dropped == [(("design", at), 1)]


def test_the_cards_lines_wrap_at_the_view_s_width(window):
    """The text used to fill only the left half of the box. The wrap
    width comes from the grid's view, which the window sizes, never from a card."""
    page = _page(window)
    _shown(window, page)
    canvas = page.grid_view.canvas
    assert page.grid_frame.winfo_width() == canvas.winfo_width()
    assert page._cell == canvas.winfo_width() // ps.ACROSS - 8
    for slot, labels in page.line_labels.items():
        for label in labels:
            assert int(str(label.cget("wraplength"))) == page._cell - page.WRAP_PAD
    for ring in page.rings.values():
        assert abs(ring.winfo_width() - (canvas.winfo_width() // ps.ACROSS - 8)) <= 8
    was = page._cell
    window.geometry("1500x800")
    _settle(window)
    assert page._cell == canvas.winfo_width() // ps.ACROSS - 8 and page._cell > was + 40
    # the pictures fitted to the new width: as wide as the box a card's picture has
    pump(window, lambda: page._resize_job is None and page._job is None, seconds=20)
    image = page.pictures[("card", 0)]
    assert image.width() == page._box("card", None)[0]


def test_a_refill_keeps_the_cards_and_the_place_scrolled_to(window):
    """A change held fills the page again: the cards that show the same are kept (no flicker)
    and the view stays where the user scrolled it."""
    page = _page(window)
    _shown(window, page)
    grid = page.grid_view
    grid.canvas.yview_moveto(1.0)
    _settle(window)
    where, rings = _top_of(grid), dict(page.rings)
    assert where > 0
    page.read()
    _settle(window, page)
    assert page.rings == rings and _top_of(grid) == where


def test_both_views_take_the_look_s_colours(window):
    page = _page(window)
    views = (page.grid_view, page.side_view)
    for view in views:
        assert str(view.canvas.cget("background")) == window.p["bg"]
    other = "dark" if window.p["bg"] == "#f0f0f0" else "light"
    before = window.p["bg"]
    window.settings = dataclasses.replace(window.settings, theme=other)
    window.retheme()
    assert window.p["bg"] != before
    for view in views:
        assert str(view.canvas.cget("background")) == window.p["bg"]


def test_larger_text_keeps_every_card_in_reach(window):
    """Ctrl and + makes every text larger: the cards grow, and the last one still scrolls into
    view."""
    page = _page(window)
    _shown(window, page)
    grid = page.grid_view
    tall = page.grid_frame.winfo_height()
    for _ in range(3):
        window.zoom(+1)
    _settle(window)
    assert page.grid_frame.winfo_height() > tall
    grid.canvas.yview_moveto(1.0)
    _settle(window)
    assert _in_view(grid, page.rings[11])
    window.zoom(0)
