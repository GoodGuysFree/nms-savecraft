"""Digs your bases keep away from their buildings (terrainstore.Planner.digs, the Terrain
page's list) and Go there to one (goto.to_dig): the Terrain Manipulator's edits of base areas
more than 20 u from every base part, grouped into digs (edits less than 10 u apart, across
buffers too), each with its base, its distance and direction along the ground and its latitude
and longitude; ground a deleted base left is its own row. Go there puts the player on foot at
the dig's middle at its base's height (tried in the game: about 2 u from it); a deleted base's ground is
the latitude and longitude trip. Made-up saves only."""
from __future__ import annotations

import math
import time

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, goto, terrainstore as ts
from nms_savecraft.gui import actions
from nms_savecraft.gui import pages_terrain as pt

from . import test_goto as tg
from .test_gamedata import build_root
from .test_gui import close, open_app, save as gui_save
from .test_terrainstore import A, B, R, at, edit, home, save, ted

#: A base on the equator at longitude 0 (planet-local +Z), its up +Z, facing north (+Y).
EQUATOR = [0.0, 0.0, R]


def equator_home(parts=((0.0, 0.0, 0.0),)):
    base = home(pos=list(EQUATOR), parts=parts)
    base["Forward"] = [0.0, 1.0, 0.0]
    return base


def dig(x, y, z=R, n=1, kind=0, protected=True, ga=A):
    """A buffer anchored at (x, y, z) with ``n`` edits 0.05 u apart along x."""
    return (ga, [x, y, z], [edit(i, 0, 0, kind) for i in range(n)], protected)


def planner(buffers, bases=None):
    return ts.Planner(save(bases if bases is not None else [equator_home()], buffers))


def ground(a, b, r=R):
    """u along the ground between two planet-local points."""
    na, nb = math.sqrt(sum(c * c for c in a)), math.sqrt(sum(c * c for c in b))
    cos = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.acos(max(-1.0, min(1.0, cos))) * r


def test_a_dig_away_from_the_buildings_is_listed_with_its_base_distance_and_direction():
    digs = planner([dig(300, 0, n=3)]).digs()
    assert len(digs) == 1
    d = digs[0]
    assert (d.base, d.near, d.edits, d.address, d.buffers) == ("Home", "Home", 3, A, (0,))
    assert d.distance == pytest.approx(ground([300.05, 0, R], EQUATOR), abs=0.1)
    assert d.direction == "east" and d.bearing == pytest.approx(90.0, abs=0.01)
    lat, lon = d.latlong
    assert lat == pytest.approx(0.0, abs=1e-6) and lon == pytest.approx(
        math.degrees(math.atan2(300.05, R)), abs=1e-3)
    assert d.radius == pytest.approx(R)
    assert goto.dig_words(d) == f"a dig {d.distance:,.0f} u east of the base 'Home'"


def test_north_is_the_planet_s_north_pole():
    digs = {d.direction for d in planner([dig(0, 200), dig(0, -200), dig(-150, 150)]).digs()}
    assert digs == {"north", "south", "north-west"}


def test_by_the_buildings_a_base_part_s_own_edits_and_unkept_ones_are_not_listed():
    p = planner([dig(10, 0),                    # 10 u from the base computer
                 dig(0, 115),                   # 15 u from the part 100 u north
                 dig(400, 0, kind=7),           # a base part's own edit
                 dig(0, -400, protected=False)],  # not kept: the game may forget it anyway
                [equator_home(parts=((0.0, 0.0, 0.0), (0.0, 0.0, 100.0)))])   # local z: forward, north
    assert p.digs() == []


def test_edits_close_together_across_buffers_are_one_dig_and_farther_ones_two():
    digs = planner([dig(300, 0, n=2), dig(305, 0, n=2), dig(340, 0)]).digs()
    assert sorted((d.edits, d.buffers) for d in digs) == [(1, (2,)), (4, (0, 1))]
    assert [round(d.distance) for d in digs] == sorted((round(d.distance) for d in digs),
                                                        reverse=True)   # the farthest first


