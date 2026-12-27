"""The keys and mouse gestures on a Mac. Tk on a Mac (its "aqua" windowing system) makes
Control+click the right-click, so Command takes Ctrl's place there: every Ctrl shortcut works
with Command too (Ctrl still works), Command+click picks several, Command+drag copies, and
Option is Alt. Windows and Linux are unchanged. Each system's modifier bits are read by one
helper. The Mac is faked by Tk's windowing system name."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft.gui import pages_inventory, shortcuts, widgets

from .test_gui import app, editable, fire, world  # noqa: F401 - the fixtures
from .test_inventory_paste import _page, _stacks
from .test_right_click_mac import mac, root  # noqa: F401 - the fixtures
from .test_shipslots_page import _page as _slots_page
from .test_shipslots_page import window  # noqa: F401 - the fixture

COMMAND, OPTION = 0x0008, 0x0010            # Tk aqua: Mod1, Mod2


def _on(monkeypatch, system):
    monkeypatch.setattr(widgets, "windowing_system", lambda w: system)


@pytest.mark.parametrize("system, ctrl, alt, neither", [
    ("win32", 0x0004, 0x20000, 0x0008),     # 0x0008 is Num Lock on Windows
    ("x11", 0x0004, 0x0008, 0x0010),        # Mod1 is Alt; Mod2 is Num Lock
    ("aqua", COMMAND, OPTION, 0x0004),      # Control+click is the right-click there
])
def test_each_system_s_modifier_bits(root, monkeypatch, system, ctrl, alt, neither):
    _on(monkeypatch, system)
    assert widgets.holds(root, SimpleNamespace(state=ctrl), "ctrl")
    assert widgets.holds(root, SimpleNamespace(state=alt), "alt")
    assert not widgets.holds(root, SimpleNamespace(state=neither), "ctrl")
    assert not widgets.holds(root, SimpleNamespace(state=neither), "alt")
    assert not widgets.holds(root, SimpleNamespace(), "ctrl")      # a made-up event


def test_a_ctrl_key_has_its_command_key_too_on_a_mac(root, mac):
    assert widgets.with_command(root, "<Control-c>", "<Control-Shift-C>", "<Shift-V>") == (
        "<Control-c>", "<Control-Shift-C>", "<Shift-V>", "<Command-c>", "<Command-Shift-C>")


def test_elsewhere_only_ctrl(root, monkeypatch):
    for system in ("win32", "x11"):
        _on(monkeypatch, system)
        assert widgets.with_command(root, "<Control-c>", "<Shift-V>") == ("<Control-c>",
                                                                           "<Shift-V>")


def test_the_words_say_command_on_a_mac(root, monkeypatch):
    said = "Ctrl+click to pick more, Ctrl-drag to copy, Ctrl+Shift+C, Ctrl or Shift, Ctrl+Space"
    _on(monkeypatch, "win32")
    assert widgets.key_words(root, said) == said
    _on(monkeypatch, "aqua")
    # Command+Space is the Mac's Spotlight: Ctrl+Space stays as it is
    assert widgets.key_words(root, said) == ("⌘+click to pick more, ⌘-drag to copy, ⌘+Shift+C, "
                                             "⌘ or Shift, Ctrl+Space")


def _command(sequence: str) -> str:
    """``sequence``'s Command one; Tk 9 spells <Control-Key--> as <Control-Key-minus>."""
    return sequence.replace("Control-", "Command-").replace("-Key-->", "-Key-minus>")


def _bound(widget, sequences, tag=None):
    return [s for s in sequences if (widget.bind_class(tag, s) if tag else widget.bind_all(s))]


def test_every_ctrl_key_of_the_window_works_with_command_on_a_mac(mac, app):  # noqa: F811
    app.show("inventories")
    app.show("shipslots")
    app.show("assets")
    app.update()
    ctrl = [s for s in app.bind_all() if "Control-" in s]
    assert ctrl                                     # Ctrl+Z, zoom, Ctrl+C/V of the pages
    missing = [s for s in ctrl if not app.bind_all(_command(s))]
    assert missing == []
    tree_keys = [s for s in app.bind_class("Treeview") if "Control-" in s]
    assert tree_keys and [s for s in tree_keys if not app.bind_class(
        "Treeview", _command(s))] == []
    grid = app.pages["inventories"].canvas
    assert grid.bind("<Command-space>") and grid.bind("<Command-Up>")


def test_the_shortcuts_window_shows_command_on_a_mac(mac, app):  # noqa: F811
    win = shortcuts.show(app)
    try:
        rows = [win.tree.set(k, "keys") for g in win.tree.get_children()
                for k in win.tree.get_children(g)]
        assert "⌘+Z" in rows and not any("Ctrl+Z" in r for r in rows)
    finally:
        win.destroy()


def test_command_click_picks_more_stacks_on_a_mac_and_ctrl_does_not(editable, monkeypatch):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _on(monkeypatch, "aqua")
    step = page.cell + pages_inventory.GAP

    def click(cell, state):
        at = SimpleNamespace(x=cell[0] * step + 10, y=cell[1] * step + 10, state=state)
        page._press(at)
        page._release(at)

    click(a, 0)
    click(b, COMMAND)
    assert page.picked_cells() == {a, b}
    click(b, COMMAND)           # and lets one go
    click(b, 0x0004)            # Control on a Mac is no pick (Tk makes it the right-click)
    assert page.picked_cells() == {b}


def test_the_inventory_hint_says_command_on_a_mac(mac, app):  # noqa: F811
    page = app.show("inventories")
    words = [str(w.cget("text")) for w in _labels(page)]
    assert any("⌘+click to pick more" in t for t in words)


def _labels(widget):
    out = []
    for w in widget.winfo_children():
        if w.winfo_class() == "TLabel":
            out.append(w)
        out += _labels(w)
    return out


@pytest.mark.parametrize("system, state, expected", [
    ("win32", 0x20000, (False, True)), ("win32", 0x0004, (True, False)),
    ("x11", 0x0008, (False, True)), ("x11", 0x0004, (True, False)),
    ("aqua", OPTION, (False, True)), ("aqua", COMMAND, (True, False)),
    ("aqua", 0x0004, (False, False)),
])
def test_a_ship_drag_s_copy_and_design_copy_by_system(window, monkeypatch,  # noqa: F811
                                                      system, state, expected):
    page = _slots_page(window)
    _on(monkeypatch, system)
    seen = []
    page.drop = lambda what, slot, ctrl=False, alt=False: seen.append((ctrl, alt))
    page._slot_at = lambda x, y: 9
    page._drag = {"what": ("card", 0), "x": 0, "y": 0, "moved": True}
    page._release(SimpleNamespace(x_root=50, y_root=50, state=state))
    assert seen == [expected]


def test_command_click_picks_more_in_a_list_of_choices_on_a_mac(root, mac, monkeypatch):
    """Tk's own list takes Control+click for it on a Mac too; Command+click is the Mac's."""
    import tkinter as tk
    box = tk.Listbox(root, selectmode="extended")
    for name in ("Wear it now", "Into Outfit 1"):
        box.insert("end", name)
    box.selection_set(0)
    widgets.command_click_toggles(box)
    # a hidden test window lays out no rows: the click is on the second one
    monkeypatch.setattr(box, "index", lambda at: 1 if at.startswith("@") else at)
    fire(box, "<Command-Button-1>", 2, 20)
    assert box.curselection() == (0, 1)
