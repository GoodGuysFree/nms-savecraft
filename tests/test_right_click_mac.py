"""A right-click menu on every system. Tk on a Mac (its "aqua" windowing system) calls the right
button <Button-2>, and a Mac user without one Control-clicks; elsewhere it is <Button-3>. Every
menu is bound through one helper, so each opens on a Mac too, and Shift+F10 and the Menu key
still open it. The Mac is faked by Tk's windowing system name."""
from __future__ import annotations

import inspect
import re
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import pytest

from nms_savecraft.gui import listmenus, widgets

from .test_gui import fire

GUI = Path(__file__).resolve().parents[1] / "src" / "nms_savecraft" / "gui"


@pytest.fixture
def root():
    """A bare window. Tcl now and then fails to read its own init.tcl under many test
    processes at once (as test_gui.open_app says): that is retried."""
    for _ in range(3):
        try:
            r = tk.Tk()
            break
        except tk.TclError as exc:
            if "usable" not in str(exc) and "couldn't read file" not in str(exc):
                pytest.skip(f"no display: {exc}")
            time.sleep(0.2)
    else:
        pytest.fail("Tcl could not start three times running")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(widgets, "windowing_system", lambda widget: "aqua")


def test_the_right_button_is_button_3_on_windows_and_linux(root, monkeypatch):
    for system in ("win32", "x11"):
        monkeypatch.setattr(widgets, "windowing_system", lambda w, s=system: s)
        assert widgets.right_buttons(root) == ("<Button-3>",)


def test_on_a_mac_it_is_button_2_and_a_control_click(root, mac):
    assert widgets.right_buttons(root) == ("<Button-2>", "<Control-Button-1>")


def test_the_real_windowing_system_is_read_from_tk(root):
    assert widgets.windowing_system(root) == root.tk.call("tk", "windowingsystem")


def test_a_list_s_menu_opens_with_either_mac_click(root, mac, monkeypatch):
    tree = ttk.Treeview(root)
    tree.insert("", "end", iid="row")
    monkeypatch.setattr(tree, "identify_row", lambda y: "row")
    asked = []
    listmenus.on_right(tree, lambda iid: asked.append(iid))
    for sequence in ("<Button-2>", "<Control-Button-1>"):
        fire(tree, sequence)
    assert asked == ["row", "row"]
    assert not tree.bind("<Button-3>")


def test_bind_and_unbind_take_every_sequence(root, mac):
    frame = tk.Frame(root)
    widgets.bind_context(frame, lambda e: None)
    assert frame.bind("<Button-2>") and frame.bind("<Control-Button-1>")
    widgets.unbind_context(frame)
    assert not frame.bind("<Button-2>") and not frame.bind("<Control-Button-1>")


def test_bind_context_on_a_class_tag(root, mac):
    widgets.bind_context(root, lambda e: None, tag="RightClickTestTag")
    assert root.bind_class("RightClickTestTag", "<Button-2>")
    assert root.bind_class("RightClickTestTag", "<Control-Button-1>")


def test_a_list_that_copies_its_rows_has_its_menu_on_a_mac(root, mac):
    tree = ttk.Treeview(root)
    widgets.copies_rows(tree)
    assert tree.bind_class(widgets.COPY_TAG, "<Button-2>")
    assert tree.bind_class(widgets.COPY_MENU_TAG, "<Button-2>")


def test_the_menu_keys_open_the_menu_with_the_mac_s_right_button(root, mac, monkeypatch):
    frame = tk.Frame(root)
    sent = []
    monkeypatch.setattr(frame, "event_generate", lambda seq, **kw: sent.append(seq))
    widgets.open_menu_at(frame, 3, 4)
    assert sent == ["<Button-2>"]


def test_no_page_binds_the_right_button_by_hand():
    """Only the helper names the right button: a raw <Button-3> would be dead on a Mac."""
    helper = inspect.getsource(widgets.right_buttons)
    raw = [f"{p.name}:{n}" for p in sorted(GUI.glob("*.py"))
           for n, line in enumerate(p.read_text(encoding="utf-8").replace(helper, "")
                                    .splitlines(), 1)
           if re.search(r"<Button-[23]>", line)]
    assert raw == []
