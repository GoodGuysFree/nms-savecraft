"""Go to a latitude and longitude on a planet: a galaxy, portal glyphs, and a latitude and longitude
on that planet. These rules match the game's own behaviour (not tried in the game yet): latitude
from +Y (the north pole), longitude 0 the +Z half-plane and +90 at +X; the first glyph names the
body, moons counted; the ground's height is not known, so the player arrives in the ship above it
(how high: the arrival-height tests), the ship's size kept. Made-up saves only."""
from __future__ import annotations

import math

import pytest
from nms_save_vault.core import api

from nms_savecraft import goto, loadline, present, travel
from nms_savecraft.edits import EditError

from .test_goto import HERE, PSD, SPAWN, block, centres, root_of, save, vec

#: A worked example: glyphs 223835DAA570 in galaxy index
#: 248; planet 2 is Large, its centre (444000, 0, 225000), its ground radius 130,048 m.
EXAMPLE = (248, travel.parse_place("223835DAA570")[1])


def test_the_example_s_planet_is_where_the_game_puts_it():
    body = centres(EXAMPLE)["bodies"][1]
    assert (body["size_name"], body["radius"]) == ("Large", 130_048)
    assert centres(EXAMPLE)["PlanetPositions"][1] == [444000.0, 0.0, 225000.0]


def test_latitude_and_longitude_as_the_game_shows_them():
    assert goto.latlong((0.0, 5.0, 0.0))[0] == pytest.approx(90.0)        # the north pole
    assert goto.latlong((0.0, 0.0, 5.0)) == pytest.approx((0.0, 0.0))      # longitude 0: +Z
    assert goto.latlong((5.0, 0.0, 0.0)) == pytest.approx((0.0, 90.0))     # +90: +X
    assert goto.latlong((-5.0, 0.0, 0.0)) == pytest.approx((0.0, -90.0))
    # the example: r 133,048 at +12.34, -56.78 is (-108732.9, 28434.0, 71207.0) planet-local
    u = goto.unit_at(12.34, -56.78)
    assert [133_048 * c for c in u] == pytest.approx([-108732.9, 28434.0, 71207.0], abs=0.1)
    assert goto.latlong(u) == pytest.approx((12.34, -56.78))
    assert goto.latlong_text(12.34, -56.78) == "+12.34, -56.78"


@pytest.mark.parametrize("text", ["+12.34, -56.78", "12.34 -56.78", "12.34,-56.78",
                                  " +12.34 ,  -56.78 "])
def test_a_latitude_and_longitude_are_read_as_the_game_writes_them(text):
    assert goto.parse_latlong(text) == (12.34, -56.78)


@pytest.mark.parametrize("text, words", [("", "as the game shows them"),
                                         ("12.34", "as the game shows them"),
                                         ("north, 3", "as the game shows them"),
                                         ("1, 2, 3", "as the game shows them"),
                                         ("90.5, 0", "latitude is from -90"),
                                         ("0, -180.01", "longitude is from -180")])
def test_anything_else_is_refused_in_words(text, words):
    with pytest.raises(ValueError, match=words):
        goto.parse_latlong(text)


def test_the_first_glyph_names_the_planet_moons_counted():
    assert travel.parse_planet("2238 35DA A570") == (None, EXAMPLE[1], 2, "")
    assert travel.parse_planet("249-223835DAA570") == (248, EXAMPLE[1], 2, "")
    assert travel.parse_planet("https://glyphs.had.sh/249-323835DAA570")[2] == 3
    galaxy, system, planet, note = travel.parse_planet("023835DAA570")
    assert planet == 1 and note == travel.PLANET_ZERO        # a portal reads 0 as 1
    with pytest.raises(ValueError, match="name no planet"):
        travel.parse_planet("0A1F:0080:0D6B:0079")


def _away(plain=None, *, planet=2, lat=12.34, lon=-56.78, where=EXAMPLE, context="base"):
    root = root_of(plain or save())
    edit = goto.to_latlong(root, where[0], where[1], planet, lat, lon, context)
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    return edit, api.parse_text(api.edit_text(text, edit.changes))


