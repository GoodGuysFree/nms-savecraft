"""A damaged slot as the game makes one (slots damaged the old way showed nothing special in
the game): a placeholder technology (SHIPSLOT_DMG<n>, WEAPSLOT_DMG<n>) in an
empty slot of a ship's or a multi-tool's inventory, with a BlockedByBrokenTech entry at the same
index; repaired, an ordinary empty slot again. The Broken entry Savecraft wrote before makes the
game drop what the slot holds on load: it is pointed out, and Repair the slot takes it away.
Made-up saves."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError
from nms_savecraft.gui import pages_inventory

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_edits import TECH, save, tech_save
from .test_inventory_grid import _click
from .test_inventory_paste import _page, _ship

PSD = ("BaseContext", "PlayerStateData")
SUIT = PSD + ("Inventory",)
SHIP = PSD + ("ShipOwnership", 0, "Inventory")
CARGO = PSD + ("ShipOwnership", 0, "Inventory_Cargo")
TOOL = PSD + ("Multitools", 0, "Store")
SHIPSLOT = re.compile(r"SHIPSLOT_DMG(?:[1-9]|1[0-2])")


def _after(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def _held(root, where):
    return {(s.x, s.y): s for s in ie.inventory(root, where).slots if s.item}


def _special(root, where, kind):
    return {(s.x, s.y) for s in ie.inventory(root, where).special if s.kind == kind}


# --- the edits ---------------------------------------------------------------------------------

def test_a_damaged_slot_is_the_game_s_placeholder_and_its_blocked_entry():
    root = tech_save()
    after = _after(root, ie.damage_slot(root, TECH, 1, 0))
    s = _held(after, TECH)[(1, 0)]
    assert SHIPSLOT.fullmatch(s.item) and ie.placeholder(s)
    assert (s.kind, s.amount, s.max_amount, s.damage, s.installed) == (
        "Technology", 1, 100, 1.0, True)
    node = ie._node(after, ie._where_slot(ie.inventory(after, TECH), s))
    assert api.get(node, "AddedAutomatically") is False
    assert _special(after, TECH, ie.BLOCKED_SLOT) == {(1, 0)}
    assert not _special(after, TECH, ie.BROKEN_SLOT)
    assert ie.damaged_cells(ie.inventory(after, TECH)) == {(1, 0)}


def test_a_ship_s_general_inventory_and_a_multi_tool_take_one_too():
    root = tech_save()
    general = _after(root, ie.damage_slot(root, SHIP, 0, 0))
    assert SHIPSLOT.fullmatch(_held(general, SHIP)[(0, 0)].item)
    tool = _after(root, ie.damage_slot(root, TOOL, 1, 0))
    assert re.fullmatch(r"WEAPSLOT_DMG(?:[1-9]|1[0-2])", _held(tool, TOOL)[(1, 0)].item)
    assert _special(tool, TOOL, ie.BLOCKED_SLOT) == {(1, 0)}


def test_only_an_empty_open_slot_of_a_ship_or_a_multi_tool_is_damaged():
    root = tech_save()
    with pytest.raises(EditError, match="only an empty slot"):
        ie.damage_slot(root, TECH, 0, 0)                        # holds a technology
    for where in (SUIT, CARGO, PSD + ("FreighterInventory",), PSD + ("Chest2Inventory",)):
        with pytest.raises(EditError, match="ship's or a multi-tool's"):
            ie.damage_slot(root, where, 0, 1 if where == SUIT else 0)
    with pytest.raises(EditError, match="not open"):
        ie.damage_slot(root, TECH, 9, 9)
    assert ie.slot_damage_refused(ie.inventory(root, TECH), 1, 0) == ""
    assert "empty" in ie.slot_damage_refused(ie.inventory(root, TECH), 0, 0)


def test_several_empty_slots_are_damaged_in_one_change_and_repaired():
    root = tech_save()
    after = _after(root, ie.damage_slots(root, TECH, [(1, 0), (2, 0)]))
    assert {c for c, s in _held(after, TECH).items() if ie.placeholder(s)} == {(1, 0), (2, 0)}
    assert _special(after, TECH, ie.BLOCKED_SLOT) == {(1, 0), (2, 0)}
    one = _after(after, ie.repair_slot(after, TECH, 1, 0))
    assert (1, 0) not in _held(one, TECH) and (1, 0) in ie.free_slots(ie.inventory(one, TECH))
    assert _special(one, TECH, ie.BLOCKED_SLOT) == {(2, 0)}
    none = _after(one, ie.repair_slots(one, TECH))
    assert not ie.damaged_cells(ie.inventory(none, TECH))
    assert not _special(none, TECH, ie.BLOCKED_SLOT)
    assert set(_held(none, TECH)) == {(0, 0)}                   # the technology stays
    with pytest.raises(EditError, match="No slot here is damaged"):
        ie.repair_slots(none, TECH)


def test_a_placeholder_is_neither_repaired_nor_recharged_nor_moved_as_technology():
    root = tech_save()
    after = _after(root, ie.damage_slot(root, TECH, 1, 0))
    found = ie.inventory(after, TECH)
    s = _held(after, TECH)[(1, 0)]
    ref = ie.SlotRef(found.where, s.number, s.item, s.x, s.y)
    assert not ie.needs_repair(s) and not ie.fillable(s)
    with pytest.raises(EditError, match="Repair the slot"):
        ie.repair(after, ref)
    with pytest.raises(EditError, match="damaged slot"):
        ie.move(after, ref, 2, 0)
    with pytest.raises(EditError, match="full"):
        ie.fill_all(after, TECH)                                # the placeholder is not filled
    mended = _after(after, ie.repair_all(after, TECH))          # Repair all: the slot too
    assert (1, 0) not in _held(mended, TECH) and not _special(mended, TECH, ie.BLOCKED_SLOT)
    gone = _after(after, ie.delete(after, ref))                 # Del: as Repair the slot
    assert (1, 0) not in _held(gone, TECH) and not _special(gone, TECH, ie.BLOCKED_SLOT)


def _broken_save():
    root = save()
    suit = root["BaseContext"]["PlayerStateData"]["Inventory"]
    suit["SpecialSlots"] = [{"Type": {"InventorySpecialSlotType": "Broken"},
                             "Index": {"X": 0, "Y": 0}},          # holds Oxygen
                            {"Type": {"InventorySpecialSlotType": "Broken"},
                             "Index": {"X": 0, "Y": 1}}]          # empty
    return testing.obfuscated(root)


def test_an_old_broken_mark_is_pointed_out_and_repair_takes_it_away():
    root = _broken_save()
    suit = ie.inventory(root, SUIT)
    assert ie.dropped_on_load(suit) == {(0, 0)}                 # the game drops its Oxygen
    assert ie.damaged_cells(suit) == {(0, 0), (0, 1)}
    one = _after(root, ie.repair_slot(root, SUIT, 0, 0))
    assert _special(one, SUIT, ie.BROKEN_SLOT) == {(0, 1)}
    assert _held(one, SUIT)[(0, 0)].item == "OXYGEN"            # what it holds stays
    none = _after(root, ie.repair_slots(root, SUIT))
    assert not _special(none, SUIT, ie.BROKEN_SLOT)


# --- the page ----------------------------------------------------------------------------------

def _menu(page, monkeypatch, x, y) -> dict:
    shown = {}

    def popup(menu, *_a):
        shown["menu"] = menu
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "command":
                shown[menu.entrycget(i, "label")] = (menu.entrycget(i, "state"), i)
    monkeypatch.setattr(pages_inventory, "popup", lambda menu, *_a: popup(menu))
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0))
    return shown


def test_damage_the_slot_is_not_offered_where_the_game_damages_none(editable, monkeypatch):
    """The greyed "Damage the slot: the game damages slots only in a ship's or a multi-tool's
    inventories" is not on this menu at all."""
    app, _asked, _live = editable
    page = _page(app)                                           # the exosuit's
    empty = ie.free_slots(page.container)[0]
    _click(page, *empty)
    shown = _menu(page, monkeypatch, *empty)
    assert not any(k.startswith("Damage the slot") for k in shown)


