"""Go there: the player of a save loads at a place it shows, a base,
a saved location, a settlement or a save beacon, on foot on the ground there, the ship beside
them; a place in space (a station) wakes them in its system's station, as Get unstuck does.
These rules match the game's own behaviour (not tried in the game yet):
bases, base teleporter entries and save beacons are kept relative to their planet's centre,
settlements and the player in the star system's frame; the game puts a player written on foot
onto the ground within 60 m and snaps the ship likewise. Made-up saves only."""
from __future__ import annotations

import math

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import goto, systemgen, travel, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

#: Where the player is: galaxy 0, region (-5, 3, 100), system 0x12, on its planet 2.
HERE = (0, (-5, 3, 100, 0x12))
#: Where the places are: galaxy 1, region (10, -2, 30), system 0x55 (the black hole is 0x79).
THERE = (1, (10, -2, 30, 0x55))
PSD = ("BaseContext", "PlayerStateData")
SPAWN = ("BaseContext", "SpawnStateData")


def centres(where):
    return systemgen.planet_positions(travel.address_of(*where))


def radius(where, planet):
    return centres(where)["bodies"][planet - 1]["radius"]


def packed(where, planet):
    return travel.address_of(*where, planet)


def block(where, planet):
    g, (x, y, z, s) = where
    return {"RealityIndex": g, "GalacticAddress": {"VoxelX": x, "VoxelY": y, "VoxelZ": z,
                                                    "SolarSystemIndex": s, "PlanetIndex": planet}}


def on_ground(where, planet, direction=(0.0, 1.0, 0.0), above=12.0):
    """A planet-local point ``above`` metres over planet ``planet``'s ground radius."""
    r = radius(where, planet) + above
    n = math.sqrt(sum(c * c for c in direction))
    return [c / n * r for c in direction]


def vec(v):
    return [float(c) for c in v] + [1.0]


def save(*, state="OnFoot", fresh=False, at=None):
    """The player on foot on planet 2 of HERE, 500 m above its centre's x axis point."""
    c = centres(HERE)["PlanetPositions"]
    centre = c[1]
    player = at or [centre[0] + radius(HERE, 2) + 3.0, centre[1], centre[2]]
    base_pos = on_ground(THERE, 1, (0.0, 1.0, 0.0))
    beacon_pos = on_ground(THERE, 1, (0.0, 0.6, 0.8), above=2.0)
    settle_c = centres(THERE)["PlanetPositions"][0]
    settlement = [settle_c[i] + p for i, p in enumerate(on_ground(THERE, 1, (1.0, 0.0, 0.0), 40.0))]
    return {"CommonStateData": {"SaveName": "Far"}, "BaseContext": {
        "PlayerStateData": {
            "UniverseAddress": block(HERE, 2), "PreviousUniverseAddress": block(HERE, 0),
            "PlanetPositions": [list(p) for p in c], "NextLoadSpawnsWithFreshStart": fresh,
            "PersistentPlayerBases": [
                {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Home",
                 "GalacticAddress": packed(THERE, 1), "Position": base_pos,
                 "Forward": [1.0, 0.3, 0.0], "Objects": [], "UserData": 0},
                {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Sunk",
                 "GalacticAddress": packed(THERE, 1), "Position": [0.0, 1000.0, 0.0],
                 "Forward": [1.0, 0.0, 0.0], "Objects": [], "UserData": 0},
                {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Nowhere",
                 "GalacticAddress": packed(THERE, 15), "Position": base_pos,
                 "Forward": [1.0, 0.0, 0.0], "Objects": [], "UserData": 0}],
            "TeleportEndpoints": [
                {"UniverseAddress": block(THERE, 1), "Position": base_pos, "TeleporterType": "Base",
                 "Name": "Home", "CalcWarpOffset": True, "IsFavourite": False},
                {"UniverseAddress": block(THERE, 0), "Position": [1.0, 2.0, 3.0],
                 "TeleporterType": "Spacestation", "Name": "Hub", "CalcWarpOffset": False,
                 "IsFavourite": False},
                {"UniverseAddress": block(THERE, 1), "Position": settlement,
                 "TeleporterType": "Settlement", "Name": "Town", "CalcWarpOffset": False,
                 "IsFavourite": False},
                {"UniverseAddress": block(THERE, 0), "Position": [0.0, 0.0, 0.0],
                 "TeleporterType": "Nexus", "Name": "Nexus", "CalcWarpOffset": False,
                 "IsFavourite": False}],
            "SettlementStatesV2": [{"UniverseAddress": packed(THERE, 1), "Position": settlement,
                                    "Name": "Town"}],
            "BaseBuildingObjects": [{"ObjectID": "^BUILDBEACON", "GalacticAddress": packed(THERE, 1),
                                     "Position": beacon_pos, "Up": [0.0, 0.6, 0.8],
                                     "At": [1.0, 0.0, 0.0], "RegionSeed": 7, "Timestamp": 1_790_000_000,
                                     "UserData": 0}]},
        "SpawnStateData": {
            "LastKnownPlayerState": state, "PlayerPositionInSystem": vec(player),
            "PlayerTransformAt": vec([0.0, 0.0, 1.0]), "ShipPositionInSystem": vec(player),
            "ShipTransformAt": vec([0.0, 0.0, 1.0]), "ShipTransformUp": vec([1.0, 0.0, 0.0]),
            "ShipHovering": False, "PlayerDeathRespawnPositionInSystem": vec(player),
            "PlayerDeathRespawnTransformAt": vec([0.0, 0.0, 1.0])}}}


