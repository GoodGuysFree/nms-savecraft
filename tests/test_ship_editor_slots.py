"""Edit ship...'s slots: each grid's size within the cap for the ship's type and
class (rules.inventory_limits, as Open all slots reads it; cargo has none in the game data, so
it is greyed), never closing a slot that holds something; and which technology slots are
supercharged (past the game's count asked about, never refused), refused with a class change or a
repair in the same change.
Made-up saves and game data in temp folders; the window is answered here."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, shipeditor
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship

from .test_ship_editor import (FIGHTER, PSD, S_FIGHTER, _rows, applied, node, plain_save,
                               ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture

CAPS = {"Inventory": (10, 12, 100), "Inventory_TechOnly": (10, 6, 60),
        "Inventory_Cargo": (0, 0, 0)}


def game_data(root: Path) -> gamedata.GameData:
    tables = {
        "rules.inventory": {
            "ShipBaseStatsData": {"game": {"Fighter": {"BaseStatsPerClass": {
                "S": _rows(S_FIGHTER), "A": _rows(S_FIGHTER), "C": _rows(S_FIGHTER)}}}},
            "GenerationData": {"game": {"GenerationDataPerSizeType": {
                "FgtMedium": {"MaxNumSpecialTechSlots": 4,
                              "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}}}}}},
        "assets.ships": {FIGHTER: {"ship_class": "Fighter"}},
        "rules.inventory_limits": {
            f"Ship.Fighter.{c}.{f}": {"max_width": w, "max_height": h,
                                      "max_slots": {"S": n, "A": n // 2, "C": n // 4}[c],
                                      "confidence": "likely"}
            for c in ("S", "A", "C") for f, (w, h, n) in CAPS.items()},
    }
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


def item(x, y, kind="Product"):
    return {"Type": {"InventoryType": kind}, "Id": "^CASING", "Amount": 1, "MaxAmount": 10,
            "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
            "Index": {"X": x, "Y": y}}


def slotted(general=10, tech=6, items=(), charged=((0, 0),)):
    s = ship()
    for f, n in (("Inventory", general), ("Inventory_TechOnly", tech)):
        s[f]["ValidSlotIndices"] = [{"X": i % 10, "Y": i // 10} for i in range(n)]
        s[f]["Width"], s[f]["Height"] = 10, max(1, (n + 9) // 10)
    s["Inventory"]["Slots"] = [item(x, y) for x, y in items]
    s["Inventory_TechOnly"]["SpecialSlots"] = [
        {"Type": {"InventorySpecialSlotType": "TechBonus"}, "Index": {"X": x, "Y": y}}
        for x, y in charged] + [{"Type": {"InventorySpecialSlotType": "BlockedByBrokenTech"},
                                 "Index": {"X": 5, "Y": 0}}]
    return s


def save(s):
    return testing.obfuscated(plain_save([s]))


def valid_of(root, f):
    return [(api.get(v, "X"), api.get(v, "Y"))
            for v in api.items(node(root, *PSD, "ShipOwnership", 0, f), "ValidSlotIndices")]


def charged_of(root):
    return [(api.get(s, "Index", "X"), api.get(s, "Index", "Y"), str(api.get(
        s, "Type", "InventorySpecialSlotType")))
            for s in api.items(node(root, *PSD, "ShipOwnership", 0, "Inventory_TechOnly"),
                               "SpecialSlots")]


# --- grid sizes -------------------------------------------------------------------------------

def test_the_caps_are_the_game_data_s_for_its_type_and_class_and_cargo_has_none(data):
    s = shipeditor.read(save(slotted()), "base", 0, data)
    caps = shipeditor.grid_caps(s, "S", data)
    assert {f: c["max_slots"] for f, c in caps.items()} == {"Inventory": 100,
                                                            "Inventory_TechOnly": 60}
    assert shipeditor.grid_caps(s, "A", data)["Inventory"]["max_slots"] == 50
    assert shipeditor.grid_caps(s, "S", None) == {}


def test_a_grid_grows_row_by_row_within_its_cap(data):
    root = save(slotted())
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, sizes={"Inventory": 24}), data=data)
    after = applied(root, edit)
    assert valid_of(after, "Inventory") == [(i % 10, i // 10) for i in range(24)]
    assert node(after, *PSD, "ShipOwnership", 0, "Inventory", "Height") == 3
    assert edit.what == "edit ship 'Swift': general inventory 10 to 24 slots"
    with pytest.raises(EditError, match="at most 100"):
        shipeditor.edit(root, s, wanted(s, sizes={"Inventory": 101}), data=data)
    with pytest.raises(EditError, match="keeps its size"):
        shipeditor.edit(root, s, wanted(s, sizes={"Inventory_Cargo": 5}), data=data)


def test_the_cap_follows_the_class_chosen(data):
    root = save(slotted())
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="at most 50"):
        shipeditor.edit(root, s, wanted(s, cls="A", sizes={"Inventory": 60}), data=data)


def test_shrinking_closes_the_last_empty_slots_and_never_one_that_holds_something(data):
    root = save(slotted(items=[(1, 0)]))
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, sizes={"Inventory": 4}),
                                          data=data))
    assert valid_of(after, "Inventory") == [(0, 0), (1, 0), (2, 0), (3, 0)]
    full = save(slotted(items=[(8, 0), (9, 0)]))
    s = shipeditor.read(full, "base", 0, data)
    with pytest.raises(EditError, match="2 slots to close hold something"):
        shipeditor.edit(full, s, wanted(s, sizes={"Inventory": 5}), data=data)
    tech = save(slotted(charged=((5, 0),)))
    s = shipeditor.read(tech, "base", 0, data)
    with pytest.raises(EditError, match="supercharged slot would be closed"):
        shipeditor.edit(tech, s, wanted(s, sizes={"Inventory_TechOnly": 3}), data=data)


# --- supercharged slots -----------------------------------------------------------------------

def test_the_supercharged_slots_are_the_ones_chosen_up_to_the_game_s_count(data):
    root = save(slotted())
    s = shipeditor.read(root, "base", 0, data)
    assert s.charged == ((0, 0),) and shipeditor.charge_count(s, "S", data) == 4
    edit = shipeditor.edit(root, s, wanted(s, charged=((1, 0), (2, 0))), data=data)
    assert charged_of(applied(root, edit)) == [(5, 0, "BlockedByBrokenTech"),
                                               (1, 0, "TechBonus"), (2, 0, "TechBonus")]
    assert edit.what == "edit ship 'Swift': 2 supercharged slots chosen"
    # past the game's count: asked, never refused (the count is only the game's)
    five = shipeditor.edit(root, s, wanted(s, charged=tuple((x, 0) for x in range(5))),
                           data=data)
    assert [c for c in charged_of(applied(root, five)) if c[2] == "TechBonus"] == [
        (x, 0, "TechBonus") for x in range(5)]
    assert five.ask == ("Change this ship? The game itself gives an S-class ship 4 "
                        "supercharged slots; this gives it 5.")
    assert not edit.ask                 # within the count: nothing to say
    with pytest.raises(EditError, match="not an open slot"):
        shipeditor.edit(root, s, wanted(s, charged=((9, 5),)), data=data)
    grown = shipeditor.edit(root, s, wanted(s, sizes={"Inventory_TechOnly": 12},
                                            charged=((1, 1),)), data=data)
    assert (1, 1, "TechBonus") in charged_of(applied(root, grown))


def test_supercharged_slots_chosen_where_the_data_gives_no_count_are_asked_about(data,
                                                                                 monkeypatch):
    root = save(slotted())
    s = shipeditor.read(root, "base", 0, data)
    monkeypatch.setattr(shipeditor, "charge_count", lambda ship, cls, d: None)
    edit = shipeditor.edit(root, s, wanted(s, charged=((1, 0), (2, 0))), data=data)
    assert (1, 0, "TechBonus") in charged_of(applied(root, edit))
    assert edit.ask == ("Change this ship? The game data does not say how many supercharged "
                        "slots the game gives it.")


def test_choosing_supercharged_slots_with_a_new_class_is_refused_as_repair_is(data):
    root = save(slotted())
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="one at a time"):
        shipeditor.edit(root, s, wanted(s, cls="A", charged=((1, 0),)), data=data)
    assert not shipeditor.changed(s, wanted(s, charged=((0, 0),)))


# --- the window -------------------------------------------------------------------------------

def test_the_window_sizes_grids_and_has_no_supercharged_picker(editor, monkeypatch):
    """No supercharged-slot picker here: choosing supercharged slots works better on the
    inventory pages."""
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, x in enumerate(page.saves) if x.place.slot == 1))
    page._picked()
    data = editor.snapshot.data
    s = dataclasses.replace(shipeditor.read(page.root, "base", 0, data),
                            valid={"Inventory": tuple((x, 0) for x in range(10)),
                                   "Inventory_TechOnly": tuple((x, 0) for x in range(6)),
                                   "Inventory_Cargo": ()})
    monkeypatch.setattr(shipeditor, "grid_caps", lambda ship, cls, d: {
        "Inventory": {"max_width": 10, "max_height": 12, "max_slots": 100},
        "Inventory_TechOnly": {"max_width": 10, "max_height": 6, "max_slots": 60}})
    seen = {}

    def steps(win):
        var, spin, note = win.parts["sizes"]["Inventory"]
        seen["note"] = note.cget("text")
        seen["cargo"] = "Inventory_Cargo" not in win.parts["sizes"]   # no Cargo row
        seen["charge"] = "charge" in win.parts
        var.set("20")
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert seen["note"].startswith("slots, up to 100") and seen["cargo"]
    assert not seen["charge"]
    assert got.sizes == {"Inventory": 20} and got.charged is None


def test_max_sets_every_grid_to_its_cap_in_both_modes(editor, monkeypatch):
    """A Max button: General and Technology at their caps for
    the type and class chosen, never fewer than they have; in a seed ship's window and a
    Fabricator ship's alike."""
    from .test_fabparts import built
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, x in enumerate(page.saves) if x.place.slot == 1))
    page._picked()
    data = editor.snapshot.data
    seed_ship = dataclasses.replace(shipeditor.read(page.root, "base", 0, data),
                                    valid={"Inventory": tuple((x, 0) for x in range(10)),
                                           "Inventory_TechOnly": tuple((x, 0) for x in range(9)),
                                           "Inventory_Cargo": ()})
    monkeypatch.setattr(shipeditor, "grid_caps", lambda ship, cls, d: {
        "Inventory": {"max_width": 10, "max_height": 12, "max_slots": 48},
        "Inventory_TechOnly": {"max_width": 10, "max_height": 6, "max_slots": 8}})
    seen = {}

    def steps(win):
        seen["on"] = win.parts["max_slots"].instate(["!disabled"])
        win.parts["max_slots"].invoke()
        seen["now"] = {f: v[0].get() for f, v in win.parts["sizes"].items()}
        win.parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, seed_ship, "Swift", data)
    assert seen["on"] is True
    assert seen["now"] == {"Inventory": "48", "Inventory_TechOnly": "9"}   # 9 kept, not 8
    assert got.sizes == {"Inventory": 48}

    def built_steps(win):
        seen["built"] = bool(win.parts["max_slots"].winfo_manager())
        win.parts["cancel"].invoke()
    _drive(editor, built_steps)
    editship.dialog(editor, shipeditor.read(built(), "base", 0, data), "Swift", data)
    assert seen["built"] is True
