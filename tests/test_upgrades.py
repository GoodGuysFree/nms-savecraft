"""A ship's or a multi-tool's class set as the game's upgrade sets it: the class
on its inventories, its stats rolled from its seed, supercharged slots added."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, upgrades
from nms_savecraft.edits import EditError

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def stats(*rows):
    return {"BaseStats": [{"BaseStatID": sid, "Min": lo, "Max": hi, "MinFixedAdd": 0.0,
                           "MaxFixedAdd": 0.0} for sid, lo, hi in rows]}


SHIP_STATS = {cls: stats(("SHIP_DAMAGE", 10.0 * n, 20.0 * n), ("SHIP_SHIELD", 5.0 * n, 9.0 * n))
              for n, cls in enumerate(upgrades.CLASSES, 1)}
RIFLE = {cls: stats(("WEAPON_DAMAGE", 1.0 * n, 3.0 * n)) for n, cls in enumerate(upgrades.CLASSES, 1)}
PISTOL = {cls: stats(("WEAPON_DAMAGE", 100.0 * n, 300.0 * n)) for n, cls in enumerate(upgrades.CLASSES, 1)}


def data_root(root: Path) -> gamedata.GameData:
    tables = {
        "rules.inventory": {
            "ShipBaseStatsData": {"game": {"Fighter": {"BaseStatsPerClass": SHIP_STATS}}},
            "WeaponBaseStatsData": {"game": {"Rifle": {"BaseStatsPerClass": RIFLE},
                                             "Pistol": {"BaseStatsPerClass": PISTOL}}},
            "GenerationData": {"game": {"GenerationDataPerSizeType": {
                "FgtMedium": {"MaxNumSpecialTechSlots": 4, "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}},
                "WeaponMedium": {"MaxNumSpecialTechSlots": 3, "SpecialTechSlotMaxIndex": {"X": 4, "Y": 1}}}}}},
        "assets.ships": {SHIP: {"ship_class": "Fighter"}},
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


def inventory(cls="C", values=(), special=()):
    return {"Slots": [], "ValidSlotIndices": [], "Class": {"InventoryClass": cls},
            "BaseStatValues": [{"BaseStatID": f"^{sid}", "Value": v} for sid, v in values],
            "SpecialSlots": [{"Type": {"InventorySpecialSlotType": "TechBonus"},
                              "Index": {"X": x, "Y": y}} for x, y in special],
            "Width": 10, "Height": 6}


def rolled(seed, table, cls):
    return upgrades.roll(upgrades.Rng(seed), table[cls]["BaseStats"])


def save(tool_values=None, active=0):
    ship = {"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
            "Inventory": inventory(), "Inventory_Cargo": inventory(),
            "Inventory_TechOnly": inventory(special=[(0, 0)])}
    values = rolled(0x7, RIFLE, "C") if tool_values is None else tool_values
    tool = {"Name": "Spark", "Resource": {"Filename": TOOL, "Seed": [True, "0x7"]},
            "Store": inventory(values=values)}
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "ShipOwnership": [ship], "PrimaryShip": 0, "Multitools": [tool],
        "ActiveMultioolIndex": active, "WeaponInventory": inventory(values=values)}}})


def asset(root, kind):
    return next(a for a in api.assets_of(root) if a.kind == kind)


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def node(root, *path):
    out = root
    for step in path:
        out = api.get(out, step) if isinstance(step, str) else out[step]
    return out


def test_a_ship_takes_the_class_its_stats_and_its_supercharged_slots_as_the_game_gives_them(tmp_path):
    data = data_root(tmp_path / "d")
    root = save()
    edit = upgrades.set_class(root, asset(root, "ship"), "A", data)
    assert edit.what == "set 'Swift' to class A"
    after = applied(root, edit)
    ship = node(after, "BaseContext", "PlayerStateData", "ShipOwnership", 0)
    want = rolled(0x51, SHIP_STATS, "A")
    for field in upgrades.FIELDS["ship"]:
        inv = api.get(ship, field)
        assert api.get(inv, "Class", "InventoryClass") == "A"
        assert [(str(api.get(v, "BaseStatID")).lstrip("^"), api.get(v, "Value"))
                for v in api.items(inv, "BaseStatValues")] == want
    slots = [(api.get(s, "Index", "X"), api.get(s, "Index", "Y"))
             for s in api.items(api.get(ship, "Inventory_TechOnly"), "SpecialSlots")]
    assert slots[0] == (0, 0) and len(slots) == 3 and len(set(slots)) == 3    # A: up to 3
    assert all(0 <= x <= 9 and 0 <= y <= 2 for x, y in slots)
    assert not api.items(api.get(ship, "Inventory"), "SpecialSlots")


def test_a_lower_class_never_takes_a_supercharged_slot_away(tmp_path):
    data = data_root(tmp_path / "d")
    root = save()
    edit = upgrades.set_class(root, asset(root, "ship"), "C", data)
    tech = api.get(node(applied(root, edit), "BaseContext", "PlayerStateData", "ShipOwnership", 0),
                   "Inventory_TechOnly")
    assert len(api.items(tech, "SpecialSlots")) == 1


def test_a_lower_class_with_more_supercharged_slots_than_it_gives_asks_first(tmp_path):
    """The slots are kept; the question names the game's count and the slots it keeps."""
    data = data_root(tmp_path / "d")
    root = save()
    tech = node(root, "BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory_TechOnly")
    tech[next(iter(testing.obfuscated({"SpecialSlots": 0})))] = testing.obfuscated(
        inventory(special=[(0, 0), (1, 0), (2, 0), (3, 0)])["SpecialSlots"])
    ship = asset(root, "ship")
    edit = upgrades.set_class(root, ship, "C", data)
    assert edit.ask == ("The game itself gives a C-class ship 1 supercharged slot; it keeps "
                        "its 4. Set this class anyway?")
    assert len(api.items(api.get(node(applied(root, edit), "BaseContext", "PlayerStateData",
                                      "ShipOwnership", 0), "Inventory_TechOnly"),
                         "SpecialSlots")) == 4
    assert "an A-class ship 3 supercharged slots; it keeps its 4" in \
        upgrades.set_class(root, ship, "A", data).ask
    assert upgrades.set_class(root, ship, "S", data).ask == ""          # S gives 4: within


