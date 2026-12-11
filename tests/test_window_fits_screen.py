"""A long window fits a small screen: Edit ship (taller than a 768-px screen at 100%) keeps its
body in a view that scrolls, its Change and Cancel always in view under it, and opens no taller
than the screen's work area; on a big screen it opens at its whole size, as before. The screen
is made up (its work area faked); the windows are never shown on it."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import shipeditor
from nms_savecraft.gui import scrolling, widgets
from nms_savecraft.gui.widgets import px

from .test_editship_controls import data, run, seeded  # noqa: F401 - the fixtures
from .test_outfits_page import _page as _outfits_page
from .test_outfits_page import window  # noqa: F401 - the fixture
from .test_outfits_page import world  # noqa: F401 - the fixture
from .test_ship_editor_gui import editor  # noqa: F401 - the fixture

SMALL = (0, 0, 1366, 520)               # a work area shorter than Edit ship
BIG = (0, 0, 2560, 2400)


def _screen(monkeypatch, area):
    monkeypatch.setattr(widgets, "work_area", lambda *_a, **_k: area)


def _measure(editor, data, monkeypatch, area):
    _screen(monkeypatch, area)
    s = shipeditor.read(seeded(), "base", 0, data)
    seen = {}

    def steps(win):
        win.update()
        view, change = win.view, win.parts["change"]
        seen["height"] = win.winfo_reqheight()
        seen["fits"] = view.fits()
        seen["whole"] = view.inner.winfo_reqheight()
        seen["asked"] = int(view.canvas.cget("height"))
        bottom = win.winfo_rooty() + win.winfo_height()
        seen["buttons_in_view"] = all(
            b.winfo_ismapped() and b.winfo_rooty() + b.winfo_height() <= bottom
            for b in (change, win.parts["cancel"]))
        if not seen["fits"]:            # the wheel over the body scrolls it
            label = win.parts["name"]
            scrolling._wheel(SimpleNamespace(widget=label, delta=-120))
            win.update_idletasks()
            seen["scrolled"] = view.canvas.canvasy(0)
        for _ in range(3):              # it asks once and stays: no resize loop
            win.update()
        seen["steady"] = win.winfo_reqheight() == seen["height"]
        win.parts["cancel"].invoke()
    editor.deiconify()                  # its window shown, so is Edit ship over it
    editor.geometry("900x400+0+0")
    try:
        run(editor, s, data, steps)
    finally:
        editor.withdraw()
    return seen


def test_edit_ship_fits_a_small_screen_its_buttons_in_view_and_its_body_scrolls(
        editor, data, monkeypatch):
    seen = _measure(editor, data, monkeypatch, SMALL)
    assert seen["whole"] > SMALL[3]                 # taller than the screen as it was
    assert seen["height"] + px(editor, widgets.TITLE_BAR) <= SMALL[3], seen
    assert seen["buttons_in_view"] and not seen["fits"]
    assert seen["scrolled"] > 0
    assert seen["steady"]


def test_edit_ship_opens_at_its_whole_size_on_a_big_screen(editor, data, monkeypatch):
    seen = _measure(editor, data, monkeypatch, BIG)
    assert seen["fits"] and seen["asked"] == seen["whole"]
    assert seen["buttons_in_view"] and seen["steady"]


@pytest.mark.parametrize("area", [SMALL, BIG])
def test_a_window_is_placed_within_the_work_area(editor, monkeypatch, area):
    import tkinter as tk
    _screen(monkeypatch, area)
    win = tk.Toplevel(editor)
    tk.Frame(win, width=400, height=300).pack()
    placed = []
    win.geometry = placed.append
    try:
        widgets.centre_over(win, editor)
        x, y = (int(v) for v in placed[0].split("+")[1:])
        assert area[0] <= x and x + 400 <= area[2]
        assert area[1] <= y and y + 300 + px(win, widgets.TITLE_BAR) <= area[3]
    finally:
        win.destroy()


def test_the_outfits_scroll_in_a_short_window_and_the_last_one_s_buttons_are_reached(
        window):
    """Two rows of outfit pictures are taller than a 768-px screen leaves the page: they scroll,
    and what is below the view is brought into it."""
    page = _outfits_page(window)
    window.minsize(1, 1)
    window.deiconify()
    window.geometry("1000x420+0+0")
    try:
        window.update()
        view = page.scroller
        assert page.tiles and page.tiles[-1].master is view.inner
        assert not view.fits()
        last = [w for w in _all(page.tiles[-1]) if w.winfo_class() == "TButton"][-1]
        view.bring(last)
        window.update()
        top = view.canvas.winfo_rooty()
        bottom = top + view.canvas.winfo_height()
        assert view.canvas.canvasy(0) > 0
        assert top <= last.winfo_rooty() and last.winfo_rooty() + last.winfo_height() <= bottom
    finally:
        window.withdraw()


def _all(widget):
    for child in widget.winfo_children():
        yield child
        yield from _all(child)
