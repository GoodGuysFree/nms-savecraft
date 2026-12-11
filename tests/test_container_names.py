"""Storage container names on the Inventories page, as "Container # - <name>" (a beta
tester did not see the names given to each one).
The game keeps a container's name in its inventory's Name: BLD_STORAGE_NAME until it is named,
and a name given a colour carries the game's markup ("<RED>REDS</>"). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import present

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


@pytest.mark.parametrize("raw, shown", [
    ("BLD_STORAGE_NAME", ""), ("", ""), (None, ""), ("   ", ""),
    ("Miscellaneous", "Miscellaneous"), ("<RED>REDS</>", "REDS"),
    ("<PET2>Blue</>", "Blue"), ("<NEU_AVG>WHITES</>", "WHITES"), ("  Ores ", "Ores"),
    # as the core keeps a ship's name: bytes cut mid-character, a cap
    ("A" + chr(0xD800) + "B", "A" + chr(0xFFFD) + "B"), ("x" * 200, "x" * 128),
])
def test_a_container_s_name_is_shown_without_the_game_s_markup(raw, shown):
    assert present.container_name(raw) == shown


@pytest.mark.parametrize("field, name, want", [
    ("Chest4Inventory", "REDS", "Container 3 - REDS"),
    ("Chest1Inventory", "", "Container 0"),
    ("Chest10Inventory", "Ores", "Container 9 - Ores"),
])
def test_the_page_s_words_for_a_container(field, name, want):
    assert present.inventory_label("storage", field, chest_name=name) == want
    assert present.inventory_title("storage", field, chest_name=name) == want


def test_without_a_name_known_a_container_is_its_number():
    """The names everywhere: one wording on every page."""
    assert present.inventory_label("storage", "Chest4Inventory") == "Container 3"
    assert present.inventory_label("storage", "ChestMagicInventory", chest_name="") \
        == "Base Salvage Capsule (planet)"


def _chest(name, *slots):
    return {"Name": name, "Slots": list(slots), "Width": 5, "Height": 1,
            "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)]}


def _save():
    oxygen = {"Type": {"InventoryType": "Substance"}, "Id": "^OXYGEN", "Amount": 5,
              "MaxAmount": 9999, "Index": {"X": 0, "Y": 0}}
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "Inventory": _chest("", oxygen),
        "Chest1Inventory": _chest("BLD_STORAGE_NAME"),
        "Chest2Inventory": _chest("Miscellaneous", oxygen),
        "Chest4Inventory": _chest("<RED>REDS</>", oxygen),
        "ChestMagicInventory": _chest(""),
    }}}


def _two_games():
    """A save with an expedition: the same container named one way in each."""
    def psd(name):
        return {"UniverseAddress": {"RealityIndex": 0}, "Chest4Inventory": _chest(name)}
    return {"CommonStateData": {"SaveName": "Second"}, "ActiveContext": "Main",
            "BaseContext": {"PlayerStateData": psd("<GREEN>Ores</>")},
            "ExpeditionContext": {"PlayerStateData": psd("Trip")}}


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save(), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _two_games(), name="Second", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _place(win, slot):
    return next(s.place for s in win.snapshot.live.saves if s.place.slot == slot)


def test_the_list_and_the_title_name_each_container(window):
    page = window.show("inventories")
    window.open_inventory(_place(window, 1), "base", "exosuit", None, "Inventory", 0, 0)
    names = {page.inventories[int(i)].field: page.containers.set(i, "name")
             for i in page.containers.get_children()}
    assert names["Chest1Inventory"] == "Container 0"
    assert names["Chest2Inventory"] == "Container 1 - Miscellaneous"
    assert names["Chest4Inventory"] == "Container 3 - REDS"
    assert names["ChestMagicInventory"] == "Base Salvage Capsule (planet)"
    iid = next(i for i in page.containers.get_children()
               if page.inventories[int(i)].field == "Chest4Inventory")
    page.containers.selection_set(iid)
    page._on_container()
    assert page.title.cget("text") == "Container 3 - REDS"


def test_each_save_and_each_game_of_a_save_shows_its_own_names(window):
    """The names are kept by save and by where in the save, so another save's
    container, or the expedition's, never shows this one's name."""
    page = window.show("inventories")
    for slot, context, want in ((2, "expedition", "Container 3 - Trip (expedition)"),
                                (1, "base", "Container 3 - REDS"),
                                (2, "base", "Container 3 - Ores")):
        window.open_inventory(_place(window, slot), context, "storage", None, "Chest4Inventory",
                              0, 0)
        assert page.title.cget("text") == want
        row = next(i for i in page.containers.get_children()
                   if page.inventories[int(i)].field == "Chest4Inventory")
        assert page.containers.set(row, "name") == want


# --- everywhere -------------------------------------------------------------------------------

def _root():
    return testing.obfuscated(_save())


def test_a_change_names_the_container_it_is_made_in():
    from nms_savecraft import inventory_edits as ie
    root = _root()
    where = ("BaseContext", "PlayerStateData", "Chest4Inventory")
    inv = ie.inventory(root, where)
    assert ie._name(inv, root) == "Container 3 - REDS"
    moved = ie.move(root, ie.SlotRef(where, 0, "OXYGEN", 0, 0), 1, 0)
    assert moved.what.endswith(" in Container 3 - REDS"), moved.what


def test_the_save_index_keeps_each_container_s_own_name(tmp_path):
    from nms_savecraft import saveindex
    facts = saveindex.root_facts(_root())
    assert facts.chests == {"base|Chest2Inventory": "Miscellaneous",
                            "base|Chest4Inventory": "REDS"}
    path = tmp_path / "f.json"
    saveindex._store(path, facts)
    assert saveindex._load(path).chests == facts.chests


def test_a_save_read_before_the_names_were_kept_is_read_once_more(tmp_path):
    import dataclasses
    import hashlib

    from nms_savecraft import saveindex
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, _save(), name="Main")
    data = (folder / "save.hg").read_bytes()
    old = dataclasses.replace(saveindex.root_facts(_root()), chests=None)
    saveindex._store(tmp_path / f"{hashlib.sha256(data).hexdigest()}.json", old)
    assert saveindex.facts_of(data, cache_dir=tmp_path).chests == {
        "base|Chest2Inventory": "Miscellaneous", "base|Chest4Inventory": "REDS"}


def test_find_items_names_the_container_a_stack_is_in(window):
    page = window.show("items")
    page.query.set("oxygen")
    page.run()
    wheres = {page.tree.set(i, "where") for i in page.tree.get_children()}
    assert {"Container 1 - Miscellaneous", "Container 3 - REDS"} <= wheres, wheres


def test_an_egg_s_location_names_its_container(window):
    """The Assets page's Location of an egg item and its Remove entry."""
    from types import SimpleNamespace

    from nms_savecraft import eggcheck
    page = window.pages["assets"]
    page.snap = window.snapshot
    c = SimpleNamespace(place=_place(window, 1), asset=SimpleNamespace(context="base"))
    held = eggcheck.Holder("storage", None, "Chest4Inventory", 0)
    assert page.holder_label(c, held) == "Container 3 - REDS (column 1, row 1)"
