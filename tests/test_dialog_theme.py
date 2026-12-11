"""Every dialog follows the look (the outfit slot question had a white background): a plain Tk list
and a dialog window take the palette's colours, in the dark look and when the look changes. Made-up
saves."""
from __future__ import annotations

import tkinter as tk

from nms_savecraft import config

from .test_gui import close, open_app, pump, world  # noqa: F401 - fixture


def _colours(widget, *options):
    return tuple(str(widget.cget(o)) for o in options)


def test_a_list_and_a_dialog_window_take_the_look_s_colours(world, tmp_path):
    live, _settings, cache = world
    win = open_app(settings=config.Settings(theme="dark"), folders=[live], cache_dir=cache,
                   history=False, watch=False)
    try:
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        p = win.p
        dialog = tk.Toplevel(win)
        box = tk.Listbox(dialog)
        assert str(dialog.cget("background")) == p["bg"]
        assert _colours(box, "background", "foreground", "selectbackground",
                        "selectforeground") == (p["field"], p["fg"], p["sel_bg"], p["sel_fg"])
        assert str(box.cget("highlightbackground")) == p["border"]
        win.settings = config.Settings(theme="light")
        win.retheme()                                   # changed at once, the open one too
        assert str(dialog.cget("background")) == win.p["bg"]
        assert _colours(box, "background", "selectbackground") == (win.p["field"],
                                                                   win.p["sel_bg"])
        dialog.destroy()
        dialog = tk.Toplevel(win)
        box = tk.Listbox(dialog)
        assert _colours(box, "background", "foreground") == (win.p["field"], win.p["fg"])
        assert str(dialog.cget("background")) == win.p["bg"]
        dialog.destroy()
    finally:
        close(win)


def test_a_question_s_buttons_box_and_words_take_the_dark_look(world, tmp_path):
    """Rename save... was in light colours in the dark look: its plain Tk buttons, box, words and
    frame (as tkinter's simpledialog makes them) take the palette's colours."""
    live, _settings, cache = world
    win = open_app(settings=config.Settings(theme="dark"), folders=[live], cache_dir=cache,
                   history=False, watch=False)
    try:
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        p = win.p
        dialog = tk.Toplevel(win)
        frame, words = tk.Frame(dialog), tk.Label(dialog, text="New name for the save:")
        box, button = tk.Entry(dialog), tk.Button(dialog, text="OK")
        assert str(frame.cget("background")) == p["bg"]
        assert _colours(words, "background", "foreground") == (p["bg"], p["fg"])
        assert _colours(box, "background", "foreground", "insertbackground") == \
            (p["field"], p["fg"], p["fg"])
        assert _colours(button, "background", "foreground") == (p["btn_bg"], p["fg"])
        dialog.destroy()
    finally:
        close(win)
