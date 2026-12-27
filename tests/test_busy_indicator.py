"""Something shows that Savecraft is working: Apply All Changes takes a few seconds, and
nothing used to show that anything was happening.

While a change is planned and written, the window shows the hourglass and takes no clicks (Tk's
busy window; the window keeps painting); while the saves are read again, the pointer is the
arrow with the hourglass and the window still answers. Either way a moving bar sits by the
status bar's words. Made-up saves; no real dialog."""
from __future__ import annotations

import sys

from nms_save_vault.core import testing

from nms_savecraft.gui import actions, waiting

from .test_gui import app, applied, editable, pump, world  # noqa: F401 - the fixtures


#: The pointer while work goes on away from the window: Windows' "app starting"; Tk has none
#: elsewhere, where the watch is shown (waiting.STARTING, waiting.WAIT).
BUSY = waiting.STARTING if sys.platform == "win32" else waiting.WAIT


def _held(app) -> bool:
    return bool(int(app.tk.call("tk", "busy", "status", app._w)))


def _shown(app) -> dict:
    return {"held": _held(app), "bar": bool(app.working_bar.winfo_manager()),
            "cursor": str(app.cget("cursor"))}


def test_a_change_being_written_shows_the_hourglass_and_the_moving_bar(app):
    seen = []
    app.after(30, lambda: seen.append(_shown(app)))

    def work():
        import time
        time.sleep(0.3)                 # the write, off the window's thread
        return "done"
    assert actions.busy(app, "Writing the saves...", work) == "done"
    assert seen and seen[0]["held"] and seen[0]["bar"]
    app.update()
    assert _shown(app) == {"held": False, "bar": False, "cursor": ""}


def test_reading_the_saves_again_shows_it_but_the_window_still_answers(app):
    seen = []

    def sample():
        if app._loading:
            seen.append(_shown(app))
        if app._loading or not seen:
            app.after(20, sample)
    app.reload()
    sample()
    assert pump(app, lambda: not app._loading and seen)
    app.update()
    assert seen[0] == {"held": False, "bar": True, "cursor": BUSY}
    assert pump(app, lambda: _shown(app) == {"held": False, "bar": False, "cursor": ""})


def test_apply_all_changes_shows_it_from_the_press_to_the_end(editable, monkeypatch):
    """The case met: Apply All Changes, seconds with nothing shown."""
    app, _asked, _live = editable
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)
    actions.rename_asset(app, copy)
    seen = []

    def sample():
        if app.working:
            seen.append(_shown(app))
        app.after(10, sample)
    sample()
    with testing.game_closed():
        applied(app)
    assert seen and all(s["held"] and s["bar"] for s in seen)


def test_history_reading_what_changed_shows_it_too(app, tmp_path, monkeypatch):
    """A compare's What changed is read away from the window, seconds for a large save."""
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
        assert _shown(app) == {"held": False, "bar": True, "cursor": BUSY}
    finally:
        release.set()
    assert pump(app, lambda: page.what_pending is None)
    app.indicate()
    assert _shown(app)["bar"] is False
