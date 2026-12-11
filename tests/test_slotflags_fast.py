"""Apply All Changes records each save's corvette check before and after the write;
it decoded each save whole both times (responsiveness plan Tier 3.1, 2026-11-23).
A save already recorded is not decoded again, and the save just written is checked from its
held changes as parsed, not decoded from disk. Made-up saves."""
from __future__ import annotations

from pathlib import Path

from nms_save_vault.core import api, testing

from nms_savecraft import slotflags
from nms_savecraft.saveindex import Place


def _live(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, {"CommonStateData": {"SaveName": "One"}, "BaseContext": {
        "PlayerStateData": {"ShipOwnership": [], "PersistentPlayerBases": []}}}, name="One")
    return live, Place(live, "steam", 1, "A")


def _decodes(monkeypatch) -> list:
    calls = []
    real = slotflags.api.decode_save
    monkeypatch.setattr(slotflags.api, "decode_save",
                        lambda data, **k: calls.append(len(data)) or real(data, **k))
    return calls


def test_a_save_recorded_already_is_not_decoded_again(tmp_path, monkeypatch):
    live, place = _live(tmp_path)
    cache = tmp_path / "cache"
    slotflags.record_places(cache, [place])
    calls = _decodes(monkeypatch)
    slotflags.record_places(cache, [place])
    assert calls == []
    data = Path(api.scan_save_dir(live).slots[1].newest.data_path).read_bytes()
    assert slotflags.sha_of(data) in slotflags.load(cache)


def test_a_save_just_written_is_checked_from_its_parse(tmp_path, monkeypatch):
    _live_dir, place = _live(tmp_path)
    cache = tmp_path / "cache"
    calls = _decodes(monkeypatch)
    seen = []
    real = slotflags.shipslots.has_problems
    monkeypatch.setattr(slotflags.shipslots, "has_problems",
                        lambda root: seen.append(root) or real(root))
    root = {"given": True}
    slotflags.record_places(cache, [place], root_of=lambda p: root if p == place else None)
    assert calls == [] and seen == [root]
