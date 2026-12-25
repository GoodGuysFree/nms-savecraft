"""The strongest warning Savecraft asks: before it teaches an expedition save something the
running expedition's milestones name (GGF 2026-12-25). In bright red and large type, and only
after the user ticks that they understand it may destroy the expedition."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import messagebox
from .widgets import centre_over, closes_on_escape

TITLE = "This can wreck the expedition"
WARNING = ("Learning this can wreck the expedition completely. The expedition's milestones "
           "wait for you to learn it in the game: learned here, their steps may finish at "
           "once, or never, and the expedition may not be finished at all.")
UNDERSTAND = "I understand it may destroy the expedition context"
GO = "Learn it anyway"
#: The most names listed; the rest are counted.
MOST = 8


def asked(app, names: list[str]) -> bool:
    """The warning over the window for the items ``names``; True only when the user ticked
    :data:`UNDERSTAND` and pressed :data:`GO` (Esc, the close box and Cancel: False)."""
    return window(app, names)


def window(app, names: list[str]) -> bool:
    """:func:`asked`'s window itself (the tests' stand-in replaces :func:`asked` only)."""
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(TITLE))
    win.transient(app)
    win.resizable(False, False)
    frame = ttk.Frame(win, padding=20)
    frame.pack(fill="both", expand=True)
    big = app.f["title"]
    red = app.p.get("danger", "#e00000")
    tk.Label(frame, text=WARNING, font=big, foreground=red, justify="left",
             wraplength=560, background=app.p.get("bg")).pack(anchor="w")
    listed = names[:MOST] + ([f"and {len(names) - MOST} more"] if len(names) > MOST else [])
    ttk.Label(frame, text="\n".join(f"  {n}" for n in listed), justify="left",
              padding=(0, 12, 0, 12)).pack(anchor="w")
    sure = tk.BooleanVar(win, value=False)
    said: list[bool] = []
    bar = ttk.Frame(frame)
    go = ttk.Button(bar, text=GO, state="disabled",
                    command=lambda: (said.append(True), win.destroy()))
    tick = ttk.Checkbutton(frame, text=UNDERSTAND, variable=sure,
                           command=lambda: go.state(["!disabled"] if sure.get()
                                                    else ["disabled"]))
    tick.pack(anchor="w", pady=(0, 12))
    bar.pack(fill="x")
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right")
    go.pack(side="right", padx=(0, 8))
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.parts = {"tick": tick, "go": go, "sure": sure}
    centre_over(win, app)
    closes_on_escape(win)                   # Esc cancels, the keyboard on the window
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.focus_force()
    app.wait_window(win)
    return bool(said)