def test_ground_a_deleted_base_left_is_its_own_row_measured_from_the_nearest_base():
    d, = planner([dig(0, 0, -R)]).digs()          # the far side: no base within 1,050 u
    assert (d.base, d.base_at, d.radius, d.near) == ("", None, None, "Home")
    assert d.distance == pytest.approx(math.pi * R, abs=0.5)
    assert d.latlong[1] == pytest.approx(180.0, abs=1e-6) or d.latlong[1] == pytest.approx(
        -180.0, abs=1e-6)
    assert goto.dig_words(d).startswith("ground left by a deleted base, ")


def test_on_a_planet_with_no_base_of_yours_a_dig_has_no_distance():
    d, = planner([dig(0, 0, R, ga=B)]).digs()
    assert (d.base, d.near, d.distance, d.bearing, d.direction) == ("", "", None, None, "")
    assert goto.dig_words(d) == "ground left by a deleted base"


def test_the_bearing_of_the_way_from_one_place_to_another():
    assert ts.bearing([0, 0, 1], [1, 0, 0]) == pytest.approx(90.0)
    assert ts.bearing([0, 0, 1], [0, 1, 0]) == pytest.approx(0.0)
    assert ts.bearing([0, 0, 1], [0, -1, 0]) == pytest.approx(180.0)
    assert ts.bearing([0, 1, 0], [1, 0, 0]) is None             # at the pole
    assert ts.bearing([0, 0, 1], [0, 0, 1]) is None             # the same place


# --- Go there to a dig --------------------------------------------------------------------------

def _dig_on_there(direction, radius):
    n = math.sqrt(sum(c * c for c in direction))
    return ts.Dig(tg.packed(tg.THERE, 1), "Home", 0, 5, tuple(c / n for c in direction), radius,
                  240.0, 135.0, "Home", (3,))


def _applied(plain, edit_):
    root = tg.root_of(plain)
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    return api.parse_text(api.edit_text(text, edit_.changes))


def test_go_there_to_a_dig_puts_the_player_on_foot_at_its_middle_at_its_base_s_height():
    r = tg.radius(tg.THERE, 1) + 12.0
    d = _dig_on_there((0.3, 0.9, 0.1), r)
    plain = tg.save()
    edit_ = goto.to_dig(tg.root_of(plain), d, "base")
    assert edit_.what == "go to a dig 240 u south-east of the base 'Home'"
    root = _applied(plain, edit_)
    spawn = api.get(root, *tg.SPAWN)
    assert api.get(spawn, "LastKnownPlayerState") == "OnFoot"
    centre = tg.centres(tg.THERE)["PlanetPositions"][0]
    point = [centre[i] + d.middle[i] * r for i in range(3)]
    player = api.get(spawn, "PlayerPositionInSystem")
    assert tg.distance(player, point) == pytest.approx(1.0)            # 1 m above it
    up = [(player[i] - point[i]) for i in range(3)]
    assert up == pytest.approx(list(d.middle), abs=1e-6)
    assert 25 < tg.distance(api.get(spawn, "ShipPositionInSystem"), player) < 35


def test_go_there_to_a_deleted_base_s_ground_is_the_latitude_and_longitude_trip():
    d = ts.Dig(tg.packed(tg.THERE, 1), "", None, 5, (0.0, 1.0, 0.0), None, None, None, "", (3,))
    plain = tg.save()
    edit_ = goto.to_dig(tg.root_of(plain), d, "base")
    assert edit_.ask and "Fly down" in edit_.ask                       # asked first
    spawn = api.get(_applied(plain, edit_), *tg.SPAWN)
    assert api.get(spawn, "LastKnownPlayerState") == goto.IN_SHIP


