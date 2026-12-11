"""Fabricate a ship... on an empty slot (random parts, to change from there), and the
colours a ship made a Fabricator ship gets. nmsdata 1.29.0
``rules.fabricator_ship_template``: the record, the size type from the parts, counts, grids,
cells, supercharged slots, the Always technology, the cargo and the look entry; groups with an
empty Colours list show a fixed no-seed palette. Made-up data in temp folders."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabparts, fabship, gamedata, pictures, shipeditor, upgrades
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, editship

from .test_fabparts import tables
from .test_gui import close, open_app, pump
from .test_pictures import _picture_set
from .test_ship_editor import (FIGHTER, PSD, S_FIGHTER, add_palettes, applied, node, plain_save,
                               ship, wanted)
from .test_ship_editor_gui import editor_data
from .test_shipslots_page import _page

CLASSES = "CBAS"
BOUNDS = {"small": [7, 5], "standard": [10, 5], "large": [10, 12]}
TECH_BOUNDS = {"small": [7, 3], "standard": [10, 3], "large": [10, 6]}
ALWAYS = [{"id": "SHIPJUMP1", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "LAUNCHER", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "HYPERDRIVE", "amount": 0, "max_amount": 120, "chargeable": True},
          {"id": "SHIPSHIELD", "amount": 200, "max_amount": 200, "chargeable": True},
          {"id": "SHIPGUN1", "amount": -1, "max_amount": 100, "chargeable": False}]


def _inventory(cls, group, cargo=False):
    return {"BaseStatValues": None, "Class": {"InventoryClass": cls}, "Height": None,
            "IsCool": False, "Name": "", "NumSlotsFromTech": 0, "Slots": [] if cargo else None,
            "SpecialSlots": [] if cargo else None,
            "StackSizeGroup": {"InventoryStackSizeGroup": group},
            "ValidSlotIndices": [] if cargo else None, "Version": 1, "Width": None}


def template(cls):
    """A Fighter's record as nmsdata 1.29.0 gives it, for the made-up parts."""
    inv = dict(_inventory(cls, "Ship"), Slots=[], SpecialSlots=[])
    return {
        "type": "Fighter", "class": cls, "enabled": True, "model": FIGHTER,
        "save": {"Direction": [0.0, 0.0, 0.0, -1.0], "Inventory": inv,
                 "InventoryLayout": {"Level": 1, "Seed": [True, "0x1"], "Slots": 10},
                 "Inventory_Cargo": _inventory(cls, "ShipCargo", cargo=True),
                 "Inventory_TechOnly": _inventory(cls, "Default"), "Location": 0, "Name": "",
                 "Position": [0.0, 0.0, 0.0, -1.0],
                 "Resource": {"AltId": "", "Filename": FIGHTER,
                              "ProceduralTexture": {"Samplers": []}, "Seed": None},
                 "VehicleCargo": []},
        "size_type": {"default": "SciSmall", "base": [], "parts": {
            "FIGHTER_COCKPIT": {"FIGHT_COCKAA": {"order": 0, "size_type": "FgtSmall"},
                                "FIGHT_COCKAB": {"order": 0, "size_type": "FgtSmall"}},
            "FIGHTER_WINGS": {"FIGHT_WINGKBA": {"order": 5, "size_type": "FgtLarge"}}}},
        "size_types": {
            "FgtSmall": {"general": [24, 28], "technology": [14, 19], "cargo": [0, 0],
                         "bounds": BOUNDS, "tech_bounds": TECH_BOUNDS},
            "FgtLarge": {"general": [30, 38], "technology": [19, 30], "cargo": [0, 0],
                         "bounds": BOUNDS, "tech_bounds": TECH_BOUNDS}},
        "stats": [{"id": sid, "min": lo, "max": hi} for sid, lo, hi in S_FIGHTER],
        "supercharged": {"count": CLASSES.index(cls) + 1, "max_index": [9, 2],
                         "max_special": 4, "size_type": "FgtMedium"},
        "tech": {"always": ALWAYS},
        "look": {"save": {"CustomData": {"BoneScales": [], "Colours": None,
                                         "DescriptorGroups": None, "PaletteID": None,
                                         "Scale": 1.0, "TextureOptions": None},
                          "SelectedPreset": "^"}, "texture_group": "SHIP_FIGHT"},
        "legacy_colours": False,
    }


