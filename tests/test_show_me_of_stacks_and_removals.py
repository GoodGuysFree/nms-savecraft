"""Show me of stacks, removals, Ctrl+C while the game runs and History steps: each fault proven by a
test that failed before its fix, kept as its test; the clean checks kept too. Made-up saves only."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft import saveindex, shipslots, writer
from nms_savecraft.gui import actions, dots

from .test_gui import SHIP, app, close, editable, open_app, pump, world  # noqa: F401
from .test_inventory_grid import _click, pages_inventory
from .test_inventory_paste import _ctrl_click, _key, _page, _stacks
from .test_items import inventory, slot
from .test_show_me_and_back import _remove, _row, placed_window  # noqa: F401


# --- made-up saves --------------------------------------------------------------------------

def _ship(name, seed, x, amount):
    return {"Name": name, "Resource": {"Filename": SHIP, "Seed": [True, seed]},
            "Inventory": inventory(slot("OXYGEN", amount, x))}


def _three_ships():
    from .test_gui import save
    root = save("First")
    psd = root["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"] = [
        _ship("Swift", "0x51", 2, 900), _ship("Heron", "0x52", 0, 111),
        _ship("Kite", "0x53", 3, 222),
        {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
         "Inventory": {"Slots": [], "ValidSlotIndices": [], "Width": 4, "Height": 1}}]
    psd["PrimaryShip"] = 0
    return root


@pytest.fixture
def ships_window(world, tmp_path, monkeypatch):
    live, settings, cache = world
    testing.write_steam_save(live, 1, _three_ships(), name="First", saved_at=1_790_000_500)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: asked.append(a[1]))
    with testing.game_closed():
        win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                       watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win, asked
        finally:
            close(win)


def _settled(win, before):
    return pump(win, lambda: win.snapshot is not before and not win._loading and not win.stale)


def _copy_from_heron(win):
    """Heron's (ship slot 2, index 1) only stack copied on Inventories."""
    place = next(s.place for s in win.snapshot.live.saves if s.place.slot == 1)
    win.open_inventory(place, "base", "ship", 1)
    win.update()
    page = win.pages["inventories"]
    assert page._owner_of(page.container) == "Heron"
    (cell,) = _stacks(page)
    _click(page, *cell)
    page.key_copy(_key(page))
    clip = win.clipboard.clip
    assert clip is not None and clip.origin[0] == "inventories"
    return place, clip


# --- Show me of stacks ----------------------------------------------------------------------

def test_show_me_of_stacks_goes_to_the_ship_they_were_copied_from(ships_window):
    """Stacks copied from Heron's inventory; Heron then swapped slots with Kite (held). Show me
    should open Heron's inventory; it opens the one at Heron's old index: Kite's, with Heron's
    cells picked (this was fixed for a ship's own clip, not for its stacks')."""
    win, _asked = ships_window
    place, _clip = _copy_from_heron(win)
    before = win.snapshot
    assert actions.run_edit(win, place, lambda r: shipslots.move(r, 1, 2)) is not None
    assert _settled(win, before)
    win.show("assets")
    win.update()
    win.show_clip_origin()
    win.update()
    page = win.pages["inventories"]
    assert win.current == "inventories"
    assert page._owner_of(page.container) == "Heron", (
        f"Show me opened {page._owner_of(page.container)!r}'s inventory")


def test_show_me_of_stacks_whose_ship_is_gone_changes_nothing_but_the_words(ships_window):
    """Stacks copied from Heron; Heron deleted (held). Show me should only say so, as it does
    for a ship's or an asset's clip; it switches to Inventories, picks the save
    and records a Back step all the same."""
    win, _asked = ships_window
    place, _clip = _copy_from_heron(win)
    before = win.snapshot
    assert actions.run_edit(win, place, lambda r: shipslots.delete(r, 1)) is not None
    assert _settled(win, before)
    win.show("assets")
    win.update()
    steps = list(win.backward)
    win.show_clip_origin()
    win.update()
    assert win.current == "assets", f"Show me went to {win.current}"
    assert win.backward == steps


# --- the game running -----------------------------------------------------------------------

def test_while_the_game_runs_the_slot_menu_s_copy_stays_on_as_ctrl_c_does(editable,
                                                                            monkeypatch):
    """Copy to clipboard only reads (Ctrl+C copies while the game runs; Ship slots keeps its
    Copy on): the slot menu greys it with every entry, with no why."""
    import tkinter as tk

    from nms_savecraft.gui.widgets import entry_state
    app, _asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    app._running = True
    states = {}

    def popup(menu, *_a):                   # as the user sees each entry (widgets.popup)
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "command":
                states[str(menu.entrycget(i, "label"))] = entry_state(menu, i)
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=a[0] * step + 5, y=a[1] * step + 5, x_root=0, y_root=0))
    copy = next(label for label in states if label.startswith("Copy to clipboard"))
    page.key_copy(_key(page))
    assert app.clipboard.clip is not None                   # the key copies
    assert states[copy] == "normal", f"the menu's {copy!r} is {states[copy]}"


# --- Del with stacks picked -----------------------------------------------------------------

def test_del_with_two_stacks_picked_removes_not_just_one(editable):
    """Two stacks picked (both boxed in blue; Ctrl+C copies both); Del removes only the one
    clicked last and leaves the other picked."""
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    assert page.picked_cells() == {a, b}
    first = app.snapshot
    page.key_delete(_key(page))
    _settled(app, first)
    page = app.pages["inventories"]
    left = set(_stacks(page)) & {a, b}
    assert len(app.held) == 0 or not left, f"Del removed one of the two picked; {left} stays"


