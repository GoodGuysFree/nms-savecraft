"""The Terrain page on made-up saves: after Unlocks in the page list; the band, the four
meters and the changes Savecraft can free with their effects; Tick recommended and the live
effect line; Optimize holds ONE change for every row ticked, written by Apply All
Changes and undone like any other; other players' bases go only with their terrain, after a
question; the by-planet table; nothing can be held while the game runs."""
from __future__ import annotations

import time

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, terrainstore
from nms_savecraft.gui import actions
from nms_savecraft.gui import pages_terrain as pt

from .test_gamedata import build_root
from .test_gui import applied, close, open_app, pump, save
from .test_terrainstore import A, C, at, cached, edit, home, ted

PSD = ("BaseContext", "PlayerStateData")


def terrain_save(name):
    raw = save(name)
    d1 = edit(1, 1, 1)
    raw["BaseContext"]["PlayerStateData"].update({
        "PersistentPlayerBases": [home(parts=((0.0, 0.0, 0.0), (100.0, 0.0, 0.0))), cached()],
        "TerrainEditData": ted([
            (A, at(0), [edit(0, 0, 0, 7)], True),
            (A, at(3000), [edit(1, 0, 0, 0, 0)], True),                 # left by a delete
            (A, at(10, 10), [edit(0, 0, 0, 7)], True),
            (A, at(3000, 50), [d1, d1, edit(2, 2, 2)], False),          # far, a repeat
            (A, at(130), [edit(1, 1, 1)], False),                       # near the part
            (C, at(5, 5), [edit(1, 1, 1), edit(1, 1, 1)], False),       # the hub's
        ])})
    return raw


@pytest.fixture
def window(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, terrain_save("First"), name="First",
                             saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: asked.append(a[1]))
    with testing.game_closed():
        try:
            app = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                           history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        app.withdraw()
        deadline = time.time() + 30
        while app.snapshot is None and time.time() < deadline:
            app.update()
            time.sleep(0.02)
        try:
            yield app, asked, live
        finally:
            close(app)


def _store(live):
    root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
    return terrainstore.Planner(root)


def test_the_page_comes_after_unlocks(window):
    app, _asked, _live = window
    keys = [k for k, _label, _cls in app.page_defs]
    assert keys[keys.index("rewards") + 1] == "terrain"
    assert dict((k, label) for k, label, _c in app.page_defs)["terrain"] == "Terrain"


def test_the_platform_ticks_choose_which_saves_are_listed(window):
    """GGF 2026-12-25: the page had no Steam/Xbox/GOG choice, as the other pages have."""
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    assert page.saves
    page.filter.platforms["steam"].set(False)
    page.filter.changed()
    assert page.saves == [] and page.save_box.get() == ""
    page.filter.platforms["steam"].set(True)
    page.filter.changed()
    assert page.saves


def test_the_meters_and_the_changes_show_what_each_frees(window):
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    assert page.band.cget("text").startswith("Fine: there is room to build")
    assert page.meters["protected"]["number"].cget("text") == "3 / 128 limit"
    assert page.meters["edits"]["number"].cget("text") == "9 / 30,000"
    rows = {k: page.tree.item(k, "values") for k in page.tree.get_children()}
    assert list(rows) == list(terrainstore.ORDER)
    assert rows["repeats"][2] == f"Terrain edits 9{pt.ARROW}7"
    assert rows["orphans"][2] == f"Base areas 3{pt.ARROW}2"
    assert rows["far"][2] == "Terrain edits \N{MINUS SIGN}3"
    assert rows["near"][2] == "Base areas +1"
    assert "(recommended)" in rows["merge"][1] and "(recommended)" not in rows["far"][1]
    page.tree.selection_set("orphans")
    app.update()
    assert "1 such area is far from every base" in page.explain("orphans")   # its tooltip
    # other players' bases: the hub with its terrain; by planet: two planets
    (hub,) = page.bases.get_children()
    assert page.bases.item(hub, "values")[1:] == ("Hub", page._labels[C], "2", "1")
    assert page.others_head.cget("text") == "Other players' bases (1)"
    assert len(page.planets.get_children()) == 2


def test_tick_recommended_shows_the_effect_and_holds_one_change(window):
    app, asked, live = window
    page = app.show("terrain")
    app.update()
    assert page.hold_btn.instate(["disabled"])
    page.tick_recommended()
    assert page._ticks() == {"repeats", "orphans", "merge"}
    text = page.effect.cget("text")
    assert text.startswith("After the 3 ticked: Base areas 3") and "Terrain edits 9" in text
    page.toggle("far")
    assert page.tree.set("far", "tick") == pt.TICKED
    made = page.hold()
    assert made is not None and len(app.held) == 1               # ONE change for all four
    assert any("fill back in" in a for a in asked)               # far asked first
    assert not page._ticks()
    applied(app)
    after = _store(live)
    # the deleted base's dig stays (freed, not cleared: review 2 A2): 5 edits
    assert after.readout().edits == 5 and after.readout().protected == 1


