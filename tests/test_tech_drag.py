"""A technology dragged between an owner's inventories on its page: an archived package dropped
on an empty technology slot is unpacked and installed there and leaves the general inventory,
an installed technology dropped on an empty general slot goes as its package, both as Paste
does it (and refused where Paste refuses), but moved, in one change: one Undo puts both back.
Made-up saves and game data."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, itemclip
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_gui import close, open_app, pump
from .test_tech_copy import (ALIEN, CHEST, HOLD, PSD, SHIP0, SHIP1, SUIT, SUIT_TECH, _after,
                             _hashed, _node, data, data_root, world)  # noqa: F401 - data

DAMAGED = "SHIPSLOT_DMG1"                               # a damaged slot as the game makes one
HOLD1 = PSD + ("ShipOwnership", 1, "Inventory")         # Heron's general inventory


def _ref(root, where, x, y=0):
    inv = ie.inventory(root, where)
    s = next(s for s in inv.slots if (s.x, s.y) == (x, y))
    return ie.SlotRef(tuple(where), s.number, s.item, s.x, s.y)


def _items(root, where):
    return {(s.x, s.y): s.item for s in ie.inventory(root, where).slots if s.item}


def _with_packages(data, where=HOLD1):
    """The world with the chest's Hyperdrive and Hyperdrive module packages in ``where``."""
    root = world()
    for x in (0, 1):
        root = _after(root, ie.move_to(root, _ref(root, CHEST, x), where, x, 0, data))
    return root


def test_a_package_dropped_on_a_technology_slot_is_installed_and_leaves(data):
    root = _with_packages(data)
    edit = itemclip.move_across(root, _ref(root, HOLD1, 0), SHIP1, 3, 1, data)
    after = _after(root, edit)
    hyper, node = _node(after, SHIP1, 3, 1)
    assert (hyper.item, hyper.kind, hyper.amount, hyper.max_amount) == (
        "HYPER", "Technology", 0, 200)                  # as Paste installs it
    assert api.get(node, "FullyInstalled") is True
    assert (0, 0) not in _items(after, HOLD1)          # the package is gone
    assert len(edit.changes) == 2 and edit.what.startswith("install")   # one change: one Undo


def test_a_module_s_package_keeps_its_seed(data):
    root = _with_packages(data)
    after = _after(root, itemclip.move_across(root, _ref(root, HOLD1, 1), SHIP1, 0, 0, data))
    assert _items(after, SHIP1)[(0, 0)] == "UP_HYP#00456"
    assert _items(after, HOLD1) == {(0, 0): _hashed("HYPER") + "#00000"}


@pytest.mark.parametrize("target, at, said", [
    (SHIP0, (4, 0), "installed there already"),       # the ship has a Hyperdrive
    (ALIEN, (0, 0), "does not take"),                 # a living ship takes none
    (SUIT_TECH, (2, 0), "does not take"),             # an exosuit's: not ship technology
    (SHIP1, (9, 0), "is not open"),
])
def test_it_is_refused_where_paste_refuses_and_nothing_moves(data, target, at, said):
    root = _with_packages(data)
    with pytest.raises(EditError, match=said) as err:
        itemclip.move_across(root, _ref(root, HOLD1, 0), target, *at, data)
    assert "Nothing was moved." in str(err.value)


def test_an_installed_technology_dropped_on_a_general_slot_is_packed_and_leaves(data):
    root = world()
    after = _after(root, itemclip.move_across(root, _ref(root, SHIP0, 0), HOLD, 2, 1, data))
    s = _node(after, HOLD, 2, 1)[0]
    assert (s.item, s.kind, s.amount, s.max_amount) == (
        _hashed("HYPER") + "#00000", "Product", 1, 1)
    assert (0, 0) not in _items(after, SHIP0)


def test_technology_the_game_does_not_pack_stays(data):
    root = world()
    with pytest.raises(EditError, match="pack"):
        itemclip.move_across(root, _ref(root, SUIT_TECH, 1), SUIT, 4, 0, data)   # Jetpack


