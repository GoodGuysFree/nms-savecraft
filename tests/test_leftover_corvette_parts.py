"""Developer leftovers: a corvette part (a base part with a CorvettePartCategory) whose name the
game has no text for shows its raw text id, and the game's build menu leaves it out. Savecraft
never offers or lists one from the game data: not on Add item, not on the Unlocks page (nor
as a rotation of a part listed there, nor in Find items' unlock search, which reads that list).
A stack a save already holds is still named as the game data names it. Made-up game data."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api

from nms_savecraft import gamedata, rewards
from nms_savecraft.gui import pages_inventory


def _part(name, category="Structure"):
    return {"game": {"NameLower": name, "StackMultiplier": 1, "Type": "BuildingPart",
                     "CorvettePartCategory": category}}


def _learn(variant_of=None):
    return {"kind": "basepart", "list": "KnownProducts", "learnable": True,
            "variant_of": variant_of}


TABLES = {
    "text.english": {"COVER_NAME_L": "Test Fuel Cover", "WALL_NAME_L": "Wall"},
    "items.substance": {},
    "items.product": {},
    "items.basepart": {
        "B_COV_N": _part("COVER_NAME_L"), "B_COV_S": _part("COVER_NAME_L"),
        "B_COV_E": _part("COVER_E_NAME_L"),                 # a rotation with no text
        "B_ODD": _part("ODD_NAME_L", "Gun"),                # a part with no text
        "B_TOWER": _part("TOWER_NAME_L", "None"),           # no corvette part: kept
        "B_WALL": _part("WALL_NAME_L", "None"),
    },
    "rules.learnable": {"B_COV_N": _learn(), "B_COV_S": _learn("B_COV_N"),
                        "B_COV_E": _learn("B_COV_N"), "B_ODD": _learn()},
}
LEFTOVERS = {"B_COV_E", "B_ODD"}


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "nmsdata"
    tables = {}
    for name, records in TABLES.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        tables[name] = {"shards": [shard]}
    info = {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4222]},
            "tables": tables}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(info), encoding="utf-8")
    return gamedata.GameData(root, "200")


CACHE = api.Inventory("base", "storage", None, "CorvetteStorageInventory",
                      ("BaseContext", "PlayerStateData", "CorvetteStorageInventory"), 4, 2,
                      tuple((x, y) for y in range(2) for x in range(4)), (), "C", None, ())


def test_the_rule_names_only_untranslated_corvette_parts(data):
    assert gamedata.leftovers(data) == LEFTOVERS


def test_add_item_never_offers_a_leftover(data):
    for inv, tolerated in ((CACHE, False), (CACHE, True), (None, True)):
        offered = {row[1] for row in pages_inventory.catalog(data, inv, tolerated)}
        assert not offered & LEFTOVERS
    assert {row[1] for row in pages_inventory.catalog(data, CACHE)} == {"B_COV_N"}


def test_unlocks_never_list_a_leftover_nor_learn_it_with_its_part(data):
    rows = rewards.learnables(data, None)
    listed = {r.id for r in rows} | {m for r in rows for m in r.more}
    assert not listed & LEFTOVERS
    cover = next(r for r in rows if r.id == "B_COV_N")
    assert cover.name == "Test Fuel Cover" and cover.more == ("B_COV_S",)
    found = rewards.rewards_of(data, None, None)
    assert not ({r.id for r in found} | {m for r in found for m in r.more}) & LEFTOVERS


def test_a_held_leftover_is_still_named_as_the_game_data_names_it(data):
    held = data.item("B_ODD", "Product")
    assert held is not None and held.name == "ODD_NAME_L"
