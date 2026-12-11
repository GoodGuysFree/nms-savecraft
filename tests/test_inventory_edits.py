"""Inventory management (phase 7) on made-up saves: each edit goes through the core's write
pipeline into a temp vault and the save is read back; what the game would not accept is
refused before anything is written."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, writer
from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import Edit, EditError
from nms_savecraft.saveindex import Place

HASHED = "^" + bytes.fromhex("8080B7B5DD85").decode("utf-8", "surrogateescape")


def slot(item, amount, most, x, y, kind="Substance", damage=0.0, installed=True):
    return {"Type": {"InventoryType": kind}, "Id": f"^{item}" if not item.startswith("^") else item,
            "Amount": amount, "MaxAmount": most, "DamageFactor": damage,
            "FullyInstalled": installed, "AddedAutomatically": False, "Index": {"X": x, "Y": y}}


def inv(*slots, group="Personal", width=4, height=2):
    return {"Slots": list(slots), "ValidSlotIndices": [{"X": x, "Y": y} for y in range(height)
                                                       for x in range(width)],
            "Class": {"InventoryClass": "C"}, "StackSizeGroup": {"InventoryStackSizeGroup": group},
            "Width": width, "Height": height, "SpecialSlots": []}


def save():
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "DifficultyState": {"Settings": {"InventoryStackLimits": {
            "InventoryStackLimitsDifficulty": "High"}}},
        "Inventory": inv(slot("OXYGEN", 100, 9999, 0, 0), slot("CASING", 3, 10, 1, 0, "Product"),
                         slot("JET1", 50, 100, 2, 0, "Technology", damage=0.5, installed=False),
                         slot(HASHED[1:], 1, 1, 3, 0, "Technology")),
        "Inventory_TechOnly": inv(group="Personal"),
        "Chest1Inventory": inv(slot("CASING", 7, 20, 0, 0, "Product"), group="Chest"),
        "Chest2Inventory": inv(group="Chest"),
        "FreighterInventory": inv(group="Freighter"),
    }}}


def data_root(root: Path) -> Path:
    tables = {
        "items.substance": {"OXYGEN": {"game": {"NameLower": "Oxygen", "StackMultiplier": 1}},
                            "CARBON": {"game": {"NameLower": "Carbon", "StackMultiplier": 1}}},
        "items.product": {"CASING": {"game": {"NameLower": "Metal Plating", "StackMultiplier": 1}},
                          "GLASS": {"game": {"NameLower": "Glass", "StackMultiplier": 5}},
                          "SEED": {"game": {"NameLower": "Seed", "StackMultiplier": 0}},
                          "HEAP": {"game": {"NameLower": "Heap", "StackMultiplier": 999}}},
        "items.technology": {
            "JET1": {"game": {"NameLower": "Jetpack", "Category": "Suit", "ChargeAmount": 100, "Requirements": [{"ID": "FERRITE"}]}},
            "SHIELD": {"game": {"NameLower": "Shield", "Category": "Suit", "ChargeAmount": 50, "Requirements": [{"ID": "FERRITE"}]}},
            "TEMPLATE": {"game": {"NameLower": "Template", "Category": "Suit", "ChargeAmount": 1, "Requirements": [{"ID": "FERRITE"}],
                                  "IsTemplate": True}},
            "HYPER": {"game": {"NameLower": "Hyperdrive", "Category": "Ship", "ChargeAmount": 200, "Requirements": [{"ID": "FERRITE"}]}},
            "ALIENONLY": {"game": {"NameLower": "Alien Drive", "Category": "AlienShip",
                                   "ChargeAmount": 20, "Requirements": [{"ID": "FERRITE"}]}},
            "LASER": {"game": {"NameLower": "Mining Beam", "Category": "Weapon", "ChargeAmount": 10, "Requirements": [{"ID": "FERRITE"}]}}},
        "rules.stack_limits": {
            "High": {"game": {
                "MaxSubstanceStackSizes": {"Personal": 9999, "Chest": 9999, "Freighter": 9999,
                                           "Default": 9999},
                "MaxProductStackSizes": {"Personal": 10, "Chest": 20, "Freighter": 20,
                                         "Default": 5},
                "SubstanceStackLimit": 9999, "ProductStackLimit": 9999}},
            "Normal": {"game": {
                "MaxSubstanceStackSizes": {"Personal": 500, "Chest": 1000, "Default": 500},
                "MaxProductStackSizes": {"Personal": 10, "Chest": 20, "Default": 5},
                "SubstanceStackLimit": 9999, "ProductStackLimit": 9999}}},
        "rules.inventory_limits": {
            "Inventory": {"max_width": 4, "max_height": 3, "max_slots": 10, "confidence": "likely",
                          "size_type": "Suit"},
            "Chest1Inventory": {"max_width": 4, "max_height": 2, "max_slots": 8, "confidence": "confirmed"},
            "FreighterInventory": {"max_width": 9, "max_height": 9, "max_slots": 9, "confidence": "guessed"},
            "Ship.Fighter.B.Inventory": {"max_width": 5, "max_height": 2, "max_slots": 6,
                                         "confidence": "likely"},
            "Ship.Fighter.B.Inventory_Cargo": {"max_width": 0, "max_height": 0, "max_slots": 0,
                                               "confidence": "likely"},
            "Multitool.A.Store": {"max_width": 4, "max_height": 2, "max_slots": 5,
                                  "confidence": "likely"}},
        "assets.ships": {SHIP: {"ship_class": "Fighter"}},
        "rules.inventory": {"GenerationData": {"game": {"GenerationDataPerSizeType": {
            "FgtMedium": {"MaxNumSpecialTechSlots": 2, "SpecialTechSlotMaxIndex": {"X": 2, "Y": 0}},
            "WeaponMedium": {"MaxNumSpecialTechSlots": 1, "SpecialTechSlotMaxIndex": {"X": 1, "Y": 0}},
            "Suit": {"MaxNumSpecialTechSlots": 3, "SpecialTechSlotMaxIndex": {"X": 9, "Y": 2}}}}}},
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
        {"format": 1, "set": "200", "game": {"release": "7.13", "base_versions": [4233]},
         "tables": shards}), encoding="utf-8")
    return root


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main")
    vault = api.create_vault(tmp_path / "vault")
    data = gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")
    with testing.game_closed():
        yield live, vault, data


def root_of(live):
    return api.read_member(api.scan_save_dir(live).slots[1].newest).root


def where(field):
    return ("BaseContext", "PlayerStateData", field)


def ref(live, field, item):
    inventory = ie.inventory(root_of(live), where(field))
    s = next(s for s in inventory.slots if s.item == item.lstrip("^"))
    return ie.SlotRef(inventory.where, s.number, s.item, s.x, s.y)


def write(world, build):
    live, vault, _data = world
    ready = writer.prepare(Place(live, "steam", 1, "A"), build, vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    return ready.edit


def slots(live, field):
    return {(s.x, s.y): (s.item, s.amount, s.max_amount) for s in
            ie.inventory(root_of(live), where(field)).slots}


EMPTY_EGG = {"CreatureID": "^", "HasBeenSummoned": True, "AllowUnmodifiedReroll": True,
             "EggModified": False, "BirthTime": 0, "LastEggTime": 0, "SpeciesSeed": 0,
             "GenusSeed": 0, "CustomName": ""}


def egg_save(*items):
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Inventory"]["Slots"] = [slot(item, 1, 1, x, 1, "Product") for x, item in enumerate(items)]
    psd["Eggs"] = [{**EMPTY_EGG, "CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "SpeciesSeed": 4, "GenusSeed": 5, "BirthTime": 7}, dict(EMPTY_EGG)]
    return testing.obfuscated(root)


def egg_ref(root, item, nth=0):
    inventory = ie.inventory(root, where("Inventory"))
    s = [s for s in inventory.slots if s.item == item][nth]
    return ie.SlotRef(inventory.where, s.number, s.item, s.x, s.y)


def test_removing_an_egg_s_only_item_removes_its_egg_too_after_asking():
    root = egg_save("EGG1")
    edit = ie.delete(root, egg_ref(root, "EGG1"))
    # one question, naming the egg (users don't care that an item and an egg slot are
    # two things)
    assert edit.ask == "Remove the egg 'Speckled'?" and "egg" in edit.what
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    after = api.parse_text(text)
    psd = api.get(after, "BaseContext", "PlayerStateData")
    assert api.items(psd, "Inventory", "Slots") == []
    assert api.items(psd, "Eggs")[0] == api.items(psd, "Eggs")[1]          # emptied as the game does


def test_removing_one_of_two_items_of_an_egg_leaves_the_egg():
    root = egg_save("EGG1", "EGG1")
    edit = ie.delete(root, egg_ref(root, "EGG1"))
    assert not edit.ask and len(edit.changes) == 1


def test_a_stack_is_filled_set_and_removed(world):
    live, _vault, data = world
    edit = write(world, lambda r: ie.fill(r, ref(live, "Inventory", "OXYGEN"), data))
    assert edit.what == "fill Oxygen" and slots(live, "Inventory")[(0, 0)] == ("OXYGEN", 9999, 9999)
    write(world, lambda r: ie.set_amount(r, ref(live, "Inventory", "CASING"), 9, data))
    assert slots(live, "Inventory")[(1, 0)] == ("CASING", 9, 10)
    write(world, lambda r: ie.delete(r, ref(live, "Inventory", "CASING"), data))
    assert (1, 0) not in slots(live, "Inventory")


def test_a_technology_is_repaired_and_recharged(world):
    live, _vault, data = world
    write(world, lambda r: ie.repair(r, ref(live, "Inventory", "JET1"), data))
    jet = next(s for s in ie.inventory(root_of(live), where("Inventory")).slots if s.item == "JET1")
    assert (jet.damage, jet.installed) == (0.0, True)
    write(world, lambda r: ie.fill(r, ref(live, "Inventory", "JET1"), data))
    assert slots(live, "Inventory")[(2, 0)] == ("JET1", 100, 100)


def test_stacks_move_and_swap_inside_their_inventory(world):
    live, _vault, data = world
    write(world, lambda r: ie.move(r, ref(live, "Inventory", "OXYGEN"), 0, 1, data))
    assert slots(live, "Inventory")[(0, 1)][0] == "OXYGEN" and (0, 0) not in slots(live, "Inventory")
    write(world, lambda r: ie.move(r, ref(live, "Inventory", "OXYGEN"), 1, 0, data))
    held = slots(live, "Inventory")
    assert held[(1, 0)][0] == "OXYGEN" and held[(0, 1)][0] == "CASING"     # traded places


def test_a_duplicate_keeps_every_field_of_the_stack(world):
    live, _vault, data = world
    write(world, lambda r: ie.duplicate(r, ref(live, "Inventory", "CASING"), 1, 1, data))
    copies = [s for s in ie.inventory(root_of(live), where("Inventory")).slots if s.item == "CASING"]
    assert [(s.x, s.y, s.amount, s.max_amount, s.kind) for s in copies] == [
        (1, 0, 3, 10, "Product"), (1, 1, 3, 10, "Product")]


def test_an_item_is_added_with_the_limit_the_save_or_the_game_gives(world):
    live, _vault, data = world
    write(world, lambda r: ie.add_item(r, where("Chest2Inventory"), "CASING", "Product", 5, 0, 0, data))
    assert slots(live, "Chest2Inventory")[(0, 0)] == ("CASING", 5, 20)   # as Chest1 shows it
    write(world, lambda r: ie.add_item(r, where("Chest2Inventory"), "CARBON", "Substance", 250, 1, 0, data))
    assert slots(live, "Chest2Inventory")[(1, 0)] == ("CARBON", 250, 9999)   # the game's rule
    write(world, lambda r: ie.add_item(r, where("Chest2Inventory"), "GLASS", "Product", 1, 2, 0, data))
    assert slots(live, "Chest2Inventory")[(2, 0)] == ("GLASS", 1, 100)       # 20 x 5


@pytest.mark.parametrize("item, kind, field, option, most", [
    ("GLASS", "Product", "Chest2Inventory", "High", 100),        # the group's size x multiplier
    ("GLASS", "Product", "Inventory", "High", 50),
    ("SEED", "Product", "Chest2Inventory", "High", 1),           # multiplier 0: one per slot
    ("HEAP", "Product", "Chest2Inventory", "High", 9999),        # capped at the product limit
    ("CARBON", "Substance", "Inventory", "Normal", 500),         # the save's own option
    ("CARBON", "Substance", "Chest2Inventory", "Normal", 1000)])
def test_a_stack_s_limit_is_the_game_s_rule(world, item, kind, field, option, most):
    """The game's rule: MaxAmount = 1 when StackMultiplier is 0, else
    min(Max<Kind>StackSizes[option][group] x StackMultiplier, <Kind>StackLimit); it matched
    every substance and product slot of the owner's 7.13 saves."""
    _live, _vault, data = world
    root = testing.obfuscated(save()) if option == "High" else testing.obfuscated(_normal(save()))
    assert ie.known_max(root, ie.inventory(root, where(field)), item, kind, data) == most


