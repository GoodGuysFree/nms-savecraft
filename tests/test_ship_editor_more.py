"""Four more things in Edit ship...: Best stats for its class (each stat at the
top of its class's range), Make it the current ship (PrimaryShip, as Make it my current ship
does; greyed while the player is in a ship), Repair its damaged parts (as Repair all repairs its
technology inventory; the count on it) and Paste a seed (a seed found in a pasted line). Made-up
saves and game data in temp folders; the window is answered here."""
from __future__ import annotations

import dataclasses

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import shipeditor
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship

from .test_ship_editor import (PSD, S_FIGHTER, applied, data, node, plain_save,  # noqa: F401
                               ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixtures


def tech(item, x, damage=0.0, installed=True):
    return {"Type": {"InventoryType": "Technology"}, "Id": f"^{item}", "Amount": 100,
            "MaxAmount": 100, "DamageFactor": damage, "FullyInstalled": installed,
            "AddedAutomatically": False, "Index": {"X": x, "Y": 0}}


def damaged_ship(name="Swift", seed=0x51):
    s = ship(name, seed=seed)
    s["Inventory_TechOnly"]["Slots"] = [tech("SHIPJUMP1", 0, damage=1.0),
                                       tech("LAUNCHER", 1, installed=False),
                                       tech("SHIPGUN1", 2)]
    s["Inventory_TechOnly"]["ValidSlotIndices"] = [{"X": x, "Y": 0} for x in range(5)]
    return s


def save(ships, primary=0, state=None):
    root = plain_save(ships)
    root["BaseContext"]["PlayerStateData"]["PrimaryShip"] = primary
    if state:
        root["BaseContext"]["SpawnStateData"] = {"LastKnownPlayerState": state}
    return testing.obfuscated(root)


def tech_slots(root, slot=1):
    return [(str(api.get(s, "Id")), api.get(s, "DamageFactor"), api.get(s, "FullyInstalled"))
            for s in api.items(node(root, *PSD, "ShipOwnership", slot, "Inventory_TechOnly"),
                               "Slots")]


# --- Paste a seed -----------------------------------------------------------------------------

@pytest.mark.parametrize("text,seed", [
    ("0x00A1B2C3D4E5F607", 0x00A1B2C3D4E5F607),
    ("Found a gold S-class! seed 0x1A2B3C (Euclid) enjoy", 0x1A2B3C),
    ("seed: 4119460776 from discord", 4119460776),
    ("  12345  ", 12345),
])
def test_a_seed_is_found_in_a_pasted_line(text, seed):
    assert shipeditor.seed_in_text(text) == seed


def test_no_seed_in_words_alone():
    assert shipeditor.seed_in_text("what a ship") is None
    assert shipeditor.seed_in_text("") is None
    assert shipeditor.seed_in_text("99999999999999999999999") is None    # above 64 bits


# --- Best stats for its class -----------------------------------------------------------------

def test_best_stats_are_the_top_of_its_class_s_range_never_above(data):
    s = shipeditor.read(save([ship()]), "base", 0, data)
    best = shipeditor.best_stats(s)
    assert best == {sid: hi for sid, _lo, hi in S_FIGHTER}
    assert all(not x.outside(best[x.sid]) for x in s.stats)
    root = save([ship()])
    edit = shipeditor.edit(root, s, wanted(s, stats=best), data=data)
    assert not edit.ask                                     # inside the range, above the roll
    assert shipeditor.best_stats(shipeditor.read(root, "base", 0, None)) == {}


# --- Make it the current ship -----------------------------------------------------------------

def test_it_is_made_the_current_ship_by_primaryship_alone(data):
    root = save([ship(), ship("Two", seed=0x52)])
    s = shipeditor.read(root, "base", 1, data)
    assert not s.current and shipeditor.current_why(s) == ""
    edit = shipeditor.edit(root, s, wanted(s, current=True), data=data)
    assert len(edit.changes) == 1
    assert node(applied(root, edit), *PSD, "PrimaryShip") == 1
    assert edit.what == "edit ship 'Two': the current ship"


def test_make_current_is_greyed_for_the_one_in_use_and_while_the_player_is_in_a_ship(data):
    root = save([ship(), ship("Two", seed=0x52)])
    assert shipeditor.current_why(shipeditor.read(root, "base", 0, data))
    aboard = save([ship(), ship("Two", seed=0x52)], state="InShipLanded")
    s = shipeditor.read(aboard, "base", 1, data)
    assert s.aboard and shipeditor.current_why(s) == shipeditor.ABOARD_WHY
    with pytest.raises(EditError, match="not made the current ship"):
        shipeditor.edit(aboard, s, wanted(s, current=True), data=data)
    on_foot = save([ship(), ship("Two", seed=0x52)], state="OnFoot")
    assert shipeditor.current_why(shipeditor.read(on_foot, "base", 1, data)) == ""


# --- Repair its damaged parts -----------------------------------------------------------------

def test_its_damaged_parts_are_counted_and_repaired_as_repair_all_repairs_them(data):
    root = save([ship(), damaged_ship("Two", seed=0x52)])
    s = shipeditor.read(root, "base", 1, data)
    assert s.damaged == 2 and shipeditor.repair_why(s) == ""
    edit = shipeditor.edit(root, s, wanted(s, repair=True), data=data)
    assert tech_slots(applied(root, edit)) == [("^SHIPJUMP1", 0.0, True),
                                               ("^LAUNCHER", 0.0, True),
                                               ("^SHIPGUN1", 0.0, True)]
    assert edit.what == "edit ship 'Two': 2 damaged parts repaired"


def test_nothing_to_repair_is_greyed_and_refused(data):
    root = save([ship()])
    s = shipeditor.read(root, "base", 0, data)
    assert s.damaged == 0 and shipeditor.repair_why(s)
    assert not shipeditor.changed(s, wanted(s, repair=True))
    with pytest.raises(EditError, match="Nothing is repaired"):
        shipeditor.edit(root, s, wanted(s, repair=True), data=data)


# --- the window -------------------------------------------------------------------------------

def _find(win, cls, text=None):
    stack, out = [win], []
    while stack:
        w = stack.pop()
        stack += w.winfo_children()
        if w.winfo_class() == cls and (text is None or str(w.cget("text")) == text):
            out.append(w)
    return out


def test_the_window_pastes_a_seed_sets_best_stats_and_chooses_current_and_repair(editor):
    page = editor.show("shipslots")
    data = editor.snapshot.data
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 1))
    page._picked()
    s = dataclasses.replace(shipeditor.read(page.root, "base", 0, data), current=False,
                            damaged=3)
    seen = {}

    def steps(win):
        parts = win.parts
        parts["paste"].insert(0, "my S-class: seed 0x00000000DEADBEEF, Euclid")
        seen["seed"] = parts["seed"].get()
        seen["pasted"] = parts["pasted"].cget("text")
        parts["best"].invoke()
        seen["best"] = {sid: v.get() for sid, (v, _w, _f) in parts["stats"].items()}
        seen["repair"] = parts["repair"].cget("text")
        parts["current"].invoke()
        parts["repair"].invoke()
        parts["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert seen["seed"] == "0x00000000DEADBEEF"
    assert seen["pasted"].startswith("Seed 0x00000000DEADBEEF")
    assert seen["best"] == {"SHIP_DAMAGE": "90", "SHIP_SHIELD": "38", "SHIP_HYPERDRIVE": "0",
                            "SHIP_AGILE": "45"}
    assert seen["repair"] == "Repair its 3 damaged parts"
    assert got.seed == 0xDEADBEEF and got.current and got.repair
    assert got.stats["SHIP_DAMAGE"] == 90.0


def test_the_window_greys_what_it_cannot_do_saying_why(editor):
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 1))
    page._picked()
    s = shipeditor.read(page.root, "base", 0)               # in use, nothing damaged
    seen = {}

    def steps(win):
        seen["current"] = win.parts["current"].instate(["disabled"])
        seen["repair"] = (win.parts["repair"].instate(["disabled"]),
                          win.parts["repair"].cget("text"))
        seen["note"] = win.parts["this_note"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    assert editship.dialog(editor, s, "Swift", None) is None
    assert seen["current"] and seen["repair"] == (True, "Repair its damaged parts (none)")
    assert "it is the one in use" in seen["note"] and "nothing in its technology" in seen["note"]


def test_a_fabricator_ship_s_paste_box_takes_its_name_seed(editor):
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 1))
    page._picked()
    s = dataclasses.replace(shipeditor.read(page.root, "base", 0), groups=("^FIGHT_COCKA",))
    seen = {}

    def steps(win):
        seen["off"] = win.parts["paste"].instate(["disabled"])
        win.parts["paste"].insert(0, "seed 0x00000000DEADBEEF")
        seen["said"] = win.parts["pasted"].cget("text")
        seen["seed"] = win.parts["seed"].get()
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", None)
    assert not seen["off"] and seen["seed"] == "0x00000000DEADBEEF"
    assert seen["said"].startswith("Seed 0x00000000DEADBEEF") and "picture" not in seen["said"]


def test_undo_takes_a_held_change_back(editor, monkeypatch):
    """The change is an ordinary held change: Undo takes it back."""
    from nms_savecraft.gui import actions
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 1))
    page._picked()
    monkeypatch.setattr(editship, "dialog", lambda app, s, n, d: shipeditor.Wanted(
        s.seed, s.legacy, stats=shipeditor.best_stats(s)))
    with testing.game_closed():
        page.edit_ship(0)
        assert len(editor.held) == 1
        actions.undo_held(editor)
    assert not editor.held
