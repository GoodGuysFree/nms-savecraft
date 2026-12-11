"""Two game-data tables of nmsdata 1.35.0, on made-up saves and game data: rules.fixed_classes
(a ship changed to a type or model the game makes only in S class becomes S class; a corvette's
fixed C is not forced) and rules.supercharged_layout (Revert supercharged lays the slots out as
the template or the game's own generator gives them, and stays greyed when the data does not
give a layout)."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, shipeditor
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_inventory_edits import TECH, data_root, inv, owned_save, save, slot, specials
from .test_ship_editor import PSD, applied, node, wanted
from .test_ship_kind import BIOSHIP, fighter
from .test_ship_kind import game_data as kind_data
from .test_ship_type import EXOTIC, a_class
from .test_ship_type import game_data as type_data


def with_table(data: gamedata.GameData, name: str, records: dict) -> gamedata.GameData:
    """``data``'s set with the table ``name`` holding ``records`` (added or replaced)."""
    root = Path(data.root)
    shard = f"tables/{name}/135.json"
    (root / shard).parent.mkdir(parents=True, exist_ok=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                              encoding="utf-8")
    path = root / "sets" / data.build / "set.json"
    info = json.loads(path.read_text(encoding="utf-8"))
    info["tables"][name] = {"shards": [shard]}
    path.write_text(json.dumps(info), encoding="utf-8")
    return gamedata.GameData(root, data.build)


def key(name: str) -> str:
    return next(iter(testing.obfuscated({name: 0})))


# --- rules.fixed_classes -------------------------------------------------------------------------

GOLD = "MODELS/COMMON/SPACECRAFT/FIGHTERS/MADEUPGOLD.SCENE.MBIN"
CORVETTE = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"


def fixed(kind, cls, label=""):
    return {"kind": kind, "label": label, "fixed": cls, "classes": cls or "CBAS",
            "confidence": "confirmed", "note": ""}


FIXED = {EXOTIC: fixed("ship", "S", "Exotic"), BIOSHIP: fixed("ship", "S", "Living"),
         GOLD: fixed("ship", "S"), CORVETTE: fixed("ship", "C", "Corvette"),
         "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN": fixed("ship", None),
         "MODELS/COMMON/WEAPONS/MULTITOOL/SWITCHMULTITOOL.SCENE.MBIN": fixed("multitool", "S"),
         "globals": {"forced_s": "made up"}}


def fixed_data(root: Path) -> gamedata.GameData:
    data = type_data(root, exotic=True)
    ships = data.table("assets.ships")
    ships.update({GOLD: {"ship_class": "Fighter"}, CORVETTE: {"ship_class": "Corvette"}})
    data = with_table(data, "assets.ships", ships)
    return with_table(data, "rules.fixed_classes", FIXED)


def test_the_types_and_models_only_in_s_class_come_from_the_table(tmp_path):
    data = fixed_data(tmp_path / "d")
    types, models = shipeditor.s_only(data)
    assert types == {"Royal", "Alien"}              # the procedural models' types
    assert GOLD in models and EXOTIC in models and BIOSHIP in models
    assert CORVETTE not in models                   # fixed C: where it starts, upgrades raise it
    assert not any("MULTITOOL" in m for m in models)
    assert shipeditor.only_in_s("Fighter", GOLD, data)
    assert not shipeditor.only_in_s("Fighter", "MODELS/X/FIGHTER_PROC.SCENE.MBIN", data)
    assert not shipeditor.only_in_s("Corvette", CORVETTE, data)



