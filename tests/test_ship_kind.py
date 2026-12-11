"""A starship to a living or Sentinel ship and back (nmsdata 1.28.0
rules.ship_kind_tech): the empty look, the new type's full stat roll with its
kind marker, every technology and module through its rule for the new kind (keep, swap,
swap_nearest, remove, remove_damaged), a living ship S class only; the question says what is
swapped and removed. Made-up saves and game data in temp folders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, shipeditor, shipkind, upgrades
from nms_savecraft.edits import EditError

from .test_ship_editor import FIGHTER, PSD, _rows, applied, node, plain_save, ship, wanted

BIOSHIP = "MODELS/COMMON/SPACECRAFT/BIOSHIP/BIOSHIP_PROC.SCENE.MBIN"
SENTINEL = "MODELS/COMMON/SPACECRAFT/SENTINELSHIP/SENTINELSHIP_PROC.SCENE.MBIN"
FIGHTER_S = [("SHIP_DAMAGE", 70.0, 90.0), ("SHIP_SHIELD", 24.0, 38.0),
             ("SHIP_HYPERDRIVE", 0.0, 0.0), ("SHIP_AGILE", 35.0, 45.0)]
ALIEN_S = [("SHIP_DAMAGE", 50.0, 75.0), ("SHIP_SHIELD", 15.0, 38.0),
           ("SHIP_HYPERDRIVE", 75.0, 95.0), ("ALIEN_SHIP", 1.0, 1.0), ("SHIP_AGILE", 10.0, 15.0)]
ROBOT_S = [("SHIP_DAMAGE", 60.0, 80.0), ("SHIP_SHIELD", 20.0, 35.0),
           ("SHIP_HYPERDRIVE", 5.0, 10.0), ("SHIP_AGILE", 40.0, 50.0), ("ROBOT_SHIP", 1.0, 1.0)]


def _to(normal, living, robot):
    def one(v):
        rule, _, new = v.partition(":")
        return {"rule": rule, "id": new or None}
    return {"normal": one(normal), "living": one(living), "robot": one(robot)}


def _rec(to, most=100, procedural=False, damaged=False, core=False):
    return {"to": to, "max_amount": most, "procedural": procedural, "damaged_slot": damaged,
            "core": core}


KIND_TECH = {
    "SHIPJUMP1": _rec(_to("keep:SHIPJUMP1", "swap:SHIPJUMP_ALIEN", "swap:SHIPJUMP_ROBO"), 200,
                      core=True),
    "SHIPJUMP_ALIEN": _rec(_to("swap:SHIPJUMP1", "keep:SHIPJUMP_ALIEN", "swap:SHIPJUMP_ROBO"), 200,
                           core=True),
    "SHIPJUMP_ROBO": _rec(_to("swap:SHIPJUMP1", "swap:SHIPJUMP_ALIEN", "keep:SHIPJUMP_ROBO"), 200,
                          core=True),
    # nmsdata 1.34.1: the Sail core and the Pilot Interface have no equivalent elsewhere
    "SOLAR_SAIL": _rec(_to("keep:SOLAR_SAIL", "remove", "remove"), 100, core=True),
    "SHIP_LIFESUP": _rec(_to("keep:SHIP_LIFESUP", "remove", "swap:LIFESUP_ROBO"), 120, core=True),
    "LIFESUP_ROBO": _rec(_to("remove", "remove", "keep:LIFESUP_ROBO"), 100, core=True),
    "UP_PULSE4": _rec(_to("keep:UP_PULSE4", "swap:UA_PULSE4", "keep:UP_PULSE4"), 100, True),
    "UA_PULSE4": _rec(_to("swap:UP_PULSE4", "keep:UA_PULSE4", "swap:UP_PULSE4"), 100, True),
    "UP_PULSE0": _rec(_to("keep:UP_PULSE0", "swap_nearest:UA_PULSE1", "keep:UP_PULSE0"), 100,
                      True),
    "UA_PULSE1": _rec(_to("swap:UP_PULSE1", "keep:UA_PULSE1", "swap:UP_PULSE1"), 100, True),
    "SHIPSLOT_DMG1": _rec(_to("keep:SHIPSLOT_DMG1", "remove_damaged", "remove_damaged"),
                          damaged=True),
    "T_SHIP_GOLD": _rec(_to("keep:T_SHIP_GOLD", "keep:T_SHIP_GOLD", "keep:T_SHIP_GOLD")),
    "_kinds": {"kinds": {"living": {"classes": ["S"]}, "robot": {"classes": list("CBAS")},
                         "normal": {"classes": list("CBAS")}}},
    "_stat_rows": {"types": {
        t: {"S": [{"id": i, "min": lo, "max": hi, "marker": i.endswith("_SHIP")}
                  for i, lo, hi in rows]}
        for t, rows in (("Fighter", FIGHTER_S), ("Alien", ALIEN_S), ("Robot", ROBOT_S))}},
}


#: items.technology as the game data has it for the starting technology (Rarity Always).
OWN = {t: {"game": {"Category": c, "Rarity": "Always", "Core": True, "ChargeAmount": n,
                    "Chargeable": n == 200, "BuildFullyCharged": True}}
       for t, c, n in (("SHIPJUMP1", "Ship", 200), ("SOLAR_SAIL", "Ship", 100),
                       ("SHIPJUMP_ALIEN", "AlienShip", 200), ("SHIPJUMP_ROBO", "RobotShip", 200),
                       ("LIFESUP_ROBO", "RobotShip", 100))}
SAIL = "MODELS/COMMON/SPACECRAFT/SAILSHIP/SAILSHIP_PROC.SCENE.MBIN"


def _start(tid, most, amount):
    return {"id": tid, "max_amount": most, "chargeable": amount != -1,
            "amount_fabricated": amount, "amount_acquired": amount}


#: rules.ship_kind_tech _starting (nmsdata 1.34.0): each class's starting technology.
STARTING = {"classes": {
    "Fighter": {"kind": "normal", "tech": [_start("SHIPJUMP1", 200, 200)]},
    "Sail": {"kind": "normal", "tech": [_start("SHIPJUMP1", 200, 200),
                                        _start("SOLAR_SAIL", 100, -1)]},
    "Alien": {"kind": "living", "tech": [_start("SHIPJUMP_ALIEN", 200, 200)]},
    "Robot": {"kind": "robot", "tech": [_start("SHIPJUMP_ROBO", 200, 200),
                                        _start("LIFESUP_ROBO", 100, -1)]}},
    "sail_core": "SOLAR_SAIL"}


def game_data(root: Path, kinds: bool = True, own: bool = False, starting: bool = True,
              kind_tech: dict | None = None, supercharged: bool = False) -> gamedata.GameData:
    tables = {
        "assets.ships": {FIGHTER: {"ship_class": "Fighter"}, BIOSHIP: {"ship_class": "Alien"},
                         SENTINEL: {"ship_class": "Robot"}, SAIL: {"ship_class": "Sail"}},
        "rules.inventory": {"ShipBaseStatsData": {"game": {
            "Fighter": {"BaseStatsPerClass": {"S": _rows(FIGHTER_S), "A": _rows(FIGHTER_S)}},
            "Sail": {"BaseStatsPerClass": {"S": _rows(FIGHTER_S)}},
            "Alien": {"BaseStatsPerClass": {"S": _rows(ALIEN_S)}},
            "Robot": {"BaseStatsPerClass": {"S": _rows(ROBOT_S)}}}}},
        "text.english": {},
    }
    if supercharged:                    # how many supercharged slots each class has
        tables["rules.inventory"]["GenerationData"] = {"game": {"GenerationDataPerSizeType": {
            "FgtMedium": {"MaxNumSpecialTechSlots": 4,
                          "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}}}}}
    if kinds:
        tables["rules.ship_kind_tech"] = dict(kind_tech or KIND_TECH)
        if own and starting:
            tables["rules.ship_kind_tech"]["_starting"] = STARTING
    if own:
        tables["items.technology"] = OWN
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.16", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return gamedata.GameData(root, "200")


@pytest.fixture
def data(tmp_path):
    return game_data(tmp_path / "nmsdata")


def tech(item, x, y=0, amount=50, most=200):
    return {"Type": {"InventoryType": "Technology"}, "Id": f"^{item}", "Amount": amount,
            "MaxAmount": most, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


def fighter(cls="S", broken=False):
    s = ship()
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s[f]["Class"] = {"InventoryClass": cls}
    s["Inventory_TechOnly"]["Slots"] = [
        tech("SHIPJUMP1", 0), tech("SHIP_LIFESUP", 1), tech("UP_PULSE4#12345", 2),
        tech("SHIPSLOT_DMG1", 3), tech("T_SHIP_GOLD", 4), tech("SOLAR_SAIL", 5),
        {"Type": {"InventoryType": "Product"}, "Id": "^CASING", "Amount": 3, "MaxAmount": 10,
         "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
         "Index": {"X": 6, "Y": 0}}]
    s["Inventory_TechOnly"]["SpecialSlots"] = [
        {"Type": {"InventorySpecialSlotType": "BlockedByBrokenTech"}, "Index": {"X": 3, "Y": 0}},
        {"Type": {"InventorySpecialSlotType": "TechBonus"}, "Index": {"X": 0, "Y": 0}}]
    s["Inventory"]["Slots"] = [tech("UP_PULSE0#7", 0)]
    if broken:
        s["Inventory_TechOnly"]["Slots"][0]["DamageFactor"] = 1.0
    return testing.obfuscated(plain_save([s]))


def slots_of(root, field="Inventory_TechOnly"):
    return [(str(api.get(s, "Id")), api.get(s, "Amount"), api.get(s, "MaxAmount"),
             (api.get(s, "Index", "X"), api.get(s, "Index", "Y")))
            for s in api.items(node(root, *PSD, "ShipOwnership", 0, field), "Slots")]


def specials_of(root):
    return [(str(api.get(s, "Type", "InventorySpecialSlotType")), api.get(s, "Index", "X"))
            for s in api.items(node(root, *PSD, "ShipOwnership", 0, "Inventory_TechOnly"),
                               "SpecialSlots")]


def stat_ids(root, field="Inventory"):
    return [str(api.get(r, "BaseStatID")).lstrip("^")
            for r in api.items(node(root, *PSD, "ShipOwnership", 0, field), "BaseStatValues")]


# --- what is offered ----------------------------------------------------------------------------

def test_every_kind_is_offered_with_the_table_and_a_living_ship_needs_s_class(data, tmp_path):
    s = shipeditor.read(fighter(), "base", 0, data)
    assert shipeditor.type_why(s, "Alien", data) == ""
    assert shipeditor.type_why(s, "Robot", data) == ""
    a = shipeditor.read(fighter(cls="A"), "base", 0, data)
    assert "S class only" in shipeditor.type_why(a, "Alien", data)
    assert shipeditor.type_why(a, "Robot", data) == ""
    older = game_data(tmp_path / "older", kinds=False)
    assert "no table to convert" in shipeditor.type_why(
        shipeditor.read(fighter(), "base", 0, older), "Alien", older)
    assert shipkind.living_classes(data) == ("S",)


# --- the conversion -----------------------------------------------------------------------------

def test_a_starship_becomes_a_living_ship_its_technology_converted(data):
    root = fighter()
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=BIOSHIP), data=data)
    after = applied(root, edit)
    assert api.get(node(after, *PSD, "ShipOwnership", 0), "Resource", "Filename") == BIOSHIP
    # the jump drive and the Vesper sail both map to one id: one kept (duplicates rule)
    assert slots_of(after) == [("^SHIPJUMP_ALIEN", 200, 200, (0, 0)),
                               ("^UA_PULSE4#12345", 100, 100, (2, 0)),
                               ("^T_SHIP_GOLD", 50, 200, (4, 0)),
                               ("^CASING", 3, 10, (6, 0))]
    assert specials_of(after) == [("TechBonus", 0)]                 # the blocker went
    assert slots_of(after, "Inventory") == [("^UA_PULSE1#7", 100, 100, (0, 0))]
    roll = [sid for sid, _lo, _hi in ALIEN_S]
    for f in shipeditor.STAT_FIELDS:
        assert stat_ids(after, f) == roll                           # the marker written
    assert "It becomes a living ship" in edit.ask
    assert "3 technologies swapped for its new kind's" in edit.ask
    assert "3 removed (no equivalent, or a damaged slot)" in edit.ask
    custom = node(after, *PSD, "CharacterCustomisationData", 3, "CustomData")
    assert api.items(custom, "DescriptorGroups") == []


def test_round_trip_starship_to_living_and_back(data):
    root = fighter()
    s = shipeditor.read(root, "base", 0, data)
    living = applied(root, shipeditor.edit(root, s, wanted(s, model=BIOSHIP), data=data))
    l = shipeditor.read(living, "base", 0, data)
    assert l.kind_type == "Alien"
    back = applied(living, shipeditor.edit(living, l, wanted(l, model=FIGHTER), data=data))
    assert slots_of(back) == [("^SHIPJUMP1", 200, 200, (0, 0)),
                              ("^UP_PULSE4#12345", 100, 100, (2, 0)),
                              ("^T_SHIP_GOLD", 50, 200, (4, 0)),
                              ("^CASING", 3, 10, (6, 0))]
    for f in shipeditor.STAT_FIELDS:
        assert "ALIEN_SHIP" not in stat_ids(back, f)                 # never an old marker
        assert stat_ids(back, f) == [sid for sid, _lo, _hi in FIGHTER_S]


def test_a_starship_becomes_a_sentinel_ship(data):
    root = fighter()
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data))
    assert [i for i, *_ in slots_of(after)] == ["^SHIPJUMP_ROBO", "^LIFESUP_ROBO",
                                                "^UP_PULSE4#12345", "^T_SHIP_GOLD", "^CASING"]
    assert stat_ids(after)[-1] == "ROBOT_SHIP"
    assert [r for _i, _a, r, _c in slots_of(after)][1] == 100       # LIFESUP_ROBO's MaxAmount


def test_the_marker_and_roll_are_the_stat_rows_of_the_new_type(data):
    s = shipeditor.read(fighter(), "base", 0, data)
    rolled = shipeditor.full_roll(s, BIOSHIP, s.seed, data)
    want = upgrades.roll(upgrades.Rng(s.seed), _rows(ALIEN_S)["BaseStats"])
    assert rolled == [(sid, float(v)) for sid, v in want]
    assert dict(rolled)["ALIEN_SHIP"] == 1.0


def test_a_kind_change_and_a_repair_at_once_are_refused(data):
    root = fighter(broken=True)
    s = shipeditor.read(root, "base", 0, data)
    assert s.damaged >= 1
    with pytest.raises(EditError, match="one at a time"):
        shipeditor.edit(root, s, wanted(s, model=BIOSHIP, repair=True), data=data)


@pytest.mark.parametrize("model", [BIOSHIP, SENTINEL])
def test_a_class_and_a_kind_at_once_on_a_ship_with_a_damaged_slot_are_one_change(model,
                                                                                   tmp_path):
    """The class adds supercharged slots and the kind drops the damaged slot's blocker: both
    in the one list of special slots (two writes of it were once refused). None taken away."""
    data = game_data(tmp_path / "nmsdata", supercharged=True)
    root = fighter(cls="A")
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=model, cls="S"), data=data)
    after = applied(root, edit)
    specials = specials_of(after)
    assert "BlockedByBrokenTech" not in [t for t, _x in specials]   # the blocker went
    assert [t for t, _x in specials].count("TechBonus") == 4       # S class: 4, the old one kept
    assert specials[0] == ("TechBonus", 0)
    assert all(str(api.get(r, "Class", "InventoryClass")) == "S" for r in (
        node(after, *PSD, "ShipOwnership", 0, f) for f in shipkind.FIELDS))
    assert "^SHIPSLOT_DMG1" not in [i for i, *_ in slots_of(after)]


# --- each type's own technology (items.technology Rarity Always) ---------------------------------

def _small(slots, model=FIGHTER, marker=None):
    s = ship(model=model, marker=marker)
    s["Inventory_TechOnly"]["Slots"] = slots
    s["Inventory_TechOnly"]["ValidSlotIndices"] = [{"X": x, "Y": 0} for x in range(3)]
    return testing.obfuscated(plain_save([s]))


def test_each_type_gets_its_own_technology_and_never_another_type_s(tmp_path):
    data = game_data(tmp_path / "own", own=True)
    root = _small([tech("SHIPJUMP1", 0), tech("SHIP_LIFESUP", 1)])
    s = shipeditor.read(root, "base", 0, data)
    robot = applied(root, shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data))
    ids = [i for i, *_ in slots_of(robot)]
    assert ids.count("^LIFESUP_ROBO") == 1          # the capsule became it; none added twice
    r = shipeditor.read(robot, "base", 0, data)
    sail = applied(robot, shipeditor.edit(robot, r, wanted(r, model=SAIL), data=data))
    ids = [i for i, *_ in slots_of(sail)]
    # the Pilot Interface is a Sentinel ship's own: never a Pressurisation Capsule
    assert "^SHIP_LIFESUP" not in ids and "^LIFESUP_ROBO" not in ids
    assert ids.count("^SOLAR_SAIL") == 1 and "^SHIPJUMP1" in ids
    added = [x for x in slots_of(sail) if x[0] == "^SOLAR_SAIL"][0]
    assert added[1:3] == (-1, 100)                  # as the game writes a new ship's


def test_a_starship_without_a_capsule_made_a_sentinel_ship_gets_the_pilot_interface(tmp_path):
    data = game_data(tmp_path / "own", own=True)
    root = _small([tech("SHIPJUMP1", 0)])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data)
    after = applied(root, edit)
    assert slots_of(after) == [("^SHIPJUMP_ROBO", 200, 200, (0, 0)),
                               ("^LIFESUP_ROBO", -1, 100, (1, 0))]
    assert "its type's own technology installed: Lifesup_Robo" in edit.ask


def test_the_starting_technology_and_its_amounts_come_from_the_data_s_starting_list(tmp_path):
    starting = json.loads(json.dumps(STARTING))
    starting["classes"]["Robot"]["tech"][1] = _start("LIFESUP_ROBO", 150, 150)
    kind_tech = dict(KIND_TECH, _starting=starting)
    data = game_data(tmp_path / "own", own=True, starting=False, kind_tech=kind_tech)
    root = _small([tech("SHIPJUMP1", 0)])
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data))
    assert slots_of(after) == [("^SHIPJUMP_ROBO", 200, 200, (0, 0)),
                               ("^LIFESUP_ROBO", 150, 150, (1, 0))]


def test_the_sail_core_goes_to_a_solar_ship_only_as_the_starting_list_says(tmp_path):
    data = game_data(tmp_path / "own", own=True)
    root = _small([tech("SHIPJUMP_ROBO", 0), tech("LIFESUP_ROBO", 1)], SENTINEL, "ROBOT_SHIP")
    s = shipeditor.read(root, "base", 0, data)
    fighter_ = applied(root, shipeditor.edit(root, s, wanted(s, model=FIGHTER), data=data))
    # items.technology gives the sail Rarity Always in the normal kind; the list says Sail only
    assert [i for i, *_ in slots_of(fighter_)] == ["^SHIPJUMP1"]


def test_without_a_starting_list_no_technology_is_installed(tmp_path):
    """nmsdata before 1.34.0: nothing says which class starts with what, so a type change
    swaps and removes only."""
    data = game_data(tmp_path / "old", own=True, starting=False)
    root = _small([tech("SHIPJUMP1", 0)])
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data)
    assert [i for i, *_ in slots_of(applied(root, edit))] == ["^SHIPJUMP_ROBO"]
    assert "own technology installed" not in edit.ask


#: rules.ship_kind_tech as nmsdata 1.28.0-1.34.0 had it for the Pilot Interface and the sail.
OLDER = dict(KIND_TECH,
             LIFESUP_ROBO=_rec(_to("swap:SHIP_LIFESUP", "remove", "keep:LIFESUP_ROBO"), 100,
                               core=True),
             SOLAR_SAIL=_rec(_to("keep:SOLAR_SAIL", "swap:SHIPJUMP_ALIEN",
                                 "swap:SHIPJUMP_ROBO"), 100, core=True))


@pytest.mark.parametrize("starting", [True, False])
def test_a_pilot_interface_never_becomes_a_pressurisation_capsule_with_older_data(
        tmp_path, starting):
    """A core swaps only to a core the new type starts with (nmsdata 1.34.1's rule, applied to
    an older table too: without a starting list, its kind's Rarity Always technology)."""
    data = game_data(tmp_path / "old", own=True, starting=starting, kind_tech=OLDER)
    root = _small([tech("SHIPJUMP_ROBO", 0), tech("LIFESUP_ROBO", 1)], SENTINEL, "ROBOT_SHIP")
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=FIGHTER), data=data))
    assert [i for i, *_ in slots_of(after)] == ["^SHIPJUMP1"]


def test_the_sail_core_is_removed_outside_the_normal_kind_with_older_data(tmp_path):
    data = game_data(tmp_path / "old", own=True, kind_tech=dict(OLDER, _starting=STARTING))
    root = _small([tech("SOLAR_SAIL", 0)])
    s = shipeditor.read(root, "base", 0, data)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=SENTINEL), data=data))
    # not a second pulse engine: the sail goes, the Sentinel ship gets its own starting set
    assert sorted(i for i, *_ in slots_of(after)) == ["^LIFESUP_ROBO", "^SHIPJUMP_ROBO"]
