"""A seed-built ship made a Fabricator ship, and Fabricate a ship... on an empty slot (only the 4
ship types the game's Fabricator builds). The Fabricator writes each part's ``written`` groups, the
class is its parts' highest; groups make a ship seedless, not authenticated. Made-up data in temp
folders."""
from __future__ import annotations

import json
import re
import random
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabparts, fabship, gamedata, shipeditor
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship, itemactions

from .test_fabparts import built, groups_of, tables
from .test_gui import fire
from .test_ship_editor import FIGHTER, PSD, applied, node, plain_save, ship, wanted
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture
from .test_shipslots_page import _page, window  # noqa: F401 - the fixture

EXOTIC = "MODELS/COMMON/SPACECRAFT/S-CLASS/S-CLASS_PROC.SCENE.MBIN"
SHUTTLE = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"


def fab_data(root: Path) -> gamedata.GameData:
    """test_fabparts' tables, with an Exotic and a Shuttle the Fabricator does not build."""
    made = tables()
    made["assets.ships"] = dict(made["assets.ships"], **{
        EXOTIC: {"ship_class": "Royal"}, SHUTTLE: {"ship_class": "Shuttle"}})
    made["rules.fabricator_colours"] = {"Fighter|COATING": {    # a Fighter's paint (1.32.0)
        "slots": [["Paint", "Primary"]], "defaults": [0], "palette_id": "", "enabled": True,
        "texture_group": "SHIP_FIGHT", "label": "Matte", "option_index": 0}}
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
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return fab_data(tmp_path / "nmsdata")


def seeded(model=FIGHTER):
    return testing.obfuscated(plain_save([ship(model=model)]))


FULL = {"FIGHTER_COCKPIT": "FIGHT_COCKAB", "FIGHTER_CORE": "SHIP_CORE_S",
        "FIGHTER_ENGINES": "FIGHT_ENGIC", "FIGHTER_WINGS": "FIGHT_WINGG"}


# --- who may ------------------------------------------------------------------------------------

def test_only_a_seed_built_ship_of_a_fabricator_type_is_made_one(data):
    assert shipeditor.fabricate_why(shipeditor.read(seeded(), "base", 0, data), data) == ""
    for model in (EXOTIC, SHUTTLE):
        s = shipeditor.read(seeded(model), "base", 0, data)
        assert shipeditor.fabricate_why(s, data) == shipeditor.FABRICATE_WAIT
    s = shipeditor.read(built(), "base", 0, data)
    assert "already" in shipeditor.fabricate_why(s, data)


# --- the parts it starts from -------------------------------------------------------------------

def test_random_parts_fill_every_slot_with_offered_parts_the_core_its_class(data):
    slots = fabparts.slots_of(data, "Dropship")
    for n in range(20):
        got = fabparts.random_parts(slots, "B", random.Random(n))
        assert fabparts.missing(slots, got) == []
        assert got["DROPSHIP_CORE"] == "SHIP_CORE_B"
        assert got["DROPSHIP_WINGS"] != "DROPS_WINGCDD"          # never offered by the game
    kept = fabparts.random_parts(slots, None, random.Random(1),
                                 keep={"DROPSHIP_WINGS": "DROPS_WINGS13"})
    assert kept["DROPSHIP_WINGS"] == "DROPS_WINGS13"


def test_start_parts_take_what_its_look_shows_the_rest_random(data, monkeypatch):
    slots = fabparts.slots_of(data, "Fighter")
    monkeypatch.setattr(fabparts, "look_parts", lambda *a: {"FIGHTER_COCKPIT": "FIGHT_COCKAB"})
    chosen, guessed = fabparts.start_parts(data, slots, FIGHTER, 0x51, "A", random.Random(3))
    assert chosen["FIGHTER_COCKPIT"] == "FIGHT_COCKAB" and chosen["FIGHTER_CORE"] == "SHIP_CORE_A"
    assert guessed == ["Engines", "Wings"] and fabparts.missing(slots, chosen) == []


def test_without_pictures_no_part_is_matched(data):
    assert fabparts.look_parts(data, fabparts.slots_of(data, "Fighter"), FIGHTER, 1) == {}


# --- the edit -----------------------------------------------------------------------------------

def test_made_a_fabricator_ship_its_groups_written_seed_stats_slots_kept(data):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    w = wanted(s, parts=FULL)
    edit = shipeditor.edit(root, s, w, data=data)
    after = applied(root, edit)
    assert groups_of(after) == ["^FIGHT_COCKAB", "^FIGHT_ENGIC", "^FIGHT_WINGG"]
    assert node(after, *PSD, "ShipOwnership", 0) == node(root, *PSD, "ShipOwnership", 0)
    assert edit.what == "edit ship 'Swift': made a Fabricator ship"
    # the question leads with the action, the button names it, the cost is said
    assert edit.ask.startswith("Make this ")
    assert "a Fabricator ship?" in edit.ask and "no longer authenticated" in edit.ask
    assert shipeditor.action(s, w, data) == "Make it a Fabricator ship"
    assert shipeditor.read(after, "base", 0, data).built
    # the picture draws the parts chosen
    assert shipeditor.custom_of(s, w, data)["DescriptorGroups"] == groups_of(after)


