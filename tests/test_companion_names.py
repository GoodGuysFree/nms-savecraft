"""The names the game shows for an unnamed companion, an egg and a squadron pilot,
made up as the game makes them (unnamed companions used to show no made-up names). A
companion: its own made-up
name from its CreatureID and BirthTime, not its species. An egg, as the game shows it: its
title by CreatureID, then "<name>'s Genetic Material", the name made up from its
LastEggTime. A pilot, as the game shows it: "Pilot: <title> <word>",
from its ship's seed and its own model's race, only for an unlocked slot. Made-up saves; the
real 7.14 tables, read only, when they are here."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import assets, gamedata, namegen, present, saveindex

from .test_copies import egg, kennel, nest, pet, pilot, squadron

from .conftest import newest_build  # noqa: E402
from .gamedata_env import GAMEDATA

REAL = GAMEDATA
BUILD = newest_build(REAL) if REAL is not None else ""
NPC = "MODELS/COMMON/PLAYER/PLAYERCHARACTER/{}.SCENE.MBIN"
needs_real = pytest.mark.skipif(REAL is None or not (REAL / "sets" / BUILD / "set.json").is_file(),
                                reason="no game data here")

PET_SEED_VECTORS = [("^CAT", 1700000000, 0x15749BF8AD9AF507),
                    ("^QUAD", 1734567890, 0x689ACF10E16B1822)]
PET_GENERATOR_VECTORS = [  # seed, CreatureID, name
    (0x0000000000000001, "CAT", "Muna-Muna"), (0x00000000DEADBEEF, "CAT", "Marrowee"),
    (0x123456789ABCDEF0, "TREX", "Insecinnia"), (0x0FEDCBA987654321, "FLYINGLIZARD", "Bluy-Bluy"),
    (0x8000000000000000, "TRICERATOPS", "Obori-Obori"), (0x0000000000000001, "FIEND", "Lobekk"),
    (0x00000000DEADBEEF, "BUGFIEND", "Nasaz"), (0x0000000000000001, "QUAD_PET", "Lobekk-3I-39U-ER1"),
    (0x00000000DEADBEEF, "ROBO_PET", "Marrowee-L66/6-R"),
    (0x123456789ABCDEF0, "LANDSQUID_PET", "Insecinnia"),
]
PET_VECTORS = [  # save CreatureID, BirthTime, name
    ("^CAT", 1700000000, "Mimoz-Mimetto"), ("^TRICERATOPS", 1712345678, "Grabeve"),
    ("^FLYINGLIZARD", 1750000000, "Sawy-Sawella"), ("^FIEND", 1723456789, "Stemox"),
    ("^QUAD", 1734567890, "Vombast-D/75G-6"), ("^ROBO_PET", 1745678901, "Elephazi-LM3-OH9-7P"),
    ("^HOVER_PET", 1756789012, "Grantibso-21F/VT8-ZC3"), ("^STRIDER", 1767890123, "Bigee-Bigee"),
]
EGG_VECTORS = [  # CreatureID, LastEggTime, title, subtitle (the game's own text)
    ("^CAT", 1700000000, "COMPANION EGG", "Mimoz-Mimetto's Genetic Material"),
    ("^CAT", 0, "COMPANION EGG", "Terrazi's Genetic Material"),
    ("^FIEND", 1723456789, "WHISPERING COMPANION EGG", "Stemox's Genetic Material"),
    ("^DIPLO_PET", 1765000000, "DIPLO EGG", "Vulpasetta's Genetic Material"),
    ("^BUGFIEND", 1765000000, "GRUB COCOON", "Hybridised Genetic Remnants"),
    ("^QUAD", 1734567890, "METALLIC HATCHING UNIT", "Portable Fabrication Pod"),
    ("^SPIDERQUAD_PET", 1765000000, "CORRUPTED QUAD EGG", "Portable Fabrication Pod"),
]
PILOT_VECTORS = [  # ship seed, then Traders (Gek), Warriors (Vy'keen), Explorers (Korvax)
    (0x0000000000000001, "Hireling Orraen", "Conscript Ojiaoy", "Priest Entity Peyevoz"),
    (0x00000000DEADBEEF, "Hireling Roveri", "Ensign Regyain", "Analyst Entity Smotra"),
    (0x123456789ABCDEF0, "Envoy Gusteis", "Guard Gufanns", "Research Entity Huladon"),
    (0x0FEDCBA987654321, "Hireling Ressu", "Conscript Qajor", "Priest Entity Ryisht"),
    (0x8000000000000000, "SalesGek Apurrku", "Warrior Amsanna", "Research Entity Asukhlo"),
]
PILOT_OTHER = [(0x1, 5, "Traveller Orvush"), (0x1, 8, "Construct Ovlevi")]


@pytest.fixture(scope="module")
def real():
    if REAL is None or not (REAL / "sets" / BUILD / "set.json").is_file():
        pytest.skip("no 7.14 game data here")
    gen = namegen.of(gamedata.GameData(REAL, BUILD))
    assert gen is not None
    return gen


# --- the generators ---------------------------------------------------------------------------

@pytest.mark.parametrize("cid, t, want", PET_SEED_VECTORS)
def test_a_companion_s_name_seed_is_the_exe_s(cid, t, want):
    assert namegen.pet_seed(cid, t) == want


@pytest.mark.parametrize("path, want", [(NPC.format("NPCVYKEEN"), 1), (NPC.format("NPCROBOT_SPIDER"), 8),
                                        (NPC.format("NPCKORVAX"), 2), ("MODELS/ELSE/THING.SCENE.MBIN", None)])
def test_a_pilot_s_race_is_told_by_its_model(path, want):
    assert namegen.npc_race(path) == want


@pytest.mark.parametrize("seed, cid, want", PET_GENERATOR_VECTORS)
def test_the_companion_generator_is_the_exe_s(real, seed, cid, want):
    assert real.pet_from_seed(seed, cid) == want


@pytest.mark.parametrize("cid, t, want", PET_VECTORS)
def test_a_companion_s_name_is_the_exe_s(real, cid, t, want):
    assert real.pet(cid, t) == want


def test_a_companion_s_name_keeps_the_31_bytes_its_field_holds(real, monkeypatch):
    monkeypatch.setattr(real, "pet_from_seed", lambda seed, cid: "Ä" * 20)
    assert real.pet("^CAT", 1) == "Ä" * 15                           # 30 bytes; half a letter is cut


@pytest.mark.parametrize("cid, t, title, subtitle", EGG_VECTORS)
def test_an_egg_s_title_and_subtitle_are_the_game_s(real, cid, t, title, subtitle):
    assert real.egg_title(cid) == title
    assert real.egg_subtitle(cid, t) == subtitle


def test_an_egg_s_own_name_is_in_its_subtitle(real):
    assert real.egg_subtitle("^CAT", 1700000000, "Fluffy") == "Fluffy's Genetic Material"


@pytest.mark.parametrize("row", PILOT_VECTORS)
def test_a_pilot_s_name_is_the_exe_s(real, row):
    seed, *names = row
    for race, want in enumerate(names):
        assert real.pilot(seed, race) == want


@pytest.mark.parametrize("seed, race, want", PILOT_OTHER)
def test_a_diplomat_s_and_a_builder_s_name_are_the_exe_s(real, seed, race, want):
    assert real.pilot(seed, race) == want


def test_a_pilot_is_shown_as_the_game_labels_it(real):
    assert real.pilot_label(0x1, 2) == "Pilot: Priest Entity Peyevoz"


# --- what a save keeps for them ---------------------------------------------------------------

def _korvax(ship_seed, **more):
    p = pilot(1)
    p["NPCResource"]["Filename"] = NPC.format("NPCKORVAX")
    p["ShipResource"]["Seed"] = [True, f"0x{ship_seed:X}"]
    return dict(p, **more)


def _names(live):
    root = api.read_member(api.scan_save_dir(live).slots[1].newest).root
    return saveindex.root_facts(root).names


def test_a_save_s_facts_keep_a_companion_s_birth_time_beside_its_species(tmp_path):
    live = tmp_path / "st_76561198000000001"
    cat = dict(pet("x", 0), CustomName="", CreatureID="^CAT", BirthTime=1700000000)
    rex = dict(pet("Rex", 1), SpeciesSeed="0x1", GenusSeed="0x2", CustomSpeciesName="^")
    kennel(live, 1, [cat, rex], [True, True])
    names = _names(live)
    assert sorted(v for k, v in names.items() if "|companion|" in k) == [
        ["pet", "1700000000"], ["pet", "1700000001", "creature", "0x0000000000000001",
                                "0x0000000000000002"]]


def test_a_save_s_facts_keep_an_egg_s_last_egg_time(tmp_path):
    live = tmp_path / "st_76561198000000001"
    nest(live, 1, [dict(egg("", 0), LastEggTime=1700000000), egg("Speckled", 4)], [])
    assert sorted(v for k, v in _names(live).items() if "|egg|" in k) == [
        ["egg", "1700000000"], ["egg", "1700000104"]]


def test_a_save_s_facts_keep_a_pilot_s_ship_seed_only_for_an_unlocked_slot(tmp_path):
    live = tmp_path / "st_76561198000000001"
    squadron(live, 1, [_korvax(0x1), _korvax(0x2)], [True, False])
    assert sorted(v for k, v in _names(live).items() if "|pilot|" in k) == [
        ["pilot", "0x0000000000000001"]]


# --- what the windows show ---------------------------------------------------------------------

def _shown(live, data):
    return {(c.asset.kind, c.asset.index): present.shown_name(c, data)
            for c in assets.scan([live], history=False).copies}


@needs_real
def test_an_unnamed_companion_shows_its_own_made_up_name_and_a_named_one_its_name(tmp_path):
    live = tmp_path / "st_76561198000000001"
    cat = dict(pet("x", 0), CustomName="", CreatureID="^CAT", BirthTime=1700000000)
    kennel(live, 1, [cat, pet("Rex", 1)], [True, True])
    shown = _shown(live, gamedata.GameData(REAL, BUILD))
    assert shown[("companion", 0)] == "Mimoz-Mimetto"
    assert shown[("companion", 1)] == "Rex"


@needs_real
def test_an_unnamed_egg_shows_its_title_and_its_subtitle(tmp_path):
    live = tmp_path / "st_76561198000000001"
    cat = dict(egg("", 0), CreatureID="^CAT", LastEggTime=1700000000)
    quad = dict(egg("", 1), CreatureID="^QUAD", LastEggTime=1734567890)
    named_cat = dict(egg("Fluffy", 5), CreatureID="^CAT", LastEggTime=1700000000)
    nest(live, 1, [cat, quad, egg("Speckled", 4), named_cat], [])
    shown = _shown(live, gamedata.GameData(REAL, BUILD))
    assert shown[("egg", 0)] == "Companion Egg - Mimoz-Mimetto's Genetic Material"
    assert shown[("egg", 1)] == "Metallic Hatching Unit - Portable Fabrication Pod"
    # a named egg, as the game shows it: "Companion Egg - <renamed-name>'s
    # Genetic Material"; a quad egg's subtitle names nobody, named or not
    assert shown[("egg", 2)] == "Metallic Hatching Unit - Portable Fabrication Pod"
    assert shown[("egg", 3)] == "Companion Egg - Fluffy's Genetic Material"


@needs_real
def test_a_pilot_shows_as_the_game_labels_it_and_a_locked_slot_its_type(tmp_path):
    live = tmp_path / "st_76561198000000001"
    squadron(live, 1, [_korvax(0x1), _korvax(0x2)], [True, False])
    data = gamedata.GameData(REAL, BUILD)
    index = assets.scan([live], history=False)
    shown = {c.asset.index: present.shown_name(c, data) for c in index.copies
             if c.asset.kind == "pilot"}
    locked = next(c for c in index.copies if c.asset.kind == "pilot" and c.asset.index == 1)
    assert shown[0] == "Pilot: Priest Entity Peyevoz"
    assert shown[1] == present.type_name(data, locked.asset)


@needs_real
def test_a_companion_s_card_still_says_its_species(tmp_path):
    live = tmp_path / "st_76561198000000001"
    rex = dict(pet("", 1), CustomName="", SpeciesSeed="0x0123456789ABCDEF",
               GenusSeed="0x0FEDCBA987654321", CustomSpeciesName="^")
    kennel(live, 1, [rex], [True])
    data = gamedata.GameData(REAL, BUILD)
    (copy,) = [c for c in assets.scan([live], history=False).copies if c.asset.kind == "companion"]
    assert ("Species", "B. Hiydrourea") in present.facts(copy, data)
    assert present.shown_name(copy, data) not in ("", "B. Hiydrourea", "Quad pet")


def test_without_the_new_tables_a_companion_shows_its_type_as_before(tmp_path):
    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    kennel(live, 1, [dict(pet("x", 0), CustomName="")], [True])
    data = gamedata.GameData(build_root(tmp_path / "data"), "200")
    (copy,) = [c for c in assets.scan([live], history=False).copies if c.asset.kind == "companion"]
    assert present.shown_name(copy, data) == present.type_name(data, copy.asset)
