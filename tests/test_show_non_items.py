"""Add item's "Show non-item items" (filtered out by default; the box shows anything the slot
may tolerate): ticked, Add item lists what the game builds or shows
but never holds, and adding one asks first; what the game cannot keep (an unknown or retired
id, an egg's item) or a special container does not take stays out. Made-up game data."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_inventory_edits import root_of, where, world, write  # noqa: F401


def _data(root: Path) -> gamedata.GameData:
    from .test_inventory_edits import data_root
    data_root(root)
    shard = "tables/rules.slot_sources/0.json"
    (root / shard).parent.mkdir(parents=True, exist_ok=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": "rules.slot_sources", "records": {
        "SEED": {"item_table": "items.product", "held": False}}}), encoding="utf-8")
    set_json = root / "sets" / "200" / "set.json"
    meta = json.loads(set_json.read_text(encoding="utf-8"))
    meta["tables"]["rules.slot_sources"] = {"shards": [shard]}
    set_json.write_text(json.dumps(meta), encoding="utf-8")
    return gamedata.GameData(root, "200")


EXOSUIT = SimpleNamespace(owner="exosuit", field="Inventory", slots=[], index=None,
                          context="base", valid=[])


def test_a_never_held_item_is_refused_unless_tolerated(tmp_path):
    data = _data(tmp_path / "nmsdata")
    assert ie.add_refused(EXOSUIT, "SEED", "Product", data)                  # hidden by default
    assert ie.add_refused(EXOSUIT, "SEED", "Product", data, tolerated=True) is None
    # what the game cannot keep stays out, ticked or not
    assert ie.add_refused(EXOSUIT, "NO_SUCH", "Product", data, tolerated=True)
    assert ie.add_refused(EXOSUIT, "EGG1", "Product", data, tolerated=True)


def test_the_catalog_lists_them_only_when_asked(tmp_path):
    from nms_savecraft.gui import pages_inventory
    data = _data(tmp_path / "nmsdata")
    plain = {row[1] for row in pages_inventory.catalog(data, EXOSUIT)}
    shown = {row[1] for row in pages_inventory.catalog(data, EXOSUIT, tolerated=True)}
    assert "SEED" not in plain and "SEED" in shown and plain < shown


def test_adding_one_asks_first_and_writes_it(world, tmp_path):
    live, vault, _data_ = world
    data = _data(tmp_path / "nmsdata2")
    with pytest.raises(EditError, match="never holds"):
        ie.add_item(root_of(live), where("Chest2Inventory"), "SEED", "Product", 1, 0, 0, data)
    edit = ie.add_item(root_of(live), where("Chest2Inventory"), "SEED", "Product", 1, 0, 0, data,
                       tolerated=True)
    assert edit.ask and "never holds" in edit.ask
    write((live, vault, data), lambda r: ie.add_item(r, where("Chest2Inventory"), "SEED",
                                                     "Product", 1, 0, 0, data, tolerated=True))
    held = {s.item for s in ie.inventory(root_of(live), where("Chest2Inventory")).slots}
    assert "SEED" in held
