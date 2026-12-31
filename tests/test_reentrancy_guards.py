"""Nothing runs in the middle of a change that keeps it from ending, or that changes what it
works on: a 0.1.5 tester's window was left saying "A change is being written; try again when
it is done." with nothing being written, after menus and boxes ran inside a change (the
busy hold stops the mouse over the window, not the keyboard, timers, menus or bind_all)."""
from __future__ import annotations

import time

from nms_savecraft import writer
from nms_savecraft.gui import actions, widgets

from .test_gui import app, world  # noqa: F401 - the fixtures


def _pump(app, seconds: float, until=lambda: False) -> None:  # noqa: F811
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        app.update()
        time.sleep(0.01)


def _writing(app, on: bool) -> None:  # noqa: F811
    app.working = on
    app.indicate()
    app.update_idletasks()


def _focus(app) -> str:  # noqa: F811
    """Where the main window's keys go: the widget Tk gives its keyboard to as the keys arrive
    there (``focus -lastfor``). Never ``focus`` alone, which names the widget with the
    system's keyboard now: on a Mac, with four workers' windows in front, a test window often
    has none, and the guard is what matters (_keys_aside sets it either way)."""
    return str(app.tk.call("focus", "-lastfor", app._w))


def test_while_a_change_is_made_no_key_or_bind_all_reaches_the_window(app):  # noqa: F811
    app.deiconify()                     # the keyboard goes to a window on screen only
    try:
        app.update()
        app.pages["assets"].focus_force()
        app.update()
        before = _focus(app)
        _writing(app, True)
        try:
            busy = app._busy_window()
            assert app.tk.splitlist(app.tk.call("bindtags", busy)) == (busy, "Busy")
            # the keys go to a frame of no binding, on every system (Tk on a Mac never maps its
            # busy window, so the keyboard could not go there: a tester's K1)
            sink = app._keysink._w
            assert _focus(app) == sink
            assert app.tk.splitlist(app.tk.call("bindtags", sink)) == (sink,)
        finally:
            _writing(app, False)
        assert _focus(app) == before
    finally:
        app.withdraw()


def test_no_menu_opens_while_a_change_is_made(app, monkeypatch):  # noqa: F811
    opened = []
    menu = widgets.tk.Menu(app, tearoff=False)
    menu.add_command(label="Copy text")
    monkeypatch.setattr(type(menu), "tk_popup", lambda self, x, y, entry="": opened.append(1))
    _writing(app, True)
    try:
        widgets.popup(menu, 10, 10)
        assert opened == []
        assert "being written" in app.status_label.cget("text")
    finally:
        _writing(app, False)
    widgets.popup(menu, 10, 10)
    assert opened == [1]


