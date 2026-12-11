"""What the player did not name shows the name the game makes up for it: a ship's, a multi-tool's
(its own seed only when its flag says so), the freighter's (seed 0x400 when its flag is not set), a
frigate's. The player's own name comes first; without the name tables (an older game data set) the
kind is shown, as before. Made-up saves; the real 7.14 tables, read only, when they are here."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import assets, gamedata, present, saveindex

from .test_copies import root_of, save, ship, tool

from .conftest import newest_build  # noqa: E402

from .gamedata_env import GAMEDATA, needs_gamedata  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL)
FREIGHTER = "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTERCAPITAL.SCENE.MBIN"


def _fleet(live):
    """Slot 1: a named ship, an unnamed one; an unnamed multi-tool whose own seed is not in
    use (its flag is false), one whose is; an unnamed freighter whose seed's flag is false;
    an unnamed Combat frigate and a Normandy."""
    loose = dict(tool("", 0x5), Seed=[False, "0x1"])               # Resource.Seed 0x5 is used
    root = save("Fleet", [loose, tool("", 0x8000000000000000)],
                [ship("Swift"), ship("", seed=0x8000000000000000)], [False, False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["CurrentFreighter"] = {"Filename": FREIGHTER, "Seed": [False, "0x77"]}
    psd["CurrentFreighterHomeSystemSeed"] = [True, "0x78"]
    psd["PlayerFreighterName"] = ""
    psd["FleetFrigates"] = [
        {"CustomName": "", "ResourceSeed": [True, "0x1"], "HomeSystemSeed": [True, "0x2"],
         "FrigateClass": {"FrigateClass": "Combat"}, "InventoryClass": {"InventoryClass": "C"},
         "Race": {"AlienRace": "Traders"}, "TotalNumberOfExpeditions": 0},
        {"CustomName": "", "ResourceSeed": [True, "0x3"], "HomeSystemSeed": [True, "0x4"],
         "FrigateClass": {"FrigateClass": "Normandy"}, "InventoryClass": {"InventoryClass": "S"},
         "Race": {"AlienRace": "Traders"}, "TotalNumberOfExpeditions": 0}]
    testing.write_steam_save(live, 1, root, name="Fleet")
    return root_of(live, 1)


def test_a_save_s_facts_keep_what_the_game_makes_names_from(tmp_path):
    root = _fleet(tmp_path / "st_76561198000000001")
    names = saveindex.root_facts(root).names
    tools = sorted(v for k, v in names.items() if "|multitool|" in k)
    assert tools == [["multitool", "0x0000000000000005"], ["multitool", "0x8000000000000000"]]
    assert names["base|freighter|None"] == ["freighter", None]           # flag false: 0x400
    assert sorted(v for k, v in names.items() if "|frigate|" in k) == [
        ["frigate", "0x0000000000000001"], ["frigate", "0x0000000000000003"]]
    assert not any("|ship|" in k for k in names)                         # its asset holds them


def test_the_cache_keeps_them_and_a_live_save_cached_without_them_is_read_again(tmp_path):
    live = tmp_path / "st_76561198000000001"
    _fleet(live)
    member = api.scan_save_dir(live).slots[1].newest
    cache = tmp_path / "cache"
    first = saveindex.member_facts(member, cache)
    assert saveindex.member_facts(member, cache).names == first.names
    (path,) = cache.glob("*.json")
    import json
    held = json.loads(path.read_text(encoding="utf-8"))
    del held["names"]                                                    # an older Savecraft's
    path.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.cached_facts(path.stem, cache).names is None        # the vault's: kept
    assert saveindex.member_facts(member, cache).names == first.names    # a live one: read again


def _copies(live, data):
    index = assets.scan([live], history=False)
    return {(c.asset.kind, c.asset.index): present.shown_name(c, data) for c in index.copies}


def test_without_name_tables_the_kind_is_shown_as_before(tmp_path):
    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    _fleet(live)
    shown = _copies(live, gamedata.GameData(build_root(tmp_path / "data"), "200"))
    assert shown[("ship", 0)] == "Swift"
    assert shown[("ship", 1)] not in ("", "The Pillar of Gravity")


@needs_gamedata
@pytest.mark.skipif(not BUILD, reason="no game data here")
def test_an_unnamed_one_shows_the_name_the_game_makes_up(tmp_path):
    from nms_savecraft import namegen
    live = tmp_path / "st_76561198000000001"
    _fleet(live)
    data = gamedata.GameData(REAL, BUILD)
    shown = _copies(live, data)
    assert shown[("ship", 0)] == "Swift"                                 # the player's first
    assert shown[("ship", 1)] == "The Pillar of Gravity"
    assert shown[("multitool", 1)] == "Arc Compressor Mark XIX"         # its own seed
    gen = namegen.of(data)
    assert shown[("multitool", 0)] == gen.multitool(0x5) != gen.multitool(0x1)  # Resource.Seed
    assert shown[("freighter", None)] == "EV-1 Kunerpent"               # 0x400
    assert shown[("frigate", 0)] == "MS-2 Kojiris"
    assert shown[("frigate", 1)] == "SSV Normandy SR1"


@needs_gamedata
@pytest.mark.skipif(not BUILD, reason="no game data here")
def test_a_galaxy_beyond_the_named_ten_has_the_game_s_name_not_a_number():
    """Galaxies 6-256 are named by the game too (namegen.galaxies)."""
    data = gamedata.GameData(REAL, BUILD)
    assert [present.galaxy_name(data, g) for g in (0, 17, 18, 255)] == [
        "Euclid", "Rerasmutul", "Isdoraijung", "Odyalutai"]


def test_a_companion_s_species_is_its_stored_name_else_made_from_its_seeds(tmp_path):
    """A companion's own name is not made up from the save, but its
    species is: the stored species name (every real companion has one, 85 of 85), else made
    from SpeciesSeed and GenusSeed (plain text or a number on real saves). The save writes
    "^" for none and "^" before a name or a game text id."""
    from .test_copies import kennel, pet
    live = tmp_path / "st_76561198000000001"
    rex = dict(pet("Rex", 1), SpeciesSeed="0x0123456789ABCDEF", GenusSeed=0x0FEDCBA987654321,
               CustomSpeciesName="^")                     # empty, as the game writes it
    fang = dict(pet("Fang", 2), SpeciesSeed="0x1", GenusSeed="0x2", CustomSpeciesName="^Wolfish")
    kennel(live, 1, [rex, fang], [True, True])
    root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
    names = saveindex.root_facts(root).names
    species = sorted(v for k, v in names.items() if "|companion|" in k)
    assert species == [  # after the time its own name is made from
        ["pet", "1700000001", "creature", "0x0123456789ABCDEF", "0x0FEDCBA987654321"],
        ["pet", "1700000002", "species", "Wolfish"]]


@needs_gamedata
@pytest.mark.skipif(not BUILD, reason="no game data here")
def test_a_companion_s_card_says_its_species(tmp_path):
    from .test_copies import kennel, pet
    live = tmp_path / "st_76561198000000001"
    rex = dict(pet("Rex", 1), SpeciesSeed="0x0123456789ABCDEF", GenusSeed="0x0FEDCBA987654321",
               CustomSpeciesName="^")
    fang = dict(pet("Fang", 2), SpeciesSeed="0x1", GenusSeed="0x2", CustomSpeciesName="^Wolfish")
    kennel(live, 1, [rex, fang], [True, True])
    data = gamedata.GameData(REAL, BUILD)
    shown = {c.asset.name: present.facts(c, data) for c in
             assets.scan([live], history=False).copies if c.asset.kind == "companion"}
    assert ("Species", "B. Hiydrourea") in shown["Rex"]
    assert ("Species", "Wolfish") in shown["Fang"]
