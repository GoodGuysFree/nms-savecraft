"""A copied space station asks with a pronounced warning the user must tick, every time, not
once a session: "Do not upload base" in a bigger font, that the consequences are unknown and the
user's own responsibility, and an "I understand..." box the user must tick before OK is
enabled."""
from __future__ import annotations

from nms_savecraft import copies, edits
from nms_savecraft.gui import actions

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_the_station_warning_is_not_a_once_a_session_one():
    assert copies.STATION_WARNING not in edits.WARNINGS
    ask = copies.STATION_WARNING + " Put it in?"
    assert edits.unwarned(ask, set(edits.WARNINGS))[0] == ask


def test_ok_stays_grey_until_the_user_ticks_that_they_understand(app):
    win, parts = actions.station_window(app, copies.STATION_WARNING + " Put it in?")
    try:
        said = [w.cget("text") for w in parts["big"]]
        assert any("Do not use Upload Base" in s for s in said)
        assert any("consequences are unknown" in s and "your own responsibility" in s
                   for s in said)
        assert parts["agree"].cget("text").startswith("I understand")
        assert parts["ok"].instate(["disabled"])
        parts["agree"].invoke()
        assert not parts["ok"].instate(["disabled"])
        parts["agree"].invoke()
        assert parts["ok"].instate(["disabled"])
        assert "Put it in?" not in parts["body"].cget("text")
    finally:
        win.destroy()


def test_a_station_copy_asks_with_it_every_time(app, monkeypatch):
    asked = []
    monkeypatch.setattr(actions, "ask_station", lambda _app, text: asked.append(text) or True)
    edit = edits.Edit("copy station", (), copies.STATION_WARNING + " Put it in?")
    for _ in range(2):
        ok, shown = actions._warned_ask(app, edit)
        assert ok
        actions._warnings_agreed(app, shown)
    assert len(asked) == 2
