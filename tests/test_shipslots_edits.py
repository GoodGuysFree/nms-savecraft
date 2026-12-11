"""The Ship slots page's fixes (docs/ship-slots-design.md §4 and §8; the game's own rules):
a design is linked to a corvette by its UserData alone, the first design naming a slot wins, so
Savecraft never leaves two; the one a corvette had is kept aside (a UserData no ship slot has,
so the game ignores it and the side panel still shows it). Refused: a slot with a workshop draft
(CorvetteEditAssociatedShipIndex), and the corvette the player is aboard."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1, T2, slot14


def _at(root, parts):
    return next(d for d in shipslots.slots_of(root).orphans + tuple(
        d for c in shipslots.slots_of(root).cards for d in c.designs) if d.parts == parts).at


def test_put_it_back_links_the_anvil_s_design_to_it():
    root = slot14()
    after = applied(root, shipslots.link(root, _at(root, 85), 2))
    s = shipslots.slots_of(after)
    assert [d.parts for d in s.cards[2].designs] == [85]
    assert "P1" not in s.cards[2].problems and "P4" not in s.cards[2].problems


def test_linking_a_design_to_a_corvette_keeps_its_old_one_aside():
    """Yookami's: its own 48 parts back; the temporary layout it showed stays in the side panel,
    on no ship slot (never two on one slot: the first would win)."""
    root = slot14()
    edit = shipslots.link(root, _at(root, 48), 1)
    after = applied(root, edit)
    s = shipslots.slots_of(after)
    assert [d.parts for d in s.cards[1].designs] == [48]
    aside = next(d for d in s.orphans if d.parts == 11)
    assert aside.aside and aside.temporary
    assert "kept aside" in edit.what or "aside" in edit.what


def test_both_fixes_of_slot_14_leave_only_the_temporary_layout_aside():
    root = slot14()
    root = applied(root, shipslots.link(root, _at(root, 85), 2))
    root = applied(root, shipslots.link(root, _at(root, 48), 1))
    s = shipslots.slots_of(root)
    assert [p for p in s.problems() if p[0] != "P2"] == []
    assert [(d.parts, d.aside) for d in s.orphans] == [(11, True)]


def test_put_aside_designs_take_different_numbers():
    root = slot14()
    root = applied(root, shipslots.link(root, _at(root, 48), 1))
    root = applied(root, shipslots.link(root, _at(root, 11), 1))
    s = shipslots.slots_of(root)
    assert [d.parts for d in s.cards[1].designs] == [11]
    slots = [d.slot for d in s.orphans if d.aside]
    assert len(slots) == len(set(slots)) == 1 and s.orphans[0].parts == 48


def test_a_design_cannot_be_linked_to_a_ship_that_is_not_a_corvette_or_an_empty_slot_yet():
    root = slot14()
    with pytest.raises(EditError):
        shipslots.link(root, _at(root, 85), 0)        # a fighter
    with pytest.raises(EditError):
        shipslots.link(root, _at(root, 85), 6)        # empty: needs a new ship record (parked)
    with pytest.raises(EditError):
        shipslots.link(root, _at(root, 85), 40)       # no such slot


def test_linking_a_design_to_the_slot_it_already_names_is_refused():
    root = slot14()
    with pytest.raises(EditError):
        shipslots.link(root, _at(root, 11), 1)


def test_a_design_is_removed():
    root = slot14()
    edit = shipslots.remove(root, _at(root, 48))
    assert edit.ask
    s = shipslots.slots_of(applied(root, edit))
    assert sorted(d.parts for d in s.orphans) == [85]


def test_only_a_design_can_be_removed():
    root = slot14()
    with pytest.raises(EditError):
        shipslots.remove(root, 0)                     # the home base


def _with(root_plain, **spawn):
    psd = root_plain["BaseContext"]["PlayerStateData"]
    psd.update({k: v for k, v in spawn.items() if k != "state"})
    if spawn.get("CorvetteEditAssociatedShipIndex", -1) >= 0:      # a draft at the workshop
        psd["PersistentPlayerBases"].append(base("UITempShipBase", MINE))
    if "state" in spawn:
        root_plain["BaseContext"]["SpawnStateData"] = {"LastKnownPlayerState": spawn["state"]}
    return testing.obfuscated(root_plain)


def _plain():
    return save("Two", [ship("Hall", CORVETTE, T1), ship("Keel", CORVETTE, T2), empty_ship(),
                        ship("Dart", FIGHTER)], [
        base("PlayerShipBase", MINE, 0, parts=7, ts=T1),
        base("PlayerShipBase", MINE, 9, parts=9, ts=T2)], primary=3)


def test_a_corvette_with_a_workshop_draft_is_refused():
    root = _with(_plain(), CorvetteEditAssociatedShipIndex=0)
    with pytest.raises(EditError, match="workshop"):
        shipslots.link(root, 1, 0)
    assert shipslots.refusal(root, 0) and shipslots.refusal(root, 1) is None


def test_the_corvette_the_player_is_aboard_is_refused():
    for state in ("OnFootInCorvette", "OnFootInCorvetteLanded", "InShip", "InShipLanded"):
        root = _with(_plain(), PrimaryShip=0, state=state)
        with pytest.raises(EditError, match="aboard"):
            shipslots.link(root, 1, 0)
    root = _with(_plain(), PrimaryShip=0, state="OnFoot")
    shipslots.link(root, 1, 0)


def test_a_save_where_no_workshop_draft_is_kept_is_fine():
    root = _with(_plain(), CorvetteEditAssociatedShipIndex=-1)
    assert shipslots.refusal(root, 0) is None


def test_the_index_the_workshop_leaves_without_a_draft_refuses_nothing():
    """The index stays after the workshop is done, its draft gone;
    that is the normal state (the last corvette finished there was never parked or deleted)."""
    plain = _plain()
    plain["BaseContext"]["PlayerStateData"]["CorvetteEditAssociatedShipIndex"] = 0
    root = testing.obfuscated(plain)
    assert shipslots.refusal(root, 0) is None
    shipslots.link(root, 1, 0)


def test_a_design_put_aside_is_not_a_problem():
    """Kept aside on purpose: the save loses its "(!)" once both of slot 14's fixes are made."""
    root = slot14()
    root = applied(root, shipslots.link(root, _at(root, 85), 2))
    root = applied(root, shipslots.link(root, _at(root, 48), 1))
    assert shipslots.slots_of(root).problems() == [] and not shipslots.has_problems(root)


