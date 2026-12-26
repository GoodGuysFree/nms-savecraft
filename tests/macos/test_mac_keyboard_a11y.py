"""tests/test_keyboard_a11y.py on a Mac (the macOS suite, tests/macos/conftest.py): Shift+F10
makes the Mac's right-click (widgets.right_buttons), so a page's menu is bound to that one."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nms_savecraft.gui import widgets

from .. import test_keyboard_a11y as main
from .mac import adapts, again, fire

globals().update(again(main))
adapts(main, "test_shift_f10_shows_the_row_s_menu_where_the_keyboard_is",
       "test_a_card_the_keyboard_reaches_chooses_opens_and_shows_its_menu")
_list, _run, _settle = main._list, main._run, main._settle


def test_shift_f10_shows_the_row_s_menu_where_the_keyboard_is(root, monkeypatch):
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    tree, iids = _list(root)
    rows = []
    menu = tk.Menu(tree, tearoff=False)

    def page_menu(e):
        rows.append(tree.identify_row(e.y))
        menu.delete(0, "end")
        menu.add_command(label="Rename...")
        widgets.popup(menu, e.x_root, e.y_root)
    tree.bind(widgets.right_buttons(tree)[0], page_menu)
    tree.focus(iids[2])
    assert _run(tree, widgets.COPY_TAG, "<Shift-F10>") == "break"     # down: nothing yet
    _settle(root)
    assert shown == []
    assert _run(tree, widgets.COPY_TAG, "<KeyRelease-F10>") == "break"
    _settle(root)
    assert rows == [iids[2]] and shown == [menu]
    assert tree.selection() == (iids[2],)
    labels = [str(menu.entrycget(i, "label")) for i in range(menu.index("end") + 1)
              if menu.type(i) == "command"]
    assert labels == ["Rename...", widgets.COPY_TEXT]


def test_a_card_the_keyboard_reaches_chooses_opens_and_shows_its_menu(root, monkeypatch):
    grid = ttk.Frame(root)
    grid.pack()
    chosen, opened, menus = [], [], []
    rings = []
    for n in range(4):
        ring = tk.Frame(grid, highlightthickness=3)
        ring.grid(row=n // 2, column=n % 2)
        card = ttk.Frame(ring, width=60, height=40)
        card.pack()
        card.bind(widgets.right_buttons(card)[0], lambda e, k=n: menus.append(k))
        widgets.card_keys(ring, card, lambda k=n: chosen.append(k), lambda k=n: opened.append(k))
        rings.append(ring)
    root.update()
    assert all(str(r.cget("takefocus")) == "1" for r in rings)
    fire(rings[0], "<FocusIn>")
    fire(rings[0], "<Return>")
    fire(rings[0], "<Shift-F10>")
    fire(rings[0], "<KeyRelease-F10>")
    _settle(root)
    assert chosen == [0] and opened == [0] and menus == [0]

    def keyboard_on():
        return str(root.tk.call("focus", "-lastfor", root))
    widgets._card_beside(rings[0], 0, 1)                    # Right: the next card
    assert keyboard_on() == str(rings[1])
    widgets._card_beside(rings[1], 1, 0)                    # Down: the card under it
    assert keyboard_on() == str(rings[3])
    widgets._card_beside(rings[3], 0, -1)                   # Left
    assert keyboard_on() == str(rings[2])
