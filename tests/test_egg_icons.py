"""An egg's item drawn as the game draws it (a robot egg used to look like a regular egg): the
icon comes from its egg's creature, by the
creature's EggType (QUAD_PET is ROBO, the robot egg; a creature no type
names takes the first, DEFAULT; an item whose egg record is empty shows the product's own)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata

from .conftest import newest_build  # noqa: E402

from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL)
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5f0000000049454e44ae426082")


def _data(root: Path) -> gamedata.GameData:
    tables = {
        "items.product": {"EGG1": {"id": "EGG1", "name_id": "", "icon": "plain"}},
        "assets.egg_types": {
            "DEFAULT": {"index": 0, "fallback": True, "icon": "plain", "creatures": ["FLYINGLIZARD"]},
            "ROBO": {"index": 1, "fallback": False, "icon": "robo", "creatures": ["QUAD_PET"]}},
    }
    meta = {}
    for name, records in tables.items():
        shard = f"tables/{name}/1.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        meta[name] = {"key": "id", "count": len(records), "status": "complete", "shards": [shard]}
    (root / "sets" / "1").mkdir(parents=True)
    (root / "sets" / "1" / "set.json").write_text(json.dumps({
        "format": 1, "set": "1", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": meta}), encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    for name in ("plain", "robo"):
        (root / "icons" / "128" / f"{name}.png").write_bytes(PNG)
    return gamedata.GameData(root, "1")


def test_an_egg_s_icon_follows_its_creature_s_egg_type(tmp_path):
    data = _data(tmp_path / "nmsdata")
    assert data.egg_icon("QUAD_PET").name == "robo.png"
    assert data.egg_icon("^QUAD_PET").name == "robo.png"           # as the record writes it
    assert data.egg_icon("FLYINGLIZARD").name == "plain.png"
    assert data.egg_icon("SOMETHING_NEW").name == "plain.png"      # no type names it: the first
    assert data.egg_icon(None) is None and data.egg_icon("") is None


def test_an_egg_item_shows_its_egg_s_icon_and_an_empty_record_the_product_s(tmp_path):
    data = _data(tmp_path / "nmsdata")
    assert data.egg_item("EGG1", "QUAD_PET").icon.name == "robo.png"
    assert data.egg_item("EGG1", None).icon.name == "plain.png"     # a dead item: its own
    assert data.egg_item("EGG1", "QUAD_PET").name == data.item("EGG1", "Product").name


def test_game_data_without_egg_types_keeps_the_product_s_icon(tmp_path):
    from .test_play_unlocks import data_root
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    assert data.egg_icon("QUAD_PET") is None


def test_the_real_game_data_draws_the_quad_s_egg_as_the_robot_egg():
    if not BUILD or not (REAL / "sets" / BUILD).is_dir():
        pytest.skip("no unpacked game data here")
    data = gamedata.GameData(REAL, BUILD)
    if not data.table("assets.egg_types"):
        pytest.skip("game data older than nmsdata 1.16.0")
    assert data.egg_icon("QUAD_PET").name == "75c744490c98add1df9aba875a41f819.png"
    assert data.egg_icon("FLYINGLIZARD") == data.item("EGG1", "Product").icon


# --- the Inventories page ------------------------------------------------------------------

def test_the_inventories_page_draws_the_quad_s_egg_item_as_the_robot_egg(tmp_path):
    from nms_savecraft import config

    from .test_gui import close, open_app, pump, save
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Patrol Quad",
                    "CreatureSeed": [True, "0x0"]}]
    psd["Inventory"]["Slots"].append({"Type": {"InventoryType": "Product"}, "Id": "^EGG1",
                                      "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0,
                                      "FullyInstalled": True, "Index": {"X": 5, "Y": 0}})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    data_dir = tmp_path / "nmsdata"
    _data(data_dir)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_dir)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            page = win.show("inventories")
            exosuit = next(inv for inv in page.inventories if inv.owner == "exosuit"
                           and inv.field == "Inventory")
            egg = next(s for s in exosuit.slots if s.item == "EGG1")
            assert page.shown_item(egg, exosuit).icon.name == "robo.png"
        finally:
            close(win)


def test_an_egg_item_s_card_names_its_egg_and_creature(tmp_path):
    """More on the card when an egg is selected on the Inventories page."""
    from nms_savecraft import config

    from .test_gui import close, open_app, pump, save
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Patrol Quad",
                    "CreatureSeed": [True, "0x0"]}]
    psd["Inventory"]["Slots"].append({"Type": {"InventoryType": "Product"}, "Id": "^EGG1",
                                      "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0,
                                      "FullyInstalled": True, "Index": {"X": 5, "Y": 0}})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    data_dir = tmp_path / "nmsdata"
    _data(data_dir)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_dir)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            page = win.show("inventories")
            page.container = next(inv for inv in page.inventories if inv.owner == "exosuit"
                                  and inv.field == "Inventory")
            egg = next(s for s in page.container.slots if s.item == "EGG1")
            rows = dict(page.card_rows(egg, page.shown_item(egg, page.container), win.snapshot.data))
            assert "Patrol Quad" in rows["Egg"]
            assert rows["Creature"]
            page.sel = egg
            page._show_slot()                   # draws without error
        finally:
            close(win)


def test_removing_an_egg_item_asks_once(tmp_path, monkeypatch):
    """It used to ask "Remove Companion Egg from this inventory?" then "This is the item of the
    egg ...": one question, the egg's own (ie.delete's), and no generic one first."""
    from nms_savecraft.gui import messagebox

    from nms_savecraft import config

    from .test_gui import close, open_app, pump, save
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Patrol Quad",
                    "CreatureSeed": [True, "0x0"]}]
    psd["Inventory"]["Slots"].append({"Type": {"InventoryType": "Product"}, "Id": "^EGG1",
                                      "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0,
                                      "FullyInstalled": True, "Index": {"X": 5, "Y": 0}})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    data_dir = tmp_path / "nmsdata"
    _data(data_dir)
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_dir)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            page = win.show("inventories")
            page.container = next(inv for inv in page.inventories if inv.owner == "exosuit"
                                  and inv.field == "Inventory")
            egg = next(s for s in page.container.slots if s.item == "EGG1")
            edited = []
            monkeypatch.setattr(page, "_edit", lambda build, place=None: edited.append(build))
            page._remove(egg)
            assert not asked and len(edited) == 1        # its own question comes with the edit
        finally:
            close(win)