def test_any_other_stack_moves_as_move_to_does(data):
    root = world()
    after = _after(root, itemclip.move_across(root, _ref(root, SUIT, 0), HOLD, 4, 1, data))
    assert _items(after, HOLD)[(4, 1)] == "OXYGEN" and not _items(after, SUIT)



# --- on the page --------------------------------------------------------------------------------

@pytest.fixture(params=[1])
def page_app(request, tmp_path, data, monkeypatch):
    """The window on a save whose ship ``request.param`` holds the two packages in its general
    inventory (Heron: no technology; Swift: a Hyperdrive installed)."""
    from nms_savecraft.gui import actions
    asked = []
    for name in ("showerror", "showinfo"):
        monkeypatch.setattr(actions.messagebox, name, lambda *a, **k: asked.append(a[1]))
    live = tmp_path / "st_76561198000000001"
    with monkeypatch.context() as m:                    # the save with readable names
        m.setattr(testing, "obfuscated", lambda root: root)
        plain = world()
    psd = plain["BaseContext"]["PlayerStateData"]
    packages = psd["Chest1Inventory"]["Slots"][:2]      # Hyperdrive, Hyperdrive module
    del psd["Chest1Inventory"]["Slots"][:2]
    psd["ShipOwnership"][request.param]["Inventory"]["Slots"] += packages
    testing.write_steam_save(live, 1, plain, name="Main", saved_at=1_790_000_000,
                             base_version=4233)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "gd"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False,
                       watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win, asked, request.param
        finally:
            close(win)


def _drag(app, ship, from_cell, to_cell, field="Inventory", to="Inventory_TechOnly"):
    """Press on a cell of the ship's inventory ``field``; let go on a cell of its inventory
    ``to``, drawn on the same page (technology above, general below)."""
    from nms_savecraft.gui import pages_inventory
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", "ship", ship, field, None, None))
    app.update()
    assert page.container.field == field
    other, top = page.other_blocks[0]
    assert other.field == to
    step = page.cell + pages_inventory.GAP
    view = page.canvas.canvasy(0)
    (fx, fy), (tx, ty) = from_cell, to_cell
    first = app.snapshot
    page._press(SimpleNamespace(x=fx * step + 3, y=int(fy * step - view) + 3, state=0))
    page._release(SimpleNamespace(x=tx * step + 3, y=int(top + ty * step - view) + 3, state=0))
    return page, first


def _shown(app, ship):
    invs = {(i.owner, i.index, i.field): i for i in app.pages["inventories"].inventories}
    return ({(s.x, s.y): s.item for s in invs[("ship", ship, f)].slots if s.item}
            for f in ("Inventory_TechOnly", "Inventory"))


def test_dragging_a_package_onto_the_technology_installs_it_in_one_change(page_app):
    app, asked, ship = page_app
    _page, first = _drag(app, ship, (0, 0), (3, 1))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert not asked
    assert len(app.held) == 1 and app.held.changes[0].what.startswith("install")
    tech, hold = _shown(app, ship)
    assert tech == {(3, 1): "HYPER"} and (0, 0) not in hold
    second = app.snapshot
    from nms_savecraft.gui import actions
    assert actions.undo_held(app) is not None           # one Undo: both back
    assert pump(app, lambda: app.snapshot is not second and not app._loading)
    tech, hold = _shown(app, ship)
    assert len(app.held) == 0 and tech == {} and (0, 0) in hold


def test_a_drop_on_a_stack_says_why_and_moves_nothing(page_app):
    app, asked, ship = page_app
    _page, first = _drag(app, ship, (0, 0), (0, 0))
    assert pump(app, lambda: len(app.held) == 1 and not app._loading)
    _drag(app, ship, (1, 0), (0, 0))                   # the module onto the Hyperdrive
    app.update()
    assert len(app.held) == 1
    assert asked and "holds a stack" in asked[-1] and "Nothing was moved" in asked[-1]


@pytest.mark.parametrize("page_app", [0], indirect=True)
def test_a_package_of_a_technology_the_ship_has_is_refused_as_paste_refuses(page_app):
    app, asked, ship = page_app                         # Swift has a Hyperdrive
    _drag(app, ship, (0, 0), (4, 0))
    app.update()
    assert len(app.held) == 0
    assert asked and "installed there already" in asked[-1]


