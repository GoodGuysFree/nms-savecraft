"""The test helpers speak the running system's input, so the same tests pass on a Mac: fire's
right-click is the one widgets.right_buttons names (<Button-2> on a Mac), and the bit of the key
that picks several is widgets.MODIFIER_BITS' (Command on a Mac). Checked here on any system by
saying the windowing system is a Mac's."""
from __future__ import annotations

import tkinter as tk

import pytest

from nms_savecraft.gui import widgets

from .test_gui import fire, system_of
from .test_right_click_mac import root  # noqa: F401 - the fixture


@pytest.mark.parametrize("system, button", [("aqua", "<Button-2>"), ("win32", "<Button-3>"),
                                            ("x11", "<Button-3>")])
def test_fire_s_right_click_is_the_system_s(root, monkeypatch, system, button):  # noqa: F811
    monkeypatch.setattr(widgets, "windowing_system", lambda w: system)
    heard = []
    frame = tk.Frame(root)
    frame.bind(button, lambda e: heard.append(button))
    fire(frame, "<Button-3>")
    assert heard == [button]


def test_the_pick_key_s_bit_is_the_system_s():
    assert system_of("darwin") == "aqua" and system_of("win32") == "win32"
    assert system_of("linux") == "x11"
    assert widgets.MODIFIER_BITS[system_of("darwin")]["ctrl"] == 0x0008     # Command
    assert widgets.MODIFIER_BITS[system_of("win32")]["ctrl"] == 0x0004      # Ctrl
