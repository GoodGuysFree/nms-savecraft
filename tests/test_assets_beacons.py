"""Save beacons and save points on the Assets page: each one a save placed outside a base
(``BaseBuildingObjects``) is a row of
kind Save beacon, with where it is, and Go there on it as on every place: a base, a saved
location, a settlement. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import goto, present, saveindex

from .test_goto import THERE, on_ground, packed
from .test_gui import close, open_app, pump, save, world  # noqa: F401

BEACON = {"ObjectID": "^BUILDBEACON", "GalacticAddress": packed(THERE, 1),
          "Position": on_ground(THERE, 1, above=2.0), "Up": [0.0, 1.0, 0.0], "At": [1.0, 0.0, 0.0],
          "RegionSeed": 7, "Timestamp": 1_790_000_000, "UserData": 0}
POINT = dict(BEACON, ObjectID="^BUILDSAVE", Timestamp=1_790_000_500)
REFINER = dict(BEACON, ObjectID="^BUILD_REFINER1")


def _with_beacons(root, places: bool = False):
    psd = root["BaseContext"]["PlayerStateData"]
    psd["BaseBuildingObjects"] = [BEACON, REFINER, POINT]
    if places:                          # a base and a saved location too
        psd["PersistentPlayerBases"] = [{
            "BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Home",
            "GalacticAddress": packed(THERE, 1), "Position": on_ground(THERE, 1),
            "Forward": [1.0, 0.0, 0.0], "Objects": [], "UserData": 0,
            "Owner": {"UID": "76561198000000001", "LID": "", "USN": "Me", "PTK": "ST", "TS": 5},
            "LastEditedById": "", "LastEditedByUsername": ""}]
        psd["TeleportEndpoints"] = [{
            "UniverseAddress": {"RealityIndex": THERE[0], "GalacticAddress": {
                "VoxelX": 10, "VoxelY": -2, "VoxelZ": 30, "SolarSystemIndex": 0x55,
                "PlanetIndex": 0}},
            "Position": [1.0, 2.0, 3.0], "TeleporterType": "Spacestation", "Name": "Hub",
            "CalcWarpOffset": False, "IsFavourite": False}]
    return root


def test_a_save_s_facts_keep_its_save_beacons_and_points_through_the_cache(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _with_beacons(save("First")), name="First")
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    for _ in range(2):                                       # read, then from the cache
        rows = saveindex.facts_of(data, cache_dir=cache).beacons
        assert [r[1] for r in rows] == ["^BUILDBEACON", "^BUILDSAVE"]   # not the refiner
        assert rows[0][0] == "base" and rows[0][2] == f"0x{packed(THERE, 1):016X}"
        assert rows[0][3] == 1_790_000_000
        assert rows[1][4] == ["BaseContext", "PlayerStateData", "BaseBuildingObjects", 2]


def test_a_cached_save_without_its_beacons_is_read_again(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _with_beacons(save("First")), name="First")
    cache = tmp_path / "cache"
    saveindex.read_live([live], cache_dir=cache)
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    held.pop("beacons")
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached).beacons is None
    assert len(saveindex.read_live([live], cache_dir=cache).saves[0].facts.beacons) == 2
    held["beacons"] = [["base", "^BUILDBEACON"]]
    held["beacons_v"] = saveindex.BEACONS_VERSION
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex._load(cached) is None                   # another shape: read again


@pytest.fixture
def window(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    testing.write_steam_save(live, 1, _with_beacons(save("First"), places=True), name="First",
                             saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            yield win, win.show("assets")
        finally:
            close(win)


def _beacons(page):
    page.kind = "beacon"
    page.refresh()
    return [c for c in page.rows.values() if c.asset.kind == "beacon"]


def test_each_save_beacon_and_point_is_a_row_with_where_it_is(window):
    win, page = window
    beacon, point = sorted(_beacons(page), key=lambda c: c.asset.facts["placed"])
    data = win.snapshot.data
    assert page.cells(beacon)["kind"] == "Save beacon" == page.cells(point)["kind"]
    assert (page.cells(beacon)["name"], page.cells(point)["name"]) == ("Save beacon", "Save point")
    assert page.cells(beacon)["galaxy"] == present.galaxy_text(data, THERE[0])
    rows = dict(present.facts(beacon, data))
    assert rows["Location"].startswith(present.galaxy_text(data, THERE[0]))
    assert rows["Portal glyphs"].startswith("1")                 # on planet 1
    assert rows["Placed"].startswith("20")
    assert present.glyphs_url(beacon).startswith("https://glyphs.had.sh/2-1")
    page._fill_kinds()
    assert page.kinds.item("beacon", "values") == ("Save beacons", "2")


def test_the_copies_line_is_not_coloured_as_the_link_in_either_look(window):
    """"also in 2 other saves" used to have the colour of "Show on glyphs.had.sh", a
    link, so it read as one: its own colour, readable in the light look and the dark."""
    import dataclasses
    from tkinter import ttk
    win, page = window
    (beacon, _point) = _beacons(page)
    for look in ("light", "dark"):
        win.settings = dataclasses.replace(win.settings, theme=look)
        win.retheme()
        page.card(beacon, page.detail)
        (badge,) = [w for w in page._inside(page.detail) if isinstance(w, ttk.Label)
                    and str(w.cget("text")).startswith(("also in", "no other copies"))]
        colour = str(badge.cget("foreground")) or \
            ttk.Style(win).lookup(str(badge.cget("style")), "foreground")
        link = str(page.glyphs_link.cget("foreground"))
        assert link == win.p["accent"] and colour != link, look
        assert colour == win.p["badge"], look


def test_go_there_is_offered_on_every_place_and_holds_the_trip(window, monkeypatch):
    from nms_savecraft.gui import actions
    win, page = window
    (beacon, _point) = _beacons(page)
    built = []
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **k: built.append(build))
    (go,) = [a for g in page.actions_of(beacon) for a in g if a.text == "Go there"]
    assert go.changes and not go.why
    go.command()
    root = testing.obfuscated(_with_beacons(save("First")))
    with pytest.raises(Exception) as found:                 # the made-up save has no spawn
        built[0](root)
    assert "where the player is" in str(found.value)
    assert goto.place_at(root, beacon.asset.where).to == "the save beacon"


def test_go_there_is_on_bases_and_saved_locations_and_not_on_what_has_no_place(window):
    _win, page = window
    offered = {}
    for kind in ("base", "location", "beacon", "ship"):
        page.kind = kind
        page.refresh()
        for c in page.rows.values():
            offered[c.asset.kind] = any(a.text == "Go there" for g in page.actions_of(c)
                                        for a in g)
    assert offered == {"base": True, "location": True, "beacon": True, "ship": False}


def test_systems_visited_show_when_first_seen_and_other_kinds_do_not(window):
    """Systems visited sorted by the date of the first visit: a First seen
    column, shown while systems are listed."""
    win, page = window
    page.show_kind("system")
    win.update()
    systems = list(page.rows.values())
    assert systems and all(c.asset.kind == "system" for c in systems)
    from nms_savecraft.gui.pages_assets import _shown_ids
    assert "seen" in _shown_ids(page.tree)
    assert all(page.tree.set(iid, "seen").startswith("20") for iid in page.rows)
    page.show_kind("beacon")
    win.update()
    assert "seen" not in _shown_ids(page.tree)
