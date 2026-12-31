"""Something shows that Savecraft is working: Apply All Changes takes a few seconds, and
nothing used to show that anything was happening.

While a change is planned and written, or the saves are read, the window is held on every page:
Tk's busy window with the hourglass (the arrow with it while reading, on Windows), no key
(_keys_aside) and no click (the window's grab on a frame of no binding: on a Mac Tk's busy
window alone let clicks through). Once the work has gone on app.BOX_AFTER_S a box in the
window's middle says what goes on, with a moving bar; quicker work shows none. The grab is
always given back: as the work ends, on an error in it, while another window of Savecraft
shows, in a hidden window, and within a tick of anything else. Over a greyed button the
pointer is the system's "not allowed"; everywhere else the window's own arrow. Made-up saves;
no real dialog."""
from __future__ import annotations

import sys
import time
import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import testing

from nms_savecraft.gui import actions, widgets
from nms_savecraft.gui import app as app_module

from .test_gui import app, applied, editable, pump, world  # noqa: F401 - the fixtures


#: The pointer of the busy window while the saves are read: Windows' "app starting"; Tk has
#: none elsewhere, where the watch is shown.
READ_CURSOR = "starting" if sys.platform == "win32" else "watch"


@pytest.fixture(autouse=True)
def _quick_box(monkeypatch):
    """The box after 0.2 s here, not 1.5 s: the same rule, quicker tests."""
    monkeypatch.setattr(app_module, "BOX_AFTER_S", 0.2)


def _held(app) -> bool:
    return bool(int(app.tk.call("tk", "busy", "status", app._w)))


def _grabbed(app) -> bool:
    return app._grabber is not None and str(app.grab_current() or "") == str(app._grabber)


def _shown(app) -> dict:
    return {"held": _held(app), "box": app.work_box_shown()}


def _sleep(s: float):
    return lambda: time.sleep(s) or "done"


def _shows(app) -> None:
    """A grab needs a window that shows."""
    app.deiconify()
    app.update()


def test_a_change_being_written_holds_the_window_with_the_hourglass(app):
    seen = []
    app.after(30, lambda: seen.append({**_shown(app), "cursor": str(
        app.tk.call("tk", "busy", "cget", app._w, "-cursor"))}))
    assert actions.busy(app, "Writing the saves...", _sleep(0.15)) == "done"
    assert seen == [{"held": True, "box": False, "cursor": "watch"}]   # too quick for the box
    app.update()
    assert _shown(app) == {"held": False, "box": False}


def test_reading_the_saves_again_holds_the_window_too(app):
    seen = []

    def sample():
        if app._loading:
            seen.append({**_shown(app), "cursor": str(
                app.tk.call("tk", "busy", "cget", app._w, "-cursor"))})
        if app._loading or not seen:
            app.after(20, sample)
    app.reload()
    sample()
    assert pump(app, lambda: not app._loading and seen)
    assert seen[0]["held"] and seen[0]["cursor"] == READ_CURSOR
    assert pump(app, lambda: _shown(app) == {"held": False, "box": False})


def test_apply_all_changes_holds_the_window_from_the_press_to_the_end(editable):
    """The case met: Apply All Changes, seconds with nothing shown."""
    app, _asked, _live = editable
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)
    actions.rename_asset(app, copy)
    seen = []

    def sample():
        if app.working:
            seen.append(_held(app))
        app.after(10, sample)
    sample()
    with testing.game_closed():
        applied(app)
    assert seen and all(seen)


@pytest.mark.parametrize("key", ["assets", "inventories", "items", "saves"])
def test_on_every_page_long_work_shows_the_box_with_what_goes_on(app, key):
    app.show(key)
    app.update()
    seen = []
    app.after(60, lambda: seen.append({**_shown(app), "words": app.status_text.get()}))
    app.after(int((app_module.BOX_AFTER_S + 0.3) * 1000),
              lambda: seen.append({**_shown(app), "words": app.status_text.get()}))
    assert actions.busy(app, "Making the change...", _sleep(app_module.BOX_AFTER_S + 0.6)) == "done"
    early, late = seen[0], seen[-1]
    assert early["held"] and not early["box"]
    assert late["held"] and late["box"] and late["words"] == "Making the change..."
    app.update()
    assert _shown(app) == {"held": False, "box": False}


def test_quick_work_shows_no_box(app):
    app.show("assets")
    app.update()
    seen = []
    app.after(20, lambda: seen.append(app.work_box_shown()))
    assert actions.busy(app, "Making the change...", lambda: "done") == "done"
    app.update()
    assert not any(seen) and not app.work_box_shown()


def test_the_default_wait_for_the_box_is_a_second_or_two():
    """GGF: "if it takes more than a second or two, open that box" (the module's own value;
    the fixture above shortens it for the other tests)."""
    import re
    from pathlib import Path
    text = Path(app_module.__file__).read_text(encoding="utf-8")
    value = float(re.search(r"^BOX_AFTER_S = ([0-9.]+)", text, re.M).group(1))
    assert 1.0 <= value <= 2.0


