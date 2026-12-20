"""Edit ship...'s Type (a fighter to a hauler, and so on): only the types the game data shows
safe (within a
kind: never a starship to a living or Sentinel ship); the model written, its seed, class, slots
and technology kept, its stats fitted to the new type's ranges; a Fabricator-built ship only to
another Fabricator type, with that type's parts. Made-up saves and game data in temp folders."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, shipeditor, upgrades
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship

from .test_fabparts import tables as fab_tables
from .test_gui import fire
from .test_ship_editor import (FIGHTER, HAULER, PSD, _rows, applied, look, node, plain_save,
                               ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture

SHUTTLE = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"
BIOSHIP = "MODELS/COMMON/SPACECRAFT/BIOSHIP/BIOSHIP_PROC.SCENE.MBIN"
EXOTIC = "MODELS/COMMON/SPACECRAFT/S-CLASS/S-CLASS_PROC.SCENE.MBIN"
FIGHTER_S = [("SHIP_DAMAGE", 70.0, 90.0), ("SHIP_SHIELD", 24.0, 38.0),
             ("SHIP_HYPERDRIVE", 0.0, 0.0), ("SHIP_AGILE", 35.0, 45.0)]
HAULER_S = [("SHIP_DAMAGE", 15.0, 30.0), ("SHIP_SHIELD", 95.0, 125.0),
            ("SHIP_HYPERDRIVE", 45.0, 58.0), ("SHIP_AGILE", 10.0, 15.0)]


def game_data(root: Path, exotic: bool = False) -> gamedata.GameData:
    tables = fab_tables()
    tables["assets.ships"] = {FIGHTER: {"ship_class": "Fighter"},
                              HAULER: {"ship_class": "Dropship"},
                              SHUTTLE: {"ship_class": "Shuttle"},
                              BIOSHIP: {"ship_class": "Alien"}}
    tables["rules.inventory"] = {"ShipBaseStatsData": {"game": {
        "Fighter": {"BaseStatsPerClass": {"S": _rows(FIGHTER_S), "A": _rows(FIGHTER_S)}},
        "Dropship": {"BaseStatsPerClass": {"S": _rows(HAULER_S)}},
        "Shuttle": {"BaseStatsPerClass": {"S": _rows(FIGHTER_S)}},
        "Alien": {"BaseStatsPerClass": {"S": _rows(FIGHTER_S)}}}}}
    if exotic:                          # an Exotic: S class only, as the game gives one
        tables["assets.ships"][EXOTIC] = {"ship_class": "Royal"}
        tables["rules.inventory"]["ShipBaseStatsData"]["game"]["Royal"] = {
            "BaseStatsPerClass": {"S": _rows(HAULER_S)}}
    tables["rules.inventory_limits"] = {
        "Ship.Dropship.S.Inventory": {"max_width": 10, "max_height": 12, "max_slots": 8,
                                      "confidence": "likely"}}
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return game_data(tmp_path / "nmsdata")


def seeded(slots=0):
    s = ship()
    s["Inventory"]["ValidSlotIndices"] = [{"X": i % 10, "Y": i // 10} for i in range(slots)]
    return testing.obfuscated(plain_save([s]))


def built():
    return testing.obfuscated(plain_save([ship()], {3: look(
        ["^FIGHT_COCKAA", "^FIGHT_ENGIB", "^FIGHT_WINGG"])}))


def stats_of(root, field="Inventory"):
    return [(str(api.get(r, "BaseStatID")).lstrip("^"), api.get(r, "Value"))
            for r in api.items(node(root, *PSD, "ShipOwnership", 0, field), "BaseStatValues")]


# --- what is offered ----------------------------------------------------------------------------

def test_only_its_own_kind_is_offered_and_a_built_ship_only_fabricator_types(data):
    models = shipeditor.type_models(data)
    assert models == {"Alien": BIOSHIP, "Dropship": HAULER, "Fighter": FIGHTER,
                      "Shuttle": SHUTTLE}
    s = shipeditor.read(seeded(), "base", 0, data)
    assert shipeditor.type_why(s, "Dropship", data) == ""
    assert shipeditor.type_why(s, "Shuttle", data) == ""
    assert "living ship" in shipeditor.type_why(s, "Alien", data)
    b = shipeditor.read(built(), "base", 0, data)
    assert shipeditor.type_why(b, "Dropship", data) == ""
    assert shipeditor.type_why(b, "Shuttle", data) == ""        # allowed


# --- the edit -----------------------------------------------------------------------------------

def test_a_new_type_writes_its_model_keeps_its_seed_and_writes_its_full_roll(data):
    """The new type's full roll on all three, never the old values."""
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=HAULER), data=data)
    after = applied(root, edit)
    owned = node(after, *PSD, "ShipOwnership", 0)
    assert api.get(owned, "Resource", "Filename") == HAULER
    assert api.get(owned, "Resource", "Seed") == api.get(node(root, *PSD, "ShipOwnership", 0),
                                                         "Resource", "Seed")
    roll = [(sid.lstrip("^"), v) for sid, v in upgrades.roll(upgrades.Rng(s.seed),
                                                             _rows(HAULER_S)["BaseStats"])]
    for f in shipeditor.STAT_FIELDS:
        assert stats_of(after, f) == roll
    assert api.get(owned, "Inventory", "Class", "InventoryClass") == "S"
    assert edit.what.startswith("edit ship 'Swift': type Dropship")


