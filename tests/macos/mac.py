"""A Mac's input for the main suite's tests (the macOS suite's conftest puts these in place of
the main suite's own while a test of this folder runs)."""
from __future__ import annotations

import functools
import re

from nms_savecraft.gui.widgets import MODIFIER_BITS, right_buttons

from ..test_gui import fire as windows_fire
from . import conftest
# the modules that define the main suite's Ctrl bit, loaded now: a test that imports it as it
# runs (``from .test_inventory_paste import CTRL``) gets the Mac's when _mac_input has put it
# there, whichever tests were collected
from .. import test_clipboard_show_me, test_inventory_paste  # noqa: F401, E402

#: The bit of the key that picks several in the main suite's made-up events (Windows' Ctrl),
#: and a Mac's (Command).
WINDOWS_CTRL = MODIFIER_BITS["win32"]["ctrl"]
CTRL = MODIFIER_BITS["aqua"]["ctrl"]


def fire(widget, sequence, x=0, y=0):
    """The main suite's ``fire`` with a Mac's right-click: <Button-3> (the test's right-click)
    becomes the one the Mac's mouse makes."""
    if sequence == "<Button-3>":
        sequence = right_buttons(widget)[0]
    command = re.search(r"\[(\S+)", widget.bind(sequence)).group(1)
    fields = ["0"] * 19                 # tkinter's %# %b %f %h %k %s %t %w %x %y ... %D
    fields[8], fields[9], fields[14] = str(x), str(y), str(widget)
    return widget.tk.call(command, *fields)


def _fixtures(module) -> dict:
    """The fixtures ``module`` defines or imports, by name."""
    return {name: obj for name, obj in vars(module).items()
            if type(obj).__name__ == "FixtureFunctionDefinition"
            or hasattr(obj, "_pytestfixturefunction")}


def again(module, *names: str) -> dict:
    """The tests ``names`` of the main suite's ``module``, to run in a module of this folder
    as they are, with a Mac's input (``globals().update(again(...))``), with that module's
    fixtures: the same fixtures, parameters and marks. On a Mac the originals are left out."""
    out = _fixtures(module)
    for name in names:
        original = getattr(module, name)

        @functools.wraps(original)
        def test(*args, __original=original, **kw):
            return __original(*args, **kw)
        out[name] = test
        conftest.ADAPTED.add(f"tests/{module.__name__.split('.')[-1]}.py::{name}")
    return out


def adapts(module, *names: str) -> None:
    """The main suite's tests ``names`` of ``module`` that a test of this folder replaces with
    a Mac version of its own: on a Mac the originals are left out."""
    for name in names:
        getattr(module, name)           # still there
        conftest.ADAPTED.add(f"tests/{module.__name__.split('.')[-1]}.py::{name}")
