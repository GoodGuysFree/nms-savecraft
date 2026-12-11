"""The look for a write that stopped part-way runs off the window's thread (the app
loaded and showed everything, then did not answer for about 2-3 seconds): opening the vault's
session reads every version's list of files (1.2 s alone on a 4.4 GB vault, 5.6 s
while the vault's history is read beside it), so the window keeps answering meanwhile."""
from __future__ import annotations

import threading
from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import writer

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_the_stopped_write_look_is_not_on_the_window_s_thread(app, monkeypatch):
    seen = []

    def on_main() -> bool:
        return threading.current_thread() is threading.main_thread()

    def open_session(vault_root, folders):
        seen.append(("open", on_main()))
        return SimpleNamespace(interrupted=lambda: seen.append(("listed", on_main())) or [])
    monkeypatch.setattr(writer, "open_session", open_session)
    # a stopped write faked without a journal line: the quick look would find none
    from nms_savecraft import writer as _writer
    monkeypatch.setattr(_writer, "look_needed", lambda *_a, **_k: True)
    monkeypatch.setattr(api, "game_running", lambda *a, **k: False)
    app._offered, app._told_waiting = False, False
    app._offer_stopped()
    assert seen == [("open", False), ("listed", False)]
    assert app._offered and not app.working


def test_a_stopped_write_found_off_the_thread_is_still_offered(app, monkeypatch):
    from nms_savecraft.gui import actions
    stopped = writer.Interrupted.__new__(writer.Interrupted)
    stopped.session = SimpleNamespace(interrupted=lambda: [])

    def open_session(vault_root, folders):
        raise stopped
    settled = []
    monkeypatch.setattr(writer, "open_session", open_session)
    # a stopped write faked without a journal line: the quick look would find none
    from nms_savecraft import writer as _writer
    monkeypatch.setattr(_writer, "look_needed", lambda *_a, **_k: True)
    monkeypatch.setattr(api, "game_running", lambda *a, **k: False)
    monkeypatch.setattr(actions, "settle", lambda app_, s: settled.append(s) or False)
    app._offered = False
    app._offer_stopped()
    assert settled == [stopped]