# --- Find items and Storage --------------------------------------------------------------------

def _egg_window(tmp_path, monkeypatch):
    """The Quad's egg item in the exosuit of the only save, which is the storage save; every
    icon the window asks for recorded."""
    from nms_savecraft import config, storage

    from .test_gui import open_app, pump, save
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Patrol Quad",
                    "CreatureSeed": [True, "0x0"]}]
    psd["Inventory"]["Slots"].append({"Type": {"InventoryType": "Product"}, "Id": "^EGG1",
                                      "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0,
                                      "FullyInstalled": True, "Index": {"X": 5, "Y": 0}})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    data_dir = tmp_path / "nmsdata"
    _data(data_dir)
    win = open_app(settings=config.Settings(game_data=str(data_dir)), folders=[live],
                   cache_dir=tmp_path / "cache", history=False, watch=False)
    win.withdraw()
    assert pump(win, lambda: win.snapshot is not None)
    win.settings = config.Settings(game_data=str(data_dir), storage=storage.key_of(
        win.snapshot.live.saves[0].place))
    asked = []
    real = win.icon
    monkeypatch.setattr(win, "icon", lambda path, *a, **k: (asked.append(path), real(path, *a, **k))[1])
    return win, asked


def test_find_items_draws_the_quad_s_egg_item_as_the_robot_egg(tmp_path, monkeypatch):
    from .test_gui import close
    with testing.game_closed():
        win, asked = _egg_window(tmp_path, monkeypatch)
        try:
            page = win.show("items")
            page.query.set("EGG1")
            page.run()
            assert any(getattr(p, "name", "") == "robo.png" for p in asked)
        finally:
            close(win)