def test_the_note_names_only_the_type_chosen(tmp_path):
    """The Type note names the type chosen, as the editor shows it (the made-up data has no
    names, so the type's own), never a list of every type only in S class."""
    data = fixed_data(tmp_path / "d")
    exotic = shipeditor.s_only_note(data, EXOTIC)
    assert exotic.startswith("Royal ships exist only in S class") and "Alien" not in exotic
    living = shipeditor.s_only_note(data, BIOSHIP)
    assert living.startswith("Alien ships exist only in S class") and "Royal" not in living
    # a special model is named as the app names it (its reward's name; the made-up data has
    # none), never as all of its type: ordinary fighters are not S class only
    gold = shipeditor.s_only_note(data, GOLD)
    assert gold.startswith("This Fighter model exists only") and "Fighter ships" not in gold
    assert shipeditor.s_only_note(data, "MODELS/X/FIGHTER_PROC.SCENE.MBIN") == ""
    assert shipeditor.s_only_note(data, None) == ""


def test_without_the_table_only_an_exotic_is_s_only(tmp_path):
    data = type_data(tmp_path / "d", exotic=True)
    assert shipeditor.s_only(data) == (frozenset({"Royal"}), frozenset())
    assert shipeditor.s_only(None) == (frozenset({"Royal"}), frozenset())


def test_a_ship_changed_to_a_special_model_only_in_s_becomes_s_class(tmp_path):
    data = fixed_data(tmp_path / "d")
    root = a_class()
    s = shipeditor.read(root, "base", 0, data)
    assert s.cls == "A"
    edit = shipeditor.edit(root, s, wanted(s, model=GOLD), data=data)
    owned = node(applied(root, edit), *PSD, "ShipOwnership", 0)
    assert api.get(owned, "Resource", "Filename") == GOLD
    for f in shipeditor.STAT_FIELDS:
        assert api.get(owned, f, "Class", "InventoryClass") == "S", f
    # an ordinary fighter keeps the class chosen
    assert shipeditor.s_only_wanted(s, wanted(s, model=CORVETTE), data).cls is None


def test_a_ship_changed_to_a_living_ship_becomes_s_class_without_choosing_it(tmp_path):
    """Living ships exist only in S class: the type change sets S itself (before the table
    the window asked for S in Class first)."""
    data = with_table(kind_data(tmp_path / "d"), "rules.fixed_classes", FIXED)
    root = fighter(cls="A")
    s = shipeditor.read(root, "base", 0, data)
    assert shipeditor.type_why(s, "Alien", data) == ""
    edit = shipeditor.edit(root, s, wanted(s, model=BIOSHIP), data=data)
    owned = node(applied(root, edit), *PSD, "ShipOwnership", 0)
    assert api.get(owned, "Resource", "Filename") == BIOSHIP
    assert api.get(owned, "Inventory", "Class", "InventoryClass") == "S"
    older = kind_data(tmp_path / "older")           # no table: S in Class first, as before
    assert "S class only" in shipeditor.type_why(
        shipeditor.read(root, "base", 0, older), "Alien", older)


# --- rules.supercharged_layout -------------------------------------------------------------------

#: The game's own example of its generator (rules.supercharged_layout, nmsdata 1.35.0).
SEED = 0x0123456789ABCDEF
SHIP_S = [(9, 2), (8, 0), (5, 0), (0, 1)]
TOOL_S = [(6, 3), (6, 1), (3, 1), (0, 2)]
COUNTS = {"C": 1, "B": 2, "A": 3, "S": 4}


def seeded(corner, example, seed="0x0123456789ABCDEF"):
    return {"method": "seeded", "confidence": "confirmed", "positions": None,
            "max_index": list(corner), "max_special": 4, "counts": COUNTS,
            "example": {"class": "S", "seed": seed, "positions": [list(c) for c in example]},
            "revert": "remove every TechBonus entry and write the generated positions"}


def template(positions, index=None, corner=(9, 2)):
    out = {"method": "fixed", "confidence": "confirmed", "positions": [list(c) for c in positions],
           "max_index": list(corner), "max_special": 3, "counts": None, "example": None}
    if index is not None:
        out["vehicle_index"] = index
    return out


LAYOUT = {"Ship|Inventory_TechOnly": seeded((9, 2), SHIP_S),
          "Multitool|Store": seeded((6, 3), TOOL_S),
          "Freighter|FreighterInventory_TechOnly": seeded((9, 2), SHIP_S),
          "Exosuit|Inventory_TechOnly": template([(4, 0), (8, 1), (2, 2)]),
          "Exocraft.Pilgrim|Inventory_TechOnly": template([(3, 0), (9, 1), (1, 2)], 3, (8, 2)),
          "globals": {"generator": "made up"}}


