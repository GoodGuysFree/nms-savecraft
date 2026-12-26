"""tests/test_drag_lines.py on a Mac (the macOS suite, tests/macos/conftest.py): the Mac's
wider fonts leave the Ship slots page's side panel at its least width, so its drag line is
tried the other way (toward the cards), where there is room."""
from __future__ import annotations

from .. import test_drag_lines as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_ship_slots_cards_and_side_panel_have_a_drag_line")


def test_ship_slots_cards_and_side_panel_have_a_drag_line(window):
    page = main._page(window)
    split = main._split(window, page.grid_view, page.side, "horizontal")
    window.update_idletasks()
    split.update()
    before = split.sashpos(0)
    split.sashpos(0, before - 40)
    split.update()
    assert split.sashpos(0) == before - 40
