"""tests/test_stack_paste_edges.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_stack_paste_edges as main
from .mac import again

globals().update(again(main,
                       "test_the_preview_marks_a_stack_that_would_land_past_the_grid",
                       ))
