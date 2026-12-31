"""A drag line between panels that share a page, where the split was fixed (need 30):
History's What changed above its Items; Ship slots'
cards beside the Designs no ship uses panel; Storage's assets above its items; the Before this
change window's two lists. Made-up saves."""
from __future__ import annotations

from tkinter import ttk

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture
from .test_ui_list_menus import _before_window


def _in(widget, container) -> bool:
    w = widget
    while w is not None:
        if w is container:
            return True
        w = w.master
    return False


def _split(container, first, second, orient):
    """The PanedWindow that holds ``first`` in one pane and ``second`` in the next."""
    w = first.master
    while w is not None and not isinstance(w, ttk.PanedWindow):
        w = w.master
    assert isinstance(w, ttk.PanedWindow), "no drag line above it"
    assert str(w.cget("orient")) == orient
    panes = [container.nametowidget(p) for p in w.panes()]
    at = next(i for i, p in enumerate(panes) if _in(first, p))
    assert at + 1 < len(panes) and _in(second, panes[at + 1]), "the other is not in the next pane"
    return w


def _drags(container, split) -> None:
    """The line moves where it is dragged: towards the side asked, as far as the panes' least
    sizes let it (on a Mac, with wider fonts, a pane may stop it short of 40 px, or one way
    only). Where it lands is read back, never assumed."""
    container.update_idletasks()
    split.update()
    before = split.sashpos(0)
    split.sashpos(0, before + 40)
    split.update()
    after = split.sashpos(0)
    if after > before:                  # it went the way asked, as far as there was room
        assert after <= before + 40, (before, after)
        return
    # held back (a Mac's wider fonts keep a pane at its least size: 827 asked 867, landed 823,
    # a tester's report): the other way from where it stood, which has room
    split.sashpos(0, before - 40)
    split.update()
    back = split.sashpos(0)
    assert back < before and back >= before - 40 - abs(before - after), (before, after, back)


def test_history_s_what_changed_and_items_have_a_drag_line(app):
    page = app.show("history")
    split = _split(app, page.changes, page.items, "vertical")
    _drags(app, split)


def test_ship_slots_cards_and_side_panel_have_a_drag_line(window):
    page = _page(window)
    split = _split(window, page.grid_view, page.side, "horizontal")
    _drags(window, split)


def test_storage_s_list_and_card_have_a_drag_line(app):
    page = app.show("storage")
    split = _split(app, page.tree, page.card_view, "horizontal")
    _drags(app, split)


def test_the_before_window_s_lists_have_a_drag_line(app):
    win = _before_window(app)
    try:
        split = _split(win, win.diffs, win.items, "vertical")
        _drags(win, split)
    finally:
        win.destroy()


# --- the Ship slots side panel's words, pictures and buttons follow its width ----------------

def _settle(win, n: int = 6) -> None:
    import time
    for _ in range(n):
        win.update()
        time.sleep(0.03)


def _side_drag(window, page, by: int) -> int:
    window.deiconify()
    window.geometry("1200x900")
    _settle(window)
    start = page.body.sashpos(0)
    page.body.sashpos(0, start + by)
    _settle(window)
    return page.side.winfo_width()


def test_r39_1_a_narrower_side_panel_wraps_its_words_and_keeps_its_buttons_whole(window):
    page = _page(window)
    width = _side_drag(window, page, +150)
    assert page.side_note.winfo_reqwidth() <= width - 10
    # never narrower than its buttons: Use for slot..., Remove..., Copy design to clipboard
    assert page.side_bar.winfo_reqwidth() <= width


def test_r39_1_a_wider_side_panel_uses_its_width(window):
    page = _page(window)
    before = page._box("design", None)[0]
    width = _side_drag(window, page, -250)
    assert int(str(page.side_note.cget("wraplength"))) >= width - 60
    assert page._box("design", None)[0] > before          # its pictures are drawn wider
