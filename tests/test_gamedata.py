"""Game data through the game-data export (nmsdata format 1): sets by build, ids from a
save resolved to the game's names and icons."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from nms_savecraft import gamedata, items

HASHED = bytes.fromhex("8080B7B5DD85").decode("utf-8", "surrogateescape")
TABLES = {
    "items.product": {
        "CASING": {"kind": "product", "icon": "abc", "retired": False,
                   "game": {"Name": "CASING_NAME", "NameLower": "CASING_NAME_L"}},
        "PROC_LOOT": {"kind": "procproduct", "icon": None, "retired": False,
                      "game": {"NameLower": "PROC_LOOT_L"}}},
    "items.substance": {"OXYGEN": {"kind": "substance", "icon": None, "retired": False,
                                   "game": {"NameLower": "OXYGEN_L"}}},
    "items.technology": {"JET1": {"kind": "technology", "icon": None, "retired": False,
                                  "game": {"NameLower": "JET1_L"}}},
    "items.proctech": {"UP_LASER4": {"kind": "proctech", "icon": None, "retired": False,
                                     "game": {"NameLower": "UP_LASER4_L"}}},
    "items.techbox": {"TB_JET": {"kind": "techbox", "icon": None, "retired": False,
                                 "installs": "JET1", "game": {}}},
    "items.hashed": {"8080B7B5DD85": {"matches": [{"table": "items.proctech",
                                                   "id": "UP_LASER4"}]}},
    "items.retired": {"OLDTHING": {"source": "legacy_table", "current_table": None,
                                   "game": {}}},
    "rewards.season": {"CASING": {"game": {"ID": "CASING"}}},
    "rewards.titles": {"T_ONE": {"game": {"ID": "T_ONE"}, "name_id": "T_ONE_NAME"}},
    "text.english": {"T_ONE_NAME": "the First",
                     "CASING_NAME_L": "<STELLAR>Metal Plating<>", "OXYGEN_L": "Oxygen",
                     "JET1_L": "Jetpack", "UP_LASER4_L": "Mining Beam Upgrade"},
}


def build_root(root: Path, builds=(("100", "7.12", [4232]), ("200", "7.13", [4233]))) -> Path:
    for build, release, bases in builds:
        tables = {}
        for name, records in TABLES.items():
            shard = f"tables/{name}/{build}{name.replace('.', '')[:8]}.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": records}), encoding="utf-8")
            tables[name] = {"key": "id", "count": len(records), "status": "complete",
                            "shards": [shard]}
        set_json = root / "sets" / build / "set.json"
        set_json.parent.mkdir(parents=True)
        set_json.write_text(json.dumps({"format": 1, "set": build, "game": {
            "release": release, "base_versions": bases}, "tables": tables}), encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    (root / "icons" / "128" / "abc.png").write_bytes(b"png")
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(build_root(tmp_path / "nmsdata"), "200")


def test_the_sets_and_the_one_a_save_belongs_to(tmp_path):
    root = build_root(tmp_path / "nmsdata")
    assert [(s.build, s.release, s.base_versions) for s in gamedata.sets(root)] == [
        ("100", "7.12", (4232,)), ("200", "7.13", (4233,))]
    assert [getattr(gamedata.set_for(root, v), "build", None) for v in (4232, 4233, 4234, 4000)] \
        == ["100", "200", "200", None]


@pytest.mark.parametrize("raw, kind, expected", [
    ("CASING", "Product", ("CASING", None, "items.product", "Metal Plating", False)),
    ("OXYGEN", "Substance", ("OXYGEN", None, "items.substance", "Oxygen", False)),
    ("PROC_LOOT#12345", "Product", ("PROC_LOOT", 12345, "items.product", "PROC_LOOT_L", False)),
    (HASHED + "#27988", "Technology", ("UP_LASER4", 27988, "items.proctech",
                                       "Mining Beam Upgrade", False)),
    (HASHED, "Technology", ("UP_LASER4", None, "items.proctech", "Mining Beam Upgrade", False)),
    ("TB_JET", "Product", ("TB_JET", None, "items.techbox", "Jetpack", False)),
    ("OLDTHING", "Product", ("OLDTHING", None, "items.retired", "OLDTHING", True)),
    ("OXYGEN", None, ("OXYGEN", None, "items.substance", "Oxygen", False)),
])
def test_an_id_from_a_save_resolves_to_the_game_s_item(data, raw, kind, expected):
    found = data.item(raw, kind)
    assert (found.id, found.seed, found.table, found.name, found.retired) == expected


@pytest.mark.parametrize("raw, kind", [("NOPE", "Product"), ("OXYGEN", "Product"), ("", None)])
def test_an_id_no_table_has_for_its_type_is_not_resolved(data, raw, kind):
    assert data.item(raw, kind) is None


def test_an_icon_is_found_only_when_its_file_is_there(data):
    assert data.item("CASING", "Product").icon.name == "abc.png"
    assert data.item("OXYGEN", "Substance").icon is None


@pytest.mark.parametrize("fmt", [1, 2])
def test_formats_1_and_2_are_read(tmp_path, fmt):
    """Format 2 is 1 without the research notes (nmsdata 2.0.0, response 110)."""
    root = build_root(tmp_path / "nmsdata")
    path = root / "sets" / "200" / "set.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "format": fmt}),
                    encoding="utf-8")
    assert gamedata.GameData(root, "200").build == "200"


def test_a_set_of_another_format_is_refused(tmp_path):
    root = build_root(tmp_path / "nmsdata")
    path = root / "sets" / "200" / "set.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "format": 3}),
                    encoding="utf-8")
    with pytest.raises(gamedata.GameDataError, match="format"):
        gamedata.GameData(root, "200")


def test_stacks_are_found_by_the_game_s_name_or_by_id(data, tmp_path):
    from nms_save_vault.core import testing

    from .test_items import inventory, save, slot

    live = tmp_path / "st_76561198000000001"
    root = save("First", 250)
    root["BaseContext"]["PlayerStateData"]["Chest1Inventory"] = inventory(
        slot("CASING", 3, 0, kind="Product"), slot("MYSTERY", 1, 1, kind="Product"))
    testing.write_steam_save(live, 1, root, name="First")
    found = items.all_stacks([live])
    hits = items.find("oxy", found, data)
    assert [(s.owner, s.amount, i.name) for s, i in hits] == [
        ("exosuit", 250, "Oxygen"), ("ship", 900, "Oxygen")]
    assert [(s.field, i.name) for s, i in items.find("METAL plat", found, data)] == [
        ("Chest1Inventory", "Metal Plating")]
    assert [(s.item, i) for s, i in items.find("myst", found, data)] == [("MYSTERY", None)]
    assert items.find("  ", found, data) == []


from .gamedata_env import GAMEDATA, needs_gamedata  # noqa: E402

REAL = GAMEDATA


@pytest.mark.slow
@needs_gamedata
def test_every_item_in_this_machine_s_live_saves_resolves(tmp_path, real_live_copy):
    """Copies of the live saves: the newest set resolves every stack of every one, but for
    the one id the game-data export's own sample found in no game table."""
    newest = gamedata.sets(REAL)[-1]
    data = gamedata.GameData(REAL, newest.build)
    found = items.all_stacks(real_live_copy, cache_dir=tmp_path)
    if not found.stacks:
        pytest.skip("no live saves on this machine")
    missing = {(s.item, s.kind) for s in found.stacks if data.item(s.item, s.kind) is None}
    assert missing <= {("M~HFXA0CWC5C3DD", "Product")}, sorted(missing)[:10]