@pytest.mark.parametrize("page_app", [0], indirect=True)
def test_dragging_an_installed_technology_onto_the_general_inventory_packs_it(page_app):
    app, asked, ship = page_app                         # Swift's Pulse Engine
    _page, first = _drag(app, ship, (1, 0), (2, 1), field="Inventory_TechOnly", to="Inventory")
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert not asked and len(app.held) == 1 and app.held.changes[0].what.startswith("pack")
    tech, hold = _shown(app, ship)
    assert (1, 0) not in tech and hold[(2, 1)] == _hashed("PULSE") + "#00000"


# --- several at once -----------------------------------------------------------------------------

def test_several_technologies_are_packed_together_in_one_change(data):
    """Only one could be dragged at a time from a ship's technology to its general inventory."""
    root = world()
    refs = [_ref(root, SHIP0, 0), _ref(root, SHIP0, 1)]
    before = _items(root, HOLD)
    after = _after(root, itemclip.move_many_across(root, refs, HOLD, refs[0], 2, 1, data))
    hold = _items(after, HOLD)
    assert hold[(2, 1)] == _hashed("HYPER") + "#00000"          # in their arrangement
    assert hold[(3, 1)] == _hashed("PULSE") + "#00000"
    assert {k: v for k, v in hold.items() if k not in ((2, 1), (3, 1))} == before
    left = _items(after, SHIP0)
    assert (0, 0) not in left and (1, 0) not in left


def test_several_that_do_not_fit_as_they_stand_go_into_the_free_slots(data):
    root = world()
    refs = [_ref(root, SHIP0, 0), _ref(root, SHIP0, 1)]
    free = itemclip.empty_slots(ie.inventory(root, SUIT))[:2]
    after = _after(root, itemclip.move_many_across(root, refs, SUIT, refs[0], 0, 0, data))
    suit = _items(after, SUIT)                                  # dropped on the Oxygen
    assert suit.pop((0, 0)) == "OXYGEN"
    assert [suit[at] for at in free] == [_hashed("HYPER") + "#00000", _hashed("PULSE") + "#00000"]


def test_several_packages_are_installed_together_and_one_installed_already_stays(data):
    root = _with_packages(data)
    refs = [_ref(root, HOLD1, 0), _ref(root, HOLD1, 1)]
    after = _after(root, itemclip.move_many_across(root, refs, SHIP1, refs[0], 0, 0, data))
    assert _items(after, SHIP1) == {(0, 0): "HYPER", (1, 0): "UP_HYP#00456"}
    assert (0, 0) not in _items(after, HOLD1) and (1, 0) not in _items(after, HOLD1)
    # Swift has a Hyperdrive: it stays, said; the module goes (GGF 2026-12-23)
    assert [why for _n, why in itemclip.staying(root, refs, SHIP0, data)] == [
        "It is installed there already."]
    after = _after(root, itemclip.move_many_across(root, refs, SHIP0, refs[0], 3, 0, data))
    assert "UP_HYP#00456" in _items(after, SHIP0).values() and (0, 0) in _items(after, HOLD1)


def test_a_stack_that_is_no_technology_among_them_stops_all(data):
    root = world()
    root = _after(root, ie.move_to(root, _ref(root, CHEST, 0), SUIT, 1, 0, data))
    refs = [_ref(root, SUIT, 1), _ref(root, SUIT, 0)]           # a package, and Oxygen
    with pytest.raises(EditError, match="is no technology.*Nothing was moved"):
        itemclip.move_many_across(root, refs, SHIP1, refs[0], 1, 0, data)


