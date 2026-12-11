"""The tool in use, Jump to an exocraft, expedition imports and greyed actions: each defect
proved first, then fixed. Made-up
saves only; no real dialog opens."""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, copies, share
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import itemactions
from nms_savecraft.saveindex import Place

from . import test_copies
from .test_copies import empty_ship, empty_tool, root_of, save, ship, tool
from .test_exocraft_marks import exo_app  # noqa: F401 - the fixture
from .test_gui import editable, world  # noqa: F401 - the fixtures
from .test_shipslots_page import window  # noqa: F401 - the fixture
from .test_items import inventory, slot as items_slot


# --- the active multi-tool's mirror kept the edit's question ----------------------------

def _tech(item, x, y):
    return {"Type": {"InventoryType": "Technology"}, "Id": f"^{item}", "Amount": 1,
            "MaxAmount": 100, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


def _grid(*slots, width=4, height=2):
    return {"Slots": list(slots), "ValidSlotIndices": [{"X": x, "Y": y} for y in range(height)
                                                       for x in range(width)],
            "Class": {"InventoryClass": "C"},
            "StackSizeGroup": {"InventoryStackSizeGroup": "Personal"},
            "Width": width, "Height": height, "SpecialSlots": []}


def _tools(active: int):
    store = _grid(_tech("JET1", 0, 0))
    return testing.obfuscated({"PlayerStateData": {
        "ActiveMultioolIndex": active, "WeaponInventory": json.loads(json.dumps(store)),
        "Multitools": [{"Resource": {"Filename": "MODELS/A.SCENE.MBIN"}, "Store": _grid()},
                       {"Resource": {"Filename": "MODELS/B.SCENE.MBIN"}, "Store": store}]}})


def test_the_tool_in_use_asks_the_same_question_as_any_other():
    store = ("PlayerStateData", "Multitools", 1, "Store")
    other = ie.supercharge(_tools(active=0), store, 1, 0, None)
    in_use = ie.supercharge(_tools(active=1), store, 1, 0, None)
    assert other.ask
    assert any("WeaponInventory" in c.where for c in in_use.changes)        # mirrored
    assert in_use.ask == other.ask


def test_the_mirror_keeps_every_field_of_the_edit():
    from nms_savecraft.edits import Edit
    root = _tools(active=1)
    where = ("PlayerStateData", "Multitools", 1, "Store", "SpecialSlots")
    made = Edit("x", (api.Replace(where, "[]"),), "Q?", drops=("d",), moved=("m",))
    out = ie.mirrored(root, made)
    assert len(out.changes) == 2 and (out.ask, out.drops, out.moved) == ("Q?", ("d",), ("m",))


# --- Jump to an exocraft the box hides ------------------------------------------------

def test_jump_to_an_exocraft_the_box_hides_shows_and_chooses_it(exo_app):  # noqa: F811
    app = exo_app
    gone = next(c for c in app.snapshot.index.copies
                if c.asset.kind == "exocraft" and c.asset.index == 2)    # its Geobay gone
    page = app.show("assets")
    app.update()
    assert page.hide_exo.get() is True
    itemactions.jump_to_asset(app, gone)
    app.update()
    chosen = [page.rows.get(i) for i in page.tree.selection()]
    assert [(c.asset.kind, c.asset.index) for c in chosen if c is not None] == [("exocraft", 2)]
    assert page.hide_exo.get() is False                 # unticked, as a hidden platform is


# --- an import into an expedition the game does not play warns ---------------------------

def _two(active):
    base = save("X", [tool("Main", 1), empty_tool()], [ship("Home")], [False])
    exp = save("X", [tool("Trip", 2), empty_tool()],
               [ship("Flown", seed=0x76), empty_ship(), empty_ship()], [False, False, False])
    return {"CommonStateData": base["CommonStateData"], "ActiveContext": active,
            "BaseContext": base["BaseContext"], "ExpeditionContext": exp["BaseContext"]}


@pytest.fixture
def two_saves(tmp_path):
    """tests/test_copies.py's Source and Target (its own world fixture, by another name)."""
    yield from test_copies.world.__wrapped__(tmp_path)


def test_an_import_into_an_expedition_not_played_warns_as_a_copy_does(two_saves):
    live, _vault = two_saves
    testing.write_steam_save(live, 2, _two("Main"), name="Target")      # plays its main game
    source = root_of(live, 1)
    swift = next(a for a in api.assets_of(source) if a.name == "Swift")
    target = root_of(live, 2)
    shared = share.read_shared(share.export_asset(source, swift, 4233))
    imported = share.import_asset(shared, target, "expedition")
    assert imported.changes[0].where[0] == "ExpeditionContext"
    assert copies.EXPEDITION_WARNING in imported.ask
    testing.write_steam_save(live, 3, _two("Season"), name="Playing")   # on its expedition
    played = share.import_asset(shared, root_of(live, 3), "expedition")
    assert copies.EXPEDITION_WARNING not in played.ask


def test_an_other_editor_s_file_keeps_its_question_with_its_note(monkeypatch):
    from nms_savecraft.edits import Edit
    made = Edit("put it in", ("c",), "Q?")
    monkeypatch.setattr(share, "import_asset", lambda *a, **k: made)
    out = share._noted(made, ", without its colours")
    assert (out.what, out.changes, out.ask) == ("put it in, without its colours", ("c",), "Q?")


# --- removing one of an egg's two items asks, as any Remove does -------------------------

def test_removing_one_of_two_items_of_an_egg_asks_first(tmp_path, monkeypatch):
    from nms_savecraft.gui import messagebox

    from .test_egg_icons import _data
    from .test_gui import close, open_app, pump, save as gui_save
    live = tmp_path / "st_76561198000000001"
    root = gui_save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Quad",
                    "CreatureSeed": [True, "0x0"]}]
    for x in (5, 6):                    # two items of one egg (a duplicate)
        psd["Inventory"]["Slots"].append({"Type": {"InventoryType": "Product"}, "Id": "^EGG1",
                                          "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0,
                                          "FullyInstalled": True, "Index": {"X": x, "Y": 0}})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    _data(tmp_path / "nmsdata")
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(tmp_path / "nmsdata")),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            page = win.show("inventories")
            page.container = next(inv for inv in page.inventories if inv.owner == "exosuit"
                                  and inv.field == "Inventory")
            egg = next(s for s in page.container.slots if s.item == "EGG1")
            edited = []
            monkeypatch.setattr(page, "_edit", lambda build, place=None: edited.append(build))
            page._remove(egg)
            assert not asked and len(edited) == 1       # one question, the edit's own
            disk = api.read_member(api.scan_save_dir(live).slots[1].newest).root
            edit = edited[0](disk)
            assert edit.ask.startswith("Remove ") and "from this inventory?" in edit.ask
        finally:
            close(win)