@pytest.mark.parametrize("change", [lambda s: s.pop("game"), lambda s: s["game"].update(base_versions=["7.13"]),
                                    lambda s: s.update(game="7.13")])
def test_a_set_of_an_unexpected_shape_is_a_game_data_error(tmp_path, change):
    root = build_root(tmp_path / "nmsdata")
    path = root / "sets" / "200" / "set.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    change(held)
    path.write_text(json.dumps(held), encoding="utf-8")
    with pytest.raises(gamedata.GameDataError):
        gamedata.sets(root)


def test_a_procedural_upgrade_shows_its_template_s_icon(tmp_path):
    """Upgrades (``UP_...``) have no icon of their own in the
    game data; the game shows their template technology's."""
    root = tmp_path / "nmsdata"
    tables = {"items.technology": {"T_FR_TRADE": {"game": {"NameLower": "T"}, "icon": "abc"}},
              "items.proctech": {"UP_FRTRA1": {"game": {"NameLower": "Expedition Trade Control",
                                                         "Template": "T_FR_TRADE"},
                                                "icon": None}}}
    meta = {}
    for name, records in tables.items():
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        meta[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "9").mkdir(parents=True)
    (root / "sets" / "9" / "set.json").write_text(json.dumps({
        "format": 1, "set": "9", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": meta}), encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    (root / "icons" / "128" / "abc.png").write_bytes(b"png")
    found = gamedata.GameData(root, "9").item("UP_FRTRA1#4242", "Technology")
    assert found.name == "Expedition Trade Control" and found.icon.name == "abc.png"


def test_a_technology_says_whether_the_game_recharges_it(tmp_path):
    """A technology the game does not recharge shows no numbers in the game
    ("-1/100" or "1/100" in the save); the data's ``Chargeable`` says which does."""
    root = tmp_path / "nmsdata"
    tables = {"items.technology": {
                  "ENERGY": {"game": {"NameLower": "Life Support", "Chargeable": True}, "icon": None},
                  "JET1": {"game": {"NameLower": "Jetpack", "Chargeable": False}, "icon": None}},
              "items.proctech": {"UP_JET1": {"game": {"NameLower": "Movement Upgrade",
                                                       "Template": "JET1"}, "icon": None}},
              "items.substance": {"OXYGEN": {"game": {"NameLower": "Oxygen"}, "icon": None}}}
    meta = {}
    for name, records in tables.items():
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        meta[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "9").mkdir(parents=True)
    (root / "sets" / "9" / "set.json").write_text(json.dumps({
        "format": 1, "set": "9", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": meta}), encoding="utf-8")
    data = gamedata.GameData(root, "9")
    assert data.item("ENERGY", "Technology").chargeable
    assert not data.item("JET1", "Technology").chargeable
    assert not data.item("UP_JET1#77", "Technology").chargeable
    assert not data.item("OXYGEN", "Substance").chargeable


def _one_set(tmp_path, tables):
    root = tmp_path / "nmsdata"
    meta = {}
    for name, records in tables.items():
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        meta[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "9").mkdir(parents=True)
    (root / "sets" / "9" / "set.json").write_text(json.dumps({
        "format": 1, "set": "9", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": meta}), encoding="utf-8")
    return gamedata.GameData(root, "9")


def test_a_slot_s_class_badge_comes_from_a_level_as_the_game_draws_it(tmp_path):
    """The game's rule: a fixed technology shows one only as an upgrade (its first stat's Level);
    an upgrade module's level is its Quality + 1 (none when its template is no upgrade); a
    sealed upgrade (a product) shows its module's; any other product its own Level, at most 5.
    1-4 C B A S, 5 X, 6 the Sentinel "?", 7 or more the trash "!"."""
    up = lambda level: {"Upgrade": True, "StatBonuses": [{"Level": level, "Stat": "S"}]}  # noqa: E731
    data = _one_set(tmp_path, {
        "items.technology": {
            "UT_BOLT": {"game": {"NameLower": "Barrel Ioniser", **up(1)}, "icon": None},
            "UT_JET": {"game": {"NameLower": "Neural Stimulator", **up(2)}, "icon": None},
            "HDRIVEBOOST4": {"game": {"NameLower": "Atlantid Drive", **up(6)}, "icon": None},
            "JET1": {"game": {"NameLower": "Jetpack", "Upgrade": False,
                              "StatBonuses": [{"Level": 1}]}, "icon": None},
            "T_LASER": {"game": {"NameLower": "Mining Beam", "Upgrade": True}, "icon": None},
            "T_COLDPROT": {"game": {"NameLower": "Cold", "Upgrade": False}, "icon": None}},
        "items.proctech": {
            "UP_LASER4": {"game": {"NameLower": "L", "Template": "T_LASER", "Quality": "Legendary"}},
            "UP_SENGUN": {"game": {"NameLower": "G", "Template": "T_LASER", "Quality": "Sentinel"}},
            "UP_RBSUIT": {"game": {"NameLower": "R", "Template": "T_LASER", "Quality": "Robot"}},
            "UP_TRASH": {"game": {"NameLower": "T", "Template": "T_LASER", "Quality": "SeaTrash"}},
            "UP_COLD1": {"game": {"NameLower": "C", "Template": "T_COLDPROT", "Quality": "Rare"}}},
        "items.product": {
            "U_LASER4": {"game": {"NameLower": "Sealed", "DeploysInto": "UP_LASER4", "Level": 0}},
            "F_ALL_EPIC_M1": {"game": {"NameLower": "Fish", "Level": 3}},
            "S9_PACK1": {"game": {"NameLower": "Pack", "DeploysInto": "", "Level": 1}},
            "BIG": {"game": {"NameLower": "Big", "Level": 9}},
            "CASING": {"game": {"NameLower": "Metal Plating"}}}})
    got = {raw: data.item(raw, kind).cls for raw, kind in (
        ("UT_BOLT", "Technology"), ("UT_JET", "Technology"), ("HDRIVEBOOST4", "Technology"),
        ("JET1", "Technology"), ("UP_LASER4#1", "Technology"), ("UP_SENGUN#1", "Technology"),
        ("UP_RBSUIT#1", "Technology"), ("UP_TRASH#1", "Technology"), ("UP_COLD1#1", "Technology"),
        ("U_LASER4", "Product"), ("F_ALL_EPIC_M1", "Product"), ("S9_PACK1", "Product"),
        ("BIG", "Product"), ("CASING", "Product"))}
    assert got == {"UT_BOLT": "C", "UT_JET": "B", "HDRIVEBOOST4": "?", "JET1": None,
                   "UP_LASER4#1": "S", "UP_SENGUN#1": "?", "UP_RBSUIT#1": "!", "UP_TRASH#1": "!",
                   "UP_COLD1#1": None, "U_LASER4": "S", "F_ALL_EPIC_M1": "A", "S9_PACK1": "C",
                   "BIG": "X", "CASING": None}


def test_an_upgrade_s_class_comes_from_its_quality(tmp_path):
    """An upgrade module shows its class; the data's Quality says it."""
    root = tmp_path / "nmsdata"
    tables = {"items.technology": {"JET1": {"game": {"NameLower": "Jetpack"}, "icon": None}},
              "items.proctech": {
                  f"UP_JET{n}": {"game": {"NameLower": "Movement Upgrade", "Template": "JET1",
                                          "Quality": q}, "icon": None}
                  for n, q in enumerate(("Normal", "Rare", "Epic", "Legendary", "Illegal", "Odd"))}}
    meta = {}
    for name, records in tables.items():
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        meta[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "9").mkdir(parents=True)
    (root / "sets" / "9" / "set.json").write_text(json.dumps({
        "format": 1, "set": "9", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": meta}), encoding="utf-8")
    data = gamedata.GameData(root, "9")
    got = [data.item(f"UP_JET{n}#7", "Technology").cls for n in range(6)]
    assert got == ["C", "B", "A", "S", "X", None]
    assert data.item("JET1", "Technology").cls is None