def _normal(s):
    s["BaseContext"]["PlayerStateData"]["DifficultyState"]["Settings"]["InventoryStackLimits"][
        "InventoryStackLimitsDifficulty"] = "Normal"
    return s


def test_a_stack_moves_to_another_inventory_with_that_inventory_s_limit(world):
    live, _vault, data = world
    write(world, lambda r: ie.move_to(r, ref(live, "Inventory", "CASING"), where("Chest2Inventory"), 3, 1, data))
    assert (1, 0) not in slots(live, "Inventory")
    assert slots(live, "Chest2Inventory")[(3, 1)] == ("CASING", 3, 20)


@pytest.mark.parametrize("build, why", [
    (lambda r, l, d: ie.set_amount(r, ref(l, "Inventory", "CASING"), 11, d), "from 1 to 10"),
    (lambda r, l, d: ie.set_amount(r, ref(l, "Inventory", "JET1"), 5, d), "charge"),
    (lambda r, l, d: ie.move(r, ref(l, "Inventory", "OXYGEN"), 9, 9, d), "not open"),
    (lambda r, l, d: ie.duplicate(r, ref(l, "Inventory", "OXYGEN"), 1, 0, d), "not empty"),
    (lambda r, l, d: ie.move_to(r, ref(l, "Inventory", "JET1"), where("Chest2Inventory"), 0, 0, d), "Technology"),
    (lambda r, l, d: ie.move_to(r, ref(l, "Inventory", "OXYGEN"), where("Inventory_TechOnly"), 0, 0, d), "technology only"),
    (lambda r, l, d: ie.add_item(r, where("Chest2Inventory"), "NOPE", "Product", 1, 0, 0, d), "no such item"),
    (lambda r, l, d: ie.add_item(r, where("Chest2Inventory"), "JET1", "Technology", 1, 0, 0, d), "Only substances"),
    (lambda r, l, d: ie.fill(r, ref(l, "Inventory", HASHED), d), "full already"),
    (lambda r, l, d: ie.repair(r, ref(l, "Inventory", "OXYGEN"), d), "not damaged"),
    (lambda r, l, d: ie.duplicate(r, ref(l, "Inventory", HASHED), 1, 1, d), "installed once"),
])
def test_what_the_game_would_not_take_is_refused(world, build, why):
    live, _vault, data = world
    with pytest.raises(EditError, match=why):
        build(root_of(live), live, data)


