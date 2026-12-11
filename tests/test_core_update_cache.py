"""After a Savecraft update with a new core, what was read of each save and vault version is kept,
unless the core says its readers give something else now (the first start after core 0.6.8 read all
514 vault versions anew, 107 s). The core raises api.INDEX_VERSION whenever what it reads of a save
changes. Made-up saves."""
from __future__ import annotations

import hashlib
from pathlib import Path

from nms_save_vault.core import api, testing

from nms_savecraft import saveindex


def _version(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, {"CommonStateData": {"SaveName": "X"}, "BaseContext": {
        "PlayerStateData": {"Multitools": [], "ShipOwnership": []}}}, name="X")
    data = Path(api.scan_save_dir(live).slots[1].newest.data_path).read_bytes()
    return data, hashlib.sha256(data).hexdigest()


def test_what_was_read_survives_a_new_core_release(tmp_path, monkeypatch):
    data, vid = _version(tmp_path)
    cache = tmp_path / "cache"
    first = saveindex.facts_of(data, cache_dir=cache)
    monkeypatch.setattr(api, "CORE_VERSION", "99.0.0")          # a core update
    assert saveindex.cached_facts(vid, cache) == first


def test_it_is_read_again_when_the_core_reads_saves_otherwise(tmp_path, monkeypatch):
    data, vid = _version(tmp_path)
    cache = tmp_path / "cache"
    saveindex.facts_of(data, cache_dir=cache)
    monkeypatch.setattr(api, "INDEX_VERSION", api.INDEX_VERSION + 1)
    assert saveindex.cached_facts(vid, cache) is None

