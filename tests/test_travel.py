"""Get unstuck: the player wakes up in a space station, here or in a system they keep
something in; only the player's address and last state change."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import travel, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place


def universe(galaxy, x, y, z, system, planet=0):
    return {"RealityIndex": galaxy, "GalacticAddress": {
        "VoxelX": x, "VoxelY": y, "VoxelZ": z, "SolarSystemIndex": system, "PlanetIndex": planet}}


def lost(state="OnFoot"):
    return {"CommonStateData": {"SaveName": "Lost"}, "BaseContext": {
        "PlayerStateData": {
            "UniverseAddress": universe(0, -5, 3, 100, 0x12, 2),
            "PreviousUniverseAddress": universe(0, 1, 1, 1, 1),
            "FreighterUniverseAddress": universe(0, 7, 0, -9, 0x40),
            "CurrentFreighter": {"Filename": "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTER.SCENE.MBIN",
                                 "Seed": [True, "0x9"]},
            "TeleportEndpoints": [
                {"UniverseAddress": universe(1, 10, -2, 30, 0x55, 1), "Position": [1.0, 2.0, 3.0],
                 "TeleporterType": "Spacestation", "Name": "Hub", "IsFavourite": False},
                {"UniverseAddress": universe(0, -5, 3, 100, 0x12, 1), "Position": [4.0, 5.0, 6.0],
                 "TeleporterType": "Base", "Name": "Here too", "IsFavourite": False}]},
        "SpawnStateData": {"LastKnownPlayerState": state, "PlayerPositionInSystem": [1.0, 2.0, 3.0, 0.0]}}}


@pytest.fixture
def live(tmp_path):
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, lost(), name="Lost")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield folder, vault


def root_of(folder):
    return api.read_member(api.scan_save_dir(folder).slots[1].newest).root


def wake(folder, vault, pick):
    root = root_of(folder)
    destination = pick(travel.destinations(root))
    ready = writer.prepare(Place(folder, "steam", 1, "A"),
                           lambda target: travel.wake_in_station(target, destination),
                           vault_root=vault, live_dirs=[folder])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    return ready.edit, root_of(folder)


def test_the_places_to_wake_up_in_are_here_the_freighter_and_saved_locations_each_once(live):
    folder, _vault = live
    found = travel.destinations(root_of(folder))
    assert [d.label for d in found] == [
        "The space station of the system you are in",
        "The space station of your freighter's system",
        "The space station of the system of the saved location 'Hub'"]   # 'Here too': this one


def test_waking_up_in_this_system_s_station_changes_only_the_last_state(live):
    folder, vault = live
    before = root_of(folder)
    edit, after = wake(folder, vault, lambda found: found[0])
    assert edit.what == "wake up in the space station of the system you are in"
    assert api.get(after, "BaseContext", "SpawnStateData", "LastKnownPlayerState") == "InStation"
    psd = ("BaseContext", "PlayerStateData")
    assert api.get(after, *psd, "UniverseAddress") == api.get(before, *psd, "UniverseAddress")
    with pytest.raises(EditError, match="already"):
        travel.wake_in_station(after, travel.destinations(after)[0])


def test_waking_up_in_another_system_moves_the_player_there_as_a_warp_would(live):
    folder, vault = live
    before = root_of(folder)
    edit, after = wake(folder, vault, lambda found: found[2])
    assert edit.what == "wake up in the space station of the system of the saved location 'Hub'"
    psd = ("BaseContext", "PlayerStateData")
    assert api.get(after, *psd, "UniverseAddress") == testing.obfuscated(universe(1, 10, -2, 30, 0x55))
    assert api.get(after, *psd, "PreviousUniverseAddress") == api.get(before, *psd, "UniverseAddress")
    assert api.get(after, "BaseContext", "SpawnStateData", "LastKnownPlayerState") == "InStation"
    assert api.get(after, "BaseContext", "SpawnStateData", "PlayerPositionInSystem") == [1.0, 2.0, 3.0, 0.0]


@pytest.mark.parametrize("galaxy, system, planet", [(0, (0, 0, 0, 0), 0), (9, (-5, 3, 100, 0x12), 2),
                                                     (255, (-2048, -128, -2048, 0xFFF), 15),
                                                     (1, (2047, 127, 2047, 1), 0)])
def test_a_base_s_address_reads_as_its_galaxy_and_system(galaxy, system, planet):
    x, y, z, s = system
    packed = (planet << 52 | s << 40 | galaxy << 32 | (y & 0xFF) << 24 | (z & 0xFFF) << 12 | (x & 0xFFF))
    assert travel.from_address(f"0x{packed:016X}") == (galaxy, system)
    assert travel.from_address(packed) == (galaxy, system)


def test_a_save_that_does_not_say_where_the_player_is_is_left_alone(live):
    folder, _vault = live
    root = lost()
    del root["BaseContext"]["SpawnStateData"]["LastKnownPlayerState"]
    with pytest.raises(EditError, match="does not say"):
        travel.wake_in_station(testing.obfuscated(root), travel.Destination("x", None, None))


def test_a_saved_location_is_taken_off_the_teleporter_s_list_and_only_it(live):
    from nms_savecraft import edits
    folder, vault = live
    root = root_of(folder)
    hub = next(a for a in api.assets_of(root) if a.kind == "location" and a.name == "Hub")
    ready = writer.prepare(Place(folder, "steam", 1, "A"),
                           lambda target: edits.forget_location(target, hub),
                           vault_root=vault, live_dirs=[folder])
    assert ready.edit.what == "take saved location 'Hub' off the teleporter's list"
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    left = api.items(root_of(folder), "BaseContext", "PlayerStateData", "TeleportEndpoints")
    assert [api.get(p, "Name") for p in left] == ["Here too"]
    with pytest.raises(EditError, match="Only a saved location"):
        edits.forget_location(root, next(a for a in api.assets_of(root) if a.kind != "location"))


def on_expedition():
    root = lost()
    root["ActiveContext"] = "Season"
    root["ExpeditionContext"] = {
        "PlayerStateData": {"UniverseAddress": universe(3, 9, 9, 9, 0x33),
                            "PreviousUniverseAddress": universe(3, 1, 1, 1, 1),
                            "FreighterUniverseAddress": universe(3, 2, 2, 2, 0x22),
                            "CurrentFreighter": {"Filename": "", "Seed": [False, "0x0"]},
                            "TeleportEndpoints": []},
        "SpawnStateData": {"LastKnownPlayerState": "OnFoot", "PlayerPositionInSystem": [0.0, 0.0, 0.0, 0.0]}}
    return root


def test_on_an_expedition_the_expedition_s_player_wakes_up_there(tmp_path):
    """The main game's player was moved, and the expedition loaded as stuck."""
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, on_expedition(), name="Lost")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        before = root_of(folder)
        assert travel.active_context(before) == "expedition"
        assert [d.label for d in travel.destinations(before, "expedition")] == [
            "The space station of the system you are in"]           # no freighter there
        ready = writer.prepare(Place(folder, "steam", 1, "A"),
                               lambda target: travel.wake_in_station(
                                   target, travel.destinations(target, "expedition")[0], "expedition"),
                               vault_root=vault, live_dirs=[folder])
        assert writer.write(ready, ready.plan.confirmations).status == "done"
        after = root_of(folder)
    assert api.get(after, "ExpeditionContext", "SpawnStateData", "LastKnownPlayerState") == "InStation"
    assert api.get(after, "BaseContext", "SpawnStateData", "LastKnownPlayerState") == "OnFoot"
    assert ready.edit.what.endswith("(in the expedition)")
    assert travel.active_context(testing.obfuscated(lost())) == "base"
