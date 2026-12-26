"""tests/test_paste_preview.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_paste_preview as main
from .mac import again

globals().update(again(main,
                       "test_the_stacks_copied_are_lined_green_while_on_the_clipboard",
                       ))
