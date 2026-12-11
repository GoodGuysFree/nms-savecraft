"""Legacy base parts (freighter and planetary bases, unlocked easily): the Wood, Concrete and Metal
structures and the freighter's legacy rooms, which no player can get in 7.16, listed on the
Unlocks page as a kind of their own and learned into the played part's KnownProducts, Learn
all teaching every one; never the rooms the build menu never shows."""
from __future__ import annotations

import json
from pathlib import Path

from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards


def _part(group: str, subgroup: str, reason: str = "retired", **more) -> dict:
    return {"kind": "basepart", "list": "KnownProducts", "learnable": False, "reason": reason,
            "build_menu": True, "item_table": "items.basepart",
            "group": {"id": group, "subgroup": subgroup, "subgroup_name": f"UI_{subgroup}"},
            "groups": [{"id": group, "subgroup": subgroup, "subgroup_name": f"UI_{subgroup}"}],
            **more}


def data_root(root: Path) -> gamedata.GameData:
    learnable = {
        "W_WALL": _part("BASIC_LEGACY", "LEG_WOOD"),
        "C_WALL": _part("BASIC_LEGACY", "LEG_CONC"),
        "M_WALL": _part("BASIC_LEGACY", "LEG_METAL"),
        "CORRIDOR_SPACE": _part("FREIGHT_LEGACY", "FREIGHTERLEGACY", "not-craftable"),
        "S_CONTAINER0": _part("FREIGHT_LEGACY", "FREIGHTERLEGACY", "no-source"),  # never shown
        "BUILDWALL": dict(_part("BASIC_WOOD", "WOOD_WALLS"), learnable=True, reason=None),
    }
    tables = {
        "rules.learnable": learnable,
        "items.basepart": {k: {"game": {"NameLower": f"{k}_L"}, "icon": None}
                           for k in learnable},
        "text.english": {**{f"{k}_L": k.replace("_", " ").title() for k in learnable},
                         "UI_LEG_WOOD": "WOOD", "UI_LEG_CONC": "CONCRETE",
                         "UI_LEG_METAL": "METAL", "UI_FREIGHTERLEGACY": "LEGACY STRUCTURES"},
    }
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "500").mkdir(parents=True)
    (root / "sets" / "500" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "500", "game": {"release": "7.16", "base_versions": [4236]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "500")


def psd(*known):
    return testing.obfuscated({"KnownProducts": [f"^{k}" for k in known]})


def legacy(data, known=()):
    return {r.id: r for r in rewards.learnables(data, psd(*known)) if r.kind == "legacy"}


def test_the_legacy_parts_are_a_kind_of_their_own(tmp_path):
    data = data_root(tmp_path)
    rows = legacy(data, known=("C_WALL",))
    assert set(rows) == {"W_WALL", "C_WALL", "M_WALL", "CORRIDOR_SPACE"}
    assert rows["C_WALL"].unlocked and not rows["W_WALL"].unlocked
    assert (rows["W_WALL"].group, rows["CORRIDOR_SPACE"].group) == ("Wood", "Freighter")
    assert rewards.kind_title("legacy") == "Legacy base parts"
    assert "legacy" in dict((k, kinds) for k, _t, kinds in rewards.GROUPS)["recipes"]


def test_a_part_the_build_menu_never_shows_is_not_listed(tmp_path):
    assert "S_CONTAINER0" not in legacy(data_root(tmp_path))


def test_learning_them_writes_the_played_part_s_known_products_only(tmp_path):
    data = data_root(tmp_path)
    root = testing.obfuscated({"ActiveContext": "Main", "CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"KnownProducts": ["^C_WALL"]}},
                               "ExpeditionContext": {"PlayerStateData": {"KnownProducts": []}}})
    rows = [r for r in legacy(data, known=("C_WALL",)).values() if not r.unlocked]
    edit = rewards.learn(root, rows, data)
    after = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    assert sorted(api.items(after, "BaseContext", "PlayerStateData", "KnownProducts")) == \
        sorted(["^C_WALL", "^W_WALL", "^M_WALL", "^CORRIDOR_SPACE"])
    assert api.items(after, "ExpeditionContext", "PlayerStateData", "KnownProducts") == []


# --- regression tests ---


def _with_twins(data):
    """The game's retired-items table: each planet legacy part brings back its current twin
    (AddNewRecipe), as W_WALL brings BUILDWALL here."""
    data.table("items.retired").update({
        "W_WALL": {"game": {"ID": "W_WALL", "ConvertID": "BUILDWALL", "AddNewRecipe": True,
                            "RemoveOldRecipe": False}}})
    return data


def test_r63_1_a_twin_its_known_legacy_part_teaches_again_is_not_forgotten(tmp_path):
    data = _with_twins(data_root(tmp_path))
    twin = next(r for r in rewards.learnables(data, psd("BUILDWALL", "W_WALL"))
                if r.id == "BUILDWALL")
    assert "legacy part" in rewards.forget_refused(twin, data, known={"BUILDWALL", "W_WALL"})
    assert rewards.forget_refused(twin, data, known={"BUILDWALL"}) == ""


def test_r63_2_the_page_says_the_twins_come_with_the_legacy_parts():
    assert "Timber, Stone or Alloy" in rewards.KIND_NOTES["legacy"]


def test_r63_4_on_an_expedition_they_go_into_the_expedition(tmp_path):
    data = data_root(tmp_path)
    root = testing.obfuscated({"ActiveContext": "Season", "CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"KnownProducts": []}},
                               "ExpeditionContext": {"PlayerStateData": {"KnownProducts": []}}})
    edit = rewards.learn(root, [legacy(data)["W_WALL"]], data)
    after = api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))
    assert api.items(after, "ExpeditionContext", "PlayerStateData", "KnownProducts") == ["^W_WALL"]
    assert api.items(after, "BaseContext", "PlayerStateData", "KnownProducts") == []


def test_r63_4_a_room_the_build_menu_never_shows_is_never_learned(tmp_path):
    import pytest
    from nms_savecraft.edits import EditError
    data = data_root(tmp_path)
    root = testing.obfuscated({"ActiveContext": "Main", "CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"KnownProducts": []}}})
    never = rewards.Reward("legacy", "S_CONTAINER0", "Container", False, None,
                           list="KnownProducts")
    with pytest.raises(EditError):
        rewards.learn(root, [never], data)
