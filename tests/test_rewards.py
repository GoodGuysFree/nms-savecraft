"""Account rewards (read only for now): what the account has unlocked and what a
save has claimed, as the game's reward vendors decide it: a
reward is free to claim when the account's ``Unlocked*`` list has it and the save's
``Redeemed*`` list (``KnownSpecials`` for Quicksilver items) does not."""
from __future__ import annotations

import json
from pathlib import Path

from nms_save_vault.core import testing

from nms_savecraft import gamedata, rewards


def data_root(root: Path) -> gamedata.GameData:
    tables = {
        "rewards.season": {"EXP_SHIP": {"game": {"ID": "EXP_SHIP"}}, "EXP_CAPE": {"game": {"ID": "EXP_CAPE"}}},
        "rewards.twitch": {"TWITCH_001": {"game": {"TwitchId": "TWITCH_001"}, "item": "TW_SHIP"}},
        "rewards.platform": {},
        "rewards.specials": {"BANNER_AF": {"game": {"ID": "BANNER_AF"}}, "HELMET_X": {"game": {"ID": "HELMET_X"}}},
        "rewards.titles": {"T_ONE": {"game": {"ID": "T_ONE"}, "name_id": "UI_T_ONE"}},
        "items.product": {n: {"game": {"Name": f"UI_{n}"}} for n in ("EXP_SHIP", "EXP_CAPE", "TW_SHIP",
                                                                      "BANNER_AF", "HELMET_X")},
        "text.english": {"UI_EXP_SHIP": "Voyager Ship", "UI_EXP_CAPE": "Cape", "UI_TW_SHIP": "Drop Ship",
                         "UI_BANNER_AF": "Banner", "UI_HELMET_X": "Helmet", "UI_T_ONE": "the First"},
    }
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.14", "base_versions": [4234]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "200")


def account(**lists):
    return testing.obfuscated({"UserSettingsData": {k: [f"^{v}" for v in vs] for k, vs in lists.items()}})


def psd(**lists):
    return testing.obfuscated({k: [f"^{v}" for v in vs] for k, vs in lists.items()})


def by_id(found):
    return {(r.kind, r.id): r for r in found}


def test_a_reward_the_account_unlocked_and_the_save_has_not_claimed_is_free_to_claim(tmp_path):
    data = data_root(tmp_path / "d")
    found = by_id(rewards.rewards_of(
        data, account(UnlockedSeasonRewards=["EXP_SHIP", "EXP_CAPE"], UnlockedTwitchRewards=["TWITCH_001"],
                      UnlockedSpecials=["BANNER_AF", "HELMET_X"], UnlockedTitles=["T_ONE"]),
        psd(RedeemedSeasonRewards=["EXP_CAPE"], KnownSpecials=["HELMET_X"])))
    ship = found[("season", "EXP_SHIP")]
    assert (ship.name, ship.claimable, ship.status) == ("Voyager Ship", True, rewards.CLAIMABLE)
    assert found[("season", "EXP_CAPE")].status == rewards.CLAIMED
    assert found[("twitch", "TWITCH_001")].name == "Drop Ship" and found[("twitch", "TWITCH_001")].claimable
    assert found[("specials", "BANNER_AF")].claimable
    assert found[("specials", "HELMET_X")].status == rewards.OWNED
    assert found[("titles", "T_ONE")].name == "the First" and not found[("titles", "T_ONE")].claimable


def test_a_reward_the_account_never_unlocked_is_not_claimable(tmp_path):
    data = data_root(tmp_path / "d")
    found = by_id([r for r in rewards.rewards_of(data, account(), psd())
                   if r.kind != "glyphs"])                # a save's own, not rewards
    assert {r.status for r in found.values()} == {rewards.LOCKED}
    assert not any(r.claimable for r in found.values())


def test_without_a_save_only_the_account_is_shown(tmp_path):
    data = data_root(tmp_path / "d")
    found = by_id(rewards.rewards_of(data, account(UnlockedSeasonRewards=["EXP_SHIP"]), None))
    assert found[("season", "EXP_SHIP")].status == rewards.UNLOCKED
    assert not found[("season", "EXP_SHIP")].claimable


def test_the_counts_say_what_a_save_can_claim():
    found = [rewards.Reward("season", "A", "A", unlocked=True, claimed=False),
             rewards.Reward("season", "B", "B", unlocked=True, claimed=True),
             rewards.Reward("titles", "T", "T", unlocked=True, claimed=None),
             rewards.Reward("twitch", "W", "W", unlocked=False, claimed=False)]
    assert rewards.summary(found) == "1 reward to claim in the game, 3 unlocked for the account"


def test_a_reward_the_save_lists_but_the_account_never_unlocked_says_not_unlocked(tmp_path):
    """The game adds a Twitch drop's id to the save's RedeemedTwitchRewards itself when the
    save owns the same item from elsewhere, though the account never unlocked the drop: such a
    row read "Claimed in this save", as if unlocked. Expedition and platform rewards in the
    save's list, and Quicksilver items it owns, without the account's unlock, too."""
    data = data_root(tmp_path / "d")
    found = by_id(rewards.rewards_of(
        data, account(UnlockedSeasonRewards=["EXP_SHIP"]),
        psd(RedeemedTwitchRewards=["TWITCH_001"], RedeemedSeasonRewards=["EXP_SHIP", "EXP_CAPE"],
            KnownSpecials=["HELMET_X"])))
    drop = found[("twitch", "TWITCH_001")]
    assert drop.status == "Not unlocked; listed as claimed in this save" \
        == rewards.CLAIMED_NOT_UNLOCKED
    assert not drop.claimable
    assert found[("season", "EXP_CAPE")].status == rewards.CLAIMED_NOT_UNLOCKED
    assert found[("season", "EXP_SHIP")].status == rewards.CLAIMED       # unlocked: as before
    assert found[("specials", "HELMET_X")].status == "Not unlocked; owned in this save" \
        == rewards.OWNED_NOT_UNLOCKED
    platform = rewards.Reward("platform", "P", "P", unlocked=False, claimed=True)
    assert platform.status == rewards.CLAIMED_NOT_UNLOCKED
