"""A grab held by a window Tk made with no widget behind it (a drop-down box's open list, on a
Mac with Tk 8.6) is read as text: ``grab_current()`` failed on it (KeyError 'popdown'), which
stopped the window's busy-box tick for the rest of a 0.1.8 tester's session. Made-up saves;
the list is stood in for by a toplevel made in Tcl alone (Tk 9's list takes no grab)."""
from __future__ import annotations

import time

from nms_savecraft.gui import actions, widgets

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _errors(app, monkeypatch) -> list:  # noqa: F811
    seen: list = []
    monkeypatch.setattr(app, "report_callback_exception", lambda *exc: seen.append(exc[1]))
    return seen


def _tk_only_grab(app) -> str:  # noqa: F811
    """A window of Tk's alone, shown and holding the grab, as a drop-down's open list does."""
    app.deiconify()
    app.update()
    app.tk.eval("toplevel .tkonly -width 40 -height 20; update; grab .tkonly")
    app.update()
    return ".tkonly"


def _tk_only_gone(app) -> None:  # noqa: F811
    app.tk.eval("grab release .tkonly; destroy .tkonly")
    app.update()


def test_the_grab_holder_reads_a_window_with_no_widget(app):  # noqa: F811
    held = _tk_only_grab(app)
    try:
        assert widgets.grab_holder(app) == held
    finally:
        _tk_only_gone(app)
    assert widgets.grab_holder(app) == ""


def test_work_while_a_drop_down_s_list_holds_the_grab_raises_nothing(app, monkeypatch):  # noqa: F811
    errors = _errors(app, monkeypatch)
    held = _tk_only_grab(app)
    try:
        app.indicate()                      # raised KeyError before
        assert actions.busy(app, "Making the change...", lambda: time.sleep(0.3) or "done") \
            == "done"
        app.update()
        assert widgets.grab_holder(app) == held     # its grab is left to it
    finally:
        _tk_only_gone(app)
    assert errors == []
    assert widgets.grab_holder(app) == ""


def _turns(app, seconds: float) -> None:  # noqa: F811
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)


def test_the_window_s_tick_goes_on_after_one_turn_of_it_fails(app, monkeypatch):  # noqa: F811
    """One failed turn stopped the tick for good: a grab left by any path was then never let
    go within a tick. The same failure again is reported once, not every 120 ms."""
    errors = _errors(app, monkeypatch)
    turns: list = []

    def fails():
        turns.append(1)
        raise RuntimeError("a turn that fails")
    monkeypatch.setattr(app, "indicate", fails)
    _turns(app, 1.5)                        # about 12 turns; a loaded machine fewer
    assert len(turns) >= 4
    assert len(errors) == 1 and str(errors[0]) == "a turn that fails"


def test_a_failure_after_a_good_turn_is_reported_again(app, monkeypatch):  # noqa: F811
    errors = _errors(app, monkeypatch)
    state = {"fail": True}

    def turn():
        if state["fail"]:
            raise RuntimeError("a turn that fails")
    monkeypatch.setattr(app, "indicate", turn)
    _turns(app, 0.6)
    state["fail"] = False
    _turns(app, 0.6)
    state["fail"] = True
    _turns(app, 0.6)
    assert len(errors) == 2