def test_the_player_arrives_in_the_ship_above_the_spot_on_that_planet():
    edit, root = _away()
    assert api.get(root, *PSD, "UniverseAddress") == root_of(block(EXAMPLE, 2))
    assert api.get(root, *PSD, "PreviousUniverseAddress") == root_of(block(HERE, 2))
    assert api.get(root, *PSD, "PlanetPositions") == centres(EXAMPLE)["PlanetPositions"]
    spawn = api.get(root, *SPAWN)
    assert api.get(spawn, "LastKnownPlayerState") == "InShip"
    assert api.get(spawn, "ShipHovering") is False
    centre = (444000.0, 0.0, 225000.0)
    ship = api.get(spawn, "ShipPositionInSystem")
    local = [s - c for s, c in zip(ship[:3], centre)]
    assert math.hypot(*local) == pytest.approx(130_048 + goto.HIGH_STANDARD)   # no ground known
    assert goto.latlong(local) == pytest.approx((12.34, -56.78))
    assert api.get(spawn, "PlayerPositionInSystem") == ship
    assert api.get(spawn, "PlayerDeathRespawnPositionInSystem") == ship
    up = [c / math.hypot(*local) for c in local]
    assert api.get(spawn, "ShipTransformUp")[:3] == pytest.approx(up)
    at = api.get(spawn, "PlayerTransformAt")
    assert math.hypot(*at[:3]) == pytest.approx(1.0)
    assert sum(a * u for a, u in zip(at, up)) == pytest.approx(0, abs=1e-9)   # level
    assert "over +12.34, -56.78 on planet 2 (Large), flying at most 1,300 m" in edit.ask
    assert edit.what == ("go to +12.34, -56.78 on planet 2 (Large) at portal glyphs "
                         "223835DAA570 in galaxy 249")


def test_the_ship_keeps_its_size():
    """The game keeps a ship's scale in the lengths of its two directions (0.75 to 1.667 in
    real saves): only their direction changes."""
    plain = save()
    plain["BaseContext"]["SpawnStateData"]["ShipTransformUp"] = vec([0.0, 1.25, 0.0])
    plain["BaseContext"]["SpawnStateData"]["ShipTransformAt"] = vec([0.0, 0.0, 1.25])
    _edit, root = _away(plain)
    for name in ("ShipTransformUp", "ShipTransformAt"):
        assert math.hypot(*api.get(root, *SPAWN, name)[:3]) == pytest.approx(1.25)


def test_a_prime_planet_or_a_purple_system_is_3_km_up():
    found = None
    for s in range(1, 0x7B):                    # a region's systems: one with a prime planet
        where = (0, (10, -2, 30, s))
        bodies = centres(where)["bodies"]
        prime = next((b for b in bodies if b["prime"]), None)
        if prime is not None:
            found = where, prime
            break
    if found is None:
        pytest.skip("no prime planet in the region looked at")
    where, prime = found
    edit, root = _away(where=where, planet=prime["slot"] + 1, lat=0.0, lon=0.0)
    ship = api.get(root, *SPAWN, "ShipPositionInSystem")
    centre = centres(where)["PlanetPositions"][prime["slot"]]
    assert math.dist(ship[:3], centre) == pytest.approx(prime["radius"] + goto.HIGH_PRIME)
    assert "at most 2,500 m" in edit.ask


def test_a_glyph_past_the_system_s_last_body_is_refused():
    """A portal would quietly take the last body: Savecraft says so instead."""
    n = len(centres(EXAMPLE)["bodies"])
    with pytest.raises(EditError, match=f"{n} planets and moons"):
        _away(planet=n + 1)


def test_in_the_system_the_player_is_in_its_planets_are_checked():
    _edit, root = _away(where=HERE, planet=1, lat=-30.0, lon=100.0)
    assert api.get(root, *PSD, "PreviousUniverseAddress") == root_of(block(HERE, 0))  # kept
    plain = save()
    plain["BaseContext"]["PlayerStateData"]["PlanetPositions"][0] = [1.0, 2.0, 3.0]
    with pytest.raises(EditError, match="not where Savecraft computes"):
        _away(plain, where=HERE, planet=1)


def test_a_save_that_does_not_say_where_the_player_is_is_refused():
    plain = save()
    del plain["BaseContext"]["SpawnStateData"]["ShipTransformUp"]
    with pytest.raises(EditError, match="does not say where the player is"):
        _away(plain)


def test_a_fresh_start_on_the_next_load_is_turned_off():
    _edit, root = _away(save(fresh=True))
    assert api.get(root, *PSD, "NextLoadSpawnsWithFreshStart") is False


def test_on_an_expedition_the_expedition_s_player_goes_and_is_told_what_differs():
    plain = save()
    plain["ActiveContext"] = "Season"
    plain["ExpeditionContext"] = {"PlayerStateData": dict(plain["BaseContext"]["PlayerStateData"]),
                                  "SpawnStateData": dict(plain["BaseContext"]["SpawnStateData"])}
    edit, root = _away(plain, context="expedition")
    assert api.get(root, "ExpeditionContext", "SpawnStateData", "LastKnownPlayerState") == "InShip"
    assert api.get(root, *SPAWN, "LastKnownPlayerState") == "OnFoot"             # untouched
    assert edit.what.endswith("(in the expedition)")
    assert travel.RENDEZVOUS_NOTE in edit.ask and travel.GALAXY_NOTE in edit.ask


def test_a_system_a_region_may_lack_is_said():
    where = (0, (10, -2, 30, 0x300))
    edit, _root = _away(where=where, planet=1, lat=0.0, lon=0.0)
    assert travel.doubt(where[1]) in edit.ask


