"""The mouse wheel on Linux (X11): Tk 8.6 there sends it as buttons 4 and 5 (Shift and them:
the sideways wheel), never <MouseWheel>, so the views that scroll take those too, as on
Windows: the Ship slots page's views (every Scrolled one) and the Inventories grid. On Windows
buttons 4 and 5 stay the mouse's back and forward. X11 is told to the window, made-up saves."""
from __future__ import annotations

import sys

import pytest

from nms_savecraft.gui import widgets

from .test_gui import app, editable, world  # noqa: F401 - the fixtures
from .test_shipslots_scroll import _label_in, _page, _shown, _top_of, many_world, quiet  # noqa: F401


def _x11(monkeypatch):
    monkeypatch.setattr(widgets, "windowing_system", lambda widget: "x11")


def _button(widget, button, shift=False):
    widget.event_generate(f"<{'Shift-' if shift else ''}Button-{button}>")
    widget.update()


@pytest.fixture
def linux(monkeypatch):
    _x11(monkeypatch)


def test_the_wheel_scrolls_a_scrolled_view_on_linux(linux, many_world):
    window = many_world
    page = _page(window)
    _shown(window, page)
    grid = page.grid_view
    assert not grid.fits()
    card = _label_in(page.cards[0])
    _button(card, 5)                                # down
    one = grid.canvas.canvasy(0)
    assert one > 0
    _button(card, 4)                                # up
    assert _top_of(grid) == 0
    _button(grid.bar, 5)                            # over the scrollbar: the same step
    assert grid.canvas.canvasy(0) == one
    grid.canvas.yview_moveto(0.0)
    _button(card, 5, shift=True)                    # sideways: nothing here is wider
    assert _top_of(grid) == 0 and grid.canvas.xview() == (0.0, 1.0)


def test_the_wheel_scrolls_the_inventory_grid_on_linux(linux, editable):
    app, _asked, _live = editable
    app.deiconify()                                 # a button reaches a window shown
    page = app.show("inventories")
    app.update()
    cv = page.canvas
    moved = []
    cv.xview = lambda: (0.0, 0.5)                   # wider than the view
    cv.xview_scroll = lambda n, what: moved.append(("x", n))
    cv.yview_scroll = lambda n, what: moved.append(("y", n))
    for button, shift in ((5, False), (4, False), (5, True), (4, True)):
        _button(cv, button, shift)
    assert moved == [("y", 1), ("y", -1), ("x", 1), ("x", -1)]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own Tk")
def test_on_windows_buttons_4_and_5_are_not_the_wheel(editable):
    app, _asked, _live = editable
    assert widgets.windowing_system(app) == "win32"
    page = app.show("inventories")
    app.update()
    assert not page.canvas.bind("<Button-4>") and not page.canvas.bind("<Button-5>")
    assert app.bind_all("<Button-4>") and "go_back" in app.bind_all("<Button-4>")