# --- dots -----------------------------------------------------------------------------------

def test_the_object_after_a_removed_beacon_gets_no_dot(placed_window):
    """Remove... of the save beacon at BaseBuildingObjects[0]: the save point after it moves up
    into its place, and the explicit mark actions.remove_placed passes (marks=(a.where,)) dots
    it red, though the change never touched it (a removal marks its own row)."""
    win, _asked = placed_window
    beacon = _row(win, "^BUILDBEACON")
    _remove(win, beacon)
    point = _row(win, "^BUILDSAVE")
    assert point.asset.where == beacon.asset.where          # moved up into its place
    assert dots.Marks(win.held).of(point.place, point.asset.where) is None


# --- Back and Forward -----------------------------------------------------------------------

def test_picking_other_versions_on_history_is_a_step(app, tmp_path, monkeypatch):
    """docs/using.md: "picking another save or version is a step too" (tests/
    test_back_forward_views.py: "Ship slots and History ... picking another save or version
    there is a step"). On History, picking other versions to compare is none: Back leaves."""
    from .test_history_page import _two_versions
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now"])
    app.update()
    page.tree.selection_set(["now", "v0"])
    app.update()
    app.go_back()
    app.update()
    assert app.current == "history", f"Back went to {app.current}"
    assert set(app.pages["history"].tree.selection()) == {"now"}


# --- CLEAN checks ---------------------------------------------------------------------------

def test_clean_an_old_cache_without_stats_is_read_again_once(tmp_path, monkeypatch):
    """CLEAN: a cache file of an older build (no stats) is decoded again once, then trusted."""
    from .test_gui import save
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First")
    data = (live / "save.hg").read_bytes()
    cache = tmp_path / "cache"
    saveindex.facts_of(data, cache_dir=cache)
    (path,) = cache.glob("*.json")
    held = json.loads(path.read_text(encoding="utf-8"))
    held.pop("stats")
    held.pop("stats_v")
    path.write_text(json.dumps(held), encoding="utf-8")
    calls = []
    real = api.decode_save
    monkeypatch.setattr(api, "decode_save", lambda *a, **k: calls.append(1) or real(*a, **k))
    first = saveindex.facts_of(data, cache_dir=cache)
    second = saveindex.facts_of(data, cache_dir=cache)
    third = saveindex.facts_of(data, cache_dir=cache)
    assert len(calls) == 1
    assert first.stats is not None and first.stats == second.stats == third.stats


def test_clean_paste_sort_del_held_in_a_row_and_undone(editable):
    """CLEAN: a paste (the Slots list set whole), a Sort of the same inventory (each Index set)
    and a Del (one slot taken out), held in a row: each built from the one before; the dots of
    the newest are its own; Undo takes each back to exactly the state before it."""
    app, _asked, _live = editable
    page = _page(app)
    place, where = page._place(), tuple(page.container.where)

    def now():
        inv = ie.inventory(writer.root_now(app.held, place), where)
        return sorted(((s.x, s.y), s.item, s.amount) for s in inv.slots if s.item)
    start = now()
    a = _stacks(page)[0]
    _click(page, *a)
    page.key_copy(_key(page))
    free = sorted((c for c in page.container.valid if c not in set(_stacks(page))),
                  key=lambda c: (c[1], c[0]))
    _click(page, *free[0])
    first = app.snapshot
    page.key_paste(_key(page))
    assert _settled(app, first) and len(app.held) == 1
    pasted = now()
    assert len(pasted) == len(start) + 1
    page = app.pages["inventories"]
    first = app.snapshot
    page._whole(lambda root, w: ie.sort(root, w, page._data(), by="amount"))
    assert _settled(app, first) and len(app.held) == 2
    sorted_ = now()
    assert sorted(r[1:] for r in sorted_) == sorted(r[1:] for r in pasted) and sorted_ != pasted
    page = app.pages["inventories"]
    cell = _stacks(page)[-1]
    _click(page, *cell)
    first = app.snapshot
    page.key_delete(_key(page))
    assert _settled(app, first) and len(app.held) == 3
    deleted = now()
    assert len(deleted) == len(sorted_) - 1
    marks = dots.Marks(app.held)
    assert marks.cell(place, where, *cell) == dots.NEW
    for want in (sorted_, pasted, start):
        app.held.undo()
        assert now() == want


# --- side issues ----------------------------------------------------------------------------

def test_ctrl_v_with_stacks_on_ship_slots_says_where_they_go(editable):
    app, _asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    _click(page, *a)
    page.key_copy(_key(page))
    slots = app.show("shipslots")
    app.update()
    assert slots.key_paste(SimpleNamespace(widget=slots, state=0)) == "break"
    assert "Inventories page" in app.status_text.get()


def test_an_egg_s_item_is_not_offered_copy(editable, monkeypatch):
    from dataclasses import replace

    from .test_inventory_grid import _menu
    app, _asked, _live = editable
    page = _page(app)
    stack = next(s for s in page.container.slots if s.item)
    egg = replace(stack, item="EGG1")
    page.container = replace(page.container, slots=tuple(
        egg if (s.x, s.y) == (egg.x, egg.y) else s for s in page.container.slots))
    labels = _menu(page, monkeypatch, egg.x, egg.y)
    assert any(label.startswith("Copy to clipboard: an egg's item") for label in labels)
