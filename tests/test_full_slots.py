"""Freeing a slot when every slot of its kind is full, by parking it in storage (not
tried in the game yet): a ship's or a
corvette's slot, a companion's and a squadron pilot's are freed as the game frees them, built
from no other slot. And a ship with a model whose seed is marked not
valid comes back empty at the next load, so Savecraft never puts one into a slot. Made-up
saves only."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import companions, copies, pilots, shipslots, storage
from nms_savecraft.edits import EditError

from .test_copies import empty_tool, pilot, ship, tool
from .test_corvettes import CORVETTE, MINE, base
from .test_shipslots import T1


def _full_root():
    """Every ship slot (a corvette in the last), every companion slot and every squadron bay
    full."""
    ships = [ship(f"S{i}", seed=0x10 + i) for i in range(11)] + [ship("Keel", CORVETTE, T1)]
    psd = {"PrimaryShip": 0, "ActiveMultioolIndex": 0,
           "Multitools": [tool("Main", 1), empty_tool()],
           "ShipOwnership": ships, "ShipUsesLegacyColours": [True] * 12,
           "PersistentPlayerBases": [base("PlayerShipBase", MINE, 11, parts=7, ts=T1)],
           "Pets": [{"CreatureID": "^CAT", "CustomName": f"Pet{i}", "BirthTime": 5}
                    for i in range(30)],
           "PetAccessoryCustomisation": [{"Data": [{"SelectedPreset": "^HAT"}] * 3}] * 30,
           "UnlockedPetSlots": [True] * 30,
           "PetBattleTeam": {"TeamMembers": [{"PetIndex": 3}, {"PetIndex": -1},
                                             {"PetIndex": -1}]},
           "SquadronPilots": [pilot(0x20 + 4 * i) for i in range(4)],
           "SquadronUnlockedPilotSlots": [True] * 4}
    return testing.obfuscated({"CommonStateData": {"SaveName": "Full"},
                               "BaseContext": {"PlayerStateData": psd}})


def _psd(root):
    return api.get(root, "BaseContext", "PlayerStateData")


def _park(root, kind, index):
    a = next(x for x in api.assets_of(root) if x.kind == kind and x.index == index)
    edit = storage.take_out(root, a, a.name or kind)
    return api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def test_a_ship_is_parked_from_a_save_with_every_slot_full():
    after = _park(_full_root(), "ship", 5)
    s = shipslots.slots_of(after)
    assert s.cards[5].asset is None and sum(c.asset is not None for c in s.cards) == 11
    entry = api.items(_psd(after), "ShipOwnership")[5]
    assert api.get(entry, "Resource", "Filename") == "" and api.get(entry, "Name") == ""


def test_a_corvette_is_parked_from_a_save_with_every_slot_full():
    """The same empty entry, and every design naming its slot removed."""
    after = _park(_full_root(), "corvette", 11)
    assert shipslots.slots_of(after).cards[11].asset is None
    assert api.items(_psd(after), "PersistentPlayerBases") == []
    assert api.items(_psd(after), "ShipUsesLegacyColours")[11] is True      # left


def test_a_companion_is_parked_from_a_save_with_every_slot_full():
    after = _park(_full_root(), "companion", 3)
    slots = companions.slots_of(after)
    assert not slots[3].filled and sum(s.filled for s in slots) == 29
    team = [api.get(m, "PetIndex") for m in api.items(_psd(after), "PetBattleTeam", "TeamMembers")]
    assert team == [-1, -1, -1]
    held = api.items(_psd(after), "PetAccessoryCustomisation")[3]
    assert [api.get(d, "SelectedPreset") for d in api.items(held, "Data")] == ["^DEFAULT_PET"] * 3


def test_a_squadron_pilot_is_parked_from_a_squadron_with_every_bay_full():
    """Both resources reset, no traits, no rank; the bay stays bought."""
    root = _full_root()
    after = _park(root, "pilot", 2)
    entry = api.items(_psd(after), "SquadronPilots")[2]
    assert entry == pilots.empty_pilot(api.items(_psd(root), "SquadronPilots")[2])
    assert api.get(entry, "NPCResource", "Filename") == "" and api.get(entry, "PilotRank") == 0
    assert api.get(entry, "TraitsSeed") == 0
    assert api.items(_psd(after), "SquadronUnlockedPilotSlots") == [True] * 4
    assert [a.index for a in api.assets_of(after) if a.kind == "pilot"] == [0, 1, 3]


def test_an_empty_form_keeps_the_save_s_own_fields_and_empties_any_other():
    """A field the save does not keep is left out (an older save); one not known to be kept
    is emptied, never carried over from what leaves."""
    empty = {"A": 1, "B": {"C": "x", "D": [1]}, "E": [2]}
    current = {"B": {"C": "old", "New": "private id"}, "A": 9, "Z": {"K": 5}}
    assert copies.shaped(empty, current) == {"B": {"C": "x", "New": ""}, "A": 1,
                                             "Z": {"K": 0}}
    whole = json.loads(api.dumps_named(shipslots.EMPTY_SHIP))
    entry = shipslots.empty_entry(whole)
    assert entry == whole and not copies.seedless(entry)


def test_a_ship_whose_seed_is_marked_not_valid_is_never_put_into_a_slot():
    """The loader does not seed it
    anew, it resets its resource, so the slot comes back empty."""
    target = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "PrimaryShip": 0, "ShipOwnership": [ship("Home"), {"Name": "", "Resource": {
            "Filename": "", "Seed": [False, "0x0"]}, "Inventory": {"Slots": []}}],
        "ShipUsesLegacyColours": [False, False]}}})
    seedless = json.loads(api.dumps_named(ship("Ghost")))
    seedless[copies._key("Resource")][copies._key("Seed")] = [False, "0x51"]
    assert copies.seedless(seedless)
    with pytest.raises(EditError, match="seed is marked not valid"):
        copies.place_entry(target, "ship", seedless, False, "put 'Ghost' in")
    good = json.loads(api.dumps_named(ship("Ghost")))
    assert not copies.seedless(good)
    copies.place_entry(target, "ship", good, False, "put 'Ghost' in")