def fab_tables() -> dict:
    made = tables()
    made[fabship.TABLE] = {f"Fighter|{c}": template(c) for c in CLASSES}
    made[fabship.TABLE]["globals"] = {"class_index": {c: i for i, c in enumerate(CLASSES)}}
    made[fabship.COLOURS] = {"Fighter|PANELS": {
        "slots": [["Undercoat", "Primary"], ["Paint", "Primary"], ["Paint", "Alternative3"]],
        "defaults": [9, 0, 15], "palette_id": "", "enabled": True, "texture_group": "SHIP_FIGHT"}}
    return made


def fab_data(root: Path, pictured: bool = True) -> gamedata.GameData:
    shards = {}
    for name, records in fab_tables().items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    if pictured:
        _picture_set(root / "pictures" / "200")
        add_palettes(root / "pictures" / "200")
    pictures.forget()
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    made = fab_data(tmp_path / "nmsdata")
    yield made
    pictures.forget()


PARTS = {"FIGHTER_COCKPIT": "FIGHT_COCKAB", "FIGHTER_CORE": "SHIP_CORE_A",
         "FIGHTER_ENGINES": "FIGHT_ENGIC", "FIGHTER_WINGS": "FIGHT_WINGKBA"}
SEED = 0x1234567890ABCDEF


def two_ships():
    """Slot 0 and 1 hold ships, 2 to 11 are empty, slot 0 the current ship."""
    return testing.obfuscated(plain_save([ship("Swift"), ship("Keel", seed=0x99)]))


# --- the rules ----------------------------------------------------------------------------------

def test_the_generator_is_the_stat_roll_s_drawing_whole_numbers():
    for seed in (1, SEED, 0xFFFFFFFF00000000):
        g, r = fabship.Gen(seed), upgrades.Rng(seed)
        for _ in range(5):
            assert abs(g.draw() * 2.0 ** -32 - r.next()) < 1e-6
    assert all(0 <= fabship.Gen(s).pick(7) < 7 for s in range(1, 200))


def test_the_size_type_is_the_highest_order_among_the_parts_else_the_default():
    tpl = template("S")
    assert fabship.size_type(tpl, PARTS) == "FgtLarge"
    assert fabship.size_type(tpl, dict(PARTS, FIGHTER_WINGS="FIGHT_WINGG")) == "FgtSmall"
    assert fabship.size_type(tpl, {"FIGHTER_WINGS": "FIGHT_WINGG"}) == "SciSmall"


def test_counts_grids_and_cells_follow_the_seed_within_their_rules():
    for seed in range(1, 300, 7):
        n = fabship.count(seed * 0x9E3779B97F4A7C15 & (2 ** 64 - 1) or 1, 24, 28)
        assert 24 <= n <= 28
    assert fabship.grid(35, BOUNDS) == (7, 5) and fabship.grid(36, BOUNDS) == (10, 5)
    assert fabship.grid(51, BOUNDS) == (10, 12) and fabship.grid(21, TECH_BOUNDS) == (7, 3)
    assert fabship.grid(22, TECH_BOUNDS) == (10, 3)
    for seed in (1, 77, SEED):
        for n, (w, h) in ((24, (7, 5)), (38, (10, 5)), (14, (7, 3)), (30, (10, 3))):
            for cells in (fabship.cells_general(seed, n, w, h),
                          fabship.cells_tech(seed, n, w, h)):
                assert len(cells) >= n and len(set(cells)) == len(cells)
                assert all(0 <= x < w and 0 <= y < h for x, y in cells)
                assert cells == sorted(cells, key=lambda c: (c[1], c[0]))   # row by row


def test_supercharged_slots_are_drawn_apart_and_not_limited_to_the_grid():
    got = fabship.supercharged(SEED, 4)
    assert len(set(got)) == 4 and all(0 <= x <= 9 and 0 <= y <= 2 for x, y in got)
    assert got == fabship.supercharged(SEED, 4)


# --- the new ship -------------------------------------------------------------------------------

