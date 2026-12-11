"""What the game does with an exocraft's edits, and what Savecraft offers for it: no slot opening
(the game closes them again), technology installed by what each exocraft accepts, and no making
one the save cannot summon the current exocraft. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, exocraft
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError


def _vehicle(location=0):
    grid = {"Slots": [], "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(4)],
            "Class": {"InventoryClass": "C"}, "Width": 10, "Height": 5, "SpecialSlots": [],
            "StackSizeGroup": {"InventoryStackSizeGroup": "Vehicle"}}
    tech = dict(grid, StackSizeGroup={"InventoryStackSizeGroup": "VehicleTech"})
    return {"Location": location, "Inventory": grid, "Inventory_TechOnly": tech,
            "Inventory_Cargo": {"Slots": [], "ValidSlotIndices": [], "Width": 0, "Height": 0}}


def _root(bases=(), primary=0, out=(), holding=()):
    vehicles = [_vehicle("0x3227" if i in out else 0) for i in range(7)]
    for i in holding:
        vehicles[i]["Inventory"]["Slots"].append({
            "Type": {"InventoryType": "Substance"}, "Id": "^FUEL1", "Amount": 1, "MaxAmount": 250,
            "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
            "Index": {"X": 0, "Y": 0}})
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "VehicleOwnership": vehicles, "PrimaryVehicle": primary,
        "PersistentPlayerBases": [{"BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
                                   "Objects": [{"ObjectID": o} for o in bases]}]}}})


def _where(index, field="Inventory"):
    return ("BaseContext", "PlayerStateData", "VehicleOwnership", index, field)


class _Data:
    """Game data in which the Roamer's inventory could grow to 10 x 5 (it never does)."""

    def table(self, name):
        if name == "assets.vehicles":
            return {"Buggy": {"index": 0}}
        if name == "rules.inventory_limits":
            return {"Vehicle.Buggy.Inventory": {"confidence": "confirmed", "max_width": 10,
                                                "max_height": 5, "max_slots": 50}}
        return {}


def test_an_exocraft_s_slots_are_never_offered_to_open():
    """The game rebuilds an exocraft's grid from its type every time it loads: a slot opened would
    be closed again."""
    root = _root()
    roamer = ie.inventory(root, _where(0))
    assert ie.limits(roamer, _Data()) is not None        # the data would allow more...
    assert ie.closed_slots(roamer, _Data()) == []         # ...but none is offered
    for wanted in (None, [(5, 0)]):
        with pytest.raises(EditError, match="by its type each time"):
            ie.open_slots(root, _where(0), wanted, _Data())


def _tech(category, charge=5):
    return {"game": {"Category": category, "ChargeAmount": charge,
                     "Requirements": [{"ID": "FERRITE"}]}}


class _TechData:
    TECH = {"VEHICLE_BOOST": _tech("Exocraft"), "EXO_RECHARGE": _tech("AllVehicles"),
            "EXO_REFINER": _tech("Colossus"), "SUB_GUN": _tech("Submarine"),
            "MECH_GUN": _tech("Mech"), "SHIP_GUN": _tech("Ship"), "JET": _tech("Suit")}

    def table(self, name):
        return self.TECH if name == "items.technology" else {}

    def item(self, raw, kind=None):
        return type("I", (), {"name": raw.title()})()


def _offered(index, holds=()):
    slots = tuple(api.Slot(n, t, "Technology", 5, 5, n, 0, 0.0, True) for n, t in enumerate(holds))
    tech = api.Inventory("base", "exocraft", index, "Inventory_TechOnly", (), 10, 3,
                         tuple((x, 0) for x in range(10)), (), "C", None, slots)
    return {t for t, _n in ie.installable(tech, _TechData())}


@pytest.mark.parametrize("index, accepted", [
    (0, {"VEHICLE_BOOST", "EXO_RECHARGE"}),                      # Roamer
    (1, {"VEHICLE_BOOST", "EXO_RECHARGE"}),                      # Nomad
    (2, {"VEHICLE_BOOST", "EXO_RECHARGE", "EXO_REFINER"}),       # Colossus
    (3, {"VEHICLE_BOOST", "EXO_RECHARGE"}),                      # Pilgrim
    (5, {"SUB_GUN", "EXO_RECHARGE"}),                            # Nautilon
    (6, {"MECH_GUN", "EXO_RECHARGE"}),                           # Minotaur
])
def test_each_exocraft_is_offered_the_technology_the_game_lets_it_keep(index, accepted):
    """The game drops on load a technology whose Category the exocraft does
    not accept, so only those it accepts are offered, even to an empty one."""
    assert _offered(index) == accepted


def test_what_an_exocraft_holds_already_adds_nothing_the_game_would_drop():
    assert _offered(6, holds=("SHIP_GUN",)) == {"MECH_GUN", "EXO_RECHARGE"}


def test_a_technology_the_exocraft_does_not_accept_is_refused():
    root = _root()
    with pytest.raises(EditError, match="cannot be installed"):
        ie.install(root, _where(5, "Inventory_TechOnly"), "VEHICLE_BOOST", 4, 0, _TechData())


def _exocraft(root, index):
    return next(a for a in api.assets_of(root) if a.kind == "exocraft" and a.index == index)


def test_an_exocraft_the_save_cannot_summon_is_never_made_the_current_one():
    """Refused. Built before with its Geobay gone, or the cut Hovercraft: there would be
    nothing to summon. One never built is no asset of the save: nothing
    offers it."""
    root = _root(bases=("^GARAGE_M",), primary=0, out=(2,), holding=(0, 4))
    states = exocraft.states(root)
    assert (states[("base", 1)], states[("base", 2)], states[("base", 4)]) == (
        exocraft.NEVER, exocraft.GONE, exocraft.CUT)
    for index, why in ((2, "Geobay gone"), (4, "never available")):
        with pytest.raises(EditError, match=why):
            edits.make_current(root, _exocraft(root, index))
    assert not any(a.kind == "exocraft" and a.index == 1 for a in api.assets_of(root))


def test_one_it_can_summon_is_made_the_current_one():
    root = _root(bases=("^GARAGE_M", "^GARAGE_S"), primary=0, holding=(0, 1))
    edit = edits.make_current(root, _exocraft(root, 1))
    assert "current exocraft" in edit.what


# --- any exocraft by its place in the list (a click explains the refusal): the Inventories page
# offers every exocraft not in use, built or not ---------------------------------------------------

def test_an_exocraft_is_made_current_by_its_place_when_the_save_can_summon_it():
    root = _root(bases=("^GARAGE_M", "^GARAGE_S"), primary=0)       # the Nomad: no asset yet
    edit = edits.make_vehicle_current(root, "base", 1)
    (change,) = edit.changes
    assert change.where[-1] == "PrimaryVehicle" and change.raw == b"1"
    assert edit.what == "make exocraft #2 the current exocraft"


@pytest.mark.parametrize("index, why", [
    (0, "in use already"), (1, "never built"), (2, "Geobay gone"), (4, "never available")])
def test_one_it_cannot_summon_or_in_use_already_is_refused_with_why(index, why):
    root = _root(bases=("^GARAGE_M",), primary=0, out=(2,))
    with pytest.raises(EditError, match=why):
        edits.make_vehicle_current(root, "base", index)


def test_which_exocraft_is_in_use_is_read_from_the_save():
    assert exocraft.primary(_root(primary=5)) == {"base": 5}
