"""GGF 2026-12-29: inside dialogs and editors too, a button that cannot do anything is greyed,
and turns back on as soon as it could act (the "not allowed" pointer follows it)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import testing
from nms_savecraft.gui import actions, widgets

from .test_expedition_currencies import _place, _window_parts
from .test_expedition_currencies import window  # noqa: F401 - the fixture


def _off(button) -> bool:
    return button.instate(["disabled"])


def test_currencies_change_is_greyed_until_an_amount_differs(window):  # noqa: F811
    with testing.game_closed():
        actions.set_currencies(window, _place(window, 2))
        top, entries, _labels, buttons = _window_parts(window)
        change = buttons["Change"]
        assert _off(change)
        box = entries[(1, 1)]
        was = box.get()
        box.delete(0, "end")
        box.insert(0, "12345")
        assert not _off(change)
        box.delete(0, "end")
        box.insert(0, was)                  # back as the save has it: nothing to change
        assert _off(change)
        top.destroy()


def test_the_not_allowed_pointer_follows_a_greyed_button_in_a_dialog(window):  # noqa: F811
    """The pointer is bound to the button classes, so a dialog's own buttons get it too."""
    top = tk.Toplevel(window)
    b = ttk.Button(top, text="Change")
    b.pack()
    b.state(["disabled"])
    b.event_generate("<Enter>")
    window.update_idletasks()
    assert str(b.cget("cursor")) in (widgets.NOT_ALLOWED, "X_cursor")
    b.state(["!disabled"])
    b.event_generate("<Motion>")
    assert str(b.cget("cursor")) == ""
    top.destroy()


def test_choose_many_ok_is_greyed_while_nothing_or_a_refused_pick_is_picked(window):  # noqa: F811
    got = {}

    def wait(win):
        box = next(w for w in _all(win) if isinstance(w, tk.Listbox))
        ok = next(w for w in _all(win) if isinstance(w, ttk.Button) and w.cget("text") == "Go")
        box.selection_clear(0, "end")
        box.on_pick()
        got["none"] = _off(ok)
        box.selection_set(1)                # greyed with its reason
        box.on_pick()
        got["refused"] = _off(ok)
        box.selection_clear(0, "end")
        box.selection_set(0)
        box.selection_set(2)                # not allowed together
        box.on_pick()
        got["together"] = _off(ok)
        box.selection_clear(0, "end")
        box.selection_set(0)
        box.on_pick()
        got["fine"] = _off(ok)
        ok.invoke()
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(window, "wait_window", wait)
    mp.setattr(tk.Toplevel, "grab_set", lambda self: None)
    try:
        picked = actions.choose_many(window, window, "Which?", ["A", "B", "C"],
                                     lambda sel: len(sel) == 1, why=["", "too old", ""],
                                     title="Pick", ok="Go")
    finally:
        mp.undo()
    assert got == {"none": True, "refused": True, "together": True, "fine": False}
    assert picked == [0]


def _all(w):
    out, todo = [], [w]
    while todo:
        x = todo.pop()
        todo += x.winfo_children()
        out.append(x)
    return out


def test_enter_with_change_greyed_closes_the_editor(window):  # noqa: F811
    """Review 2026-12-30: with Change greyed (nothing changed), Enter closes the window, as it
    did before Change was greyed; with something to change, Enter changes."""
    top = tk.Toplevel(window)
    ok = ttk.Button(top, text="Change")
    ok.pack()
    did = []
    ok.configure(command=lambda: did.append("change"))
    widgets.enter_answers(top, ok, lambda: did.append("close"))
    top.focus_force()
    window.update()
    ok.state(["disabled"])
    top.event_generate("<Return>")
    window.update()
    ok.state(["!disabled"])
    top.event_generate("<Return>")
    window.update()
    assert did == ["close", "change"]
    top.destroy()
