"""What a stack's copy in its own save refuses, items that must not
appear twice: technology; a story or quest item (StackMultiplier 0, or one that may
not be sent to another player); an egg; a procedural item or one with a seed in its id; an id
that is not text; one the game data does not know. A copy holds no more than the stack limit
of the inventory it lands in (the game lowers MaxAmount on load, never Amount). Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_inventory_edits import data_root, inv, save, slot

PSD = ("BaseContext", "PlayerStateData")
BINARY = bytes.fromhex("80A1B2C3D4E5").decode("utf-8", "surrogateescape")


@pytest.fixture
def data(tmp_path, monkeypatch):
    real = data_root

    def more(root):
        made = real(root)
        shards = made / "sets" / "200"
        info = json.loads((shards / "set.json").read_text(encoding="utf-8"))
        extra = {
            "items.product": {"LETTER": {"game": {"NameLower": "Letter", "StackMultiplier": 1,
                                                  "CanSendToOtherPlayers": False}},
                              "EGGX": {"game": {"NameLower": "Odd Egg", "StackMultiplier": 1,
                                                "Type": "CreatureEgg"}}},
            "items.procproduct": {"PROC_SALV": {"game": {"NameLower": "Salvage"}}},
        }
        for table, rows in extra.items():
            shard = f"tables/{table}/0.json"
            path = made / shard
            have = (json.loads(path.read_text(encoding="utf-8")) if path.exists()
                    else {"format": 1, "table": table, "records": {}})
            have["records"].update(rows)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(have), encoding="utf-8")
            info["tables"][table] = {"shards": [shard]}
        (shards / "set.json").write_text(json.dumps(info), encoding="utf-8")
        return made
    return gamedata.GameData(more(tmp_path / "d"), "200")


def _root(*slots):
    root = save()
    root["BaseContext"]["PlayerStateData"]["Inventory"] = inv(*slots, width=4, height=2)
    return testing.obfuscated(root)


def _ref(root, item):
    inventory = ie.inventory(root, PSD + ("Inventory",))
    s = next(s for s in inventory.slots if s.item == item)
    return ie.SlotRef(inventory.where, s.number, s.item, s.x, s.y)


def test_the_game_data_knows_what_the_test_adds(data):
    assert data.item("LETTER", "Product") is not None
    assert data.item("PROC_SALV", "Product") is not None


@pytest.mark.parametrize("item, kind, why", [
    ("JET1", "Technology", "installed once"),
    ("EGGX", "Product", "Eggs cannot be duplicated"),
    (BINARY, "Product", "not text"),
    ("NOSUCH", "Product", "does not know"),
])
def test_what_must_not_appear_twice_is_not_duplicated(data, item, kind, why):
    root = _root(slot(item, 1, 1, 0, 0, kind))
    with pytest.raises(EditError, match=why):
        ie.duplicate(root, _ref(root, item), 1, 0, data)
    with pytest.raises(EditError, match=why):
        ie.copy_to(root, _ref(root, item), PSD + ("Chest2Inventory",), 0, 0, data)


def test_without_game_data_nothing_is_duplicated():
    root = _root(slot("CASING", 3, 10, 0, 0, "Product"))
    with pytest.raises(EditError, match="game data"):
        ie.duplicate(root, _ref(root, "CASING"), 1, 0, None)


def _after(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return ie.inventory(api.parse_text(text), PSD + ("Inventory",))


def test_a_copy_holds_no_more_than_the_stack_limit_there(data):
    """Metal Plating in the exosuit on High: 10 a stack. One saved with 30 is copied as 10."""
    root = _root(slot("CASING", 30, 30, 0, 0, "Product"))
    edit = ie.duplicate(root, _ref(root, "CASING"), 1, 0, data)
    got = {(s.x, s.y): (s.amount, s.max_amount) for s in _after(root, edit).slots}
    assert got == {(0, 0): (30, 30), (1, 0): (10, 10)}


def test_a_plain_stack_is_duplicated_whole(data):
    root = _root(slot("OXYGEN", 100, 9999, 0, 0))
    edit = ie.duplicate(root, _ref(root, "OXYGEN"), 1, 0, data)
    got = {(s.x, s.y): (s.item, s.amount) for s in _after(root, edit).slots}
    assert got == {(0, 0): ("OXYGEN", 100), (1, 0): ("OXYGEN", 100)}


@pytest.mark.parametrize("item, why", [
    ("SEED", "story or quest item"),             # StackMultiplier 0
    ("LETTER", "story or quest item"),           # may not be sent to another player
    ("PROC_SALV", "its own seed"),
    ("CASING#12345", "its own seed"),
])
def test_what_the_game_expects_once_is_duplicated_after_a_warning(data, item, why):
    """The game tolerates more than one, so it is a warning, not a limit: anything may be
    duplicated, except eggs."""
    root = _root(slot(item, 1, 1, 0, 0, "Product"))
    edit = ie.duplicate(root, _ref(root, item), 1, 0, data)
    assert why in edit.ask and edit.changes
    if item == "PROC_SALV":
        return              # a chest's limit for it is not known: refused for that, not for this
    copy = ie.copy_to(root, _ref(root, item), PSD + ("Chest2Inventory",), 0, 0, data)
    assert why in copy.ask and copy.changes