def test_a_stat_inside_the_new_range_is_not_kept(data):
    s = shipeditor.read(seeded(), "base", 0, data)
    s = dataclasses.replace(s, stats=tuple(
        dataclasses.replace(x, value=20.0) if x.sid == "SHIP_DAMAGE" else x for x in s.stats))
    fitted = shipeditor.retyped(s, HAULER, s.seed, data)
    assert fitted.stats[0].value != 20.0 and fitted.kind_type == "Dropship"


def test_a_built_ship_s_look_entry_is_emptied_for_any_type_of_its_kind(data):
    """The empty entry, so the new model's seed look, authenticated."""
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    for model in (HAULER, SHUTTLE):
        edit = shipeditor.edit(root, s, wanted(s, model=model), data=data)
        custom = node(applied(root, edit), *PSD, "CharacterCustomisationData", 3, "CustomData")
        for f in ("DescriptorGroups", "Colours", "TextureOptions"):
            assert api.items(custom, f) == [], (model, f)
        new = "Dropship" if model == HAULER else "Shuttle"
        # the action first, then what follows; its button names it
        assert edit.ask.startswith(f"Change this Fighter into a {new}? Its Fabricator parts "
                                   f"are dropped. It takes the look its seed gives a {new} "
                                   "and is authenticated again (full trade-in value).")
        assert "Put it in?" not in edit.ask
        assert shipeditor.action(s, wanted(s, model=model), data) == f"Change to {new}"
    parts = {"DROPSHIP_COCKPI": "DROPS_COCKA", "DROPSHIP_CORE": "SHIP_CORE_S",
             "DROPSHIP_WINGS": "DROPS_WINGS13"}
    # a Fabricator ship to another Fabricator type stays one
    kept = shipeditor.read(applied(root, shipeditor.edit(
        root, s, wanted(s, model=HAULER, parts=parts), data=data)), "base", 0, data)
    assert kept.model == HAULER and kept.groups == ("^DROPS_COCKA", "^DROPS_WINGS13")


def test_a_seed_ship_s_own_colours_are_dropped_and_said(data):
    entry = look(colours=[("Paint", "Primary", (0.1, 0.2, 0.3, 1.0))])
    root = testing.obfuscated(plain_save([ship()], {3: entry}))
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=HAULER), data=data)
    custom = node(applied(root, edit), *PSD, "CharacterCustomisationData", 3, "CustomData")
    assert api.items(custom, "Colours") == []
    assert "Its own colours are dropped" in edit.ask
    with pytest.raises(EditError, match="one at a time"):
        shipeditor.edit(root, s, wanted(s, model=HAULER, colours={("Paint", "Primary"):
                                                                  (1, 0, 0, 1)}), data=data)


