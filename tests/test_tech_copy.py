"""Copy and paste of technology: a tech item pasted into an inventory for items goes in as a
packaged technology; tech pasted into another tech inventory goes in only where the target
allows it, and a duplicate is refused; a packaged item pasted into a suitable tech inventory
is unpacked and installed; more than 3 modules of a group only warns. All as the game packs
and installs (nmsdata ``rules.tech_packages``). Made-up saves and game data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, itemclip
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError

SHIP_MODEL = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
ALIEN_MODEL = "MODELS/COMMON/SPACECRAFT/S-CLASS/BIOPARTS/BIOSHIP_PROC.SCENE.MBIN"
TOOL_MODEL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"
PSD = ("BaseContext", "PlayerStateData")
SHIP0 = PSD + ("ShipOwnership", 0, "Inventory_TechOnly")
SHIP1 = PSD + ("ShipOwnership", 1, "Inventory_TechOnly")
ALIEN = PSD + ("ShipOwnership", 2, "Inventory_TechOnly")
HOLD = PSD + ("ShipOwnership", 0, "Inventory")   # a ship's general inventory
SUIT_TECH = PSD + ("Inventory_TechOnly",)
SUIT = PSD + ("Inventory",)
CHEST = PSD + ("Chest1Inventory",)
TOOL = PSD + ("Multitools", 0, "Store")

#: Made-up hashed ids (six bytes, the first with bit 7 set), as items.hashed keys.
HASH = {"HYPER": "808041424341", "PULSE": "808041424342", "JET1": "808041424343",
        "UP_HYP": "808041424344", "LASER": "808041424345", "FISHLASER": "808041424346",
        "FISH2": "808041424347", "SHIELD": "808041424348", "HYPERDRIVE": "808041424349",
        "HYPERDRIVE_SPEC": "80804142434A"}


def _hashed(tid: str) -> str:
    return bytes.fromhex(HASH[tid]).decode("utf-8", "surrogateescape")


def _tech(category, charge=100, chargeable=False, **more):
    game = {"Category": category, "ChargeAmount": charge, "Chargeable": chargeable,
            "Requirements": [{"ID": "FERRITE"}], **more}
    return {"game": game}


def _rule(tid, table, category, kind, *, packable=True, chargeable=False, most=100,
          once=True, exclusive=False, tech=None):
    return {"table": table, "tech": tech or tid, "hashed": HASH[tid], "category": category,
            "install_kind": kind, "packable": packable,
            "package_product": "U_TECHPACK_CORE" if packable else None, "ship_weapon": False,
            "chargeable": chargeable, "install_amount": 0 if chargeable else -1,
            "max_amount": most, "once_per_owner": once, "exclusive_stat": exclusive}


RULES = {
    "ship_class_categories": {"*": ["Ship", "AllShipsExceptAlien", "AllShips"],
                              "Alien": ["AlienShip", "AllShips"],
                              "Robot": ["RobotShip", "AllShipsExceptAlien", "AllShips"],
                              "Corvette": ["Ship", "AllShipsExceptAlien", "Corvette",
                                           "AllShips"]},
    "variants": {"HYPERDRIVE": "HYPERDRIVE_SPEC"},
}


def data_root(root: Path) -> Path:
    tables = {
        "items.substance": {"OXYGEN": {"game": {"NameLower": "Oxygen", "StackMultiplier": 1}}},
        "items.technology": {
            "HYPER": _tech("Ship", 200, True, NameLower="Hyperdrive"),
            "PULSE": _tech("AllShipsExceptAlien", NameLower="Pulse Engine"),
            "JET1": _tech("Suit", NameLower="Jetpack", Core=True),
            "SHIELD": _tech("Suit", 50, True, NameLower="Shield"),
            "LASER": _tech("Weapon", NameLower="Mining Beam"),
            "FISHLASER": _tech("Weapon", NameLower="Fishing Rig", ExclusivePrimaryStat=True,
                               BaseStat="Weapon_Fish"),
            "FISH2": _tech("Weapon", NameLower="Fishing Rig 2", BaseStat="Weapon_Fish"),
            "T_HYP": _tech("Ship", NameLower="Hyperdrive Upgrade Template", IsTemplate=True),
            "HYPERDRIVE": _tech("Ship", NameLower="Hyperdrive", Core=True),
            "HYPERDRIVE_SPEC": _tech("Ship", NameLower="Emergency Warp Unit", Core=True)},
        "items.proctech": {"UP_HYP": {"game": {"Category": "Ship", "Template": "T_HYP",
                                               "Group": "HYP_GROUP", "NameLower": "UP_HYP"}}},
        "items.hashed": {key: {"matches": [{"table": "items.proctech" if tid == "UP_HYP"
                                            else "items.technology", "id": tid}]}
                         for tid, key in HASH.items()},
        "rules.tech_packages": {
            "HYPER": _rule("HYPER", "items.technology", "Ship", "Ship_TechOnly",
                           chargeable=True, most=200),
            "PULSE": _rule("PULSE", "items.technology", "AllShipsExceptAlien", "Ship_TechOnly"),
            "JET1": _rule("JET1", "items.technology", "Suit", "Personal_TechOnly",
                          packable=False),
            "SHIELD": _rule("SHIELD", "items.technology", "Suit", "Personal_TechOnly",
                            chargeable=True, most=50),
            "UP_HYP": _rule("UP_HYP", "items.proctech", "Ship", "Ship_TechOnly", once=False,
                            tech="T_HYP"),
            "LASER": _rule("LASER", "items.technology", "Weapon", "Weapon"),
            "FISHLASER": _rule("FISHLASER", "items.technology", "Weapon", "Weapon",
                               exclusive=True),
            "FISH2": _rule("FISH2", "items.technology", "Weapon", "Weapon"),
            "HYPERDRIVE": _rule("HYPERDRIVE", "items.technology", "Ship", "Ship_TechOnly",
                                packable=False),
            "HYPERDRIVE_SPEC": _rule("HYPERDRIVE_SPEC", "items.technology", "Ship",
                                     "Ship_TechOnly", packable=False),
            "_rules": RULES},
        "assets.ships": {SHIP_MODEL: {"ship_class": "Fighter"},
                         ALIEN_MODEL: {"ship_class": "Alien"}},
        "text.english": {"HYP_GROUP": "Hyperdrive"},
    }
    shards = {}
    for name, records in tables.items():
        shard = f"tables/{name}/0.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        shards[name] = {"shards": [shard]}
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.15", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(data_root(tmp_path / "d"), "200")


def slot(item, x, y=0, kind="Technology", amount=-1, most=100, damage=0.0, auto=False):
    return {"Type": {"InventoryType": kind}, "Id": "^" + item, "Amount": amount,
            "MaxAmount": most, "DamageFactor": damage, "FullyInstalled": True,
            "AddedAutomatically": auto, "Index": {"X": x, "Y": y}}


def grid(*slots_, width=5, height=2):
    return {"Slots": list(slots_), "SpecialSlots": [], "Width": width, "Height": height,
            "ValidSlotIndices": [{"X": x, "Y": y} for y in range(height) for x in range(width)],
            "Class": {"InventoryClass": "B"},
            "StackSizeGroup": {"InventoryStackSizeGroup": "Ship"}}


def _ship(model, tech=(), name="Swift"):
    return {"Name": name, "Resource": {"Filename": model, "Seed": [True, "0x51"]},
            "Inventory": grid(), "Inventory_TechOnly": grid(*tech), "Inventory_Cargo": grid()}


def world():
    psd = {"UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
           "Inventory": grid(slot("OXYGEN", 0, kind="Substance", amount=50, most=9999)),
           "Inventory_TechOnly": grid(slot("SHIELD", 0, amount=10, most=50),
                                      slot("JET1", 1)),
           "Inventory_Cargo": grid(),
           "ShipOwnership": [
               _ship(SHIP_MODEL, (slot("HYPER", 0, amount=120, most=200, damage=0.25),
                                  slot("PULSE", 1), slot("UP_HYP#00123", 2),
                                  slot("PULSE", 3, auto=True))),
               _ship(SHIP_MODEL, name="Heron"),
               _ship(ALIEN_MODEL, name="Pod")],
           "Multitools": [{"Name": "Spark", "Resource": {"Filename": TOOL_MODEL,
                                                          "Seed": [True, "0x7"]},
                           "Seed": [True, "0x7"],
                           "Store": grid(slot("FISH2", 0), width=3, height=1)}],
           "ActiveMultioolIndex": 1,
           "Chest1Inventory": grid(slot(_hashed("HYPER") + "#00000", 0, kind="Product",
                                        amount=1, most=1),
                                   slot(_hashed("UP_HYP") + "#00456", 1, kind="Product",
                                        amount=1, most=1),
                                   slot(_hashed("PULSE") + "#00000", 2, kind="Product",
                                        amount=1, most=1),
                                   slot(_hashed("FISHLASER") + "#00000", 3, kind="Product",
                                        amount=1, most=1))}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": psd}})


def _after(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def _clip(root, where, cells, data):
    return itemclip.copy_stacks(root, where, cells, data)


def _paste(root, where, at, clip, data, **kw):
    return itemclip.paste(root, where, at, clip, data, same_save=True, **kw)


def _node(root, where, x, y=0):
    inv = ie.inventory(root, where)
    s = next(s for s in inv.slots if (s.x, s.y) == (x, y))
    return s, ie._node(root, ie._where_slot(inv, s))


# --- copy -------------------------------------------------------------------------------------

def test_technology_is_copied(data):
    root = world()
    clip = _clip(root, SHIP0, [(0, 0), (1, 0)], data)
    assert [(s.item, s.kind) for s in clip.stacks] == [("HYPER", "Technology"),
                                                       ("PULSE", "Technology")]


def test_a_damaged_slot_is_not_copied(data):
    root = world()
    damaged = _after(root, ie.damage_slot(root, SHIP1, 0, 0))
    with pytest.raises(EditError, match="damaged slot"):
        _clip(damaged, SHIP1, [(0, 0)], data)


# --- technology into a technology inventory: installed ----------------------------------------

def test_technology_pasted_into_another_ship_is_installed_as_it_was(data):
    root = world()
    clip = _clip(root, SHIP0, [(0, 0), (1, 0), (2, 0)], data)
    after = _after(root, _paste(root, SHIP1, (0, 0), clip, data))
    s, node = _node(after, SHIP1, 0)
    # the game's own move from one technology inventory to another keeps Amount and damage
    assert (s.item, s.kind, s.amount, s.max_amount, s.damage) == (
        "HYPER", "Technology", 120, 200, 0.25)
    assert _node(after, SHIP1, 1)[0].item == "PULSE"
    assert _node(after, SHIP1, 2)[0].item == "UP_HYP#00123"


def test_technology_installed_already_is_refused(data):
    root = world()
    clip = _clip(root, SHIP0, [(0, 0)], data)
    with pytest.raises(EditError, match="installed"):
        _paste(root, SHIP0, (4, 0), clip, data)               # the same ship has it


def test_the_very_same_module_is_refused_and_another_of_its_kind_is_not(data):
    root = world()
    clip = _clip(root, SHIP0, [(2, 0)], data)                # UP_HYP#00123
    with pytest.raises(EditError, match="installed"):
        _paste(root, SHIP0, (4, 0), clip, data)
    package = _clip(root, CHEST, [(1, 0)], data)             # UP_HYP#00456, packaged
    after = _after(root, _paste(root, SHIP0, (4, 0), package, data))
    assert _node(after, SHIP0, 4)[0].item == "UP_HYP#00456"


@pytest.mark.parametrize("target", [SUIT_TECH, TOOL, ALIEN])
def test_technology_is_refused_where_the_game_does_not_install_it(data, target):
    root = world()
    clip = _clip(root, SHIP0, [(1, 0)], data)                # Pulse Engine: no alien ship
    with pytest.raises(EditError, match="take"):
        _paste(root, target, (2, 0) if target != TOOL else (1, 0), clip, data)


def test_an_exclusive_stat_technology_is_refused_while_another_has_its_stat(data):
    root = world()
    package = _clip(root, CHEST, [(3, 0)], data)             # Fishing Rig: the tool has another
    with pytest.raises(EditError, match="Uninstall|stat"):
        _paste(root, TOOL, (1, 0), package, data)


def test_a_fourth_module_of_a_group_is_asked_not_refused(data):
    root = world()
    ship = root
    # three of the group on Heron already, then a fourth
    for n, seed in enumerate(("00001", "00002", "00003")):
        package = _clip(ship, CHEST, [(1, 0)], data)
        pasted = _paste(ship, SHIP1, (n, 0), package, data)
        ship = _after(ship, pasted)
        ship = _after(ship, _reseed(ship, SHIP1, n, seed))
    fourth = _paste(ship, SHIP1, (3, 0), _clip(ship, CHEST, [(1, 0)], data), data)
    assert "3" in fourth.ask and "modules" in fourth.ask


def _reseed(root, where, x, seed):
    from nms_savecraft.edits import Edit
    inv = ie.inventory(root, where)
    s = next(s for s in inv.slots if (s.x, s.y) == (x, 0))
    return Edit("reseed", (api.Replace(ie._where_slot(inv, s) + ("Id",),
                                       api.dumps(f"^UP_HYP#{seed}")),))


# --- technology into an inventory for items: packaged ----------------------------------------------------------

@pytest.mark.parametrize("target", [HOLD, CHEST, SUIT])
def test_technology_pasted_into_an_item_inventory_is_packaged(data, target):
    root = world()
    clip = _clip(root, SHIP0, [(0, 0), (2, 0)], data)        # Hyperdrive, a module
    after = _after(root, _paste(root, target, (1, 1), clip, data))
    s, node = _node(after, target, 1, 1)
    assert (s.kind, s.amount, s.max_amount, s.damage) == ("Product", 1, 1, 0.0)
    assert s.item == _hashed("HYPER") + "#00000"             # damage and charge are not kept
    assert api.get(node, "AddedAutomatically") is False
    assert _node(after, target, 3, 1)[0].item == _hashed("UP_HYP") + "#00123"
    found = data.item(s.item, "Product")
    assert found.id == "HYPER" and "Package" in found.name


def test_technology_the_game_does_not_pack_is_refused(data):
    root = world()
    core = _clip(root, SUIT_TECH, [(1, 0)], data)            # Jetpack: core technology
    with pytest.raises(EditError, match="pack"):
        _paste(root, CHEST, (4, 0), core, data)
    auto = _clip(root, SHIP0, [(3, 0)], data)                # one the game added itself
    with pytest.raises(EditError, match="pack"):
        _paste(root, CHEST, (4, 0), auto, data)


# --- a package into a technology inventory: unpacked and installed ----------------------------

def test_a_package_pasted_into_a_technology_inventory_is_installed(data):
    root = world()
    clip = _clip(root, CHEST, [(0, 0), (1, 0), (2, 0)], data)
    after = _after(root, _paste(root, SHIP1, (0, 0), clip, data))
    hyper, node = _node(after, SHIP1, 0)
    # rechargeable: 0, to be recharged; otherwise -1
    assert (hyper.item, hyper.kind, hyper.amount, hyper.max_amount, hyper.damage) == (
        "HYPER", "Technology", 0, 200, 0.0)
    assert api.get(node, "FullyInstalled") is True
    assert _node(after, SHIP1, 1)[0].item == "UP_HYP#00456"
    pulse = _node(after, SHIP1, 2)[0]
    assert (pulse.item, pulse.amount, pulse.max_amount) == ("PULSE", -1, 100)


def test_a_package_pasted_into_an_item_inventory_stays_a_package(data):
    root = world()
    clip = _clip(root, CHEST, [(0, 0)], data)
    after = _after(root, _paste(root, HOLD, (0, 0), clip, data))
    s = _node(after, HOLD, 0)[0]
    assert (s.item, s.kind) == (_hashed("HYPER") + "#00000", "Product")


def test_items_still_go_nowhere_near_a_technology_inventory(data):
    root = world()
    clip = _clip(root, SUIT, [(0, 0)], data)
    with pytest.raises(EditError, match="technology only"):
        _paste(root, SHIP1, (0, 0), clip, data)


def test_without_the_package_rules_technology_is_not_pasted(tmp_path):
    root = world()
    bare = gamedata.GameData(_bare_root(tmp_path / "bare"), "200")
    clip = _clip(root, SHIP0, [(1, 0)], bare)
    with pytest.raises(EditError, match="game data"):
        _paste(root, SHIP1, (0, 0), clip, bare)


def _bare_root(root: Path) -> Path:
    (root / "sets" / "200").mkdir(parents=True)
    (root / "sets" / "200" / "set.json").write_text(json.dumps(
        {"format": 1, "set": "200", "game": {"release": "7.13", "base_versions": [4233]},
         "tables": {}}), encoding="utf-8")
    return root


# --- what the grid marks before a paste -------------------------------------------------------

def test_the_outlines_show_where_technology_may_go(data):
    root = world()
    clip = _clip(root, SHIP0, [(0, 0), (1, 0)], data)
    own = ie.inventory(root, SHIP0)
    other = ie.inventory(root, SHIP1)
    ok = itemclip.preview(other, (0, 1), clip, data, ship_class="Fighter")
    assert [why for _x, _y, why in ok] == ["", ""]
    again = itemclip.preview(own, (0, 1), clip, data, ship_class="Fighter")
    assert all("installed" in why for _x, _y, why in again)
    alien = itemclip.preview(ie.inventory(root, ALIEN), (0, 1), clip, data, ship_class="Alien")
    assert all("take" in why for _x, _y, why in alien)
    hold = itemclip.preview(ie.inventory(root, HOLD), (0, 1), clip, data)
    assert [why for _x, _y, why in hold] == ["", ""]       # packaged