def test_the_load_screen_says_the_system_as_the_game_does_in_the_ship(monkeypatch):
    monkeypatch.setattr(loadline, "templates", lambda data, old: {
        loadline.IN_SHIP: "In the %SYSTEM% system"})
    monkeypatch.setattr(loadline, "system_name", lambda root, data, galaxy, system: "Kepler")
    plain = save()
    plain["BaseContext"]["PlayerStateData"]["SaveSummary"] = "On foot on Old"
    _edit, root = _away(plain)
    assert api.get(root, *PSD, "SaveSummary") == "In the Kepler system"


def test_the_written_save_is_read_back_as_the_spot_typed():
    """What the window shows of a save afterwards (where_now) is that planet, in the ship."""
    _edit, root = _away()
    now = goto.where_now(root)
    assert (now["galaxy"], tuple(now["system"]), now["planet"], now["state"]) == (
        248, EXAMPLE[1], 2, "InShip")


# --- the window: the Saves page's Go to a planet... ------------------------------------------

from .test_travel_any import _widgets, window  # noqa: E402,F401 - the fixture


def _fill(window, monkeypatch, glyphs, spot, seen):
    """Stand in for the user: type the glyphs and the spot, press Travel, then close."""
    from tkinter import ttk

    def wait(win):
        widgets = _widgets(win)
        seen.extend(w.cget("text") for w in widgets if isinstance(w, ttk.Label))
        entries = sorted((w for w in widgets if isinstance(w, ttk.Entry)
                          and not isinstance(w, ttk.Combobox)),
                         key=lambda w: -int(str(w.cget("width"))))     # the glyphs', the spot's
        seen.append(("filled", entries[0].get()))
        for entry, text in zip(entries, (glyphs, spot)):
            if text is not None:
                entry.delete(0, "end")
                entry.insert(0, text)
        next(w for w in widgets if isinstance(w, ttk.Button)
             and w.cget("text") == "Travel").invoke()
        if win.winfo_exists():
            seen.extend(w.cget("text") for w in _widgets(win) if isinstance(w, ttk.Label))
            win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr("tkinter.Toplevel.grab_set", lambda self: None)


def test_the_window_reads_the_planet_and_the_spot(window, monkeypatch):
    from nms_savecraft.gui import actions
    seen = []
    _fill(window, monkeypatch, "249-223835DAA570", "+12.34, -56.78", seen)
    assert actions.ask_planet(window, (0, HERE[1], 2), (1.5, -2.25)) == (
        248, EXAMPLE[1], 2, 12.34, -56.78, "")
    assert any(isinstance(s, str) and "at +1.50, -2.25 on planet 2" in s for s in seen), seen
    here = f"{travel.address_of(0, HERE[1], 2):X}"
    assert ("filled", present.portal_glyphs(here)) in seen


def test_the_window_says_what_is_wrong_and_stays_open(window, monkeypatch):
    from nms_savecraft.gui import actions
    n = len(centres(EXAMPLE)["bodies"])
    for glyphs, spot, words in (("223835DAA570", "north", "as the game shows them"),
                                ("0A1F:0080:0D6B:0079", "1, 2", "name no planet"),
                                (f"{n + 1:X}23835DAA570", "1, 2",
                                 f"has {n} planets and moons")):
        seen = []
        _fill(window, monkeypatch, glyphs, spot, seen)
        assert actions.ask_planet(window, None) is None
        assert any(isinstance(s, str) and words in s for s in seen), (glyphs, seen)


def test_go_to_a_planet_holds_the_change_of_the_save_s_player(window, monkeypatch):
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    built, marks = [], []
    monkeypatch.setattr(actions, "_working", lambda app: False)
    monkeypatch.setattr(actions, "_ready", lambda app, places, title="": True)
    monkeypatch.setattr(writer, "root_now", lambda store, place: root_of(save()))
    monkeypatch.setattr(actions, "ask_planet", lambda app, here, at: (
        248, EXAMPLE[1], 1, 0.0, 0.0, travel.PLANET_ZERO))
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **k: (
        built.append(build), marks.append(k.get("marks"))))
    actions.go_to_planet(window, "a place")
    edit = built[0](root_of(save()))
    assert edit.what.startswith("go to +0.00, +0.00 on planet 1 (")
    assert edit.ask.startswith(travel.PLANET_ZERO)
    assert marks == [(goto.PLAYER_MARK["base"],)]


def test_the_player_s_own_latitude_and_longitude_are_read():
    plain = save()                      # on foot on planet 2 of HERE, on its +X side
    assert goto.player_latlong(root_of(plain)) == pytest.approx((0.0, 90.0))
    assert goto.player_latlong(root_of(save(state="InStation"))) is None
