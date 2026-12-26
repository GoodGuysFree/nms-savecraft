"""tests/test_jumps_sorts_and_lined_stacks.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_jumps_sorts_and_lined_stacks as main
from .mac import again

globals().update(again(main,
                       "test_only_the_stacks_copied_are_lined_green",
                       ))
