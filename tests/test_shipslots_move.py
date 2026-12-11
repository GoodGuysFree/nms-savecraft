"""Moving a ship to another slot, or swapping two (docs/ship-slots-design.md §8: dragging a
ship from one slot to another). In the game data, exactly six
things name a ship slot and all follow the ship: ShipOwnership[i], ShipUsesLegacyColours[i],
CharacterCustomisationData[i < 6 ? i + 3 : i + 11], a corvette design's UserData, PrimaryShip
and CorvetteEditAssociatedShipIndex. A design on neither ship (an orphan on an empty slot or a
non-corvette) would be adopted: it is kept aside. Refused while the player is aboard either."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, K, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1, T2, slot14


def _plain(**psd):
    ships = [ship("Dart", FIGHTER, 0x11), ship("Hall", CORVETTE, T1), empty_ship(),
             ship("Keel", CORVETTE, T2)] + [empty_ship() for _ in range(8)]
    plain = save("Fleet", ships, [base("HomePlanetBase", MINE),
                                  base("PlayerShipBase", MINE, 1, parts=7, ts=T1),
                                  base("PlayerShipBase", MINE, 3, parts=9, ts=T2),
                                  base("PlayerShipBase", MINE, 2, parts=4, ts=5)], primary=1)
    node = plain["BaseContext"]["PlayerStateData"]
    node["ShipUsesLegacyColours"] = [i == 1 for i in range(12)]
    node["CharacterCustomisationData"] = [{"Place": n} for n in range(24)]
    node.update(psd)
    return plain


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def test_a_ship_moved_to_an_empty_slot_takes_everything_that_names_its_slot():
    root = testing.obfuscated(_plain(CorvetteEditAssociatedShipIndex=1))
    after = applied(root, shipslots.move(root, 1, 7))
    s = shipslots.slots_of(after)
    assert s.cards[7].asset.name == "Hall" and s.cards[1].asset is None
    assert [d.parts for d in s.cards[7].designs] == [7]
    psd = _psd(after)
    assert psd[K("PrimaryShip")] == 7
    assert psd[K("CorvetteEditAssociatedShipIndex")] == 7
    assert psd[K("ShipUsesLegacyColours")][7] is True and psd[K("ShipUsesLegacyColours")][1] is False
    looks = psd[K("CharacterCustomisationData")]
    assert looks[7 + 11][K("Place")] == 4 and looks[4][K("Place")] == 18


def test_two_ships_swap():
    root = testing.obfuscated(_plain())
    after = applied(root, shipslots.move(root, 1, 3))
    s = shipslots.slots_of(after)
    assert (s.cards[1].asset.name, s.cards[3].asset.name) == ("Keel", "Hall")
    assert [d.parts for d in s.cards[1].designs] == [9]
    assert [d.parts for d in s.cards[3].designs] == [7]
    assert _psd(after)[K("PrimaryShip")] == 3


def test_a_design_left_on_the_empty_target_is_kept_aside_not_adopted():
    root = testing.obfuscated(_plain())
    after = applied(root, shipslots.move(root, 3, 2))
    s = shipslots.slots_of(after)
    assert [d.parts for d in s.cards[2].designs] == [9]
    assert [(d.parts, d.aside) for d in s.orphans] == [(4, True)]


def test_a_fighter_moves_too():
    root = testing.obfuscated(_plain())
    after = applied(root, shipslots.move(root, 0, 5))
    assert shipslots.slots_of(after).cards[5].asset.name == "Dart"


def test_moving_while_aboard_either_ship_is_refused():
    plain = _plain()
    plain["BaseContext"]["SpawnStateData"] = {"LastKnownPlayerState": "OnFootInCorvette"}
    root = testing.obfuscated(plain)
    for a, b in ((1, 7), (3, 1)):
        with pytest.raises(EditError, match="aboard"):
            shipslots.move(root, a, b)


def test_nothing_to_move_or_nowhere_to_go_is_refused():
    root = testing.obfuscated(_plain())
    for a, b in ((2, 5), (1, 1), (1, 12), (-1, 3)):
        with pytest.raises(EditError):
            shipslots.move(root, a, b)


def test_slot_14_s_anvil_can_move():
    root = slot14()
    after = applied(root, shipslots.move(root, 2, 6))
    s = shipslots.slots_of(after)
    assert s.cards[6].asset.name == "The Hammer of the Deep" and "P1" in s.cards[6].problems