def test_a_new_fighter_goes_into_the_slot_right_clicked_as_the_fabricator_makes_it(data):
    root = two_ships()
    edit = fabship.make(root, 7, "Fighter", PARTS, data, seed=SEED, option="PANELS")
    after = applied(root, edit)
    s = shipeditor.read(after, "base", 7, data)
    assert s.model == FIGHTER and s.seed == SEED and s.name == "" and s.cls == "A"
    assert s.built and s.groups == ("^FIGHT_COCKAB", "^FIGHT_ENGIC", "^FIGHT_WINGKBA")
    assert shipeditor.ship_parts(s, data) == PARTS
    assert node(after, *PSD, "ShipOwnership", 2) == node(root, *PSD, "ShipOwnership", 2)
    assert node(after, *PSD, "PrimaryShip") == 0                 # not made the current ship
    assert node(after, *PSD, "ShipUsesLegacyColours")[7] is False
    entry = node(after, *PSD, "ShipOwnership", 7)
    inv = api.get(entry, "Inventory")
    tech = api.get(entry, "Inventory_TechOnly")
    cargo = api.get(entry, "Inventory_Cargo")
    rolled = [(api.get(r, "BaseStatID"), api.get(r, "Value"))
              for r in api.items(inv, "BaseStatValues")]
    assert rolled == [(f"^{sid}", v) for sid, v in fabship.stats(template("A"), SEED)]
    for other in (tech, cargo):            # the same roll on all three
        assert [(api.get(r, "BaseStatID"), api.get(r, "Value"))
                for r in api.items(other, "BaseStatValues")] == rolled
    n = fabship.count(SEED, 30, 38)        # FgtLarge: the wing's
    assert len(api.items(inv, "ValidSlotIndices")) >= n
    cells = [(api.get(c, "X"), api.get(c, "Y")) for c in api.items(tech, "ValidSlotIndices")]
    held = [(api.get(i, "Id"), api.get(i, "Index", "X"), api.get(i, "Index", "Y"))
            for i in api.items(tech, "Slots")]
    assert [h[0] for h in held] == ["^SHIPJUMP1", "^LAUNCHER", "^HYPERDRIVE", "^SHIPSHIELD",
                                    "^SHIPGUN1"]
    assert [(x, y) for _i, x, y in held] == cells[:5]             # the first free cells
    assert len(api.items(tech, "SpecialSlots")) == 3              # A class
    assert api.items(cargo, "ValidSlotIndices") == [] and api.get(cargo, "Width") == 7
    custom = node(after, *PSD, "CharacterCustomisationData", 18, "CustomData")   # slot 8
    assert [api.get(t, "TextureOptionName") for t in api.items(custom, "TextureOptions")] == [
        "^PANELS"]
    assert len(api.items(custom, "Colours")) == 3 and api.get(custom, "Scale") == 1.0
    assert edit.what == "create a new Fabricator Fighter (A class) in slot 8"


def test_a_full_slot_missing_parts_or_no_template_are_refused(data, tmp_path):
    root = two_ships()
    with pytest.raises(EditError, match="holds a ship"):
        fabship.make(root, 1, "Fighter", PARTS, data, seed=SEED)
    with pytest.raises(EditError, match="Every slot needs a part"):
        fabship.make(root, 5, "Fighter", {"FIGHTER_CORE": "SHIP_CORE_S"}, data)
    plain = gamedata.GameData  # noqa: F841 - the older game data below
    from .test_fabparts import game_data as older
    old = older(tmp_path / "old")
    assert fabship.types(old) == [] and "1.29.0" in fabship.why_not(old)
    assert fabship.types(data) == ["Fighter"] and fabship.why_not(data) == ""


def test_random_parts_make_a_ship_the_editor_reads_and_rolls_again(data):
    root = two_ships()
    chosen = fabparts.random_parts(fabparts.slots_of(data, "Fighter"), rng=random.Random(4))
    after = applied(root, fabship.make(root, 4, "Fighter", chosen, data, rng=random.Random(4)))
    s = shipeditor.read(after, "base", 4, data)
    assert s.built and shipeditor.parts_why(s, data) == "" and s.seed not in (None, 0x51, 0x99)


# --- the colours a ship made a Fabricator ship gets -----------------------------------------------

def test_made_a_fabricator_ship_its_seed_colours_are_written(data):
    root = testing.obfuscated(plain_save([ship()]))
    s = shipeditor.read(root, "base", 0, data)
    full = dict(PARTS, FIGHTER_CORE="SHIP_CORE_S")
    edit = shipeditor.edit(root, s, wanted(s, parts=full), data=data)
    after = applied(root, edit)
    colours = api.items(node(after, *PSD, "CharacterCustomisationData", 3, "CustomData"),
                        "Colours")
    table = shipeditor.seed_colours(data, s.seed, s.legacy)
    assert len(colours) == len(table) * 5
    assert shipeditor.SEED_COLOURS in edit.ask