def test_its_class_follows_its_parts_in_the_same_change(data):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, parts=dict(FULL, FIGHTER_CORE="SHIP_CORE_A"),
                                           cls="A"), data=data)
    after = applied(root, edit)
    assert node(after, *PSD, "ShipOwnership", 0, "Inventory", "Class", "InventoryClass") == "A"
    assert groups_of(after) == ["^FIGHT_COCKAB", "^FIGHT_ENGIC", "^FIGHT_WINGG"]


def test_refused_for_other_types_missing_slots_colours_or_a_new_type_too(data):
    root = seeded(EXOTIC)
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match=re.escape(shipeditor.FABRICATE_WAIT)):
        shipeditor.edit(root, s, wanted(s, parts=FULL), data=data)
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="Every slot needs a part"):
        shipeditor.edit(root, s, wanted(s, parts={"FIGHTER_CORE": "SHIP_CORE_S"}), data=data)
    with pytest.raises(EditError, match="first, then change its colours"):
        shipeditor.edit(root, s, wanted(s, parts=FULL,
                                        colours={("Paint", "Primary"): (1, 0, 0, 1)}),
                        data=data)


# --- the window ---------------------------------------------------------------------------------

def test_a_seed_ship_s_window_has_no_parts_and_no_way_to_fabricator_mode(editor, tmp_path):
    """A ship being edited cannot be switched to or from a Fabricator type: a ship built from its
    seed shows no Parts section and no Make it a Fabricator ship; a Fabricator ship is made with
    Create ship... instead."""
    fab = fab_data(tmp_path / "fab")
    seen = {}

    def steps(win):
        seen["parts"] = bool(win.parts["part_note"].winfo_manager())
        seen["make"] = bool(win.parts["make_fabricator"].winfo_manager())
        seen["lists"] = len(win.parts["parts"])
        seen["paint"] = bool(win.parts["paint"].master.winfo_manager())
        win.parts["cancel"].invoke()
    for model, paint in ((FIGHTER, True), (EXOTIC, False)):   # which models paint
        _drive(editor, steps)
        editship.dialog(editor, shipeditor.read(seeded(model), "base", 0, fab), "Swift", fab)
        assert seen == {"parts": False, "make": False, "lists": 0, "paint": paint}, model


def test_a_fabricator_ship_s_window_has_its_parts_and_paint(editor, tmp_path):
    fab = fab_data(tmp_path / "fab")
    seen = {}

    def steps(win):
        seen["slots"] = list(win.parts["parts"])
        seen["paint"] = bool(win.parts["paint"].master.winfo_manager())
        seen["seed"] = bool(win.parts["seed"].winfo_manager())
        seen["legacy"] = bool(win.parts["legacy"].winfo_manager())
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, shipeditor.read(built(), "base", 0, fab), "Swift", fab)
    assert seen == {"slots": ["FIGHTER_COCKPIT", "FIGHTER_CORE", "FIGHTER_ENGINES",
                              "FIGHTER_WINGS"], "paint": True, "seed": True, "legacy": False}


def test_a_built_ship_rolls_its_parts_again(editor, tmp_path):
    fab = fab_data(tmp_path / "fab")
    s = shipeditor.read(built(), "base", 0, fab)
    seen = {}

    def steps(win):
        seen["make"] = win.parts["make_fabricator"].winfo_ismapped()
        for _ in range(8):                  # some roll differs from its own parts
            win.parts["random_parts"].invoke()
        # rolls that came back to its own parts leave Change greyed (nothing differs): then
        # Cancel, or the window would wait for ever (it held a release run once)
        win.update()
        if win.parts["change"].instate(["disabled"]):
            win.parts["cancel"].invoke()
        else:
            win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", fab)
    assert not seen["make"]
    assert got is None or got.parts is None or not fabparts.missing(
        fabparts.slots_of(fab, "Fighter"), got.parts)


# --- Create ship... ------------------------------------------------------------------------------

def test_fabricate_a_ship_is_on_an_empty_slot_s_menu_greyed_with_the_reason(window):
    page = _page(window)
    entries = page.menu_entries(8)                                  # an empty slot
    assert entries[0][0] == (f"Create ship...: {fabship.NO_TEMPLATE}"   # older data
                             ) and entries[0][2] is False
    assert not any(label.startswith(itemactions.FABRICATE)          # a ship's: not there
                   for label, _c, _on in page.menu_entries(3))
