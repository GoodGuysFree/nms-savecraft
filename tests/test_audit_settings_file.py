"""Savecraft's settings file: written durably (fsynced before it
replaces the old one), and one that cannot be read is kept aside before the defaults are used,
so the next save of the settings never overwrites the only copy of the storage save's choice."""
from __future__ import annotations

import json

from nms_savecraft import config


def test_the_settings_are_synced_before_they_replace_the_old_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    synced = []
    real = config.os.fsync
    monkeypatch.setattr(config.os, "fsync", lambda fd: synced.append(fd) or real(fd))
    config.save(config.Settings(storage="x"))
    assert synced
    assert json.loads((tmp_path / "settings.json").read_text("utf-8"))["storage"] == "x"


def test_unreadable_settings_are_kept_aside_before_the_defaults_are_used(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    (tmp_path / "settings.json").write_bytes(b'{"storage": "C:\\\\st_1|steam|3", "th')   # torn
    assert config.load() == config.Settings()
    kept = list(tmp_path.glob("settings.json.unreadable*"))
    assert len(kept) == 1 and kept[0].read_bytes().startswith(b'{"storage"')
    config.save(config.Settings())                  # the defaults written over it later
    assert kept[0].is_file()
