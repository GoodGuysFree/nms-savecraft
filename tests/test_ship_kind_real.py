"""A ship's type and kind changed with the real game data (read only; skipped without it): each
type's starting technology (a Sentinel ship's Pilot Interface, a Solar ship's Vesper Sail) is
installed, a living ship's Grafted Eyes become a Phase Beam and back, and round trips come back
with the technology they had; technology the new kind cannot keep goes into its
general inventory as the archived package the game makes (an upgrade module with its seed), or
the question says it is deleted; Install technology offers what the ship's type takes. Each ship
made is put through the Problems checks and the game's install rule for its class."""
from __future__ import annotations

from collections import Counter

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, problems, shipeditor, writer
from nms_savecraft import inventory_edits as ie

from .gamedata_env import GAMEDATA
from .test_ship_editor import PSD, applied, node, plain_save, ship, wanted

GRID = [{"X": x, "Y": y} for y in range(3) for x in range(10)]


@pytest.fixture(scope="module")
def data():
    if GAMEDATA is None or not (GAMEDATA / "sets").is_dir():
        pytest.skip("no unpacked game data here")
    return gamedata.GameData(GAMEDATA, writer.newest_set(GAMEDATA).build)


def model(data, kind_type):
    return shipeditor.type_models(data)[kind_type]