# --- what is refused on the click is greyed with why --------------------------------------

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def _copy(platform, current):
    a = api.Asset(context="base", kind="ship", index=0,
                  where=("BaseContext", "PlayerStateData", "ShipOwnership", 0),
                  key=f"{SHIP}|0x51", name="Swift", model=SHIP, cls="C", current=current,
                  galaxy=None, address=None)
    place = Place(Path("x") / ("wgs" if platform == "xbox" else "st_1"), platform, 1, "A")
    return SimpleNamespace(place=place, asset=a, load=None, playthrough=None)


def _whys(copy):
    other = SimpleNamespace(place=Place(Path("y"), "steam", 2, "A"),
                            facts=SimpleNamespace(galaxy={"base": 0}))
    mine = SimpleNamespace(place=copy.place, facts=SimpleNamespace(galaxy={"base": 0}))
    app = SimpleNamespace(snapshot=SimpleNamespace(live=SimpleNamespace(saves=[mine, other],
                                                                        others=[])),
                          storage_place=lambda: None)
    groups = itemactions.of_asset(app, copy, here="assets")
    return {a.text: a.why for g in groups for a in g if a.changes}


def test_an_xbox_save_s_changes_are_offered_too():
    """Xbox saves are changed since core 0.6.5.3 (the official release)."""
    xbox = _whys(_copy("xbox", current=False))
    for text in ("Edit ship...", "Take the look of another ship...", "Make it my current ship",
                 "Delete ship..."):
        assert xbox[text] == "", text


def test_the_ship_in_use_is_not_offered_for_deleting():
    in_use = _whys(_copy("steam", current=True))
    assert in_use["Delete ship..."] == itemactions.IN_USE
    assert _whys(_copy("steam", current=False))["Delete ship..."] == ""


# --- the expedition entry of the save box is a Back step --------------------------------

def test_picking_the_expedition_entry_is_a_back_step(editable):  # noqa: F811
    from .test_gui import pump
    app, _asked, live = editable
    testing.write_steam_save(live, 2, {
        "CommonStateData": {"SaveName": "Second"}, "ActiveContext": "Main",
        "BaseContext": {"PlayerStateData": {"UniverseAddress": {"RealityIndex": 0},
                                            "Inventory": inventory(items_slot("OXYGEN", 5, 0))}},
        "ExpeditionContext": {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0},
            "Inventory": inventory(items_slot("CASING", 3, 0, kind="Product"))}}},
        name="Second", saved_at=int(time.time()))
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    page = app.show("inventories")
    # each entry names the save, then its game release
    entry = {start: next(k for k in page.places if k.startswith(start + "  "))
             for start in ("Second  [S2]", "Second - Expedition  [S2]")}
    page.save.set(entry["Second  [S2]"])
    page._on_save()
    app.update()
    before = len(app.backward)
    page.save.set(entry["Second - Expedition  [S2]"])
    page._on_save()
    app.update()
    assert {i.context for i in page.inventories} == {"expedition"}
    assert len(app.backward) == before + 1
    app.go_back()
    app.update()
    assert {i.context for i in page.inventories} == {"base"}


def test_the_ship_slots_page_greys_deleting_the_ship_in_use(window):  # noqa: F811
    from .test_shipslots_page import _page
    page = _page(window)
    entries = {label: on for label, _cmd, on in page.menu_entries(0)}      # flown: slot 1
    assert entries.get(f"Delete ship...: {itemactions.IN_USE}") is False
    others = {label: on for label, _cmd, on in page.menu_entries(3)}
    assert others.get("Delete ship...") is True
