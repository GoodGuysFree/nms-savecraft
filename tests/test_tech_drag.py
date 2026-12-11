"""A technology dragged between an owner's inventories on its page: an archived package dropped
on an empty technology slot is unpacked and installed there and leaves the general inventory,
an installed technology dropped on an empty general slot goes as its package, both as Paste
does it (and refused where Paste refuses), but moved, in one change: one Undo puts both back.
Made-up saves and game data."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, itemclip
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_gui import close, open_app, pump
from .test_tech_copy import (ALIEN, CHEST, HOLD, PSD, SHIP0, SHIP1, SUIT, SUIT_TECH, _after,
                             _hashed, _node, data, data_root, world)  # noqa: F401 - data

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
