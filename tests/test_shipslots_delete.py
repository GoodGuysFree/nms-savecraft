"""Delete a ship or a corvette from its slot (the Ship slots page's right-click menu). The slot is
freed as the game frees one (its entry and look as the game writes an empty slot's, built from no
other slot; its colour flag left); a corvette's designs (its interior) go with it. So it works with
every slot full, a corvette's too. Refused for the ship in use, the only ship, one being edited at
the workshop and one holding an egg. It asks first, every time."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, K, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1, T2


def _fleet(primary=0, **psd):
    return testing.obfuscated(_fleet_plain(primary, **psd))


def _fleet_plain(primary=0, draft=False, **psd):
    ships = [ship("Dart", FIGHTER, 0x11), ship("Hall", CORVETTE, T1), empty_ship(),
             ship("Keel", CORVETTE, T2)] + [empty_ship() for _ in range(8)]
    root = save("Fleet", ships, [base("HomePlanetBase", MINE),
                                 base("PlayerShipBase", MINE, 1, parts=7, ts=T1),
                                 base("PlayerShipBase", MINE, 3, parts=9, ts=T2)],
                primary=primary)
    node = root["BaseContext"]["PlayerStateData"]
    node["ShipUsesLegacyColours"] = [i == 1 for i in range(12)]
    node["CharacterCustomisationData"] = [{"Place": n} for n in range(24)]
    node.update(psd)
    if draft:                                       # a draft at the corvette workshop
        node["PersistentPlayerBases"].append(base("UITempShipBase", MINE))
    return root


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def test_a_ship_is_deleted_and_its_slot_left_empty():
    root = _fleet(primary=3)
    edit = shipslots.delete(root, 0)
    assert "Dart" in edit.what and edit.ask
    after = applied(root, edit)
    s = shipslots.slots_of(after)
    assert s.cards[0].asset is None
    assert [c.asset.name for c in s.cards if c.asset is not None] == ["Hall", "Keel"]
    assert not s.problems()


def test_a_corvette_takes_its_design_with_it():
    root = _fleet(primary=0)
    before = len(_psd(root)[K("PersistentPlayerBases")])
    after = applied(root, shipslots.delete(root, 1))
    s = shipslots.slots_of(after)
    assert s.cards[1].asset is None and not s.problems()
    assert len(_psd(after)[K("PersistentPlayerBases")]) == before - 1
    assert [d.parts for d in s.cards[3].designs] == [9]          # the other keeps its own
    assert _psd(after)[K("ShipUsesLegacyColours")][1] is True    # left, as the game leaves it


def test_the_ship_in_use_is_refused():
    with pytest.raises(EditError, match="current"):
        shipslots.delete(_fleet(primary=0), 0)


def test_one_being_edited_at_the_workshop_is_refused():
    root = _fleet(primary=0, CorvetteEditAssociatedShipIndex=3)
    with_draft = testing.obfuscated(_fleet_plain(primary=0, CorvetteEditAssociatedShipIndex=3,
                                                 draft=True))
    with pytest.raises(EditError, match="workshop"):
        shipslots.delete(with_draft, 3)
    # the index left after the workshop is done (no draft): the normal state (83a §1.3)
    assert "Keel" in shipslots.delete(root, 3).what


def test_only_a_ship_the_game_loads_counts_as_another_ship():
    """A model and a seed marked valid; a corvette only with its design."""
    plain = save("Two", [ship("Dart", FIGHTER, 0x11), ship("Ghost", FIGHTER, 0x12),
                         empty_ship()], [], primary=2)
    ghost = plain["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]
    ghost["Resource"]["Seed"] = [False, "0x12"]        # the game empties it at its next load
    with pytest.raises(EditError, match="only ship"):
        shipslots.delete(testing.obfuscated(plain), 0)


def test_an_empty_slot_has_nothing_to_delete():
    with pytest.raises(EditError, match="empty"):
        shipslots.delete(_fleet(), 2)


def _full(primary=0):
    ships = [ship(f"S{i}", FIGHTER, 0x10 + i) for i in range(11)] + [ship("Keel", CORVETTE, T1)]
    root = save("Full", ships, [base("HomePlanetBase", MINE),
                                base("PlayerShipBase", MINE, 11, parts=7, ts=T1)],
                primary=primary)
    node = root["BaseContext"]["PlayerStateData"]
    node["ShipUsesLegacyColours"] = [True] * 12
    blank = {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
        "BoneScales": [], "Scale": 1.0}}
    painted = {"SelectedPreset": "^", "CustomData": dict(blank["CustomData"], Colours=[
        {"Palette": {"Palette": "Paint", "ColourAlt": "Primary"}, "Colour": [1, 0, 0, 1]}])}
    node["CharacterCustomisationData"] = [painted if n == 8 else blank for n in range(23)]
    return testing.obfuscated(root)


def test_with_every_slot_full_the_slot_is_freed_as_the_game_frees_one():
    """Delete ship... refused a save with every slot full. Now the entry as the game writes an empty
    slot's, in the save's own fields."""
    root = _full()
    edit = shipslots.delete(root, 5)
    assert "S5" in edit.what and edit.ask
    after = applied(root, edit)
    s = shipslots.slots_of(after)
    assert s.cards[5].asset is None and not s.problems()
    assert [c.asset.name for c in s.cards if c.asset is not None] == [
        *(f"S{i}" for i in range(11) if i != 5), "Keel"]
    entry = _psd(after)[K("ShipOwnership")][5]
    assert set(entry) == set(_psd(root)[K("ShipOwnership")][5])       # the save's own fields
    assert entry[K("Resource")] == {K("Filename"): "", K("Seed"): [False, "0x0"]}
    assert entry[K("Name")] == ""
    assert entry[K("Inventory")] == {K("Slots"): [], K("ValidSlotIndices"): [], K("Width"): 1,
                                     K("Height"): 1}
    assert _psd(after)[K("ShipUsesLegacyColours")][5] is True        # left as it was
    looks = _psd(after)[K("CharacterCustomisationData")]
    assert looks[8] == looks[3]                     # its look reset: the empty look
    assert _psd(after)[K("ShipOwnership")][4] == _psd(root)[K("ShipOwnership")][4]


def test_with_every_slot_full_a_corvette_is_freed_with_its_design():
    """It was refused (no empty shape to copy); now the same empty entry as any ship's, and every
    design naming its slot removed, no part refunded."""
    root = _full()
    after = applied(root, shipslots.delete(root, 11))
    s = shipslots.slots_of(after)
    assert s.cards[11].asset is None and not s.problems()
    assert not any(b[K("BaseType")][K("PersistentBaseTypes")] == "PlayerShipBase"
                   for b in _psd(after)[K("PersistentPlayerBases")])
    assert _psd(after)[K("ShipOwnership")][11][K("Resource")][K("Filename")] == ""


def test_the_only_ship_of_a_save_is_refused():
    """The game keeps one ship."""
    root = testing.obfuscated(save("Solo", [ship("Solo", FIGHTER, 0x11), empty_ship()], [],
                                   primary=1))
    with pytest.raises(EditError, match="only ship"):
        shipslots.delete(root, 0)


def test_with_every_slot_full_the_other_refusals_stand():
    with pytest.raises(EditError, match="current"):
        shipslots.delete(_full(primary=5), 5)
