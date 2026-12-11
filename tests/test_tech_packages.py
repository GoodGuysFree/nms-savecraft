"""Archived technology packages and generated upgrade-module names, as the game shows them, and
what the game lets an owner install."""
from __future__ import annotations

from dataclasses import replace

import pytest
from nms_save_vault.core import api

from nms_savecraft import gamedata, modnames
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

from .test_gamedata import _one_set

GOLD = bytes.fromhex("80808D09268D").decode("utf-8", "surrogateescape")     # T_SHIP_GOLD
JET = bytes.fromhex("80802E91ED3D").decode("utf-8", "surrogateescape")      # UP_JET3
ALIEN = bytes.fromhex("8080AAAAAAAA").decode("utf-8", "surrogateescape")    # A_HDRIVE (made up)
LOST = bytes.fromhex("8080BBBBBBBB").decode("utf-8", "surrogateescape")     # no table has it
PACK_TEXT = {"UP_TECH_PACK_NAME_L": "%NAME% Package", "UP_TECH_PACK_SUB": "Archived Technology Package",
             "UP_TECH_PACK_ALIEN_NAME_L": "%NAME% Node", "UP_TECH_PACK_ALIEN_SUB": "Genetic Repository"}
#: The name parts of the jetpack stem checked here, and the formats.
NAME_TEXT = {"UP_NAME_FORMAT": "%ADJECTIVE% %COMPONENT%", "UP_JETBOOST_COMP_7": "Turbine",
             "UP_JETBOOST_EPIC_ADJ_3": "Multi-Tube", "UI_JETPACK_NAME_CORE_L": "Movement System"}


def _data(tmp_path, texts=None):
    return _one_set(tmp_path, {
        "items.technology": {
            "T_SHIP_GOLD": {"game": {"NameLower": "GOLD_L", "Category": "Ship"}, "icon": "gold"},
            "A_HDRIVE": {"game": {"NameLower": "AHD_L", "Category": "AlienShip"}, "icon": None},
            "JET1": {"game": {"NameLower": "JET1_L", "Category": "Suit"}, "icon": "jet"}},
        "items.proctech": {
            "UP_JET3": {"game": {"Name": "UP_JETBOOST", "NameLower": "UI_JETPACK_NAME_CORE_L",
                                 "Quality": "Epic", "Group": "UI_JETPACK_NAME_CORE_L",
                                 "Template": "JET1"}, "icon": None}},
        "items.hashed": {"80808D09268D": {"matches": [{"table": "items.technology", "id": "T_SHIP_GOLD"}]},
                         "80802E91ED3D": {"matches": [{"table": "items.proctech", "id": "UP_JET3"}]},
                         "8080AAAAAAAA": {"matches": [{"table": "items.technology", "id": "A_HDRIVE"}]}},
        "text.english": {"GOLD_L": "Golden Starship Trail", "AHD_L": "Crimson Core",
                         "JET1_L": "Jetpack", **PACK_TEXT, **(NAME_TEXT if texts is None else texts)}})


# --- a package's name, subtitle, badge and icon ------------------------------------------------

def test_a_technology_in_a_product_slot_is_its_package(tmp_path):
    found = _data(tmp_path).item(GOLD, "Product")
    assert (found.id, found.name, found.subtitle) == (
        "T_SHIP_GOLD", "Golden Starship Trail Package", "Archived Technology Package")
    assert found.cls is None                                # a package shows no class badge
    assert found.icon is None or found.icon.name == "gold.png"


def test_the_same_technology_installed_is_named_as_itself(tmp_path):
    found = _data(tmp_path).item(GOLD, "Technology")
    assert (found.name, found.subtitle) == ("Golden Starship Trail", "")


def test_a_living_ship_s_technology_is_a_node(tmp_path):
    found = _data(tmp_path).item(ALIEN, "Product")
    assert (found.name, found.subtitle) == ("Crimson Core Node", "Genetic Repository")


def test_an_upgrade_module_s_package_has_its_generated_name(tmp_path):
    """A real save's UP_JET3 #2748: "Multi-Tube Turbine Package" in game."""
    found = _data(tmp_path).item(JET + "#2748", "Product")
    assert (found.name, found.seed) == ("Multi-Tube Turbine Package", 2748)


