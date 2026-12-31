"""The garbage collector runs on the window's thread only.

Python's collector runs on whichever thread happens to allocate when a limit is passed, often
a worker reading saves. If it frees a Tk object there (a variable or an image caught in a
reference cycle), Tcl stops the whole process ("Windows fatal exception: code 0x80000003").
So while a window is open the automatic collector is off, and the window collects what is due
every TICK_MS on its own thread, by the same limits the collector itself uses.
"""

from __future__ import annotations

import gc
import tkinter as tk

#: How often the window collects what is due, in milliseconds
TICK_MS = 250

_open = 0                   # windows that have started collecting and are not yet destroyed


def due_generation() -> int | None:
    """The generation the automatic collector would collect now, or None: only once the
    youngest's count passed its limit, then the oldest one whose count passed its own."""
    counts, limits = gc.get_count(), gc.get_threshold()
    if not limits[0] or counts[0] <= limits[0]:
        return None
    for gen in (2, 1):
        if counts[gen] > limits[gen]:
            return gen
    return 0


def collect_due() -> int | None:
    """Collect the due generation here; the generation collected, or None."""
    gen = due_generation()
    if gen is not None:
        gc.collect(gen)
    return gen


def start(root: tk.Misc) -> None:
    """Turn the automatic collector off and collect on root's thread while root lives; when
    the last such window is destroyed, collect once more here and turn it back on."""
    global _open
    _open += 1
    gc.disable()
    state = {"alive": True}

    def tick() -> None:
        if not state["alive"]:
            return
        try:
            collect_due()
        finally:
            try:
                root.after(TICK_MS, tick)
            except tk.TclError:             # destroyed in between
                pass

    def destroyed(event) -> None:
        global _open
        if event.widget is not root or not state["alive"]:
            return
        state["alive"] = False
        _open -= 1
        if _open <= 0:
            _open = 0
            gc.collect()                    # here, on the window's thread
            gc.enable()

    root.bind("<Destroy>", destroyed, add="+")
    root.after(TICK_MS, tick)
