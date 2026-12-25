"""The window's 4-second poll looks for the live save folders at most once a minute (report
0.1.3.t1 F1: on a Mac the core's look could take seconds and froze the window)."""
from __future__ import annotations

from pathlib import Path

from nms_save_vault.core import api

from nms_savecraft import saveindex


def test_the_poll_looks_for_the_live_folders_once_a_minute(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(api, "live_save_dirs", lambda: asked.append(1) or [tmp_path])
    clock = [1000.0]
    monkeypatch.setattr(saveindex, "_now", lambda: clock[0])
    (tmp_path / "save.hg").write_bytes(b"x")
    first = saveindex.live_stamp()
    for _ in range(14):                         # a minute of 4-second polls
        clock[0] += 4.0
        assert saveindex.live_stamp() == first
    assert len(asked) == 1
    clock[0] += 4.0
    saveindex.live_stamp()
    assert len(asked) == 2                      # a new folder shows within a minute


def test_named_folders_are_not_looked_for(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "live_save_dirs", lambda: (_ for _ in ()).throw(AssertionError))
    assert saveindex.live_stamp([Path(tmp_path)]) == ()
