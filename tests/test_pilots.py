"""A squadron pilot's traits and class. The port of the game's hashes, checked against known
test vectors; the edit that writes TraitsSeed and PilotRank; the search
for a seed whose traits fit what the player picked. Made-up saves."""
from __future__ import annotations

import random

import pytest
from nms_save_vault.core import testing

from nms_savecraft import pilots
from nms_savecraft.edits import EditError

from .test_corvettes import K, applied

# the game's skill numbers (UI_SQUADRON_FACT_PILOT<n>) and grades (UI_SQUADRON_FACT_GRADE<g>)
INTELLIGENCE, REACTION, MARKSMANSHIP, LEADERSHIP, ANTICIPATION, ATMOSPHERIC = 1, 2, 3, 5, 6, 7
OUTSTANDING, EXCELLENT, GOOD, ABOVE, AVERAGE, BELOW, POOR, ABYSMAL = 2, 3, 4, 5, 6, 7, 8, 9


@pytest.mark.parametrize("seed, rank, skills, quality, quirk, kills", [
    (0x1, 0, ((ATMOSPHERIC, AVERAGE), (INTELLIGENCE, BELOW)), POOR, POOR, 3),
    (0x1, 3, ((ATMOSPHERIC, OUTSTANDING), (INTELLIGENCE, EXCELLENT)), GOOD, POOR, 178),
    (0x123456789ABCDEF0, 0, ((LEADERSHIP, BELOW), (MARKSMANSHIP, AVERAGE)), ABYSMAL, BELOW, 2),
    (0x123456789ABCDEF0, 2, ((LEADERSHIP, GOOD), (MARKSMANSHIP, EXCELLENT)), ABOVE, BELOW, 51),
    (0xDEADBEEFCAFEF00D, 1, ((ANTICIPATION, ABOVE), (REACTION, ABOVE)), AVERAGE, ABOVE, 18),
])
def test_the_port_gives_the_known_test_vectors(seed, rank, skills, quality, quirk, kills):
    t = pilots.traits(rank, seed)
    assert t.skills == skills and t.quality[1] == quality and t.quirk[1] == quirk
    assert t.kills == kills


def test_a_class_changes_grades_and_kills_never_the_names():
    low, high = pilots.traits(0, 0x1), pilots.traits(3, 0x1)
    assert [s for s, _g in low.skills] == [s for s, _g in high.skills]
    assert (low.quality[0], low.quirk[0], low.note) == (high.quality[0], high.quirk[0],
                                                       high.note)


def test_recruit_seed_and_class():
    assert pilots.recruit_seed(0x1111, 0x2222) == 0xFF17E8B3FEB84BD9
    assert [pilots.recruit_rank(s) for s in (0x1, 0x123456789ABCDEF0, 0xDEADBEEFCAFEF00D)] \
        == [1, 3, 1]


def test_a_class_past_s_is_never_used():
    with pytest.raises(ValueError):
        pilots.traits(4, 0x1)


def _squadron():
    filled = {"NPCResource": {"Filename": "MODELS/COMMON/PLAYER/PLAYERCHARACTER/NPCVYKEEN.SCENE.MBIN",
                              "Seed": [True, "0x77"]},
              "ShipResource": {"Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
                               "Seed": [True, "0x88"]},
              "TraitsSeed": "0xCDB52EA4F8AB4899", "PilotRank": 1}
    empty = {"NPCResource": {"Filename": "", "Seed": [False, "0x0"]},
             "ShipResource": {"Filename": "", "Seed": [False, "0x0"]},
             "TraitsSeed": "0x0", "PilotRank": 0}
    zero = dict(filled, TraitsSeed="0x0")
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "SquadronPilots": [filled, empty, zero, empty],
        "SquadronUnlockedPilotSlots": [True, False, True, False]}}})


def _pilot(root, bay):
    return root[K("BaseContext")][K("PlayerStateData")][K("SquadronPilots")][bay]


def test_the_pilots_of_a_save():
    found = pilots.pilots_of(_squadron())
    assert [(p.bay, p.unlocked, p.rank) for p in found] == [(0, True, 1), (2, True, 1)]
    assert found[0].seed == 0xCDB52EA4F8AB4899
    assert found[1].seed == 0x77                # TraitsSeed 0: the game reads the NPC's seed


def test_new_traits_and_class_are_written_and_nothing_else():
    root = _squadron()
    edit = pilots.set_traits(root, 0, 0x1, 3, name="Vex")
    assert edit.what == "give 'Vex' new traits, class S"
    after = applied(root, edit)
    p = _pilot(after, 0)
    assert p[K("TraitsSeed")] == "0x1" and p[K("PilotRank")] == 3
    assert p[K("NPCResource")] == _pilot(root, 0)[K("NPCResource")]
    assert pilots.set_traits(root, 0, 0xCDB52EA4F8AB4899, 2).what == \
        "make the pilot in bay 1 class A"


def test_what_cannot_be_written_is_refused():
    root = _squadron()
    with pytest.raises(EditError, match="no pilot"):
        pilots.set_traits(root, 1, 0x1, 0)
    with pytest.raises(EditError, match="C, B, A or S"):
        pilots.set_traits(root, 0, 0x1, 4)
    with pytest.raises(EditError, match="not 0"):
        pilots.set_traits(root, 0, 0, 0)
    with pytest.raises(EditError, match="already"):
        pilots.set_traits(root, 0, 0xCDB52EA4F8AB4899, 1)


def test_a_search_finds_a_seed_with_the_traits_picked():
    wanted = pilots.Wanted(skills=frozenset({INTELLIGENCE, MARKSMANSHIP}), quality=3,
                           best_grades=False)
    seed = pilots.search(wanted, 2, rng=random.Random(7))
    t = pilots.traits(2, seed)
    assert {s for s, _g in t.skills} == {INTELLIGENCE, MARKSMANSHIP} and t.quality[0] == 3


def test_the_best_grades_of_those_found():
    wanted = pilots.Wanted(skills=frozenset({REACTION}), best_grades=True)
    seed = pilots.search(wanted, 3, tries=5000, rng=random.Random(3))
    best = pilots.score(pilots.traits(3, seed))
    rng = random.Random(3)
    others = [pilots.traits(3, rng.getrandbits(64) or 1) for _ in range(5000)]
    assert best <= min(pilots.score(t) for t in others if pilots.fits(t, wanted))


def test_a_search_stops_when_asked():
    assert pilots.search(pilots.Wanted(quality=1, quirk=1, note=1, best_grades=False), 0,
                         stop=lambda: True) is None
