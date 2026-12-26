"""tests/test_clipboard_show_me.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_clipboard_show_me as main
from .mac import again

globals().update(again(main,
                       "test_show_me_leaves_the_view_alone_when_the_stacks_are_in_sight",
                       "test_stacks_copied_on_inventories_are_picked_again",
                       ))