@pytest.mark.parametrize("page_app", [0], indirect=True)
def test_dragging_several_picked_onto_the_general_inventory_moves_them_all(page_app):
    from nms_savecraft.gui import actions, pages_inventory
    app, asked, ship = page_app
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", "ship", ship, "Inventory_TechOnly", None, None))
    app.update()
    tech, hold = _shown(app, ship)
    picked = [at for at in sorted(tech) if at[1] == 0][:2]
    page.picks, page._picks_where = set(picked), page._picks_key()
    page._picked = picked[0]
    other, top = page.other_blocks[0]
    step, view, first = page.cell + pages_inventory.GAP, page.canvas.canvasy(0), app.snapshot
    fx, fy = picked[0]
    page._press(SimpleNamespace(x=fx * step + 3, y=int(fy * step - view) + 3, state=0))
    page._release(SimpleNamespace(x=2 * step + 3, y=int(top + step - view) + 3, state=0))
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert not asked and len(app.held) == 1                 # one change
    tech2, hold2 = _shown(app, ship)
    assert len(tech2) == len(tech) - 2 and len(hold2) == len(hold) + 2
    second = app.snapshot
    assert actions.undo_held(app) is not None               # one Undo: all back
    assert pump(app, lambda: app.snapshot is not second and not app._loading)
    assert list(_shown(app, ship))[0] == tech


# --- what the game does not pack is left out -----------------------------------------------------

def test_a_paste_packs_what_it_can_and_leaves_out_the_rest(data):
    """One technology the game does not pack stopped the whole paste."""
    root = world()
    clip = itemclip.copy_stacks(root, SUIT_TECH, {(0, 0), (1, 0)}, data)    # Shield, Jetpack
    inv = ie.inventory(root, HOLD)
    kept, left = itemclip.packable(inv, clip, data)
    assert [s.item for s in kept.stacks] == ["SHIELD"]
    assert [name for name, _why in left] == ["Jetpack"] and "pack" in left[0][1]
    assert itemclip.preview(inv, (0, 0), clip, data) == [(0, 0, "")]
    for empty in (False, True):
        after = _after(root, itemclip.paste(root, HOLD, (0, 0), clip, data, same_save=True,
                                            empty_only=empty))
        assert _items(after, HOLD) == {(0, 0): _hashed("SHIELD") + "#00000"}
    assert itemclip.left_words(left).startswith("Left out: Jetpack (The game does not pack")


def test_a_paste_of_only_what_the_game_does_not_pack_still_says_why(data):
    root = world()
    clip = itemclip.copy_stacks(root, SUIT_TECH, {(1, 0)}, data)
    with pytest.raises(EditError, match="does not pack"):
        itemclip.paste(root, HOLD, (0, 0), clip, data, same_save=True)


def test_into_technology_slots_nothing_is_left_out(data):
    root = world()
    clip = itemclip.copy_stacks(root, SUIT_TECH, {(0, 0), (1, 0)}, data)
    assert itemclip.packable(ie.inventory(root, SUIT_TECH), clip, data) == (clip, ())


def test_a_drag_of_several_leaves_what_the_game_does_not_pack(data):
    root = world()
    refs = [_ref(root, SHIP0, 1), _ref(root, SHIP0, 3)]     # the second: added by the game
    assert [name for name, _why in itemclip.staying(root, refs, HOLD, data)] == ["Pulse Engine"]
    edit = itemclip.move_many_across(root, refs, HOLD, refs[1], 3, 0, data)
    after = _after(root, edit)
    assert _items(after, HOLD) == {(1, 0): _hashed("PULSE") + "#00000"}
    assert (3, 0) in _items(after, SHIP0) and (1, 0) not in _items(after, SHIP0)
    assert "1 technology from" in edit.what


# --- several picked, gone back to ----------------------------------------------------------------

