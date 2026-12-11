"""A save's title: the title the player chose is the ``BannerTitleId`` of the PlayerStateData of the part
of the save the game plays, a title-table id written "^T_..."; the game checks no unlock on
load, so any title of the table may be used."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import titles
from nms_savecraft.edits import EditError

from .test_rewards import data_root


def save(base=None, expedition=None, active="Main"):
    root = {"ActiveContext": active, "CommonStateData": {"SaveName": "S"},
            "BaseContext": {"PlayerStateData": {"Units": 1, **(base or {})}}}
    if expedition is not None:
        root["ExpeditionContext"] = {"PlayerStateData": {"Units": 2, **expedition}}
    return testing.obfuscated(root)


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def kept(root, outer):
    return api.get(root, outer, "PlayerStateData", "BannerTitleId")


def test_the_title_in_use_is_the_one_of_the_part_the_game_plays():
    both = dict(base={"BannerTitleId": "^T_ONE"}, expedition={"BannerTitleId": "^T_TWO"})
    assert titles.title_of(save(**both)) == "T_ONE"
    assert titles.title_of(save(**both, active="Season")) == "T_TWO"
    assert titles.title_of(save()) is None                          # none chosen yet


def test_a_title_is_written_into_the_part_the_game_plays_only(tmp_path):
    data = data_root(tmp_path)
    root = save(base={"BannerTitleId": "^T_DEFAULT"}, expedition={"BannerTitleId": "^T_TWO"},
                active="Season")
    edit = titles.use_title(root, data, "T_ONE")
    after = applied(root, edit)
    assert kept(after, "ExpeditionContext") == "^T_ONE"
    assert kept(after, "BaseContext") == "^T_DEFAULT"
    assert edit.what == "use the title 'the First'"


def test_a_save_with_no_title_yet_gets_one(tmp_path):
    edit = titles.use_title(save(), data_root(tmp_path), "T_ONE")
    assert kept(applied(save(), edit), "BaseContext") == "^T_ONE"


def test_the_change_never_keeps_the_player_s_name(tmp_path):
    """A title's words hold %NAME%: the change's words keep them without the name (the
    player's name is shown, never kept)."""
    edit = titles.use_title(save(), data_root(tmp_path), "T_ONE", plain="%NAME% the First")
    assert edit.what == "use the title '%NAME% the First'"


def test_only_a_title_of_the_game_s_table_is_written(tmp_path):
    with pytest.raises(EditError, match="not a title"):
        titles.use_title(save(), data_root(tmp_path), "T_NOT_A_TITLE")


def test_the_title_in_use_already_is_no_change(tmp_path):
    with pytest.raises(EditError, match="already"):
        titles.use_title(save(base={"BannerTitleId": "^T_ONE"}), data_root(tmp_path), "T_ONE")


# --- a title's items ---


def item_data(tmp_path):
    """The test titles, T_FISH giving a hat and a float, T_BOX a truck body and an emote that
    is also an expedition reward, refused while expedition 45 is played."""
    data = data_root(tmp_path)
    titles_ = data.table("rewards.titles")
    titles_["T_FISH"] = {"game": {"ID": "T_FISH", "TitleUnlocksSpecials": ["HAT", "BOB"]},
                         "name_id": "UI_T_FISH"}
    titles_["T_BOX"] = {"game": {"ID": "T_BOX", "TitleUnlocksSpecials": ["BODY", "EMOTE"],
                                 "BlockedInSeasons": [45]}, "name_id": "UI_T_BOX"}
    data.table("rewards.season")["EMOTE"] = {"game": {"ID": "EMOTE"}}
    # season 45 is expedition 21, Remnant, as the game numbers and names it
    data.table("rewards.season")["BANNER21"] = {"game": {"ID": "BANNER21"}, "expeditions": [
        {"expedition": 21, "name_id": "UI_S21", "season_number": 45}]}
    data.table("text.english").update({"UI_T_FISH": "Angler", "UI_T_BOX": "Recycler",
                                       "UI_S21": "Remnant"})
    return data


def known(root, outer, name="KnownSpecials"):
    return api.items(root, outer, "PlayerStateData", name)


def test_a_title_s_items_go_into_the_part_the_game_plays(tmp_path):
    data = item_data(tmp_path)
    root = save(base={"KnownSpecials": ["^HAT"]}, expedition={"KnownSpecials": []},
                active="Main")
    edit, given = titles.give_items(root, data, ["T_FISH"])
    after = applied(root, edit)
    assert known(after, "BaseContext") == ["^HAT", "^BOB"] and given == ["BOB"]  # HAT known
    assert known(after, "ExpeditionContext") == []
    assert edit.what == "give the items of the title 'Angler' (1)"


def test_an_item_that_is_an_expedition_reward_is_marked_claimed_too(tmp_path):
    data = item_data(tmp_path)
    root = save(base={"KnownSpecials": [], "RedeemedSeasonRewards": []})   # as the game writes
    edit, given = titles.give_items(root, data, ["T_BOX"])
    after = applied(root, edit)
    assert known(after, "BaseContext") == ["^BODY", "^EMOTE"] and given == ["BODY", "EMOTE"]
    assert known(after, "BaseContext", "RedeemedSeasonRewards") == ["^EMOTE"]


def test_a_title_the_played_expedition_blocks_is_refused(tmp_path):
    data = item_data(tmp_path)
    root_45 =testing.obfuscated({"ActiveContext": "Season",
                                  "CommonStateData": {"SaveName": "S", "SeasonData": {"SeasonId": 45}},
                                  "BaseContext": {"PlayerStateData": {}},
                                  "ExpeditionContext": {"PlayerStateData": {}}})
    assert "expedition 21 (Remnant)" in titles.blocked(root_45, data, "T_BOX")
    assert titles.blocked(root_45, data, "T_FISH") == ""
    with pytest.raises(EditError, match="Remnant"):
        titles.give_items(root_45, data, ["T_BOX"])
    main_45 = testing.obfuscated({"ActiveContext": "Main",
                                  "CommonStateData": {"SaveName": "S", "SeasonData": {"SeasonId": 45}},
                                  "BaseContext": {"PlayerStateData": {}}})
    assert titles.blocked(main_45, data, "T_BOX") == ""          # the main game: no block


def test_items_the_save_knows_all_are_no_change(tmp_path):
    data = item_data(tmp_path)
    with pytest.raises(EditError, match="has the items"):
        titles.give_items(save(base={"KnownSpecials": ["^HAT", "^BOB"]}), data, ["T_FISH"])
    assert titles.missing_items(save(base={"KnownSpecials": ["^HAT"]}), data, "T_FISH") == ["BOB"]
    assert titles.missing_items(save(), data, "T_ONE") == []      # a title with no items


# --- unlocked items, repairs and saves lacking the lists ---


def test_an_item_the_account_unlocked_is_not_missing_but_the_emote_is(tmp_path):
    data = item_data(tmp_path)
    root = save(base={"KnownSpecials": []})
    assert titles.missing_items(root, data, "T_FISH", {"HAT", "BOB"}) == []
    assert titles.missing_items(root, data, "T_FISH", {"HAT"}) == ["BOB"]
    # an expedition reward is the save's alone: the account's list does not stand for it
    assert titles.missing_items(root, data, "T_BOX", {"BODY", "EMOTE"}) == ["EMOTE"]


def test_a_repair_is_not_blocked_by_the_expedition(tmp_path):
    data = item_data(tmp_path)
    root_45 = testing.obfuscated({"ActiveContext": "Season",
                                  "CommonStateData": {"SaveName": "S", "SeasonData": {"SeasonId": 45}},
                                  "BaseContext": {"PlayerStateData": {}},
                                  "ExpeditionContext": {"PlayerStateData": {
                                      "KnownSpecials": [], "RedeemedSeasonRewards": []}}})
    edit, given = titles.give_items(root_45, data, ["T_BOX"], blocks=False, only={"BODY"})
    after = applied(root_45, edit)
    assert known(after, "ExpeditionContext") == ["^BODY"] and given == ["BODY"]


def test_a_save_lacking_both_lists_is_refused_not_broken(tmp_path):
    data = item_data(tmp_path)
    with pytest.raises(EditError, match="not as the game writes"):
        titles.give_items(save(), data, ["T_BOX"])
    edit, _given = titles.give_items(save(), data, ["T_FISH"])     # one list to add: fine
    assert known(applied(save(), edit), "BaseContext") == ["^HAT", "^BOB"]


def test_on_an_expedition_the_items_go_into_the_expedition(tmp_path):
    data = item_data(tmp_path)
    root = save(base={"KnownSpecials": []}, expedition={"KnownSpecials": ["^HAT"]},
                active="Season")
    edit, given = titles.give_items(root, data, ["T_FISH"])
    after = applied(root, edit)
    assert known(after, "ExpeditionContext") == ["^HAT", "^BOB"] and given == ["BOB"]
    assert known(after, "BaseContext") == []
