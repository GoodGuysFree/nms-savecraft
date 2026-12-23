"""Technology paste and Sort: each defect proven by a probe that failed before its fix, kept
as its test. Made-up saves and game data."""
from __future__ import annotations

from dataclasses import replace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import clipboard, itemclip
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import Edit, EditError

from .test_gui import editable, world  # noqa: F401 - the fixtures
from .test_tech_copy import (CHEST, HOLD, SHIP0, SHIP1, TOOL, TOOL_MODEL, _after, _clip, _hashed,
                             _node, _paste, data, grid, slot)
from .test_tech_copy import world as tech_world

PSD = ("BaseContext", "PlayerStateData")
SUIT = PSD + ("Inventory",)


def _root(**psd):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"Inventory": grid(), **psd}}})


# --- the page still refused every paste into a technology inventory ------------

def _tech_page(app):
    page = app.show("inventories")
    app.update()
    c = page.container
    page.container = replace(c, owner="ship", index=0, field="Inventory_TechOnly",
                             slots=tuple(s for s in c.slots if not s.item))
    page._picked, page.picks = (0, 0), {(0, 0)}
    page._picks_where = page._picks_key()
    return page


def _put(app, stacks):
    app.clipboard.copy(clipboard.Clip(itemclip.KIND, stacks, "stacks", "a ship"))


def test_technology_on_the_clipboard_may_be_pasted_into_a_technology_inventory(
        editable, data):
    app, _asked, _live = editable
    page = _tech_page(app)
    root = tech_world()
    _put(app, _clip(root, SHIP0, [(1, 0)], data))           # Pulse Engine
    assert page._paste_why(False) == "" and page._paste_why(True) == ""
    assert page._paste_target(page.container) == (0, 0)     # its outlines show
    _put(app, _clip(root, SUIT, [(0, 0)], data))            # Oxygen: still not there
    assert "technology only" in page._paste_why(False)


# --- Sort put a stack in a slot marked Broken ----------------------------------

def test_sort_leaves_a_slot_marked_broken_empty():
    suit = grid(slot("OXYGEN", 1, kind="Substance", amount=5, most=9999),
                slot("CARBON", 2, kind="Substance", amount=5, most=9999))
    suit["SpecialSlots"] = [{"Type": {"InventorySpecialSlotType": "Broken"},
                             "Index": {"X": 0, "Y": 0}}]
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"Inventory": suit}}})
    after = _after(root, ie.sort(root, SUIT, None, by="name"))
    held = {(s.x, s.y) for s in ie.inventory(after, SUIT).slots if s.item}
    assert (0, 0) not in held and len(held) == 2


# --- two technologies of one exclusive stat in one paste were both installed ---

def test_an_exclusive_stat_technology_after_one_of_its_stat_in_the_same_paste(data):
    root = _root(Multitools=[{"Name": "Spark", "Resource": {"Filename": TOOL_MODEL,
                                                           "Seed": [True, "0x7"]},
                              "Seed": [True, "0x7"], "Store": grid(width=3, height=1)}],
                 ActiveMultioolIndex=1,
                 Chest1Inventory=grid(slot(_hashed("FISH2") + "#00000", 0, kind="Product",
                                           amount=1, most=1),
                                      slot(_hashed("FISHLASER") + "#00000", 1, kind="Product",
                                           amount=1, most=1)))
    clip = _clip(root, CHEST, [(0, 0), (1, 0)], data)       # Fishing Rig 2, then Fishing Rig
    dst = ie.inventory(root, TOOL)
    kept, left = itemclip.packable(dst, clip, data, ie.owner_pair(
        dst, api.inventories_of(root)))
    assert len(kept.stacks) == 1 and "Uninstall" in left[0][1]      # the second left out
    after = _after(root, _paste(root, TOOL, (0, 0), clip, data))
    assert len([s for s in ie.inventory(after, TOOL).slots if s.item]) == 1


# --- a _SPEC variant was refused where its plain one was installed -------------

def test_variants_are_refused_one_way_only(data):
    ship1 = ie.inventory(tech_world(), SHIP1)

    def holding(tid):
        return replace(ship1, slots=(api.Slot(0, tid, "Technology", -1, 100, 0, 0, 0.0, True),))
    # the game refuses HYPERDRIVE while HYPERDRIVE_SPEC is there, not the other way round
    spec, plain = ie.Tech("HYPERDRIVE_SPEC", None, False), ie.Tech("HYPERDRIVE", None, False)
    assert ie.install_refused(holding("HYPERDRIVE"), spec, data, ship_class_="Fighter") == ""
    assert "installed" in ie.install_refused(holding("HYPERDRIVE_SPEC"), plain, data,
                                             ship_class_="Fighter")


# --- side: a package pasted into another kind of inventory had no known limit ---------------

def test_a_package_goes_1_of_1_into_any_inventory(data):
    root = tech_world()
    root = _after(root, Edit("regroup", (api.Replace(
        HOLD + ("StackSizeGroup",), api.dumps_named({"InventoryStackSizeGroup": "ShipCargo"})),)))
    clip = _clip(root, CHEST, [(0, 0)], data)               # a package, from a chest
    after = _after(root, itemclip.paste(root, HOLD, (0, 0), clip, data, same_save=True))
    s = _node(after, HOLD, 0)[0]
    assert (s.item, s.amount, s.max_amount) == (_hashed("HYPER") + "#00000", 1, 1)
