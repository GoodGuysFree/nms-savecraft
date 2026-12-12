"""Add item on the Corvette Workshop Cache offers each corvette part once, by the id the Unlocks
page lists it by, not each of its rotations and flips (the game data ties a part's variants to
its head with ``variant_of``; the game's tables have about four ids per corvette part). What a
cache already holds stays as it is: a variant may still be added. Where the game data says
which parts a player can obtain, only those: not a withdrawn or unreleased part, nor a mirror
twin the game places itself for the other side. Made-up game data."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import inventory_edits as ie
from nms_savecraft import rewards
from nms_savecraft.gui import pages_inventory

NAMES = {"B_WNG_X": "Test Wing", "B_WNG_X_R": "Test Wing", "B_WNG_X_T": "Test Wing",
         "B_STR_K_NE": "Test Strut", "B_STR_K_NE1": "Test Strut", "B_STR_K_NE2": "Test Strut",
         "B_TUR_Z": "Test Turret", "B_TUR_Z_R": "Test Turret", "B_WALL": "Wall"}


def _part(category="Wing"):
    return {"game": {"NameLower": "x", "StackMultiplier": 1, "Type": "BuildingPart",
                     "CorvettePartCategory": category}}


def _learn(learnable, variant_of=None):
    return {"kind": "basepart", "list": "KnownProducts", "learnable": learnable,
            "variant_of": variant_of}


TABLES = {
    "items.basepart": {"B_WNG_X": _part(), "B_WNG_X_R": _part(), "B_WNG_X_T": _part(),
                       "B_STR_K_NE": _part("Structure"), "B_STR_K_NE1": _part("Structure"),
                       "B_STR_K_NE2": _part("Structure"),
                       "B_TUR_Z": _part("Gun"), "B_TUR_Z_R": _part("Gun"),
                       "B_WALL": _part("None")},
    "rules.learnable": {
        # learned at its head; its rotations with it
        "B_WNG_X": _learn(True), "B_WNG_X_R": _learn(True, "B_WNG_X"),
        "B_WNG_X_T": _learn(True, "B_WNG_X"),
        # its head is never learned: the Unlocks page lists it by its first learnable variant
        "B_STR_K_NE": _learn(False), "B_STR_K_NE1": _learn(True, "B_STR_K_NE"),
        "B_STR_K_NE2": _learn(True, "B_STR_K_NE"),
        # never learned (a reward): not on the Unlocks page's parts; once, by its head
        "B_TUR_Z": _learn(False), "B_TUR_Z_R": _learn(False, "B_TUR_Z")},
}


class _Data:
    def __init__(self, tables=None):
        self.tables = TABLES if tables is None else tables

    def table(self, name):
        return self.tables.get(name, {})

    def item(self, raw, kind=None):
        if raw in self.tables["items.basepart"] and kind != "Substance":
            return SimpleNamespace(id=raw, table="items.basepart", name=NAMES[raw], icon=None,
                                   retired=False)
        return None

    def text(self, text_id):
        return text_id


CACHE = api.Inventory("base", "storage", None, "CorvetteStorageInventory",
                      ("BaseContext", "PlayerStateData", "CorvetteStorageInventory"), 4, 2,
                      tuple((x, y) for y in range(2) for x in range(4)), (), "C", None, ())


def test_each_corvette_part_is_offered_once_by_the_unlocks_id():
    rows = pages_inventory.catalog(_Data(), CACHE)
    names = [row[0] for row in rows]
    assert sorted(names) == ["Test Strut", "Test Turret", "Test Wing"]   # once each
    unlocks = {r.name: r.id for r in rewards.learnables(_Data(), None) if r.kind == "corvette"}
    assert unlocks == {"Test Wing": "B_WNG_X", "Test Strut": "B_STR_K_NE1"}
    offered = {row[0]: row[1] for row in rows}
    assert offered == {**unlocks, "Test Turret": "B_TUR_Z"}


def test_show_non_items_offers_each_part_once_too():
    names = [row[0] for row in pages_inventory.catalog(_Data(), CACHE, tolerated=True)]
    assert sorted(names) == ["Test Strut", "Test Turret", "Test Wing"]


def test_a_variant_may_still_be_added():
    """A cache may hold a variant (the game puts them back there when a draft is cleared)."""
    for variant in ("B_WNG_X_R", "B_STR_K_NE", "B_TUR_Z_R"):
        assert ie.add_refused(CACHE, variant, "Product", _Data()) is None


def _marked(record, obtainable, *via):
    return {**record, "obtainable": obtainable, "obtain_via": list(via)}


NAMES.update({"B_CAP_0": "Test Cap", "B_CAP_1": "Test Cap", "B_OLD": "Withdrawn Part",
              "B_OLD_R": "Withdrawn Part"})
MARKED = {
    "items.basepart": {**TABLES["items.basepart"], "B_CAP_0": _part("Hull"),
                       "B_CAP_1": _part("Hull"), "B_OLD": _part("Gun"), "B_OLD_R": _part("Gun")},
    "rules.learnable": {
        "B_WNG_X": _marked(_learn(True), True, "all-known", "default"),
        "B_WNG_X_R": _marked(_learn(True, "B_WNG_X"), True, "all-known", "default"),
        "B_WNG_X_T": _marked(_learn(True, "B_WNG_X"), True, "variant"),
        "B_STR_K_NE": _marked(_learn(False), True, "variant"),
        "B_STR_K_NE1": _marked(_learn(True, "B_STR_K_NE"), True, "all-known", "default"),
        "B_STR_K_NE2": _marked(_learn(True, "B_STR_K_NE"), True, "all-known", "default"),
        # a season reward: obtainable, never learned
        "B_TUR_Z": _marked(_learn(False), True, "season"),
        "B_TUR_Z_R": _marked(_learn(False, "B_TUR_Z"), True, "variant"),
        # two heads of one name: the known one and its mirror twin
        "B_CAP_0": _marked(_learn(True), True, "all-known", "default"),
        "B_CAP_1": _marked(_learn(False), True, "mirror"),
        # withdrawn: no path in the game data
        "B_OLD": _marked(_learn(False), False), "B_OLD_R": _marked(_learn(False, "B_OLD"), False)},
}


def test_only_what_a_player_can_obtain_is_offered_once_each():
    rows = pages_inventory.catalog(_Data(MARKED), CACHE)
    assert sorted((row[0], row[1]) for row in rows) == [
        ("Test Cap", "B_CAP_0"), ("Test Strut", "B_STR_K_NE1"), ("Test Turret", "B_TUR_Z"),
        ("Test Wing", "B_WNG_X")]


def test_a_withdrawn_part_or_a_mirror_twin_may_still_be_added():
    """One a cache already holds stays as it is."""
    for part in ("B_OLD", "B_OLD_R", "B_CAP_1"):
        assert ie.add_refused(CACHE, part, "Product", _Data(MARKED)) is None