def tech(item, x, y=0):
    return {"Type": {"InventoryType": "Technology"}, "Id": f"^{item}", "Amount": 100,
            "MaxAmount": 100, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


def product(item, x, y=0):
    return {"Type": {"InventoryType": "Product"}, "Id": f"^{item}", "Amount": 1,
            "MaxAmount": 10, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


ROBOT_CORES = ["LAUNCHER_ROBO", "SHIPJUMP_ROBO", "HYPERDRIVE_ROBO", "SHIPSHIELD_ROBO",
               "SHIPGUN_ROBO", "LIFESUP_ROBO"]
NORMAL_CORES = ["SHIPJUMP1", "LAUNCHER", "HYPERDRIVE", "SHIPSHIELD", "SHIPGUN1"]


def a_ship(data, kind_type, techs, general=(), marker=None, cls="S"):
    s = ship(model=model(data, kind_type), marker=marker)
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s[f]["Class"] = {"InventoryClass": cls}
    s["Inventory"]["ValidSlotIndices"] = list(GRID)
    s["Inventory_TechOnly"]["ValidSlotIndices"] = list(GRID)
    s["Inventory_TechOnly"]["Slots"] = [tech(t, i % 10, i // 10) for i, t in enumerate(techs)]
    s["Inventory"]["Slots"] = list(general)
    return testing.obfuscated(plain_save([s]))


def to_type(root, data, kind_type):
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=model(data, kind_type)), data=data)
    return applied(root, edit), edit


def techs(root, field="Inventory_TechOnly"):
    return [str(api.get(s, "Id")).lstrip("^")
            for s in api.items(node(root, *PSD, "ShipOwnership", 0, field), "Slots")
            if api.get(s, "Type", "InventoryType") == "Technology"]


def packages(root, data):
    out = []
    for s in api.items(node(root, *PSD, "ShipOwnership", 0, "Inventory"), "Slots"):
        found = ie.tech_of(str(api.get(s, "Id")).lstrip("^"),
                           api.get(s, "Type", "InventoryType"), data)
        if found is not None and found.packaged:
            out.append(found.installed_id if found.seed else found.id)
    return out


def checked(root, data):
    """The ship passes the Problems checks (no problem, only warnings) and every technology it
    holds installs on its class (the game drops any other at load)."""
    found = [p for p in problems.check(problems.Look(root, data)) if not p.warning]
    assert not found, found
    cls = ie.ship_class(data, api.get(node(root, *PSD, "ShipOwnership", 0), "Resource",
                                      "Filename"))
    rules = data.table("rules.tech_packages")["_rules"]["ship_class_categories"]
    takes = rules.get(cls) or rules["*"]
    for t in techs(root):
        rec = data.table("rules.tech_packages").get(t.split("#")[0])
        assert rec is not None and rec["category"] in takes, (t, cls)


# --- each type's own technology ----------------------------------------------------------------

def test_a_sentinel_ship_made_a_solar_ship_gets_the_vesper_sail_not_a_pressurisation_capsule(
        data):
    root = a_ship(data, "Robot", ROBOT_CORES, marker="ROBOT_SHIP")
    after, edit = to_type(root, data, "Sail")
    have = techs(after)
    assert "SOLAR_SAIL" in have
    assert "SHIP_LIFESUP" not in have and "LIFESUP_ROBO" not in have
    assert set(NORMAL_CORES) <= set(have)
    assert "Vesper Sail" in edit.ask
    checked(after, data)


def test_a_starship_made_a_sentinel_ship_gets_the_pilot_interface(data):
    root = a_ship(data, "Fighter", NORMAL_CORES)
    after, edit = to_type(root, data, "Robot")
    assert sorted(techs(after)) == sorted(ROBOT_CORES)
    assert "Pilot Interface" in edit.ask
    checked(after, data)


def test_a_fighter_made_a_solar_ship_gets_the_vesper_sail(data):
    root = a_ship(data, "Fighter", NORMAL_CORES)
    after, _edit = to_type(root, data, "Sail")
    assert techs(after) == NORMAL_CORES + ["SOLAR_SAIL"]
    checked(after, data)


def test_a_pressurisation_capsule_becomes_the_pilot_interface_once(data):
    root = a_ship(data, "Fighter", NORMAL_CORES + ["SHIP_LIFESUP"])
    after, _edit = to_type(root, data, "Robot")
    assert sorted(techs(after)) == sorted(ROBOT_CORES)
    checked(after, data)


LIVING_CORES = ["SHIPJUMP_ALIEN", "LAUNCHER_ALIEN", "WARP_ALIEN", "SHIELD_ALIEN", "SHIPGUN_ALIEN",
                "SHIPLAS_ALIEN"]


def test_a_living_ship_s_grafted_eyes_become_a_phase_beam(data):
    root = a_ship(data, "Alien", LIVING_CORES, marker="ALIEN_SHIP")
    after, _edit = to_type(root, data, "Fighter")
    assert sorted(techs(after)) == sorted(NORMAL_CORES + ["SHIPLAS1"])
    assert packages(after, data) == []
    checked(after, data)


def test_a_solar_ship_made_a_living_ship_loses_its_sail_and_keeps_one_pulse_engine(data):
    root = a_ship(data, "Sail", NORMAL_CORES + ["SOLAR_SAIL"])
    after, _edit = to_type(root, data, "Alien")
    assert sorted(techs(after)) == sorted(LIVING_CORES)
    checked(after, data)


def test_a_pilot_interface_never_becomes_a_pressurisation_capsule(data):
    root = a_ship(data, "Robot", ROBOT_CORES, marker="ROBOT_SHIP")
    for kind_type in ("Fighter", "Dropship", "Scientific", "Shuttle", "Royal", "Sail"):
        after, _edit = to_type(root, data, kind_type)
        assert "SHIP_LIFESUP" not in techs(after) and "LIFESUP_ROBO" not in techs(after)


# --- round trips: each comes back with exactly the technology it had ----------------------------

def _round_trip(data, start, via, kit, marker=None):
    root = a_ship(data, start, kit, marker=marker)
    there, _edit = to_type(root, data, via)
    checked(there, data)
    back, _edit = to_type(there, data, start)
    checked(back, data)
    return Counter(techs(there)), Counter(techs(back))


def test_living_to_starship_and_back(data):
    there, back = _round_trip(data, "Alien", "Fighter", LIVING_CORES, "ALIEN_SHIP")
    assert there == Counter(NORMAL_CORES + ["SHIPLAS1"])
    assert back == Counter(LIVING_CORES)


def test_starship_to_living_and_back(data):
    there, back = _round_trip(data, "Fighter", "Alien", NORMAL_CORES + ["SHIPLAS1"])
    assert there == Counter(LIVING_CORES)
    assert back == Counter(NORMAL_CORES + ["SHIPLAS1"])


def test_sentinel_to_living_and_back(data):
    kit = ROBOT_CORES + ["SHIPLAS1"]
    there, back = _round_trip(data, "Robot", "Alien", kit, "ROBOT_SHIP")
    assert there == Counter(LIVING_CORES)
    assert back == Counter(kit)


@pytest.mark.parametrize("start, kit, marker", [("Fighter", NORMAL_CORES, None),
                                                ("Robot", ROBOT_CORES, "ROBOT_SHIP")])
def test_a_ship_without_a_phase_beam_comes_back_from_living_with_one(data, start, kit, marker):
    """A living ship must have Grafted Eyes (a starting technology), and Grafted Eyes become a
    Phase Beam on any other kind: a living ship made from this ship and one the game made look
    the same, so the way back cannot tell them apart."""
    there, back = _round_trip(data, start, "Alien", kit, marker)
    assert there == Counter(LIVING_CORES)
    assert back == Counter(kit + ["SHIPLAS1"])


# --- what the new kind cannot keep goes packed -------------------------------------------------

SENTINEL_KIT = ROBOT_CORES + ["UT_SHIPSHOT", "UP_SSHOT4#23456", "UP_HYPX#00777", "UP_HYP3#04321"]


def test_sentinel_to_living_and_back_keeps_its_upgrade_modules(data):
    root = a_ship(data, "Robot", SENTINEL_KIT, marker="ROBOT_SHIP")
    living, edit = to_type(root, data, "Alien")
    # the shotgun upgrades and the X-class hyperdrive module have no living kind: packed, each
    # module with its seed; the class 3 hyperdrive module has its living twin, its seed kept
    assert sorted(packages(living, data)) == ["UP_HYPX#00777", "UP_SSHOT4#23456", "UT_SHIPSHOT"]
    assert "UA_HYP3#04321" in techs(living)
    assert "general inventory" in edit.ask
    checked(living, data)
    back, _edit = to_type(living, data, "Robot")
    assert sorted(packages(back, data)) == ["UP_HYPX#00777", "UP_SSHOT4#23456", "UT_SHIPSHOT"]
    # its technology as it was, and the living ship's Grafted Eyes as a Phase Beam
    assert sorted(techs(back)) == sorted(ROBOT_CORES + ["UP_HYP3#04321", "SHIPLAS1"])
    checked(back, data)


def test_no_room_in_the_general_inventory_is_said_before_it_is_applied(data):
    full = [product("FUEL1", i % 10, i // 10) for i in range(29)]       # one cell free
    root = a_ship(data, "Robot", SENTINEL_KIT, general=full, marker="ROBOT_SHIP")
    living, edit = to_type(root, data, "Alien")
    assert len(packages(living, data)) == 1
    assert "No room in its general inventory for" in edit.ask
    # what finds no room is deleted, and the question says so (not a soft "left out")
    assert "deleted" in edit.ask and "left out" not in edit.ask, edit.ask
    checked(living, data)


# --- Install technology on a Fabricator ship ----------------------------------------------------

def test_a_fabricator_ship_is_offered_its_type_s_upgrades(data):
    root = a_ship(data, "Fighter", NORMAL_CORES + ["UP_S_SHL3#00042"])
    inv = ie.inventory(root, PSD + ("ShipOwnership", 0, "Inventory_TechOnly"))
    cls = ie.ship_class(data, ie.model_of(root, inv))
    offered = {t for t, _n in ie.installable(inv, data, ship_class_=cls)}
    assert {"SHIPLAS1", "UT_SHIPSHOT", "HDRIVEBOOST1"} <= offered
    assert not offered & {"LIFESUP_ROBO", "SHIPLAS_ALIEN"}
    # install itself checks the same list
    edit = ie.install(root, inv.where, "SHIPLAS1", 9, 2, data)
    assert edit.changes


def test_a_sentinel_ship_is_offered_its_own_kind_s_technology(data):
    root = a_ship(data, "Robot", [c for c in ROBOT_CORES if c != "LIFESUP_ROBO"],
                  marker="ROBOT_SHIP")
    inv = ie.inventory(root, PSD + ("ShipOwnership", 0, "Inventory_TechOnly"))
    offered = {t for t, _n in ie.installable(inv, data, ship_class_="Robot")}
    assert "SHIPLAS1" in offered
    assert not offered & {"SHIP_LIFESUP", "SOLAR_SAIL", "SHIPLAS_ALIEN"}
