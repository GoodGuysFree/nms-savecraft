"""Split a stack: with a free slot in the inventory, Split opens a dialog with a slider and an
optional linked amount box, from 1 to the current amount less one; one side of the slider is what
remains in the slot being split, the other the same item in the new slot with that amount; an even
split by default. Refused: technology, an egg, a stack of one, no free slot. Made-up saves through
the core's write pipeline (tests/test_inventory_edits.py)."""
from __future__ import annotations

import dataclasses

import pytest

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_inventory_edits import ref, root_of, slots, where, world, write  # noqa: F401


def test_a_stack_is_split_into_a_free_slot_with_every_field_kept(world):
    live, _vault, data = world
    edit = write(world, lambda r: ie.split(r, ref(live, "Inventory", "OXYGEN"), 60, 0, 1, data))
    assert "split" in edit.what and "40" in edit.what
    held = slots(live, "Inventory")
    assert held[(0, 0)] == ("OXYGEN", 60, 9999)              # what stays
    assert held[(0, 1)] == ("OXYGEN", 40, 9999)              # the new stack, same limit
    new = next(s for s in ie.inventory(root_of(live), where("Inventory")).slots
               if (s.x, s.y) == (0, 1))
    old = next(s for s in ie.inventory(root_of(live), where("Inventory")).slots
               if (s.x, s.y) == (0, 0))
    assert (new.kind, new.item, new.max_amount) == (old.kind, old.item, old.max_amount)


@pytest.mark.parametrize("keep", [0, 100, -1, 1.5, True])
def test_what_stays_is_from_one_to_the_amount_less_one(world, keep):
    live, _vault, data = world
    root = root_of(live)
    with pytest.raises(EditError, match="from 1 to 99"):
        ie.split(root, ref(live, "Inventory", "OXYGEN"), keep, 0, 1, data)


def test_technology_is_not_split(world):
    live, _vault, data = world
    with pytest.raises(EditError, match="technology"):
        ie.split(root_of(live), ref(live, "Inventory", "JET1"), 25, 0, 1, data)


def test_the_slot_must_be_free_and_open(world):
    live, _vault, data = world
    with pytest.raises(EditError, match="not empty"):
        ie.split(root_of(live), ref(live, "Inventory", "OXYGEN"), 50, 1, 0, data)


def test_why_not_split_says_it_before_the_window(world):
    live, _vault, _data = world
    inv = ie.inventory(root_of(live), where("Inventory"))
    by = {s.item: s for s in inv.slots}
    assert ie.split_refused(by["OXYGEN"], inv) == ""
    assert ie.split_refused(by["JET1"], inv) == "a technology is not split"
    full = ie.inventory(root_of(live), where("Chest1Inventory"))
    (casing,) = full.slots
    assert ie.split_refused(casing, full) == ""
    assert ie.split_refused(dataclasses.replace(casing, amount=1), full) == "a stack of one"
    egg = dataclasses.replace(casing, item="EGG3", amount=2)
    assert ie.split_refused(egg, full) == "an egg is not split"


def test_no_free_slot_is_said(world, monkeypatch):
    live, _vault, _data = world
    inv = ie.inventory(root_of(live), where("Inventory"))
    by = {s.item: s for s in inv.slots}
    monkeypatch.setattr(ie, "free_slots", lambda _inv: [])
    assert ie.split_refused(by["OXYGEN"], inv) == "no free slot in this inventory"


def test_the_even_split_is_the_default():
    assert ie.even_split(100) == 50
    assert ie.even_split(7) == 4                # what stays: the larger half
    assert ie.even_split(2) == 1
