"""Copy and paste of stacks: each fault proven by a test that failed before its fix, kept as its
test; the clean check kept too. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft import itemclip
from nms_savecraft.edits import EditError

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click
from .test_inventory_paste import CTRL, SHIFT, _ctrl_click, _key, _page, _ship, _stacks
from .test_itemclip import SOURCE, _clip, _inv, _pasted, _root, _where
from .test_items import slot


# --- itemclip, no Tk -------------------------------------------------------------------------

def test_paste_into_empty_slots_skips_a_broken_slot():
    """Ctrl+Shift+V: the first empty slot is broken; the stack should go to the next empty,
    unbroken one. Before the fix ``spots`` took ``ie.free_slots`` (broken ones included) and
    the whole paste was refused."""
    cargo = _inv()
    cargo["SpecialSlots"] = [{"Index": {"X": 0, "Y": 0},
                              "Type": {"InventorySpecialSlotType": "Broken"}}]
    root = _root(SOURCE, cargo)
    ship = ie.inventory(root, _where(root, "ship"))
    # the set-up (free_slots leaves a Broken one out: the game drops what it
    # holds on load)
    assert (0, 0) in ie.broken_slots(ship) and (0, 0) not in ie.free_slots(ship)
    edit = itemclip.paste(root, _where(root, "ship"), None, _clip(root, [(0, 0)]), None,
                          same_save=False, empty_only=True, most=lambda *a: 9999)
    assert set(_pasted(edit)) == {(1, 0)}


def test_the_preview_marks_a_stack_too_big_for_the_target(tmp_path):
    """15 Metal Plating copied from a chest (20 a stack) onto an exosuit cell (10 a stack):
    the paste is refused, but the preview calls the cell fine (blue)."""
    from nms_savecraft import gamedata
    from .test_inventory_edits import data_root, save, where
    raw = save()
    raw["BaseContext"]["PlayerStateData"]["Chest1Inventory"]["Slots"][0]["Amount"] = 15
    root = testing.obfuscated(raw)
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    clip = itemclip.copy_stacks(root, where("Chest1Inventory"), [(0, 0)], data)
    with pytest.raises(EditError, match="fit"):
        itemclip.paste(root, where("Inventory"), (0, 1), clip, data, same_save=False)
    exosuit = ie.inventory(root, where("Inventory"))
    # the page gives the preview the target's limit as Add item reads it (most_seen)
    most = lambda item, kind: ie.most_seen(api.inventories_of(root),  # noqa: E731
                                           ie.stack_option(root, exosuit), exosuit, item,
                                           kind, data)
    (x, y, why), = itemclip.preview(exosuit, (0, 1), clip, data, most=most,
                                    option=ie.stack_option(root, exosuit))
    assert why, "the preview draws blue where the paste is refused"


def test_no_paste_into_a_grave():
    """Move and Copy never offer a grave (pages_inventory._listed: what lies there is lost when
    the player dies again); paste puts stacks there."""
    psd = {"UniverseAddress": {"RealityIndex": 0}, "Inventory": SOURCE,
           "GraveInventory": _inv(slot("CARBON", 5, 0))}
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd}})
    grave = next(i.where for i in api.inventories_of(root) if i.owner == "grave")
    with pytest.raises(EditError):
        itemclip.paste(root, grave, (1, 0), _clip(root, [(0, 0)]), None, same_save=False,
                       most=lambda *a: 9999)


def test_clean_a_paste_beside_a_hashed_technology_keeps_every_slot(tmp_path):
    """The whole-list Replace, written through the core and read back: the slots already there
    (a hashed, non-UTF-8 technology id among them) come back exactly. Passes: clean."""
    from nms_savecraft import gamedata
    from .test_inventory_edits import HASHED, data_root, root_of, save, where, write
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main")
    vault = api.create_vault(tmp_path / "vault")
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    with testing.game_closed():
        before = ie.inventory(root_of(live), where("Inventory"))
        clip = itemclip.copy_stacks(root_of(live), where("Chest1Inventory"), [(0, 0)], data)
        write((live, vault, data), lambda root: itemclip.paste(
            root, where("Inventory"), (0, 1), clip, data, same_save=True))
        after = ie.inventory(root_of(live), where("Inventory"))
    assert after.slots[:len(before.slots)] == before.slots
    assert any(s.item == HASHED[1:] for s in after.slots)
    assert [(s.x, s.y, s.item, s.amount, s.max_amount) for s in after.slots[len(before.slots):]] \
        == [(0, 1, "CASING", 7, 10)]


# --- the page --------------------------------------------------------------------------------

def _other_save(page):
    label = next(k for k, s in page.places.items() if s.place != page.shown)
    page.save.set(label)
    page._on_save()
    page.app.update()


def test_picks_do_not_follow_into_another_save(editable):
    """Two stacks picked in one save's exosuit; another save chosen. Before the fix the picks
    (kept by the inventory's path alone) are boxed in the other save and Ctrl+C copies its
    stacks, never picked there."""
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    first = page.shown
    _other_save(page)
    assert page.shown != first and page.container is not None
    assert page.picked_cells() == set()


def test_a_paste_goes_with_the_save_its_stacks_came_from(editable):
    """Oxygen set to 100 in save A (held), copied, pasted into save B. Save A's changes taken
    back (Held.drop: the game saved A) should take the paste back too, as Ship slots' paste
    does (reads=clip.place). Before the fix the paste stays, made from a change that is gone."""
    app, _asked, _live = editable
    page = _page(app)
    source = page.shown
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    ref = page._ref(oxygen)
    first = app.snapshot
    page._edit(lambda root: ie.set_amount(root, ref, 100, page._data()))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    _click(page, oxygen.x, oxygen.y)
    page.key_copy(_key(page))
    assert app.clipboard.clip.payload.stacks[0].amount == 100
    _other_save(page)
    first = app.snapshot
    page.key_paste(_key(page, SHIFT | CTRL))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what.startswith("paste")
    dropped = app.held.drop([source])
    assert any(c.what.startswith("paste") for c in dropped)


def test_the_preview_marks_a_stack_that_would_land_past_the_grid(editable):
    """Two stacks side by side, pasted at the ship's last column: the second has no cell. Before
    the fix that one is not drawn at all, so the outline is all blue and the paste refused."""
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    assert b == (a[0] + 1, a[1])
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    width = page.container.width
    last = (width - 1, 0)
    assert last not in set(_stacks(page))
    _click(page, *last)
    assert page.canvas.find_withtag("paste_ok")
    assert page.canvas.find_withtag("paste_bad")


def test_the_dots_of_a_paste_into_empty_slots_are_where_it_went(editable, monkeypatch):
    """A held Duplicate fills the exosuit's first empty slot; the save then changed on disk
    (the game, or the Vault putting a save back) before the window read it again. Ctrl+Shift+V:
    _hold_change takes the held change back and builds the paste from the save on disk, where
    that slot is empty again; the dots were computed from the grid shown (pages_inventory
    paste: ``spots(self.container, ...)``), so they mark the wrong cell."""
    from nms_savecraft.held import CELL
    app, _asked, _live = editable
    page = _page(app)
    place, where = page.shown, tuple(page.container.where)
    taken = _stacks(page)
    free = [(x, 0) for x in range(5) if (x, 0) not in set(taken)]
    oxygen = next(s for s in page.container.slots if s.item == "OXYGEN")
    ref = page._ref(oxygen)
    first = app.snapshot
    page._edit(lambda root: ie.duplicate(root, ref, *free[0], page._data()))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    casing = next((s.x, s.y) for s in page.container.slots if s.item == "CASING")
    _click(page, *casing)
    page.key_copy(_key(page))
    once = [[place]]
    monkeypatch.setattr(app.held, "changed_on_disk", lambda: once.pop() if once else [])
    first = app.snapshot
    page.key_paste(_key(page, SHIFT | CTRL))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    change = app.held.changes[-1]
    assert change.what.startswith("paste")
    inv = ie.inventory(app.held.root(place), where)
    pasted = {(s.x, s.y) for s in inv.slots if s.item == "CASING" and (s.x, s.y) != casing}
    marked = {tuple(m[-2:]) for _p, m in change.marks if m[:1] == (CELL,)}
    assert marked == pasted


def test_the_paste_outline_goes_when_the_clipboard_changes_on_another_page(editable):
    """The clipboard emptied while Ship slots shows: back on Inventories the old outline is
    still drawn (on_show draws nothing unless a new read came)."""
    app, _asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    _click(page, *a)
    page.key_copy(_key(page))
    free = next((x, 0) for x in range(5) if (x, 0) not in set(_stacks(page)))
    _click(page, *free)
    assert page.canvas.find_withtag("paste_ok")
    app.show("shipslots")
    app.update()
    app.clipboard.clear()
    app.show("inventories")
    app.update()
    assert not page.canvas.find_withtag("paste_ok")
