"""A change's wait looks at its work again however busy the window keeps itself
(``actions.pump``): on a Mac a big window's drawing outlasts the periodic timers, and
``app.update()`` there never came back (a change made in 3 s was waited for 312 s)."""
from __future__ import annotations

import threading
import time

from nms_savecraft.gui import actions

from .test_gui import app, world  # noqa: F401 - the fixtures


def _always_busy(app, stop):  # noqa: F811
    """A timer due again before its own work ends: the queue is never empty."""
    def tick():
        if stop[0]:
            return
        time.sleep(0.03)
        app.after(5, tick)
    app.after(0, tick)


def test_a_turn_comes_back_while_the_window_is_never_idle(app):  # noqa: F811
    stop = [False]
    _always_busy(app, stop)
    try:
        start = time.perf_counter()
        actions.pump(app)
        assert time.perf_counter() - start < actions.PUMP_S + 0.2
    finally:
        stop[0] = True
        app.update()


def test_a_change_s_wait_ends_soon_after_its_work_however_busy_the_window(app):  # noqa: F811
    stop = [False]
    _always_busy(app, stop)
    try:
        start = time.perf_counter()
        result = actions.busy(app, "Making the change...", lambda: time.sleep(0.3) or 7)
        took = time.perf_counter() - start
    finally:
        stop[0] = True
        app.update()
    assert result == 7
    assert took < 1.5, took
    assert not threading.active_count() > 50
