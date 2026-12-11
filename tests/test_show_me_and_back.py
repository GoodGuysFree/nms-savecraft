"""Show me, Back and Forward, Remove... a placed object and Sort: each fault proven by a test
that failed before its fix; the clean checks kept too. Made-up saves only."""
from __future__ import annotations

from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import clipboard, placed, writer
from nms_savecraft.gui import itemactions

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture


def _pick_save(page, slot):
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page.save_box.event_generate("<<ComboboxSelected>>")
    page.update()


# --- Show me -----------------------------------------------------------------------------

def test_show_me_to_inventories_then_back_returns_to_the_page_left(editable):
    """Show me on Assets for stacks copied on Inventories, then Back: the page left (Assets)."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    stacks = sorted((s.x, s.y) for s in page.container.slots if s.item)[:1]
    _click(page, *stacks[0])
    assert page.copy_picked() is not None
    place = page._place()
    app.open_inventory(place, "base", "ship", 0)        # another inventory shown since
    app.show("assets")
    app.show_clip_origin()
    assert app.current == "inventories"
    app.go_back()
    assert app.current == "assets", (app.current, app.where_now())


def test_show_me_of_an_asset_is_the_asset_copied(window, monkeypatch):
    """A ship copied from its card; the ships swapped slots since: Show me never shows the
    other ship (the origin keeps the key, and nothing compares it)."""
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: None)
    ship = next(c for c in window.snapshot.index.copies if c.place.slot == 1
                and c.asset.kind == "ship" and c.asset.index == 0 and c.load != "other")
    with testing.game_closed():
        assert itemactions.copy_to_clipboard(window, ship) is not None
    page = _page(window)
    before = window.snapshot
    with testing.game_closed():
        page.move(0, 3)                         # Golden Vector and the slot-4 fighter swap
    assert window.held
    assert pump(window, lambda: window.snapshot is not before and not window._loading
                and not window.stale)
    assets = window.show("assets")
    shown = []
    real = assets.show_copy
    assets.show_copy = lambda c: (shown.append(c), real(c))
    window.show("saves")
    window.show_clip_origin()
    assert not shown or shown[-1].asset.key == ship.asset.key, (
        ship.asset.name, shown[-1].asset.name, shown[-1].asset.key, ship.asset.key)


def test_show_me_on_ship_slots_chooses_the_ship_copied(window, monkeypatch):
    """A ship copied on Ship slots; it swapped slots since: Show me never chooses the other
    ship (the origin keeps only the slot number)."""
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: None)
    page = _page(window)
    page.select(0)                              # Golden Vector
    key = page._card_of(0).asset.key
    assert page.copy_selected() is not None
    with testing.game_closed():
        page.move(0, 3)
    assert window.held
    page.read()
    window.show("assets")
    window.show_clip_origin()
    page = window.pages["shipslots"]
    card = page._card_of(page.selected)
    assert card is None or card.asset is None or card.asset.key == key, (
        page.selected, card.asset.name, card.asset.key, key)


def test_show_me_to_nothing_leaves_back_and_the_picked_save_alone(window):
    """Show me whose asset is gone: it says so, and leaves no step and no other save picked."""
    _page(window, slot=2)                       # Other picked
    picked = window.picked_save()
    hatch = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.clipboard.copy(clipboard.Clip("ship", b"", "x", "y",
                                         origin=("asset", hatch, "base", "ship", 11, "ship:x")))
    window.show("saves")
    steps = len(window.backward)
    window.show_clip_origin()
    assert "not in that save" in window.status_text.get()
    assert window.picked_save().slot == picked.slot, "another save picked by a Show me to nothing"
    assert len(window.backward) == steps, "a Back step to where the window already is"


# --- Back and Forward --------------------------------------------------------------------

def test_back_on_ship_slots_picks_its_save_again(window):
    """Back to the save Ship slots showed picks it again, as Inventories' and History's
    restore do (one save followed by every page)."""
    page = _page(window)                        # Hatchery Run
    first = page.chosen()
    _pick_save(page, 2)                         # Other: a step
    window.go_back()
    assert page.chosen() == first
    assert window.picked_save() == first


def test_back_on_ship_slots_stays_after_a_visit_elsewhere(window):
    page = _page(window)
    first = page.chosen()
    _pick_save(page, 2)
    window.go_back()
    assert page.chosen() == first
    window.show("assets")
    window.show("shipslots")
    assert page.chosen() == first               # on_show's follow_save flips it to Other


def test_picking_the_same_save_again_keeps_forward(window):
    page = _page(window)
    _pick_save(page, 2)
    window.go_back()
    assert window.ahead
    _pick_save(page, 1)                         # the save shown, picked again: no step
    assert window.ahead


# --- Remove... a placed object -----------------------------------------------------------

def _obj(oid, address, stamp):
    return {"ObjectID": oid, "GalacticAddress": address, "Timestamp": stamp,
            "Position": [1.0, 2.0, 3.0], "Up": [0.0, 1.0, 0.0], "At": [1.0, 0.0, 0.0],
            "UserData": 0, "RegionSeed": [True, "0x1"]}


OBJECTS = [_obj("^BUILDBEACON", "0x0000C600FD904035", 1_700_000_000),
           _obj("^BUILDSAVE", "0x0000C600FD904035", 1_700_000_100),
           _obj("^GARAGE_B", "0x0001DD00FD904034", 1_700_000_200)]


def _root():
    from .test_gui import save
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["BaseBuildingObjects"] = [dict(o) for o in OBJECTS]
    return root


@pytest.fixture
def placed_window(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions

    from .test_gui import close, open_app
    live, settings, cache = world
    testing.write_steam_save(live, 1, _root(), name="First", saved_at=1_790_000_500)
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


def _row(win, oid):
    from nms_savecraft.assets import beacon_copies
    return next(c for c in beacon_copies(win.snapshot.live) if c.asset.model == oid)


def _remove(win, row):
    act = next(a for g in itemactions.of_asset(win, row, here="assets") for a in g
               if a.text == itemactions.REMOVE_PLACED)
    before = win.snapshot
    act.command()
    assert pump(win, lambda: win.snapshot is not before and not win._loading and not win.stale)


def _ids(win, place):
    root = writer.root_now(win.held, place)
    return [api.get(o, "ObjectID") for o in api.items(
        api.get(api.get(root, "BaseContext"), "PlayerStateData"), "BaseBuildingObjects")]


def test_clean_two_removals_held_in_a_row_and_undone(placed_window):
    """CLEAN: the second removal is built from the list as held (its index shifted), the
    right entry goes, and Undo brings them back in order."""
    win, _asked = placed_window
    first = _row(win, "^BUILDBEACON")
    stale_point = _row(win, "^BUILDSAVE")
    _remove(win, first)
    # the row of the save point read before the first removal: refused, never the Geobay
    with pytest.raises(Exception, match="changed"):
        placed.remove(writer.root_now(win.held, first.place), stale_point.asset)
    point = _row(win, "^BUILDSAVE")
    assert point.asset.where[-1] == 0
    _remove(win, point)
    assert len(win.held.changes) == 2
    assert _ids(win, first.place) == ["^GARAGE_B"]
    win.held.undo()
    assert _ids(win, first.place) == ["^BUILDSAVE", "^GARAGE_B"]
    win.held.undo()
    assert _ids(win, first.place) == ["^BUILDBEACON", "^BUILDSAVE", "^GARAGE_B"]


def test_clean_an_expedition_s_beacon_is_removed_there_only(tmp_path):
    """CLEAN: an expedition's save beacon: its entry goes, the main game's stay."""
    from nms_savecraft import saveindex

    from .test_inventory_edits import root_of, write
    root = _root()
    root["ExpeditionContext"] = {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0},
        "BaseBuildingObjects": [dict(OBJECTS[0]), _obj("^BUILDSAVE", "0x1", 1_700_000_900)]}}
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="First")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        now = root_of(live)
        rows = [r for r in saveindex.beacon_rows(now) if r[0] == "expedition"]
        context, oid, address, stamp, where = rows[0]
        asset = api.Asset(context=context, kind="beacon", index=where[-1], where=tuple(where),
                          key="k", name="", model=oid, cls=None, current=None, galaxy=0,
                          address=address, facts={"placed": stamp})
        write((live, vault, None), lambda r: placed.remove(r, asset))
        after = root_of(live)
    base = api.items(api.get(api.get(after, "BaseContext"), "PlayerStateData"),
                     "BaseBuildingObjects")
    exp = api.items(api.get(api.get(after, "ExpeditionContext"), "PlayerStateData"),
                    "BaseBuildingObjects")
    assert [api.get(o, "ObjectID") for o in base] == ["^BUILDBEACON", "^BUILDSAVE", "^GARAGE_B"]
    assert [api.get(o, "ObjectID") for o in exp] == ["^BUILDSAVE"]


def test_a_removed_beacon_is_struck_through_until_applied(placed_window):
    """What a held change takes out is shown struck through until applied
    (actions._with_gone): a removed beacon's row too."""
    win, _asked = placed_window
    _remove(win, _row(win, "^BUILDBEACON"))
    assert win.held.changes[-1].gone, "the beacon's row is not kept as gone"


# --- Sort --------------------------------------------------------------------------------

def test_sort_greys_the_ways_with_nothing_to_do(editable, monkeypatch):
    """Sort... asks how: a way with nothing to do (sorted already that way) is greyed with
    why, as actions.choose does elsewhere, not offered and then refused."""
    from nms_savecraft.gui import actions
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # by kind
    first = app.snapshot
    page.sort_btn.invoke()
    pump(app, lambda: (app.snapshot is not first or not app.held) and not app._loading
         and not app.stale)
    seen = []
    monkeypatch.setattr(actions, "choose",
                        lambda master, app_, question, names, why=None, **k: seen.append(why))
    page.draw()
    page.sort_btn.invoke()
    assert seen, "the dialog was not asked"
    why = seen[0]
    assert why is not None and why[0], why          # by kind: sorted already, said greyed
