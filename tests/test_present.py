"""What the windows show of an asset: the game's names for types and galaxies, readable
fallbacks without game data, the copies badge, inventory names and amounts."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api

from nms_savecraft import gamedata, present
from nms_savecraft.assets import AssetIndex, Copy
from nms_savecraft.saveindex import Place

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
GOLD = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTERCLASSICGOLD.SCENE.MBIN"
GRUB = "MODELS/COMMON/WEAPONS/MULTITOOL/GRUBCANNONMULTITOOL.SCENE.MBIN"
SENTINEL = "MODELS/COMMON/SPACECRAFT/SENTINELSHIP/SENTINELSHIP_PROC.SCENE.MBIN"
TABLES = {
    "assets.ships": {
        SHIP: {"ship_class": "Fighter", "rewards": [{"name_id": None}, {"name_id": "GOLD_L"}]},
        GOLD: {"ship_class": "Fighter", "rewards": [{"name_id": "GOLD_L"}, {"name_id": "GOLD_L"}]},
        "MODELS/COMMON/SPACECRAFT/SCIENTIFIC/SCIENTIFIC_PROC.SCENE.MBIN": {
            "ship_class": "Scientific", "rewards": []},
        SENTINEL: {"ship_class": "Robot", "rewards": []}},
    "assets.ship_classes": {"Fighter": {"index": 2, "name_id": "BASESTATS_FIGHTER",
                                        "name_lower_id": "BASESTATS_FIGHTER_L"},
                            "Scientific": {"index": 3, "name_id": "BASESTATS_SCIENCE",
                                           "name_lower_id": None},
                            "Robot": {"index": 9, "name_id": "BASESTATS_ROBOTSHIP",
                                      "name_lower_id": "BASESTATS_ROBOTSHIP_L"}},
    "assets.multitools": {GRUB: {"rewards": [{"name_id": "GRUB_L"}]}},
    "assets.freighters": {"MODELS/CAPITAL.SCENE.MBIN": {"ai_model_ids": ["FREIGHTER_CAPTIAL"]}},
    "assets.vehicles": {"Buggy": {"index": 0, "name_id": "VEHICLE_BUGGY_TITLE",
                                  "name_lower_id": "VEHICLE_BUGGY_TITLE_L"}},
    "assets.galaxies": {"0": {"short_name": "Euclid"}},
    "assets.races": {"Traders": {"name_id": "TRA", "name_lower_id": "TRA_L"}},
    "text.english": {"BASESTATS_FIGHTER_L": "Fighter", "BASESTATS_SCIENCE": "EXPLORER",
                     "BASESTATS_ROBOTSHIP_L": "Salvaged",
                     "GOLD_L": "Golden Vector", "GRUB_L": "<STELLAR>Larva Cannon<>",
                     "VEHICLE_BUGGY_TITLE_L": "Roamer", "TRA_L": "The Gek", "BIO_LUSH": "Lush"},
}


def data_root(root: Path) -> Path:
    tables = {}
    for name, records in TABLES.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        tables[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.13", "base_versions": [4233]},
         "tables": tables}), encoding="utf-8")
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")


def asset(kind, model=None, index=0, name="", **kw):
    fields = dict(context="base", kind=kind, index=index, where=(), key=f"{kind}:{index}",
                  name=name, model=model, cls=None, current=None, galaxy=None, address=None,
                  facts={})
    fields.update(kw)
    return api.Asset(**fields)


@pytest.mark.parametrize("a, with_data, without", [
    (asset("ship", SHIP), "Fighter", "Ship"),                    # a model shared with a reward
    (asset("ship", GOLD), "Golden Vector", "Ship"),              # only ever the reward
    (asset("ship", "MODELS/COMMON/SPACECRAFT/SCIENTIFIC/SCIENTIFIC_PROC.SCENE.MBIN"),
     "Explorer", "Ship"),                                        # capitals in the game's text
    (asset("ship", "MODELS/UNKNOWN.SCENE.MBIN"), "Ship", "Ship"),
    (asset("ship", SENTINEL), "Salvaged/Interceptor", "Ship"),
    (asset("multitool", GRUB), "Larva Cannon", "Multi-tool"),
    (asset("freighter", "MODELS/CAPITAL.SCENE.MBIN"), "Capital freighter", "Freighter"),
    (asset("frigate", "DeepSpaceCommon"), "Deep space common", "Deep space common"),
    (asset("pilot", SHIP), "Pilot (Fighter)", "Squadron pilot"),
    (asset("pilot", SENTINEL), "Pilot (Salvaged/Interceptor)", "Squadron pilot"),
    (asset("exocraft", None, 0), "Roamer", "Exocraft"),
    (asset("companion", "BONECAT"), "Bonecat", "Bonecat"),
    (asset("base", "HomePlanetBase"), "Planet base", "Planet base"),
    (asset("location", "Spacestation"), "Space station", "Space station"),
])
def test_a_type_is_named_as_the_game_names_it_or_readably_without_data(data, a, with_data, without):
    assert present.type_name(data, a) == with_data
    assert present.type_name(None, a) == without


def test_galaxies_beyond_the_named_ten_are_numbered(data):
    assert [present.galaxy_name(data, g) for g in (0, 18, None)] == ["Euclid", "Galaxy 19", ""]
    assert present.galaxy_name(None, 0) == "Galaxy 1"


def place(slot):
    return Place(Path("st_1"), "steam", slot, "A")


def copy(slot, a, state="s1", saved=1, pid="p1"):
    return Copy(place(slot), f"Save {slot}", saved, pid, a.galaxy, a, state)


def test_the_copies_badge_counts_other_saves_and_earlier_states():
    a = asset("ship", SHIP, name="Swift")
    first, second = copy(1, a), copy(2, a, saved=2)
    alone = copy(3, asset("ship", SHIP, index=1))
    index = AssetIndex((first, second, alone), (), "read",
                       {("p1", "base", "ship", "ship:0"): {"s1", "s0", "s-1"}})
    assert present.copies_text(index, first) == "also in 1 other save  -  2 earlier in vault"
    assert present.copies_short(index, first) == "1 elsewhere, 2 earlier in vault"
    assert present.copies_text(index, alone) == present.copies_short(index, alone) == ""


def test_the_detail_rows_name_what_is_known(data):
    c = copy(4, asset("frigate", "Combat", cls="B", facts={"race": "Traders", "expeditions": 1200}))
    rows = dict(present.facts(c, data))
    assert rows["Type"] == "Combat" and rows["Class"] == "B" and rows["Crew"] == "The Gek"
    assert rows["Expeditions"] == "1,200" and rows["Lives in"] == "Save 4  [S4]"
    pet = dict(present.facts(copy(1, asset("companion", "CAT", facts={"biome": "Lush",
                                                                       "type": "Passive"})), data))
    assert (pet["Biome"], pet["Temperament"]) == ("Lush", "Passive")


@pytest.mark.parametrize("owner, field, name, expected", [
    ("exosuit", "Inventory", "", "Exosuit"),
    ("exosuit", "Inventory_TechOnly", "", "Exosuit technology"),
    ("ship", "Inventory_Cargo", "Swift", "Ship: Swift - unused cargo"),
    ("ship", "Inventory", "Swift", "Ship: Swift"),
    ("multitool", "Store", "Multi-tool", "Multi-tool"),
    ("freighter", "FreighterInventory_Cargo", "", "Freighter unused cargo"),
    ("storage", "Chest10Inventory", "", "Container 9"),     # the game counts from 0
    ("storage", "RocketLockerInventory", "", "Trade Rocket"),          # the game's name
    ("storage", "SomeNewInventory", "", "Some new"),
])
def test_inventories_are_named_for_people(owner, field, name, expected):
    assert present.inventory_label(owner, field, name) == expected


@pytest.mark.parametrize("amount, most, expected", [
    (1674, 9999, "1,674 / 9,999"), (5, None, "5"), (5, 0, "5"), (-1, 100, ""), (None, 9, ""),
    (True, 9, ""), (0.5, 1.0, "0 / 1"),
])
def test_an_amount_is_shown_against_its_limit(amount, most, expected):
    assert present.amount_text(amount, most) == expected


def test_every_kind_the_core_reads_has_a_name():
    """The core's kinds, in its order, then Savecraft's own rows (settlements
    on the Assets page; every system visited)."""
    assert tuple(present.PLURAL) == (*api.ASSET_KINDS, "settlement", "beacon", "geobay",
                                     "system")


def test_an_unknown_hashed_id_is_shown_as_its_bytes_never_as_garbage():
    hashed = bytes.fromhex("8080B7B5DD85").decode("utf-8", "surrogateescape")
    assert present.item_label(hashed + "#27988") == "8080B7B5DD85#27988"
    assert present.item_label("OXYGEN") == "OXYGEN"


# --- Location on the card: not the galaxy alone, but Location, saying where it is. Bases: the
# galaxy and coordinates; multi-tools, companions: "with you"; eggs: which inventory holds them
# ("like in ship: <name>").

#: planet 0, system 0x79, galaxy 0, Y 0x01, Z 0x56C, X 0x220: the signal booster's
#: 0A1F:0080:0D6B:0079, the portal's 0 079 01 56C 220
_ADDRESS = (0x79 << 40) | (0x01 << 24) | (0x56C << 12) | 0x220


@pytest.mark.parametrize("kind, words", [
    ("ship", "With you"), ("corvette", "With you"), ("multitool", "With you"),
    ("companion", "With you"), ("exocraft", "With you"), ("freighter", "With you"),
    ("pilot", "In your squadron"), ("frigate", "In your fleet")])
def test_a_card_says_where_a_thing_is_not_its_galaxy(data, kind, words):
    rows = dict(present.facts(copy(1, asset(kind, galaxy=0)), data))
    assert rows["Location"] == words
    assert "Galaxy" not in rows


@pytest.mark.parametrize("kind", ["base", "location"])
def test_a_base_s_location_is_its_galaxy_and_coordinates(data, kind):
    a = asset(kind, galaxy=0, address=f"0x{_ADDRESS:016X}")
    rows = dict(present.facts(copy(1, a), data))
    assert rows["Location"] == f"{present.galaxy_text(data, 0)}, coordinates 0A1F:0080:0D6B:0079"
    # never a 0 for the planet: the game shows 1 for a system too
    assert rows["Portal glyphs"] == "10790156C220"
    assert "Galaxy" not in rows and "Address" not in rows


def test_coordinates_and_glyphs_of_the_far_corners():
    """Negative voxels (the save's two's complement) and a planet."""
    corner = (3 << 52) | (0xFFF << 40) | (0x81 << 24) | (0x801 << 12) | 0x7FF
    assert present.coordinates(f"0x{corner:016X}") == "0FFE:0000:0000:0FFF"
    assert present.portal_glyphs(f"0x{corner:016X}") == "3FFF818017FF"
    assert present.coordinates("not hex") == "" and present.portal_glyphs(None) == ""


def test_an_egg_s_location_is_the_inventory_holding_it(data):
    egg = copy(1, asset("egg", "^QUAD_PET", galaxy=0))
    assert dict(present.facts(egg, data, location="Ship: Swift - cargo"))["Location"] == \
        "Ship: Swift - cargo"
    assert "Location" not in dict(present.facts(egg, data))   # not found: nothing said


def test_egg_places_come_from_the_items_of_each_save():
    """present.egg_places: (save, part, egg number) -> where its item is, named as the
    Inventories page names it; the first one found."""
    from nms_savecraft.items import Stack
    p = place(1)

    def stack(owner, index, field, item):
        return Stack(p, "Save 1", "base", owner, index, field, 0, item, "Product", 1, 1, 0, 0)
    stacks = [stack("exosuit", None, "Inventory", "EGG1"),
              stack("ship", 2, "Inventory_Cargo", "EGG3"),
              stack("exosuit", None, "Inventory", "CASING"),
              stack("storage", None, "Chest4Inventory", "EGG12")]
    owners = {(p, "base", "ship", 2): "Swift"}
    assert present.egg_places(stacks, owners) == {
        (p, "base", 1): "Exosuit", (p, "base", 3): "Ship: Swift - unused cargo",
        (p, "base", 12): "Container 3"}
    # a container's own name: names are shown everywhere
    chests = {(p, "base", "Chest4Inventory"): "Eggs"}
    assert present.egg_places(stacks, owners, chests)[(p, "base", 12)] == "Container 3 - Eggs"


def test_a_place_links_to_glyphs_had_sh(data):
    """Portal glyphs shown link directly to
    https://glyphs.had.sh/<galaxy>-<portal-addr> (the site numbers galaxies from 1, Euclid)."""
    base = copy(1, asset("base", galaxy=0, address=f"0x{_ADDRESS:016X}"))
    assert present.glyphs_url(base) == "https://glyphs.had.sh/1-10790156C220"
    far = (3 << 52) | (0x79 << 40) | (9 << 32) | (0x01 << 24) | (0x56C << 12) | 0x220
    assert present.glyphs_url(copy(1, asset("location", galaxy=9, address=f"0x{far:016X}"))) \
        == "https://glyphs.had.sh/10-30790156C220"
    assert present.glyphs_url(copy(1, asset("ship", galaxy=0))) == ""
