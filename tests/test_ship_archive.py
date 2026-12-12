"""The Starship Archive, the freighter's cold storage for ships.
Archive a ship, take it back into a slot, delete one; the
list kept dense as the game keeps it. Made-up saves."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shiparchive, shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, K, applied, empty_ship, save, ship
from .test_shipslots import FIGHTER

ROYAL = "MODELS/COMMON/SPACECRAFT/S-CLASS/S-CLASS_PROC.SCENE.MBIN"


def _full_ship(name, model=FIGHTER, seed=0x51, items=2, tech=3):
    s = ship(name, model, seed)
    s["Inventory"] = {"Slots": [{"Id": f"^ITEM{n}"} for n in range(items)],
                      "ValidSlotIndices": [{"X": 0, "Y": 0}], "Class": {"InventoryClass": "S"},
                      "Width": 8, "Height": 6}
    s["Inventory_Cargo"] = {"Slots": [{"Id": "^CARGO"}], "ValidSlotIndices": [], "Width": 8,
                            "Height": 2, "Class": {"InventoryClass": "S"}}
    s["Inventory_TechOnly"] = {"Slots": [{"Id": f"^TECH{n}"} for n in range(tech)],
                               "ValidSlotIndices": [], "Width": 8, "Height": 4,
                               "Class": {"InventoryClass": "S"}}
    s["Location"], s["Position"] = 7, [1.0, 2.0, 3.0, 1.0]
    s["Direction"], s["VehicleCargo"] = [0.0, 1.0, 0.0, 1.0], [{"x": 1}]
    return s


def _stored(name, model=FIGHTER, seed=0x90):
    r = copy.deepcopy(shiparchive.EMPTY_RECORD)
    r["Ownership"] = _full_ship(name, model, seed, items=0)
    r["ArchivedName"], r["ArchivedClass"] = name, {"ShipClass": "Fighter"}
    r["Customisation"] = {"Look": name}
    r["UsesLegacyColours"] = True
    return r


def _fleet(primary=0, stored=(), state="OnFoot", **psd):
    ships = [_full_ship("Dart", FIGHTER, 0x11), _full_ship("Crown", ROYAL, 0x22),
             empty_ship(), ship("Hall", CORVETTE, 0x33)] + [empty_ship() for _ in range(8)]
    root = save("Fleet", ships, [], primary=primary)
    node = root["BaseContext"]["PlayerStateData"]
    node["ShipUsesLegacyColours"] = [i == 1 for i in range(12)]
    node["CharacterCustomisationData"] = [{"Place": n} for n in range(24)]
    node["CharacterCustomisationData"][4] = {"Look": "Crown's paint"}
    node[shiparchive.LIST] = list(stored) + [copy.deepcopy(shiparchive.EMPTY_RECORD)
                                             for _ in range(shiparchive.SIZE - len(stored))]
    node.update(psd)
    root["BaseContext"]["SpawnStateData"] = {"LastKnownPlayerState": state}
    return testing.obfuscated(root)


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def _classes(model):
    return {FIGHTER: "Fighter", ROYAL: "Royal"}.get(model)


def test_an_empty_archive_reads_as_none():
    a = shiparchive.archive_of(_fleet())
    assert a.records == () and a.size == 18 and not a.gap and not a.full


def test_a_ship_goes_into_the_archive_as_the_game_puts_one_there():
    root = _fleet(primary=0, stored=[_stored("Old")])
    edit = shiparchive.archive(root, 1, shown_name="Crown", class_of=_classes)
    assert "3 slots in use" in edit.ask and "technology" in edit.ask
    after = applied(root, edit)
    a = shiparchive.archive_of(after)
    assert [(r.at, r.name, r.ship_class, r.inventory_class) for r in a.records] == [
        (0, "Old", "Fighter", "C"), (1, "Crown", "Royal", "S")]
    record = _psd(after)[K(shiparchive.LIST)][1]
    owner = record[K("Ownership")]
    assert owner[K("Inventory")][K("Slots")] == [] and owner[K("Inventory_Cargo")][K("Slots")] == []
    assert len(owner[K("Inventory_TechOnly")][K("Slots")]) == 3        # technology stays
    assert owner[K("Inventory")][K("Width")] == 8                     # the grid stays
    assert owner[K("Location")] == 0 and owner[K("VehicleCargo")] == []  # the empty record's
    assert record[K("Customisation")] == {K("Look"): "Crown's paint"}
    assert record[K("UsesLegacyColours")] is True
    # the slot left as the game leaves an empty one
    s = shipslots.slots_of(after)
    assert s.cards[1].asset is None
    slot = _psd(after)[K("ShipOwnership")][1]
    assert slot == _psd(root)[K("ShipOwnership")][2]                  # an empty slot's shape
    assert _psd(after)[K("ShipUsesLegacyColours")][1] is False


def test_the_ship_flown_moves_to_the_first_other_ship():
    root = _fleet(primary=1)
    after = applied(root, shiparchive.archive(root, 1, class_of=_classes))
    assert _psd(after)[K("PrimaryShip")] == 0


def test_a_ship_with_nothing_in_its_inventories_is_archived_without_a_question():
    ships = [ship("Plain", FIGHTER, 0x1), ship("Other", FIGHTER, 0x2)] + [
        empty_ship() for _ in range(10)]
    root = save("Plain", ships, [], primary=1)
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(18)]
    edit = shiparchive.archive(testing.obfuscated(root), 0)
    assert edit.ask == ""


@pytest.mark.parametrize("slot, kw, why", [
    (2, {}, "empty"),
    (3, {}, "corvettes"),
    (0, {"state": "InShip"}, "aboard"),
    (0, {"CorvetteEditAssociatedShipIndex": 0, "PersistentPlayerBases": [
        {"BaseType": {"PersistentBaseTypes": "UITempShipBase"}, "UserData": 4444444444,
         "Objects": []}]}, "workshop"),
])
def test_what_the_game_refuses_is_refused(slot, kw, why):
    with pytest.raises(EditError, match=why):
        shiparchive.archive(_fleet(**kw), slot)


def test_the_only_ship_stays():
    ships = [ship("Only", FIGHTER, 0x1)] + [empty_ship() for _ in range(11)]
    root = save("One", ships, [])
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(18)]
    with pytest.raises(EditError, match="only ship"):
        shiparchive.archive(testing.obfuscated(root), 0)


def test_a_full_archive_says_so():
    root = _fleet(stored=[_stored(f"S{n}", seed=0x100 + n) for n in range(18)])
    with pytest.raises(EditError, match="full"):
        shiparchive.archive(root, 0)


def test_an_archive_with_a_gap_is_left_alone():
    stored = [_stored("A"), copy.deepcopy(shiparchive.EMPTY_RECORD), _stored("B")]
    root = _fleet(stored=stored)
    assert shiparchive.archive_of(root).gap
    for make in (lambda: shiparchive.archive(root, 0), lambda: shiparchive.restore(root, 0),
                 lambda: shiparchive.delete(root, 2)):
        with pytest.raises(EditError, match="empty place"):
            make()


def test_a_save_without_an_archive_says_so():
    root = testing.obfuscated(save("Old", [ship("A"), ship("B", seed=2)], []))
    assert shiparchive.archive_of(root).size == 0
    with pytest.raises(EditError, match="no Starship Archive"):
        shiparchive.archive(root, 0)


def test_a_ship_comes_back_into_the_lowest_empty_slot_and_the_rest_move_down():
    root = _fleet(stored=[_stored("A", seed=0x1), _stored("B", seed=0x2), _stored("C", seed=0x3)])
    edit = shiparchive.restore(root, 1)
    assert "slot 3" in edit.what and not edit.ask
    after = applied(root, edit)
    assert [r.name for r in shiparchive.archive_of(after).records] == ["A", "C"]
    assert [r.at for r in shiparchive.archive_of(after).records] == [0, 1]
    s = shipslots.slots_of(after)
    assert s.cards[2].asset is not None and s.cards[2].asset.name == "B"
    assert _psd(after)[K("CharacterCustomisationData")][5] == {K("Look"): "B"}
    assert _psd(after)[K("ShipUsesLegacyColours")][2] is True
    assert _psd(after)[K("PrimaryShip")] == 0                         # left as it was
    assert not shiparchive.archive_of(after).gap


def test_a_ship_comes_back_into_the_slot_chosen():
    root = _fleet(stored=[_stored("A")])
    after = applied(root, shiparchive.restore(root, 0, slot=7))
    assert shipslots.slots_of(after).cards[7].asset.name == "A"
    with pytest.raises(EditError, match="holds a ship"):
        shiparchive.restore(root, 0, slot=0)


def test_a_full_set_of_slots_says_so():
    ships = [ship(f"S{i}", FIGHTER, 0x10 + i) for i in range(12)]
    root = save("Full", ships, [])
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [_stored("A")] + [
        copy.deepcopy(shiparchive.EMPTY_RECORD) for _ in range(17)]
    with pytest.raises(EditError, match="full"):
        shiparchive.restore(testing.obfuscated(root), 0)


def test_a_record_the_game_would_delete_is_left_alone():
    root = _fleet(stored=[_stored("Odd", model="MODELS/COMMON/VEHICLES/BUGGY.SCENE.MBIN")])
    with pytest.raises(EditError, match="not one the game flies"):
        shiparchive.restore(root, 0)


def test_the_last_record_of_a_full_archive_leaves_an_empty_one_behind():
    root = _fleet(stored=[_stored(f"S{n}", seed=0x100 + n) for n in range(18)])
    after = applied(root, shiparchive.restore(root, 17))
    a = shiparchive.archive_of(after)
    assert len(a.records) == 17 and a.size == 18 and not a.gap


def test_delete_asks_and_moves_the_rest_down():
    root = _fleet(stored=[_stored("A", seed=0x1), _stored("B", seed=0x2), _stored("C", seed=0x3)])
    edit = shiparchive.delete(root, 0)
    assert "'A'" in edit.ask and "Undo" in edit.ask
    after = applied(root, edit)
    assert [r.name for r in shiparchive.archive_of(after).records] == ["B", "C"]
    assert len(_psd(after)[K(shiparchive.LIST)]) == 18


def test_archived_then_restored_is_the_same_ship_without_its_items():
    root = _fleet(primary=0)
    after = applied(root, shiparchive.archive(root, 1, shown_name="Crown", class_of=_classes))
    back = applied(after, shiparchive.restore(after, 0))
    slot = _psd(back)[K("ShipOwnership")][1]
    was = _psd(root)[K("ShipOwnership")][1]
    assert slot[K("Resource")] == was[K("Resource")] and slot[K("Name")] == was[K("Name")]
    assert slot[K("Inventory_TechOnly")] == was[K("Inventory_TechOnly")]
    assert slot[K("Inventory")][K("Slots")] == []
    assert _psd(back)[K("CharacterCustomisationData")][4] == {K("Look"): "Crown's paint"}
    assert shiparchive.archive_of(back).records == ()
