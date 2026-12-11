"""A Fabricator-built ship's parts in Edit ship... (nmsdata 1.27.0
rules.fabricator_parts): its own parts read back from its DescriptorGroups,
the groups the Fabricator writes (rule Any: the first only), every slot filled and never an empty
list, the class its parts make offered through the class code, the seed, stats and slots left;
a part the game never offers and the heavy-hover wings marked. Made-up data in temp folders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabparts, gamedata, shipeditor
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship

from .test_ship_editor import (FIGHTER, HAULER, PSD, S_FIGHTER, _rows, applied, look, node,
                               plain_save, ship, wanted)
from .test_gui import fire
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture


def _part(item, groups=None, written=None, rule="All", cls=None, heavy=False, product=True):
    groups = [item] if groups is None else groups
    return {"item": item, "groups": groups, "written": written or groups[:1] if rule == "Any"
            else (written or groups), "salvage_rule": rule, "sets_class": cls,
            "heavy_hover": heavy, "product": product, "unknown_groups": []}


CORES = [_part(f"SHIP_CORE_{c}", groups=[], cls=c) for c in "CBAS"]
PARTS = {
    "Fighter|FIGHTER_COCKPIT": (0, False, [_part("FIGHT_COCKAA"), _part("FIGHT_COCKAB")]),
    "Fighter|FIGHTER_CORE": (1, True, CORES),
    "Fighter|FIGHTER_ENGINES": (2, False, [_part("FIGHT_ENGIB"), _part("FIGHT_ENGIC")]),
    "Fighter|FIGHTER_WINGS": (3, False, [_part("FIGHT_WINGG"), _part("FIGHT_WINGKBA", cls="C")]),
    "Dropship|DROPSHIP_COCKPI": (0, False, [_part("DROPS_COCKA")]),
    "Dropship|DROPSHIP_CORE": (1, True, CORES),
    "Dropship|DROPSHIP_WINGS": (3, False, [
        _part("DROPS_WINGDA", groups=["DROPS_WINGDA", "DROPS_WINGDA_"], rule="Any"),
        _part("DROPS_WINGS13", heavy=True), _part("DROPS_WINGCDD", product=False)]),
}


def tables() -> dict:
    parts = {k: {"type": k.split("|")[0], "slot": k.split("|")[1], "index": i, "core": core,
                 "enabled": True, "parts": ps} for k, (i, core, ps) in PARTS.items()}
    parts["globals"] = {"class_rule": "highest", "all_slots_filled": True}
    return {
        "rules.fabricator_parts": parts,
        "text.english": {},
        "items.customisation": {"FIGHT_COCKAB": {"game": {"Name": "RADIANT COCKPIT"}},
                                "FIGHT_WINGG": {"game": {"Name": "Wing G"}}},
        "rules.inventory": {"ShipBaseStatsData": {"game": {
            "Fighter": {"BaseStatsPerClass": {c: _rows(S_FIGHTER) for c in "CBAS"}},
            "Dropship": {"BaseStatsPerClass": {c: _rows(S_FIGHTER) for c in "CBAS"}}}}},
        "assets.ships": {FIGHTER: {"ship_class": "Fighter"}, HAULER: {"ship_class": "Dropship"}},
    }


def game_data(root: Path) -> gamedata.GameData:
    shards = {}
    for name, records in tables().items():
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


def built(groups=("^FIGHT_COCKAA", "^FIGHT_ENGIB", "^FIGHT_WINGG"), model=FIGHTER):
    return testing.obfuscated(plain_save([ship(model=model)], {3: look(list(groups))}))


def groups_of(root):
    return api.items(node(root, *PSD, "CharacterCustomisationData", 3, "CustomData"),
                     "DescriptorGroups")


# --- the data -----------------------------------------------------------------------------------

def test_a_type_s_slots_and_its_own_parts_are_read_back(data):
    slots = fabparts.slots_of(data, "Fighter")
    assert [s.words for s in slots] == ["Cockpit", "Reactor core", "Engines", "Wings"]
    s = shipeditor.read(built(), "base", 0, data)
    assert shipeditor.parts_why(s, data) == ""
    assert shipeditor.ship_parts(s, data) == {
        "FIGHTER_COCKPIT": "FIGHT_COCKAA", "FIGHTER_CORE": "SHIP_CORE_S",
        "FIGHTER_ENGINES": "FIGHT_ENGIB", "FIGHTER_WINGS": "FIGHT_WINGG"}
    assert fabparts.slots_of(data, "Shuttle") == [] and fabparts.slots_of(None, "Fighter") == []


def test_a_part_with_rule_any_writes_its_first_group_only_and_is_read_back_by_either():
    slots = [fabparts.Slot("W", "Wings", False, (fabparts.Part(
        "DROPS_WINGDA", ("DROPS_WINGDA", "DROPS_WINGDA_"), ("DROPS_WINGDA",), "Any", None,
        False, True),))]
    assert fabparts.written(slots, {"W": "DROPS_WINGDA"}) == ["^DROPS_WINGDA"]
    assert fabparts.chosen_from(slots, ["^DROPS_WINGDA_"], "S") == {"W": "DROPS_WINGDA"}


def test_marks_names_and_the_class_parts_make(data):
    wings = fabparts.slots_of(data, "Dropship")[-1].parts
    assert [fabparts.marks(p) for p in wings] == [[], [fabparts.HEAVY_HOVER],
                                                  [fabparts.NEVER_OFFERED]]
    cockpit = fabparts.slots_of(data, "Fighter")[0].parts[1]
    assert fabparts.name_of(data, cockpit) == "Radiant Cockpit"
    slots = fabparts.slots_of(data, "Fighter")
    chosen = {"FIGHTER_COCKPIT": "FIGHT_COCKAA", "FIGHTER_CORE": "SHIP_CORE_B",
              "FIGHTER_ENGINES": "FIGHT_ENGIB", "FIGHTER_WINGS": "FIGHT_WINGKBA"}
    assert fabparts.implied_class(slots, chosen) == "B"         # a C wing never lowers it
    assert fabparts.missing(slots, {"FIGHTER_COCKPIT": "FIGHT_COCKAA"}) == [
        "Reactor core", "Engines", "Wings"]


# --- the edit -----------------------------------------------------------------------------------

def test_parts_are_written_as_the_fabricator_writes_them_seed_stats_slots_kept(data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    chosen = dict(shipeditor.ship_parts(s, data), FIGHTER_COCKPIT="FIGHT_COCKAB")
    edit = shipeditor.edit(root, s, wanted(s, parts=chosen), data=data)
    after = applied(root, edit)
    assert groups_of(after) == ["^FIGHT_COCKAB", "^FIGHT_ENGIB", "^FIGHT_WINGG"]
    assert node(after, *PSD, "ShipOwnership", 0) == node(root, *PSD, "ShipOwnership", 0)
    assert edit.what == "edit ship 'Swift': new parts"


def test_a_slot_with_no_part_is_refused_and_a_seed_ship_has_none(data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="Every slot needs a part"):
        shipeditor.edit(root, s, wanted(s, parts={"FIGHTER_COCKPIT": "FIGHT_COCKAB"}),
                        data=data)
    seeded = shipeditor.read(testing.obfuscated(plain_save([ship()])), "base", 0, data)
    assert "Fabricator-built" in shipeditor.parts_why(seeded, data)


def test_a_new_core_s_class_goes_through_the_class_code_in_the_same_change(data):
    root = built()
    s = shipeditor.read(root, "base", 0, data)
    chosen = dict(shipeditor.ship_parts(s, data), FIGHTER_CORE="SHIP_CORE_A")
    edit = shipeditor.edit(root, s, wanted(s, parts=chosen, cls="A"), data=data)
    after = applied(root, edit)
    assert node(after, *PSD, "ShipOwnership", 0, "Inventory", "Class", "InventoryClass") == "A"
    assert groups_of(after) == groups_of(root)        # a core writes no group
    assert edit.what == "edit ship 'Swift': class A"


def test_a_hauler_s_heavy_hover_wing_is_written(data):
    root = built(("^DROPS_COCKA", "^DROPS_WINGDA"), model=HAULER)
    s = shipeditor.read(root, "base", 0, data)
    chosen = dict(shipeditor.ship_parts(s, data), DROPSHIP_WINGS="DROPS_WINGS13")
    after = applied(root, shipeditor.edit(root, s, wanted(s, parts=chosen), data=data))
    assert groups_of(after) == ["^DROPS_COCKA", "^DROPS_WINGS13"]


def test_the_picture_draws_the_parts_chosen(data):
    s = shipeditor.read(built(), "base", 0, data)
    chosen = dict(shipeditor.ship_parts(s, data), FIGHTER_WINGS="FIGHT_WINGKBA")
    made = shipeditor.custom_of(s, wanted(s, parts=chosen), data)
    assert made["DescriptorGroups"] == ["^FIGHT_COCKAA", "^FIGHT_ENGIB", "^FIGHT_WINGKBA"]


# --- the window ---------------------------------------------------------------------------------

def test_the_window_lists_each_slot_s_parts_and_its_class_follows_the_core(editor, tmp_path,
                                                                          monkeypatch):
    fab = game_data(tmp_path / "fab")
    s = shipeditor.read(built(), "base", 0, fab)
    seen = {}

    def steps(win):
        pickers = win.parts["parts"]
        seen["slots"] = list(pickers)
        seen["own"] = pickers["FIGHTER_COCKPIT"][0].get()
        seen["first_note"] = win.parts["part_note"].cget("text")
        box = pickers["FIGHTER_CORE"][0]
        box.current(2)                              # A core
        fire(box, "<<ComboboxSelected>>")
        seen["note"] = win.parts["part_note"].cget("text")
        seen["button"] = "part_class" in win.parts       # gone: the core drives the class
        seen["class"] = win.parts["class"].get()
        seen["class_on"] = win.parts["class"].instate(["!disabled"])
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", fab)
    assert seen["slots"] == ["FIGHTER_COCKPIT", "FIGHTER_CORE", "FIGHTER_ENGINES",
                             "FIGHTER_WINGS"]
    assert seen["own"].startswith("FIGHT_COCKAA") and seen["first_note"].startswith("Its own")
    assert "Its reactor core makes it A class." in seen["note"] and seen["button"] is False
    assert seen["class"] == "A class" and seen["class_on"] is False
    assert got.parts["FIGHTER_CORE"] == "SHIP_CORE_A" and got.cls == "A"