def test_go_there_to_a_dig_on_a_planet_savecraft_cannot_read_is_refused():
    d = ts.Dig(0, "Home", 0, 1, (0.0, 1.0, 0.0), 1000.0, 1.0, 0.0, "Home", (0,))
    with pytest.raises(goto.EditError):
        goto.to_dig(tg.root_of(tg.save()), d, "base")


# --- the page -------------------------------------------------------------------------------------

def digs_save(name):
    raw = gui_save(name)
    raw["BaseContext"]["PlayerStateData"].update({
        "PersistentPlayerBases": [home(parts=((0.0, 0.0, 0.0), (100.0, 0.0, 0.0)))],
        "TerrainEditData": ted([
            (A, at(0), [edit(0, 0, 0, 7)], True),
            (A, at(300), [edit(0, 0, 0), edit(1, 0, 0)], True),     # a dig away from the base
            (A, at(3000), [edit(1, 0, 0, 0, 0)], True),            # left by a delete
        ])})
    return raw


@pytest.fixture
def window(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, digs_save("First"), name="First", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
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
            yield app, live
        finally:
            close(app)


def _page(app):
    page = app.show("terrain")
    deadline = time.time() + 20
    while page.planner is None and time.time() < deadline:
        app.update()
        time.sleep(0.02)
    app.update()
    return page


def test_the_page_lists_the_digs_and_go_there_holds_a_trip_to_the_one_selected(window,
                                                                              monkeypatch):
    app, _live = window
    page = _page(app)
    rows = [page.digs.item(i, "values") for i in page.digs.get_children()]
    assert [(r[0], r[5]) for r in rows] == [("Home", "2"), (pt.DELETED, "1")]
    assert rows[0][2].endswith(" u") and rows[0][4].count(",") == 1
    assert page.digs_head.cget("text") == f"{pt.DIGS_TITLE} (2)"
    assert page.go_btn.instate(["disabled"])                     # nothing selected yet
    menu = page._dig_menu(page.digs.get_children()[0])
    assert menu.entrycget(0, "label") == "Go there" and menu.entrycget(0, "state") == "normal"
    asked = []
    monkeypatch.setattr(actions, "go_to_dig",
                        lambda app_, place, d, part: asked.append((place, d, part)) or None)
    page.digs.selection_set(page.digs.get_children()[0])
    app.update()
    assert not page.go_btn.instate(["disabled"])
    page.go_btn.invoke()
    assert len(asked) == 1 and asked[0][1].base == "Home" and asked[0][2] == "base"
    # a whole restore freeing the base area was tried in the game (2026-12-26, G12)
    assert "freed (tested in the game)" in pt.DIGS_ABOUT


def test_while_the_game_runs_go_there_is_greyed_saying_why(window):
    app, _live = window
    page = _page(app)
    page.digs.selection_set(page.digs.get_children()[0])
    app._running = True
    try:
        page.on_read_only()
        assert page.go_btn.instate(["disabled"])
        menu = page._dig_menu(page.digs.get_children()[0])
        assert menu.entrycget(0, "state") == "disabled"
        assert pt.GAME_RUNS in menu.entrycget(0, "label")
    finally:
        app._running = False
        page.on_read_only()


def test_a_dig_that_is_all_its_base_area_holds_frees_it_restored_whole():
    """Restoring a whole dig that was all its kept area held frees that area (tried in the game,
    2026-12-26); an area that also keeps a base part's edits, or another dig, stays."""
    alone, shared_part = dig(300, 0, n=3), (A, [600, 0, R], [edit(0, 0, 0, 0), edit(5, 0, 0, 7)],
                                            True)
    across = [dig(900, 0, n=2), dig(905, 0, n=2)]
    digs = {d.buffers: d for d in planner([alone, shared_part, *across]).digs()}
    assert digs[(0,)].frees == 1
    assert digs[(1,)].frees == 0
    assert digs[(2, 3)].frees == 2
    assert (pt.frees_words(0), pt.frees_words(1), pt.frees_words(2)) == ("No", "Yes", "Yes, 2")
