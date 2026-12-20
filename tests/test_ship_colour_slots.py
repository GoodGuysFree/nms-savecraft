"""The colour boxes of Edit ship: only the slots the ship's model reads (the game data's
``rules.ship_colour_slots``, nmsdata 1.33.0), and a short note naming the parts that keep their
colour whatever is set. Without the table, or for a model it does not hold, every box as before;
a box hidden never clears or rewrites its slot. Made-up game data in temp folders, and the real
export when NMS_SAVECRAFT_TEST_GAMEDATA names it (read only)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, pictures, shipcolours, shipeditor
from nms_savecraft.gui import editship

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_ship_editor import (FIGHTER, HAULER, applied, custom, game_data, look, plain_save,
                               save, ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture

SENTINEL = "MODELS/COMMON/SPACECRAFT/SENTINELSHIP/SENTINELSHIP_PROC.SCENE.MBIN"
LIVING = "MODELS/COMMON/SPACECRAFT/S-CLASS/BIOPARTS/BIOSHIP_PROC.SCENE.MBIN"
EXOTIC = "MODELS/COMMON/SPACECRAFT/S-CLASS/S-CLASS_PROC.SCENE.MBIN"
SHUTTLE = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"
BIGGS = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"


def _slot(palette, alt, share, top=None):
    top = share if top is None else top
    return {"palette": palette, "colour_alt": alt, "share": share, "min": 0.0, "max": top,
            "show": top >= 0.01}


#: A made-up table in the export's form: the Fighter reads Paint Primary and Undercoat
#: Alternative1, its Paint Alternative3 too little to see; the Hauler reads Paint Alternative3.
TABLE = {
    "globals": {"drop_below": 0.01, "fixed_below": 0.02},
    FIGHTER: {"ship_class": "Fighter", "kind": "fabricator",
              "slots": [_slot("Paint", "Primary", 0.4), _slot("Undercoat", "Alternative1", 0.1),
                        _slot("Paint", "Alternative3", 0.002, 0.004),
                        _slot("Undercoat", "Primary", 0.005, 0.13)],
              "fixed": {"share": 0.08}, "fixed_parts": ["lights: fixed blue"]},
    HAULER: {"ship_class": "Dropship", "kind": "fabricator",
             "slots": [_slot("Paint", "Alternative3", 0.3), _slot("Paint", "Primary", 0.001)],
             "fixed": {"share": 0.07},
             "fixed_parts": ["canopy glass: fixed near-black", "lights: fixed cyan"]},
    BIGGS: {"ship_class": "Corvette", "kind": "corvette", "slots": [],
            "note": "a corvette's colours come from its modules"},
}


def with_table(data, table=TABLE):
    """``data`` with ``rules.ship_colour_slots`` added to its set."""
    root = data.root
    shard = "tables/rules.ship_colour_slots/0.json"
    (root / shard).parent.mkdir(parents=True, exist_ok=True)
    (root / shard).write_text(json.dumps({"format": 1, "table": shipcolours.TABLE,
                                          "records": table}), encoding="utf-8")
    info_file = root / "sets" / data.build / "set.json"
    info = json.loads(info_file.read_text(encoding="utf-8"))
    info["tables"][shipcolours.TABLE] = {"shards": [shard]}
    info_file.write_text(json.dumps(info), encoding="utf-8")
    pictures.forget()
    return gamedata.GameData(root, data.build)


@pytest.fixture
def data(tmp_path):
    made = with_table(game_data(tmp_path / "nmsdata"))
    yield made
    pictures.forget()


@pytest.fixture
def old_data(tmp_path):
    made = game_data(tmp_path / "old")
    yield made
    pictures.forget()


@pytest.fixture
def picks(monkeypatch):
    """The made-up picks for any model (the made-up picture set draws the Fighter only)."""
    monkeypatch.setattr(shipeditor, "_used", lambda data, model, wanted, custom: [
        ("Paint", "Primary"), ("Undercoat", "Alternative1"), ("Paint", "Alternative3")])


def _slots(found):
    return [(p, a) for _w, p, a, _c in found]


# --- the table ------------------------------------------------------------------------------

def test_a_model_s_reach_is_its_slots_with_a_largest_share_of_at_least_drop_below(data):
    reach = shipcolours.reach_of(data, FIGHTER.lower())          # matched upper-cased too
    assert reach.shown == {("Paint", "Primary"), ("Undercoat", "Alternative1"),
                           ("Undercoat", "Primary")}            # its largest share counts
    assert shipcolours.shows(reach, "Paint", "Primary")
    assert not shipcolours.shows(reach, "Paint", "Alternative3")
    # Alternative4 is read from Alternative3: the table names the slot Savecraft writes
    assert shipcolours.shows(shipcolours.reach_of(data, HAULER), "Paint", "Alternative4")


def test_no_reach_without_the_table_for_a_model_it_lacks_or_for_a_corvette(data, old_data):
    assert shipcolours.reach_of(old_data, FIGHTER) is None
    assert shipcolours.reach_of(None, FIGHTER) is None
    assert shipcolours.reach_of(data, SHUTTLE) is None
    assert shipcolours.reach_of(data, BIGGS) is None
    assert shipcolours.shows(None, "Paint", "Alternative3")      # every box, as before
    assert shipcolours.note(None) == ""


def test_the_note_names_the_parts_that_keep_their_colour_in_plain_words():
    def reach(parts, fixed=0.1):
        return shipcolours.Reach("M", "seeded", frozenset(), fixed, tuple(parts))
    assert shipcolours.note(reach(["cockpit"])) == "Its cockpit keeps its colour."
    assert shipcolours.note(reach(["lights"])) == "Its lights keep their colour."
    assert shipcolours.note(reach(["lights", "canopy glass"])) == (
        "Its canopy glass and lights keep their colour.")
    assert shipcolours.note(reach(["lights", "cockpit"], fixed=0.9)) == (
        "Most of its hull keeps its colour. Its cockpit and lights keep their colour.")
    assert shipcolours.note(reach([], fixed=0.94)) == "Most of its hull keeps its colour."
    assert shipcolours.note(reach([])) == ""


def test_the_fixed_parts_are_read_from_the_table_s_words(data):
    assert shipcolours.reach_of(data, HAULER).fixed_parts == ("canopy glass", "lights")
    assert shipcolours.note(shipcolours.reach_of(data, HAULER)) == (
        "Its canopy glass and lights keep their colour.")


# --- the boxes ------------------------------------------------------------------------------

def test_a_seed_ship_shows_only_the_boxes_its_model_reads(data, picks):
    s = shipeditor.read(save([ship(seed=0x99)]), "base", 0, data)
    assert _slots(shipeditor.colour_slots(s, wanted(s), data)) == [
        ("Paint", "Primary"), ("Undercoat", "Alternative1")]


def test_every_box_as_before_without_the_table_or_for_a_model_it_lacks(old_data, data, picks):
    s = shipeditor.read(save([ship(seed=0x99)]), "base", 0, old_data)
    every = [("Paint", "Primary"), ("Undercoat", "Alternative1"), ("Paint", "Alternative3")]
    assert _slots(shipeditor.colour_slots(s, wanted(s), old_data)) == every
    other = shipeditor.read(save([ship(model=SHUTTLE, seed=0x99)]), "base", 0, data)
    assert _slots(shipeditor.colour_slots(other, wanted(other), data)) == every


def test_the_boxes_follow_the_type_chosen(data, picks):
    s = shipeditor.read(save([ship(seed=0x99)]), "base", 0, data)
    assert _slots(shipeditor.colour_slots(s, wanted(s, model=HAULER), data)) == [
        ("Paint", "Alternative3")]
    assert shipeditor.colour_note(s, wanted(s, model=HAULER), data) == (
        "Its canopy glass and lights keep their colour.")
    assert shipeditor.colour_note(s, wanted(s), data) == "Its lights keep their colour."


def test_a_fabricator_ship_s_boxes_are_checked_against_its_model_too(data):
    """Fighter, COATING: Primary Undercoat Alternative1, Secondary Paint Primary, Accent Paint
    Alternative3, which the Fighter's model hardly reads (the made-up table)."""
    grey = (0.5, 0.5, 0.5, 1.0)
    entry = look(["^FIGHT_COCKA"], "^SHIP_METALLIC", [("Undercoat", "Alternative1", grey)],
                 [("^SHIP_FIGHT", "^COATING")])
    s = shipeditor.read(save([ship()], {3: entry}), "base", 0, data)
    assert [w for w, *_ in shipeditor.colour_slots(s, wanted(s), data)] == [
        "Primary", "Secondary"]


