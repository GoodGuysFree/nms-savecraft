"""Every system visited (user need 51: "a full index of all systems
that I've visited (in game list doesn't go back very far)"): what each save says of the systems
its player was in, kept with its other facts, so every vault version is read once for it.
Made-up saves."""
from __future__ import annotations

import json

from nms_save_vault.core import api, testing

from nms_savecraft import saveindex, travel

from .test_gui import save

#: A visited entry as the save keeps it (X 6E9, Y 01, Z 140, system 22F, planet 2).
VISIT = 0x222F140016E9
#: A discovered system's address (galaxy 1), as discovery records keep it.
FOUND = travel.address_of(1, (10, 1, 30, 0x55))


def _with_systems(plain: dict) -> dict:
    plain["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [VISIT, f"0x{VISIT + 1:X}"]
    plain["DiscoveryManagerData"] = {"DiscoveryData-v1": {"Store": {"Record": [
        {"DD": {"UA": f"0x{FOUND:X}", "DT": "SolarSystem", "VP": ["0x1", 0]},
         "DM": {"CN": "Sol"}},
        {"DD": {"UA": FOUND + 1, "DT": "SolarSystem", "VP": ["0x2", 0]}, "DM": {}},
        {"DD": {"UA": travel.address_of(1, (10, 1, 30, 0x55), 3), "DT": "Planet",
                "VP": ["0x3", 0]}, "DM": {}}]}}}
    return plain


def test_a_save_s_systems_are_kept_as_it_says_them():
    root = api.parse_text(api.dumps(testing.obfuscated(_with_systems(save("First")))))
    held = saveindex.root_facts(root).systems
    assert held["visited"] == {"base": [VISIT, VISIT + 1]}
    assert set(held["current"]) == {"base"}                  # its galaxy now: the walk starts there
    assert held["names"] == [[FOUND, "Sol"]]                 # a system's given name
    # a galaxy to trust: the planet's discovery, not the system's
    assert [FOUND, "discovery"] in held["evidence"]
    assert all(ua != FOUND + 1 for ua, _source in held["evidence"])


def test_a_cached_save_without_its_systems_is_read_again(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _with_systems(save("First")), name="First")
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    first = saveindex.facts_of(data, cache_dir=cache)
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    assert held["systems_v"] == saveindex.SYSTEMS_VERSION
    assert saveindex.cached_facts(cached.stem, cache).systems == first.systems   # kept
    held.pop("systems")
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.cached_facts(cached.stem, cache).systems is None
    assert saveindex.facts_of(data, cache_dir=cache).systems == first.systems   # read again


def test_every_vault_version_gives_its_systems_and_an_old_cache_is_read_again(tmp_path,
                                                                             monkeypatch):
    """The vault's versions of a live playthrough give their systems too; a version cached
    before systems were kept is read once more for them."""
    import copy
    import hashlib
    from types import SimpleNamespace

    from nms_savecraft import assets

    from .test_assets import version
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _with_systems(save("First")), name="First")
    cache = tmp_path / "cache"
    pid = assets.scan([live], history=False, cache_dir=cache).copies[0].playthrough
    older = copy.deepcopy(_with_systems(save("First")))
    older["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [0x1000000000A]
    data = version(tmp_path / "versions", older, playthrough=int(pid, 16))
    vid = hashlib.sha256(data).hexdigest()
    saveindex.facts_of(data, cache_dir=cache)                 # cached by an older Savecraft:
    kept = cache / f"{vid}.json"
    held = json.loads(kept.read_text(encoding="utf-8"))
    held.pop("systems")
    kept.write_text(json.dumps(held), encoding="utf-8")       # ... without the systems
    member = SimpleNamespace(valid=True, pid=pid, vid=vid, data="v0", size_decompressed=0,
                             meta_ts=1_700_000_000)
    reader = SimpleNamespace(entries=lambda: [SimpleNamespace(id="e1", members=[member])],
                             read_file=lambda entry_id, path: data)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: reader)
    index = assets.scan([live], cache_dir=cache)
    assert [s["visited"] for s in index.systems[pid]] == [{"base": [0x1000000000A]}]
    assert [s["time"] for s in index.systems[pid]] == [member.meta_ts]     # its save time
    assert saveindex.cached_facts(vid, cache).systems is not None          # kept now


# --- the Assets page's rows ----------------------------------------------------------------------

def _live(tmp_path):
    live = tmp_path / "st_76561198000000001"
    plain = _with_systems(save("First"))
    psd = plain["BaseContext"]["PlayerStateData"]
    psd["UniverseAddress"] = {"RealityIndex": 1, "GalacticAddress": {
        "VoxelX": 10, "VoxelY": 1, "VoxelZ": 30, "SolarSystemIndex": 0x55, "PlanetIndex": 0}}
    psd["VisitedSystems"] = [VISIT, (1 << 46) | (0x55 << 32) | (30 << 20) | (1 << 12) | 10]
    psd["PreviousUniverseAddress"] = dict(psd["UniverseAddress"])
    psd["PlanetPositions"] = []
    plain["BaseContext"].setdefault("SpawnStateData", {})["LastKnownPlayerState"] = "OnFoot"
    testing.write_steam_save(live, 1, plain, name="First")
    return saveindex.read_live([live], cache_dir=tmp_path / "cache")


def test_every_system_visited_is_a_row_with_its_galaxy_glyphs_and_planets(tmp_path):
    from nms_savecraft import assets, present
    rows = {tuple(c.asset.facts["system"]): c for c in assets.system_copies(_live(tmp_path))}
    here = rows[(10, 1, 30, 0x55)]                       # where the player is: galaxy 1, named
    assert here.asset.kind == "system" and here.galaxy == 1 and here.asset.name == "Sol"
    assert here.asset.facts["planets"] == [3] and not here.asset.facts["inferred"]
    assert present.portal_glyphs(here.asset.address) == "30550101E00A"    # planet 3 visited
    older = rows[(0x6E9, 0x01, 0x140, 0x22F)]           # no word of its galaxy: carried
    assert older.galaxy == 1 and older.asset.facts["inferred"] and older.asset.facts["planets"] \
        == [2]
    card = dict(present.facts(older, None))
    assert card["Planets visited"] == "2" and "visit after it" in card["Galaxy"]
    # first seen: the save's own time, the only one here
    assert older.asset.facts["first_seen"] == older.saved_at and card["First seen"].startswith(
        "20")


def test_go_there_on_a_system_wakes_the_player_in_its_station(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import assets, travel
    from nms_savecraft.gui import actions, itemactions
    live = _live(tmp_path)
    older = next(c for c in assets.system_copies(live)
                 if tuple(c.asset.facts["system"]) == (0x6E9, 0x01, 0x140, 0x22F))
    app = SimpleNamespace(snapshot=SimpleNamespace(data=None), stale=False)
    assert itemactions.go_to_system(app, older).why == ""
    built = []
    monkeypatch.setattr(actions, "_working", lambda app: False)
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **k: built.append(build))
    actions.go_to_system(app, older)
    root = api.decode_save(next(iter(api.scan_save_dir(older.place.folder).slots.values()))
                           .newest.data_path.read_bytes()).root
    edit = built[0](root)
    assert edit.what.startswith("wake up in the space station of")
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    after = travel.here(api.parse_text(api.edit_text(text, edit.changes)), "base")
    assert after[0] == 1 and tuple(after[1]) == (0x6E9, 1, 0x140, 0x22F)