def test_a_design_is_not_taken_from_a_corvette_the_player_is_aboard_or_drafting():
    """Put it back on slot 0 took the design from slot 1 while the player was aboard
    slot 1 (or a workshop draft was open for it), leaving slot 1 with none."""
    for spawn in ({"PrimaryShip": 1, "state": "InShip"}, {"CorvetteEditAssociatedShipIndex": 1}):
        plain = save("Taken", [ship("Hall", CORVETTE, T1), ship("Keel", CORVETTE, T2)], [
            base("PlayerShipBase", MINE, 1, parts=7, ts=T1)], primary=0)
        root = _with(plain, **spawn)
        at = shipslots.slots_of(root).cards[1].designs[0].at
        with pytest.raises(EditError):
            shipslots.link(root, at, 0)


def test_an_expedition_s_problems_mark_a_save_too():
    """The page shows and fixes the main game's slots and the expedition's: a corvette problem
    in either is a "(!)"."""
    plain = save("Exp", [ship("Hall", CORVETTE, T1)],
                 [base("PlayerShipBase", MINE, 0, parts=7, ts=T1)])
    plain["ExpeditionContext"] = {"PlayerStateData": {
        "PrimaryShip": 0, "ShipOwnership": [ship("Lost", CORVETTE, T2)],
        "ShipUsesLegacyColours": [False], "PersistentPlayerBases": []}}
    root = testing.obfuscated(plain)
    assert shipslots.slots_of(root, "expedition").problems()
    assert not shipslots.slots_of(root, "base").problems()
    assert shipslots.has_problems(root)