def test_its_own_colours_stay_and_without_pictures_it_says_so(tmp_path):
    bare = fab_data(tmp_path / "bare", pictured=False)
    root = testing.obfuscated(plain_save([ship()]))
    s = shipeditor.read(root, "base", 0, bare)
    edit = shipeditor.edit(root, s, wanted(s, parts=dict(PARTS, FIGHTER_CORE="SHIP_CORE_S")),
                           data=bare)
    assert shipeditor.FIXED_COLOURS in edit.ask
    assert [c.where[-1] for c in edit.changes] == ["DescriptorGroups", "TextureOptions"]


# --- the page -----------------------------------------------------------------------------------

@pytest.fixture
def fab_window(tmp_path):
    from nms_savecraft import config
    root = editor_data(tmp_path / "nmsdata")
    for build in ("100", "200"):
        at = root / "sets" / build / "set.json"
        meta = json.loads(at.read_text(encoding="utf-8"))
        for name in ("rules.fabricator_parts", "items.customisation", fabship.TABLE,
                     fabship.COLOURS):
            shard = f"tables/{name}/{build}fab.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name,
                                                  "records": fab_tables()[name]}),
                                      encoding="utf-8")
            meta["tables"][name] = {"shards": [shard]}
        at.write_text(json.dumps(meta), encoding="utf-8")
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


def test_create_ship_fabricated_holds_one_in_the_slot_then_opens_its_editor(fab_window,
                                                                          monkeypatch):
    from nms_savecraft.gui import pages_shipslots
    page = _page(fab_window)
    asked, opened, said = [], [], []
    monkeypatch.setattr(pages_shipslots, "ask_create",
                        lambda app, data, kinds: asked.append(kinds) or ("Fighter", "A", True))
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: said.append(a) or True)
    monkeypatch.setattr(editship, "open_editor",
                        lambda app, place, s, name, data, reads=(): opened.append(s))
    entries = {label: (cmd, on) for label, cmd, on in page.menu_entries(6)}
    cmd, on = entries["Create ship..."]
    assert on is True
    with testing.game_closed():
        cmd()
    assert asked == [["Fighter"]] and said == []    # no question after the window
    assert len(fab_window.held) == 1
    assert fab_window.held.changes[0].what == "create a new Fabricator Fighter (A class) in slot 7"
    assert len(opened) == 1 and opened[0].slot == 6 and opened[0].built


# --- checked against real ships (2026-12-09) ----------------------------------------------------
# Derived numbers only, no save file: Fabricator-built ships from real saves, read once from
# vault backups (read only), each rebuilt from its seed. UNTOUCHED: grids, every cell and the
# supercharged slots exactly as the game wrote them. GROWN: slots bought since, so only the
# supercharged slots and the stat roll are the game's first ones.
#: (seed, size type, (general count range, technology count range), (Width, Height, tech Width,
#: tech Height), general cells, technology cells, supercharged)
UNTOUCHED = [
    (0xC4EFA65D83830298, "DrpSmall", ((30, 36), (12, 18)),
     (8, 5, 7, 3),
     [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (0, 1), (1, 1), (2, 1), (3, 1),
      (4, 1), (5, 1), (6, 1), (7, 1), (0, 2), (1, 2), (4, 2), (5, 2), (6, 2), (7, 2), (1, 3),
      (2, 3), (3, 3), (4, 3), (5, 3), (0, 4), (1, 4), (3, 4), (4, 4), (6, 4), (7, 4)],
     [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (3, 2),
      (4, 2), (5, 2), (6, 2)],
     [(4, 0), (9, 0), (4, 2), (6, 2)]),
    (0x1E4ED63FBC58EEF2, "DrpSmall", ((30, 36), (12, 18)),
     (8, 5, 7, 3),
     [(0, 0), (1, 0), (2, 0), (5, 0), (6, 0), (7, 0), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1),
      (6, 1), (2, 2), (3, 2), (4, 2), (5, 2), (6, 2), (7, 2), (1, 3), (2, 3), (3, 3), (4, 3),
      (6, 3), (7, 3), (0, 4), (1, 4), (2, 4), (3, 4), (4, 4), (6, 4), (7, 4)],
     [(1, 0), (2, 0), (0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (0, 2), (1, 2), (2, 2),
      (3, 2), (4, 2)],
     [(2, 0), (7, 1), (4, 0), (0, 1)]),
    (0xCECEA6DB142AB581, "FgtLarge", ((30, 38), (19, 30)),
     (10, 5, 10, 3),
     [(0, 0), (1, 0), (2, 0), (3, 0), (5, 0), (6, 0), (7, 0), (8, 0), (0, 1), (1, 1), (2, 1),
      (3, 1), (6, 1), (7, 1), (8, 1), (9, 1), (0, 2), (1, 2), (2, 2), (3, 2), (4, 2), (7, 2),
      (8, 2), (0, 3), (1, 3), (3, 3), (4, 3), (5, 3), (6, 3), (7, 3), (2, 4), (3, 4), (5, 4),
      (6, 4), (7, 4), (8, 4), (9, 4)],
     [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (7, 0), (8, 0), (9, 0), (0, 1),
      (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 1), (8, 1), (9, 1), (1, 2), (2, 2),
      (3, 2), (4, 2), (5, 2), (6, 2), (7, 2), (8, 2), (9, 2)],
     [(8, 2), (1, 1), (2, 2), (0, 0)]),
]
#: The S-class Fighter's stat rows (ShipBaseStatsData, 7.16).
FIGHTER_S_ROWS = {"SHIP_DAMAGE": (70.0, 90.0), "SHIP_SHIELD": (24.0, 38.0),
                  "SHIP_HYPERDRIVE": (0.0, 0.0), "SHIP_AGILE": (35.0, 45.0)}
