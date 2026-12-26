"""tests/test_changes_menu.py on a Mac (the macOS suite, tests/macos/conftest.py): both lists
answer the Mac's right-click (widgets.right_buttons), not Windows' <Button-3>."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft.gui.widgets import right_buttons

from .. import test_changes_menu as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_a_right_click_on_nothing_offers_nothing")


def test_a_right_click_on_nothing_offers_nothing(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = main._window(live, data, vault, tmp_path)
        try:
            page = window.show("changes")
            assert main._labels(page.row_menu(page.tree, "")) == []
            right = right_buttons(page.tree)[0]
            assert page.tree.bind(right) and page.held_tree.bind(right)
        finally:
            main.close(window)
