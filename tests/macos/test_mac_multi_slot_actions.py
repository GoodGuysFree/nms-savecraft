"""tests/test_multi_slot_actions.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_multi_slot_actions as main
from .mac import again

globals().update(again(main,
                       "test_an_action_on_one_stack_at_a_time_is_greyed_with_several_picked",
                       "test_damage_the_slot_with_two_picked_damages_both",
                       "test_remove_with_two_picked_removes_both",
                       ))
