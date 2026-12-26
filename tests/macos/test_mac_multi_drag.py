"""tests/test_multi_drag.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_multi_drag as main
from .mac import again

globals().update(again(main,
                       "test_a_click_on_one_of_several_picked_keeps_them_all",
                       "test_ctrl_drag_of_several_copies_nothing",
                       "test_dragging_one_of_several_picked_moves_them_all",
                       ))
