"""The Ship slots page's reading of a save (docs/ship-slots-design.md §2: a page for ship slot
maintenance, where a save with any corvette problem, such as orphans, gets a (!)). A corvette's
design is a ``PlayerShipBase`` record whose ``UserData`` is its ship slot (as the game data shows);
its ``Owner.TS`` is when it was made, the corvette's seed in real saves, so a design left behind can
be matched to the ship it was made for.

Problems: P1 a corvette with no design; P2 a design naming an empty or non-corvette slot (an
orphan); P3 two designs naming one corvette; P4 a design made for another slot's corvette."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import shipslots

from .test_corvettes import CORVETTE, MINE, base, empty_ship, save, ship

FIGHTER = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
SHUTTLE = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"
T1, T2, T_GONE = 1_756_659_119, 1_756_824_620, 1_756_123_341


def slot14():
    """A real save's slot as read on 2026-11-21: ship 1 a corvette showing a design
    made for a deleted one, ship 2 the Hammer with none, its design and ship 1's own left on
    slots 5 and 4 (a fighter and a shuttle now)."""
    return testing.obfuscated(save("Hatchery Run", [
        ship("Golden Vector", FIGHTER, 0x1), ship("", CORVETTE, T1),
        ship("The Hammer of the Deep", CORVETTE, T2), ship("", FIGHTER, 0xA5),
        ship("", SHUTTLE, 0xB5), ship("", FIGHTER, 0xF1), empty_ship()], [
        base("HomePlanetBase", MINE),
        base("PlayerShipBase", MINE, 4, parts=48, ts=T1 + 1),
        base("PlayerShipBase", MINE, 5, parts=85, ts=T2),
        base("PlayerShipBase", MINE, 1, parts=11, ts=T_GONE)], primary=6))


def healthy():
    return testing.obfuscated(save("Fine", [
        ship("Swift", FIGHTER), ship("Hall", CORVETTE, T1), empty_ship()], [
        base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 1, parts=7, ts=T1)]))


def test_every_ship_slot_is_a_card_with_its_ship_or_empty():
    s = shipslots.slots_of(slot14())
    assert [c.slot for c in s.cards] == list(range(7))
    assert s.cards[0].asset.name == "Golden Vector" and not s.cards[0].corvette
    assert s.cards[2].corvette and s.cards[2].asset.name == "The Hammer of the Deep"
    assert s.cards[6].asset is None
    assert s.primary == 6


def test_a_healthy_save_has_no_problems():
    s = shipslots.slots_of(healthy())
    assert s.problems() == [] and s.orphans == ()
    (design,) = s.cards[1].designs
    assert design.parts == 7 and design.slot == 1 and design.made == T1
    assert not shipslots.has_problems(healthy())


def test_a_corvette_with_no_design_is_p1():
    s = shipslots.slots_of(slot14())
    assert "P1" in s.cards[2].problems
    assert ("P1", 2) in s.problems()


def test_a_design_naming_a_non_corvette_slot_is_an_orphan_p2():
    s = shipslots.slots_of(slot14())
    assert sorted(d.parts for d in s.orphans) == [48, 85]
    assert all(d.slot in (4, 5) for d in s.orphans)
    assert not s.cards[4].designs and not s.cards[5].designs
    assert sum(1 for p in s.problems() if p[0] == "P2") == 2


def test_a_design_naming_an_empty_or_missing_slot_is_an_orphan():
    root = testing.obfuscated(save("Gone", [ship("Swift", FIGHTER), empty_ship()], [
        base("PlayerShipBase", MINE, 1, parts=5), base("PlayerShipBase", MINE, 30, parts=6)]))
    s = shipslots.slots_of(root)
    assert sorted(d.slot for d in s.orphans) == [1, 30]


def test_two_designs_naming_one_corvette_is_p3():
    root = testing.obfuscated(save("Two", [ship("Hall", CORVETTE, T1)], [
        base("PlayerShipBase", MINE, 0, parts=7, ts=T1),
        base("PlayerShipBase", MINE, 0, parts=9, ts=T2)]))
    s = shipslots.slots_of(root)
    assert "P3" in s.cards[0].problems and len(s.cards[0].designs) == 2


def test_a_design_is_matched_to_the_corvette_it_was_made_for_p4():
    """Made at the corvette's seed, or a second after it (a real save: 0 and 1 s)."""
    s = shipslots.slots_of(slot14())
    made_for = {d.parts: d.made_for for d in s.orphans}
    assert made_for == {85: 2, 48: 1}
    (shown,) = s.cards[1].designs
    assert shown.parts == 11 and shown.made_for is None
    assert "P4" in s.cards[1].problems          # its own design is left elsewhere
    assert ("P4", 1) in s.problems() and ("P4", 2) in s.problems()


def test_a_design_on_its_own_corvette_is_not_p4():
    s = shipslots.slots_of(healthy())
    assert s.cards[1].designs[0].made_for == 1 and "P4" not in s.cards[1].problems


def test_two_corvettes_with_one_seed_each_keep_their_own_design():
    """A copied corvette keeps its seed (a real save: ships 6 and 10): the design on each is
    its own, not one made for the other."""
    root = testing.obfuscated(save("Copies", [ship("A", CORVETTE, T2), ship("B", CORVETTE, T2)], [
        base("PlayerShipBase", MINE, 0, parts=7, ts=T2),
        base("PlayerShipBase", MINE, 1, parts=9, ts=T2)]))
    s = shipslots.slots_of(root)
    assert s.problems() == []
    assert [c.designs[0].made_for for c in s.cards] == [0, 1]


def test_slot_14_has_problems():
    assert shipslots.has_problems(slot14())


def test_a_save_without_ships_or_bases_reads_as_nothing():
    root = testing.obfuscated(save("Bare", [], []))
    s = shipslots.slots_of(root)
    assert s.cards == () and s.orphans == () and not shipslots.has_problems(root)


def test_the_game_s_temporary_layout_is_known_by_its_time():
    """A corvette the game finds no design for gets ``emergencyshipbase.mbin`` (made
    1756123341) on its first spawn; the 11-part one."""
    s = shipslots.slots_of(slot14())
    (shown,) = s.cards[1].designs
    assert shown.temporary
    assert not any(d.temporary for d in s.orphans)


def test_a_design_made_two_seconds_after_a_seed_is_not_matched():
    root = testing.obfuscated(save("Late", [ship("Hall", CORVETTE, T1), empty_ship()], [
        base("PlayerShipBase", MINE, 1, parts=7, ts=T1 + 2)]))
    assert shipslots.slots_of(root).orphans[0].made_for is None
