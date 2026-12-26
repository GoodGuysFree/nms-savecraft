"""A whole save's clip (saveclip): copied from the part of one save the game plays, pasted into
that part of other saves; its first part is the title. Made-up saves and game data, no Tk."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api

from nms_savecraft import clipboard, gamedata, saveclip, titles
from nms_savecraft.edits import EditError

from .test_rewards import data_root
from .test_titles import applied, kept, save


def test_a_clip_holds_the_title_of_the_part_the_game_plays(tmp_path):
    data = data_root(tmp_path)
    root = save(base={"BannerTitleId": "^T_DEFAULT"}, expedition={"BannerTitleId": "^T_ONE"},
                active="Season")
    clip = saveclip.copy_save(root, data, "Trip  [S3]", 4234)
    assert clip.kind == saveclip.KIND
    assert clip.payload == {"title": {"BannerTitleId": "^T_ONE"}}
    assert clip.label == "the title 'the First'"
    assert clip.source == "Trip  [S3] (expedition)"
    assert clipboard.describe(clip) == ("something for whole saves: the title 'the First', "
                                        "from Trip  [S3] (expedition)")


def test_a_save_with_no_title_has_nothing_to_copy(tmp_path):
    with pytest.raises(EditError, match="nothing to copy"):
        saveclip.copy_save(save(), data_root(tmp_path), "S", 4234)


def test_a_paste_writes_the_part_the_target_plays_only(tmp_path):
    data = data_root(tmp_path)
    clip = saveclip.copy_save(save(base={"BannerTitleId": "^T_ONE"}), data, "Main", 4234)
    target = save(base={"BannerTitleId": "^T_DEFAULT"}, expedition={"BannerTitleId": "^T_X"},
                  active="Season")
    edit = saveclip.paste(clip, target, data, 4236)
    after = applied(target, edit)
    assert kept(after, "ExpeditionContext") == "^T_ONE"
    assert kept(after, "BaseContext") == "^T_DEFAULT"
    assert edit.what == "paste the title 'the First', from Main"
    assert edit.ask == ""
    assert len(edit.changes) == 1           # the title's field, nothing else
    assert api.get(after, "ExpeditionContext", "PlayerStateData", "Units") == 2


def test_a_save_with_no_title_yet_gets_one(tmp_path):
    data = data_root(tmp_path)
    clip = saveclip.copy_save(save(base={"BannerTitleId": "^T_ONE"}), data, "Main", 4234)
    target = save()
    assert kept(applied(target, saveclip.paste(clip, target, data, 4236)), "BaseContext") == "^T_ONE"


def test_a_save_that_has_it_already_is_no_change(tmp_path):
    data = data_root(tmp_path)
    clip = saveclip.copy_save(save(base={"BannerTitleId": "^T_ONE"}), data, "Main", 4234)
    with pytest.raises(EditError, match="already"):
        saveclip.paste(clip, save(base={"BannerTitleId": "^T_ONE"}), data, 4236)


def test_a_title_the_game_data_does_not_know_is_never_written(tmp_path):
    data = data_root(tmp_path)
    clip = saveclip.copy_save(save(base={"BannerTitleId": "^T_GONE"}), data, "Main", 4234)
    assert clip.label == "the title 'T_GONE'"
    with pytest.raises(EditError, match="not one the game knows"):
        saveclip.paste(clip, save(), data, 4236)


def test_another_kind_of_clip_is_refused(tmp_path):
    clip = clipboard.Clip("items", (), "x", "y", base_version=4234)
    with pytest.raises(EditError, match="cannot be pasted"):
        saveclip.paste(clip, save(), data_root(tmp_path), 4236)


def test_the_parts_are_named_in_one_place():
    """Every field a clip copies is one of PARTS's: the title, then the banner's three."""
    assert [(p.key, p.fields) for p in saveclip.PARTS] == [
        ("title", (titles.FIELD,)),
        ("banner", ("BannerIcon", "BannerMainColour", "BannerBackgroundColour"))]
    assert saveclip.WHAT == "title and banner"


# --- the banner ---

UNLOCKS = {"BANNER_AF": {"unlocks": [{"kind": "banner", "index": 40, "banner": ""},
                                     {"kind": "banner", "index": 78, "banner": "BAN_AF"}]},
           "HAT": {"unlocks": [{"kind": "appearance"}]}}


def banner_data(tmp_path):
    """data_root's tables and rules.unlocks: icons 40 and 78 of the gate BANNER_AF."""
    data_root(tmp_path)
    shard = "tables/rules.unlocks/0.json"
    (tmp_path / shard).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / shard).write_text(json.dumps({"format": 1, "table": "rules.unlocks",
                                              "records": UNLOCKS}), encoding="utf-8")
    set_json = tmp_path / "sets" / "200" / "set.json"
    held = json.loads(set_json.read_text(encoding="utf-8"))
    held["tables"]["rules.unlocks"] = {"shards": [shard]}
    set_json.write_text(json.dumps(held), encoding="utf-8")
    return gamedata.GameData(tmp_path, "200")


