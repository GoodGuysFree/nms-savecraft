"""The Assets page marks an exocraft the save cannot summon as the Inventories page does
("Geobay gone", never built). What a save's exocraft are is read with the save's facts, kept in the
cache with them. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import testing

from nms_savecraft import exocraft, saveindex

from .test_gui import save


def _with_exocraft(name, *, located=(), bays=()):
    root = save(name)
    psd = root["BaseContext"]["PlayerStateData"]
    grid = {"Slots": [], "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1,
            "SpecialSlots": [], "StackSizeGroup": {"InventoryStackSizeGroup": "Vehicle"}}
    psd["VehicleOwnership"] = [
        {"Name": "", "Location": "0x3227000093BE63" if i in located else 0,
         "Inventory": dict(grid), "Inventory_TechOnly": dict(grid)} for i in range(7)]
    psd["PersistentPlayerBases"] = [{"BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
                                     "Objects": [{"ObjectID": o} for o in bays]}]
    return root


def test_a_save_s_facts_say_what_each_exocraft_is():
    root = testing.obfuscated(_with_exocraft("Main", located=(0, 2), bays=("^GARAGE_M",)))
    vehicles = saveindex.root_facts(root).vehicles
    assert vehicles["base|0"] == exocraft.SUMMON
    assert vehicles["base|2"] == exocraft.GONE
    assert vehicles["base|1"] == exocraft.NEVER
    assert "base|4" not in vehicles             # the cut Hovercraft: never listed


def test_the_cache_keeps_them_and_a_file_without_them_is_read_again(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_exocraft("Main", located=(2,)), name="Main")
    cache = tmp_path / "cache"
    first = saveindex.read_live([live], cache_dir=cache)
    assert first.saves[0].facts.vehicles["base|2"] == exocraft.GONE
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held.pop("vehicles")                    # as an older Savecraft wrote it
    cached.write_text(json.dumps(held), encoding="utf-8")
    again = saveindex.read_live([live], cache_dir=cache)
    assert again.saves[0].facts.vehicles["base|2"] == exocraft.GONE


@pytest.fixture
def exo_app(tmp_path):
    tk = pytest.importorskip("tkinter")
    import time

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import config

    from .test_gamedata import build_root
    from .test_gui import close, open_app
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_exocraft("Main", located=(0, 2), bays=("^GARAGE_M",)),
                             name="Main", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        yield window
        close(window)


def test_the_assets_page_marks_an_exocraft_whose_geobay_is_gone(exo_app):
    from nms_savecraft.gui import pages_assets
    page = exo_app.show("assets")
    page.hide_exo.set(False)                    # every exocraft (the hide box unticked)
    page.fold()
    exo_app.update()
    rows = {page.rows[i].asset.index: i for i in page.tree.get_children()
            if page.rows.get(i) is not None and page.rows[i].asset.kind == "exocraft"}
    assert set(rows) == {0, 2}                  # one never built is no asset of the save
    gone = page.tree.item(rows[2])
    assert gone["values"][0].endswith("(built before, Geobay gone)")
    assert pages_assets.UNBUILT in gone["tags"]
    summon = page.tree.item(rows[0])
    assert "Geobay" not in str(summon["values"][0])
    assert pages_assets.UNBUILT not in summon["tags"]


def test_the_inventories_page_offers_every_exocraft_not_in_use_and_says_why_one_is_refused(
        exo_app, monkeypatch):
    """A click explains the refusal. Exocraft 0 can be
    summoned, 1 was never built, 2 lost its Geobay; none is in use in this save."""
    from nms_savecraft.gui import actions
    app = exo_app
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    for index, why in ((1, "never built"), (2, "Geobay gone")):
        page.restore((place, "base", "exocraft", index, "Inventory", None, None))
        app.update()
        assert page.owner_btn.winfo_manager() == "pack" and page.owner_btn.instate(["!disabled"])
        page.owner_btn.invoke()
        app.update()
        assert why in said[-1] and not app.held
    from .test_gui import pump
    # a refusal reads the saves again (what was shown may be old): a click meanwhile is
    # turned away ("Reading the saves again"), so wait for the read as a user would
    assert pump(app, lambda: not app._loading and not app.stale)
    page.restore((place, "base", "exocraft", 0, "Inventory", None, None))
    app.update()
    first = app.snapshot
    page.owner_btn.invoke()
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert [c.what for c in app.held.changes] == ["make exocraft #1 the current exocraft"]
    page.restore((place, "base", "exocraft", 0, "Inventory", None, None))
    app.update()
    # in use now: greyed, never hidden
    assert page.owner_btn.winfo_manager() == "pack" and page.owner_btn.instate(["disabled"])


def _exo_rows(page):
    return {page.rows[i].asset.index for i in page.tree.get_children()
            if page.rows.get(i) is not None and page.rows[i].asset.kind == "exocraft"}


def test_exocraft_that_cannot_be_made_current_are_hidden_while_the_box_is_ticked(exo_app,
                                                                                monkeypatch):
    """A tick box, ticked at first, remembered, hides the exocraft the save cannot make its
    current one. Geobay gone is hidden; the
    kind's count follows."""
    from nms_savecraft import config
    page = exo_app.show("assets")
    exo_app.update()
    assert page.hide_exo.get() is True
    assert _exo_rows(page) == {0}
    assert page.kinds.item("exocraft", "values")[1] == "1"
    page.hide_exo.set(False)
    page.fold()
    assert _exo_rows(page) == {0, 2}
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    exo_app._remember = True
    exo_app._keep_place()
    assert kept[-1].exo_all == "1"