def root_of(plain):
    return api.parse_text(api.dumps(testing.obfuscated(plain)))


def spot(root, *where):
    return goto.place_at(root, PSD + where)


def after(plain, *where, context="base"):
    """``plain`` with the Go there edit to the record at ``where`` applied."""
    root = api.parse_text(api.dumps(root_of(plain)))
    edit = goto.go_there(root, spot(root, *where), context)
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    return edit, api.parse_text(api.edit_text(text, edit.changes))


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])))


def norm(v):
    return math.sqrt(sum(c * c for c in v[:3]))


def test_a_base_on_a_planet_of_another_system_puts_the_player_on_foot_on_its_ground():
    edit, root = after(save(), "PersistentPlayerBases", 0)
    assert edit.what == "go to the base 'Home'"
    assert api.get(root, *PSD, "UniverseAddress") == root_of(block(THERE, 1))
    assert api.get(root, *PSD, "PreviousUniverseAddress") == root_of(block(HERE, 2))
    spawn = api.get(root, *SPAWN)
    assert api.get(spawn, "LastKnownPlayerState") == "OnFoot"
    centre = centres(THERE)["PlanetPositions"][0]
    base = [centre[i] + p for i, p in enumerate(on_ground(THERE, 1))]
    player = api.get(spawn, "PlayerPositionInSystem")
    assert distance(player, base) == pytest.approx(1.0) and player[3] == 1.0   # 1 m above it
    up = [(p - c) / norm([q - d for q, d in zip(player, centre)]) for p, c in zip(player, centre)]
    at = api.get(spawn, "PlayerTransformAt")
    assert norm(at) == pytest.approx(1.0) and sum(a * u for a, u in zip(at, up)) == pytest.approx(0, abs=1e-9)
    assert at[0] > 0.9                                  # the base's Forward, made level
    ship = api.get(spawn, "ShipPositionInSystem")
    assert 25 < distance(ship, player) < 35
    assert api.get(spawn, "ShipTransformUp")[:3] == pytest.approx(up)
    assert api.get(spawn, "ShipHovering") is False
    assert api.get(spawn, "PlayerDeathRespawnPositionInSystem") == player
    assert api.get(spawn, "PlayerDeathRespawnTransformAt") == at


def test_the_ship_keeps_its_size_the_lengths_of_its_two_directions():
    # the game keeps the ship's scale in these lengths (1.25 to 1.5 in its own saves), never 1
    plain = save()
    plain["BaseContext"]["SpawnStateData"]["ShipTransformAt"] = vec([0.0, 0.0, 1.5])
    plain["BaseContext"]["SpawnStateData"]["ShipTransformUp"] = vec([1.25, 0.0, 0.0])
    _, root = after(plain, "PersistentPlayerBases", 0)
    spawn = api.get(root, *SPAWN)
    at, up = api.get(spawn, "ShipTransformAt"), api.get(spawn, "ShipTransformUp")
    assert norm(at) == pytest.approx(1.5) and norm(up) == pytest.approx(1.25)
    assert at[3] == 1.0 and up[3] == 1.0
    player_at = api.get(spawn, "PlayerTransformAt")
    assert [c * 1.5 for c in player_at[:3]] == pytest.approx(at[:3])   # only the direction changed


def test_a_base_teleporter_entry_and_a_save_beacon_are_kept_by_their_planet_s_centre():
    centre = centres(THERE)["PlanetPositions"][0]
    _e, root = after(save(), "TeleportEndpoints", 0)
    base = [centre[i] + p for i, p in enumerate(on_ground(THERE, 1))]
    assert distance(api.get(root, *SPAWN, "PlayerPositionInSystem"), base) == pytest.approx(1.0)
    edit, root = after(save(), "BaseBuildingObjects", 0)
    assert edit.what == "go to the save beacon"
    beacon = [centre[i] + p for i, p in enumerate(on_ground(THERE, 1, (0.0, 0.6, 0.8), 2.0))]
    assert distance(api.get(root, *SPAWN, "PlayerPositionInSystem"), beacon) == pytest.approx(1.0)