def layout_data(tmp_path, layout=None) -> gamedata.GameData:
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    data = with_table(data, "assets.vehicles", {"WheeledBike": {"index": 3}})
    return with_table(data, "rules.supercharged_layout", LAYOUT if layout is None else layout)


def ship_save(cls="S", seed=SEED):
    root = owned_save()
    ship = root[key("BaseContext")][key("PlayerStateData")][key("ShipOwnership")][0]
    ship[key("Resource")][key("Seed")] = [True, f"0x{seed:016X}"]
    ship[key("Inventory_TechOnly")] = testing.obfuscated(dict(
        inv(slot("JET1", 1, 1, 0, 0, "Technology"), width=10, height=3, group="Ship"),
        Class={"InventoryClass": cls}))
    return root


def _applied(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def test_a_ship_s_layout_is_the_game_s_generator_from_its_seed_and_class(tmp_path):
    data = layout_data(tmp_path)
    assert ie.default_supercharged("ship", None, "S", data, SEED) == frozenset(SHIP_S)
    assert ie.default_supercharged("multitool", None, "S", data, SEED) == frozenset(TOOL_S)
    # each class its count, the first ones drawn
    assert ie.default_supercharged("ship", None, "B", data, SEED) == frozenset(SHIP_S[:2])
    assert ie.default_supercharged("ship", None, "S", data, None) is None    # no seed


def test_revert_supercharged_lays_a_ship_s_slots_out_from_its_seed(tmp_path):
    data = layout_data(tmp_path)
    root = ship_save()
    every = _applied(root, ie.supercharge_all(root, TECH, data))
    assert ie.revert_supercharged_refused(ie.inventory(every, TECH), data, SEED) == ""
    edit = ie.revert_supercharged(every, TECH, data)
    assert edit.what.startswith("lay out the supercharged slots of")
    assert len(edit.changes) == 1
    after = _applied(every, edit)
    assert sorted(specials(after, TECH)) == sorted(SHIP_S)
    assert ie.revert_supercharged_refused(ie.inventory(after, TECH), data, SEED) == ie.AS_DEFAULT
    with pytest.raises(EditError, match="the game's own already"):
        ie.revert_supercharged(after, TECH, data)


def test_a_multi_tool_s_layout_follows_its_own_seed_not_its_resource_seed(tmp_path):
    data = layout_data(tmp_path)
    root = owned_save()
    tool = root[key("BaseContext")][key("PlayerStateData")][key("Multitools")][0]
    tool[key("Store")] = testing.obfuscated(dict(inv(width=7, height=4),
                                                 Class={"InventoryClass": "S"}))
    store = ("BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    with pytest.raises(EditError, match="Its seed is not set"):
        ie.revert_supercharged(root, store, data)
    tool[key("Seed")] = [True, f"0x{SEED:016X}"]
    after = _applied(root, ie.revert_supercharged(root, store, data))
    assert sorted(specials(after, store)) == sorted(TOOL_S)


def test_the_freighter_s_layout_follows_its_current_freighter_seed(tmp_path):
    data = layout_data(tmp_path)
    plain = save()
    psd = plain["BaseContext"]["PlayerStateData"]
    psd["CurrentFreighter"] = {"Filename": "MODELS/F.SCENE.MBIN", "Seed": [True, f"0x{SEED:016X}"]}
    psd["FreighterInventory_TechOnly"] = dict(inv(width=10, height=3, group="Freighter"),
                                              Class={"InventoryClass": "S"})
    root = testing.obfuscated(plain)
    where = ("BaseContext", "PlayerStateData", "FreighterInventory_TechOnly")
    found = ie.inventory(root, where)
    assert found.owner == "freighter" and ie.layout_seed(root, found) == SEED
    after = _applied(root, ie.revert_supercharged(root, where, data))
    assert sorted(specials(after, where)) == sorted(SHIP_S)


def test_the_exosuit_and_an_exocraft_take_their_template_s_fixed_slots(tmp_path):
    data = layout_data(tmp_path)
    assert ie.default_supercharged("exosuit", None, "C", data) == {(4, 0), (8, 1), (2, 2)}
    assert ie.default_supercharged("exocraft", "WheeledBike", None, data) == \
        {(3, 0), (9, 1), (1, 2)}
    root = testing.obfuscated(save())
    where = ("BaseContext", "PlayerStateData", "Inventory_TechOnly")
    edit = ie.revert_supercharged(root, where, data)
    assert edit.what.startswith("put back the game's supercharged slots of")
    assert sorted(specials(_applied(root, edit), where)) == [(2, 2), (4, 0), (8, 1)]


def test_a_template_s_count_is_its_own_and_no_corner_is_said(tmp_path):
    """The exosuit's and an exocraft's supercharged slots come from the new-game template,
    never the game's generator: the question says the template's count, and never that the
    game supercharges only within a corner (a Pilgrim's template slot is in column 10)."""
    data = layout_data(tmp_path)
    data = with_table(data, "rules.inventory_limits", {"Vehicle.WheeledBike.Inventory_TechOnly": {
        "max_width": 10, "max_height": 3, "max_slots": 30, "size_type": "VehicleSmall",
        "confidence": "confirmed"}, "Inventory_TechOnly": {
        "max_width": 10, "max_height": 6, "max_slots": 60, "size_type": "Suit",
        "confidence": "confirmed"}})
    game = data.table("rules.inventory")
    game.setdefault("GenerationData", {}).setdefault("game", {}).setdefault(
        "GenerationDataPerSizeType", {}).update({
            "VehicleSmall": {"MaxNumSpecialTechSlots": 3, "SpecialTechSlotMaxIndex": {"X": 6, "Y": 2}},
            "Suit": {"MaxNumSpecialTechSlots": 3, "SpecialTechSlotMaxIndex": {"X": 1, "Y": 0}}})
    data = with_table(data, "rules.inventory", game)
    root = testing.obfuscated(save())
    where = ("BaseContext", "PlayerStateData", "Inventory_TechOnly")
    suit = ie.inventory(root, where)
    pilgrim = dataclasses.replace(suit, owner="exocraft", index=3)
    assert ie.supercharge_room(pilgrim, data) == (3, None, None)
    assert ie.supercharge_room(suit, data) == (3, None, None)
    assert ie.supercharge(root, where, 3, 1, data).ask == ""        # past the old corner
    ask = ie.supercharge_all(root, where, data).ask
    assert ask == ("The game itself gives this inventory 3 supercharged slots; this makes it "
                   "8. Supercharge all anyway?")
    no_template = with_table(data, "rules.supercharged_layout", {})
    assert ie.supercharge_room(pilgrim, no_template) == (3, 6, 2)   # the data's corner, as before


def test_without_a_layout_the_data_trusts_revert_stays_greyed(tmp_path):
    root = ship_save()
    inv_ = ie.inventory(root, TECH)
    # another method, an example the generator does not reproduce, a guess: none known
    for record in ({**seeded((9, 2), SHIP_S), "method": "claimed"},
                   seeded((9, 2), [(0, 0), (1, 0), (2, 0), (3, 0)]),
                   {**seeded((9, 2), SHIP_S), "confidence": "guess"}):
        data = layout_data(tmp_path / str(id(record)), {"Ship|Inventory_TechOnly": record})
        assert ie.default_supercharged("ship", None, "S", data, SEED) is None
        assert not ie.revert_known("ship", None, data)
        assert ie.revert_supercharged_refused(inv_, data, SEED) == ie.DEFAULT_UNKNOWN
    data = layout_data(tmp_path / "none", {})
    with pytest.raises(EditError, match="The game's default layout is not known yet"):
        ie.revert_supercharged(root, TECH, data)
    unset = ship_save()
    unset[key("BaseContext")][key("PlayerStateData")][key("ShipOwnership")][0][
        key("Resource")][key("Seed")] = [False, "0x0"]
    with pytest.raises(EditError, match="Its seed is not set"):
        ie.revert_supercharged(unset, TECH, layout_data(tmp_path / "seedless"))


# --- in the window -------------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path):
    from nms_savecraft import config

    from .test_gamedata import build_root
    from .test_gui import close, open_app, pump
    from .test_page_open_all_and_supercharged import _root
    plain = _root()
    ship = plain["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]
    ship["Resource"]["Seed"] = [True, f"0x{SEED:016X}"]
    ship["Inventory_TechOnly"]["Class"] = {"InventoryClass": "S"}
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, plain, name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    root = build_root(tmp_path / "nmsdata")
    with_table(gamedata.GameData(root, "200"), "rules.supercharged_layout", LAYOUT)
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


def test_the_window_offers_revert_supercharged_and_it_lays_them_out(app):
    from nms_savecraft.gui import itemactions

    from .test_gui import pump
    from .test_page_open_all_and_supercharged import _show
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    groups = itemactions.of_asset(app, copy, here="assets")
    assert {a.text: a for g in groups for a in g}[itemactions.REVERT_SUPERCHARGED].why == ""
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert page.revert_btn.instate(["!disabled"]), itemactions.tip_of(page.revert_btn)
    first = app.snapshot
    page.revert_btn.invoke()
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what.startswith("lay out the supercharged slots of")
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert {(s.x, s.y) for s in page.container.special if s.kind == "TechBonus"} == set(SHIP_S)
    assert itemactions.tip_of(page.revert_btn) == ie.AS_DEFAULT


@needs_gamedata
def test_with_the_real_game_data_every_ship_fixed_at_s_becomes_s_and_is_named():
    """Read-only, on the unpacked game data's newest set: Exotic, living ships and every ship
    model rules.fixed_classes fixes at S (the expedition and other reward specials) are S only,
    each note naming that ship alone; an ordinary type and the corvette are not."""
    newest = gamedata.sets(GAMEDATA)[-1]
    data = gamedata.GameData(GAMEDATA, newest.build)
    table = data.table("rules.fixed_classes")
    if not table:
        pytest.skip("this game data has no rules.fixed_classes")
    fixed_s = [m for m, r in table.items() if isinstance(r, dict) and r.get("kind") == "ship"
               and r.get("fixed") == "S"]
    assert any(m.upper().endswith("S-CLASS_PROC.SCENE.MBIN") for m in fixed_s)
    notes = set()
    for model in fixed_s:
        assert shipeditor.only_in_s(shipeditor._ship_type(data, model), model, data), model
        note = shipeditor.s_only_note(data, model)
        assert note and " and " not in note.split(" only in S")[0], (model, note)
        notes.add(note)
    assert len(notes) == len(fixed_s)               # each names its own ship
    for model, r in table.items():
        if isinstance(r, dict) and r.get("kind") == "ship" and r.get("fixed") != "S":
            assert not shipeditor.only_in_s(shipeditor._ship_type(data, model), model, data)


# --- the cut Hovercraft ("Dragonfly"): never shown, named or offered -----------------------------

def test_the_cut_hovercraft_is_dropped_wherever_the_data_or_a_save_holds_it(tmp_path):
    """VehicleOwnership 4 was planned and never made: whatever the game data or a save holds
    for it, Savecraft lists, names and offers nothing of it (no mark in the data needed)."""
    from nms_savecraft import exocraft, namegen, present, saveindex
    from nms_savecraft.gui import pages_inventory

    data = layout_data(tmp_path, {**LAYOUT, "Exocraft.Dragonfly|Inventory_TechOnly":
                                  template([], 4, (6, 2))})
    data = with_table(data, "assets.vehicles", {
        "WheeledBike": {"index": 3, "name_lower_id": "PILGRIM"},
        "Hovercraft": {"index": 4, "name_lower_id": "DRAGONFLY"}})     # before nmsdata 1.35.1
    data = with_table(data, "text.english", {"PILGRIM": "Pilgrim", "DRAGONFLY": "Dragonfly"})
    assert present.vehicle_name(data, 3) == "Pilgrim"
    assert present.vehicle_name(data, 4) == ""
    assert ie._vehicle(4, data) is None
    assert not ie.revert_known("exocraft", "Hovercraft", data)
    assert ie.default_supercharged("exocraft", "Hovercraft", None, data) is None
    assert ie.revert_known("exocraft", "WheeledBike", data)
    assert namegen.NameGen.exocraft(SimpleNamespace(t=lambda k: k), 4) == ""
    assert namegen.NameGen.exocraft(SimpleNamespace(t=lambda k: k), 3) != ""
    # a save whose slot 4 holds something: the core lists it; Savecraft does not
    held = slot("OXYGEN", 5, 250, 0, 0)
    vehicles = [{"Location": 0, "Name": "", "Inventory": inv(), "Inventory_TechOnly": inv()}
                for _ in range(7)]
    vehicles[4]["Inventory"] = inv(held)
    vehicles[3]["Inventory"] = inv(dict(held))
    plain = save()
    plain["BaseContext"]["PlayerStateData"]["VehicleOwnership"] = vehicles
    root = testing.obfuscated(plain)
    assert any(a.kind == "exocraft" and a.index == 4 for a in api.assets_of(root))
    facts = saveindex.root_facts(root)
    kept = [a for a, _state in facts.assets if a.kind == "exocraft"]
    assert [a.index for a in kept] == [3]
    assert not any(owner == "exocraft" and index == 4
                   for (_c, owner, index, *_rest) in facts.stacks)
    assert not any(k.endswith("|4") for k in facts.vehicles)
    cut = next(i for i in api.inventories_of(root) if exocraft.never_owned(i.owner, i.index)
               and i.field == "Inventory")
    assert not pages_inventory.listed(cut)



def test_the_data_s_unreleased_and_ownable_marks_decide_when_present(tmp_path):
    """nmsdata 1.35.1 marks a vehicle no player owns (unreleased, ownable false): that decides;
    slot 4 is the rule only for data without the marks."""
    from nms_savecraft import exocraft, present
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    assert exocraft.never_owned("exocraft", 4, data) and not exocraft.never_owned("exocraft", 3, data)
    marked = with_table(data, "assets.vehicles", {
        "WheeledBike": {"index": 3, "name_lower_id": "PILGRIM", "unreleased": True,
                        "ownable": False},
        "Hovercraft": {"index": 4, "name_lower_id": "DRAGONFLY", "unreleased": False,
                       "ownable": True}})
    marked = with_table(marked, "text.english", {"PILGRIM": "Pilgrim", "DRAGONFLY": "Dragonfly"})
    assert exocraft.never_owned("exocraft", 3, marked)
    assert not exocraft.never_owned("exocraft", 4, marked)
    assert present.vehicle_name(marked, 3) == "" and present.vehicle_name(marked, 4) == "Dragonfly"
    assert not exocraft.never_owned("ship", 4, marked)


@needs_gamedata
def test_with_the_real_game_data_only_the_dragonfly_is_unowned_and_each_template_has_three():
    newest = gamedata.sets(GAMEDATA)[-1]
    data = gamedata.GameData(GAMEDATA, newest.build)
    if not any("unreleased" in r for r in data.table("assets.vehicles").values()):
        pytest.skip("this game data has no unreleased marks (before nmsdata 1.35.1)")
    from nms_savecraft import exocraft
    assert [i for i in range(7) if exocraft.never_owned("exocraft", i, data)] == [4]
    for i in (0, 1, 2, 3, 5, 6):
        layout = ie.default_supercharged("exocraft", ie._vehicle(i, data), None, data)
        assert layout is not None and len(layout) == 3, i
    assert ie._vehicle(4, data) is None
