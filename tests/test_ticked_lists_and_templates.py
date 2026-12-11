"""Never-held items in ticked lists, stat ranges, drafts and templates: the defect proven by a
probe that failed before its fix, and the clean checks, kept as tests; the traced defects'
tests after them. Made-up saves and
game data only."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from tkinter import ttk

from nms_savecraft import gamedata, present, upgrades
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import actions, pages_inventory

from .test_gui import app, editable, world  # noqa: F401 - the fixtures
from .test_gui_edge_cases import _catch_bgerror, _hidden_toplevels

EXOSUIT = SimpleNamespace(owner="exosuit", field="Inventory", slots=[], index=None,
                          context="base", valid=[], stack_group="Default",
                          where=("PlayerStateData", "Inventory"))


def _data(root: Path, products: dict, tables: dict) -> gamedata.GameData:
    """test_inventory_edits' made-up data, with more products and more tables."""
    from .test_inventory_edits import data_root
    data_root(root)
    shard = root / "tables" / "items.product" / "0.json"
    held = json.loads(shard.read_text(encoding="utf-8"))
    held["records"].update(products)
    shard.write_text(json.dumps(held), encoding="utf-8")
    set_json = root / "sets" / "200" / "set.json"
    meta = json.loads(set_json.read_text(encoding="utf-8"))
    for name, records in tables.items():
        rel = f"tables/{name}/0.json"
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                encoding="utf-8")
        meta["tables"][name] = {"shards": [rel]}
    set_json.write_text(json.dumps(meta), encoding="utf-8")
    return gamedata.GameData(root, "200")


# --- the real data's S23_PRISMS_EGG ("Companion Egg", Type Curiosity, rules.never_held
# message-icon of R_PRISMS_EGG, GcRewardSpecificPetEgg) passes the egg rule when ticked ---------

def test_ticked_list_offers_a_companion_egg_that_is_no_egg(tmp_path):
    data = _data(tmp_path / "d", {
        "S23_PRISMS_EGG": {"game": {"NameLower": "Companion Egg", "Type": "Curiosity",
                                    "StackMultiplier": 1}},
        "EGG1": {"game": {"NameLower": "Companion Egg", "Type": "CreatureEgg",
                          "StackMultiplier": 0}}},
        {"rules.never_held": {"S23_PRISMS_EGG": {"item_table": "items.product", "reasons": [
            {"type": "message-icon"}]}}})
    assert ie.add_refused(EXOSUIT, "EGG1", "Product", data, tolerated=True)   # the real egg
    names = {row[0] for row in pages_inventory.catalog(data, EXOSUIT, tolerated=True)}
    # the only "Companion Egg" the ticked list offers is the reward's icon token: no egg record,
    # nothing to hatch, yet named as the egg the egg rule keeps out
    assert "Companion Egg" not in names


# --- clean: the page's Add item asks before it holds a never-held item ---------------------

def test_the_page_asks_before_adding_a_never_held_item(editable, monkeypatch):
    from .test_gui import pump
    app, asked, _live = editable
    stack = next(s for s in app.snapshot.found.stacks
                 if s.item == "OXYGEN" and s.owner == "exosuit" and s.place.slot == 2)
    app.open_inventory(stack.place, "base", "exosuit", None, "Inventory", 0, 0)
    page = app.pages["inventories"]
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._press(SimpleNamespace(x=2, y=2))                 # (0, 0) made free, as test_gui does
    page._release(SimpleNamespace(x=3 * step + 2, y=2))
    assert pump(app, lambda: app.snapshot is not first)
    data = page._data()
    data.table("items.product")
    data._tables["rules.slot_sources"] = {"CASING": {"held": False,
                                                     "item_table": "items.product"}}
    assert ie.add_refused(page.container, "CASING", "Product", data)
    monkeypatch.setattr(pages_inventory, "add_item_dialog",
                        lambda *_a, **_k: ("CASING", "Product", 1))
    monkeypatch.setattr(ie, "known_max", lambda *_a, **_k: 10)
    monkeypatch.setattr(actions, "_unlocks_wanted", lambda *_a, **_k: [])
    before = len(app.held)
    asked.clear()
    page._add()
    assert any("never holds" in str(q) and "Add it anyway?" in str(q) for q in asked), asked
    assert len(app.held) == before + 1


# --- clean: the tick re-fills the window, untick gives the first list back -------------------

def test_the_tick_refills_and_unticks_without_a_tcl_error(app, monkeypatch):
    data = app.snapshot.data
    data.table("items.product")
    data._tables["rules.slot_sources"] = {"CASING": {"held": False,
                                                     "item_table": "items.product"}}
    made = _hidden_toplevels(monkeypatch)
    errors = _catch_bgerror(app)
    seen = {}

    def widgets(win, kind):
        found, out = [win], []
        while found:
            w = found.pop()
            found.extend(w.winfo_children())
            if isinstance(w, kind):
                out.append(w)
        return out

    def act():
        win = made[-1]
        (tree,) = widgets(win, ttk.Treeview)
        (tick,) = widgets(win, ttk.Checkbutton)
        seen["label"] = str(tick.cget("text"))
        ids = lambda: [tree.set(r, "name") for r in tree.get_children("")]  # noqa: E731
        seen["plain"] = ids()
        tick.invoke()
        win.update()
        seen["ticked"] = ids()
        tick.invoke()
        win.update()
        seen["again"] = ids()
        tick.invoke()
        win.update()
        rows = tree.get_children("")
        pick = next(r for r in rows if tree.set(r, "name") == "Metal Plating")
        tree.selection_set(pick)
        tree.event_generate("<<TreeviewSelect>>")
        win.update()
        (add,) = [b for b in widgets(win, ttk.Button) if b.cget("text") == "Add"]
        add.invoke()
    app.after(50, act)
    result = pages_inventory.add_item_dialog(app, app, data, None)
    app.update()
    assert "Metal Plating" not in seen["plain"] and "Metal Plating" in seen["ticked"]
    assert seen["again"] == seen["plain"]
    assert result is not None and result[0] == "CASING"
    assert seen["label"] == "Show non-item items"      # those words alone
    assert not errors, errors


