"""What a move between inventories says on the Changes page (the
changes read "move EGG1 from Ship to Exosuit" and "move Companion Egg from Exosuit to Ship", and
the save held two ships called Gliding Heron): an egg by its own name, a ship or a multi-tool by
the name it has. Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import copies
from nms_savecraft import inventory_edits as ie

from .test_copies import asset, egg, egg_item, empty_tool, hold, root_of, save, ship, tool, world  # noqa: F401

EXOSUIT = ("BaseContext", "PlayerStateData", "Inventory")
FREIGHTER = ("BaseContext", "PlayerStateData", "FreighterInventory")


def _source(live):
    nest = ship("Gliding Heron - HomeSave", seed=0x61)
    nest["Inventory"] = dict(hold(), Slots=[egg_item(1)])
    root = save("Source", [tool("Spark", 7), empty_tool()],
                [ship("Gliding Heron Exp."), nest, ship("", seed=0x77)], [False, False, False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd.update(Eggs=[egg("Speckled", 4), egg("", 5)],
               Inventory=dict(hold(), Slots=[egg_item(2, x=3)]),
               FreighterInventory=hold(), FreighterInventory_TechOnly=hold())
    testing.write_steam_save(live, 1, root, name="Source")
    return root_of(live, 1)


def test_an_egg_moved_out_of_a_ship_is_named_and_so_is_the_ship(world):
    live, _vault = world
    root = _source(live)
    edit = copies.egg_out(root, asset(root, "ship", "Gliding Heron - HomeSave"), FREIGHTER)
    assert edit.what == "move the egg 'Speckled' from Ship 'Gliding Heron - HomeSave' to Freighter"


def test_an_egg_with_no_name_of_its_own_and_an_unnamed_ship(world):
    live, _vault = world
    root = _source(live)
    exosuit = ie.inventory(root, EXOSUIT)
    (item,) = exosuit.slots
    unnamed = next(i for i in api.inventories_of(root)
                   if i.owner == "ship" and i.index == 2 and i.field == "Inventory")
    edit = ie.move_to(root, ie.SlotRef(exosuit.where, item.number, item.item, item.x, item.y),
                      tuple(unnamed.where), 0, 0)
    assert edit.what == "move an egg from Exosuit to Ship"           # no name of its own
    named = next(i for i in api.inventories_of(root)
                 if i.owner == "ship" and i.index == 0 and i.field == "Inventory")
    edit = ie.move_to(root, ie.SlotRef(exosuit.where, item.number, item.item, item.x, item.y),
                      tuple(named.where), 0, 0)
    assert edit.what == "move an egg from Exosuit to Ship 'Gliding Heron Exp.'"


def test_the_egg_question_names_the_one_place_with_room():
    """The question said "the exosuit or the freighter" when only the exosuit had room."""
    from nms_savecraft.gui import actions
    assert actions.egg_question("egg", ["Exosuit"]) == "Move the egg to the exosuit first?"
    assert actions.egg_question("eggs", ["Exosuit", "Freighter"]) == \
        "Move the eggs to the exosuit or the freighter first?"