def test_a_fabricator_ship_s_colours_follow_the_table_s_fabricator_record(data):
    """nmsdata 1.34.1: the slots each Fabricator group writes, per texture option, come from the
    model's ``fabricator`` record when it has one (here unlike rules.fabricator_colours)."""
    table = json.loads(json.dumps(TABLE))
    table[FIGHTER]["fabricator"] = {"COATING": {"writes": [
        {"palette": "Paint", "colour_alt": "Primary", "share": 0.35},
        {"palette": "Undercoat", "colour_alt": "Primary", "share": 0.13}]}}
    made = with_table(data, table)
    entry = look(["^FIGHT_COCKA"], "^SHIP_METALLIC", [("Paint", "Primary", (0.5, 0.5, 0.5, 1.0))],
                 [("^SHIP_FIGHT", "^COATING")])
    s = shipeditor.read(save([ship()], {3: entry}), "base", 0, made)
    assert shipeditor.fabricator_slots(s, made) == [("Primary", "Paint", "Primary"),
                                                    ("Secondary", "Undercoat", "Primary")]
    # an option the record lacks: rules.fabricator_colours, or the table built in
    other = shipeditor.read(save([ship()], {3: look(["^FIGHT_COCKA"], "^", [], [
        ("^SHIP_FIGHT", "^PANELS")])}), "base", 0, made)
    assert [p for _w, p, _a in shipeditor.fabricator_slots(other, made)] == [
        "Undercoat", "Paint", "Paint"]