def test_an_upgrade_module_s_package_keeps_its_class_badge(tmp_path):
    """In game, the UP_SMG4 package shows its S in the grid; the normal
    technology packages beside it show none."""
    data = _data(tmp_path)
    assert data.item(JET + "#2748", "Product").cls == "A"                 # Epic
    assert data.item(GOLD, "Product").cls is None


def test_without_the_name_parts_a_module_s_package_has_its_group_s_name(tmp_path):
    found = _data(tmp_path, texts={"UI_JETPACK_NAME_CORE_L": "Movement System"}).item(
        JET + "#2748", "Product")
    assert found.name == "Movement System Package"


# --- generated upgrade-module names ----------------------------------------------------------

def test_the_response_s_check_seed_gives_its_component_and_adjective():
    assert modnames.parts("UP_JETBOOST", "Epic", 2748) == (
        "UP_NAME_FORMAT", (("%ADJECTIVE%", "UP_JETBOOST_EPIC_ADJ_3"),
                           ("%COMPONENT%", "UP_JETBOOST_COMP_7")))


@pytest.mark.parametrize("stem, quality, seed, ids", [
    ("UP_JETBOOST", "Legendary", 83884, {"UP_JETBOOST_COMP_4", "UP_JETBOOST_SCLASS_ADJ_4"}),
    ("UP_PULSEDRIVE", "Illegal", 41763, {"UP_PULSEDRIVE_COMP_6", "UP_PULSEDRIVE_RARE_ADJ_3",
                                         "UP_TECH_ILLEGAL_ADJ_12"}),
    ("UP_SENTSUIT", "Sentinel", 49684, {"UP_TECH_SENT_ADJ_11", "UP_SENTSUIT_NOUN_4"}),
    ("UP_X", "Robot", 96471, {"UP_TECH_ROBO_ADJ_14", "UP_TECH_ROBO_NOUN_15"}),
    ("UP_SHIPSHIELD", "SeaTrash", 23144, {"UP_SHIPSHIELD_COMP_3", "UP_TECH_SALTY_ADJ_8"}),
])
def test_generated_name_parts_of_modules_from_real_saves(stem, quality, seed, ids):
    """The name parts the game gives for modules seen in real saves."""
    assert {text_id for _p, text_id in modnames.parts(stem, quality, seed)[1]} == ids


def test_an_installed_module_has_its_generated_name(tmp_path):
    found = _data(tmp_path).item("UP_JET3#2748", "Technology")
    assert found.name == "Multi-Tube Turbine" and found.cls == "A"


def test_a_module_without_a_seed_or_its_texts_keeps_its_group_s_name(tmp_path):
    assert _data(tmp_path).item("UP_JET3", "Technology").name == "Movement System"
    older = _data(tmp_path / "older", texts={"UI_JETPACK_NAME_CORE_L": "Movement System"})
    assert older.item("UP_JET3#2748", "Technology").name == "Movement System"


def test_a_part_the_data_has_no_text_for_shows_its_bare_id_as_the_game_does():
    texts = {"UP_NAME_FORMAT": "%ADJECTIVE% %COMPONENT%", "UP_JETBOOST_COMP_7": "Turbine"}
    assert modnames.name("UP_JETBOOST", "Epic", 2748, texts.get) == \
        "UP_JETBOOST_EPIC_ADJ_3 Turbine"


