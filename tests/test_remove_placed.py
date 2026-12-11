"""Remove a save beacon, a save point or a Geobay placed outside a base (need 52: Discord, "ability
to remove save beacons that I've lost track of"; nothing else in the save points at one,
Remove deletes its entry and nothing else; a Geobay asks first, "the exocraft stays, the
console goes"). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import placed
from nms_savecraft.edits import EditError
from nms_savecraft.gui import itemactions

from .test_gui import editable, pump, save, world  # noqa: F401 - the fixtures


def _obj(oid, address, stamp):
    return {"ObjectID": oid, "GalacticAddress": address, "Timestamp": stamp,
            "Position": [1.0, 2.0, 3.0], "Up": [0.0, 1.0, 0.0], "At": [1.0, 0.0, 0.0],
            "UserData": 0, "RegionSeed": [True, "0x1"]}


OBJECTS = [_obj("^BUILDBEACON", "0x0000C600FD904035", 1_700_000_000),
           _obj("^BUILDSAVE", "0x0000C600FD904035", 1_700_000_100),
           _obj("^GARAGE_B", "0x0001DD00FD904034", 1_700_000_200)]


def _root():
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["BaseBuildingObjects"] = [dict(o) for o in OBJECTS]
    return root


def _asset(root, oid):
    from nms_savecraft import saveindex
    rows = saveindex.beacon_rows(root)
    context, found, address, stamp, where = next(r for r in rows if r[1] == oid)
    kind = "geobay" if oid == "^GARAGE_B" else "beacon"
    return api.Asset(context=context, kind=kind, index=where[-1], where=tuple(where),
                     key=f"{kind}:{context}:{address}:{stamp}:{oid}", name="", model=oid,
                     cls=None, current=None, galaxy=0, address=address,
                     facts={"placed": stamp})


def test_a_save_beacon_is_removed_and_nothing_else():
    root = testing.obfuscated(_root())
    beacon = _asset(root, "^BUILDBEACON")
    edit = placed.remove(root, beacon)
    assert edit.changes == (api.Remove(beacon.where),)
    assert "save beacon" in edit.what and not edit.ask


def test_a_save_point_is_removed_without_a_question():
    root = testing.obfuscated(_root())
    edit = placed.remove(root, _asset(root, "^BUILDSAVE"))
    assert "save point" in edit.what and not edit.ask


def test_a_geobay_asks_first():
    root = testing.obfuscated(_root())
    edit = placed.remove(root, _asset(root, "^GARAGE_B"))
    assert edit.ask and "exocraft" in edit.ask


def test_one_that_changed_since_it_was_shown_is_refused():
    root = testing.obfuscated(_root())
    beacon = _asset(root, "^BUILDBEACON")
    moved = api.Asset(**{**beacon.__dict__, "where": beacon.where[:-1] + (1,)}) \
        if hasattr(beacon, "__dict__") else None
    if moved is None:
        import dataclasses
        moved = dataclasses.replace(beacon, where=beacon.where[:-1] + (1,))
    with pytest.raises(EditError, match="changed"):
        placed.remove(root, moved)


def test_only_what_is_placed_outside_a_base_is_removed_here():
    import dataclasses
    root = testing.obfuscated(_root())
    ship = dataclasses.replace(_asset(root, "^BUILDBEACON"), kind="ship")
    with pytest.raises(EditError):
        placed.remove(root, ship)


# --- the menu and the held change ---------------------------------------------------------

@pytest.fixture
def window(world, tmp_path, monkeypatch):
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
    """The Assets page's row of the object ``oid`` (assets.beacon_copies)."""
    from nms_savecraft.assets import beacon_copies
    return next(c for c in beacon_copies(win.snapshot.live) if c.asset.model == oid)


def test_assets_offers_remove_on_a_beacon_and_holds_it(window):
    win, asked = window
    beacon = _row(win, "^BUILDBEACON")
    actions = [a for g in itemactions.of_asset(win, beacon, here="assets") for a in g]
    remove = next(a for a in actions if a.text == itemactions.REMOVE_PLACED)
    assert remove.command is not None and not remove.why and remove.changes
    before = win.snapshot
    remove.command()
    assert pump(win, lambda: win.snapshot is not before and not win._loading)
    assert len(win.held.changes) == 1 and "save beacon" in win.held.changes[0].what
    assert asked and "Remove" in asked[0]               # asked first, as any removal


def test_a_geobay_s_remove_says_its_exocraft_stays(window):
    win, asked = window
    bay = _row(win, "^GARAGE_B")
    remove = next(a for g in itemactions.of_asset(win, bay, here="assets") for a in g
                  if a.text == itemactions.REMOVE_PLACED)
    before = win.snapshot
    remove.command()
    assert pump(win, lambda: win.snapshot is not before and not win._loading)
    assert any("exocraft" in q for q in asked)


def test_a_removal_written_leaves_the_other_objects_as_they_were(tmp_path):
    from .test_inventory_edits import root_of, write
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root(), name="First")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        root = root_of(live)
        beacon = _asset(root, "^BUILDBEACON")
        write((live, vault, None), lambda r: placed.remove(r, beacon))
        after = api.items(api.get(api.get(root_of(live), "BaseContext"), "PlayerStateData"),
                          "BaseBuildingObjects")
    assert [api.get(o, "ObjectID") for o in after] == ["^BUILDSAVE", "^GARAGE_B"]


# --- on the Assets page a save beacon used to offer no Remove... ----------------------------

def _texts(groups):
    return [a.text for g in groups for a in g]


def test_the_assets_page_offers_remove_on_its_card_and_menu(window):
    """The page's own actions (its card's buttons and its row's menu) for a save beacon and a
    Geobay: Go there and Remove...; they had Go there alone, so Remove... was never shown."""
    win, _asked = window
    page = win.show("assets")
    win.update()
    for oid in ("^BUILDBEACON", "^GARAGE_B"):
        texts = _texts(page.actions_of(_row(win, oid)))
        assert itemactions.REMOVE_PLACED in texts, (oid, texts)
        assert any(t.startswith("Go there") for t in texts), (oid, texts)
    page.show_copy(_row(win, "^BUILDBEACON"))
    win.update()
    buttons, todo = [], [page.detail]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        if w.winfo_class() == "TButton":
            buttons.append(str(w.cget("text")))
    assert itemactions.REMOVE_PLACED in buttons, buttons
