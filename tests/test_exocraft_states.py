"""Which exocraft a save can summon, the others marked. The save has no
"owned" flag: an exocraft can be summoned when its Geobay stands in one of the player's planet
bases; one with no Geobay was built before when it has been out (Location) or holds
something; else it was never built. Slot 4 (the cut Hovercraft) is never available. Made-up
saves."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import testing

from nms_savecraft import exocraft
from nms_savecraft.gui import pages_inventory


def _vehicle(location=0, items=()):
    slots = [{"Id": f"^{i}", "Amount": 1} for i in items]
    return {"Location": location, "Inventory": {"Slots": slots}, "Inventory_Cargo": {"Slots": []}}


def _base(kind, *objects):
    return {"BaseType": {"PersistentBaseTypes": kind},
            "Objects": [{"ObjectID": o} for o in objects]}


def _root(vehicles, bases):
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "VehicleOwnership": vehicles, "PersistentPlayerBases": bases}}})


def test_a_geobay_in_a_planet_base_makes_its_exocraft_summonable():
    root = _root([_vehicle() for _ in range(7)],
                 [_base("HomePlanetBase", "^BASE_FLAG", "^GARAGE_M", "^GARAGE_SUB"),
                  _base("FreighterBase", "^GARAGE_MECH")])       # not a planet base
    states = exocraft.states(root)
    assert states[("base", 0)] == exocraft.SUMMON            # Roamer
    assert states[("base", 5)] == exocraft.SUMMON            # Nautilon (its chamber)
    assert states[("base", 6)] == exocraft.NEVER             # its Geobay is on a freighter
    assert states[("base", 4)] == exocraft.CUT


def test_one_out_once_or_holding_something_was_built_before():
    root = _root([_vehicle(location="0x3227000093BE63"), _vehicle(items=["FUEL1"]),
                  _vehicle(), _vehicle(), _vehicle(), _vehicle(), _vehicle()], [])
    states = exocraft.states(root)
    assert states[("base", 0)] == exocraft.GONE
    assert states[("base", 1)] == exocraft.GONE
    assert states[("base", 2)] == exocraft.NEVER
    assert exocraft.NOTE[exocraft.NEVER] == "never built"
    assert exocraft.NOTE[exocraft.GONE] == "built before, Geobay gone"
    assert exocraft.NOTE.get(exocraft.SUMMON) is None


def test_the_cut_hovercraft_s_inventory_is_not_listed():
    empty = SimpleNamespace(context="base", owner="exocraft", index=4, field="Inventory",
                            valid=((0, 0),), slots=())
    assert not pages_inventory.listed(empty)
    roamer = SimpleNamespace(context="base", owner="exocraft", index=0, field="Inventory",
                             valid=((0, 0),), slots=())
    assert pages_inventory.listed(roamer)


def test_the_cut_hovercraft_s_technology_with_its_default_loadout_is_not_listed():
    """Why "Exocraft: Dragonfly" was listed: every save holds slot 4's
    default loadout (Exocraft engine and boost) in its technology inventory. It is never
    listed, whatever it holds: it was never made, and no player owns one."""
    from nms_save_vault.core import api

    def tech(*items):
        return SimpleNamespace(context="base", owner="exocraft", index=4,
                               field="Inventory_TechOnly", valid=((0, 0), (1, 0), (2, 0)),
                               slots=tuple(api.Slot(n, i, "Technology", 1, 1, n, 0, 0.0, True)
                                           for n, i in enumerate(items)))
    assert not pages_inventory.listed(tech("VEHICLE_ENGINE", "VEHICLE_BOOST"))
    assert not pages_inventory.listed(tech("VEHICLE_ENGINE"))
    assert not pages_inventory.listed(tech("VEHICLE_ENGINE", "VEHICLE_BOOST", "VEHICLE_LASER"))
    roamer = tech("VEHICLE_ENGINE", "VEHICLE_BOOST")
    assert pages_inventory.listed(SimpleNamespace(**{**vars(roamer), "index": 0}))


def test_the_grid_s_title_says_an_exocraft_is_not_owned_or_its_geobay_is_gone():
    """The title says "Exocraft: ... (not owned)" or "(geobay gone)"."""
    assert exocraft.TITLE_NOTE[exocraft.NEVER] == "not owned"
    assert exocraft.TITLE_NOTE[exocraft.GONE] == "Geobay gone"
    assert exocraft.SUMMON not in exocraft.TITLE_NOTE
    assert pages_inventory.title_note({("base", 2): exocraft.NEVER},
                                      SimpleNamespace(owner="exocraft", context="base", index=2)) \
        == " (not owned)"
    assert pages_inventory.title_note({("base", 2): exocraft.SUMMON},
                                      SimpleNamespace(owner="exocraft", context="base", index=2)) == ""
    assert pages_inventory.title_note({}, SimpleNamespace(owner="ship", context="base", index=0)) == ""
