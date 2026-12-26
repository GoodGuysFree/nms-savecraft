"""tests/test_inventory_paste.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_inventory_paste as main
from .mac import again

globals().update(again(main,
                       "test_ctrl_c_copies_the_stacks_picked",
                       "test_ctrl_click_picks_more_stacks_and_again_lets_one_go",
                       "test_ctrl_v_pastes_them_in_their_arrangement_and_dots_the_cells",
                       "test_the_cells_a_paste_would_fill_are_outlined_blue_or_red",
                       ))
