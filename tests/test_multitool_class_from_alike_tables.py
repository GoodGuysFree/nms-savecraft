"""A multi-tool's class from alike tables, each a test that failed before its fix: a
multi-tool whose stats fit several types (the real 7.14 data has types with the same tables)
takes a class when those types' tables for that class are alike. Made-up saves and game
data only; no Tk."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, upgrades
from nms_savecraft.edits import EditError

from .test_upgrades import TOOL, asset, inventory, rolled, stats

# The real 26540391 WeaponBaseStatsData rows (rules.inventory), per class the same for these:
# Atlas = AtlasBlue = AtlasYellow in every class; Pristine = Royal in every class; Robot = Staff
# in C, B and A (not S).
_ATLAS = {cls: stats(("WEAPON_DAMAGE", 10.0, 20.0), ("WEAPON_MINING", 35.0, 50.0),
                     ("WEAPON_SCAN", 40.0, 50.0)) for cls in upgrades.CLASSES}
_STAFF = {cls: stats(("WEAPON_DAMAGE", 25.0 + n, 50.0 + n), ("WEAPON_MINING", 10.0, 15.0),
                     ("WEAPON_SCAN", 40.0, 50.0)) for n, cls in enumerate(upgrades.CLASSES)}
_ROBOT = {**_STAFF, "S": stats(("WEAPON_DAMAGE", 32.0, 50.0), ("WEAPON_MINING", 10.0, 15.0),
                              ("WEAPON_SCAN", 45.0, 55.0))}


def _data(root: Path, weapons: dict) -> gamedata.GameData:
    tables = {
        "rules.inventory": {
            "WeaponBaseStatsData": {"game": {name: {"BaseStatsPerClass": per}
                                             for name, per in weapons.items()}},
            "GenerationData": {"game": {"GenerationDataPerSizeType": {
                "WeaponMedium": {"MaxNumSpecialTechSlots": 4,
                                 "SpecialTechSlotMaxIndex": {"X": 6, "Y": 3}}}}}},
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
        {"format": 1, "set": "200", "game": {"release": "7.13", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "200")


def _tool_save(values, cls="C"):
    tool = {"Name": "Wand", "Resource": {"Filename": TOOL, "Seed": [True, "0x7"]},
            "Store": inventory(cls=cls, values=values)}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "Multitools": [tool], "ActiveMultioolIndex": 1}}})


@pytest.mark.parametrize("alike", [("Atlas", "AtlasBlue", "AtlasYellow")])
def test_an_atlas_tool_whose_type_tables_are_all_alike_takes_a_class(tmp_path, alike):
    """F1: the three Atlas types have the same stats in every class (real 7.14 data), so the
    type cannot matter; set_class must not refuse with 'another editor changed them?'."""
    data = _data(tmp_path / "d", {name: _ATLAS for name in alike})
    root = _tool_save(rolled(0x7, _ATLAS, "C"))
    upgrades.set_class(root, asset(root, "multitool"), "S", data)      # raises on HEAD


def test_a_staff_below_s_takes_class_a(tmp_path):
    """F1b: Staff and Robot (Sentinel) tools roll alike in C, B and A; a class C staff set to A
    gets the same stats whichever it is, yet is refused."""
    data = _data(tmp_path / "d", {"Staff": _STAFF, "Robot": _ROBOT})
    root = _tool_save(rolled(0x7, _STAFF, "C"))
    upgrades.set_class(root, asset(root, "multitool"), "A", data)      # raises on HEAD


def test_an_ambiguous_type_is_not_blamed_on_another_editor(tmp_path):
    """F1c: a class C staff set to S genuinely needs the type (Staff and Robot differ in S);
    the refusal must not tell the user its stats are not the game's."""
    data = _data(tmp_path / "d", {"Staff": _STAFF, "Robot": _ROBOT})
    root = _tool_save(rolled(0x7, _STAFF, "C"))
    with pytest.raises(EditError) as err:
        upgrades.set_class(root, asset(root, "multitool"), "S", data)
    assert "another editor" not in str(err.value)
