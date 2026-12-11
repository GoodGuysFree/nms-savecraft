"""A Shuttle's parts: its parts config (cockpit, reactor core, hull, wings) is offered although
the game keeps it switched off, so a Shuttle can be made with Fabricate in Create ship and have
its parts swapped in Edit ship. Its class is its reactor core's; it has no paints. Made-up data
in temp folders, and the real data when NMS_SAVECRAFT_TEST_GAMEDATA is set (read only)."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabparts, fabship, gamedata, shipcolours, shipeditor
from nms_savecraft.gui import editship, pages_shipslots

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_faball import SHUTTLE, all_tables
from .test_gui import fire
from .test_ship_editor import PSD, applied, node, plain_save, ship
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture


def _part(item, cls=None):
    return {"item": item, "groups": [] if cls else [item], "written": [] if cls else [item],
            "salvage_rule": "All", "sets_class": cls, "heavy_hover": False, "product": True}


#: The Shuttle's config as the game data has it: switched off.
SHUTTLE_PARTS = {
    "Shuttle|SHUTTLE_CORE": {"type": "Shuttle", "slot": "SHUTTLE_CORE", "index": 0,
                             "core": True, "enabled": False,
                             "parts": [_part(f"SHIP_CORE_{c}", c) for c in "CBAS"]},
    "Shuttle|SHUTTLE_COCKPIT": {"type": "Shuttle", "slot": "SHUTTLE_COCKPIT", "index": 1,
                                "core": False, "enabled": False,
                                "parts": [_part("SHUTT_COCKA"), _part("SHUTT_COCKB")]},
    "Shuttle|SHUTTLE_HULL": {"type": "Shuttle", "slot": "SHUTTLE_HULL", "index": 2,
                             "core": False, "enabled": False,
                             "parts": [_part("SHUTT_CYLIN0A"), _part("SHUTT_2CYLIN1A")]},
    "Shuttle|SHUTTLE_WING": {"type": "Shuttle", "slot": "SHUTTLE_WING", "index": 3,
                             "core": False, "enabled": False,
                             "parts": [_part("SHUTT_WINGA"), _part("SHUTT_WINGD")]},
}


def _share(palette, alt, share):
    return {"palette": palette, "colour_alt": alt, "share": share, "min": 0.0, "max": share,
            "show": share >= 0.01}


#: rules.ship_colour_slots for the Shuttle as nmsdata 1.34.1 has it: no Fabricator record (its
#: config is off), and its model reads neither Paint Alternative1 nor Alternative2.
SHUTTLE_COLOURS = {
    "ship_class": "Shuttle", "kind": "fabricator", "fabricator": None,
    "fabricator_note": "Fabricator config disabled: the game never fabricates this type",
    "slots": [_share("Metal", "Primary", 0.277), _share("Paint", "Primary", 0.149),
              _share("Undercoat", "Alternative3", 0.027),
              _share("Undercoat", "Alternative1", 0.001)],
    "fixed": {"share": 0.5}, "fixed_parts": []}
READ = [("Metal", "Primary"), ("Paint", "Primary"), ("Undercoat", "Alternative3")]


def data_at(root: Path) -> gamedata.GameData:
    made = all_tables()
    made["rules.fabricator_parts"].update(SHUTTLE_PARTS)
    made[fabship.COLOURS]["Shuttle|"] = {
        "slots": [["Paint", "Primary"], ["Paint", "Alternative1"], ["Paint", "Alternative2"]],
        "defaults": [18, 15, 8], "palette_id": "", "enabled": False, "texture_group": "",
        "label": None}
    made[shipcolours.TABLE] = {"globals": {"drop_below": 0.01}, SHUTTLE: SHUTTLE_COLOURS}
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
    return data_at(tmp_path / "shuttle")


def built_shuttle(data, cls="B"):
    slots = fabparts.slots_of(data, "Shuttle")
    chosen = fabparts.random_parts(slots, cls, random.Random(3))
    root = testing.obfuscated(plain_save([ship("Swift")]))
    after = applied(root, fabship.make(root, 3, "Shuttle", chosen, data, rng=random.Random(3)))
    return after, chosen


def test_the_shuttle_s_parts_are_offered_with_a_reactor_core(data):
    slots = fabparts.slots_of(data, "Shuttle")
    assert [s.slot for s in slots] == ["SHUTTLE_CORE", "SHUTTLE_COCKPIT", "SHUTTLE_HULL",
                                       "SHUTTLE_WING"]
    assert [s.core for s in slots] == [True, False, False, False]


def test_a_fabricated_shuttle_s_class_is_its_core_s_and_it_has_no_paint(data):
    after, chosen = built_shuttle(data, "A")
    s = shipeditor.read(after, "base", 3, data)
    assert s.model == SHUTTLE and s.built and s.cls == "A"
    assert set(s.groups) == {f"^{chosen[k]}" for k in chosen if k != "SHUTTLE_CORE"}
    assert shipeditor.ship_parts(s, data) == chosen
    custom = node(after, *PSD, "CharacterCustomisationData", 6, "CustomData")
    assert api.items(custom, "TextureOptions") == []
    assert shipeditor.paints("Shuttle", data) == []
    # the slots its model reads (rules.ship_colour_slots), not the switched-off config's row
    assert shipeditor.fabricator_slots(s, data) == [
        (w, p, a) for w, (p, a) in zip(("Primary", "Secondary", "Accent"), READ)]


def test_a_fabricated_shuttle_s_colours_go_to_the_slots_its_model_reads(data, monkeypatch):
    monkeypatch.setattr(fabship, "palette_colour", lambda data_, palette, index: [
        index / 100, 0.0, 0.0, 1.0])
    after, _chosen = built_shuttle(data)
    custom = node(after, *PSD, "CharacterCustomisationData", 6, "CustomData")
    held = [(str(api.get(c, "Palette", "Palette")), str(api.get(c, "Palette", "ColourAlt")),
             api.get(c, "Colour")[0]) for c in api.items(custom, "Colours")]
    # the Fabricator's default indices of the Shuttle's row, in group order
    assert held == [(p, a, i / 100) for (p, a), i in zip(READ, (18, 15, 8))]


def test_the_editor_shows_a_shuttle_s_parts_and_no_paint(editor, data):
    after, _chosen = built_shuttle(data)
    s = shipeditor.read(after, "base", 3, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["slots"] = list(p["parts"])
        seen["paint"] = bool(p["paint"].master.winfo_manager())
        seen["class_on"] = p["class"].instate(["!disabled"])
        box = p["parts"]["SHUTTLE_CORE"][0]
        box.current(3)                              # an S core
        fire(box, "<<ComboboxSelected>>")
        seen["class"] = p["class"].get()
        p["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert seen["slots"] == ["SHUTTLE_CORE", "SHUTTLE_COCKPIT", "SHUTTLE_HULL", "SHUTTLE_WING"]
    assert seen["paint"] is False and seen["class_on"] is False and seen["class"] == "S class"
    assert got.cls == "S" and got.parts["SHUTTLE_CORE"] == "SHIP_CORE_S"


def test_create_ship_offers_fabricate_for_a_shuttle(editor, data):
    kinds = fabship.types(data)
    seen = {}

    def steps():
        win = next(w for w in editor.winfo_children() if getattr(w, "parts", {}).get("create"))
        p = win.parts
        p["type"].current(kinds.index("Shuttle"))
        fire(p["type"], "<<ComboboxSelected>>")
        seen["fab_on"] = p["fabricate"].instate(["!disabled"])
        p["create"].invoke()
    editor.after(200, steps)
    got = pages_shipslots.ask_create(editor, data, kinds)
    assert seen["fab_on"] is True and got[0] == "Shuttle" and got[2] is True


@needs_gamedata
def test_the_real_shuttle_config_has_four_slots_and_twenty_four_groups():
    sets = sorted((GAMEDATA / "sets").glob("*/set.json"))
    real = gamedata.GameData(GAMEDATA, sets[-1].parent.name)
    slots = fabparts.slots_of(real, "Shuttle")
    assert [s.words for s in slots] == ["Reactor core", "Cockpit", "Hull", "Wings"]
    assert sum(len(s.parts) for s in slots if not s.core) == 24
