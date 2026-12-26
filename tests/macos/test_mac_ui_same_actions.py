"""tests/test_ui_same_actions.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_ui_same_actions as main
from .mac import again

globals().update(again(main,
                       "test_a_ship_offers_the_same_actions_in_the_same_order_on_every_page",
                       "test_a_side_panel_design_has_a_menu_of_its_buttons_and_del_removes_it",
                       "test_the_list_of_inventories_has_a_menu_of_its_row_buttons",
                       ))