def test_a_ship_s_slot_is_damaged_with_the_placeholder_and_repaired(editable, monkeypatch):
    app, _asked, _live = editable
    _page(app)
    page = _ship(app)
    taken = next(s for s in page.container.slots if s.item)
    shown = _menu(page, monkeypatch, taken.x, taken.y)          # a stack: not this one
    label = next(k for k in shown if k.startswith("Damage the slot"))
    assert shown[label][0] == "disabled" and "empty" in label
    empty = ie.free_slots(page.container)[0]
    _click(page, *empty)
    shown = _menu(page, monkeypatch, *empty)
    first = app.snapshot
    shown["menu"].invoke(shown["Damage the slot"][1])
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.pages["inventories"]
    s = next(s for s in page.container.slots if (s.x, s.y) == empty)
    assert SHIPSLOT.fullmatch(s.item)
    shown = _menu(page, monkeypatch, *empty)
    assert "Repair the slot" in shown
    assert not {"Recharge", "Repair the technology", "Damage the technology", "Remove"} & set(shown)
    first = app.snapshot
    shown["menu"].invoke(shown["Repair the slot"][1])
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert empty in ie.free_slots(app.pages["inventories"].container)


def test_an_old_broken_mark_is_named_under_the_title(editable):
    from dataclasses import replace
    app, _asked, _live = editable
    page = _page(app)
    held = next(s for s in page.container.slots if s.item)
    page.container = replace(page.container,
                             special=(api.SpecialSlot(held.x, held.y, ie.BROKEN_SLOT),))
    page.draw()
    assert "drops" in page.shape_note.cget("text")