def banner(icon=40, main=3, back=7, **more):
    return {"BannerTitleId": "^T_ONE", "BannerIcon": icon, "BannerMainColour": main,
            "BannerBackgroundColour": back, **more}


def test_the_banner_s_three_fields_are_copied_and_pasted_with_the_title(tmp_path):
    data = banner_data(tmp_path)
    clip = saveclip.copy_save(save(base=banner()), data, "Main", 4236)
    assert clip.payload["banner"] == {"BannerIcon": 40, "BannerMainColour": 3,
                                      "BannerBackgroundColour": 7}
    assert clip.label == "the title 'the First' and the banner (icon 40, colours 3 and 7)"
    target = save(base={"BannerTitleId": "^T_X", "BannerIcon": 2, "BannerMainColour": 0,
                        "BannerBackgroundColour": 7}, expedition=banner(icon=5), active="Main")
    edit = saveclip.paste(clip, target, data, 4236)
    after = applied(target, edit)
    psd = api.get(after, "BaseContext", "PlayerStateData")
    assert [api.get(psd, f) for f in ("BannerTitleId", "BannerIcon", "BannerMainColour",
                                      "BannerBackgroundColour")] == ["^T_ONE", 40, 3, 7]
    assert len(edit.changes) == 3                   # the background was the same already
    assert api.get(after, "ExpeditionContext", "PlayerStateData", "BannerIcon") == 5


@pytest.mark.parametrize("values, words", [
    (banner(icon=79), "icon (79)"), (banner(icon=-1), "icon (-1)"),
    (banner(main=20), "icon colour (20)"), (banner(back=255), "background colour (255)"),
    (banner(icon=True), "icon (True)")])
def test_a_banner_out_of_the_game_s_range_is_never_copied_or_written(tmp_path, values, words):
    data = banner_data(tmp_path)
    # with a title, the title is copied alone (review 2 C4); with nothing else, refused
    kept = saveclip.copy_save(save(base=values), data, "Main", 4236)
    assert "banner" not in kept.payload and "title" in kept.payload
    alone = {k: v for k, v in values.items() if k != "BannerTitleId"}
    with pytest.raises(EditError, match=words.replace("(", r"\(").replace(")", r"\)")):
        saveclip.copy_save(save(base=alone), data, "Main", 4236)
    good = saveclip.copy_save(save(base=banner()), data, "Main", 4236)
    bad = clipboard.Clip(saveclip.KIND, {**good.payload, "banner": {
        k: v for k, v in values.items() if k != "BannerTitleId"}}, "x", "y", base_version=4236)
    with pytest.raises(EditError, match="Not pasted"):
        saveclip.paste(bad, save(), data, 4236)


def test_without_the_icons_in_the_game_data_no_banner_is_copied(tmp_path):
    data = data_root(tmp_path)
    clip = saveclip.copy_save(save(base=banner()), data, "Main", 4236)
    assert "banner" not in clip.payload and "title" in clip.payload     # the title alone
    with pytest.raises(EditError, match="does not say which banner icons"):
        saveclip.copy_save(save(base={k: v for k, v in banner().items()
                                      if k != "BannerTitleId"}), data, "Main", 4236)


@pytest.mark.parametrize("source, target", [(4233, 4236), (4236, 4233), (4236, None)])
def test_a_banner_from_or_into_a_save_of_7_13_or_older_is_not_pasted(tmp_path, source, target):
    data = banner_data(tmp_path)
    clip = saveclip.copy_save(save(base=banner()), data, "Main", source)
    with pytest.raises(EditError, match="7.13 or older"):
        saveclip.paste(clip, save(), data, target)


def test_a_gated_icon_is_locked_where_neither_the_save_nor_its_account_holds_its_gate(tmp_path):
    data = banner_data(tmp_path)
    clip = saveclip.copy_save(save(base=banner()), data, "Main", 4236)
    assert saveclip.icon_locked(clip, save(), data, set()) is True
    assert saveclip.icon_locked(clip, save(), data, {"BANNER_AF"}) is False
    assert saveclip.icon_locked(clip, save(base={"KnownSpecials": ["^BANNER_AF"]}), data,
                                None) is False
    assert saveclip.icon_locked(clip, save(), data, None) is None       # account not read
    free = saveclip.copy_save(save(base=banner(icon=2)), data, "Main", 4236)
    assert saveclip.icon_locked(free, save(), data, set()) is False


def test_a_banner_left_behind_is_said(tmp_path):
    """Review 3 F9: the copy says the banner stayed behind, and why."""
    clip = saveclip.copy_save(save(base=banner(icon=79)), banner_data(tmp_path), "Main", 4236)
    assert clip.note.startswith("Its banner stays behind: ") and "icon (79)" in clip.note
