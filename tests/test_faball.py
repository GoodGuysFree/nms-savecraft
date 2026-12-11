"""Fabricate a ship... for every type (nmsdata 1.31.0
rules.fabricator_ship_template): the
Shuttle, Exotic, Living and Sentinel ship as the game gives one, built from its seed: the
empty look entry, legacy false, the kind's Always technology fully charged, the size type from
its look, the stat roll with its marker row, supercharged slots from the seed (none for a
Sentinel: not known); then Edit ship. Made-up tables in the 1.31.0 shape in temp folders, and
checks against real ships as derived numbers only."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabship, gamedata, pictures, shipeditor, shiplooks, upgrades
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, editship

from .test_fabship import BOUNDS, TECH_BOUNDS, fab_tables, template
from .test_gui import close, open_app, pump
from .test_ship_editor import PSD, applied, node, plain_save, ship
from .test_ship_editor_gui import editor_data
from .test_ship_looks import EXOTIC, SENTINEL
from .test_ship_looks import tables as look_tables
from .test_shipslots_page import _page

SHUTTLE = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"
BIOSHIP = "MODELS/COMMON/SPACECRAFT/S-CLASS/BIOPARTS/BIOSHIP_PROC.SCENE.MBIN"
NORMAL = [{"id": "SHIPJUMP1", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "LAUNCHER", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "HYPERDRIVE", "amount": 120, "max_amount": 120, "chargeable": True},
          {"id": "SHIPSHIELD", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "SHIPGUN1", "amount": -1, "max_amount": 100, "chargeable": False}]
ROBOT = [{"id": i, "amount": a, "max_amount": m, "chargeable": a > 0} for i, a, m in (
    ("LAUNCHER_ROBO", 200, 200), ("SHIPJUMP_ROBO", 200, 200), ("HYPERDRIVE_ROBO", 120, 120),
    ("SHIPSHIELD_ROBO", 200, 200), ("SHIPGUN_ROBO", -1, 100), ("LIFESUP_ROBO", -1, 100))]
EMPTY_LOOK = {"CustomData": {"BoneScales": [], "Colours": [], "DescriptorGroups": [],
                             "PaletteID": "^", "Scale": 1.0, "TextureOptions": []},
              "SelectedPreset": "^"}
SIZES = {"general": [24, 30], "technology": [20, 28], "cargo": [0, 0], "bounds": BOUNDS,
         "tech_bounds": TECH_BOUNDS}


def acquired(kind, cls, model, label, always, stats, base=(), options=(), sizes=None):
    """A ship the game gives, in the 1.31.0 shape (the Fabricator record's, with its own model,
    Always technology, empty look and size type options)."""
    rec = template(cls)
    rec["save"]["Resource"]["Filename"] = model
    rec.update(type=kind, model=model, source="acquired", label=label, kind="normal",
               classes=["S"] if kind in ("Royal", "Alien") else list("CBAS"),
               tech={"always": always}, stats=stats,
               look={"save": EMPTY_LOOK, "texture_group": None})
    rec["size_type"] = {"default": "SciSmall", "base": list(base), "options": list(options),
                        "parts": {}}
    rec["size_types"] = sizes or {"ShuSmall": SIZES, "ShtMedium": dict(SIZES, general=[28, 36]),
                                  "RoyMedium": SIZES, "RobotLarge": SIZES,
                                  "AlienMedium": dict(SIZES, general=[36, 36],
                                                      technology=[30, 30])}
    return rec


def rows(*ids_ranges, marker=None):
    out = [{"id": i, "min": lo, "max": hi, "marker": False} for i, lo, hi in ids_ranges]
    if marker:
        out.insert(3 if marker == "ALIEN_SHIP" else 4,
                   {"id": marker, "min": 1.0, "max": 1.0, "marker": True})
    return out


SHIP_ROWS = (("SHIP_DAMAGE", 50.0, 75.0), ("SHIP_SHIELD", 70.0, 90.0),
             ("SHIP_HYPERDRIVE", 75.0, 95.0), ("SHIP_AGILE", 40.0, 50.0))


def all_tables() -> dict:
    made = fab_tables()
    looks = look_tables()
    made[shiplooks.TABLE] = looks[shiplooks.TABLE]
    tpl = made[fabship.TABLE]
    for c in "CBAS":
        tpl[f"Shuttle|{c}"] = acquired("Shuttle", c, SHUTTLE, "Shuttle", NORMAL, rows(*SHIP_ROWS),
                                       options=[{"gate": ["_SHUTTLE_SINGLE"], "order": 0,
                                                 "size_type": "ShuSmall"},
                                                {"gate": ["_SHUTTLE_DOUBLE"], "order": 1,
                                                 "size_type": "ShtMedium"}])
        tpl[f"Robot|{c}"] = acquired("Robot", c, SENTINEL, "Sentinel", ROBOT,
                                     rows(*SHIP_ROWS, marker="ROBOT_SHIP"),
                                     base=[{"order": 0, "size_type": "RobotLarge"}])
    tpl["Royal|S"] = acquired("Royal", "S", EXOTIC, "Exotic", NORMAL, rows(*SHIP_ROWS),
                              base=[{"order": 0, "size_type": "FgtSmall"}],
                              options=[{"gate": ["_ROYAL"], "order": 1,
                                        "size_type": "RoyMedium"}],
                              sizes={"FgtSmall": SIZES, "RoyMedium": dict(
                                  SIZES, bounds=dict(BOUNDS, small=[6, 5]))})
    tpl["Alien|S"] = acquired("Alien", "S", BIOSHIP, "Living", NORMAL,
                              rows(*SHIP_ROWS, marker="ALIEN_SHIP"),
                              base=[{"order": 1, "size_type": "AlienMedium"}])
    made["assets.ships"] = dict(made.get("assets.ships", {}), **{
        SHUTTLE: {"ship_class": "Shuttle"}, EXOTIC: {"ship_class": "Royal"},
        BIOSHIP: {"ship_class": "Alien"}, SENTINEL: {"ship_class": "Robot"}})
    return made


def data_at(root: Path) -> gamedata.GameData:
    shards = {}
    for name, records in all_tables().items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    shiplooks._CACHE.clear()
    pictures.forget()
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return data_at(tmp_path / "all")


def two_ships():
    return testing.obfuscated(plain_save([ship("Swift"), ship("Keel", seed=0x99)]))


def entry_of(root, slot):
    return node(root, *PSD, "ShipOwnership", slot)


def ids(inv):
    return [str(api.get(t, "Id")) for t in api.items(inv, "Slots")]


# --- what is offered ----------------------------------------------------------------------------

def test_every_type_is_offered_with_the_classes_the_game_gives(data):
    assert fabship.types(data) == ["Fighter", "Shuttle", "Royal", "Alien", "Robot"]
    assert fabship.classes_of(data, "Royal") == ["S"] == fabship.classes_of(data, "Alien")
    assert fabship.classes_of(data, "Robot") == list("CBAS")
    assert not fabship.acquired(data, "Fighter") and fabship.acquired(data, "Shuttle")


def test_the_size_type_follows_the_look_it_shows():
    tpl = all_tables()[fabship.TABLE]["Shuttle|C"]
    assert fabship.size_type(tpl, {}, {"_SHUTTLE_DOUBLE"}) == "ShtMedium"
    assert fabship.size_type(tpl, {}, {"_SHUTTLE_SINGLE"}) == "ShuSmall"
    assert fabship.size_type(tpl, {}, None) == "ShuSmall"      # its look not known: the first
    assert fabship.size_type(all_tables()[fabship.TABLE]["Robot|C"], {}, set()) == "RobotLarge"


# --- the new ship -------------------------------------------------------------------------------

def test_a_new_exotic_is_seed_built_from_a_look_s_seed(data):
    root = two_ships()
    m = shiplooks.model_of(data, EXOTIC)
    edit = fabship.make_acquired(root, 5, "Royal", "S", data, rng=random.Random(2))
    after = applied(root, edit)
    s = shipeditor.read(after, "base", 5, data)
    assert s.model == EXOTIC and s.cls == "S" and s.name == "" and not s.built
    assert any(s.seed in lk.seeds for lk in m.looks)
    custom = node(after, *PSD, "CharacterCustomisationData", 8, "CustomData")
    for f in ("DescriptorGroups", "Colours", "TextureOptions"):
        assert api.items(custom, f) == []
    assert node(after, *PSD, "ShipUsesLegacyColours")[5] is False
    assert node(after, *PSD, "PrimaryShip") == 0
    tech = api.get(entry_of(after, 5), "Inventory_TechOnly")
    assert ids(tech) == ["^SHIPJUMP1", "^LAUNCHER", "^HYPERDRIVE", "^SHIPSHIELD", "^SHIPGUN1"]
    hyper = api.items(tech, "Slots")[2]
    assert (api.get(hyper, "Amount"), api.get(hyper, "MaxAmount")) == (120, 120)   # full
    assert len(api.items(tech, "SpecialSlots")) == 4
    cargo = api.get(entry_of(after, 5), "Inventory_Cargo")
    shown = fabship.shown_names(data, EXOTIC, s.seed)
    assert fabship.size_type(all_tables()[fabship.TABLE]["Royal|S"], {}, shown) == (
        "RoyMedium" if "_ROYAL" in shown else "FgtSmall")
    assert api.get(cargo, "Width") == (6 if "_ROYAL" in shown else 7)
    assert edit.ask == ""                           # Create ship's window is the choice
    assert edit.what == "create a new Exotic ship (S class) in slot 6"


def test_a_new_sentinel_has_its_marker_its_technology_and_its_seed_s_supercharged_slots(data):
    """The game adds a Sentinel's supercharged slots at the first spawn from its
    Resource.Seed, then keeps them as written: a new one gets those positions."""
    root = two_ships()
    edit = fabship.make_acquired(root, 2, "Robot", "B", data, rng=random.Random(1))
    after = applied(root, edit)
    entry = entry_of(after, 2)
    tech = api.get(entry, "Inventory_TechOnly")
    assert ids(tech)[0] == "^LAUNCHER_ROBO" and "^LIFESUP_ROBO" in ids(tech)
    seed = shipeditor.read(after, "base", 2, data).seed
    assert [(api.get(x, "Index", "X"), api.get(x, "Index", "Y"))
            for x in api.items(tech, "SpecialSlots")] == fabship.supercharged(seed, 2)
    assert edit.ask == ""
    for f in ("Inventory", "Inventory_TechOnly", "Inventory_Cargo"):
        stats = [(str(api.get(r, "BaseStatID")), api.get(r, "Value"))
                 for r in api.items(api.get(entry, f), "BaseStatValues")]
        assert stats[-1] == ("^ROBOT_SHIP", 1.0)
    assert shipeditor.read(after, "base", 2, data).kind_type == "Robot"


def test_a_new_living_ship_is_s_class_and_its_slots_fixed(data):
    root = two_ships()
    after = applied(root, fabship.make_acquired(root, 3, "Alien", "S", data,
                                                rng=random.Random(5)))
    entry = entry_of(after, 3)
    assert len(api.items(api.get(entry, "Inventory"), "ValidSlotIndices")) == 36
    assert len(api.items(api.get(entry, "Inventory_TechOnly"), "ValidSlotIndices")) == 30
    marks = [str(api.get(r, "BaseStatID")) for r in api.items(api.get(entry, "Inventory"),
                                                               "BaseStatValues")]
    assert marks[3] == "^ALIEN_SHIP"
    with pytest.raises(EditError, match="no template"):
        fabship.make_acquired(root, 4, "Alien", "B", data)


def test_a_shuttle_s_seed_is_any_free_seed_and_a_full_slot_is_refused(data):
    root = two_ships()
    edit = fabship.make_acquired(root, 4, "Shuttle", "C", data, rng=random.Random(9))
    s = shipeditor.read(applied(root, edit), "base", 4, data)
    assert s.model == SHUTTLE and s.seed not in (0x51, 0x99) and s.cls == "C"
    with pytest.raises(EditError, match="holds a ship"):
        fabship.make_acquired(root, 1, "Shuttle", "C", data)


# --- the page -----------------------------------------------------------------------------------

@pytest.fixture
def all_window(tmp_path):
    from nms_savecraft import config
    root = editor_data(tmp_path / "nmsdata")
    tables = all_tables()
    for build in ("100", "200"):
        at = root / "sets" / build / "set.json"
        meta = json.loads(at.read_text(encoding="utf-8"))
        for name in ("rules.fabricator_parts", "items.customisation", fabship.TABLE,
                     fabship.COLOURS, shiplooks.TABLE, "assets.ships"):
            shard = f"tables/{name}/{build}all.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": tables[name]}),
                                      encoding="utf-8")
            meta["tables"][name] = {"shards": [shard]}
        at.write_text(json.dumps(meta), encoding="utf-8")
    shiplooks._CACHE.clear()
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain_save([ship("Swift", seed=0x1)], name="Main"),
                             name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(root)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)
            pictures.forget()
            shiplooks._CACHE.clear()


def test_create_a_sentinel_from_its_window_then_its_editor_opens(all_window, monkeypatch):
    from nms_savecraft.gui import pages_shipslots
    page = _page(all_window)
    asked, opened, said = [], [], []
    monkeypatch.setattr(pages_shipslots, "ask_create",
                        lambda app, data, kinds: asked.append(kinds) or ("Robot", "B", False))
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: said.append(text) or True)
    monkeypatch.setattr(editship, "open_editor",
                        lambda app, place, s, name, data, reads=(): opened.append(s))
    cmd = next(c for label, c, on in page.menu_entries(6) if label == "Create ship...")
    with testing.game_closed():
        cmd()
    assert asked == [["Fighter", "Shuttle", "Royal", "Alien", "Robot"]]
    assert len(all_window.held) == 1 and said == []     # no question after the window
    assert all_window.held.changes[0].what == "create a new Sentinel ship (B class) in slot 7"
    assert len(opened) == 1 and opened[0].slot == 6 and opened[0].kind_type == "Robot"


# --- checked against real ships (2026-12-09) ----------------------------------------------------
# Derived numbers only, no save file: ships the game gave in real saves, read once from
# vault backups (read only). Their supercharged slots and the stat roll come from
# Resource.Seed (the slot counts and cells from a seed a save does not keep, so not compared).
ROWS_ROYAL_S = {
    "SHIP_DAMAGE": (50.0, 75.0),
    "SHIP_SHIELD": (70.0, 90.0),
    "SHIP_HYPERDRIVE": (75.0, 95.0),
    "SHIP_AGILE": (40.0, 50.0),
}
ROWS_ROBOT_S = {
    "SHIP_DAMAGE": (60.0, 80.0),
    "SHIP_SHIELD": (20.0, 35.0),
    "SHIP_HYPERDRIVE": (5.0, 10.0),
    "SHIP_AGILE": (40.0, 50.0),
    "ROBOT_SHIP": (1.0, 1.0),
}
ROWS_SHUTTLE_B = {
    "SHIP_DAMAGE": (3.0, 8.0),
    "SHIP_SHIELD": (3.0, 8.0),
    "SHIP_HYPERDRIVE": (3.0, 8.0),
    "SHIP_AGILE": (3.0, 5.0),
}
ROWS_SHUTTLE_C = {
    "SHIP_DAMAGE": (0.0, 0.0),
    "SHIP_SHIELD": (0.0, 0.0),
    "SHIP_HYPERDRIVE": (0.0, 0.0),
    "SHIP_AGILE": (0.0, 0.0),
}
ROWS_ROBOT_A = {
    "SHIP_DAMAGE": (50.0, 75.0),
    "SHIP_SHIELD": (12.0, 20.0),
    "SHIP_HYPERDRIVE": (3.0, 10.0),
    "SHIP_AGILE": (20.0, 30.0),
    "ROBOT_SHIP": (1.0, 1.0),
}
ROWS_ALIEN_S = {
    "SHIP_DAMAGE": (50.0, 75.0),
    "SHIP_SHIELD": (15.0, 38.0),
    "SHIP_HYPERDRIVE": (75.0, 95.0),
    "ALIEN_SHIP": (1.0, 1.0),
    "SHIP_AGILE": (10.0, 15.0),
}
ROWS_SHUTTLE_A = {
    "SHIP_DAMAGE": (8.0, 15.0),
    "SHIP_SHIELD": (8.0, 15.0),
    "SHIP_HYPERDRIVE": (8.0, 15.0),
    "SHIP_AGILE": (8.0, 15.0),
}
#: (seed, class, the stat rows, the stats its cargo holds, its supercharged slots or None
#: where the game took another seed: every Sentinel ship, and Exotics older or edited)
REAL_SHIPS = [
    (0x29273A60A2D0A13C, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 74.935), ("SHIP_SHIELD", 80.0317), ("SHIP_HYPERDRIVE", 80.0036),
      ("SHIP_AGILE", 42.979)],
     [(9, 1), (2, 0), (8, 1), (4, 2)]),
    (0x0383A63D98F1F39A, "S", ROWS_ROBOT_S,
     [("SHIP_DAMAGE", 72.6943), ("SHIP_SHIELD", 22.2554), ("SHIP_HYPERDRIVE", 5.5179),
      ("SHIP_AGILE", 42.7909), ("ROBOT_SHIP", 1.0)],
     None),
    (0x1FCB73BB1E12A9DC, "B", ROWS_SHUTTLE_B,
     [("SHIP_DAMAGE", 4.7409), ("SHIP_SHIELD", 6.7293), ("SHIP_HYPERDRIVE", 4.2313),
      ("SHIP_AGILE", 4.0503)],
     [(3, 2), (2, 1)]),
    (0x00000016A2EAD860, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 70.9727), ("SHIP_SHIELD", 88.1062), ("SHIP_HYPERDRIVE", 93.7754),
      ("SHIP_AGILE", 48.7026)],
     [(8, 2), (9, 2), (4, 0), (9, 0)]),
    (0xF6FC9FC53558D733, "B", ROWS_SHUTTLE_B,
     [("SHIP_DAMAGE", 3.7553), ("SHIP_SHIELD", 4.0413), ("SHIP_HYPERDRIVE", 5.0677),
      ("SHIP_AGILE", 3.9822)],
     [(1, 0), (4, 1)]),
    (0xBF289C2BCAC7D81F, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 74.7104), ("SHIP_SHIELD", 71.2153), ("SHIP_HYPERDRIVE", 77.7431),
      ("SHIP_AGILE", 47.629)],
     None),
    (0xB5234B65F7625DAE, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(6, 2)]),
    (0x3ADA8067A8706014, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(7, 2)]),
    (0xB5E8F8AF4AB74840, "S", ROWS_ROBOT_S,
     [("SHIP_DAMAGE", 74.5435), ("SHIP_SHIELD", 26.1987), ("SHIP_HYPERDRIVE", 5.4107),
      ("SHIP_AGILE", 42.9358), ("ROBOT_SHIP", 1.0)],
     None),
    (0xCA7BEE888FE45411, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 74.638), ("SHIP_SHIELD", 80.8145), ("SHIP_HYPERDRIVE", 82.3199),
      ("SHIP_AGILE", 45.3878)],
     None),
    (0x000000009A9D0751, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 74.8117), ("SHIP_SHIELD", 82.0033), ("SHIP_HYPERDRIVE", 77.1895),
      ("SHIP_AGILE", 47.7878)],
     None),
    (0xC56D6DA0CF0B4A04, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 61.2969), ("SHIP_SHIELD", 70.4564), ("SHIP_HYPERDRIVE", 92.7734),
      ("SHIP_AGILE", 46.9891)],
     None),
    (0xC56D6DA0CF0B4AA4, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 74.8449), ("SHIP_SHIELD", 74.8326), ("SHIP_HYPERDRIVE", 89.6553),
      ("SHIP_AGILE", 45.3281)],
     None),
    (0x22C72063C3DF8DAD, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 54.5222), ("SHIP_SHIELD", 88.5567), ("SHIP_HYPERDRIVE", 75.2964),
      ("SHIP_AGILE", 42.9839)],
     [(1, 2), (0, 0), (1, 0), (7, 0)]),
    (0xBC388F5347A7BA98, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 50.3026), ("SHIP_SHIELD", 85.1777), ("SHIP_HYPERDRIVE", 89.8378),
      ("SHIP_AGILE", 44.5525)],
     [(0, 2), (7, 1), (8, 0), (2, 2)]),
    (0x9E7AEA7771CC23A4, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 66.328), ("SHIP_SHIELD", 76.2297), ("SHIP_HYPERDRIVE", 85.4963),
      ("SHIP_AGILE", 46.6518)],
     None),
    (0xD328B2FC130D1052, "A", ROWS_ROBOT_A,
     [("SHIP_DAMAGE", 55.1643), ("SHIP_SHIELD", 19.4797), ("SHIP_HYPERDRIVE", 8.564),
      ("SHIP_AGILE", 20.8979), ("ROBOT_SHIP", 1.0)],
     None),
    (0xA9094FCDE6211D0A, "A", ROWS_ROBOT_A,
     [("SHIP_DAMAGE", 70.9636), ("SHIP_SHIELD", 13.7657), ("SHIP_HYPERDRIVE", 5.8715),
      ("SHIP_AGILE", 20.2913), ("ROBOT_SHIP", 1.0)],
     None),
    (0xA06348C1377E3740, "S", ROWS_ROBOT_S,
     [("SHIP_DAMAGE", 60.6111), ("SHIP_SHIELD", 30.4965), ("SHIP_HYPERDRIVE", 9.5663),
      ("SHIP_AGILE", 45.8321), ("ROBOT_SHIP", 1.0)],
     None),
    (0x8D823F7A1910BB1C, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(4, 0)]),
    (0x007E4E628591DA41, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(9, 1)]),
    (0x3F49D31FDA90D716, "B", ROWS_SHUTTLE_B,
     [("SHIP_DAMAGE", 3.0758), ("SHIP_SHIELD", 5.619), ("SHIP_HYPERDRIVE", 5.6018),
      ("SHIP_AGILE", 4.8996)],
     [(0, 1), (5, 2)]),
    (0xD2DC9F78F4D1397F, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 56.9072), ("SHIP_SHIELD", 82.5953), ("SHIP_HYPERDRIVE", 75.7101),
      ("SHIP_AGILE", 41.8316)],
     [(2, 1), (0, 0), (4, 2), (3, 1)]),
    (0x3D9A74FCE94ABD5D, "S", ROWS_ROBOT_S,
     [("SHIP_DAMAGE", 64.4948), ("SHIP_SHIELD", 29.3918), ("SHIP_HYPERDRIVE", 6.2245),
      ("SHIP_AGILE", 44.0507), ("ROBOT_SHIP", 1.0)],
     None),
    (0x97E1B7AA0B31067B, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 50.3852), ("SHIP_SHIELD", 89.6397), ("SHIP_HYPERDRIVE", 78.7884),
      ("SHIP_AGILE", 43.415)],
     [(0, 2), (1, 1), (4, 2), (9, 2)]),
    (0x8722C197589F585E, "S", ROWS_ALIEN_S,
     [("SHIP_DAMAGE", 66.0212), ("SHIP_SHIELD", 19.6156), ("SHIP_HYPERDRIVE", 85.1987),
      ("ALIEN_SHIP", 1.0), ("SHIP_AGILE", 12.91)],
     [(6, 0), (5, 1), (5, 2), (7, 1)]),
    (0x0EE2D5463E26B93B, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 57.9861), ("SHIP_SHIELD", 89.062), ("SHIP_HYPERDRIVE", 93.5392),
      ("SHIP_AGILE", 42.7024)],
     [(3, 2), (9, 0), (3, 1), (0, 2)]),
    (0x81FCC9E2C2F17047, "S", ROWS_ALIEN_S,
     [("SHIP_DAMAGE", 57.9183), ("SHIP_SHIELD", 19.6155), ("SHIP_HYPERDRIVE", 88.9714),
      ("ALIEN_SHIP", 1.0), ("SHIP_AGILE", 11.3333)],
     [(3, 0), (6, 0), (2, 2), (4, 1)]),
    (0x23956107014F5E43, "S", ROWS_ALIEN_S,
     [("SHIP_DAMAGE", 54.0266), ("SHIP_SHIELD", 19.6147), ("SHIP_HYPERDRIVE", 76.2862),
      ("ALIEN_SHIP", 1.0), ("SHIP_AGILE", 10.4414)],
     [(1, 0), (0, 2), (1, 2), (1, 1)]),
    (0x4270E4BCA7042EC8, "A", ROWS_SHUTTLE_A,
     [("SHIP_DAMAGE", 11.7937), ("SHIP_SHIELD", 12.5622), ("SHIP_HYPERDRIVE", 13.013),
      ("SHIP_AGILE", 9.5052)],
     [(5, 1), (7, 0), (3, 1)]),
    (0x478DFBDED2FCDAB6, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 53.9715), ("SHIP_SHIELD", 75.3716), ("SHIP_HYPERDRIVE", 92.504),
      ("SHIP_AGILE", 40.8089)],
     [(1, 0), (8, 0), (9, 2), (0, 1)]),
    (0xE8A156C4C75A7543, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(7, 0)]),
    (0x0000003006F92CDC, "C", ROWS_SHUTTLE_C,
     [("SHIP_DAMAGE", 0.0), ("SHIP_SHIELD", 0.0), ("SHIP_HYPERDRIVE", 0.0), ("SHIP_AGILE", 0.0)],
     [(7, 2)]),
    (0xC461BB46DB77E32D, "S", ROWS_ROYAL_S,
     [("SHIP_DAMAGE", 70.6741), ("SHIP_SHIELD", 73.0074), ("SHIP_HYPERDRIVE", 80.7542),
      ("SHIP_AGILE", 44.0567)],
     [(8, 0), (2, 1), (0, 0), (7, 0)]),
    (0x8AFBFC470983047A, "S", ROWS_ROBOT_S,
     [("SHIP_DAMAGE", 61.788), ("SHIP_SHIELD", 30.9307), ("SHIP_HYPERDRIVE", 5.5428),
      ("SHIP_AGILE", 46.9616), ("ROBOT_SHIP", 1.0)],
     None),
]


@pytest.mark.parametrize("seed, cls, rows_, saved, charged", REAL_SHIPS)
def test_real_ships_supercharged_slots_and_roll_come_from_their_seed(seed, cls, rows_, saved,
                                                                     charged):
    tpl = {"stats": [{"id": k, "min": lo, "max": hi} for k, (lo, hi) in rows_.items()]}
    got = dict(fabship.stats(tpl, seed))
    assert all(abs(got[k] - v) < 1e-3 for k, v in saved)
    if charged is not None:
        assert fabship.supercharged(seed, "CBAS".index(cls) + 1) == charged
