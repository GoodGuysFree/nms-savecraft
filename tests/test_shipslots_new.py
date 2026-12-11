"""A design dropped on an empty ship slot makes a new corvette (docs/ship-slots-design.md §8;
nmsdata 1.13.0 ``rules.corvette_template``). The slot gets the
game's own corvette record (botsavecorvetteexpedition.mbin's ShipOwnership[0], the 5 base
technologies) with a seed of now (+1 while another ship has it), its name empty, its legacy
colour flag false and the empty customisation entry; the design is linked to it, the only one
on that slot. Not tested in game yet."""
from __future__ import annotations

import json
import time

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, K, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1, T2

INV = {"Slots": [], "ValidSlotIndices": [], "Width": 8, "Height": 5}


def template(with_cargo=True):
    record = {"Name": "", "Resource": {"Filename": CORVETTE, "Seed": [True, "0x68AC50CC"]},
              "Inventory": dict(INV)}
    if with_cargo:
        record["VehicleCargo"] = []
    return {"ShipOwnership": {"save": record},
            "CharacterCustomisationData": {"save": {"SelectedPreset": "^", "CustomData": {}}},
            "ShipUsesLegacyColours": {"save": False}}


def target(**psd):
    ships = [ship("Dart", FIGHTER, 0x11), ship("Hall", CORVETTE, T1)] + [
        empty_ship() for _ in range(10)]
    plain = save("Fleet", ships, [base("HomePlanetBase", MINE),
                                  base("PlayerShipBase", MINE, 1, parts=7, ts=T1),
                                  base("PlayerShipBase", MINE, 5, parts=85, ts=T2),
                                  base("PlayerShipBase", MINE, 4, parts=3, ts=9)], primary=0)
    node = plain["BaseContext"]["PlayerStateData"]
    node["ShipUsesLegacyColours"] = [True] * 12
    node["CharacterCustomisationData"] = [{"SelectedPreset": "^X", "CustomData": {}}
                                          for _ in range(24)]
    node.update(psd)
    return testing.obfuscated(plain)


def _design(root, parts):
    s = shipslots.slots_of(root)
    return next(d for d in s.orphans if d.parts == parts).at


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def test_a_design_on_an_empty_slot_makes_a_corvette_with_it():
    root = target()
    before = int(time.time())
    edit = shipslots.new_corvette(root, _design(root, 85), 6, template())
    after = applied(root, edit)
    s = shipslots.slots_of(after)
    card = s.cards[6]
    assert card.corvette and [d.parts for d in card.designs] == [85]
    assert card.problems == ()
    seed = int(_psd(after)[K("ShipOwnership")][6][K("Resource")][K("Seed")][1], 16)
    assert before <= seed <= int(time.time()) + 2
    assert _psd(after)[K("ShipUsesLegacyColours")][6] is False
    assert _psd(after)[K("CharacterCustomisationData")][17][K("SelectedPreset")] == "^"
    assert "new corvette" in edit.what


def test_a_seed_another_ship_has_is_not_used():
    root = target()
    now = int(time.time())
    plain_ships = _psd(root)[K("ShipOwnership")]
    plain_ships[0][K("Resource")][K("Seed")] = [True, f"0x{now:X}"]
    plain_ships[1][K("Resource")][K("Seed")] = [True, f"0x{now + 1:X}"]
    after = applied(root, shipslots.new_corvette(root, _design(root, 85), 6, template()))
    seed = int(_psd(after)[K("ShipOwnership")][6][K("Resource")][K("Seed")][1], 16)
    assert seed not in (now, now + 1)


def test_another_design_on_that_slot_is_kept_aside():
    root = target()
    after = applied(root, shipslots.new_corvette(root, _design(root, 85), 4, template()))
    s = shipslots.slots_of(after)
    assert [d.parts for d in s.cards[4].designs] == [85]
    assert [(d.parts, d.aside) for d in s.orphans] == [(3, True)]


def test_a_field_this_save_s_ships_leave_out_is_left_out():
    """Some saves keep no VehicleCargo in a ship."""
    root = target()
    after = applied(root, shipslots.new_corvette(root, _design(root, 85), 6, template()))
    assert K("VehicleCargo") not in _psd(after)[K("ShipOwnership")][6]


def test_only_an_empty_slot_and_only_with_the_template():
    root = target()
    with pytest.raises(EditError):
        shipslots.new_corvette(root, _design(root, 85), 0, template())
    with pytest.raises(EditError, match="game data"):
        shipslots.new_corvette(root, _design(root, 85), 6, {})
    with pytest.raises(EditError):
        shipslots.new_corvette(root, _design(root, 85), 12, template())


def test_link_says_to_drop_a_design_on_an_empty_slot_through_new_corvette():
    root = target()
    with pytest.raises(EditError):
        shipslots.link(root, _design(root, 85), 6)
