"""A live save that did not change since it was read is not read again (responsiveness report Tier
2.1: every light read after each held change read every save file whole, hashed it and parsed its
cached facts: 0.2 s on a real folder). Told by its size, time and file id; a file changed in the
last moments is always read again, as git does, since two writes within the clock's step could look
alike. Each folder is scanned once per read."""
from __future__ import annotations

import os
import time
from pathlib import Path

from nms_save_vault.core import api, testing

from nms_savecraft import saveindex


def _save(live: Path, slot: int, name: str, *, old: bool = True) -> api.MemberView:
    testing.write_steam_save(live, slot, {"CommonStateData": {"SaveName": name}, "BaseContext": {
        "PlayerStateData": {"Multitools": [], "ShipOwnership": []}}}, name=name)
    member = api.scan_save_dir(live).slots[slot].newest
    if old:                                     # as a save is when the window reads it
        past = time.time_ns() - 60 * 10**9
        os.utime(member.data_path, ns=(past, past))
        member = api.scan_save_dir(live).slots[slot].newest
    return member


def _counting(monkeypatch) -> list:
    reads = []
    real = saveindex.facts_of
    monkeypatch.setattr(saveindex, "facts_of",
                        lambda data, **k: reads.append(len(data)) or real(data, **k))
    return reads


def test_an_unchanged_save_is_not_read_again(tmp_path, monkeypatch):
    saveindex.forget_read()
    live = tmp_path / "st_76561198000000001"
    member = _save(live, 1, "First")
    reads = _counting(monkeypatch)
    first = saveindex.member_facts(member, tmp_path / "cache")
    again = saveindex.member_facts(member, tmp_path / "cache")
    assert again == first and len(reads) == 1


def test_a_save_changed_since_is_read_again(tmp_path, monkeypatch):
    saveindex.forget_read()
    live = tmp_path / "st_76561198000000001"
    member = _save(live, 1, "First")
    reads = _counting(monkeypatch)
    saveindex.member_facts(member, tmp_path / "cache")
    member = _save(live, 1, "Second")
    assert saveindex.member_facts(member, tmp_path / "cache").names is not None
    assert len(reads) == 2


def test_a_save_written_moments_ago_is_always_read_again(tmp_path, monkeypatch):
    saveindex.forget_read()
    live = tmp_path / "st_76561198000000001"
    member = _save(live, 1, "First", old=False)
    reads = _counting(monkeypatch)
    saveindex.member_facts(member, tmp_path / "cache")
    saveindex.member_facts(member, tmp_path / "cache")
    assert len(reads) == 2


def test_a_read_of_the_saves_scans_each_folder_once(tmp_path, monkeypatch):
    saveindex.forget_read()
    live = tmp_path / "st_76561198000000001"
    _save(live, 1, "First")
    _save(live, 2, "Second")
    scans = []
    real = api.scan_save_dir
    monkeypatch.setattr(saveindex.api, "scan_save_dir",
                        lambda folder: scans.append(folder) or real(folder))
    found = saveindex.read_live([live], cache_dir=tmp_path / "cache")
    assert len(found.saves) == 2 and len(scans) == 1
