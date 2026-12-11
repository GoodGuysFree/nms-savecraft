"""Duplicate as a new playthrough (its technology layout tests are parked with the
feature), each test-first. Made-up
saves and game data only."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import writer


def test_a_slot_with_part_of_a_save_is_not_offered_as_empty(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, {"CommonStateData": {"SaveName": "A"}}, name="A")
    (live / "save9.hg").write_bytes(b"left over")              # slot 5's data, no meta
    assert 5 not in writer.empty_slots(live) and 4 in writer.empty_slots(live)
