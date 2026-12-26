"""What fills a save, and what can go (the Optimize page's engine): the size split adds up to the
whole, duplicate base parts, the claimed stations and the guard on removing an ended
expedition part. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import optimize
from nms_savecraft.edits import EditError

from .test_construction import base, plain_root

NOW = 1_800_000_000


def part(ident="^T_WALL", pos=(1.0, 2.0, 3.0), up=(0.0, 1.0, 0.0), at=(0.0, 0.0, 1.0), ts=1):
    return {"ObjectID": ident, "Position": list(pos), "Up": list(up), "At": list(at),
            "Timestamp": 1_790_000_000 + ts}


def a_base(kind, name, objects):
    return {"BaseType": {"PersistentBaseTypes": kind}, "Name": name, "Objects": objects}


def season(converted=True, ends=NOW - 100, redeemed="Redeemed", values=(1.0, 0.0),
           collected=(1,), active="Main"):
    """CommonStateData's expedition definition and progress: one stage of two milestones,
    each asking for 1."""
    return {"SeasonData": {"SeasonId": 46, "HasBeenConverted": converted, "EndTimeUTC": ends,
                           "Stages": [{"Milestones": [{"Amount": 1.0}, {"Amount": 1.0}]}]},
            "SeasonState": {"EndRewardsRedemptionState": {"SeasonEndRewardsRedemptionState":
                                                          redeemed},
                            "MilestoneValues": list(values), "RewardCollected": list(collected)}}


def made(*bases, expedition=(), common=None, active="Main", extra=None) -> dict:
    root = plain_root(*bases, expedition=expedition)
    root["ActiveContext"] = active
    root.setdefault("CommonStateData", {}).update(common or {})
    for key, value in (extra or {}).items():
        root["BaseContext"]["PlayerStateData"][key] = value
    return api.parse_text(api.dumps(testing.obfuscated(root)))


def test_the_blocks_add_up_to_the_whole_save():
    root = made(base("HomePlanetBase", 30, name="Home"), base("ExternalPlanetBase", 12),
                expedition=(base("ExternalPlanetBase", 50), base("HomePlanetBase", 3)),
                extra={"MissionProgress": [{"Mission": "^A", "Participants": [1] * 40}],
                       "Stats": [{"Address": 1, "Stats": [2] * 30}],
                       "TerrainEditData": {"Edits": [0] * 100}})
    total, blocks = optimize.sizes(root)
    assert total == optimize.size_of(root)
    assert sum(b.size for b in blocks) == total
    keys = [b.key for b in blocks]
    for key in ("main.own_bases", "main.others_bases", "main.missions", "main.stats",
                "main.terrain", "main.rest", "expedition.others_bases", "expedition.own_bases",
                "expedition.rest", "rest.all"):
        assert key in keys, key
    # the groups in bar order: the main game, then the expedition, then everything else
    groups = list(optimize.group_sizes(blocks))
    assert groups[0] == optimize.MAIN and groups[1] == optimize.EXPEDITION
    assert groups[-1] == optimize.REST
    own = next(b for b in blocks if b.key == "main.own_bases")
    home = api.items(api.get(root, "BaseContext", "PlayerStateData"), "PersistentPlayerBases")[0]
    assert own.size == optimize.size_of(home)


def test_a_save_without_an_expedition_has_no_expedition_blocks():
    total, blocks = optimize.sizes(made(base("HomePlanetBase", 3)))
    assert sum(b.size for b in blocks) == total
    assert not [b for b in blocks if b.group == optimize.EXPEDITION]
    assert optimize.expedition(made(base("HomePlanetBase", 3)), NOW) is None


def test_sizes_are_said_in_mb():
    assert optimize.mb(19_015_499) == "19.0 MB"
    assert optimize.mb(70_000) == "0.07 MB"
    assert optimize.mb(2_000) == "under 0.01 MB"


def test_claimed_stations_are_listed_with_their_parts_most_first():
    root = made(base("HomePlanetBase", 10), base("PlayerSpaceStationBase", 120, name="Small"),
                base("PlayerSpaceStationBase", 260, name="Big"),
                base("ExternalSpaceStationBase", 300, name="Someone's"))
    assert optimize.stations(root, "base") == [optimize.Station("Big", 260),
                                               optimize.Station("Small", 120)]
    assert optimize.loaded(root) == "base"


def test_duplicate_parts_are_the_later_copies_in_the_same_place_and_turn():
    objects = [part(), part(ts=2), part(ts=3),                  # two later copies
               part(at=(1.0, 0.0, 0.0)),                        # turned another way: kept
               part(pos=(5.0, 2.0, 3.0)),                       # elsewhere: kept
               part("^STACONNECT"), part("^STACONNECT"),        # the game's snap points
               part("^T_DOOR"), part("^T_DOOR")]                # one more copy
    corvette = a_base("PlayerShipBase", "Corvette", [part(), part()])
    root = made(a_base("HomePlanetBase", "Home", objects), corvette)
    found = optimize.duplicates(root, "base")
    assert [(d.name, d.objects) for d in found] == [("Home", (1, 2, 8))]
    edit = optimize.remove_duplicates(root, "base")
    assert "remove 3 duplicate base parts" in edit.what
    after = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    left = api.items(api.items(api.get(after, "BaseContext", "PlayerStateData"),
                               "PersistentPlayerBases")[0], "Objects")
    assert len(left) == len(objects) - 3
    assert optimize.duplicates(after, "base") == []
    with pytest.raises(EditError):
        optimize.remove_duplicates(after, "base")


def test_an_ended_expedition_with_its_rewards_collected_can_be_removed():
    exp = (a_base("HomePlanetBase", "Exp base", [part()]),)
    root = made(base("HomePlanetBase", 3), expedition=exp, common=season())
    e = optimize.expedition(root, NOW)
    assert e is not None and e.removable and e.season == 46
    assert e.assets.get("base") == 1
    edit = optimize.remove_expedition(root, NOW)
    after = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    assert api.get(after, "ExpeditionContext") is None
    # the expedition's definition and progress stay
    assert api.get(after, "CommonStateData", "SeasonData", "SeasonId") == 46
    assert api.get(after, "BaseContext", "PlayerStateData") is not None


@pytest.mark.parametrize("change, said", [
    ({"active": "Season"}, "loads this expedition"),
    ({"common": season(converted=False, ends=NOW + 3600)}, "has not ended"),
    ({"common": season(redeemed="Available")}, "end rewards are still waiting"),
    ({"common": season(redeemed=None)}, "cannot tell"),
    ({"common": {}}, "cannot tell"),
])
def test_an_expedition_part_is_kept_while_the_guard_says_so(change, said):
    kw = {"common": season(), "active": "Main", **change}
    root = made(base("HomePlanetBase", 3), expedition=(base("HomePlanetBase", 1),), **kw)
    e = optimize.expedition(root, NOW)
    assert e is not None and not e.removable and said in e.why
    with pytest.raises(EditError, match=said.split()[0]):
        optimize.remove_expedition(root, NOW)


def test_an_ended_but_not_converted_expedition_counts_once_its_end_has_passed():
    root = made(base("HomePlanetBase", 3), expedition=(base("HomePlanetBase", 1),),
                common=season(converted=False, ends=NOW - 1))
    assert optimize.expedition(root, NOW).removable


def test_completed_milestones_never_claimed_are_counted():
    root = made(base("HomePlanetBase", 3), expedition=(base("HomePlanetBase", 1),),
                common=season(values=(1.0, 1.0), collected=(1,)))
    assert optimize.expedition(root, NOW).unclaimed == 1


def test_workshop_counts_drafts_and_unused_designs():
    draft = a_base("ShipBaseScratch", "", [part()])
    root = made(base("HomePlanetBase", 3), draft)
    assert optimize.workshop(root, "base") == (1, 0)