#: (seed, the stat rows {id: (min, max)}, the stats as saved, the supercharged slots)
GROWN = [
    (0xFC173DE21B06D6E9, FIGHTER_S_ROWS,
     [("SHIP_DAMAGE", 88.9572), ("SHIP_SHIELD", 24.3219), ("SHIP_HYPERDRIVE", 0.0),
      ("SHIP_AGILE", 44.6588)],
     [(9, 0), (1, 2), (0, 0), (2, 2)]),
    (0x518EE87C4AC4E309, FIGHTER_S_ROWS,
     [("SHIP_DAMAGE", 74.0642), ("SHIP_SHIELD", 29.6251), ("SHIP_HYPERDRIVE", 0.0),
      ("SHIP_AGILE", 43.0571)],
     [(2, 1), (5, 2), (8, 0), (4, 0)]),
    (0xA547AB958C97E439, FIGHTER_S_ROWS,
     [("SHIP_DAMAGE", 74.2231), ("SHIP_SHIELD", 37.9762), ("SHIP_HYPERDRIVE", 0.0),
      ("SHIP_AGILE", 40.1194)],
     [(2, 2), (2, 1), (6, 0), (1, 1)]),
]
BOUNDS_OF = {"small": [7, 5], "standard": [10, 5], "large": [10, 12]}
HAULER_BOUNDS = {"small": [8, 5], "standard": [10, 5], "large": [10, 12]}


@pytest.mark.parametrize("seed, size_type, counts, grids, general, tech, charged", UNTOUCHED)
def test_untouched_real_ships_are_rebuilt_cell_for_cell(seed, size_type, counts, grids, general,
                                                        tech, charged):
    bounds = HAULER_BOUNDS if size_type == "DrpSmall" else BOUNDS_OF
    n_gen, n_tech = fabship.count(seed, *counts[0]), fabship.count(seed, *counts[1])
    gw, gh = fabship.grid(n_gen, bounds)
    tw, th = fabship.grid(n_tech, TECH_BOUNDS)
    assert (gw, gh, tw, th) == grids
    assert fabship.cells_general(seed, n_gen, gw, gh) == general
    assert fabship.cells_tech(seed, n_tech, tw, th) == tech
    assert fabship.supercharged(seed, 4) == charged


@pytest.mark.parametrize("seed, rows, saved, charged", GROWN)
def test_grown_real_ships_keep_their_rolled_stats_and_supercharged_slots(seed, rows, saved,
                                                                        charged):
    tpl = {"stats": [{"id": k, "min": lo, "max": hi} for k, (lo, hi) in rows.items()]}
    got = dict(fabship.stats(tpl, seed))
    assert all(abs(got[k] - v) < 1e-3 for k, v in saved if k in got)
    assert fabship.supercharged(seed, 4) == charged