def test_a_hidden_box_never_clears_or_rewrites_its_slot(data, picks):
    """Paint Alternative3 is hidden on the Fighter; the colour the save holds for it stays."""
    held = (0.1, 0.2, 0.3, 1.0)
    root = save([ship(seed=0x99)], {3: look(palette="^NULL", colours=[
        ("Paint", "Primary", (0.5, 0.5, 0.5, 1.0)), ("Paint", "Alternative3", held)])})
    s = shipeditor.read(root, "base", 0, data)
    assert ("Paint", "Alternative3") not in _slots(shipeditor.colour_slots(s, wanted(s), data))
    red = (1.0, 0.0, 0.0, 1.0)
    after = applied(root, shipeditor.edit(root, s, wanted(s, colours={
        ("Paint", "Primary"): red}), data=data))
    entries = api.items(custom(after, 0), "Colours")
    assert entries[1] == api.items(custom(root, 0), "Colours")[1]
    assert shipeditor._colour_of(entries[0]) == ("Paint", "Primary", red)


# --- the window -----------------------------------------------------------------------------

def test_the_window_shows_the_note_under_its_colours(editor, monkeypatch):
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship_, w, data_: [
        ("Paint 1", "Paint", "Primary", (0.5, 0.5, 0.5, 1.0))])
    monkeypatch.setattr(shipeditor, "colour_note", lambda ship_, w, data_:
                        "Its cockpit keeps its colour.")
    root = testing.obfuscated(plain_save([ship()]))
    s = shipeditor.read(root, "base", 0)
    seen = {}

    def steps(win):
        seen["note"] = str(win.parts["colour_note"].cget("text"))
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", editor.snapshot.data)
    assert seen["note"] == "Its colours: click one to change it. Its cockpit keeps its colour."


def test_the_window_says_so_when_the_model_keeps_all_its_colours(editor, monkeypatch):
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship_, w, data_: [])
    monkeypatch.setattr(shipeditor, "colour_note", lambda ship_, w, data_:
                        "Most of its hull keeps its colour.")
    monkeypatch.setattr(shipeditor, "keeps_colours", lambda ship_, w, data_: True)
    root = testing.obfuscated(plain_save([ship()]))
    s = shipeditor.read(root, "base", 0)
    seen = {}

    def steps(win):
        seen["note"] = str(win.parts["colour_note"].cget("text"))
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", editor.snapshot.data)
    assert seen["note"] == ("Not here: no colour changes how this ship looks. "
                            "Most of its hull keeps its colour.")


