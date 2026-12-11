"""The purple note only for a save that has not unlocked purple systems, saying what follows; and Go
to a planet arriving lower (2000 m was too high): 250-500 m above the ground the save knows near the
spot, else 1.3 km on a standard planet, 2.5 km on a prime planet or in a purple system. Made-up
saves."""
from __future__ import annotations

import math

import pytest
from nms_save_vault.core import api

from nms_savecraft import goto, travel

from .test_goto import HERE, SPAWN, centres, root_of, save

PURPLE = (0, (10, -2, 30, 0x3E9))
STANDARD = (0, (10, -2, 30, 0x55))


def _purple_flags(plain, has=None, first=None, season=None):
    psd = plain["BaseContext"]["PlayerStateData"]
    if has is not None:
        psd["HasDiscoveredPurpleSystems"] = has
    if first is not None:
        psd["FirstPurpleSystemUA"] = first
    if season is not None:
        plain.setdefault("CommonStateData", {})["SeasonData"] = {"PurpleSystemsUnlocked": season}
    return plain


# --- the purple note ------------------------------------------------------------------------

def test_a_save_with_purple_systems_unlocked_is_told_nothing():
    root = root_of(_purple_flags(save(), has=True))
    assert travel.doubt(PURPLE[1], root, "base") == ""


def test_a_save_without_them_is_told_it_cannot_come_back():
    root = root_of(_purple_flags(save(), has=False))
    assert travel.doubt(PURPLE[1], root, "base") == travel.PURPLE_NO_ACCESS
    assert "once you leave" in travel.PURPLE_NO_ACCESS


def test_the_purple_system_the_story_found_is_said_so():
    first = f"0x{travel.address_of(0xFF, PURPLE[1]):X}"            # its galaxy byte: 0xFF
    root = root_of(_purple_flags(save(), has=False, first=first))
    assert travel.doubt(PURPLE[1], root, "base") == travel.PURPLE_FIRST
    other = (10, -2, 30, 0x3EA)
    assert travel.doubt(other, root, "base") == travel.PURPLE_NO_ACCESS


def test_on_an_expedition_its_season_can_unlock_them():
    plain = _purple_flags(save(), has=False, season=True)
    plain["ExpeditionContext"] = {"PlayerStateData": dict(plain["BaseContext"]["PlayerStateData"]),
                                  "SpawnStateData": dict(plain["BaseContext"]["SpawnStateData"])}
    plain["ActiveContext"] = "Season"
    root = root_of(plain)
    assert travel.doubt(PURPLE[1], root, "expedition") == ""
    assert travel.doubt(PURPLE[1], root, "base") == travel.PURPLE_NO_ACCESS     # not the main game


def test_a_system_that_is_not_purple_is_told_as_before():
    root = root_of(save())
    assert travel.doubt(STANDARD[1], root, "base") == ""
    assert travel.doubt((10, -2, 30, 0x300), root, "base") == travel.doubt((10, -2, 30, 0x300))


def test_go_to_a_planet_says_the_purple_note_only_when_needed():
    with_access = goto.to_latlong(root_of(_purple_flags(save(), has=True)), *PURPLE, 1, 0.0, 0.0)
    without = goto.to_latlong(root_of(_purple_flags(save(), has=False)), *PURPLE, 1, 0.0, 0.0)
    assert travel.PURPLE_NO_ACCESS not in with_access.ask
    assert travel.PURPLE_NO_ACCESS in without.ask


# --- the arrival height ---------------------------------------------------------------------

def _arrive(plain, where, planet, lat, lon):
    root = root_of(plain)
    edit = goto.to_latlong(root, *where, planet, lat, lon)
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    after = api.parse_text(api.edit_text(text, edit.changes))
    ship = api.get(after, *SPAWN, "ShipPositionInSystem")[:3]
    centre = centres(where)["PlanetPositions"][planet - 1]
    body = centres(where)["bodies"][planet - 1]
    return edit, math.dist(ship, centre) - body["radius"], body


def _standard_planet(where):
    bodies = centres(where)["bodies"]
    return next(b for b in bodies if not b["prime"] and not b["is_moon"])["slot"] + 1


