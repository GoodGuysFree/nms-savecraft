"""The Starship Archive: each fault proven by a failing test first. Made-up saves."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shiparchive, toolrack
from nms_savecraft.edits import EditError

from .test_copies import empty_tool, tool
from .test_corvettes import CORVETTE, K, applied, empty_ship, save, ship
from .test_ship_archive import _fleet, _full_ship, _psd
from .test_shipslots import FIGHTER


def _with_archive(root):
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(18)]
    return testing.obfuscated(root)


def test_the_question_says_everything_in_them_goes_not_a_count_of_items():
    """One stack of 9,999 read as "the 1 item there is lost"."""
    edit = shiparchive.archive(_fleet(), 1)
    assert "everything in them is lost" in edit.ask and "3 slots in use" in edit.ask
    assert "items there" not in edit.ask


def test_the_records_are_written_as_the_game_writes_them():
    root = _fleet()
    edit = shiparchive.archive(root, 1)
    assert all(b", " not in c.raw and b": " not in c.raw for c in edit.changes)
    tools = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "Multitools": [tool("A", 1), tool("B", 2), empty_tool()],
        toolrack.LIST: [copy.deepcopy(toolrack.EMPTY_RECORD) for _ in range(18)]}}})
    edit = toolrack.store(tools, 1)
    assert all(b", " not in c.raw and b": " not in c.raw for c in edit.changes)


def test_a_corvette_by_its_class_is_refused_too():
    with pytest.raises(EditError, match="corvettes"):
        shiparchive.archive(_fleet(), 0, class_of=lambda model: "Corvette")


def test_a_ship_with_no_name_known_is_kept_with_none_not_its_type(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import present
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "")
    unnamed = SimpleNamespace(name="", kind="ship")
    assert present.own_or_generated(unnamed, None) == ""
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "Golden Arrow")
    assert present.own_or_generated(unnamed, None) == "Golden Arrow"
    assert present.own_or_generated(SimpleNamespace(name="Mine", kind="ship"), None) == "Mine"
    edit = shiparchive.archive(_fleet(), 0, shown_name="")
    assert edit.what == "archive the ship 'Dart'"
    ships = [ship("", FIGHTER, 0x1), ship("Other", FIGHTER, 0x2)] + [
        empty_ship() for _ in range(10)]
    root = _with_archive(save("Plain", ships, [], primary=1))
    assert shiparchive.archive(root, 0).what == "archive the ship in slot 1"


def test_the_ship_flown_moves_to_a_ship_not_a_corvette():
    ships = [ship("Hall", CORVETTE, 0x33), _full_ship("Dart", FIGHTER, 0x11),
             _full_ship("Arrow", FIGHTER, 0x12)] + [empty_ship() for _ in range(9)]
    root = _with_archive(save("Fleet", ships, [], primary=1))
    after = applied(root, shiparchive.archive(root, 1))
    assert _psd(after)[K("PrimaryShip")] == 2


def test_an_empty_slot_held_by_the_workshop_is_said_so():
    ships = [ship(f"S{i}", FIGHTER, 0x10 + i) for i in range(11)] + [empty_ship()]
    root = save("Busy", ships, [], primary=0)
    root["BaseContext"]["PlayerStateData"]["CorvetteEditAssociatedShipIndex"] = 11
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(18)]
    stored = copy.deepcopy(shiparchive.EMPTY_RECORD)
    stored["Ownership"] = ship("Old", FIGHTER, 0x90)
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST][0] = stored
    with pytest.raises(EditError, match="workshop"):
        shiparchive.restore(testing.obfuscated(root), 0)


def test_the_slot_emptied_takes_an_empty_slot_s_shape_when_the_save_has_one():
    root = _fleet()
    after = applied(root, shiparchive.archive(root, 1))
    assert _psd(after)[K("ShipOwnership")][1] == _psd(root)[K("ShipOwnership")][2]


def test_with_every_slot_full_the_slot_is_cleared_in_place():
    ships = [_full_ship(f"S{i}", FIGHTER, 0x10 + i) for i in range(12)]
    root = _with_archive(save("Full", ships, [], primary=0))
    after = applied(root, shiparchive.archive(root, 5))
    slot = _psd(after)[K("ShipOwnership")][5]
    assert slot[K("Resource")][K("Filename")] == "" and slot[K("Name")] == ""
    assert slot[K("Resource")][K("Seed")] == [False, "0x0"]
    for inv in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        assert slot[K(inv)][K("Slots")] == []
