"""A test window's Tcl now and then fails to start on some machines (e.g. Microsoft Store
Python, under many test processes at once): it cannot find or read one of its own library
files. That is tried again, never taken for "no display": a skipped test would hide whatever
it checks (the stranger's-machine run: two skipped on "couldn't read file .../auto.tcl")."""
from __future__ import annotations

import tkinter as tk

import pytest

from . import test_gui

GLITCHES = ("Can't find a usable init.tcl in the following directories: ...",
            'invalid command name "tcl_findLibrary"',
            'couldn\'t read file "C:/Program Files/WindowsApps/Python/tcl/tcl8.6/auto.tcl": '
            "no such file or directory")


@pytest.mark.parametrize("glitch", GLITCHES)
def test_a_tcl_start_glitch_is_tried_again(monkeypatch, glitch):
    tries = []

    class App:
        def __init__(self, **kw):
            tries.append(kw)
            if len(tries) < 2:
                raise tk.TclError(glitch)
    import nms_savecraft.gui.app as app_module
    monkeypatch.setattr(app_module, "App", App)
    monkeypatch.setattr(test_gui.time, "sleep", lambda s: None)
    assert isinstance(test_gui.open_app(x=1), App) and len(tries) == 2


def test_no_display_is_still_skipped(monkeypatch):
    class App:
        def __init__(self, **kw):
            raise tk.TclError("no display name and no $DISPLAY environment variable")
    import nms_savecraft.gui.app as app_module
    monkeypatch.setattr(app_module, "App", App)
    with pytest.raises(pytest.skip.Exception):
        test_gui.open_app()
