"""Sort with options (by name, by kind, by amount, by value): Sort... asks how, then puts the stacks
in that order row by row into the open slots; technology stays where it is installed. Made-up saves
and game data (tests/test_inventory_edits.py)."""
from __future__ import annotations

import pytest

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_inventory_edits import root_of, where, world, write  # noqa: F401


def _fill(world):
    """Oxygen 100 and Metal Plating 3 (the save's own), Carbon 500, Glass 2."""
    live, _vault, data = world
    write(world, lambda r: ie.add_item(r, where("Inventory"), "CARBON", "Substance", 500, 0, 1,
                                       data))
    write(world, lambda r: ie.add_item(r, where("Inventory"), "GLASS", "Product", 2, 1, 1, data))


def _order(live):
    """The exosuit's substances and products, row by row (its technology stays put)."""
    inv = ie.inventory(root_of(live), where("Inventory"))
    return [s.item for s in sorted((s for s in inv.slots if s.kind in ("Substance", "Product")),
                                   key=lambda s: (s.y, s.x))]


def test_the_options_are_named_for_people():
    assert [words for _key, words in ie.SORTS] == [
        "Substances, then products, by name", "By name", "By amount, the largest first",
        "By value, the most valuable stack first"]


def test_by_kind_is_the_sort_it_always_was(world):
    live, _vault, data = world
    _fill(world)
    edit = write(world, lambda r: ie.sort(r, where("Inventory"), data))
    assert edit.what == "sort Exosuit"
    assert _order(live)[:4] == ["CARBON", "OXYGEN", "GLASS", "CASING"]


def test_by_name(world):
    live, _vault, data = world
    _fill(world)
    edit = write(world, lambda r: ie.sort(r, where("Inventory"), data, by="name"))
    assert edit.what == "sort Exosuit by name"
    # Carbon, Glass, Metal Plating (CASING), Oxygen: the names the game shows
    assert _order(live)[:4] == ["CARBON", "GLASS", "CASING", "OXYGEN"]


def test_by_amount(world):
    live, _vault, data = world
    _fill(world)
    write(world, lambda r: ie.sort(r, where("Inventory"), data, by="amount"))
    assert _order(live)[:4] == ["CARBON", "OXYGEN", "CASING", "GLASS"]


def test_by_value_needs_the_game_data_s_values(world):
    live, _vault, data = world
    _fill(world)
    # values: the made-up data has none, so each is 0 and the order is by name
    write(world, lambda r: ie.sort(r, where("Inventory"), data, by="value"))
    assert _order(live)[:4] == ["CARBON", "GLASS", "CASING", "OXYGEN"]
    with pytest.raises(EditError, match="game data"):
        ie.sort(root_of(live), where("Inventory"), None, by="value")


def test_value_is_the_unit_value_times_the_amount():
    from types import SimpleNamespace
    table = {"A": {"game": {"BaseValue": 10}}, "B": {"game": {"BaseValue": 1000}}}
    data = SimpleNamespace(
        item=lambda item, kind: SimpleNamespace(id=item, table="items.substance", name=item),
        table=lambda name: table)
    a = SimpleNamespace(item="A", kind="Substance", amount=500, number=0)   # 5,000
    b = SimpleNamespace(item="B", kind="Substance", amount=2, number=1)     # 2,000
    assert ie.stack_value(a, data) == 5000 and ie.stack_value(b, data) == 2000


def test_an_unknown_option_is_refused(world):
    live, _vault, data = world
    with pytest.raises(EditError, match="sort"):
        ie.sort(root_of(live), where("Inventory"), data, by="colour")


def test_sorted_already_by_that_option_says_so(world):
    live, _vault, data = world
    _fill(world)
    write(world, lambda r: ie.sort(r, where("Inventory"), data, by="name"))
    with pytest.raises(EditError, match="sorted already"):
        ie.sort(root_of(live), where("Inventory"), data, by="name")
    assert ie.sorts(ie.inventory(root_of(live), where("Inventory")), data, by="amount")
