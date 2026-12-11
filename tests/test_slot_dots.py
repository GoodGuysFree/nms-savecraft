"""A change to an inventory's slots themselves (opened, damaged, repaired, supercharged) dots the
cells it changed, as a change to what a slot holds does (Damage a slot, Repair all slots and Open
all slots once left no red dot). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import held, writer
from nms_savecraft.edits import Edit
from nms_savecraft import inventory_edits as ie
from nms_savecraft.saveindex import Place

from .test_gui import editable, world  # noqa: F401 - the fixtures
from .test_held import save

SUIT = ("BaseContext", "PlayerStateData", "Inventory")
# slots are damaged in a ship's inventory: the game damages no exosuit's
SHIP = ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory")


def _suited(special=None, ship=False):
    root = save()
    suit = {"Slots": [{"Type": {"InventoryType": "Substance"}, "Id": "^OXYGEN", "Amount": 5,
                       "MaxAmount": 250, "DamageFactor": 0.0, "FullyInstalled": True,
                       "Index": {"X": 0, "Y": 0}}],
            "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(3)], "Width": 3, "Height": 1,
            "Class": {"InventoryClass": "C"},
            "StackSizeGroup": {"InventoryStackSizeGroup": "Personal"}}
    if special is not None:
        suit["SpecialSlots"] = special
    if ship:
        root["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Inventory"] = suit
    else:
        root["BaseContext"]["PlayerStateData"]["Inventory"] = suit
    return root


@pytest.fixture
def place(tmp_path):
    def made(root):
        live = tmp_path / "st_76561198000000001"
        testing.write_steam_save(live, 1, root, name="Main", saved_at=1_790_000_000)
        return Place(live, "steam", 1, "A")
    with testing.game_closed():
        yield made


def _cells(store) -> set:
    newest, _older = store.marks()
    return {m[-2:] for _p, m in newest if m[:1] == (held.CELL,)}


def _hold(store, place, build):
    _edit, made = writer.make_held(store, place, build)
    store.hold(made)


def test_a_damaged_slot_is_dotted_and_so_is_one_repaired(place):
    at = place(_suited(special=[], ship=True))
    store = held.Held()
    _hold(store, at, lambda r: ie.damage_slot(r, SHIP, 1, 0))
    assert _cells(store) == {(1, 0)}
    _hold(store, at, lambda r: ie.damage_slot(r, SHIP, 2, 0))
    _hold(store, at, lambda r: ie.repair_slots(r, SHIP))
    assert _cells(store) == {(1, 0), (2, 0)}
    _hold(store, at, lambda r: ie.damage_slot(r, SHIP, 1, 0))
    _hold(store, at, lambda r: ie.repair_slot(r, SHIP, 1, 0))
    assert _cells(store) == {(1, 0)}


def test_a_slot_damaged_where_the_save_had_no_special_slots_is_dotted(place):
    at = place(_suited(ship=True))
    store = held.Held()
    _hold(store, at, lambda r: ie.damage_slot(r, SHIP, 2, 0))
    assert _cells(store) == {(2, 0)}


def test_opened_slots_are_dotted(place, monkeypatch):
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 3, "max_height": 2, "max_slots": 6})
    at = place(_suited(special=[]))
    store = held.Held()
    _hold(store, at, lambda r: ie.open_slots(r, SUIT, [(1, 1)], None))
    assert _cells(store) == {(1, 1)}
    _hold(store, at, lambda r: ie.open_slots(r, SUIT, None, None))
    assert _cells(store) == {(0, 1), (2, 1)}


def test_a_change_to_what_a_slot_holds_is_dotted_as_before(place):
    at = place(_suited(special=[]))
    store = held.Held()
    _hold(store, at, lambda r: ie.fill_all(r, SUIT))
    assert _cells(store) == {(0, 0)}


def _three():
    root = _suited(special=[])
    slots = root["BaseContext"]["PlayerStateData"]["Inventory"]["Slots"]
    for x, item in ((1, "^FUEL1"), (2, "^LAND1")):
        slots.append(dict(slots[0], Id=item, Index={"X": x, "Y": 0}))
    return root


def test_a_stack_taken_out_dots_its_own_cell_only(place):
    """Removing the top-left technology of a multi-tool dotted it and the Scanner beside it:
    two red dots where only one should appear. The stack after it moves up
    a place in the list; the cell it sits in did not change."""
    at = place(_three())
    store = held.Held()
    _hold(store, at, lambda r: ie.delete(r, ie.SlotRef(SUIT, 0, "OXYGEN", 0, 0)))
    assert _cells(store) == {(0, 0)}


def test_a_stack_put_in_dots_its_own_cell_only(place):
    at = place(_three())
    store = held.Held()
    _hold(store, at, lambda r: ie.delete(r, ie.SlotRef(SUIT, 1, "FUEL1", 1, 0)))
    stack = api.dumps_named({"Type": {"InventoryType": "Substance"}, "Id": "^OXYGEN",
                             "Amount": 1, "MaxAmount": 250, "DamageFactor": 0.0,
                             "FullyInstalled": True, "Index": {"X": 1, "Y": 0}})
    # put in before the stack at (2, 0), which moves down a place in the list
    _hold(store, at, lambda r: Edit("put a stack in", (api.Insert(SUIT + ("Slots",), 1, stack),)))
    assert _cells(store) == {(1, 0)}


def test_a_damaged_slot_shows_its_dot_ringed_on_its_red(editable):
    """The newest change's dot is red as the damaged slot is: ringed there, it shows."""
    from nms_savecraft.gui import actions, dots

    from .test_gui import pump
    app, _asked, _live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "ship" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "ship", 0, "Inventory", 2, 0)
    page = app.pages["inventories"]
    first = app.snapshot
    assert actions.run_edit(app, stack.place, lambda r: ie.damage_slot(r, SHIP, 1, 0)) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    app.open_inventory(stack.place, "base", "ship", 0, "Inventory", 1, 0)
    found = page.canvas.find_withtag("dot1_0")
    assert found and page.canvas.itemcget(found[0], "fill") == dots.COLOURS[dots.NEW]
    assert page.canvas.itemcget(found[0], "outline") == app.p["slot_outline"]
    assert not page.canvas.find_withtag("dot2_0")