@pytest.mark.parametrize("page_app", [0], indirect=True)
def test_several_picked_are_still_picked_when_gone_back_to(page_app):
    """Ctrl+click lets one of them go there; a click on one not picked replaces them."""
    from nms_savecraft.gui import pages_inventory

    from .test_inventory_paste import CTRL
    app, _asked, ship = page_app
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", "ship", ship, "Inventory_TechOnly", None, None))
    app.deiconify()                                         # a view that scrolls as on screen
    app.geometry("1300x900")
    app.update()

    def click(field, x, y, state=0):
        step = page.cell + pages_inventory.GAP
        top = 0 if page.container.field == field else next(
            t for i, t in page.other_blocks if i.field == field)
        e = SimpleNamespace(x=x * step + 3 - int(page.canvas.canvasx(0)),
                            y=int(top + y * step - page.canvas.canvasy(0)) + 3, state=state)
        page._press(e)
        page._release(e)
        app.update()

    click("Inventory_TechOnly", 0, 0)
    click("Inventory_TechOnly", 1, 0, CTRL)
    click("Inventory_TechOnly", 2, 0, CTRL)
    click("Inventory", 4, 1)                                # away: they stay marked
    assert page.container.field == "Inventory" and page.picked_cells() == {(4, 1)}
    assert len(page.canvas.find_withtag("kept")) == 3
    click("Inventory_TechOnly", 1, 0, CTRL)                 # back: one let go
    assert page.picked_cells() == {(0, 0), (2, 0)}
    click("Inventory", 4, 1)
    click("Inventory_TechOnly", 0, 0)                       # a click on one picked: no change
    assert page.picked_cells() == {(0, 0), (2, 0)}
    click("Inventory", 4, 1)
    click("Inventory_TechOnly", 3, 0)                       # on one not picked: it alone
    assert page.picked_cells() == {(3, 0)}
    click("Inventory", 4, 1)
    assert not page.canvas.find_withtag("kept")


def test_a_paste_installs_what_it_can_and_leaves_out_what_is_installed_there_already(data):
    """One technology the target has already stopped the whole paste of several."""
    root = _with_packages(data, HOLD)                  # Hyperdrive and a module, packed
    clip = itemclip.copy_stacks(root, HOLD, {(0, 0), (1, 0)}, data)
    dst = ie.inventory(root, SHIP0)                    # Swift has a Hyperdrive installed
    kept, left = itemclip.packable(dst, clip, data, ie.owner_pair(
        dst, api.inventories_of(root)), "Fighter")
    assert len(kept.stacks) == 1 and kept.stacks[0].item.endswith("#00456")    # the module
    assert [why for _n, why in left] == ["It is installed there already."]
    # at (3, 1): the Hyperdrive's place stays empty, the module beside it at (4, 1)
    after = _after(root, itemclip.paste(root, SHIP0, (3, 1), clip, data, same_save=True))
    assert _items(after, SHIP0)[(4, 1)] == "UP_HYP#00456" and (3, 1) not in _items(after, SHIP0)


def test_two_of_one_technology_the_second_is_left_out(data):
    root = world()
    root = _after(root, ie.move_to(root, _ref(root, CHEST, 0), HOLD1, 0, 0, data))
    root = _after(root, ie.duplicate(root, _ref(root, HOLD1, 0), 1, 0, data))
    clip = itemclip.copy_stacks(root, HOLD1, {(0, 0), (1, 0)}, data)
    dst = ie.inventory(root, SHIP1)                    # Heron: no technology
    kept, left = itemclip.packable(dst, clip, data, ie.owner_pair(
        dst, api.inventories_of(root)), "Fighter")
    assert len(kept.stacks) == 1 and len(left) == 1 and "installed there" in left[0][1]


def test_a_copy_of_several_leaves_out_a_damaged_slot_and_says_so(data):
    """A damaged slot among the stacks picked refused the whole copy."""
    from .test_tech_copy import slot
    with pytest.MonkeyPatch.context() as m:             # the save with readable names
        m.setattr(testing, "obfuscated", lambda root: root)
        plain = world()
    techs = plain["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Inventory_TechOnly"]
    techs["Slots"].append(slot(DAMAGED, 4))
    root = testing.obfuscated(plain)
    skipped = []
    clip = itemclip.copy_stacks(root, SHIP0, {(0, 0), (4, 0)}, data, skipped)
    assert [s.item for s in clip.stacks] == ["HYPER"]
    assert [why for _n, why in skipped] == ["a damaged slot is the slot's damage, not a technology"]
    with pytest.raises(EditError, match="damaged slot"):
        itemclip.copy_stacks(root, SHIP0, {(4, 0)}, data)