def test_a_special_model_may_become_a_proc_one_its_look_lost_and_said(data):
    special = "MODELS/COMMON/SPACECRAFT/FIGHTERS/VRSPEEDER.SCENE.MBIN"
    root = testing.obfuscated(plain_save([ship(model=special, seed=0)]))
    s = shipeditor.read(root, "base", 0, data)
    s = dataclasses.replace(s, kind_type="Fighter")
    edit = shipeditor.edit(root, s, wanted(s, model=HAULER), data=data)
    assert "Its special model's own look is lost" in edit.ask
    assert "Its seed is 0" in edit.ask


def test_type_and_class_go_together_and_a_cross_kind_type_needs_its_table(data):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    # together; this data has no A-class Hauler rows, so it says so
    with pytest.raises(EditError, match="no stats for an A-class"):
        shipeditor.edit(root, s, wanted(s, model=HAULER, cls="A"), data=data)
    with pytest.raises(EditError, match="no table to convert it with"):
        shipeditor.edit(root, s, wanted(s, model=BIOSHIP), data=data)


def test_more_slots_than_the_new_type_may_have_are_kept_and_said(data):
    root = seeded(slots=12)
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=HAULER), data=data)
    assert "Its general inventory has 12 slots, more than a Dropship of its class may have " \
           "(8): the game keeps them, but it cannot get more" in edit.ask
    assert len(api.items(node(applied(root, edit), *PSD, "ShipOwnership", 0, "Inventory"),
                         "ValidSlotIndices")) == 12


def test_the_picture_draws_the_new_model(data, monkeypatch):
    from nms_savecraft import pictures
    seen = []
    monkeypatch.setattr(pictures, "picture", lambda d, model, *a, **k: seen.append(model))
    s = shipeditor.read(seeded(), "base", 0, data)
    shipeditor.picture(s, wanted(s, model=HAULER), data)
    assert seen == [HAULER]


# --- the window ---------------------------------------------------------------------------------

def test_the_window_offers_a_fabricator_ship_its_types_and_the_parts_follow(editor, tmp_path):
    """A Fabricator ship changes only to another Fabricator type, and its
    parts lists follow the new type."""
    fab = game_data(tmp_path / "types")
    s = shipeditor.read(built(), "base", 0, fab)
    seen = {}

    def steps(win):
        box = win.parts["type"]
        values = list(box.cget("values"))
        seen["values"] = values
        box.current(next(i for i, v in enumerate(values) if v.startswith("Dropship")))
        fire(box, "<<ComboboxSelected>>")
        seen["slots"] = list(win.parts["parts"])
        seen["part_note"] = win.parts["part_note"].cget("text")
        box.current(next(i for i, v in enumerate(values) if v.startswith("Fighter")))
        fire(box, "<<ComboboxSelected>>")
        seen["back"] = list(win.parts["parts"])
        box.current(next(i for i, v in enumerate(values) if v.startswith("Dropship")))
        fire(box, "<<ComboboxSelected>>")
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", fab)
    assert sorted(seen["values"]) == ["Dropship", "Fighter"]    # no Shuttle, no living ship
    assert seen["slots"] == ["DROPSHIP_COCKPI", "DROPSHIP_CORE", "DROPSHIP_WINGS"]
    assert seen["part_note"] == "The Dropship's parts."
    assert seen["back"][0] == "FIGHTER_COCKPIT"
    assert got.model == HAULER and set(got.parts) == set(seen["slots"])


