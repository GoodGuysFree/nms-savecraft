"""A slot's actions on every slot picked (damage, supercharge, open and so on): each acts, in one
change, on the picked slots it applies to; an action that moves one stack at a time is greyed,
saying why. Made-up saves."""
from __future__ import annotations

import json
import tkinter as tk
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError
from nms_savecraft.gui import pages_inventory

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_edits import TECH, data_root, inv, slot, specials, tech_save
from .test_inventory_grid import _click
from .test_inventory_paste import _ctrl_click, _page, _ship

SUIT_TECH = ("BaseContext", "PlayerStateData", "Inventory_TechOnly")


def _after(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def _suit(*slots_):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"Inventory": inv(), "Inventory_TechOnly": inv(*slots_)}}})


def _refs(root, where, cells):
    found = ie.inventory(root, where)
    return [ie.SlotRef(found.where, s.number, s.item, s.x, s.y) for s in found.slots
            if (s.x, s.y) in set(cells)]


def _tech(root, where):
    return {(s.x, s.y): (s.amount, s.damage, s.installed)
            for s in ie.inventory(root, where).slots}


# --- the edits ---------------------------------------------------------------------------------

def test_several_technologies_are_damaged_repaired_and_recharged_in_one_change():
    root = _suit(slot("JET1", 10, 100, 0, 0, "Technology"),
                 slot("SHIELD", 5, 50, 1, 0, "Technology"))
    refs = _refs(root, SUIT_TECH, [(0, 0), (1, 0)])
    damaged = ie.damage_many(root, refs)
    assert "2" in damaged.what
    after = _after(root, damaged)
    assert {c: v[1] for c, v in _tech(after, SUIT_TECH).items()} == {(0, 0): 1.0, (1, 0): 1.0}
    fixed = _after(after, ie.repair_many(after, _refs(after, SUIT_TECH, [(0, 0), (1, 0)])))
    assert {c: v[1] for c, v in _tech(fixed, SUIT_TECH).items()} == {(0, 0): 0.0, (1, 0): 0.0}
    full = _after(fixed, ie.fill_many(fixed, _refs(fixed, SUIT_TECH, [(0, 0), (1, 0)])))
    assert {c: v[0] for c, v in _tech(full, SUIT_TECH).items()} == {(0, 0): 100, (1, 0): 50}


def test_several_slots_are_damaged_and_repaired_in_one_change():
    # a ship's empty slots, as the game damages them
    root = tech_save()
    edit = ie.damage_slots(root, TECH, [(1, 0), (3, 0)])
    assert "2 slots" in edit.what
    after = _after(root, edit)
    assert ie.damaged_cells(ie.inventory(after, TECH)) == {(1, 0), (3, 0)}
    with pytest.raises(EditError, match="only an empty slot"):
        ie.damage_slots(after, TECH, [(1, 0), (2, 0)])
    mended = _after(after, ie.repair_slots(after, TECH, [(3, 0)]))
    assert ie.damaged_cells(ie.inventory(mended, TECH)) == {(1, 0)}
    # one slot: as before
    assert ie.damage_slot(root, TECH, 1, 0).what.startswith("damage a slot of")


def test_several_slots_are_supercharged_in_one_change_and_past_the_game_s_count_it_asks(tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = tech_save("B")                           # B: up to 2 (class + 1), first 3 columns
    edit = ie.supercharge_slots(root, TECH, [(1, 0), (2, 0)], data)
    assert not edit.ask and len(edit.changes) == 1 and "2 slots" in edit.what
    assert specials(_after(root, edit), TECH) == [(1, 0), (2, 0)]
    assert "Supercharge 3 more anyway?" in ie.supercharge_slots(
        root, TECH, [(0, 0), (1, 0), (2, 0)], data).ask
    assert "first 3 columns" in ie.supercharge_slots(root, TECH, [(1, 0), (3, 0)], data).ask
    # one slot: as before
    assert ie.supercharge(root, TECH, 0, 0, data).what.startswith("supercharge a slot")


# --- the menu ----------------------------------------------------------------------------------

def _menu(page, monkeypatch, x, y) -> dict:
    """The menu's entries, label -> (state, entry index), and the menu itself."""
    shown = {}

    def popup(menu, *_a):
        shown["menu"] = menu
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "command":
                shown[menu.entrycget(i, "label")] = (menu.entrycget(i, "state"), i)
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    monkeypatch.setattr(pages_inventory, "popup", lambda menu, *_a: popup(menu))
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0))
    return shown


def _picked_two(app):
    page = _page(app)
    a, b = sorted((s.x, s.y) for s in page.container.slots if s.item)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a, b}
    return page, a, b


def test_damage_the_slot_with_two_picked_damages_both(editable, monkeypatch):
    # a ship's empty slots: the game damages no other
    app, _asked, _live = editable
    _page(app)
    page = _ship(app)
    a, b = ie.free_slots(page.container)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    shown = _menu(page, monkeypatch, *a)
    assert "Damage the slots (2)" in shown, sorted(k for k in shown if k != "menu")
    first = app.snapshot
    shown["menu"].invoke(shown["Damage the slots (2)"][1])
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert ie.damaged_cells(app.pages["inventories"].container) == {a, b}


def test_remove_with_two_picked_removes_both(editable, monkeypatch):
    app, _asked, _live = editable
    page, a, b = _picked_two(app)
    shown = _menu(page, monkeypatch, *a)
    assert "Remove (2)" in shown
    first = app.snapshot
    shown["menu"].invoke(shown["Remove (2)"][1])
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert not [s for s in app.pages["inventories"].container.slots if s.item]


def test_an_action_on_one_stack_at_a_time_is_greyed_with_several_picked(editable, monkeypatch):
    app, _asked, _live = editable
    page, a, _b = _picked_two(app)
    shown = _menu(page, monkeypatch, *a)
    greyed = [k for k in shown if k != "menu" and k.startswith("Duplicate")]
    assert greyed and shown[greyed[0]][0] == "disabled" and "one at a time" in greyed[0]


def test_one_picked_keeps_the_menu_as_it_was(editable, monkeypatch):
    app, _asked, _live = editable
    page = _page(app)
    a = sorted((s.x, s.y) for s in page.container.slots if s.item)[0]
    _click(page, *a)
    shown = _menu(page, monkeypatch, *a)
    c = page.container                  # Damage the slot only where the game damages slots
    assert any(k.startswith("Damage the slot") for k in shown) == (
        (c.owner, c.field) in ie.DAMAGE_FAMILIES) and "Remove" in shown
    assert shown[next(k for k in shown if k.startswith("Duplicate"))][0] == "normal"


def test_a_supercharged_slot_is_unsupercharged_alone_or_several_at_once(tmp_path):
    """GGF 2026-12-29: un-supercharge a single slot; its technology stays."""
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = tech_save("B")
    charged = _after(root, ie.supercharge_slots(root, TECH, [(0, 0), (1, 0), (2, 0)], data))
    one = ie.unsupercharge_slots(charged, TECH, [(1, 0)], data)
    assert one.what.startswith("unsupercharge a slot") and not one.ask
    assert specials(_after(charged, one), TECH) == [(0, 0), (2, 0)]
    both = ie.unsupercharge_slots(charged, TECH, [(0, 0), (2, 0)], data)
    assert "2 slots" in both.what and specials(_after(charged, both), TECH) == [(1, 0)]
    with pytest.raises(EditError, match="not supercharged"):
        ie.unsupercharge_slots(charged, TECH, [(3, 0)], data)
    assert ie.charged_cells(ie.inventory(charged, TECH), data) == {(0, 0), (1, 0), (2, 0)}
