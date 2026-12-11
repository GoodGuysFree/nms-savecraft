"""The strike-through used to jump to the wrong row after many moves in one go. Park or Move with
several selected holds one change per asset, each made from the saves as held after the one before,
while the window still shows the list as it was before the first: what a change takes out was
matched against that list by its place, so a later change struck through the row an earlier one had
moved into that place (a base that stays). Made-up saves only; no real Tk dialog."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from .test_corvettes import CORVETTE, MINE, SEED, THEIRS, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_gui import world  # noqa: F401 - the fixture


def _named(record, name):
    record["Name"] = name
    return record


def _source():
    """Two corvettes whose interiors stand in the bases' list in the other order than their
    ship slots, with a base between and after them: Home, Bravo's interior, Farm, Alpha's
    interior, Lab."""
    # an empty ship slot: a corvette parked in storage leaves the save's own empty one
    return save("Source", [ship("Swift"), ship("Alpha", CORVETTE, SEED),
                           ship("Bravo", CORVETTE, SEED + 1), empty_ship()],
                [_named(base("HomePlanetBase", THEIRS), "Home"),
                 base("PlayerShipBase", THEIRS, 2, parts=4),
                 _named(base("HomePlanetBase", THEIRS), "Farm"),
                 base("PlayerShipBase", THEIRS, 1, parts=5),
                 _named(base("HomePlanetBase", THEIRS), "Lab")])


def _store():
    return save("Store", [ship("Home", seed=0x70), empty_ship(), empty_ship()],
                [_named(base("HomePlanetBase", MINE), "Yard")])


def _base_rows(page, slot):
    """The source's base rows top to bottom: (name, struck through)."""
    from nms_savecraft.gui import pages_assets
    out = []
    for iid in page.tree.get_children():
        c = page.rows.get(iid) or (page.gone_rows.get(iid) or (None,))[0]
        if c is None or c.asset.kind != "base" or c.place.slot != slot:
            continue
        out.append((c.asset.name, pages_assets.GONE in page.tree.item(iid, "tags")))
    return out


@pytest.fixture
def parked_window(world, tmp_path, monkeypatch):  # noqa: F811 - the fixture
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    testing.write_steam_save(live, 1, _source(), name="Source", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _store(), name="Store", saved_at=1_790_000_002)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "")
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            yield window, told
        finally:
            close(window)


def test_f1_parking_two_corvettes_strikes_through_no_base_that_stays(parked_window):
    """Bravo (the later slot) is parked first and its interior, the second base record, goes:
    Farm and Alpha's interior move up one. Alpha's interior then goes from the third place,
    where the window still showed Farm: Farm was struck through, and stays."""
    from nms_savecraft.gui import actions
    window, told = parked_window
    first = window.snapshot
    chosen = [c for c in first.index.copies if c.asset.kind == "corvette" and c.place.slot == 1]
    assert sorted(c.asset.name for c in chosen) == ["Alpha", "Bravo"]
    assert actions.park_many(window, chosen) == 2, told
    assert pump(window, lambda: window.snapshot is not first and not window._loading)
    page = window.show("assets")
    page.kind = None
    page.refresh()
    window.update()
    assert _base_rows(page, 1) == [("Home", False), ("Farm", False), ("Lab", False)]


def _frigates_root(name, names):
    from .test_share_frigate import frigate
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0},
        "CurrentFreighter": {"Filename": "MODELS/FREIGHTER_PROC.SCENE.MBIN",
                             "Seed": [True, "0x9"]},
        "FleetFrigates": [frigate(n) for n in names], "FleetExpeditions": []}}}


def _frigate_rows(page, slot):
    from nms_savecraft.gui import pages_assets
    out = []
    for iid in page.tree.get_children():
        c = page.rows.get(iid) or (page.gone_rows.get(iid) or (None,))[0]
        if c is None or c.asset.kind != "frigate" or c.place.slot != slot:
            continue
        out.append((c.asset.name, pages_assets.GONE in page.tree.item(iid, "tags")))
    return out


@pytest.mark.parametrize("pick, shown", [
    (("Ash", "Birch"), [("Ash", True), ("Birch", True), ("Cedar", False), ("Dune", False)]),
    (("Ash", "Cedar"), [("Ash", True), ("Birch", False), ("Cedar", True), ("Dune", False)]),
    (("Birch", "Dune", "Ash"), [("Ash", True), ("Birch", True), ("Cedar", False),
                                ("Dune", True)]),
    # three side by side, the middle one first: in the order they stood
    (("Birch", "Ash", "Cedar"), [("Ash", True), ("Birch", True), ("Cedar", True),
                                 ("Dune", False)]),
])
def test_f1_any_order_of_changes_from_one_shown_list_strikes_through_its_own_rows(
        world, tmp_path, monkeypatch, pick, shown):  # noqa: F811 - the fixture
    """The same for any list and any order: frigates parked one after another (an earlier one
    first, as the selection gives them) from the list shown before the first."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
    testing.write_steam_save(live, 1, _frigates_root("First", ["Ash", "Birch", "Cedar", "Dune"]),
                             name="First", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _frigates_root("Store", []), name="Store",
                             saved_at=1_790_000_002)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "")
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            first = window.snapshot
            for name in pick:           # each from the list shown before the first
                copy = next(c for c in first.index.copies
                            if c.asset.kind == "frigate" and c.asset.name == name)
                assert actions._park(window, copy) is not None, told
            assert pump(window, lambda: window.snapshot is not first and not window._loading)
            page = window.show("assets")
            page.kind = None
            page.refresh()
            window.update()
            assert _frigate_rows(page, 1) == shown
        finally:
            close(window)


def test_r64_3_a_read_whose_state_was_taken_back_strikes_through_nothing():
    """The state of a save the window shows was taken back before the next read came (a
    change dropped because the game saved the save): its rows cannot be found where a new
    change takes something out, so none is struck through rather than a wrong one."""
    from types import SimpleNamespace

    from nms_save_vault.core import api

    from nms_savecraft import held
    from nms_savecraft.gui import actions
    where = ("BaseContext", "PlayerStateData", "TeleportEndpoints", 0)
    row = SimpleNamespace(place="P", load="", asset=SimpleNamespace(where=where))
    made = held.Made(held.Change("take it out", (("P", (api.Remove(where),)),)), {}, {}, {})
    store = held.Held()
    app = SimpleNamespace(held=store, snapshot=SimpleNamespace(
        index=SimpleNamespace(copies=[row]), live=None, held_stamp={"P": 0}))
    assert actions._with_gone(app, made).change.gone == (row,)     # nothing held since
    app.snapshot.held_stamp = {"P": 7}                             # a state taken back
    assert actions._with_gone(app, made).change.gone == ()