@pytest.mark.parametrize("quality, form, keys", [
    ("Normal", "UP_NAME_FORMAT", ("UP_X_COMMON_ADJ_", "UP_X_COMP_")),
    ("Rare", "UP_NAME_FORMAT", ("UP_X_RARE_ADJ_", "UP_X_COMP_")),
    ("Legendary", "UP_NAME_FORMAT", ("UP_X_SCLASS_ADJ_", "UP_X_COMP_")),
    ("Illegal", "UI_ILLEGAL_TECH_FORMAT", ("UP_TECH_ILLEGAL_ADJ_", "UP_X_RARE_ADJ_", "UP_X_COMP_")),
    ("Sentinel", "UI_SENTINEL_TECH_FORMAT", ("UP_TECH_SENT_ADJ_", "UP_X_NOUN_")),
    ("Robot", "UI_BUILDER_TECH_FORMAT", ("UP_TECH_ROBO_ADJ_", "UP_TECH_ROBO_NOUN_")),
    ("SeaTrash", "UI_SALTY_TECH_FORMAT", ("UP_TECH_SALTY_ADJ_", "UP_X_COMP_")),
])
def test_each_quality_draws_its_own_parts_in_the_game_s_ranges(quality, form, keys):
    most = {"COMP": 10, "ADJ": 5, "ILLEGAL": 15, "SENT": 20, "NOUN": 20, "ROBO_ADJ": 20,
            "ROBO_NOUN": 34, "SALTY": 12}
    for seed in range(200):
        got_form, parts = modnames.parts("UP_X", quality, seed)
        assert got_form == form
        ids = [text_id for _place, text_id in parts]
        assert sorted(i.rstrip("0123456789") for i in ids) == sorted(keys)
        for text_id in ids:
            n = int(text_id.rsplit("_", 1)[1])
            kind = ("ROBO_NOUN" if "ROBO_NOUN" in text_id else "ROBO_ADJ" if "ROBO_ADJ" in text_id
                    else "ILLEGAL" if "ILLEGAL" in text_id else "SENT" if "SENT_ADJ" in text_id
                    else "SALTY" if "SALTY" in text_id else "NOUN" if "NOUN" in text_id
                    else "COMP" if "COMP" in text_id else "ADJ")
            assert 1 <= n <= most[kind], (quality, seed, text_id)


def test_an_illegal_module_s_name_wraps_the_plain_one():
    texts = {"UI_ILLEGAL_TECH_FORMAT": "%ILLEGAL% %TECHNAME%", "UP_NAME_FORMAT": "%ADJECTIVE% %COMPONENT%"}
    form, parts = modnames.parts("UP_X", "Illegal", 7)
    ids = dict(parts)
    texts.update({ids["%ILLEGAL%"]: "Forbidden", ids["%ADJECTIVE%"]: "Bright",
                  ids["%COMPONENT%"]: "Coil"})
    assert modnames.name("UP_X", "Illegal", 7, texts.get) == "Forbidden Bright Coil"


@pytest.mark.parametrize("quality, seed", [("Odd", 1), ("Epic", -1), ("Epic", 1 << 70), (None, 3)])
def test_an_odd_quality_or_seed_gives_no_name(quality, seed):
    assert modnames.name("UP_X", quality, seed, {}.get) is None


# --- a package may be duplicated --------------------------------------------------------------

def _slot(item, kind="Product"):
    return api.Slot(0, item, kind, 1, 1, 0, 0, 0.0, True)


def test_a_package_may_be_duplicated(tmp_path):
    data = _data(tmp_path)
    ie._twice_refused(_slot(GOLD), data)                    # refuses nothing
    ie._twice_refused(_slot(JET + "#2748"), data)


def test_an_id_that_is_not_text_and_resolves_nowhere_is_still_refused(tmp_path):
    with pytest.raises(EditError, match="not text"):
        ie._twice_refused(_slot(LOST), _data(tmp_path))


# --- what an owner may install -----------------------------------------------------------------

class _Tech:
    """Game data with technology of the exosuit's kind (Suit), the variants that count as one,
    and a procedural one."""

    TECH = {t: {"game": {"Category": "Suit", "ChargeAmount": 10, "Requirements": [{"ID": "X"}],
                         **({"Procedural": True} if t == "T_PROC" else {})}}
            for t in ("SHIELD", "LAUNCHER", "LAUNCHER_SPEC", "HYPERDRIVE", "HYPERDRIVE_SPEC",
                      "SHIPJUMP1", "SHIPJUMP_SPEC", "T_PROC")}

    def table(self, name):
        return self.TECH if name == "items.technology" else {}

    def item(self, raw, kind=None):
        return type("I", (), {"name": raw.title()})()


def _inv(field, *items):
    return api.Inventory("base", "exosuit", None, field,
                         ("BaseContext", "PlayerStateData", field), 8, 2,
                         tuple((x, 0) for x in range(8)), (), "C", None,
                         tuple(api.Slot(n, i, "Technology", 1, 1, n, 0, 0.0, True)
                               for n, i in enumerate(items)))


def test_a_technology_on_the_owner_s_other_inventory_is_not_offered_again():
    tech, general = _inv("Inventory_TechOnly"), _inv("Inventory", "SHIELD")
    assert "SHIELD" in {t for t, _n in ie.installable(tech, _Tech())}
    assert "SHIELD" not in {t for t, _n in ie.installable(tech, _Tech(), pair=(general,))}


