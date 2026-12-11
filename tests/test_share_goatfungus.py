"""goatfungus's file (roadmap phase 9): a ship (.sh0) or a multi-tool (.wp0) as goatfungus's
editor exports one: the bare entry, one line, its field names readable (the game data's
save.keys names; a key with none stays as the save spells it, as goatfungus keeps one it
does not know). Savecraft reads it back exactly."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import testing

from nms_savecraft import copies, share
from nms_savecraft.edits import EditError

from .test_copies import asset, root_of, world  # noqa: F401
from .test_share import import_foreign_into_target


def names_of(*readable):
    """The save.keys mapping for these readable names (obfuscated key -> name)."""
    return {next(iter(testing.obfuscated({n: 0}))): n for n in readable}


NAMES = names_of("Name", "Resource", "Filename", "Seed", "Store", "Slots", "Type", "InventoryType",
                 "Id", "Amount", "MaxAmount", "Index", "X", "Y", "ValidSlotIndices", "Width",
                 "Height", "Layout", "IsLarge", "Inventory")


def test_a_multitool_goes_out_with_readable_names_and_comes_back_exactly(world):
    live, vault = world
    root = root_of(live, 1)
    spark = asset(root, "multitool", "Spark")
    data = share.export_goatfungus(root, spark, NAMES)
    assert b"\n" not in data
    doc = json.loads(data)
    assert doc["Name"] == "Spark" and "Store" in doc and "Resource" in doc       # readable
    import_foreign_into_target(live, vault, data, "Spark.wp0")
    target = root_of(live, 2)
    assert copies.same_entry(root, spark, target, asset(target, "multitool", "Spark"))


def test_a_ship_goes_out_too(world):
    live, vault = world
    root = root_of(live, 1)
    old = asset(root, "ship", "Old")
    data = share.export_goatfungus(root, old, NAMES)
    assert json.loads(data)["Name"] == "Old"
    import_foreign_into_target(live, vault, data, "Old.sh0")
    target = root_of(live, 2)
    assert copies.same_entry(root, old, target, asset(target, "ship", "Old"))


def test_a_key_with_no_readable_name_stays_as_the_save_spells_it(world):
    live, _vault = world
    root = root_of(live, 1)
    doc = json.loads(share.export_goatfungus(root, asset(root, "multitool", "Spark"),
                                             names_of("Name")))
    assert "Name" in doc and next(iter(testing.obfuscated({"Store": 0}))) in doc


def test_only_a_ship_or_a_multitool_goes_in_goatfungus_s_file(world):
    live, _vault = world
    root = root_of(live, 1)
    with pytest.raises(EditError, match="goatfungus"):
        share.export_goatfungus(root, asset(root, "corvette", "Hall"), NAMES)


def test_the_game_data_gives_the_readable_names(tmp_path):
    class Data:
        def table(self, name):
            assert name == "save.keys"
            return {"abc": {"names": ["Name", "OldName"]}, "bad": {"names": []}, "x": "y"}
    assert share.readable_names(Data()) == {"abc": "Name"}
