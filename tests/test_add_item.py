"""Add item offers only what the game keeps and puts in that inventory. From the game's data:
the main product table's emotes and customisation parts are
unlocks, never held in a slot, and BONE_TEMP is a template; a special container holds what the
game itself puts there (likely, from 38 saves): the Nutrient Processor's ingredients, the Bait
Box's bait or food, the Cold Storage's fish and bait, the Nutrient Ingestor's food with a
bonus, the Corvette Workshop Cache's corvette parts. Made-up game data."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import pages_inventory


def _rec(**game):
    return {"game": {"NameLower": "x", "StackMultiplier": 1, **game}}


TABLES = {
    "items.substance": {"FERRITE": _rec(), "SALT": _rec(CookingIngredient=True)},
    "items.product": {"CASING": _rec(Type="Component"),
                      "SPEC_EMOTE01": _rec(Type="Emote"),
                      "PAINT_RED": _rec(Type="CustomisationPart"),
                      "BONE_TEMP": _rec(Type="ExhibitBone"),
                      "FOOD_PIE": _rec(Type="Consumable", CookingIngredient=True,
                                       FoodBonusStat="Suit_Stamina_Recovery"),
                      "FOOD_RAW": _rec(Type="Consumable", CookingIngredient=True,
                                       FoodBonusStat="Unspecified"),
                      "FISH_CARP": _rec(Type="Fish"),
                      "FISHBAIT_1": _rec(Type="Curiosity"),
                      "FISHBAIT_WORM": _rec(Type="Curiosity"),
                      "F_BOSS_JELLY": _rec(Type="Curiosity"),
                      "OLDTHING": _rec(Type="Tradeable")},
    "items.basepart": {"B_COK_A": _rec(Type="BuildingPart", CorvettePartCategory="Cockpit"),
                       "B_WALL": _rec(Type="BuildingPart", CorvettePartCategory="None"),
                       "BUILDSAVE": _rec(Type="BuildingPart")},
}


class _Data:
    def table(self, name):
        return TABLES.get(name, {})

    def item(self, raw, kind=None):
        for table in ("items.substance", "items.product", "items.basepart"):
            if raw in TABLES[table] and (kind != "Substance") == (table != "items.substance"):
                return SimpleNamespace(id=raw, table=table, name=raw.title(), icon=None,
                                       retired=raw == "OLDTHING")
        return None


def _inv(field, owner="storage", where=("BaseContext", "PlayerStateData")):
    return api.Inventory("base", owner, None, field, tuple(where) + (field,), 4, 2,
                         tuple((x, y) for y in range(2) for x in range(4)), (), "C", None, ())


def _offered(field, owner="storage"):
    return {item for _name, item, _kind, _icon in pages_inventory.catalog(_Data(), _inv(field, owner))}


def test_unlocks_and_templates_are_never_offered():
    got = _offered("Inventory", "exosuit")
    assert {"FERRITE", "SALT", "CASING", "FOOD_PIE", "FISH_CARP", "FISHBAIT_1"} <= got
    assert not got & {"SPEC_EMOTE01", "PAINT_RED", "BONE_TEMP", "OLDTHING"}
    assert pages_inventory.catalog(_Data(), None)                 # no inventory: no container rule


@pytest.mark.parametrize("field, wanted", [
    ("CookingIngredientsInventory", {"SALT", "FOOD_PIE", "FOOD_RAW"}),
    ("FishBaitBoxInventory", {"SALT", "FOOD_PIE", "FOOD_RAW", "FISHBAIT_1"}),   # the game's data
    ("FishPlatformInventory", {"FISH_CARP", "FISHBAIT_1", "F_BOSS_JELLY"}),
    ("FoodUnitInventory", {"FOOD_PIE"}),
    ("CorvetteStorageInventory", {"B_COK_A"}),
])
def test_a_special_container_is_offered_what_the_game_puts_there(field, wanted):
    assert _offered(field) == wanted


def test_a_base_salvage_capsule_or_a_chest_is_offered_every_item():
    for field in ("ChestMagicInventory", "Chest1Inventory"):
        assert "CASING" in _offered(field) and "FERRITE" in _offered(field)


@pytest.mark.parametrize("field, item, kind, why", [
    ("Inventory", "SPEC_EMOTE01", "Product", "unlocks"),
    ("Inventory", "PAINT_RED", "Product", "unlocks"),
    ("Inventory", "OLDTHING", "Product", "renames"),
    ("Inventory", "NOSUCH", "Product", "no such item"),
    ("FoodUnitInventory", "CASING", "Product", "Nutrient Ingestor"),
    ("CorvetteStorageInventory", "CASING", "Product", "corvette parts"),
])
def test_add_item_refuses_what_the_game_would_not_put_there(field, item, kind, why):
    assert why in ie.add_refused(_inv(field, "exosuit" if field == "Inventory" else "storage"),
                                 item, kind, _Data())


def test_what_fits_is_not_refused():
    assert ie.add_refused(_inv("FoodUnitInventory"), "FOOD_PIE", "Product", _Data()) is None
    assert ie.add_refused(_inv("Inventory", "exosuit"), "CASING", "Product", _Data()) is None


def test_a_planet_base_part_is_not_a_corvette_part():
    """The game's data: 122 B_* ids are planet base parts (B_WALL); a corvette part has a
    CorvettePartCategory."""
    assert "corvette parts" in ie.add_refused(_inv("CorvetteStorageInventory"), "B_WALL",
                                              "Product", _Data())


def test_names_come_before_ids_in_the_search():
    """A tester: "salv" listed Alloy Scraps (SALVAGE_TECHMT5) and the other
    SALVAGE_TECH items first and the "Salvaged ..." ones out of view; names that start with
    the words come first, then a word that does, then a name holding them, ids last."""
    rank = pages_inventory.add_item_rank
    rows = [("Alloy Scraps", "SALVAGE_TECHMT5"), ("Salvaged Battery", "SALV_BAT"),
            ("Salvage Claim", "CLAIM"), ("Big Salvaged Box", "BOX"), ("Unsalvageable", "U"),
            ("Iron", "FE")]
    ranked = sorted((rank("salv", n, i), n) for n, i in rows if rank("salv", n, i) is not None)
    assert [n for _r, n in ranked] == ["Salvage Claim", "Salvaged Battery", "Big Salvaged Box",
                                       "Unsalvageable", "Alloy Scraps"]
    assert rank("salv", "Iron", "FE") is None