@pytest.mark.parametrize("held, same", [("LAUNCHER_SPEC", "LAUNCHER"), ("HYPERDRIVE", "HYPERDRIVE_SPEC"),
                                        ("SHIPJUMP_SPEC", "SHIPJUMP1")])
def test_a_variant_counts_as_its_technology(held, same):
    offered = {t for t, _n in ie.installable(_inv("Inventory_TechOnly", held), _Tech())}
    assert same not in offered and held not in offered


def test_a_procedural_technology_may_be_installed_again():
    offered = {t for t, _n in ie.installable(_inv("Inventory_TechOnly", "T_PROC"), _Tech())}
    assert "T_PROC" in offered


def test_the_owner_s_pair_is_its_general_and_technology_inventories():
    tech, general, cargo = _inv("Inventory_TechOnly"), _inv("Inventory"), _inv("Inventory_Cargo")
    other = api.Inventory("base", "ship", 0, "Inventory", ("x",), 1, 1, (), (), "C", None, ())
    assert ie.owner_pair(tech, [tech, general, cargo, other]) == (general,)
    freighter = api.Inventory("base", "freighter", None, "FreighterInventory_TechOnly", ("f",),
                              1, 1, (), (), "C", None, ())
    hold = api.Inventory("base", "freighter", None, "FreighterInventory", ("g",), 1, 1, (), (),
                         "C", None, ())
    assert ie.owner_pair(freighter, [freighter, hold]) == (hold,)


# --- 1: more than 3 modules of one group --------------------------------------------------------

def test_more_than_three_modules_of_one_group_are_told(tmp_path):
    data = _data(tmp_path)
    four = api.Inventory("base", "exosuit", None, "Inventory_TechOnly", ("t",), 8, 1,
                         tuple((x, 0) for x in range(8)), (), "C", None,
                         tuple(api.Slot(n, f"UP_JET3#{n}", "Technology", 1, 1, n, 0, 0.0, True)
                               for n in range(4)))
    assert ie.over_group_limit([four], data) == [("Movement System", 4)]
    assert ie.over_group_limit([replace(four, slots=four.slots[:3])], data) == []
    assert ie.over_group_limit([replace(four, slots=four.slots[:2]),
                                replace(four, field="Inventory", slots=four.slots[2:])],
                               data) == [("Movement System", 4)]        # one owner's pair


# --- a package's icon: by its technology's stat (rules.tech_package_icons) -------------------------

def test_a_package_shows_the_icon_its_technology_s_stat_names(tmp_path):
    data = _one_set(tmp_path, {
        "items.technology": {"T_SHIP_GOLD": {"game": {"NameLower": "G", "BaseStat": "Ship_Trail"},
                                             "icon": "gold"},
                             "JET1": {"game": {"NameLower": "J", "BaseStat": "Suit_Jetpack"},
                                      "icon": "jet"}},
        "items.proctech": {"UP_JET3": {"game": {"Name": "UP_JETBOOST", "NameLower": "M",
                                                "Quality": "Epic", "Template": "JET1"}}},
        "items.hashed": {"80808D09268D": {"matches": [{"table": "items.technology", "id": "T_SHIP_GOLD"}]},
                         "80802E91ED3D": {"matches": [{"table": "items.proctech", "id": "UP_JET3"}]}},
        "rules.tech_package_icons": {"Ship_Trail": {"icon": "box_trail"},
                                     "Suit_Jetpack": {"icon": "box_jet"}},
        "text.english": PACK_TEXT})
    (data.root / "icons" / "128").mkdir(parents=True, exist_ok=True)
    for name in ("gold", "jet", "box_trail", "box_jet"):
        (data.root / "icons" / "128" / f"{name}.png").write_bytes(b"png")
    assert data.item(GOLD, "Product").icon.name == "box_trail.png"
    assert data.item(JET + "#2748", "Product").icon.name == "box_jet.png"
    assert data.item(GOLD, "Technology").icon.name == "gold.png"      # installed: its own


from .conftest import newest_build  # noqa: E402

from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL) if REAL is not None else ""


@pytest.mark.skipif(not BUILD or not (REAL / "sets" / BUILD).is_dir(),
                    reason="no game data here")
