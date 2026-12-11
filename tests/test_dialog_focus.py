"""A window that closes on Esc has the keyboard as it opens (it used to need a click inside before
Esc closed it), unless a field in it has the keyboard already (Add item's search box)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft.gui import widgets


@pytest.fixture(scope="module")
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    r.withdraw()
    yield r
    r.destroy()


def test_a_window_that_closes_on_esc_takes_the_keyboard(root):
    win = tk.Toplevel(root)
    asked = []
    win.focus_force = lambda: asked.append("window")
    win.focus_get = lambda: None                        # the keyboard is elsewhere
    widgets.closes_on_escape(win)
    root.update()
    assert asked == ["window"]


def test_a_field_with_the_keyboard_keeps_it(root):
    win = tk.Toplevel(root)
    entry = ttk.Entry(win)
    entry.pack()
    asked = []
    win.focus_force = lambda: asked.append("window")
    win.focus_get = lambda: entry                       # Add item's search box has it
    widgets.closes_on_escape(win)
    root.update()
    assert asked == []


def test_a_window_gone_before_it_is_shown_is_left_alone(root):
    win = tk.Toplevel(root)
    widgets.closes_on_escape(win)
    win.destroy()
    root.update()                                       # no error


def test_the_inventory_s_move_and_copy_picker_takes_the_keyboard(root, monkeypatch):
    """Move to / Copy to another inventory and another save opened windows that did not close
    with Esc at once; they use one picker window."""
    from types import SimpleNamespace

    from nms_savecraft.gui import actions
    given = []

    def recorded(win):
        given.append(win)
        win.after(100, win.destroy)                     # as Esc would
    monkeypatch.setattr(actions, "closes_on_escape", recorded)
    app = SimpleNamespace(p={"bg": "#ffffff"})
    assert actions.choose(root, app, "Move it into which inventory?", ["Ship", "Freighter"],
                          title="Move") is None
    assert len(given) == 1


def test_no_window_of_savecraft_binds_esc_without_taking_the_keyboard():
    """Every window that closes on Esc does it through widgets.closes_on_escape, which gives
    it the keyboard as it opens."""
    import re
    from pathlib import Path

    import nms_savecraft.gui as gui
    found = []
    for path in Path(gui.__file__).parent.glob("*.py"):
        if path.name == "widgets.py":
            continue
        text = path.read_text(encoding="utf-8")
        found += [f"{path.name}: {m.group(0)}" for m in
                  re.finditer(r'\w+\.bind\("<Escape>", lambda e: \w+\.destroy\(\)\)', text)]
    assert found == []