# --- the real export ------------------------------------------------------------------------

def _real():
    sets = sorted((GAMEDATA / "sets").glob("*/set.json"))
    for found in reversed(sets):
        made = gamedata.GameData(GAMEDATA, found.parent.name)
        if made.table(shipcolours.TABLE):
            return made
    pytest.skip("no game data with rules.ship_colour_slots here")


@needs_gamedata
def test_the_known_answers_of_the_real_table():
    data = _real()
    sentinel = shipcolours.reach_of(data, SENTINEL)
    assert sentinel.shown == {("Paint", "Primary"), ("Paint", "Alternative1")}
    assert "cockpit" in sentinel.fixed_parts and sentinel.fixed > 0.85
    assert shipcolours.note(sentinel).startswith("Most of its hull keeps its colour.")
    living = shipcolours.reach_of(data, LIVING)
    assert ("BioShip_Cockpit", "Primary") in living.shown
    assert "cockpit" not in living.fixed_parts
    exotic = shipcolours.reach_of(data, EXOTIC)
    assert exotic.fixed > 0.9
    assert shipcolours.note(exotic).startswith("Most of its hull keeps its colour.")
    assert shipcolours.reach_of(data, BIGGS) is None             # a corvette: its modules


@needs_gamedata
def test_the_fabricator_s_colours_against_the_real_table():
    """Every Fabricator colour (each type and paint) lands on a slot its model reads, the
    Shuttle's too: its colours go to the three slots its model reads (Metal Primary, Paint
    Primary, Undercoat Alternative3), not its switched-off config's row."""
    data = _real()
    models = {rec["ship_class"]: m for m, rec in data.table(shipcolours.TABLE).items()
              if isinstance(rec, dict) and rec.get("kind") == "fabricator"}
    seen = {}
    for key in data.table(shipeditor.FABRICATOR_TABLE):
        kind, _sep, paint = key.partition("|")
        texture = [("^SHIP", f"^{paint}")] if paint else []
        s = shipeditor.read(save([ship(model=models[kind])], {3: look(
            ["^X"], "^", [], texture)}), "base", 0, data)
        found = shipeditor.fabricator_slots(s, data)
        reach = shipcolours.reach_of(data, models[kind])
        assert found and all(shipcolours.shows(reach, p, a) for _w, p, a in found), key
        seen[key] = [(p, a) for _w, p, a in found]
        if kind == "Shuttle":       # Edit ship shows a box for each
            assert _slots(shipeditor.colour_slots(s, wanted(s), data)) == seen[key]
    assert seen["Shuttle|"] == [("Metal", "Primary"), ("Paint", "Primary"),
                                ("Undercoat", "Alternative3")]
    assert seen["Dropship|SEVENTEEN"] == [("Undercoat", "Primary"), ("Paint", "Primary"),
                                          ("Paint", "Alternative3")]


@needs_gamedata
def test_the_boxes_each_fabricator_model_shows_with_the_corrected_shares():
    """nmsdata 1.34.1 corrected the shares of Fighter, Hauler, Explorer and Solar, not their
    largest shares: each model shows these slots."""
    data = _real()
    shown = {rec["ship_class"]: shipcolours.reach_of(data, m).shown
             for m, rec in data.table(shipcolours.TABLE).items()
             if isinstance(rec, dict) and rec.get("kind") == "fabricator"}
    trims = {("Paint", "Alternative2"), ("Paint", "Alternative3"), ("Paint", "Primary"),
             ("Undercoat", "Alternative1"), ("Undercoat", "Alternative3"), ("Undercoat", "Primary")}
    assert shown == {
        "Fighter": trims, "Dropship": trims,
        "Sail": {("Paint", "Primary"), ("SailShip_Sails", "Primary"),
                 ("Undercoat", "Alternative1"), ("Undercoat", "Alternative3"),
                 ("Undercoat", "Primary")},
        "Scientific": {("Metal", "Primary"), ("Paint", "Alternative1"), ("Paint", "Alternative2"),
                       ("Paint", "Primary"), ("Undercoat", "Primary")},
        "Shuttle": {("Metal", "Primary"), ("Paint", "Primary"), ("Undercoat", "Alternative3")}}