def test_real_save_packages_are_named_as_the_game_names_them():
    data = gamedata.GameData(REAL, BUILD)
    named = {raw: data.item(raw, "Product").name for raw in (
        bytes.fromhex("8080984DF721").decode("utf-8", "surrogateescape"),
        bytes.fromhex("8088E17CB954").decode("utf-8", "surrogateescape"), GOLD)}
    assert sorted(named.values()) == ["Golden Starship Trail Package",
                                      "Sub-Light Amplifier Package", "Teleport Receiver Package"]


@pytest.mark.skipif(not BUILD or not (REAL / "sets" / BUILD).is_dir(),
                    reason="no game data here")
@pytest.mark.parametrize("raw, expected", [
    ("UP_JET3#2748", "Multi-Tube Turbine"),                 # seen in game
    ("UP_JET4#83884", "Perfect Igniter"),
    ("UP_PULSEX#41763", "Reverse-Engineered Upgraded Hydrogen Dynamo"),
    ("UP_SNSUIT#49684", "Extinguished Regulator"),
    ("UP_RBSUIT#96471", "Improvised Stasis Tank"),
    ("UP_S_SHL0#23144", "Waterlogged Armour"),
    ("UP_COLD2#9392", "Kinetic Insulation"),
    ("UP_PULSE1#89166", "Tuned Hydrogen Dynamo"),
    ("UP_RAD1#44918", "Particulate Neutron Sink"),
])
def test_real_upgrade_modules_have_the_names_the_game_gives(raw, expected):
    """nmsdata 1.8.0 carries the name parts; the game gives these names."""
    data = gamedata.GameData(REAL, BUILD)
    if not data.table("rules.proctech_names"):
        pytest.skip("game data older than 1.8.0")
    assert data.item(raw, "Technology").name == expected


@pytest.mark.skipif(not BUILD or not (REAL / "sets" / BUILD).is_dir(),
                    reason="no game data here")
def test_a_real_module_package_has_its_generated_name_and_a_package_icon():
    data = gamedata.GameData(REAL, BUILD)
    if not data.table("rules.proctech_names"):
        pytest.skip("game data older than 1.8.0")
    found = data.item(JET + "#2748", "Product")
    assert found.name == "Multi-Tube Turbine Package" and found.cls == "A"
    assert found.icon is not None


class _ShipTech:
    """A Fabricator ship's data: its cores (Ship), a blueprint upgrade (AllShipsExceptAlien), a
    Sentinel ship's core (RobotShip) and the install rule by ship class."""

    TECH = {t: {"game": {"Category": c, "ChargeAmount": 10, "Requirements": [{"ID": "X"}]}}
            for t, c in (("HYPERDRIVE", "Ship"), ("SHIP_LIFESUP", "Ship"),
                         ("SHIPLAS1", "AllShipsExceptAlien"), ("LIFESUP_ROBO", "RobotShip"))}
    RULES = {"ship_class_categories": {"*": ["Ship", "AllShipsExceptAlien", "AllShips"],
                                       "Robot": ["RobotShip", "AllShipsExceptAlien", "AllShips"]}}

    def table(self, name):
        return self.TECH if name == "items.technology" else \
            {"_rules": self.RULES} if name == "rules.tech_packages" else {}

    def item(self, raw, kind=None):
        return type("I", (), {"name": raw.title()})()


def test_a_ship_is_offered_what_its_class_takes_not_only_the_kinds_it_holds():
    """A Fabricator ship holds only its cores (Ship): its blueprint upgrades were never offered,
    only the Pressurisation Capsule and the Vesper Sail."""
    tech = api.Inventory("base", "ship", 0, "Inventory_TechOnly", ("x",), 8, 2,
                         tuple((x, 0) for x in range(8)), (), "C", None,
                         (api.Slot(0, "HYPERDRIVE", "Technology", 1, 1, 0, 0, 0.0, True),))
    assert {t for t, _n in ie.installable(tech, _ShipTech())} == {"SHIP_LIFESUP"}
    assert {t for t, _n in ie.installable(tech, _ShipTech(), ship_class_="Fighter")} == {
        "SHIP_LIFESUP", "SHIPLAS1"}
    assert {t for t, _n in ie.installable(tech, _ShipTech(), ship_class_="Robot")} == {
        "SHIPLAS1", "LIFESUP_ROBO"}