def test_a_built_ship_given_another_type_takes_a_new_seed_in_the_same_change(data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=SHUTTLE, seed=0x77),
                                          data=data))
    new = shipeditor.read(after, "base", 0, data)
    assert new.model == SHUTTLE and new.seed == 0x77 and not new.built
    assert [v for _k, v in stats_of(after)] == [
        v for _k, v in shipeditor.full_roll(s, SHUTTLE, 0x77, data)]


def test_the_seed_controls_follow_the_mode(editor, tmp_path):
    """A seed ship's seed is offered whatever its type; a Fabricator ship's is not shown (its
    parts are its look)."""
    fab = game_data(tmp_path / "types")
    seen = {}

    def on(w):
        return w.instate(["!disabled"])

    def seed_steps(win):
        p = win.parts
        seen["seed_open"] = (on(p["seed"]), on(p["new_seed"]), on(p["paste"]))
        box = p["type"]
        values = list(box.cget("values"))
        box.current(next(i for i, v in enumerate(values) if v.startswith("Shuttle")))
        fire(box, "<<ComboboxSelected>>")
        seen["shuttle"] = (on(p["seed"]), on(p["new_seed"]), on(p["paste"]))
        p["seed"].delete(0, "end")
        p["seed"].insert(0, "0x0000000000000077")
        p["change"].invoke()
    _drive(editor, seed_steps)
    got = editship.dialog(editor, shipeditor.read(seeded(), "base", 0, fab), "Swift", fab)

    def built_steps(win):
        seen["built_shown"] = bool(win.parts["seed"].winfo_manager())
        win.parts["cancel"].invoke()
    _drive(editor, built_steps)
    editship.dialog(editor, shipeditor.read(built(), "base", 0, fab), "Swift", fab)
    assert seen["seed_open"] == (True, True, True) == seen["shuttle"]
    assert got.model == SHUTTLE and got.seed == 0x77
    assert seen["built_shown"] is True             # its name seed


def test_a_seed_ship_keeps_its_seed_controls_and_has_no_fabricator_mode(editor, tmp_path):
    """No switching between modes: a seed ship's window has no Make it a
    Fabricator ship and no parts; its seed, New seed and old colours are offered."""
    fab = game_data(tmp_path / "types")
    s = shipeditor.read(seeded(), "base", 0, fab)
    seen = {}

    def steps(win):
        p = win.parts
        seen["on"] = (p["seed"].instate(["!disabled"]), p["new_seed"].instate(["!disabled"]),
                      p["legacy"].instate(["!disabled"]))
        seen["make"] = bool(p["make_fabricator"].winfo_manager())
        seen["parts"] = bool(p["part_note"].winfo_manager())
        p["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", fab)
    assert seen == {"on": (True, True, True), "make": False, "parts": False}


# --- back to its own type: switching back to Hauler brings back the part selections -----------

def built_hauler(model=HAULER):
    return testing.obfuscated(plain_save([ship(model=model)], {3: look(
        ["^DROPS_COCKA", "^DROPS_WINGS13"])}))


@pytest.mark.parametrize("model", [HAULER, HAULER.lower(), HAULER.title()])
def test_a_built_hauler_back_on_its_own_type_gets_its_parts_seed_and_picture_back(
        editor, tmp_path, model):
    fab = game_data(tmp_path / "types")
    s = shipeditor.read(built_hauler(model), "base", 0, fab)
    seen = {}

    def pick(win, words):
        box = win.parts["type"]
        values = list(box.cget("values"))
        box.current(next(i for i, v in enumerate(values) if v.startswith(words)))
        box.event_generate("<<ComboboxSelected>>")
        win.update()

    def steps(win):
        p = win.parts
        box = p["type"]
        seen["values"] = list(box.cget("values"))
        seen["own"] = box.get()
        frame = next(iter(p["parts"].values()))[0].master
        own = {slot: b.get() for slot, (b, _s) in p["parts"].items()}
        pick(win, "Fighter")                # another Fabricator type: its own lists
        seen["switched"] = list(p["parts"])[0] == "FIGHTER_COCKPIT"
        pick(win, "Dropship")
        seen["back"] = frame.winfo_manager() == "grid"
        seen["same_parts"] = own == {slot: b.get() for slot, (b, _s) in p["parts"].items()}
        seen["note"] = p["part_note"].cget("text")
        seen["seed_off"] = not p["seed"].instate(["!disabled"])
        seen["legacy_off"] = not p["legacy"].instate(["!disabled"])
        seen["change_off"] = p["change"].instate(["disabled"])
        p["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", fab)
    assert not any("special model" in v for v in seen["values"])
    assert seen["own"].startswith("Dropship")
    assert seen["switched"] and seen["back"] and seen["same_parts"]
    assert seen["note"].startswith("Its own parts")
    assert not seen["seed_off"] and seen["legacy_off"]     # its name seed stays open
    assert seen["change_off"]           # nothing changed