def test_a_settlement_is_in_the_star_system_s_frame():
    centre = centres(THERE)["PlanetPositions"][0]
    town = [centre[i] + p for i, p in enumerate(on_ground(THERE, 1, (1.0, 0.0, 0.0), 40.0))]
    for where in (("SettlementStatesV2", 0), ("TeleportEndpoints", 2)):
        _e, root = after(save(), *where)
        player = api.get(root, *SPAWN, "PlayerPositionInSystem")
        assert distance(player, town) == pytest.approx(1.0), where
        assert api.get(root, *PSD, "UniverseAddress", "GalacticAddress", "PlanetIndex") == 1


def test_a_space_station_entry_wakes_the_player_in_that_system_s_station():
    edit, root = after(save(), "TeleportEndpoints", 1)
    assert api.get(root, *SPAWN, "LastKnownPlayerState") == "InStation"
    assert api.get(root, *PSD, "UniverseAddress") == root_of(block(THERE, 0))
    assert "station" in edit.what


@pytest.mark.parametrize("where, words", [
    (("TeleportEndpoints", 3), "cannot take you"),          # the Nexus
    (("PersistentPlayerBases", 1), "surface"),              # 1 km from the centre: no ground there
    (("PersistentPlayerBases", 2), "no planet 15"),
])
def test_a_place_savecraft_cannot_put_the_player_at_is_refused(where, words):
    root = root_of(save())
    with pytest.raises(EditError, match=words):
        goto.go_there(root, spot(root, *where))


def test_being_there_already_is_said():
    centre = centres(THERE)["PlanetPositions"][0]
    base = [centre[i] + p for i, p in enumerate(on_ground(THERE, 1))]
    plain = save(at=base)
    plain["BaseContext"]["PlayerStateData"]["UniverseAddress"] = block(THERE, 1)
    plain["BaseContext"]["PlayerStateData"]["PlanetPositions"] = centres(THERE)["PlanetPositions"]
    root = root_of(plain)
    with pytest.raises(EditError, match="already"):
        goto.go_there(root, spot(root, "PersistentPlayerBases", 0))


def test_planet_centres_that_disagree_with_the_save_s_own_are_refused():
    plain = save()
    plain["BaseContext"]["PlayerStateData"]["UniverseAddress"] = block(THERE, 1)
    plain["BaseContext"]["PlayerStateData"]["PlanetPositions"][0] = [1000.0, 0.0, 0.0]
    root = root_of(plain)
    with pytest.raises(EditError, match="planets"):
        goto.go_there(root, spot(root, "PersistentPlayerBases", 0))


def test_the_save_keeps_the_planet_centres_of_the_system_it_now_names():
    """G61: a save beacon held, then the settlement in the same save,
    refused "The planets of this system are not where Savecraft computes them": the first trip
    left the old system's PlanetPositions, which the second trip then checked."""
    _e, root = after(save(), "PersistentPlayerBases", 0)
    want = [[float(c) for c in v] for v in centres(THERE)["PlanetPositions"]]
    assert [list(v[:3]) for v in api.items(root, *PSD, "PlanetPositions")] == want
    again = goto.go_there(root, spot(root, "BaseBuildingObjects", 0))    # same system, next
    assert again.what == "go to the save beacon"


def test_a_station_trip_keeps_the_planet_centres_of_its_system_too():
    _e, root = after(save(), "TeleportEndpoints", 1)
    want = [[float(c) for c in v] for v in centres(THERE)["PlanetPositions"]]
    assert [list(v[:3]) for v in api.items(root, *PSD, "PlanetPositions")] == want
    goto.go_there(root, spot(root, "PersistentPlayerBases", 0))          # then onto a planet


def test_a_fresh_start_on_the_next_load_is_turned_off():
    _e, root = after(save(fresh=True), "PersistentPlayerBases", 0)
    assert api.get(root, *PSD, "NextLoadSpawnsWithFreshStart") is False


def test_on_an_expedition_go_there_asks_first():
    """No longer refused; what differs there is asked first
    (tests/test_goto_across.py has the rest)."""
    root = root_of(save())
    with pytest.raises(EditError, match="expedition"):      # this save has none
        goto.go_there(root, spot(root, "PersistentPlayerBases", 0), "expedition")


def test_the_write_goes_through_the_vault_as_every_change(tmp_path):
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, save(), name="Far")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        ready = writer.prepare(Place(folder, "steam", 1, "A"), lambda target: goto.go_there(
            target, goto.place_at(target, PSD + ("PersistentPlayerBases", 0))),
            vault_root=vault, live_dirs=[folder])
        assert not ready.plan.blocked, writer.notices(ready.plan)
        assert writer.write(ready, ready.plan.confirmations).status == "done"
        root = api.read_member(api.scan_save_dir(folder).slots[1].newest).root
    assert api.get(root, *SPAWN, "LastKnownPlayerState") == "OnFoot"
    assert api.get(root, *PSD, "UniverseAddress") == root_of(block(THERE, 1))
