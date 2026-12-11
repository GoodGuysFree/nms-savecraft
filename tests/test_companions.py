"""A save's companions and eggs: the slots (locked ones too), the battle team, the eggs and when
they hatch; move or swap a companion with its accessories and the team following, release one,
unlock a slot, make an egg ready to hatch. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import companions
from nms_savecraft.edits import EditError

from .test_corvettes import K, applied

NOW = 1_790_000_000


def pet(creature="", name=""):
    return {"CreatureID": f"^{creature}" if creature else "^", "CustomName": name,
            "BirthTime": NOW - 500_000 if creature else 0, "HasBeenSummoned": True,
            "EggModified": False}


def accessories(tag=""):
    return {"Data": [{"Tag": tag}, {"Tag": ""}, {"Tag": ""}]}


def _save(team=(0, -1, 2), flags=None, pets=None, eggs=None):
    pets = pets if pets is not None else (
        [pet("CAT", "Tom"), pet(), pet("DOG", "Rex"), pet("BIRD", "")] + [pet() for _ in range(26)])
    held = [accessories(f"hat{i}") if not p["CustomName"] == "" or p["CreatureID"] != "^"
            else accessories() for i, p in enumerate(pets)]
    flags = flags if flags is not None else [i < 6 for i in range(len(pets))]
    eggs = eggs if eggs is not None else (
        [pet("EGGCAT", "Kit"), pet()] + [pet() for _ in range(16)])
    eggs[0]["BirthTime"] = NOW - 3600              # laid an hour ago
    psd = {"Pets": pets, "PetAccessoryCustomisation": held, "UnlockedPetSlots": flags,
           "Eggs": eggs, "PetBattleTeam": {"TeamMembers": [{"PetIndex": n} for n in team]}}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": psd}})


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def _team(root):
    return [m[K("PetIndex")] for m in _psd(root)[K("PetBattleTeam")][K("TeamMembers")]]


def test_slots_say_what_holds_them_what_is_locked_and_the_team():
    slots = companions.slots_of(_save())
    assert len(slots) == 30
    assert [(s.index, s.name, s.creature, s.team) for s in slots if s.filled] == [
        (0, "Tom", "CAT", 0), (2, "Rex", "DOG", 2), (3, "", "BIRD", None)]
    assert not slots[1].locked and not slots[5].locked and slots[6].locked


def test_the_first_two_slots_are_never_locked():
    slots = companions.slots_of(_save(flags=[False] * 30))
    assert not slots[0].locked and not slots[1].locked and slots[4].locked


def test_eggs_and_when_they_hatch():
    eggs = companions.eggs_of(_save())
    assert len(eggs) == 18 and eggs[0].filled and eggs[0].name == "Kit" and not eggs[1].filled
    assert eggs[0].ready_in(NOW) == companions.INCUBATION - 3600
    assert eggs[0].ready_in(NOW + companions.INCUBATION) == 0


def test_a_companion_moves_with_its_accessories_and_the_team_follows():
    root = _save()
    edit = companions.move(root, 0, 4)
    assert edit.what == "move companion 'Tom' to slot 5" and not edit.ask
    after = applied(root, edit)
    pets = _psd(after)[K("Pets")]
    assert pets[4][K("CustomName")] == "Tom" and pets[0][K("CreatureID")] == "^"
    held = _psd(after)[K("PetAccessoryCustomisation")]
    assert held[4][K("Data")][0][K("Tag")] == "hat0"
    assert _team(after) == [4, -1, 2]


def test_two_companions_swap_and_so_do_their_places_in_the_team():
    root = _save()
    edit = companions.move(root, 0, 2)
    assert edit.what.startswith("swap companion 'Tom'")
    after = applied(root, edit)
    assert [p[K("CustomName")] for p in _psd(after)[K("Pets")][:3]] == ["Rex", "", "Tom"]
    assert _team(after) == [2, -1, 0]


def test_into_a_locked_slot_it_asks_and_unlocks_it():
    root = _save()
    edit = companions.move(root, 3, 10)
    assert "locked" in edit.ask
    after = applied(root, edit)
    assert _psd(after)[K("UnlockedPetSlots")][10] is True
    assert not companions.slots_of(after)[10].locked


def test_moving_an_empty_slot_or_onto_itself_is_refused():
    with pytest.raises(EditError, match="empty"):
        companions.move(_save(), 1, 5)
    with pytest.raises(EditError, match="already"):
        companions.move(_save(), 0, 0)
    with pytest.raises(EditError, match="no such"):
        companions.move(_save(), 0, 30)


def test_release_asks_and_leaves_the_slot_empty_and_unlocked():
    root = _save()
    edit = companions.release(root, 2)
    assert "Release 'Rex'" in edit.ask and "Undo" in edit.ask
    after = applied(root, edit)
    s = companions.slots_of(after)[2]
    assert not s.filled and not s.locked
    assert _team(after) == [0, -1, -1]
    # as the game's release writes them: three ^DEFAULT_PET looks
    assert _psd(after)[K("PetAccessoryCustomisation")][2] == \
        json.loads(api.dumps_named(companions.EMPTY_ACCESSORIES))
    assert _psd(after)[K("Pets")][2] == {K("CreatureID"): "^", K("CustomName"): "",
                                         K("BirthTime"): 0, K("HasBeenSummoned"): True,
                                         K("EggModified"): False}
    assert _psd(after)[K("Eggs")] == _psd(root)[K("Eggs")]


def test_a_companion_is_released_with_every_slot_full():
    """It used to need another empty slot's shape; the game's own released record needs none."""
    root = _save(pets=[pet("CAT", f"Pet{i}") for i in range(30)], team=(4, 7, -1))
    after = applied(root, companions.release(root, 4))
    slots = companions.slots_of(after)
    assert not slots[4].filled and sum(s.filled for s in slots) == 29
    assert _team(after) == [-1, 7, -1]
    assert _psd(after)[K("UnlockedPetSlots")] == _psd(root)[K("UnlockedPetSlots")]


def test_unlock_a_slot_on_its_own():
    root = _save()
    after = applied(root, companions.unlock(root, 7))
    assert not companions.slots_of(after)[7].locked
    with pytest.raises(EditError, match="unlocked already"):
        companions.unlock(root, 3)


def test_an_egg_made_ready_to_hatch_keeps_what_it_is():
    root = _save()
    edit = companions.hatch_ready(root, 0, now=NOW)
    assert edit.what == "make 'Kit' ready to hatch"
    after = applied(root, edit)
    egg = _psd(after)[K("Eggs")][0]
    assert egg[K("BirthTime")] == NOW - companions.INCUBATION and egg[K("EggModified")] is True
    assert companions.eggs_of(after)[0].ready_in(NOW) == 0
    with pytest.raises(EditError, match="already"):
        companions.hatch_ready(after, 0, now=NOW)
    with pytest.raises(EditError, match="empty"):
        companions.hatch_ready(root, 1, now=NOW)


def test_an_older_save_with_18_slots_and_no_team_reads():
    pets = [pet("CAT", "Tom")] + [pet() for _ in range(17)]
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(18)],
        "UnlockedPetSlots": [True] * 18, "Eggs": [pet() for _ in range(18)]}}})
    assert len(companions.slots_of(root)) == 18
    after = applied(root, companions.move(root, 0, 5))
    assert companions.slots_of(after)[5].name == "Tom"
