"""The waiting symbol for work on the window's own thread (when the user must wait, or did
something that changes what they see only once the action is complete): the busy pointer until the work ends,
held once when nested, never let go by the write indicator; slow handlers logged by name."""
from __future__ import annotations

import logging
import time
import tkinter as tk
from tkinter import ttk

from nms_savecraft.gui import waiting

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_work_on_the_window_s_thread_shows_the_busy_pointer_until_it_ends(app):
    assert not waiting.is_held(app)
    with waiting.wait_cursor(app):
        assert waiting.is_held(app)
        assert app.tk.call("tk", "busy", "cget", app._w, "-cursor") == waiting.WAIT
        with waiting.wait_cursor(app):
            assert waiting.is_held(app)
        assert waiting.is_held(app)
    assert not waiting.is_held(app)


def test_a_widget_of_the_window_holds_the_whole_window(app):
    frame = ttk.Frame(app)
    with waiting.wait_cursor(frame):
        assert waiting.is_held(app)
    frame.destroy()
    assert not waiting.is_held(app)


def test_the_write_indicator_never_lets_go_of_a_waiting_hold(app):
    with waiting.wait_cursor(app):
        app.working = True
        app.indicate()
        app.working = False
        app.indicate()                       # its own write ended: the wait goes on
        assert waiting.is_held(app)
    assert not waiting.is_held(app)


def test_a_method_marked_waits_runs_under_the_busy_pointer(app):
    seen = []

    class Box(ttk.Frame):
        @waiting.waits
        def slow(self):
            seen.append(waiting.is_held(self))
    box = Box(app)
    box.slow()
    box.destroy()
    assert seen == [True] and not waiting.is_held(app)


def test_a_slow_handler_is_logged_by_name(app, monkeypatch, caplog):
    monkeypatch.setattr(tk.CallWrapper, "__call__", tk.CallWrapper.__call__)
    waiting.time_callbacks(threshold=0.05)

    def sluggish():
        time.sleep(0.08)
    button = ttk.Button(app, command=sluggish)
    caplog.set_level(logging.INFO, logger=waiting.log.name)
    button.invoke()
    button.destroy()
    assert "sluggish" in caplog.text and "slow:" in caplog.text


# --- the indicator over every window of the app (a Toplevel's
# pointer is its own, so a dialog showed nothing while its worker job ran) ---------------------


def _cursor(w) -> str:
    return str(w.cget("cursor"))


def test_the_indicator_shows_over_a_dialog_and_one_opened_while_work_runs(app):
    work = {"on": False}
    first = tk.Toplevel(app)
    inner = ttk.Frame(first)
    inner.pack()
    ind = waiting.Indicator(app, lambda: work["on"])
    try:
        work["on"] = True
        ind.update()
        assert _cursor(first) in (waiting.STARTING, waiting.WAIT)
        second = tk.Toplevel(inner)                       # opened from inside a dialog
        ind.update()
        assert _cursor(second) in (waiting.STARTING, waiting.WAIT)
        work["on"] = False
        ind.update()
        assert _cursor(first) == "" and _cursor(second) == "" and _cursor(app) == ""
    finally:
        ind.stop()
        first.destroy()


def test_the_indicator_puts_back_a_dialog_s_own_pointer(app):
    work = {"on": True}
    own = tk.Toplevel(app, cursor="hand2")
    ind = waiting.Indicator(app, lambda: work["on"])
    try:
        ind.update()
        assert _cursor(own) in (waiting.STARTING, waiting.WAIT)
        work["on"] = False
        ind.update()
        assert _cursor(own) == "hand2"
    finally:
        ind.stop()
        own.destroy()


def test_a_dialog_closed_while_work_runs_breaks_nothing(app):
    work = {"on": True}
    gone = tk.Toplevel(app)
    ind = waiting.Indicator(app, lambda: work["on"])
    try:
        ind.update()
        gone.destroy()
        work["on"] = False
        ind.update()
        assert _cursor(app) == ""
    finally:
        ind.stop()


def test_a_slow_after_callback_is_logged_by_what_it_runs_and_inside_what(app, monkeypatch,
                                                                          caplog):
    """An ``after`` callback is logged by the function it runs, not Tkinter's ``callit``; one
    that runs inside another handler names the outermost one and how long it has run (a
    report: "inside another handler" all night, and nothing said which)."""
    monkeypatch.setattr(tk.CallWrapper, "__call__", tk.CallWrapper.__call__)
    waiting.time_callbacks(threshold=0.05)

    def poll_the_saves():
        time.sleep(0.08)

    def outer_dialog():
        app.after(1, poll_the_saves)
        deadline = time.monotonic() + 2
        while not any("poll_the_saves" in r.getMessage() for r in caplog.records) \
                and time.monotonic() < deadline:
            app.update()
    button = ttk.Button(app, command=outer_dialog)
    caplog.set_level(logging.INFO, logger=waiting.log.name)
    button.invoke()
    button.destroy()
    said = [r.getMessage() for r in caplog.records]
    nested = next(m for m in said if "poll_the_saves" in m)
    assert nested.startswith("slow: after: ") and "inside " in nested
    assert "outer_dialog, running for" in nested
    assert "callit" not in nested