def test_a_page_s_own_read_leaves_the_window_answering(app, tmp_path, monkeypatch):
    """A compare's What changed is read away from the window, seconds for a large save: the
    user may go to another page meanwhile, so the window is not held (no grab, no box); the
    pointer, the arrow with the hourglass, shows it."""
    import threading

    from nms_savecraft import history

    from .test_history_page import _two_versions
    release = threading.Event()
    real = history.read_root

    def slow(version, **kw):
        release.wait(10)
        return real(version, **kw)
    monkeypatch.setattr(history, "read_root", slow)
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now", "v0"])
    app.update()
    try:
        assert page.what_pending is not None
        app.indicate()
        assert not _held(app) and app.grab_current() is None
        assert str(app.cget("cursor")) == READ_CURSOR
        time.sleep(app_module.BOX_AFTER_S + 0.1)
        app.indicate()
        assert not app.work_box_shown()
    finally:
        release.set()
    assert pump(app, lambda: page.what_pending is None)
    app.indicate()
    assert not _held(app) and str(app.cget("cursor")) == ""


def test_not_allowed_over_a_greyed_button_and_the_arrow_over_every_other(app):
    for key in ("inventories", "items"):
        page = app.page(key)
        on, off = ttk.Button(page, text="on"), ttk.Button(page, text="off")
        check = ttk.Checkbutton(page, text="greyed")
        off.state(["disabled"])
        check.state(["disabled"])
        for b in (on, off, check):
            b.event_generate("<Enter>")
        assert str(on.cget("cursor")) == ""                 # the window's arrow: no hand
        assert str(off.cget("cursor")) == widgets.NOT_ALLOWED
        assert str(check.cget("cursor")) == widgets.NOT_ALLOWED
        off.state(["!disabled"])                            # put back on meanwhile
        off.event_generate("<Motion>")
        assert str(off.cget("cursor")) == ""
        on.state(["disabled"])
        on.event_generate("<Motion>")
        assert str(on.cget("cursor")) == widgets.NOT_ALLOWED


def test_a_classic_tk_button_greyed_shows_it_too(app):
    win = tk.Toplevel(app)                  # a classic widget takes <Enter> once it shows
    try:
        classic = tk.Button(win, text="classic", state="disabled")
        classic.pack()
        win.update()
        classic.event_generate("<Enter>")
        app.update()
        assert str(classic.cget("cursor")) == widgets.NOT_ALLOWED
    finally:
        win.destroy()


def test_a_pointer_given_for_its_own_reasons_is_left_alone(app):
    b = ttk.Button(app.page("items"), text="drag me", cursor="fleur")
    b.state(["disabled"])
    b.event_generate("<Enter>")
    assert str(b.cget("cursor")) == "fleur"


def test_no_hand_cursor_anywhere():
    assert not hasattr(widgets, "HAND")
    assert widgets.NOT_ALLOWED != "hand2"


# --- the grab --------------------------------------------------------------------------------

def test_while_work_goes_on_the_window_grabs_and_the_focus_stays(app):
    """A Mac tester (Tk 8.6) still picked other slots behind the busy window: Tk's busy window
    alone let the clicks through. While the work goes on the window's grab holds every click;
    the keys are left to the busy window's guard (_keys_aside), the focus never on the grab's
    frame. (Tk's ``event generate`` goes round a grab, so whether a real click is held is for
    a person to see: here that the grab is taken, given back, and clicks arrive again.)"""
    _shows(app)
    app.show("inventories")
    app.update()
    target = ttk.Label(app.pages["inventories"], text="a slot")
    target.pack()
    app.update()
    got = []
    target.bind("<ButtonPress-1>", lambda e: got.append("click"))
    target.focus_force()
    app.update()
    during = []
    app.after(40, lambda: during.append((_grabbed(app),
                                         str(app.tk.call("focus", "-lastfor", app._w)))))
    assert actions.busy(app, "Making the change...", _sleep(0.4)) == "done"
    app.update()
    assert during and during[0][0] is True
    assert during[0][1] != str(app._grabber)
    assert app.grab_current() is None
    target.event_generate("<ButtonPress-1>", x=2, y=2)
    app.update()
    assert got == ["click"]


def test_reading_grabs_too_and_lets_go_after(app):
    _shows(app)
    during = []
    for ms in range(20, 300, 20):          # under load one look may come before the grab
        app.after(ms, lambda: during.append(_grabbed(app)))
    assert actions._looking(app, "Reading...", _sleep(0.3)) == "done"
    app.update()
    assert True in during and app.grab_current() is None