# --- a type that exists only in S class ---------------------------------------------------------

def a_class():
    s = ship()
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s[f]["Class"] = {"InventoryClass": "A"}
    return testing.obfuscated(plain_save([s]))


def test_a_ship_turned_exotic_becomes_s_class_its_stats_rolled_for_s(tmp_path):
    """The game never makes an Exotic below S: a type change to one sets S class too, as a
    class change does (its stats the Exotic's S roll), whatever class was chosen."""
    data = game_data(tmp_path / "exotic", exotic=True)
    assert shipeditor.only_in_s("Royal") and not shipeditor.only_in_s("Fighter")
    root = a_class()
    s = shipeditor.read(root, "base", 0, data)
    assert s.cls == "A"
    for cls in (None, "A"):
        edit = shipeditor.edit(root, s, wanted(s, model=EXOTIC, cls=cls), data=data)
        after = applied(root, edit)
        owned = node(after, *PSD, "ShipOwnership", 0)
        assert api.get(owned, "Resource", "Filename") == EXOTIC
        for f in shipeditor.STAT_FIELDS:
            assert api.get(owned, f, "Class", "InventoryClass") == "S", (cls, f)
            assert stats_of(after, f) == [
                (sid.lstrip("^"), v) for sid, v in upgrades.roll(
                    upgrades.Rng(s.seed), _rows(HAULER_S)["BaseStats"])]
        assert "class S" in edit.what
    shown = shipeditor.as_chosen(s, wanted(s, model=EXOTIC), data)
    assert shown.cls == "S"


def test_the_window_sets_s_class_with_an_exotic_type_and_says_so(editor, tmp_path):
    data = game_data(tmp_path / "exotic", exotic=True)
    s = shipeditor.read(a_class(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["before"] = p["type_note"].cget("text")
        box = p["type"]
        values = list(box.cget("values"))
        box.current(next(i for i, v in enumerate(values) if v.startswith("Royal")))
        fire(box, "<<ComboboxSelected>>")
        seen["note"] = p["type_note"].cget("text")
        seen["class"] = (p["class"].get(), p["class"].instate(["disabled"]))
        seen["class_note"] = p["class_note"].cget("text")
        box.current(next(i for i, v in enumerate(values) if v.startswith("Fighter")))
        fire(box, "<<ComboboxSelected>>")
        seen["back"] = (p["class"].get(), p["class"].instate(["disabled"]))
        box.current(next(i for i, v in enumerate(values) if v.startswith("Royal")))
        fire(box, "<<ComboboxSelected>>")
        p["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    # the note names the type chosen, only once it is chosen
    assert "only in S class" not in seen["before"] and "keeps its seed, class" in seen["before"]
    assert "Royal ships exist only in S class" in seen["note"]
    assert "keeps its seed and slots" in seen["note"]
    assert seen["class"] == ("S class", True)
    assert "only in S class" in seen["class_note"]
    assert seen["back"] == ("A class", False)
    assert got.model == EXOTIC and got.cls == "S"