# --- clean: the ranges on real-shaped rows --------------------------------------------------

def _ranges_data():
    stats = {"Alien": {"BaseStatsPerClass": {
                 "A": {"BaseStats": []},
                 "S": {"BaseStats": [{"BaseStatID": "SHIP_DAMAGE", "Min": 50.0, "Max": 75.0},
                                     {"BaseStatID": "ALIEN_SHIP", "Min": 1.0, "Max": 1.0}]}}},
             "Royal": {"BaseStatsPerClass": {
                 "A": {"BaseStats": [{"BaseStatID": "SHIP_DAMAGE", "Min": 35.0, "Max": 50.0}]}}},
             "Corvette": {"BaseStatsPerClass": {
                 "C": {"BaseStats": [{"BaseStatID": "SHIP_DAMAGE", "Min": 0.0, "Max": 0.0}]}}}}
    tables = {"rules.inventory": {"ShipBaseStatsData": {"game": stats}},
              "assets.ships": {"BIO": {"ship_class": "Alien"}, "EXO": {"ship_class": "Royal"},
                               "BIGGS": {"ship_class": "Corvette"}}}
    return SimpleNamespace(table=lambda name: tables.get(name, {}))


def test_ranges_living_ship_royal_and_corvette_rows():
    d = _ranges_data()
    assert upgrades.stat_ranges(d, "ship", "BIO", "A") == {}            # no row: no range
    stats = [["SHIP_DAMAGE", 62.0], ["ALIEN_SHIP", 1.0]]
    assert present.stat_rows("ship", stats) == [("Base damage", "62.0")]   # the marker not shown
    assert present.stat_tips("ship", stats, upgrades.stat_ranges(d, "ship", "BIO", "S"), "S") == {
        "Base damage": "S class: 50 to 75"}
    stats = [["SHIP_DAMAGE", 40.0], ["SHIP_AGILE", 3.0]]
    assert present.stat_rows("ship", stats) == [("Base damage", "40.0"),
                                                ("Base maneuverability", "3.0")]
    assert present.stat_tips("ship", stats, upgrades.stat_ranges(d, "ship", "EXO", "A"), "A") == {
        "Base damage": "A class: 35 to 50"}
    assert present.stat_tips("corvette", [["SHIP_DAMAGE", 0.0]],
                             upgrades.stat_ranges(d, "corvette", "BIGGS", "C"), "C",
                             who="corvettes", fixed=upgrades.fixed_stats(d, "corvette",
                                                                         ("Corvette",))) == {
        "Base damage": "0 for C class corvettes"}           # not "always 0"


# --- traced: -1 is also the game's default for the index: "for a new corvette" is only
# likely, and said as such ----------------------------------------------------------------

def test_a_draft_at_minus_one_is_said_to_be_likely_for_a_new_corvette(window_drafts):
    import dataclasses
    page = window_drafts
    s = page.slots
    page.slots = dataclasses.replace(s, drafts=tuple(
        dataclasses.replace(d, for_slot=None, new=True) for d in s.drafts))
    page._draft_text()
    assert "most likely for a new corvette" in page.draft_note.cget("text")


# --- traced: a "%NAME% Exhibit" template is refused as a template, not an unlock ----

def test_an_exhibit_template_is_refused_as_a_template(tmp_path):
    data = _data(tmp_path / "d", {
        "BONE_TEMP": {"game": {"NameLower": "%NAME% Exhibit", "Type": "ExhibitBone",
                               "StackMultiplier": 1}}}, {})
    why = ie.add_refused(EXOSUIT, "BONE_TEMP", "Product", data)
    assert why and "unlocks" not in why and "carries" in why


# --- side note (traced): a stack the game never holds, pasted, asks first ---------------------

def test_a_never_held_stack_pasted_asks_first(tmp_path):
    from nms_savecraft import itemclip

    from .test_itemclip import _inv, _root, _where
    from .test_items import slot
    data = _data(tmp_path / "d", {}, {"rules.slot_sources": {
        "CASING": {"held": False, "item_table": "items.product"}}})
    root = _root(_inv(slot("CASING", 3, 0, kind="Product")))
    clip = itemclip.copy_stacks(root, _where(root), [(0, 0)], data)
    edit = itemclip.paste(root, _where(root, "ship"), (0, 0), clip, data, same_save=False,
                          most=lambda *a: 10)
    assert edit.ask and "never holds" in edit.ask


import pytest  # noqa: E402


@pytest.fixture
def window_drafts(tmp_path):
    from .test_shipslots_page import _page
    from nms_save_vault.core import api, testing
    from nms_savecraft import config, construction
    from .test_construction import base
    from .test_gui import close, open_app, pump
    from .test_play_unlocks import data_root
    from .test_shipslots_page import egg_gifting
    live = tmp_path / "st_76561198000000001"
    root = egg_gifting()
    root["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"].append(
        dict(base("UITempShipBase", 173), UserData=construction.WORKSHOP_SCRATCH))
    root["BaseContext"]["PlayerStateData"]["CorvetteEditAssociatedShipIndex"] = -1
    testing.write_steam_save(live, 1, root, name="Hatchery Run", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield _page(win)
        finally:
            close(win)
