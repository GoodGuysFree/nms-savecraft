"""tests/test_tech_drag.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_tech_drag as main
from .mac import again

globals().update(again(main,
                       "test_several_picked_are_still_picked_when_gone_back_to",
                       ))
