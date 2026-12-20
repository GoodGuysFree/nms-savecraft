"""Several stacks moved by one drag (several slots selected, a drag of one moves them all; Ctrl-drag
does not duplicate them): a press on one of the stacks picked keeps them all; dropped, they move
together keeping their arrangement, in one change, or none does and the status says why. A stack
never lands in a slot marked Broken: the game drops what such a slot holds on load. Made-up
saves."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError
from nms_savecraft.gui import pages_inventory

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click
from .test_inventory_paste import CTRL, _ctrl_click, _page
from .test_itemclip import SOURCE, _root, _where


def _after(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def _refs(root, where, items):
    found = ie.inventory(root, where)
    return [ie.SlotRef(found.where, s.number, s.item, s.x, s.y) for s in found.slots
            if s.item in items]


def _at(root, where):
    return {s.item: (s.x, s.y) for s in ie.inventory(root, where).slots if s.item}


# --- the edit ----------------------------------------------------------------------------------

def test_several_stacks_move_together_keeping_their_arrangement():
    root = _root(SOURCE)                    # Oxygen (0,0), Carbon (1,0), Ferrite (0,1)
    where = _where(root)
    edit = ie.move_many(root, _refs(root, where, {"OXYGEN", "CARBON"}), 1, 0)
    assert edit.what.startswith("move 2 stacks")
    assert _at(_after(root, edit), where) == {"OXYGEN": (1, 0), "CARBON": (2, 0),
                                              "FERRITE": (0, 1)}


def test_a_move_of_several_onto_another_stack_or_past_the_grid_is_refused_whole():
    root = _root(SOURCE)
    where = _where(root)
    with pytest.raises(EditError, match="holds a stack"):
        ie.move_many(root, _refs(root, where, {"OXYGEN", "FERRITE"}), 1, 0)   # onto Carbon
    with pytest.raises(EditError, match="not open"):
        ie.move_many(root, _refs(root, where, {"OXYGEN", "CARBON"}), 4, 0)


def test_no_stack_lands_in_a_slot_marked_broken():
    suit = json.loads(json.dumps(SOURCE))
    suit["SpecialSlots"] = [{"Index": {"X": 2, "Y": 0},
                             "Type": {"InventorySpecialSlotType": "Broken"}}]
    root = _root(suit)
    where = _where(root)
    with pytest.raises(EditError, match="marked broken"):
        ie.move_many(root, _refs(root, where, {"OXYGEN", "CARBON"}), 1, 0)
    carbon = _refs(root, where, {"CARBON"})[0]
    with pytest.raises(EditError, match="marked broken"):
        ie.move(root, carbon, 2, 0)                                # one stack too
    assert (2, 0) not in ie.free_slots(ie.inventory(root, where))  # never offered as free
    with pytest.raises(EditError, match="marked broken"):
        ie._check_free(ie.inventory(root, where), 2, 0)            # Add item, Duplicate...


# --- the page ----------------------------------------------------------------------------------

def _drag(page, a, b, state=0):
    step = page.cell + pages_inventory.GAP
    page._press(SimpleNamespace(x=a[0] * step + 10, y=a[1] * step + 10, state=state))
    page._release(SimpleNamespace(x=b[0] * step + 10, y=b[1] * step + 10, state=state))


def _two(app):
    page = _page(app)
    a, b = sorted((s.x, s.y) for s in page.container.slots if s.item)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a, b}
    return page, a, b


def test_dragging_one_of_several_picked_moves_them_all(editable):
    app, _asked, _live = editable
    page, a, b = _two(app)                  # Oxygen (0,0), Metal Plating (1,0)
    before = {(s.x, s.y): s.item for s in page.container.slots if s.item}
    first = app.snapshot
    _drag(page, a, (a[0] + 2, a[1]))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.pages["inventories"]
    now = {(s.x, s.y): s.item for s in page.container.slots if s.item}
    assert now == {(x + 2, y): item for (x, y), item in before.items()}
    assert len(app.held.changes) == 1                     # one change
    assert page.picked_cells() == {(a[0] + 2, a[1]), (b[0] + 2, b[1])}   # still picked


def test_a_click_on_one_of_several_picked_keeps_them_all(editable):
    """Ctrl+click lets one go; a click on one not picked replaces them all."""
    app, _asked, _live = editable
    page, a, b = _two(app)
    _click(page, *a)
    assert page.picked_cells() == {a, b}
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a}
    _ctrl_click(page, *b)
    _click(page, b[0] + 1, b[1])
    assert page.picked_cells() == {(b[0] + 1, b[1])}


def test_ctrl_drag_of_several_copies_nothing(editable):
    app, _asked, _live = editable
    page, a, _b = _two(app)
    said = []
    app.set_status = said.append
    first = app.snapshot
    _drag(page, a, (a[0] + 2, a[1]), state=CTRL)
    app.update()
    assert app.snapshot is first and not app.held
    assert said and "Copy" in said[-1]