def test_an_error_in_the_work_lets_the_grab_go(app):
    _shows(app)
    during = []
    for ms in range(20, 300, 20):          # under load one look may come before the grab
        app.after(ms, lambda: during.append(_grabbed(app)))

    def boom():
        time.sleep(0.3)
        raise RuntimeError("the work failed")
    with pytest.raises(RuntimeError):
        actions.busy(app, "Making the change...", boom)
    app.update()
    assert True in during
    assert app.grab_current() is None and not _held(app) and not app.work_box_shown()


def test_a_wait_inside_a_wait_keeps_the_grab_until_the_outer_one_ends(app):
    """A wait inside another (a change under way that reads): the inner one ending gives back
    nothing the outer one still holds; the outer one ending gives back everything."""
    _shows(app)
    app.working = True                      # an outer change under way (as busy sets it)
    try:
        app.indicate()
        assert _grabbed(app)
        assert actions.busy(app, "Inner...", _sleep(0.2)) == "done"
        app.indicate()
        assert _grabbed(app) and _held(app)
    finally:
        app.working = False
    app.indicate()
    assert app.grab_current() is None and not _held(app)


def test_another_window_of_savecraft_gets_its_clicks_and_the_grab_comes_back(app):
    """A question opened while the work goes on (no grab of its own) must still take clicks:
    the grab is let go while it shows, and taken again once it is gone."""
    _shows(app)
    seen = []
    box: list[tk.Toplevel] = []

    def open_question():
        win = tk.Toplevel(app)
        ttk.Label(win, text="Are you sure?").pack()
        win.update()
        box.append(win)
        app.after(150, lambda: seen.append(("with the question", _grabbed(app))))
        app.after(250, closed)

    def closed():
        box[0].destroy()
        watch()

    def watch():                            # taken again within a few ticks, however loaded
        if _grabbed(app):
            seen.append(("after it", True))
        elif app.working:
            app.after(30, watch)
    app.after(40, open_question)
    assert actions.busy(app, "Making the change...", _sleep(2.0)) == "done"
    app.update()
    assert seen == [("with the question", False), ("after it", True)]
    assert app.grab_current() is None


def test_a_dialog_s_grab_is_never_taken(app):
    _shows(app)
    dialog = tk.Toplevel(app)
    try:
        dialog.update_idletasks()
        dialog.grab_set()
        assert actions.busy(app, "Making the change...", _sleep(0.2)) == "done"
        assert str(app.grab_current()) == str(dialog)
    finally:
        dialog.destroy()
    app.update()
    assert app.grab_current() is None


def test_a_hidden_window_takes_no_grab_and_its_clicks_still_arrive(app):
    """Tk, grabbing inside a window that does not show, drops its clicks after the release:
    no grab then (nothing could be clicked anyway)."""
    app.withdraw()
    app.show("inventories")
    app.update()
    target = ttk.Label(app.pages["inventories"], text="a slot")
    target.pack()
    app.update()
    got = []
    target.bind("<ButtonPress-1>", lambda e: got.append("click"))
    during = []
    app.after(40, lambda: during.append(app.grab_current()))
    assert actions.busy(app, "Making the change...", _sleep(0.3)) == "done"
    app.update()
    assert during == [None]
    target.event_generate("<ButtonPress-1>", x=2, y=2)
    app.update()
    assert got == ["click"]


def test_a_grab_left_behind_by_any_path_is_let_go_within_a_tick(app):
    """Whatever left it (a path not foreseen), no work under way means no grab: the window's
    tick puts it right."""
    _shows(app)
    app._grab_on()                          # as if a wait had ended without letting go
    assert _grabbed(app)
    app._shown_busy = None
    assert pump(app, lambda: app.grab_current() is None, 2)


def test_the_grab_s_frame_gone_mid_work_does_no_harm(app):
    _shows(app)

    def gone():
        if app._grabber is not None:
            app._grabber.destroy()          # its grab goes with it (Tk)
            app._grabber = None
    app.after(60, gone)
    assert actions.busy(app, "Making the change...", _sleep(0.4)) == "done"
    app.update()
    assert app.grab_current() is None and not _held(app)


def test_a_grab_held_by_a_window_python_never_made_is_read_without_error(app):
    """sc-questions 2026-12-30: a ttk Combobox's open list holds the grab with a Tk-only window;
    grab_current() raised KeyError 'popdown' in the window's tick."""
    _shows(app)
    app.tk.call("toplevel", ".tkonly")          # a window Tk made, Python never did
    app.update()
    try:
        app.tk.call("grab", "set", ".tkonly")
        with pytest.raises(KeyError):
            app.grab_current()                  # the old way fails here
        assert app._grab_path() == ".tkonly"
        app._grab_on()                          # another grab holds: nothing taken, no error
        app._grab_off()
        assert app._grab_path() == ".tkonly"    # theirs, left as it is
    finally:
        app.tk.call("grab", "release", ".tkonly")
        app.tk.call("destroy", ".tkonly")