def test_with_no_ground_known_a_standard_planet_is_1_3_km():
    planet = _standard_planet(STANDARD)
    edit, high, _b = _arrive(save(), STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(goto.HIGH_STANDARD) == pytest.approx(1300)
    assert "1,300 m" in edit.ask


def test_a_purple_system_or_a_prime_planet_is_2_5_km():
    _e, high, _b = _arrive(save(), PURPLE, 1, 10.0, 20.0)
    assert high == pytest.approx(goto.HIGH_PRIME) == pytest.approx(2500)


def _base_at(plain, where, planet, lat, lon, above, name="Near"):
    """A base of the save on ``planet`` at ``lat``, ``lon``, ``above`` metres over its radius."""
    r = centres(where)["bodies"][planet - 1]["radius"] + above
    u = goto.unit_at(lat, lon)
    plain["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"].append(
        {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": name,
         "GalacticAddress": travel.address_of(*where, planet),
         "Position": [c * r for c in u], "Forward": [1.0, 0.0, 0.0], "Objects": [],
         "UserData": 0})
    return plain


def test_a_base_within_500_m_puts_the_ship_250_m_over_its_ground():
    planet = _standard_planet(STANDARD)
    km = 1000.0 / centres(STANDARD)["bodies"][planet - 1]["radius"]
    plain = _base_at(save(), STANDARD, planet, 10.0 + math.degrees(0.4 * km), 20.0, 300.0)
    edit, high, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(300.0 + 250.0, abs=0.5)
    assert "the base 'Near'" in edit.ask


def test_a_base_within_1_km_puts_the_ship_500_m_over_its_ground():
    planet = _standard_planet(STANDARD)
    km = 1000.0 / centres(STANDARD)["bodies"][planet - 1]["radius"]
    plain = _base_at(save(), STANDARD, planet, 10.0 + math.degrees(0.8 * km), 20.0, 600.0)
    _e, high, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(600.0 + 500.0, abs=0.5)


def test_the_highest_known_ground_near_wins():
    planet = _standard_planet(STANDARD)
    km = 1000.0 / centres(STANDARD)["bodies"][planet - 1]["radius"]
    plain = _base_at(save(), STANDARD, planet, 10.0 + math.degrees(0.3 * km), 20.0, 100.0, "Low")
    plain = _base_at(plain, STANDARD, planet, 10.0 - math.degrees(0.9 * km), 20.0, 700.0, "High")
    _e, high, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(700.0 + 500.0, abs=0.5)


def test_ground_farther_than_1_km_or_on_another_planet_is_not_used():
    """Two points 1-2 km apart can differ by 801 m."""
    planet = _standard_planet(STANDARD)
    km = 1000.0 / centres(STANDARD)["bodies"][planet - 1]["radius"]
    plain = _base_at(save(), STANDARD, planet, 10.0 + math.degrees(1.5 * km), 20.0, 100.0)
    other = next(b["slot"] + 1 for b in centres(STANDARD)["bodies"] if b["slot"] + 1 != planet)
    plain = _base_at(plain, STANDARD, other, 10.0, 20.0, 100.0, "Elsewhere")
    _e, high, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(goto.HIGH_STANDARD)


def test_the_player_s_own_ground_counts():
    """On foot on planet 2 of HERE, on its +X side (latitude 0, longitude 90), 3 m above R."""
    _e, high, body = _arrive(save(), HERE, 2, 0.0, 90.0)
    assert high == pytest.approx(max(3.0 + 250.0, goto.floor_of(body, purple=False)), abs=0.5)


def test_never_below_the_sea_level_of_its_kind():
    planet = _standard_planet(STANDARD)
    plain = _base_at(save(), STANDARD, planet, 10.0, 20.0, -30.0)
    _e, high, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert high == pytest.approx(goto.FLOOR_STANDARD)
    plain = _base_at(save(), PURPLE, 1, 10.0, 20.0, 20.0)
    _e, high, _b = _arrive(plain, PURPLE, 1, 10.0, 20.0)
    assert high == pytest.approx(goto.FLOOR_PURPLE)



# --- regression tests ---


def test_an_unnamed_place_reads_well():
    planet = _standard_planet(STANDARD)
    km = 1000.0 / centres(STANDARD)["bodies"][planet - 1]["radius"]
    plain = _base_at(save(), STANDARD, planet, 10.0 + math.degrees(0.4 * km), 20.0, 300.0, "")
    edit, _h, _b = _arrive(plain, STANDARD, planet, 10.0, 20.0)
    assert "a the" not in edit.ask and "known from a base, within 1 km" in edit.ask
    edit, _h, _b = _arrive(save(), HERE, 2, 0.0, 90.0)
    assert "known from where you stand now, within 1 km" in edit.ask
    assert "nearby" not in edit.ask


def test_the_sea_floor_keeps_the_place_the_ground_is_known_from():
    """Purple system: a base 200 m up, 300 m away: 450 m would be under its high water; the
    ship goes to 550 m, said as over that base's ground, never as above any hill."""
    plain = _base_at(save(), PURPLE, 1, 10.2, 20.0, 200.0)
    km = 1000.0 / centres(PURPLE)["bodies"][0]["radius"]
    plain["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"][-1]["Position"] = [
        c * (centres(PURPLE)["bodies"][0]["radius"] + 200.0)
        for c in goto.unit_at(10.0 + math.degrees(0.3 * km), 20.0)]
    edit, high, _b = _arrive(plain, PURPLE, 1, 10.0, 20.0)
    assert high == pytest.approx(goto.FLOOR_PURPLE)
    assert "about 350 m above the ground (known from the base 'Near'" in edit.ask
    assert "any hill" not in edit.ask


def test_no_purple_note_inside_the_purple_system_the_player_is_in():
    plain = _purple_flags(save(), has=False)
    psd = plain["BaseContext"]["PlayerStateData"]
    g, (x, y, z, s) = PURPLE
    psd["UniverseAddress"] = {"RealityIndex": g, "GalacticAddress": {
        "VoxelX": x, "VoxelY": y, "VoxelZ": z, "SolarSystemIndex": s, "PlanetIndex": 1}}
    psd["PlanetPositions"] = [list(p) for p in centres(PURPLE)["PlanetPositions"]]
    edit = goto.to_latlong(root_of(plain), *PURPLE, 1, 0.0, 0.0)
    assert travel.PURPLE_NO_ACCESS not in edit.ask
