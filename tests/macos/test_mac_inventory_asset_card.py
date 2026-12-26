"""tests/test_inventory_asset_card.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_inventory_asset_card as main
from .mac import again

globals().update(again(main,
                       "test_a_right_click_on_the_card_s_edges_opens_its_menu_too",
                       ))