def test_the_storage_busy_box_waits_for_the_change(app, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(actions.messagebox, "showinfo",
                        lambda title, text, **k: shown.append((title, app.working)))
    monkeypatch.setattr(actions.storage, "finish", lambda vault, left: left)
    monkeypatch.setattr(actions.storage, "left_words", lambda left: "still parked")
    _writing(app, True)
    try:
        actions.finish_storage_later(app, "vault", ["left"], tries=1)
        _pump(app, 1.0)
        assert shown == [], "a box opened in the middle of the change"
    finally:
        _writing(app, False)
    _pump(app, 2.0, until=lambda: shown)
    assert shown == [("Storage busy", False)]


def test_what_settled_is_said_once_the_change_ends(app, monkeypatch):  # noqa: F811
    said = []
    texts = ["A change was finished."]
    monkeypatch.setattr(writer, "take_settled", lambda: [texts.pop()] if texts else [])
    monkeypatch.setattr(actions.messagebox, "showinfo",
                        lambda title, text, **k: said.append((text, app.working)))
    _writing(app, True)
    try:
        assert actions.tell_settled(app) == []
        _pump(app, 0.5)
        assert said == []
    finally:
        _writing(app, False)
    _pump(app, 2.0, until=lambda: said)
    assert said == [("A change was finished.", False)]


def test_an_update_check_s_answer_waits_for_the_change(app, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import updating
    said = []
    monkeypatch.setattr(updating.messagebox, "showinfo",
                        lambda title, text, **k: said.append((title, app.working)))
    monkeypatch.setattr(app, "keep_settings", lambda s: None)
    _writing(app, True)
    try:
        updating.done(app, None, quiet=False)
        _pump(app, 0.5)
        assert said == []
    finally:
        _writing(app, False)
    _pump(app, 2.0, until=lambda: said)
    assert said == [("Up to date", False)]


def test_a_change_inside_another_leaves_the_window_working(app):  # noqa: F811
    with actions.change(app):
        with actions.change(app):
            pass
        assert app.working, "the inner change let go of the outer one's write"
    assert not app.working


def test_a_storage_retry_waits_for_the_change_and_blocks_one_meanwhile(app, monkeypatch):  # noqa: F811
    import threading
    started, release = [], threading.Event()

    def finish(vault, left):
        started.append(app.working)
        release.wait(5)
        return []
    monkeypatch.setattr(actions.storage, "finish", finish)
    _writing(app, True)
    try:
        actions.finish_storage_later(app, "vault", ["left"], tries=1)
        _pump(app, 0.8)
        assert started == [], "the retry ran beside the change"
    finally:
        _writing(app, False)
    _pump(app, 2.0, until=lambda: started)
    assert started == [False]
    # while it works on the vault, no change starts, and a try of every part leaves it alone
    assert actions._working(app)
    assert actions.VAULT_BUSY in app.status_label.cget("text")
    tried = []
    monkeypatch.setattr(actions, "busy", lambda *a, **k: tried.append(1) or [])
    actions._finish_pending(app)
    assert tried == []
    release.set()
    _pump(app, 2.0, until=lambda: not actions._pending(app))
    assert not actions._pending(app) and app.vault_jobs == 0
    assert not actions._working(app)


def test_no_change_starts_while_a_left_thinning_is_finished(app, monkeypatch):  # noqa: F811
    import threading
    from nms_savecraft.gui import thinning
    release = threading.Event()
    monkeypatch.setattr(thinning.api, "finish_thinning", lambda root: release.wait(5) and None)
    thinning.finish_at_start(app)
    try:
        assert actions._working(app)
    finally:
        release.set()
    _pump(app, 2.0, until=lambda: app.side_jobs == 0)
    assert not actions._working(app)


def test_a_save_box_changed_during_a_write_reads_after_it(app, monkeypatch):  # noqa: F811
    page = app.page("rewards")
    reads = []
    monkeypatch.setattr(page, "read", lambda: reads.append(app.working))
    _writing(app, True)
    try:
        page._picked()
        page._picked()                  # asked twice: read once
        _pump(app, 0.5)
        assert reads == []
    finally:
        _writing(app, False)
    _pump(app, 2.0, until=lambda: reads)
    _pump(app, 0.5)
    assert reads == [False]


def test_jobs_queued_before_a_read_lands_run_against_the_read_they_were_asked_with(app):  # noqa: F811
    import copy
    old = app.snapshot
    seen = []
    app.after_idle(lambda: seen.append(app.snapshot is old))
    app._show_read("done", copy.copy(old))
    assert seen == [True]


def test_zoom_asked_while_a_change_is_written_runs_nothing_queued(app, monkeypatch):  # noqa: F811
    ran = []
    app.after_idle(lambda: ran.append(1))
    _writing(app, True)
    try:
        ran.clear()
        app.after_idle(lambda: ran.append(1))
        assert app.zoom(1) == "break"
        assert ran == [], "the busy pointer ran a queued job before the zoom said no"
    finally:
        _writing(app, False)


def test_the_storage_card_asked_for_while_it_is_built_waits_for_it(app, monkeypatch):  # noqa: F811
    page = app.page("storage")
    depth, most, built = [0], [0], []
    real = page._show_card_now

    def now():
        depth[0] += 1
        most[0] = max(most[0], depth[0])
        if not built:
            page._show_card()           # asked for again while this one builds
        built.append(1)
        real()
        depth[0] -= 1
    monkeypatch.setattr(page, "_show_card_now", now)
    page._show_card()
    _pump(app, 0.5, until=lambda: len(built) >= 2)
    assert built == [1, 1] and most[0] == 1


def test_duplicate_refuses_a_slot_taken_while_it_asked(app, monkeypatch):  # noqa: F811
    place = next(c.place for c in app.snapshot.index.copies if c.place.platform == "steam")
    free = [[3], []]
    monkeypatch.setattr(actions.writer, "empty_slots", lambda folder: free.pop(0))
    monkeypatch.setattr(actions.api, "game_running", lambda: False)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda t, text, **k: said.append(text))
    monkeypatch.setattr(actions.writer, "prepare_duplicate",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("copied")))
    assert actions.duplicate_save(app, place) is None
    assert said and "Slot 3 is not empty any more" in said[0]
    assert not app.working


def test_an_editor_s_change_made_after_the_saves_were_read_again_is_refused(app, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import editship
    swift = next(c for c in app.snapshot.index.copies if c.asset.name == "Swift")
    monkeypatch.setattr(actions.api, "game_running", lambda: False)   # never the real game's
    said = []
    from nms_savecraft.gui import messagebox
    monkeypatch.setattr(messagebox, "showinfo", lambda t, text, **k: said.append(text))

    def dialog(app_, ship, name, data):
        app_._generation += 1           # the game saved while the window was open: read again
        return object()
    monkeypatch.setattr(editship, "dialog", dialog)
    monkeypatch.setattr(actions, "run_edit",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("held")))
    assert editship.edit_ship(app, swift) is None
    assert said == [widgets.READ_MOVED]


def test_a_read_off_the_window_s_thread_never_meets_a_change(app):  # noqa: F811
    import threading
    gate = app.save_gate
    with gate.reading() as may:
        assert may
    _writing(app, True)
    try:
        with gate.reading() as may:
            assert not may, "a read began while a change was made"
    finally:
        _writing(app, False)
    # a change's write waits for a read under way
    inside, out, order = threading.Event(), threading.Event(), []

    def reader():
        with gate.reading():
            inside.set()
            out.wait(5)
            order.append("read")
    threading.Thread(target=reader, daemon=True).start()
    inside.wait(5)
    threading.Timer(0.5, out.set).start()
    result = actions.busy(app, "Writing...", lambda: order.append("write") or "done")
    assert result == "done"
    assert order == ["read", "write"]
