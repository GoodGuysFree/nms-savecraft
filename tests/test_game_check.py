"""Whether the game runs is asked off the window's thread (App._game_check): on a Mac the core
starts ``ps`` and waits for it, 0.2 s of the window's time each and once 1.2 s, every 4 s (a
tester's D3). One ask at a time; the answer is applied as App._check_running applies it.
Every WATCH_MS while the window is in front, every GAME_IDLE_S while it is behind or
minimized, at once as it comes back and as a change starts. Made-up saves."""
from __future__ import annotations

import threading
import time

from nms_savecraft.gui import actions
from nms_savecraft.gui import app as app_module

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _asks(monkeypatch, answer=False, takes: float = 0.0) -> list:
    asked = []

    def game_running():
        asked.append(threading.current_thread().name)
        time.sleep(takes)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(app_module.api, "game_running", game_running)
    return asked


def _settled(app) -> bool:
    return not app._game_asking


def test_a_slow_check_never_holds_the_window(app, monkeypatch):
    """A check that takes 1 s: the call comes back at once, and the window turns all the
    while (never a turn over 0.2 s)."""
    asked = _asks(monkeypatch, answer=False, takes=1.0)
    gaps, last = [], [time.perf_counter()]

    def tick():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now
        if app._game_asking:
            app.after(10, tick)
    start = time.perf_counter()
    app._game_check(now=True)
    assert time.perf_counter() - start < 0.05
    app.after(10, tick)
    assert pump(app, lambda: _settled(app), 5)
    assert asked and asked[0] != threading.main_thread().name
    assert max(gaps) < 0.2, max(gaps)


def test_one_check_at_a_time(app, monkeypatch):
    asked = _asks(monkeypatch, takes=0.3)
    app._game_check(now=True)
    app._game_check(now=True)
    app._game_check(now=True)
    assert pump(app, lambda: _settled(app), 5)
    assert len(asked) == 1


def test_the_banner_follows_the_answer(app, monkeypatch):
    _asks(monkeypatch, answer=True)
    app._game_check(now=True)
    assert pump(app, lambda: _settled(app), 5)
    assert app._running is True and app.read_only
    assert app.banner.winfo_manager()
    _asks(monkeypatch, answer=False)
    app._game_check(now=True)
    assert pump(app, lambda: _settled(app), 5)
    assert app._running is False and not app.read_only
    assert not app.banner.winfo_manager()


def test_a_check_that_fails_is_taken_as_cannot_tell(app, monkeypatch):
    _asks(monkeypatch, answer=RuntimeError("no process list"))
    app._game_check(now=True)
    assert pump(app, lambda: _settled(app), 5)
    assert app._running is None and app.read_only


def test_every_4_s_in_front_and_every_20_s_behind(app, monkeypatch):
    asked = _asks(monkeypatch)
    front = [True]
    monkeypatch.setattr(app, "_in_front", lambda: front[0])

    def ago(seconds: float) -> int:
        app._game_asked = time.monotonic() - seconds
        before = len(asked)
        app._game_check()
        assert pump(app, lambda: _settled(app), 5)
        return len(asked) - before
    assert ago(1.0) == 0                                    # too soon
    assert ago(app_module.WATCH_MS / 1000) == 1             # in front: every 4 s
    front[0] = False
    assert ago(app_module.WATCH_MS / 1000) == 0             # behind: not yet
    assert ago(app_module.GAME_IDLE_S + 0.5) == 1           # behind: every 20 s
    assert app_module.GAME_IDLE_S == 20.0


def test_coming_back_in_front_looks_at_once(app, monkeypatch):
    asked = _asks(monkeypatch)
    monkeypatch.setattr(app, "_in_front", lambda: False)
    app._game_asked = time.monotonic()                      # just asked: not due
    app._back_in_front()
    assert pump(app, lambda: _settled(app), 5)
    assert len(asked) == 1


def test_a_change_starting_looks_at_once(app, monkeypatch):
    asked = _asks(monkeypatch)
    monkeypatch.setattr(app, "_in_front", lambda: True)     # a change starts from a click
    app._game_asked = time.monotonic()
    assert actions.busy(app, "Making the change...", lambda: "done") == "done"
    assert pump(app, lambda: _settled(app), 5)
    assert len(asked) == 1


def test_an_older_answer_never_overwrites_a_newer_one(app, monkeypatch):
    """A slow ask started first, a quick look answered after it: the slow one's answer, older,
    is dropped."""
    _asks(monkeypatch, answer=True, takes=0.4)
    app._game_check(now=True)                               # slow: "running"
    monkeypatch.setattr(app_module.api, "game_running", lambda: False)
    app._check_running()                                    # newer: "not running"
    assert app._running is False
    assert pump(app, lambda: _settled(app), 5)
    assert app._running is False


def test_the_watch_asks_through_the_worker_never_on_the_window_s_thread(app, monkeypatch):
    asked = _asks(monkeypatch)
    app._game_asked = float("-inf")
    app._check_changes()
    assert pump(app, lambda: _settled(app), 5)
    assert asked and threading.main_thread().name not in asked


def test_work_in_a_window_not_in_use_leaves_the_game_check_to_its_pace(app, monkeypatch):
    asked = _asks(monkeypatch)
    monkeypatch.setattr(app, "_in_front", lambda: False)
    app._game_asked = time.monotonic()
    assert actions.busy(app, "Reading...", lambda: "done") == "done"
    assert pump(app, lambda: _settled(app), 5)
    assert asked == []
