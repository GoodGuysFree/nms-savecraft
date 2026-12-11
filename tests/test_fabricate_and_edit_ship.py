"""Edit ship and Fabricate, each check as a test: every type in
Fabricate a ship..., no stat notes and a value below its seed's roll written as the roll, a
Paint list, a Fabricator ship keeping its parts on another Fabricator type, a class and a type
together (Living with S), the palette's own colours for a snapped ship, the class following
the reactor core. Made-up data in temp folders (and the real type list when the unpacked game
data folder is set with NMS_SAVECRAFT_TEST_GAMEDATA, read only)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabship, gamedata, pictures, shipeditor, shiplooks
from nms_savecraft.gui import editship

from .test_fabparts import built
from .test_gui import fire
from .test_pictures import _picture_set
from .test_ship_editor import (FIGHTER, HAULER, PSD, add_palettes, applied, look, node,
                               plain_save, ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture
from .test_ship_kind import BIOSHIP
from .test_ship_kind import game_data as kind_data
from .test_fabship import fab_tables
from .gamedata_env import GAMEDATA

REAL = GAMEDATA
STEALTH = {"slots": [["Undercoat", "Primary"], ["Paint", "Primary"], ["Paint", "Alternative3"]],
           "defaults": [1, 0, 1], "palette_id": "SHIP_METALLIC", "enabled": True,
           "texture_group": "SHIP_FIGHT", "label": "Stealth Paint", "option_index": 2,
           "unlock": "EXPD_SHIPMAT13", "unlock_needed_to_render": False}


def round_tables() -> dict:
    made = fab_tables()
    made[fabship.COLOURS]["Fighter|STEALTH"] = STEALTH
    made[fabship.COLOURS]["Fighter|PANELS"].update(label="Metallic", option_index=1)
    made[fabship.COLOURS]["Dropship|PANELS"] = dict(STEALTH, palette_id="")
    made["assets.ships"] = dict(made["assets.ships"], **{
        BIOSHIP: {"ship_class": "Alien"},
        "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN": {"ship_class": "Shuttle"}})
    stats = made["rules.inventory"]["ShipBaseStatsData"]["game"]
    stats["Fighter"]["BaseStatsPerClass"]["A"] = stats["Fighter"]["BaseStatsPerClass"]["S"]
    return made


def data_at(root: Path) -> gamedata.GameData:
    shards = {}
    for name, records in round_tables().items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    _picture_set(root / "pictures" / "200")
    add_palettes(root / "pictures" / "200")
    pictures.forget()
    shiplooks._CACHE.clear()
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    made = data_at(tmp_path / "round2")
    yield made
    pictures.forget()


def run(editor, ship_, data, steps):
    failed = []

    def guarded(win):
        try:
            steps(win)
            if win.winfo_exists():
                failed.append(AssertionError("the window stayed open: "
                                             + win.parts["status"].cget("text")))
        except Exception as exc:  # noqa: BLE001 - said below
            failed.append(exc)
        if win.winfo_exists():
            win.parts["cancel"].invoke()
    _drive(editor, guarded)
    got = editship.dialog(editor, ship_, "Swift", data)
    if failed:
        raise failed[0]
    return got


def pick_type(box, words):
    values = list(box.cget("values"))
    box.current(next(i for i, v in enumerate(values) if v.startswith(words)))
    fire(box, "<<ComboboxSelected>>")


# --- every type ------------------------------------------------------------------------------

def test_fabricate_offers_all_eight_types_with_the_real_data():
    sets = sorted((REAL / "sets").glob("*/set.json")) if REAL is not None and REAL.exists() else []
    real = None
    for found in reversed(sets):
        meta = json.loads(found.read_text(encoding="utf-8"))
        if fabship.TABLE in meta.get("tables", {}):
            real = gamedata.GameData(REAL, found.parent.name)
            break
    if real is None:
        pytest.skip("no game data with rules.fabricator_ship_template here")
    kinds = fabship.types(real)
    assert kinds == ["Fighter", "Dropship", "Scientific", "Sail", "Shuttle", "Royal", "Alien",
                     "Robot"]
    assert [fabship.label(real, k) for k in kinds[4:]] == ["Shuttle", "Exotic", "Living",
                                                           "Sentinel"]


# --- stats: no notes; below the roll written as the roll ---------------------------------------

def test_a_stat_below_its_seed_s_roll_is_raised_never_lowered(data):
    root = testing.obfuscated(plain_save([ship()]))
    s = shipeditor.read(root, "base", 0, data)
    floor = shipeditor.floors(s, wanted(s), data)
    w = wanted(s, stats={"SHIP_DAMAGE": 1.0, "SHIP_AGILE": 99.0})
    got = shipeditor.floored(s, w, data)
    assert got.stats["SHIP_DAMAGE"] == floor["SHIP_DAMAGE"]        # raised to the roll
    assert got.stats["SHIP_AGILE"] == 99.0                          # never lowered
    edit = shipeditor.edit(root, s, w, data=data)
    after = applied(root, edit)
    rows = {str(api.get(r, "BaseStatID")).lstrip("^"): api.get(r, "Value")
            for r in api.items(node(after, *PSD, "ShipOwnership", 0, "Inventory"),
                               "BaseStatValues")}
    assert abs(rows["SHIP_DAMAGE"] - floor["SHIP_DAMAGE"]) < 1e-3
    assert "below" not in edit.ask and "raises" not in edit.ask
    assert "range the game rolls" in edit.ask                       # 99: still asked


def test_no_stat_notes_in_the_window(editor, data):
    s = shipeditor.read(testing.obfuscated(plain_save([ship()])), "base", 0, data)
    seen = {}

    def steps(win):
        boxes = win.parts["stats"]
        boxes["SHIP_DAMAGE"][0].set("1")
        boxes["SHIP_AGILE"][0].set("999")
        seen["notes"] = [v[1].cget("text") for v in boxes.values()]
        win.parts["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen["notes"] == ["", "", "", ""]


# --- paint -----------------------------------------------------------------------------------

def test_a_fabricator_ship_s_paint_is_offered_and_written(editor, data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    # the game's names (nmsdata 1.32.0); a gated paint offered all the same
    assert shipeditor.paints("Fighter", data) == [("PANELS", "Metallic"),
                                                  ("STEALTH", "Stealth Paint")]
    seen = {}

    def steps(win):
        p = win.parts
        seen["values"] = list(p["paint"].cget("values"))
        p["paint"].current(1)
        fire(p["paint"], "<<ComboboxSelected>>")
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen["values"] == ["Metallic", "Stealth Paint"] and got.paint == "STEALTH"
    after = applied(root, shipeditor.edit(root, s, got, data=data))
    custom = node(after, *PSD, "CharacterCustomisationData", 3, "CustomData")
    assert [api.get(t, "TextureOptionName") for t in api.items(custom, "TextureOptions")] == [
        "^STEALTH"]
    assert api.get(custom, "PaletteID") == "^SHIP_METALLIC"
    assert len(api.items(custom, "Colours")) == 3                   # its own slots filled


def test_paint_is_for_the_models_that_have_paints_seed_built_too(data):
    """A seed-built Fighter, Hauler, Explorer or Solar ship takes a paint and
    stays authenticated; a Shuttle, Exotic, Living or Sentinel ship has none."""
    root = testing.obfuscated(plain_save([ship()]))
    seeded = shipeditor.read(root, "base", 0, data)
    assert shipeditor.paint_why(seeded, data) == ""
    exotic = shipeditor.replace(seeded, kind_type="Royal")
    assert shipeditor.paint_why(exotic, data) == shipeditor.PAINT_TYPE_WHY
    after = applied(root, shipeditor.edit(root, seeded, wanted(seeded, paint="STEALTH"),
                                          data=data))
    custom = node(after, *PSD, "CharacterCustomisationData", 3, "CustomData")
    assert [api.get(t, "TextureOptionName") for t in api.items(custom, "TextureOptions")] == [
        "^STEALTH"]
    assert api.items(custom, "DescriptorGroups") == [] and api.get(custom, "PaletteID") == "^"


@pytest.mark.parametrize("last", ["paint", "own colours"])
def test_paint_and_the_seed_s_own_colours_the_last_one_wins(editor, data, last):
    """On a seed-built ship with colours of its own, a paint and Seed's own colours in one
    Change: the later choice replaces the other, and Change writes once."""
    red = [("Paint", "Primary", (1.0, 0.0, 0.0, 1.0))]
    root = testing.obfuscated(plain_save([ship()], {3: look(colours=red)}))
    s = shipeditor.read(root, "base", 0, data)

    def paint(p):
        p["paint"].current(1)
        fire(p["paint"], "<<ComboboxSelected>>")

    def steps(win):
        p = win.parts
        if last == "paint":
            p["reset"].invoke()
            paint(p)
        else:
            paint(p)
            p["reset"].invoke()
        p["change"].invoke()
    got = run(editor, s, data, steps)
    if last == "paint":
        assert got.paint == "STEALTH" and not got.seed_colours
    else:
        assert got.paint is None and got.seed_colours
    after = applied(root, shipeditor.edit(root, s, got, data=data))
    custom = node(after, *PSD, "CharacterCustomisationData", 3, "CustomData")
    textures = [api.get(t, "TextureOptionName") for t in api.items(custom, "TextureOptions")]
    assert textures == (["^STEALTH"] if last == "paint" else [])
    if last == "own colours":
        assert api.items(custom, "Colours") == []


def test_the_default_paint_says_so_when_the_data_flags_it(tmp_path):
    made = round_tables()
    made[fabship.COLOURS]["Fighter|PANELS"]["default"] = True     # nmsdata 1.32.1's flag
    root = tmp_path / "flagged"
    shards = {}
    for name, records in made.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    flagged = gamedata.GameData(root, "200")
    assert shipeditor.paints("Fighter", flagged) == [("PANELS", "Default (Metallic)"),
                                                     ("STEALTH", "Stealth Paint")]


# --- a Fabricator ship to another Fabricator type keeps its parts ---------------------------

def test_a_fabricator_fighter_made_a_hauler_stays_a_fabricator_ship(editor, data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        pick_type(p["type"], "Dropship")
        seen["slots"] = list(p["parts"])
        seen["shown"] = bool(next(iter(p["parts"].values()))[0].master.winfo_manager())
        seen["note"] = p["part_note"].cget("text")
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen["slots"] == ["DROPSHIP_COCKPI", "DROPSHIP_CORE", "DROPSHIP_WINGS"]
    assert seen["shown"] and seen["note"] == "The Dropship's parts."
    assert got.model == HAULER and set(got.parts) == set(seen["slots"])
    edit = shipeditor.edit(root, s, got, data=data)
    after = applied(root, edit)
    new = shipeditor.read(after, "base", 0, data)
    assert new.model == HAULER and new.built and new.groups[0].startswith("^DROPS_")


# --- a class and a type together --------------------------------------------------------------

def test_a_class_and_a_type_at_once_and_living_with_s(tmp_path):
    kd = kind_data(tmp_path / "kinds")
    s0 = ship()
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s0[f]["Class"] = {"InventoryClass": "A"}
    root = testing.obfuscated(plain_save([s0]))
    s = shipeditor.read(root, "base", 0, kd)
    assert "S class only" in shipeditor.type_why(s, "Alien", kd)
    assert shipeditor.type_why(shipeditor.replace(s, cls="S"), "Alien", kd) == ""
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=BIOSHIP, cls="S"), data=kd))
    new = shipeditor.read(after, "base", 0, kd)
    assert new.model == BIOSHIP and new.cls == "S"
    ids = [str(api.get(r, "BaseStatID")) for r in api.items(
        node(after, *PSD, "ShipOwnership", 0, "Inventory"), "BaseStatValues")]
    assert "^ALIEN_SHIP" in ids


def test_choosing_s_opens_living_in_the_window(editor, tmp_path):
    kd = kind_data(tmp_path / "kinds")
    s0 = ship()
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s0[f]["Class"] = {"InventoryClass": "A"}
    s = shipeditor.read(testing.obfuscated(plain_save([s0])), "base", 0, kd)
    seen = {}

    def steps(win):
        p = win.parts
        seen["before"] = [v for v in p["type"].cget("values") if v.startswith("Alien")]
        p["class"].current(3)                       # S
        fire(p["class"], "<<ComboboxSelected>>")
        seen["after"] = [v for v in p["type"].cget("values") if v.startswith("Alien")]
        pick_type(p["type"], "Alien")
        p["change"].invoke()
    got = run(editor, s, kd, steps)
    assert "not here" in seen["before"][0] and seen["after"] == ["Alien"]
    assert got.model == BIOSHIP and got.cls == "S"


# --- the palette's own colours ----------------------------------------------------------------

def test_a_built_ship_picks_from_its_palette_a_seed_ship_any_colour(editor, data,
                                                                      monkeypatch):
    calls = []
    monkeypatch.setattr(editship, "ask_palette",
                        lambda *a, **k: calls.append("palette") or (0.0, 1.0, 0.0, 1.0))
    monkeypatch.setattr(editship, "ask_colour",
                        lambda *a, **k: calls.append("any") or (1.0, 0.0, 0.0, 1.0))
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship_, w, data_: [
        ("Primary", "Paint", "Primary", (0.5, 0.5, 0.5, 1.0))])

    def steps(win):
        fire(win.parts["swatch_list"][0][3], "<Button-1>")
        win.parts["cancel"].invoke()
    run(editor, shipeditor.read(built(), "base", 0, data), data, steps)
    run(editor, shipeditor.read(testing.obfuscated(plain_save([ship()])), "base", 0, data),
        data, steps)
    assert calls == ["palette", "any"]


# --- the class follows the reactor core -------------------------------------------------------

def test_a_fabricator_ship_s_class_is_its_core_s(editor, data):
    s = shipeditor.read(built(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["class_on"] = p["class"].instate(["!disabled"])
        box = p["parts"]["FIGHTER_CORE"][0]
        box.current(2)                              # an A core
        fire(box, "<<ComboboxSelected>>")
        seen["class"] = p["class"].get()
        seen["button"] = "part_class" in p
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen == {"class_on": False, "class": "A class", "button": False}
    assert got.cls == "A" and got.parts["FIGHTER_CORE"] == "SHIP_CORE_A"


# --- Create ship..., two editor modes -------------------------------------------------------------

def test_create_ship_asks_type_class_and_fabricate(editor, tmp_path):
    from nms_savecraft.gui import pages_shipslots
    from .test_faball import data_at as all_data
    ad = all_data(tmp_path / "all")
    kinds = fabship.types(ad)
    seen = {}

    def steps():
        win = next(w for w in editor.winfo_children() if getattr(w, "parts", {}).get("create"))
        p = win.parts
        seen["types"] = list(p["type"].cget("values"))
        p["type"].current(kinds.index("Royal"))
        fire(p["type"], "<<ComboboxSelected>>")
        seen["royal"] = (list(p["class"].cget("values")), p["fabricate"].instate(["disabled"]))
        seen["royal_note"] = p["note"].cget("text")
        p["type"].current(kinds.index("Robot"))
        fire(p["type"], "<<ComboboxSelected>>")
        seen["robot_note"] = p["note"].cget("text")
        p["type"].current(kinds.index("Fighter"))
        fire(p["type"], "<<ComboboxSelected>>")
        seen["fighter"] = (list(p["class"].cget("values")), p["fabricate"].instate(["disabled"]))
        p["class"].current(2)
        p["create"].invoke()
    editor.after(200, steps)
    got = pages_shipslots.ask_create(editor, ad, kinds)
    assert seen["types"] == ["Fighter", "Shuttle", "Exotic", "Living", "Sentinel"]
    assert seen["royal"] == (["S class"], True) and seen["royal_note"] == ""
    assert seen["robot_note"] == ""     # a Sentinel gets its slots like the rest
    assert seen["fighter"] == (["C class", "B class", "A class", "S class"], False)
    assert got == ("Fighter", "A", True)


def test_a_seed_built_fighter_is_made_without_fabricating(tmp_path):
    from .test_faball import data_at as all_data
    ad = all_data(tmp_path / "all")
    root = testing.obfuscated(plain_save([ship("Swift")]))
    after = applied(root, fabship.make_acquired(root, 3, "Fighter", "B", ad))
    s = shipeditor.read(after, "base", 3, ad)
    assert s.model == FIGHTER and s.cls == "B" and not s.built


def test_seed_mode_has_no_parts_and_fabricator_mode_only_its_types(editor, data):
    seen = {}

    def seed_steps(win):
        p = win.parts
        seen["seed_parts"] = bool(p["part_note"].winfo_manager())
        seen["make"] = bool(p["make_fabricator"].winfo_manager())
        p["cancel"].invoke()
    run(editor, shipeditor.read(testing.obfuscated(plain_save([ship()])), "base", 0, data),
        data, seed_steps)

    def built_steps(win):
        seen["built_types"] = list(win.parts["type"].cget("values"))
        win.parts["cancel"].invoke()
    run(editor, shipeditor.read(built(), "base", 0, data), data, built_steps)
    assert seen["seed_parts"] is False and seen["make"] is False
    assert sorted(seen["built_types"]) == ["Dropship", "Fighter"]   # its types only
