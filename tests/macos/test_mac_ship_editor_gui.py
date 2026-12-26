"""tests/test_ship_editor_gui.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_ship_editor_gui as main
from .mac import again

globals().update(again(main,
                       "test_edit_ship_is_the_first_entry_of_every_ship_menu_and_the_bar",
                       ))
