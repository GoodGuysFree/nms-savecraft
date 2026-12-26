"""tests/test_show_me_of_stacks_and_removals.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_show_me_of_stacks_and_removals as main
from .mac import again

globals().update(again(main,
                       "test_del_with_two_stacks_picked_removes_not_just_one",
                       ))