def test_removing_a_base_asks_first_and_takes_its_terrain_with_it(window):
    app, asked, live = window
    page = app.show("terrain")
    app.update()
    assert page.remove_btn.instate(["disabled"])
    (hub,) = page.bases.get_children()
    page.toggle_base(int(hub))
    assert page.remove_btn.cget("text") == "Remove 1 ticked base with their terrain..."
    assert page.remove_bases() is not None
    assert "The next time you visit it while online" in asked[-1]
    applied(app)
    after = _store(live)
    assert after.others() == [] and after.readout().edits == 7


def test_while_the_game_runs_nothing_is_held(window):
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    page.tick_recommended()
    app._running = True
    page.on_read_only()
    assert page.hold_btn.instate(["disabled"]) and page.remove_btn.instate(["disabled"])
    app._running = False
    page.on_read_only()
    assert page.hold_btn.instate(["!disabled"])
    pump(app, lambda: True)


def test_the_tables_are_as_wide_as_what_they_show_and_optimize_sits_under_the_ticks(window):
    """GGF 2026-12-26: no table fills the page's width; the button under the ticks says
    Optimize; By planet's numbers are centred; no "select a change" box."""
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    assert page.hold_btn.cget("text") == "Optimize"
    assert not hasattr(page, "detail_text")
    for tree in (page.tree, page.bases, page.planets):
        assert tree.master.pack_info().get("fill") in ("none", None)
        assert all(not tree.column(c, "stretch") for c in tree["columns"])
    assert str(page.planets.column("edits", "anchor")) == "center"


def test_ticks_not_made_into_a_change_mark_the_page_and_closing_asks(window, monkeypatch):
    """GGF 2026-12-26: a page with ticks no change holds yet shows bold and coloured in the
    page list; closing asks first; after Optimize the line says where the change went."""
    app, asked, _live = window
    page = app.show("terrain")
    app.update()
    nav = app.nav_buttons["terrain"]
    assert str(nav.cget("font")) == str(app.f["nav"])
    page.tick_recommended()
    assert str(nav.cget("font")) == str(app.f["nav_pending"])
    assert "Optimize not clicked" in app.pending_pages["terrain"]
    said: list = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: said.append(text) or False)
    app._close()                                     # Keep working: the window stays
    assert said and "never made into changes" in said[0] and app.winfo_exists()
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    page.hold()
    assert "terrain" not in app.pending_pages
    assert str(nav.cget("font")) == str(app.f["nav"])
    assert page.effect.cget("text").startswith("Done: the change waits on the Changes page")


def test_each_table_is_as_wide_as_its_columns_from_the_first_show(window):
    """GGF 2026-12-26: the last column was cut off until a zoom; the buttons sit by Optimize."""
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    for tree in (page.tree, page.bases, page.planets):
        cols = sum(int(tree.column(c, "width")) for c in tree["columns"])
        assert tree.winfo_reqwidth() >= cols
    assert page.rec_btn.pack_info()["in"] == page.hold_btn.master
    assert page.untick_btn.pack_info()["in"] == page.hold_btn.master


def test_the_pending_line_names_the_save_and_the_note_goes_once_the_change_does(window,
                                                                               monkeypatch):
    """Review 3 G3/G4: the close question names the save the ticks are in; the "waits on the
    Changes page" note is gone after Apply (or undo) and on another save."""
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    page.tick_recommended()
    label = app.snapshot.picker_label_of(page.saves[page.save_box.current()]).strip()
    assert f"Terrain, {label}: " in app.pending_pages["terrain"]
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    page.hold()
    assert page._held_note
    page.on_held()                                  # applied or undone
    assert not page._held_note
    page.read()                                     # (the test's window is never mapped)
    assert page.effect.cget("text").startswith("Tick changes")
    page.on_zoom()                                  # refits without error


def test_by_planet_shows_each_planet_s_share_and_names_a_heavy_one(window):
    """GGF 2026-12-29 (an idea from a contributor's terrain tool): each planet's share of the save's
    terrain edits, and a line naming a planet with a quarter or more of them."""
    app, _asked, _live = window
    page = app.show("terrain")
    app.update()
    shares = [page.planets.item(i, "values")[6] for i in page.planets.get_children()]
    assert all(s.endswith("%") for s in shares)
    assert sum(int(s[:-1]) for s in shares) in (99, 100, 101)
    note = page.heavy_note.cget("text")
    assert "of the terrain edits listed here" in note   # 2 planets: one has a quarter or more


def test_heavy_planets_need_a_quarter_of_the_edits():
    from types import SimpleNamespace as P
    planets = [P(address=1, edits=30), P(address=2, edits=24), P(address=3, edits=46)]
    assert [p.address for p in pt.heavy_planets(planets, 100)] == [3, 1]
    assert pt.heavy_planets(planets, 0) == []


def test_one_planet_alone_is_not_named():
    from types import SimpleNamespace as P
    assert pt.heavy_planets([P(address=1, edits=30)], 30) == []