def test_a_multitool_lower_class_asks_with_the_multitool_s_count(tmp_path):
    data = data_root(tmp_path / "d")
    root = save()
    store = node(root, "BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    store[next(iter(testing.obfuscated({"SpecialSlots": 0})))] = testing.obfuscated(
        inventory(special=[(0, 0), (1, 0), (2, 0)])["SpecialSlots"])
    tool = asset(root, "multitool")
    assert upgrades.kept_charges(root, tool, "C", data) == (1, 3)
    assert upgrades.set_class(root, tool, "C", data).ask == (
        "The game itself gives a C-class multi-tool 1 supercharged slot; it keeps its 3. "
        "Set this class anyway?")
    assert upgrades.kept_charges(root, tool, "A", data) is None        # A gives 3


def test_raising_a_class_asks_nothing(tmp_path):
    data = data_root(tmp_path / "d")
    root = save()
    assert upgrades.set_class(root, asset(root, "ship"), "S", data).ask == ""
    assert upgrades.set_class(root, asset(root, "ship"), "C", data).ask == ""  # has 1


def test_a_multitool_s_type_is_the_one_whose_roll_gives_its_stats(tmp_path):
    data = data_root(tmp_path / "d")
    root = save()
    assert upgrades.item_type(data, root, asset(root, "multitool")) == "Rifle"
    after = applied(root, upgrades.set_class(root, asset(root, "multitool"), "B", data))
    psd = node(after, "BaseContext", "PlayerStateData")
    want = rolled(0x7, RIFLE, "B")
    for inv in (node(psd, "Multitools", 0, "Store"), api.get(psd, "WeaponInventory")):  # in step
        assert api.get(inv, "Class", "InventoryClass") == "B"
        assert [api.get(v, "Value") for v in api.items(inv, "BaseStatValues")] == [v for _s, v in want]
        assert len(api.items(inv, "SpecialSlots")) == 2


def test_the_tool_in_use_s_copy_is_left_alone_when_it_does_not_match_its_store(tmp_path):
    """The save keeps the multi-tool in use twice; a copy that differs from the
    Store (another editor) is not overwritten, as inventory_edits.mirrored leaves it."""
    data = data_root(tmp_path / "d")
    root = save()
    weapon = api.get(node(root, "BaseContext", "PlayerStateData"), "WeaponInventory")
    weapon[next(iter(testing.obfuscated({"Width": 0})))] = 7          # it differs now
    before = json.dumps(weapon, sort_keys=True)
    after = applied(root, upgrades.set_class(root, asset(root, "multitool"), "B", data))
    assert json.dumps(api.get(node(after, "BaseContext", "PlayerStateData"), "WeaponInventory"),
                      sort_keys=True) == before


def test_a_multitool_s_stats_roll_from_its_own_seed_first(tmp_path):
    """On the real saves a multi-tool's stats are rolled from its entry's own Seed (8 of 22
    match a type that way, 1 by its Resource.Seed, 2026-11-10); Set class rolls from the
    seed its stats came from."""
    data = data_root(tmp_path / "d")
    root = save(tool_values=rolled(0x9, RIFLE, "C"))
    tool = node(root, "BaseContext", "PlayerStateData", "Multitools", 0)
    tool[next(iter(testing.obfuscated({"Seed": 0})))] = [True, "0x9"]     # Resource.Seed is 0x7
    assert upgrades.item_type(data, root, asset(root, "multitool")) == "Rifle"
    after = applied(root, upgrades.set_class(root, asset(root, "multitool"), "B", data))
    store = node(after, "BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    assert [api.get(v, "Value") for v in api.items(store, "BaseStatValues")] == [
        v for _s, v in rolled(0x9, RIFLE, "B")]


def test_a_multitool_whose_stats_no_roll_gives_is_refused(tmp_path):
    data = data_root(tmp_path / "d")
    root = save(tool_values=[("WEAPON_DAMAGE", 99999.0)])
    with pytest.raises(EditError, match="cannot tell this multi-tool's type"):
        upgrades.set_class(root, asset(root, "multitool"), "B", data)


def test_the_roll_is_the_game_s_float32_one():
    rng = upgrades.Rng(0x51)
    first = rng.next()
    assert 0.0 <= first < 1.0 and first == upgrades._f32(first)
    assert upgrades.Rng(None).s0 == 1 and upgrades.Rng(0).s0 == 1     # no seed / a zero seed