def test_a_slot_that_changed_since_it_was_shown_is_refused(world):
    live, _vault, data = world
    stale = ref(live, "Inventory", "CASING")
    write(world, lambda r: ie.move(r, ref(live, "Inventory", "CASING"), 0, 1, data))  # it moved
    with pytest.raises(EditError, match="changed since"):
        ie.delete(root_of(live), stale, data)


def test_everything_in_an_inventory_is_repaired_and_filled(world):
    live, _vault, data = world
    write(world, lambda r: ie.repair_all(r, where("Inventory")))
    write(world, lambda r: ie.fill_all(r, where("Inventory")))
    held = slots(live, "Inventory")
    assert held[(0, 0)][1] == 9999 and held[(1, 0)][1] == 10 and held[(2, 0)][1] == 100
    with pytest.raises(EditError, match="full"):
        ie.fill_all(root_of(live), where("Inventory"))


def test_free_slots_are_the_open_empty_ones_row_by_row(world):
    live, _vault, _data = world
    inventory = ie.inventory(root_of(live), where("Inventory"))
    assert ie.free_slots(inventory) == [(0, 1), (1, 1), (2, 1), (3, 1)]


def test_an_inventory_is_sorted_around_its_technology(world):
    live, _vault, data = world
    write(world, lambda r: ie.add_item(r, where("Inventory"), "CARBON", "Substance", 5, 0, 1, data))
    edit = write(world, lambda r: ie.sort(r, where("Inventory"), data))
    assert edit.what == "sort Exosuit"
    held = slots(live, "Inventory")
    # substances by name (Carbon, Oxygen), then products; JET1 and the hashed tech stay put
    assert [held[p][0] for p in ((0, 0), (1, 0), (2, 0), (3, 0), (0, 1))] == [
        "CARBON", "OXYGEN", "JET1", HASHED[1:], "CASING"]
    with pytest.raises(EditError, match="sorted already"):
        ie.sort(root_of(live), where("Inventory"), data)



def test_a_slot_is_opened_within_the_game_s_limits_and_the_grid_grows(world):
    live, _vault, data = world
    inv = ie.inventory(root_of(live), where("Inventory"))
    assert ie.closed_slots(inv, data) == [(0, 2), (1, 2), (2, 2), (3, 2)]
    edit = write(world, lambda r: ie.open_slots(r, where("Inventory"), [(2, 2)], data))
    assert edit.what == "open 1 slot in Exosuit"
    inv = ie.inventory(root_of(live), where("Inventory"))
    assert (2, 2) in inv.valid and (inv.width, inv.height) == (4, 3)
    write(world, lambda r: ie.open_slots(r, where("Inventory"), None, data))
    inv = ie.inventory(root_of(live), where("Inventory"))
    assert len(inv.valid) == 10 and (0, 2) in inv.valid      # the limit: 10 slots
    with pytest.raises(EditError, match="Every slot"):
        ie.open_slots(root_of(live), where("Inventory"), None, data)


SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def owned_save(model=SHIP):
    ship = {"Name": "Swift", "Resource": {"Filename": model, "Seed": [True, "0x51"]},
            "Inventory": inv(width=4, height=1, group="Ship"),
            "Inventory_Cargo": inv(width=1, height=1, group="ShipCargo")}
    ship["Inventory"]["Class"] = {"InventoryClass": "B"}
    ship["Inventory_Cargo"]["Class"] = {"InventoryClass": "B"}
    tool = {"Name": "Spark", "Resource": {"Filename": TOOL, "Seed": [True, "0x7"]},
            "Store": inv(width=3, height=1, group="Personal")}
    tool["Store"]["Class"] = {"InventoryClass": "A"}
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    psd.update({"ShipOwnership": [ship], "PrimaryShip": 0, "Multitools": [tool],
                "ActiveMultioolIndex": 0, "WeaponInventory": json.loads(json.dumps(tool["Store"]))})
    return testing.obfuscated(root)


def opened(root, field_where, tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    edit = ie.open_slots(root, field_where, None, data)
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def test_a_ship_s_slots_open_within_the_limit_of_its_type_and_class(tmp_path):
    root = owned_save()
    after = opened(root, ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory"), tmp_path)
    ship_inv = ie.inventory(after, ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory"))
    assert len(set(ship_inv.valid)) == 6 and all(x < 5 and y < 2 for x, y in ship_inv.valid)


def test_a_multitool_s_slots_open_within_its_class_s_limit_and_its_copy_follows(tmp_path):
    root = owned_save()
    store = ("BaseContext", "PlayerStateData", "Multitools", 0, "Store")
    after = opened(root, store, tmp_path)
    assert len(set(ie.inventory(after, store).valid)) == 5
    assert len(api.items(after, "BaseContext", "PlayerStateData", "WeaponInventory",
                         "ValidSlotIndices")) == 5                    # the copy follows


def test_a_ship_whose_type_or_room_is_not_known_is_never_grown(tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    other = owned_save(model="MODELS/COMMON/SPACECRAFT/UNKNOWN.SCENE.MBIN")
    with pytest.raises(EditError, match="does not know how large"):
        ie.open_slots(other, ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory"),
                      None, data)
    with pytest.raises(EditError):                      # a cargo hold the game keeps at 0
        ie.open_slots(owned_save(), ("BaseContext", "PlayerStateData", "ShipOwnership", 0,
                                     "Inventory_Cargo"), None, data)


def tech_save(cls="C"):
    root = owned_save()
    psd = root[next(iter(testing.obfuscated({"BaseContext": 0})))][
        next(iter(testing.obfuscated({"PlayerStateData": 0})))]
    ship = psd[next(iter(testing.obfuscated({"ShipOwnership": 0})))][0]
    ship[next(iter(testing.obfuscated({"Inventory_TechOnly": 0})))] = testing.obfuscated(
        dict(inv(slot("JET1", 1, 1, 0, 0, "Technology"), width=4, height=1, group="Ship"),
             Class={"InventoryClass": cls}))
    return root


TECH = ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory_TechOnly")


def specials(root, where):
    return [(s.x, s.y) for s in ie.inventory(root, where).special if s.kind == "TechBonus"]


def test_a_slot_is_supercharged_within_the_game_s_count_and_corner(tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = tech_save("B")                           # B: up to 2 (class + 1)
    inv_ = ie.inventory(root, TECH)
    assert ie.can_supercharge(inv_, data, 0, 0) and ie.can_supercharge(inv_, data, 3, 0)
    edit = ie.supercharge(root, TECH, 0, 0, data)
    assert edit.what.startswith("supercharge a slot")
    after = api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))
    assert specials(after, TECH) == [(0, 0)]
    after2 = api.parse_text(api.edit_text(json.dumps(after, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(ie.supercharge(after, TECH, 1, 0, data).changes)))
    assert specials(after2, TECH) == [(0, 0), (1, 0)]
    # past the game's count or corner it asks first (users may supercharge everything)
    assert "2 supercharged" in ie.supercharge(after2, TECH, 2, 0, data).ask
    assert "first 3 columns" in ie.supercharge(after, TECH, 3, 0, data).ask
    assert not ie.supercharge(root, TECH, 1, 0, data).ask
    with pytest.raises(EditError, match="already"):
        ie.supercharge(after, TECH, 0, 0, data)


def test_only_a_technology_inventory_is_supercharged(tmp_path):
    """The exosuit's general and cargo inventories have a size type too (rules.inventory_limits),
    but supercharged slots are the technology inventory's (real saves, 2026-11-10)."""
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = testing.obfuscated(save())
    general = ie.inventory(root, where("Inventory"))
    assert ie.supercharge_room(general, data) is None
    assert not ie.can_supercharge(general, data, 0, 0)


def test_a_technology_is_installed_fully_charged_where_it_belongs(tmp_path):
    """Only a technology of the inventory's kind (the exosuit's Suit; a ship's, the kinds its
    technology inventory holds already), never a template or one installed there already; it
    goes in at its full charge (MaxAmount = ChargeAmount on every real technology slot)."""
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = testing.obfuscated(save())
    root[next(iter(testing.obfuscated({"BaseContext": 0})))][
        next(iter(testing.obfuscated({"PlayerStateData": 0})))][
        next(iter(testing.obfuscated({"Inventory_TechOnly": 0})))] = testing.obfuscated(
        inv(slot("JET1", 100, 100, 0, 0, "Technology"), group="Personal"))
    suit = where("Inventory_TechOnly")
    assert ie.installable(ie.inventory(root, suit), data) == [("SHIELD", "Shield")]
    edit = ie.install(root, suit, "SHIELD", 1, 0, data)
    after = api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))
    got = {s.item: (s.amount, s.max_amount, s.x, s.y, s.kind) for s in ie.inventory(after, suit).slots}
    assert got["SHIELD"] == (50, 50, 1, 0, "Technology")
    for bad, why in (("JET1", "cannot be installed"), ("HYPER", "cannot be installed"),
                     ("TEMPLATE", "cannot be installed")):
        with pytest.raises(EditError, match=why):
            ie.install(root, suit, bad, 1, 0, data)


def test_a_ship_takes_the_kinds_of_technology_it_holds(tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = tech_save()                               # a ship whose technology holds JET1 (Suit)
    ship_tech = ie.inventory(root, TECH)
    assert [t for t, _n in ie.installable(ship_tech, data)] == ["SHIELD"]    # Suit only here
    with pytest.raises(EditError):
        ie.install(root, ("BaseContext", "PlayerStateData", "Inventory"), "SHIELD", 3, 1, data)


def test_a_minotaur_takes_mech_technology_not_a_submarine_s():
    """An exocraft's technology kinds differ by vehicle (Mech, Submarine, Colossus, ...): it is
    offered the kinds the game lets it keep (tests/test_exocraft_rules.py)."""
    class Data:
        def table(self, name):
            return {"T_MECH": {"game": {"Category": "Mech", "ChargeAmount": 5, "Requirements": [{"ID": "FERRITE"}]}},
                    "T_MECH2": {"game": {"Category": "Mech", "ChargeAmount": 7, "Requirements": [{"ID": "FERRITE"}]}},
                    "T_SUB": {"game": {"Category": "Submarine", "ChargeAmount": 5, "Requirements": [{"ID": "FERRITE"}]}}}

        def item(self, raw, kind=None):
            return type("I", (), {"name": raw.title()})()
    holds = api.Inventory("base", "exocraft", 6, "Inventory_TechOnly", (), 4, 1,
                          ((0, 0), (1, 0)), (), "C", None,
                          (api.Slot(0, "T_MECH", "Technology", 5, 5, 0, 0, 0.0, True),))
    assert [t for t, _n in ie.installable(holds, Data())] == ["T_MECH2"]


def test_a_slot_outside_the_game_s_corner_asks_and_a_cargo_inventory_is_refused(tmp_path):
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    root = tech_save()
    assert "first 3 columns" in ie.supercharge(root, TECH, 3, 0, data).ask     # past X 2
    cargo = ("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory_Cargo")
    with pytest.raises(EditError, match="technology inventory"):
        ie.supercharge(root, cargo, 0, 0, data)


@pytest.mark.parametrize("field, why", [
    ("Chest2Inventory", "Every slot"),                    # 4 x 2, as big as a chest may be
    ("FreighterInventory", "does not know how large"),    # a guessed limit is not used
    ("Inventory_TechOnly", "does not know how large"),    # no record
])
def test_an_inventory_without_known_room_is_never_grown(world, field, why):
    live, _vault, data = world
    with pytest.raises(EditError, match=why):
        ie.open_slots(root_of(live), where(field), None, data)


def test_a_slot_outside_the_limits_is_refused(world):
    live, _vault, data = world
    with pytest.raises(EditError, match="cannot be opened"):
        ie.open_slots(root_of(live), where("Inventory"), [(5, 5)], data)



def test_a_slot_is_found_by_where_it_sits_not_its_place_in_the_list(world):
    """Removing one stack shifts the list: a later edit from the same view still hits the
    stack the user saw (found by position and item), never its neighbour."""
    live, _vault, data = world
    casing = ref(live, "Inventory", "CASING")                  # number 1, at (1, 0)
    write(world, lambda r: ie.delete(r, ref(live, "Inventory", "OXYGEN"), data))
    write(world, lambda r: ie.set_amount(r, casing, 5, data))  # its number is 0 now
    held = slots(live, "Inventory")
    assert held[(1, 0)] == ("CASING", 5, 10) and (0, 0) not in held


def test_a_multitool_holds_technology_only(tmp_path):
    root = testing.obfuscated({"PlayerStateData": {"Multitools": [{
        "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN"}, "Store": inv(group="Personal")}],
        "Inventory": inv(slot("OXYGEN", 5, 9999, 0, 0))}})
    data = gamedata.GameData(data_root(tmp_path / "d"), "200")
    with pytest.raises(EditError, match="technology only"):
        ie.add_item(root, ("PlayerStateData", "Multitools", 0, "Store"), "OXYGEN", "Substance",
                    1, 0, 0, data)
    tool = ie.inventory(root, ("PlayerStateData", "Multitools", 0, "Store"))
    assert ie.tech_only(tool)


def test_the_active_multitool_s_copy_follows_every_change(world):
    """The save keeps the tool in use twice (Multitools[i].Store and WeaponInventory): a
    change to one is made to both while they match."""
    tool = inv(slot("JET1", 1, 100, 0, 0, "Technology", damage=0.5, installed=False))
    root = testing.obfuscated({"PlayerStateData": {
        "ActiveMultioolIndex": 1, "WeaponInventory": tool,
        "Multitools": [{"Resource": {"Filename": "MODELS/A.SCENE.MBIN"}, "Store": inv()},
                       {"Resource": {"Filename": "MODELS/B.SCENE.MBIN"}, "Store": tool}]}})
    store = ("PlayerStateData", "Multitools", 1, "Store")
    edit = ie.repair(root, ie.SlotRef(store, 0, "JET1", 0, 0))
    wheres = [c.where for c in edit.changes]
    assert wheres == [store + ("Slots", 0, "DamageFactor"), store + ("Slots", 0, "FullyInstalled"),
                      ("PlayerStateData", "WeaponInventory", "Slots", 0, "DamageFactor"),
                      ("PlayerStateData", "WeaponInventory", "Slots", 0, "FullyInstalled")]
    root_inactive = testing.obfuscated({"PlayerStateData": {
        "ActiveMultioolIndex": 0, "WeaponInventory": tool,
        "Multitools": [{"Resource": {"Filename": "MODELS/A.SCENE.MBIN"}, "Store": inv()},
                       {"Resource": {"Filename": "MODELS/B.SCENE.MBIN"}, "Store": tool}]}})
    edit = ie.repair(root_inactive, ie.SlotRef(store, 0, "JET1", 0, 0))
    assert all("WeaponInventory" not in c.where for c in edit.changes)


def other_save(option="High"):
    """Another save: its exosuit holds no Metal Plating, its chests none either."""
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["DifficultyState"]["Settings"]["InventoryStackLimits"]["InventoryStackLimitsDifficulty"] = option
    psd["Inventory"] = inv(slot("OXYGEN", 5, 9999, 0, 0))
    psd["Chest1Inventory"] = dict(inv(group="Chest"), Name="<RED>Bank</>")
    psd["Chest2Inventory"] = inv(*(slot("CARBON", 1, 9999, x, y) for y in range(2) for x in range(4)),
                                 group="Chest")
    return root


def root2(live):
    return api.read_member(api.scan_save_dir(live).slots[2].newest).root


def slots2(live, field):
    return {(s.x, s.y): (s.item, s.amount, s.max_amount) for s in
            ie.inventory(root2(live), where(field)).slots}


def move_between(world, item, field, option="High"):
    live, vault, data = world
    testing.write_steam_save(live, 2, other_save(option), name="Other")
    wanted = ref(live, "Inventory", item)
    ready = writer.prepare_move(
        Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A"),
        lambda src, dst: ie.move_to_save(src, wanted, dst, where(field), data),
        vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    return ready


def test_a_stack_moves_to_another_save_in_one_write_and_back_in_one_undo(world):
    live, vault, _data = world
    testing.write_steam_save(live, 2, other_save(), name="Other")
    before = {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")}
    ready = move_between(world, "OXYGEN", "Chest1Inventory")
    assert ready.edit.what == "move Oxygen in from another save, to Container 0 - Bank"
    assert (0, 0) not in slots(live, "Inventory")
    assert slots2(live, "Chest1Inventory") == {(0, 0): ("OXYGEN", 100, 9999)}
    (change,) = writer.changes(vault)
    assert change["undoable"] and [a["slot"] for a in change["also"]] == [1]
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")} == before


def test_a_product_keeps_its_limit_in_the_same_kind_of_inventory_under_the_same_rules(world):
    live, _vault, _data = world
    move_between(world, "CASING", "Inventory")
    assert slots2(live, "Inventory")[(1, 0)] == ("CASING", 3, 10)


@pytest.mark.parametrize("field, option, most", [
    ("Chest1Inventory", "High", 20),                    # another stack group: the game's rule
    ("Inventory", "Normal", 10)])                       # other stack rules: the game's rule
def test_a_product_takes_the_other_save_s_limit_by_the_game_s_rule(world, field, option, most):
    live, _vault, data = world
    _leave, arrive = ie.move_to_save(root_of(live), ref(live, "Inventory", "CASING"),
                                     testing.obfuscated(other_save(option)), where(field), data)
    (inserted,) = [c for c in arrive.changes if isinstance(c, api.Insert)]
    assert json.loads(inserted.raw)[ie._key("MaxAmount")] == most


@pytest.mark.parametrize("item, field, option, why", [
    ("JET1", "Chest1Inventory", "High", "Technology"),
    ("OXYGEN", "Inventory_TechOnly", "High", "technology only"),
    ("OXYGEN", "Chest2Inventory", "High", "no free slot"),
])
def test_what_another_save_would_not_take_is_refused(world, item, field, option, why):
    live, _vault, data = world
    with pytest.raises(EditError, match=why):
        ie.move_to_save(root_of(live), ref(live, "Inventory", item),
                        testing.obfuscated(other_save(option)), where(field), data)


def test_a_stack_too_big_for_the_other_save_is_refused(world):
    live, _vault, data = world
    target = other_save()
    target["BaseContext"]["PlayerStateData"]["Chest1Inventory"] = inv(
        slot("OXYGEN", 1, 50, 3, 1), group="Chest")                   # this save stacks 50 there
    with pytest.raises(EditError, match="Only 50 fit"):
        ie.move_to_save(root_of(live), ref(live, "Inventory", "OXYGEN"),
                        testing.obfuscated(target), where("Chest1Inventory"), data)


def test_the_active_multitool_s_copy_loses_and_gains_what_its_store_does(world):
    """A removal and a move inside the tool are made to its copy in
    WeaponInventory too, and the copy still matches the store after both."""
    tool = inv(slot("JET1", 1, 100, 0, 0, "Technology"), slot(HASHED[1:], 1, 1, 1, 0, "Technology"))
    root = testing.obfuscated({"PlayerStateData": {
        "ActiveMultioolIndex": 0, "WeaponInventory": tool,
        "Multitools": [{"Resource": {"Filename": "MODELS/A.SCENE.MBIN"}, "Store": tool}]}})
    store = ("PlayerStateData", "Multitools", 0, "Store")
    for edit in (ie.delete(root, ie.SlotRef(store, 0, "JET1", 0, 0)),
                 ie.move(root, ie.SlotRef(store, 1, HASHED[1:], 1, 0), 2, 1)):
        mirrored = [c for c in edit.changes if "WeaponInventory" in c.where]
        assert len(mirrored) == len(edit.changes) // 2 and mirrored
        assert [c.where[2:] for c in mirrored] == [c.where[4:] for c in edit.changes
                                                    if "Multitools" in c.where]


def test_a_stack_is_copied_to_another_inventory_and_stays_where_it_was(world):
    live, _vault, data = world
    edit = write(world, lambda r: ie.copy_to(r, ref(live, "Inventory", "CASING"),
                                            where("Chest2Inventory"), 3, 1, data))
    assert edit.what.startswith("copy ") and not any(isinstance(c, api.Remove) for c in edit.changes)
    assert slots(live, "Inventory")[(1, 0)] == ("CASING", 3, 10)
    assert slots(live, "Chest2Inventory")[(3, 1)] == ("CASING", 3, 20)
    with pytest.raises(EditError, match="technology is installed once"):
        ie.copy_to(root_of(live), ref(live, "Inventory", "JET1"), where("Chest2Inventory"), 0, 0, data)


def test_an_egg_s_item_stays_with_its_egg(world):
    """^EGG<n> names Eggs[n-1] of its own save and context; as any stack it used to be
    duplicated, copied and moved to another save, naming another egg there."""
    live, vault, data = world
    root = save()
    root["BaseContext"]["PlayerStateData"]["Inventory"]["Slots"].append(slot("EGG1", 1, 1, 0, 1, "Product"))
    testing.write_steam_save(live, 1, root, name="Main", saved_at=int(__import__("time").time()) + 100)
    egg = ref(live, "Inventory", "EGG1")
    here = root_of(live)
    for build in (lambda: ie.duplicate(here, egg, 1, 1, data),
                  lambda: ie.copy_to(here, egg, where("Chest2Inventory"), 0, 0, data),
                  lambda: ie.copy_to_save(here, egg, here, where("Chest2Inventory"), data),
                  lambda: ie.move_to_save(here, egg, here, where("Chest2Inventory"), data)):
        with pytest.raises(EditError, match="(?i)egg"):
            build()
    assert ie.move_to(here, egg, where("Chest2Inventory"), 0, 0, data).what.startswith("move")


def test_an_egg_s_item_moves_anywhere_in_its_game_and_never_into_the_other(world):
    """Where an egg's item sits does not matter to the game (a
    ship, an exocraft, a storage container, the freighter); it names Eggs[n-1] of its own
    game, so it stays in that game."""
    live, _vault, data = world
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Inventory"]["Slots"].append(slot("EGG1", 1, 1, 0, 1, "Product"))
    psd["ShipOwnership"] = [{"Name": "Swift", "Resource": {
        "Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
        "Seed": [True, "0x51"]}, "Inventory": inv(group="Ship")}]
    psd["VehicleOwnership"] = [{"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
                                "Inventory": inv(group="Vehicle")}]
    root["ActiveContext"] = "Main"
    root["ExpeditionContext"] = {"PlayerStateData": {"Inventory": inv()}}
    testing.write_steam_save(live, 1, root, name="Main", saved_at=int(__import__("time").time()) + 100)
    there = ("BaseContext", "PlayerStateData", "Inventory")
    for to in (("BaseContext", "PlayerStateData", "ShipOwnership", 0, "Inventory"),
               ("BaseContext", "PlayerStateData", "VehicleOwnership", 0, "Inventory"),
               where("Chest2Inventory"), where("FreighterInventory")):
        held = ie.inventory(root_of(live), there)
        egg = next(s for s in held.slots if s.item == "EGG1")
        write(world, lambda r: ie.move_to(r, ie.SlotRef(there, egg.number, "EGG1", egg.x, egg.y),
                                          to, 0, 0, data))
        assert [s.item for s in ie.inventory(root_of(live), to).slots] == ["EGG1"]
        there = to
    egg = ie.inventory(root_of(live), there).slots[0]
    with pytest.raises(EditError, match="its game"):
        ie.move_to(root_of(live), ie.SlotRef(there, egg.number, "EGG1", egg.x, egg.y),
                   ("ExpeditionContext", "PlayerStateData", "Inventory"), 0, 0, data)


def test_an_egg_moves_to_another_inventory_of_its_save_and_says_why_when_it_cannot(world):
    """Across stack groups the move found no limit; the refusals pointed to
    the card's copy, which goes only to other saves."""
    live, vault, data = world
    root = save()
    root["BaseContext"]["PlayerStateData"]["Inventory"]["Slots"].append(slot("EGG1", 1, 1, 0, 1, "Product"))
    testing.write_steam_save(live, 1, root, name="Main", saved_at=int(__import__("time").time()) + 100)
    write(world, lambda r: ie.move_to(r, ref(live, "Inventory", "EGG1"), where("FreighterInventory"), 0, 0, data))
    assert slots(live, "FreighterInventory")[(0, 0)] == ("EGG1", 1, 1)
    with pytest.raises(EditError, match="Eggs cannot be duplicated"):
        ie.duplicate(root_of(live), ref(live, "FreighterInventory", "EGG1"), 1, 1, data)


def test_a_substance_or_product_the_save_marks_damaged_is_not_repaired():
    """The game draws damage only on technology at
    DamageFactor 1.0 or more; a substance's or a product's DamageFactor is never shown, so
    nothing is repaired there (real saves hold 37 such slots, all normal in the game)."""
    raw = save()
    raw["BaseContext"]["PlayerStateData"]["Chest2Inventory"] = inv(
        slot("OXYGEN", 5, 9999, 0, 0, damage=1.0), slot("CASING", 1, 20, 1, 0, "Product", damage=1.0),
        group="Chest")
    root = testing.obfuscated(raw)
    chest = where("Chest2Inventory")
    with pytest.raises(EditError, match="not damaged"):
        ie.repair(root, ie.SlotRef(chest, 0, "OXYGEN", 0, 0))
    with pytest.raises(EditError, match="Nothing here is damaged"):
        ie.repair_all(root, chest)


# --- damage set on purpose -------------------------------------------------------------------

def test_a_technology_is_damaged_as_the_game_breaks_it_and_repaired_again(world):
    """A technology at DamageFactor 1.0, installed, is drawn broken."""
    live, _vault, data = world
    edit = write(world, lambda r: ie.damage(r, ref(live, "Inventory", HASHED), data))
    assert edit.what.startswith("damage ")
    hurt = next(s for s in ie.inventory(root_of(live), where("Inventory")).slots if s.x == 3)
    assert (hurt.damage, hurt.installed) == (1.0, True) and ie.broken(hurt)
    write(world, lambda r: ie.repair(r, ref(live, "Inventory", HASHED), data))
    mended = next(s for s in ie.inventory(root_of(live), where("Inventory")).slots if s.x == 3)
    assert mended.damage == 0.0 and not ie.broken(mended)


def test_only_a_technology_is_damaged_as_an_item_and_only_once(world):
    live, _vault, data = world
    root = root_of(live)
    with pytest.raises(EditError, match="damage the slot"):
        ie.damage(root, ref(live, "Inventory", "OXYGEN"), data)
    write(world, lambda r: ie.damage(r, ref(live, "Inventory", HASHED), data))
    with pytest.raises(EditError, match="already"):
        ie.damage(root_of(live), ref(live, "Inventory", HASHED), data)


def _broken_marks(root, field_where, cells) -> Edit:
    """The Broken entries Savecraft's Damage the slot wrote before 0.0.1 (the game drops
    what such a slot holds on load)."""
    found = ie.inventory(root, field_where)
    return Edit("mark", (ie._specials(root, found, add=[(x, y, ie.BROKEN_SLOT)
                                                        for x, y in cells]),))


def test_an_exosuit_s_slot_is_not_damaged(world):
    """The game damages an empty
    slot of a ship or a multi-tool only (tests/test_damaged_slots.py)."""
    live, _vault, _data = world
    with pytest.raises(EditError, match="ship's or a multi-tool's"):
        ie.damage_slot(root_of(live), where("Inventory"), 1, 1)


def test_an_old_broken_mark_is_repaired_and_what_the_slot_holds_stays(world):
    """A Broken entry, on a slot holding a substance or on an empty one (written before 0.0.1),
    goes with Repair the slot, Repair all slots and Repair all."""
    live, _vault, _data = world
    inv = where("Inventory")
    write(world, lambda r: _broken_marks(r, inv, [(0, 0), (1, 1)]))  # Oxygen; empty
    now = ie.inventory(root_of(live), inv)
    assert ie.broken_slots(now) == {(0, 0), (1, 1)} and ie.dropped_on_load(now) == {(0, 0)}
    write(world, lambda r: ie.repair_slot(r, inv, 0, 0))
    assert ie.broken_slots(ie.inventory(root_of(live), inv)) == {(1, 1)}
    assert slots(live, "Inventory")[(0, 0)][0] == "OXYGEN"          # what it holds stays
    with pytest.raises(EditError, match="not damaged"):
        ie.repair_slot(root_of(live), inv, 0, 0)
    write(world, lambda r: ie.repair_all(r, inv))                   # the slot is mended too
    assert ie.broken_slots(ie.inventory(root_of(live), inv)) == set()


def test_every_damaged_slot_is_repaired_at_once_and_nothing_else(world):
    """With any damaged slots, Repair all slots is offered. What a
    slot holds stays as it is, a damaged technology too."""
    live, _vault, data = world
    inv = where("Inventory")
    write(world, lambda r: ie.damage(r, ref(live, "Inventory", HASHED), data))
    write(world, lambda r: _broken_marks(r, inv, [(0, 0), (1, 1)]))
    edit = write(world, lambda r: ie.repair_slots(r, inv))
    assert edit.what == "repair 2 damaged slots of Exosuit"
    now = ie.inventory(root_of(live), inv)
    assert ie.broken_slots(now) == set()
    assert any(ie.needs_repair(s) for s in now.slots)              # the technology: as it was
    with pytest.raises(EditError, match="No slot here is damaged"):
        ie.repair_slots(root_of(live), inv)


def _two_stacks(tmp_path, first, second):
    """Slot 1 whose exosuit holds two stacks of one item at (0, 0) and (1, 0)."""
    root = save()
    root["BaseContext"]["PlayerStateData"]["Inventory"]["Slots"] = [
        slot("OXYGEN", first, 9999, 0, 0), slot("OXYGEN", second, 9999, 1, 0)]
    live = tmp_path / "st_76561198000000002"
    testing.write_steam_save(live, 1, root, name="Main")
    return live


def test_a_stack_dropped_on_a_stack_of_the_same_item_joins_it(world, tmp_path):
    """2/9999 dragged onto 76/9999 of the same item should merge, as
    the game does."""
    _live, vault, data = world
    live = _two_stacks(tmp_path, 2, 76)
    first = ie.inventory(root_of(live), where("Inventory")).slots[0]
    edit = write((live, vault, data), lambda r: ie.move(
        r, ie.SlotRef(where("Inventory"), first.number, "OXYGEN", 0, 0), 1, 0, data))
    assert "merge" in edit.what
    assert slots(live, "Inventory") == {(1, 0): ("OXYGEN", 78, 9999)}


def test_what_does_not_fit_stays_behind(world, tmp_path):
    _live, vault, data = world
    live = _two_stacks(tmp_path, 9000, 2000)
    first = ie.inventory(root_of(live), where("Inventory")).slots[0]
    write((live, vault, data), lambda r: ie.move(
        r, ie.SlotRef(where("Inventory"), first.number, "OXYGEN", 0, 0), 1, 0, data))
    assert slots(live, "Inventory") == {(0, 0): ("OXYGEN", 1001, 9999),
                                        (1, 0): ("OXYGEN", 9999, 9999)}


def test_onto_a_full_stack_of_the_same_item_they_swap(world, tmp_path):
    _live, vault, data = world
    live = _two_stacks(tmp_path, 5, 9999)
    first = ie.inventory(root_of(live), where("Inventory")).slots[0]
    edit = write((live, vault, data), lambda r: ie.move(
        r, ie.SlotRef(where("Inventory"), first.number, "OXYGEN", 0, 0), 1, 0, data))
    assert "swap" in edit.what
    assert slots(live, "Inventory") == {(1, 0): ("OXYGEN", 5, 9999), (0, 0): ("OXYGEN", 9999, 9999)}


def test_a_move_or_copy_into_a_special_container_follows_add_item_s_rule(world):
    """A Memory Fragment moved into the Bait Box: the game keeps and ignores a wrong item there, so
    Savecraft refuses it, as Add item does; moving one out needs no rule."""
    live, _vault, data = world
    root = save()
    psd = root["BaseContext"]["PlayerStateData"]
    psd["FishBaitBoxInventory"] = inv(group="Chest")
    root_ = testing.obfuscated(root)
    casing = next(s for s in ie.inventory(root_, where("Inventory")).slots if s.item == "CASING")
    sref = ie.SlotRef(where("Inventory"), casing.number, "CASING", casing.x, casing.y)
    for make in (ie.move_to, ie.copy_to):
        with pytest.raises(EditError, match="Bait Box|bait"):
            make(root_, sref, where("FishBaitBoxInventory"), 0, 0, data)
    with pytest.raises(EditError, match="Bait Box|bait"):
        ie.move_to_save(root_, sref, root_, where("FishBaitBoxInventory"), data)
