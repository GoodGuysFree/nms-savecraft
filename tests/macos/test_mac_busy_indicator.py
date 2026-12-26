"""tests/test_busy_indicator.py on a Mac (the macOS suite, tests/macos/conftest.py). Work going
on away from the window shows Windows' "app starting" pointer there; Tk has no such pointer on a
Mac, where the watch is shown (waiting.STARTING, waiting.WAIT)."""
from __future__ import annotations

from nms_savecraft.gui import waiting

from .. import test_busy_indicator as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_reading_the_saves_again_shows_it_but_the_window_still_answers",
       "test_history_reading_what_changed_shows_it_too")
_shown, pump = main._shown, main.pump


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
    assert seen[0] == {"held": False, "bar": True, "cursor": waiting.WAIT}
    assert pump(app, lambda: _shown(app) == {"held": False, "bar": False, "cursor": ""})


def test_history_reading_what_changed_shows_it_too(app, tmp_path, monkeypatch):
    """A compare's What changed is read away from the window, seconds for a large save."""
    import threading

    from nms_savecraft import history

    from ..test_history_page import _two_versions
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
        assert _shown(app) == {"held": False, "bar": True, "cursor": waiting.WAIT}
    finally:
        release.set()
    assert pump(app, lambda: page.what_pending is None)
    app.indicate()
    assert _shown(app)["bar"] is False
