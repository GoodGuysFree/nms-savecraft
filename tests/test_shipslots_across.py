"""Ctrl+C a ship on the Ship slots page, pick another save, pick an empty slot and Ctrl+V it
there: picking a save leaves the keyboard in its
list, which is no text box (it only picks), so Ctrl+C and Ctrl+V still copy and paste ships.
Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import testing

from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture


class _Key:
    def __init__(self, widget):
        self.widget = widget


def test_a_ship_copied_in_one_save_pastes_into_another_s_empty_slot(window):
    page = _page(window, 1)
    ship = next(c for c in page.slots.cards if c.asset is not None and c.asset.kind == "ship")
    page.select(ship.slot)
    # the keyboard is in the save list, as it is right after picking a save there
    assert page.key_copy(_Key(page.save_box)) == "break"
    assert window.clipboard.clip is not None
    page = _page(window, 2)
    empty = next(c.slot for c in page.slots.cards if c.asset is None)
    page.select(empty)
    with testing.game_closed():
        assert page.key_paste(_Key(page.save_box)) == "break"
    assert len(window.held) == 1
    assert [p.slot for p, _e in window.held.changes[0].parts] == [2]


def test_a_box_one_types_in_keeps_its_own_copy_and_paste(window):
    from tkinter import ttk
    page = _page(window, 1)
    page.select(next(c.slot for c in page.slots.cards if c.asset is not None))
    box = ttk.Entry(page)
    try:
        assert page.key_copy(_Key(box)) is None and window.clipboard.clip is None
    finally:
        box.destroy()
