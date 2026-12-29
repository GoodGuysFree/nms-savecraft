"""Savecraft answers clicks soon after it starts (it showed the page quickly, but stayed waiting for
a long time before anything could be clicked). The look for a write that stopped part-way ran as a
change, holding the whole window busy for seconds (and read the vault's open writes twice); the
vault history's background read showed the busy pointer too. Now the look leaves the window
answering (a change waits for it, said), and the history's read is said in the status bar only."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft.gui import actions


def _app():
    said = []
    return SimpleNamespace(working=False, checking=False, set_status=lambda t="": said.append(t),
                           said=said)


def test_a_look_that_does_not_hold_the_window_still_stops_a_change():
    app = _app()
    seen = {}

    def work():
        seen.update(working=app.working, checking=app.checking, refused=actions._working(app))
        return "found"
    assert actions.busy(None, "Looking...", work) == "found"         # no window: just runs
    app2 = _app()
    app2.update = app2.update_idletasks = lambda: None
    app2.tk = SimpleNamespace(dooneevent=lambda flags: 0)   # actions.pump's turn: nothing waits
    app2.indicate = lambda: None
    seen.clear()

    def work2():
        seen.update(working=app2.working, checking=app2.checking)
        return 1
    assert actions.busy(app2, "Looking...", work2, hold=False) == 1
    assert seen == {"working": False, "checking": True}
    assert app2.checking is False and app2.working is False
    app2.checking = True
    assert actions._working(app2)
    assert "checking" in app2.said[-1]


def test_the_start_s_look_reads_the_open_writes_once(monkeypatch):
    """writer.open_session lists them; the note on those settled elsewhere uses that list."""
    from nms_savecraft import writer

    calls = []

    class Session:
        def interrupted(self):
            calls.append(1)
            return []

        def settled(self):
            return []
    monkeypatch.setattr(writer, "identify", lambda: None)
    monkeypatch.setattr(writer.api, "open_live", lambda *a, **k: Session())
    session = writer.open_session()
    assert writer.found_open(session) == [] and len(calls) == 1


def test_nothing_open_in_the_journal_means_no_full_look(monkeypatch):
    """The journal tells quickly whether a write was in the middle (NMS Save Vault core
    api.writes_open)."""
    from nms_savecraft import writer
    opened = []
    monkeypatch.setattr(writer.api, "writes_open", lambda vault_root=None: False, raising=False)
    monkeypatch.setattr(writer, "open_session", lambda *a, **k: opened.append(1))
    assert writer.look_needed(None) is False and not opened
    monkeypatch.setattr(writer.api, "writes_open", lambda vault_root=None: True, raising=False)
    assert writer.look_needed(None) is True


def test_a_core_without_the_quick_look_takes_the_full_one(monkeypatch):
    from nms_savecraft import writer
    monkeypatch.delattr(writer.api, "writes_open", raising=False)
    assert writer.look_needed(None) is True


def test_a_journal_that_cannot_be_read_takes_the_full_look(monkeypatch):
    from nms_savecraft import writer

    def broken(vault_root=None):
        raise OSError("locked")
    monkeypatch.setattr(writer.api, "writes_open", broken, raising=False)
    assert writer.look_needed(None) is True
