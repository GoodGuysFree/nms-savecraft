"""tests/test_select_text.py on a Mac (the macOS suite, tests/macos/conftest.py): the right-click
made is the Mac's (widgets.right_buttons), and the menu says the Mac's keys (Command+Shift+C:
widgets.key_words)."""
from __future__ import annotations

import tkinter as tk

from nms_savecraft.gui import widgets

from .. import test_select_text as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_a_list_s_own_menu_ends_with_copy_text",
       "test_a_list_with_no_menu_of_its_own_gets_one_of_copy_text",
       "test_another_menu_later_is_not_a_list_s")
_menus, _list, _labels, _clip, TAB = main._menus, main._list, main._labels, main._clip, main.TAB


def _right_click(tree, iid):
    box = tree.bbox(iid)
    tree.event_generate(widgets.right_buttons(tree)[0], x=box[0] + 5, y=box[1] + 3, rootx=10,
                        rooty=10)
    tree.update()


def test_a_list_s_own_menu_ends_with_copy_text(root, monkeypatch):
    shown = _menus(monkeypatch)
    tree, (long, short) = _list(root)
    menu = tk.Menu(tree, tearoff=False)

    def page_menu(e):
        menu.delete(0, "end")
        tree.selection_set(tree.identify_row(e.y))
        menu.add_command(label="Rename...")
        widgets.popup(menu, e.x_root, e.y_root)
    tree.bind(widgets.right_buttons(tree)[0], page_menu)
    _right_click(tree, short)
    assert shown == [menu]
    assert _labels(menu) == ["Rename...", "---", widgets.COPY_TEXT]
    assert str(menu.entrycget(2, "accelerator")) == widgets.key_words(tree, widgets.COPY_KEYS)
    root.clipboard_clear()
    menu.invoke(2)
    assert _clip(root) == TAB.join(("Short", "S2", "Hauler"))
    _right_click(tree, long)                        # made again: one Copy text
    assert _labels(menu) == ["Rename...", "---", widgets.COPY_TEXT]


def test_a_list_with_no_menu_of_its_own_gets_one_of_copy_text(root, monkeypatch):
    shown = _menus(monkeypatch)
    tree, (long, _short) = _list(root)
    _right_click(tree, long)
    assert len(shown) == 1 and _labels(shown[0]) == [widgets.COPY_TEXT]
    assert tree.selection() == (long,)              # the row right-clicked
    tree.event_generate(widgets.right_buttons(tree)[0], x=5, y=tree.winfo_height() - 3,
                        rootx=10, rooty=10)
    tree.update()
    assert len(shown) == 1                          # past the rows: none


def test_another_menu_later_is_not_a_list_s(root, monkeypatch):
    _menus(monkeypatch)
    tree, (long, _short) = _list(root)
    # a page that shows nothing and stops it: on the Mac's right-click
    tree.bind(widgets.right_buttons(tree)[0], lambda e: "break")
    _right_click(tree, long)
    root.update()
    other = tk.Menu(root, tearoff=False)
    other.add_command(label="Card action")
    widgets.popup(other, 0, 0)
    assert _labels(other) == ["Card action"]
