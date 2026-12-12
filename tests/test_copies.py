"""Copy a multi-tool or a ship into another live save (phase 8): only the destination is
written, through the core into a temp vault; the copy is the source's entry, every field kept."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"
SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
CORVETTE = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"
HASHED = "^" + bytes.fromhex("8080B7B5DD85").decode("utf-8", "surrogateescape")

#: A freighter the game owns (``CurrentFreighter.Filename`` set): its inventories take eggs.
FREIGHTER_OWNED = {"Filename": "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTERS/"
                                "CAPITALFREIGHTER_PROC.SCENE.MBIN"}


def tool(name, seed):
    return {"Name": name, "Resource": {"Filename": TOOL, "Seed": [True, f"0x{seed:X}"]},
            "Seed": [True, f"0x{seed:X}"], "Store": {"Slots": [
                {"Type": {"InventoryType": "Technology"}, "Id": HASHED, "Amount": 1,
                 "MaxAmount": 1, "Index": {"X": 0, "Y": 0}}],
                "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(3)], "Width": 3, "Height": 1},
            "Layout": {"Slots": 10}, "IsLarge": False}


def empty_tool():
    return {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Seed": [False, "0x0"],
            "Store": {"Slots": []}}


def hold():
    """An empty ship inventory as the game keeps one."""
    return {"Slots": [], "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(4)],
            "Width": 4, "Height": 1}


def ship(name, model=SHIP, seed=0x51):
    return {"Name": name, "Resource": {"Filename": model, "Seed": [True, f"0x{seed:X}"]},
            "Inventory": hold()}


def empty_ship():
    return {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": hold()}


def save(name, tools, ships, colours):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "PrimaryShip": 0, "Multitools": tools,
        "ShipOwnership": ships, "ShipUsesLegacyColours": colours}}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000),
                                            ship("Old", seed=0x60)],
                                           [False, False, True]), name="Source")
    testing.write_steam_save(live, 2, save("Target", [tool("Mine", 9), empty_tool()],
                                           [ship("Home", seed=0x70), empty_ship(), empty_ship()],
                                           [False, False, False]), name="Target")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield live, vault


def root_of(live, slot):
    return api.read_member(api.scan_save_dir(live).slots[slot].newest).root


def asset(root, kind, name):
    return next(a for a in api.assets_of(root) if a.kind == kind and a.name == name)


def copy_into_target(live, vault, kind, name):
    source = root_of(live, 1)
    wanted = asset(source, kind, name)
    ready = writer.prepare(Place(live, "steam", 2, "A"),
                           lambda target: copies.copy_asset(source, wanted, target),
                           vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    return wanted, ready.edit


def test_a_multitool_is_copied_into_a_free_slot_exactly(world):
    live, vault = world
    before = (live / "save.hg").read_bytes()
    wanted, edit = copy_into_target(live, vault, "multitool", "Spark")
    assert edit.what == "copy 'Spark' in from another save"
    target = root_of(live, 2)
    copied = asset(target, "multitool", "Spark")
    assert (copied.index, copied.key) == (1, wanted.key)
    assert copies.same_entry(root_of(live, 1), wanted, target, copied)     # every field, the hashed id too
    assert (live / "save.hg").read_bytes() == before                        # the source is untouched


def test_a_ship_is_copied_with_its_colour_flag(world):
    live, vault = world
    copy_into_target(live, vault, "ship", "Old")
    target = root_of(live, 2)
    assert asset(target, "ship", "Old").index == 1
    assert api.items(target, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours") == [
        False, True, False]


def test_what_cannot_be_copied_is_refused(world):
    live, _vault = world
    source, target = root_of(live, 1), root_of(live, 2)
    with pytest.raises(EditError, match="no interior"):        # its save keeps none for it
        copies.copy_asset(source, asset(source, "corvette", "Hall"), target)
    full = save("Full", [tool("A", 1), tool("B", 2)], [ship("X")], [False])
    with pytest.raises(EditError, match="no free multi-tool slot"):
        copies.copy_asset(source, asset(source, "multitool", "Spark"), testing.obfuscated(full))
    gone = asset(source, "multitool", "Spark")
    emptied = save("Source", [empty_tool()], [], [])
    with pytest.raises(EditError, match="no longer holds"):
        copies.copy_asset(testing.obfuscated(emptied), gone, target)



def move_into_target(live, vault, kind, name):
    source = root_of(live, 1)
    wanted = asset(source, kind, name)
    ready = writer.prepare_move(
        Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A"),
        lambda src, dst: copies.move_asset(src, wanted, dst), vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    result = writer.write(ready, ready.plan.confirmations)
    assert result.status == "done", result.text
    return wanted, ready


def names(root, kind):
    return [a.name for a in api.assets_of(root) if a.kind == kind]


def test_a_ship_moves_to_another_save_in_one_write_and_back_in_one_undo(world):
    live, vault = world
    before = {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")}
    _wanted, ready = move_into_target(live, vault, "ship", "Old")
    assert ready.edit.what == "move 'Old' in from another save"
    assert "Old" not in names(root_of(live, 1), "ship") and "Old" in names(root_of(live, 2), "ship")
    assert names(root_of(live, 1), "ship") == ["Swift"]          # Hall is a corvette
    (change,) = writer.changes(vault)
    assert change["undoable"] and [a["slot"] for a in change["also"]] == [1]
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    after = {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")}
    assert after == before


def test_the_ship_or_tool_in_use_is_never_moved(world):
    live, _vault = world
    source, target = root_of(live, 1), root_of(live, 2)
    with pytest.raises(EditError, match="in use"):
        copies.move_asset(source, asset(source, "ship", "Swift"), target)      # PrimaryShip 0
    with pytest.raises(EditError, match="in use"):
        copies.move_asset(source, asset(source, "multitool", "Spark"), target)  # active 0


def test_a_move_holds_back_older_undos_on_both_saves(world):
    """A change to the target save made before the move cannot be undone past the move."""
    live, vault = world
    ready = writer.prepare(Place(live, "steam", 2, "A"),
                           lambda r: edits.rename_save(r, "Renamed"), vault_root=vault,
                           live_dirs=[live])
    writer.write(ready, ready.plan.confirmations)
    move_into_target(live, vault, "ship", "Old")
    moved, renamed = writer.changes(vault)
    assert moved["undoable"] and not renamed["undoable"]


NPC = "MODELS/COMMON/PLAYER/PLAYERCHARACTER/NPCGEK.SCENE.MBIN"


def pilot(seed):
    return {"NPCResource": {"Filename": NPC, "Seed": [True, f"0x{seed:X}"]},
            "ShipResource": {"Filename": SHIP, "Seed": [True, f"0x{seed + 1:X}"]},
            "TraitsSeed": f"0x{seed + 2:X}", "PilotRank": 2}


def empty_pilot():
    return {"NPCResource": {"Filename": "", "Seed": [False, "0x0"]},
            "ShipResource": {"Filename": "", "Seed": [False, "0x0"]}, "TraitsSeed": "0x0",
            "PilotRank": 0}


def squadron(live, slot_no, pilots, unlocked):
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["SquadronPilots"], psd["SquadronUnlockedPilotSlots"] = pilots, unlocked
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def pilots_of(root):
    return [a.index for a in api.assets_of(root) if a.kind == "pilot"]


def test_a_squadron_pilot_is_copied_into_an_unlocked_empty_slot_only(world):
    live, vault = world
    squadron(live, 1, [pilot(0x10), empty_pilot(), empty_pilot(), empty_pilot()],
             [True, False, False, False])
    squadron(live, 2, [pilot(0x40), empty_pilot(), empty_pilot(), empty_pilot()],
             [True, False, True, False])                   # slot 1 is empty but locked
    before = (live / "save.hg").read_bytes()
    wanted, edit = copy_into_target(live, vault, "pilot", "")
    assert edit.what == "copy a squadron pilot in from another save"
    target = root_of(live, 2)
    assert pilots_of(target) == [0, 2]
    copied = next(a for a in api.assets_of(target) if a.kind == "pilot" and a.index == 2)
    assert copied.key == wanted.key and copies.same_entry(root_of(live, 1), wanted, target, copied)
    assert (live / "save.hg").read_bytes() == before


def test_a_squadron_without_an_unlocked_empty_slot_unlocks_one_after_asking(world):
    """S24: unlocking is allowed too. The game sells the slot; here it is free,
    and the user is asked first (Edit.ask)."""
    live, vault = world
    squadron(live, 1, [pilot(0x10), empty_pilot(), empty_pilot(), empty_pilot()],
             [True, False, False, False])
    squadron(live, 2, [pilot(0x40), empty_pilot(), empty_pilot(), empty_pilot()],
             [True, False, False, False])
    source, target = root_of(live, 1), root_of(live, 2)
    edit = copies.copy_asset(source, asset(source, "pilot", ""), target)
    assert "unlock" in edit.ask.lower()
    _wanted, _edit = copy_into_target(live, vault, "pilot", "")
    after = root_of(live, 2)
    assert pilots_of(after) == [0, 1]
    assert api.items(after, "BaseContext", "PlayerStateData", "SquadronUnlockedPilotSlots") == [
        True, True, False, False]


def test_a_full_squadron_takes_no_pilot(world):
    live, _vault = world
    squadron(live, 1, [pilot(0x10), empty_pilot()], [True, False])
    squadron(live, 2, [pilot(0x40), pilot(0x50)], [True, False])
    source, target = root_of(live, 1), root_of(live, 2)
    with pytest.raises(EditError, match="no free squadron pilot slot"):
        copies.copy_asset(source, asset(source, "pilot", ""), target)


def test_a_squadron_pilot_moves_and_its_slot_is_left_empty(world):
    live, vault = world
    squadron(live, 1, [pilot(0x10), pilot(0x20), empty_pilot(), empty_pilot()],
             [True, True, False, False])
    squadron(live, 2, [empty_pilot(), empty_pilot(), empty_pilot(), empty_pilot()],
             [True, False, False, False])
    before = {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")}
    source = root_of(live, 1)
    wanted = next(a for a in api.assets_of(source) if a.kind == "pilot" and a.index == 1)
    ready = writer.prepare_move(
        Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A"),
        lambda src, dst: copies.move_asset(src, wanted, dst), vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert pilots_of(root_of(live, 1)) == [0] and pilots_of(root_of(live, 2)) == [0]
    assert api.items(root_of(live, 1), "BaseContext", "PlayerStateData", "SquadronPilots")[1] == \
        testing.obfuscated(empty_pilot())
    (change,) = writer.changes(vault)
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert {n: (live / n).read_bytes() for n in ("save.hg", "save3.hg")} == before


def two_contexts(base_ships, expedition_ships):
    def psd(ships):
        return {"ActiveMultioolIndex": 0, "PrimaryShip": 0, "Multitools": [tool("Spark", 7)],
                "ShipOwnership": ships, "ShipUsesLegacyColours": [False] * len(ships)}
    return testing.obfuscated({"CommonStateData": {"SaveName": "Two"}, "ActiveContext": "Season",
                               "BaseContext": {"PlayerStateData": psd(base_ships)},
                               "ExpeditionContext": {"PlayerStateData": psd(expedition_ships)}})


def test_an_expedition_asset_is_copied_and_moved_within_the_expedition(world):
    """An asset of the expedition goes to the other save's expedition, not its main
    game, unless asked."""
    source = two_contexts([ship("Swift"), empty_ship()], [ship("Swift"), ship("Trip", seed=0x99), empty_ship()])
    target = two_contexts([ship("Home", seed=0x70), empty_ship()], [ship("Home", seed=0x70), empty_ship()])
    trip = next(a for a in api.assets_of(source) if a.name == "Trip")
    assert trip.context == "expedition"
    (change,) = copies.copy_asset(source, trip, target).changes
    assert change.where[0] == "ExpeditionContext"
    _leave, arrive = copies.move_asset(source, trip, target)
    assert arrive.changes[0].where[0] == "ExpeditionContext"


def crashed_move(live, vault, point, nth=1):
    """A move of 'Old' that dies at ``point`` (core.testing.crash_during)."""
    source = root_of(live, 1)
    wanted = asset(source, "ship", "Old")
    ready = writer.prepare_move(
        Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A"),
        lambda src, dst: copies.move_asset(src, wanted, dst), vault_root=vault, live_dirs=[live])
    with testing.crash_during(ready.session, point, nth):
        with pytest.raises(testing.SimulatedCrash):
            writer.write(ready, ready.plan.confirmations)


def test_an_older_undo_waits_for_a_move_that_stopped_after_both_saves_were_written(world):
    """The move is finished when the next session opens, so the change before it
    is no longer the newest on the source save and is not undone past the move."""
    live, vault = world
    ready = writer.prepare(Place(live, "steam", 1, "A"), lambda r: edits.rename_save(r, "Renamed"),
                           vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    crashed_move(live, vault, "after_validated")
    older = next(c for c in writer.changes(vault) if c["what"].startswith("rename the save"))
    with pytest.raises(EditError, match="newest change"):
        writer.prepare_undo(older, vault_root=vault, live_dirs=[live])
    moved = writer.changes(vault)[0]
    assert moved["what"].startswith("move 'Old'") and moved["undoable"]


def test_a_move_that_stops_between_the_saves_never_loses_what_it_moves(world):
    """The save it lands in is written first. When the write dies between the
    two and the game then saves the other one, leaving it as it is keeps the ship in a save
    (in both, at worst), never in neither."""
    live, vault = world
    files = {1: ("save.hg", "mf_save.hg"), 2: ("save3.hg", "mf_save3.hg")}
    before = {n: [(live / f).read_bytes() for f in fs] for n, fs in files.items()}
    crashed_move(live, vault, "staged:1", 2)            # the second save's write dies
    unwritten = [n for n, fs in files.items() if [(live / f).read_bytes() for f in fs] == before[n]]
    assert len(unwritten) == 1
    (n,) = unwritten
    played = save("Source" if n == 1 else "Target", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)]
                  if n == 1 else [ship("Home", seed=0x70), empty_ship(), empty_ship()],
                  [False, False, True] if n == 1 else [False, False, False])
    testing.write_steam_save(live, n, played, name="Source" if n == 1 else "Target",
                             play_time=600, saved_at=2_000_000_000)   # the game saved it since
    with pytest.raises(writer.Interrupted) as stopped:
        writer.open_session(vault, [live])
    for item in stopped.value.pending:
        writer.resolve(stopped.value.session, item.op_id, "leave")
    held = names(root_of(live, 1), "ship") + names(root_of(live, 2), "ship")
    assert "Old" in held


def test_each_save_of_a_move_is_labelled_in_the_vault_as_what_happened_to_it(world):
    """The source's kept version says the ship went out, not that it came in."""
    live, vault = world
    move_into_target(live, vault, "ship", "Old")
    labels = sorted(e.origin["what"] for e in api.open_vault(vault).entries()
                    if isinstance(getattr(e, "origin", None), dict) and "edit_of" in e.origin)
    assert labels == ["move 'Old' in from another save", "move 'Old' out to another save"]


def test_an_undo_of_a_move_that_stops_between_the_saves_never_loses_what_it_moved(world):
    """The undo puts the ship back in its own save first (in the core)."""
    live, vault = world
    move_into_target(live, vault, "ship", "Old")
    (change,) = writer.changes(vault)
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    with testing.crash_during(session, "staged:1", 2):
        with pytest.raises(testing.SimulatedCrash):
            writer.undo(session, plan, change, plan.confirmations)
    held = names(root_of(live, 1), "ship") + names(root_of(live, 2), "ship")
    assert "Old" in held


def look(chosen=False):
    """A ship's look as CharacterCustomisationData keeps one (nothing chosen, or chosen)."""
    return {"SelectedPreset": "^", "CustomData": {
        "DescriptorGroups": ["^SHIP_PART"] if chosen else [], "PaletteID": "^",
        "Colours": [{"Palette": "^PAINT", "Colour": [0.5, 0.2, 0.1, 1.0]}] if chosen else [],
        "TextureOptions": [], "BoneScales": [], "Scale": 1.0}}


def with_looks(live, slot_no, root, looks):
    root["BaseContext"]["PlayerStateData"]["CharacterCustomisationData"] = looks
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def test_a_ship_takes_its_look_along_and_never_a_look_left_in_the_slot(world):
    """A ship's customised look is kept apart from the ship (CharacterCustomisationData, at
    copies.look_index): it goes with the copy, and an empty one clears what a ship the
    target slot held before left there."""
    live, vault = world
    source = save("Source", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)],
                  [False, False, True])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(2)] = look(chosen=True)                 # Old was painted
    with_looks(live, 1, source, looks)
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    left = [look() for _ in range(26)]
    left[copies.look_index(1)] = look(chosen=True)                  # a sold ship's look
    left[copies.look_index(1)]["CustomData"]["Scale"] = 2.0
    with_looks(live, 2, target, left)
    copy_into_target(live, vault, "ship", "Old")
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(1)] == testing.obfuscated(look(chosen=True))
    sold = look(chosen=True)
    sold["CustomData"]["Scale"] = 3.0                               # left in slot 2 as well
    left = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), ship("Old", seed=0x60), empty_ship()],
                  [False, True, False])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(1)] = look(chosen=True)
    looks[copies.look_index(2)] = sold
    with_looks(live, 2, target, looks)
    assert left is not None
    copy_into_target(live, vault, "ship", "Swift")                  # never customised
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(2)] == testing.obfuscated(look())  # the sold ship's look is gone


def test_the_look_index_is_the_game_s():
    assert [copies.look_index(i) for i in range(12)] == [3, 4, 5, 6, 7, 8, 17, 18, 19, 20, 21, 22]


def test_a_ship_from_a_save_keeping_no_look_clears_the_one_left_in_the_slot(world):
    """A source that keeps fewer looks gave none, and the target slot kept the
    look a sold ship left there."""
    live, vault = world
    source = save("Source", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)],
                  [False, False, True])
    with_looks(live, 1, source, [look() for _ in range(4)])         # none for slot 2
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    left = [look() for _ in range(26)]
    left[copies.look_index(1)] = look(chosen=True)
    with_looks(live, 2, target, left)
    copy_into_target(live, vault, "ship", "Old")
    held = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(1)] == testing.obfuscated(look())


def test_a_moved_ship_takes_its_look_and_leaves_none_behind(world):
    """The slot it left kept its look, which a ship put there later took over."""
    live, vault = world
    source = save("Source", [tool("Spark", 7), empty_tool()],
                  [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000), ship("Old", seed=0x60)],
                  [False, False, True])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(2)] = look(chosen=True)
    with_looks(live, 1, source, looks)
    target = save("Target", [tool("Mine", 9), empty_tool()],
                  [ship("Home", seed=0x70), empty_ship(), empty_ship()], [False, False, False])
    with_looks(live, 2, target, [look() for _ in range(26)])
    move_into_target(live, vault, "ship", "Old")
    src = api.items(root_of(live, 1), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    dst = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert src[copies.look_index(2)] == testing.obfuscated(look())
    assert dst[copies.look_index(1)] == testing.obfuscated(look(chosen=True))


NOMAD = "MODELS/COMMON/VEHICLES/HOVERCRAFT/HOVERCRAFT.SCENE.MBIN"


def exocraft(name, location=0, cargo=False, model=NOMAD):
    """A VehicleOwnership entry as the game keeps one (its fields on every real save)."""
    stack = {"Type": {"InventoryType": "Substance"}, "Id": "^FUEL1", "Amount": 50,
             "MaxAmount": 250, "Index": {"X": 0, "Y": 0}}
    return {"Name": name, "Resource": {"Filename": model, "Seed": [False, "0x0"]},
            "Inventory": dict(hold(), Slots=[stack] if cargo else []),
            "Inventory_TechOnly": hold(), "Inventory_Cargo": hold(),
            "InventoryLayout": {"Slots": 4}, "Location": location,
            "Position": [float(location), 1.0, 2.0], "Direction": [0.0, 0.0, 1.0],
            "VehicleCargo": []}


def garage(live, slot_no, vehicles):
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["VehicleOwnership"], psd["PrimaryVehicle"] = vehicles, 0
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def vehicles_of(root):
    return api.items(root, "BaseContext", "PlayerStateData", "VehicleOwnership")


def test_an_exocraft_is_copied_into_the_slot_of_its_type_where_the_target_left_its_own(world):
    live, vault = world
    garage(live, 1, [exocraft(""), exocraft("Dune", location=0x1234, cargo=True)])
    garage(live, 2, [exocraft(""), exocraft("", location=0x77)])
    wanted, edit = copy_into_target(live, vault, "exocraft", "Dune")
    assert edit.what == "copy exocraft 'Dune' in from another save, in place of that save's own"
    source, target = vehicles_of(root_of(live, 1))[1], vehicles_of(root_of(live, 2))[1]
    kept = testing.obfuscated({"Location": 0x77, "Position": [float(0x77), 1.0, 2.0],
                               "Direction": [0.0, 0.0, 1.0]})
    assert target == dict(source, **kept)
    assert api.get(target, "Name") == "Dune" and api.items(target, "Inventory", "Slots")


def exo_look(preset, parts=()):
    return {"SelectedPreset": preset, "CustomData": {
        "DescriptorGroups": list(parts), "PaletteID": "^", "Colours": [], "TextureOptions": [],
        "BoneScales": [], "Scale": 1.0}}


def test_an_exocraft_brings_its_look(world):
    """Its look is at its type's place in CharacterCustomisationData (Bike 9 ... Mech 14,
    the Buggy's at 1, likely); the target's look of that type is replaced."""
    live, vault = world
    for slot_no, chosen in ((1, exo_look("^DEFAULT_VEHICLE", ["^BIKE_RED"])), (2, exo_look("^DEFAULT_VEHICLE"))):
        root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                    [ship("Swift")], [False])
        psd = root["BaseContext"]["PlayerStateData"]
        psd["VehicleOwnership"] = [exocraft(""), exocraft("Dune" if slot_no == 1 else "", location=0x77)]
        psd["PrimaryVehicle"] = 0
        psd["CharacterCustomisationData"] = [exo_look("^") for _ in range(26)]
        psd["CharacterCustomisationData"][9] = chosen
        testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")
    copy_into_target(live, vault, "exocraft", "Dune")
    looks = api.items(root_of(live, 2), "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert api.items(looks[9], "CustomData", "DescriptorGroups") == ["^BIKE_RED"]
    assert api.get(looks[3], "SelectedPreset") == "^"                    # a ship's look: untouched


def test_an_exocraft_goes_only_over_the_target_s_own_of_its_type(world):
    """S21: copy an exocraft only over the target's existing one of the same type,
    never into a slot that save never used."""
    live, _vault = world
    garage(live, 1, [exocraft(""), exocraft("Dune", location=0x1234, cargo=True)])
    garage(live, 2, [exocraft(""), exocraft("")])
    source = root_of(live, 1)
    with pytest.raises(EditError, match="has none of this type yet"):
        copies.copy_asset(source, asset(source, "exocraft", "Dune"), root_of(live, 2))


def test_technology_the_target_has_no_recipe_for_is_warned_about(world):
    """Warn, and offer to cancel, before an exocraft brings technology that save has
    not learned."""
    live, _vault = world
    dune = exocraft("Dune", location=0x1234)
    dune["Inventory_TechOnly"] = dict(hold(), Slots=[
        {"Type": {"InventoryType": "Technology"}, "Id": "^VEHICLE_BOOST", "Amount": 100,
         "MaxAmount": 100, "Index": {"X": 0, "Y": 0}},
        {"Type": {"InventoryType": "Technology"}, "Id": "^VEHICLE_GUN", "Amount": 100,
         "MaxAmount": 100, "Index": {"X": 1, "Y": 0}}])
    garage(live, 1, [exocraft(""), dune])
    garage(live, 2, [exocraft(""), exocraft("Mine", location=0x77)])
    target = root_of(live, 2)
    known = ["^VEHICLE_GUN"]
    target_raw = testing.obfuscated({"x": known})
    psd_ = ("BaseContext", "PlayerStateData")
    node = target
    for step in psd_:
        node = api.get(node, step)
    node[next(iter(testing.obfuscated({"KnownTech": 0})))] = next(iter(target_raw.values()))
    source = root_of(live, 1)
    edit = copies.copy_asset(source, asset(source, "exocraft", "Dune"), target)
    assert "VEHICLE_BOOST" in edit.ask and "VEHICLE_GUN" not in edit.ask
    assert "no recipe" in edit.ask
    # with the game data, by the name the game shows
    named = copies.copy_asset(source, asset(source, "exocraft", "Dune"), target,
                              names={"VEHICLE_BOOST": "Exocraft Boosters"}.get)
    assert "Exocraft Boosters" in named.ask and "VEHICLE_BOOST" not in named.ask


def test_an_exocraft_is_never_moved_and_one_alike_is_not_copied_again(world):
    live, vault = world
    garage(live, 1, [exocraft(""), exocraft("Dune", location=0x1234, cargo=True)])
    garage(live, 2, [exocraft(""), exocraft("Dune", location=0x99, cargo=True)])
    source, target = root_of(live, 1), root_of(live, 2)
    dune = asset(source, "exocraft", "Dune")
    with pytest.raises(EditError, match="already"):
        copies.copy_asset(source, dune, target)
    with pytest.raises(EditError, match="copied"):
        copies.move_asset(source, dune, target)


def test_an_exocraft_of_another_layout_is_refused(world):
    live, _vault = world
    garage(live, 1, [exocraft(""), exocraft("Dune", location=0x1234)])
    older = exocraft("")
    del older["VehicleCargo"]
    garage(live, 2, [exocraft(""), older])
    source = root_of(live, 1)
    with pytest.raises(EditError, match="another game version"):
        copies.copy_asset(source, asset(source, "exocraft", "Dune"), root_of(live, 2))


def test_a_blank_look_comes_from_a_ship_s_place_with_nothing_chosen():
    """The first look with no parts and no colours was taken, from any place: an
    exocraft's (its own preset) at index 0 went onto a ship."""
    vehicle = dict(look(), SelectedPreset="^DEFAULT_VEHICLE")
    scaled = look()
    scaled["CustomData"]["BoneScales"] = [{"Bone": "^X", "Scale": 2.0}]
    looks = [vehicle] + [look() for _ in range(25)]
    looks[copies.look_index(0)] = scaled
    psd = testing.obfuscated({"CharacterCustomisationData": looks})
    assert copies.blank_look(psd) == testing.obfuscated(look())
    assert copies.blank_look(testing.obfuscated({"CharacterCustomisationData": [vehicle]})) is None


def frigate(name, seed):
    """A FleetFrigates entry with the fields every real one has."""
    return {"CustomName": name, "DamageTaken": 0, "ForcedTraitsSeed": [False, "0x0"],
            "FrigateClass": {"FrigateClass": "Combat"}, "HomeSystemSeed": [True, "0x5"],
            "InventoryClass": {"InventoryClass": "C"}, "NumberOfTimesDamaged": 0,
            "Race": {"AlienRace": "Traders"}, "RepairsMade": 0,
            "ResourceSeed": [True, f"0x{seed:X}"], "Stats": [1, 2, 3, 4, 5],
            "TimeOfLastIncomeCollection": 0, "TotalNumberOfExpeditions": 2,
            "TotalNumberOfFailedEvents": 0, "TotalNumberOfSuccessfulEvents": 3,
            "TraitIDs": ["^TRAIT1"]}


def fleet(live, slot_no, frigates, freighter=True, expeditions=None):
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["FleetFrigates"] = frigates
    if expeditions is not None:
        psd["FleetExpeditions"] = expeditions
    psd["CurrentFreighter"] = {"Filename": "MODELS/COMMON/SPACECRAFT/FREIGHTERS/CAPITALFREIGHTER.SCENE.MBIN"
                               if freighter else "", "Seed": [True, "0x9"]}
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def frigates_of(root):
    return api.items(root, "BaseContext", "PlayerStateData", "FleetFrigates")


def test_a_frigate_is_copied_onto_the_end_of_the_target_s_fleet(world):
    live, vault = world
    fleet(live, 1, [frigate("Scout", 1), frigate("Hauler", 2)])
    fleet(live, 2, [frigate("Mine", 3)])
    _wanted, edit = copy_into_target(live, vault, "frigate", "Hauler")
    assert edit.what == "copy frigate 'Hauler' in from another save"
    held = frigates_of(root_of(live, 2))
    assert [api.get(f, "CustomName") for f in held] == ["Mine", "Hauler"]
    assert held[1] == frigates_of(root_of(live, 1))[1]


def test_a_frigate_needs_a_freighter_and_room_in_the_fleet(world):
    live, _vault = world
    fleet(live, 1, [frigate("Scout", 1)])
    source = root_of(live, 1)
    scout = asset(source, "frigate", "Scout")
    fleet(live, 2, [], freighter=False)
    with pytest.raises(EditError, match="no freighter"):
        copies.copy_asset(source, scout, root_of(live, 2))
    fleet(live, 2, [frigate(f"F{n}", 10 + n) for n in range(copies.FLEET_LIMIT)])
    with pytest.raises(EditError, match="full"):
        copies.copy_asset(source, scout, root_of(live, 2))
    older = frigate("Old", 4)
    del older["Stats"]
    fleet(live, 2, [older])
    with pytest.raises(EditError, match="another game version"):
        copies.copy_asset(source, scout, root_of(live, 2))
    fleet(live, 2, [])
    assert copies.copy_asset(source, scout, root_of(live, 2)).what.startswith("copy frigate")
    _leave, arrive = copies.move_asset(source, scout, root_of(live, 2))
    assert arrive.what.startswith("move frigate")


def pet(name, seed):
    """A Pets entry with the fields the game keeps (an empty one names no creature: "^")."""
    return {"CreatureID": "^QUAD_PET" if name is not None else "^", "CustomName": name or "",
            "CreatureSeed": [True, f"0x{seed:X}"], "CreatureSecondarySeed": [True, "0x2"],
            "BirthTime": 1_700_000_000 + seed, "Biome": {"Biome": "Lush"},
            "CreatureType": {"CreatureType": "Quad"}, "Descriptors": ["^PART"], "HasFur": True,
            "Traits": [0.1, 0.2, 0.3], "Moods": [0.5, 0.5]}


def accessories(n):
    return {"Data": [{"SelectedCustomisation": f"^ACC{n}"}, {"SelectedCustomisation": "^"},
                     {"SelectedCustomisation": "^"}]}


def kennel(live, slot_no, pets, unlocked, team=(-1, -1, -1)):
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Pets"], psd["UnlockedPetSlots"] = pets, unlocked
    psd["PetAccessoryCustomisation"] = [accessories(i if p["CustomName"] else 0)
                                        for i, p in enumerate(pets)]
    psd["PetBattleTeam"] = {"TeamMembers": [{"PetIndex": i} for i in team]}
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def pets_of(root):
    return [api.get(p, "CustomName") for p in
            api.items(root, "BaseContext", "PlayerStateData", "Pets")]


def accessories_of(root):
    return api.items(root, "BaseContext", "PlayerStateData", "PetAccessoryCustomisation")


def test_a_companion_is_copied_with_its_accessories_into_an_unlocked_empty_slot(world):
    live, vault = world
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2), pet(None, 0)], [True, True, True])
    kennel(live, 2, [pet("Mine", 3), pet(None, 0), pet(None, 0)], [True, False, True])
    _wanted, edit = copy_into_target(live, vault, "companion", "Fang")
    assert edit.what == "copy companion 'Fang' in from another save"
    target = root_of(live, 2)
    assert pets_of(target) == ["Mine", "", "Fang"]                   # slot 1 is locked
    assert accessories_of(target)[2] == accessories_of(root_of(live, 1))[1]


def test_a_companion_moves_and_leaves_an_empty_slot_but_never_out_of_the_battle_team(world):
    live, vault = world
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2)], [True, True], team=(0, -1, -1))
    kennel(live, 2, [pet("Mine", 3), pet(None, 0)], [True, True])
    source = root_of(live, 1)
    with pytest.raises(EditError, match="battle team"):
        copies.move_asset(source, asset(source, "companion", "Rex"), root_of(live, 2))
    move_into_target(live, vault, "companion", "Fang")
    assert pets_of(root_of(live, 1)) == ["Rex", ""] and pets_of(root_of(live, 2)) == ["Mine", "Fang"]
    assert accessories_of(root_of(live, 1))[1] == testing.obfuscated(accessories(0))


def test_a_save_without_an_unlocked_empty_companion_slot_unlocks_one_after_asking(world):
    live, vault = world
    kennel(live, 1, [pet("Rex", 1), pet("Fang", 2)], [True, True])
    kennel(live, 2, [pet("Mine", 3), pet(None, 0)], [True, False])
    source = root_of(live, 1)
    edit = copies.copy_asset(source, asset(source, "companion", "Rex"), root_of(live, 2))
    assert "unlock" in edit.ask.lower()
    move_into_target(live, vault, "companion", "Fang")             # a move unlocks one too
    after = root_of(live, 2)
    assert pets_of(after) == ["Mine", "Fang"] and pets_of(root_of(live, 1)) == ["Rex", ""]
    assert api.items(after, "BaseContext", "PlayerStateData", "UnlockedPetSlots") == [True, True]


def test_a_save_without_an_empty_companion_slot_takes_none(world):
    live, _vault = world
    kennel(live, 1, [pet("Rex", 1)], [True])
    kennel(live, 2, [pet("Mine", 3), pet("Also", 4)], [True, False])
    source = root_of(live, 1)
    with pytest.raises(EditError, match="no free companion slot"):
        copies.copy_asset(source, asset(source, "companion", "Rex"), root_of(live, 2))


def test_with_every_ship_s_place_in_use_a_blank_look_comes_from_a_place_with_a_ship_s_preset():
    """None was found, so a ship moved out left its look behind."""
    vehicle = dict(look(), SelectedPreset="^DEFAULT_VEHICLE")
    looks = [vehicle, vehicle, look()] + [look(chosen=True) for _ in range(23)]
    for at in range(26):
        if at not in {copies.look_index(i) for i in range(12)} and at > 2:
            looks[at] = vehicle
    assert copies.blank_look(testing.obfuscated({"CharacterCustomisationData": looks})) == \
        testing.obfuscated(look())


def test_an_exocraft_put_in_place_of_the_target_s_own_asks_first(world):
    """The target's own was replaced (name, inventory, cargo) with no question."""
    live, _vault = world
    garage(live, 1, [exocraft(""), exocraft("Dune", location=0x1234, cargo=True)])
    garage(live, 2, [exocraft(""), exocraft("Mine", location=0x77)])
    source = root_of(live, 1)
    edit = copies.copy_asset(source, asset(source, "exocraft", "Dune"), root_of(live, 2))
    assert "takes the place of its own 'Mine'" in edit.ask


def test_a_ship_gone_from_its_place_is_never_taken_for_another_with_the_same_key(world):
    """After Alpha moved, a second Move on the card (before the read)
    moved Beta, a copy of it with another name and inventory, at the nearest place."""
    live, _vault = world
    alpha, beta = ship("Alpha", seed=0x66), ship("Beta", seed=0x66)
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Swift"), alpha, beta], [False, False, False]),
                             name="Source")
    shown = asset(root_of(live, 1), "ship", "Alpha")
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Swift"), empty_ship(), beta], [False, False, False]),
                             name="Source", saved_at=int(__import__("time").time()) + 100)
    with pytest.raises(EditError, match="no longer holds it"):
        edits.find(root_of(live, 1), shown)


def test_a_ship_renamed_in_its_place_or_moved_with_its_name_is_still_found(world):
    live, _vault = world
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Swift"), ship("Alpha", seed=0x66)], [False, False]),
                             name="Source")
    shown = asset(root_of(live, 1), "ship", "Alpha")
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Swift"), ship("Renamed", seed=0x66)], [False, False]),
                             name="Source", saved_at=int(__import__("time").time()) + 100)
    assert edits.find(root_of(live, 1), shown).name == "Renamed"
    testing.write_steam_save(live, 1, save("Source", [tool("Spark", 7), empty_tool()],
                                           [ship("Alpha", seed=0x66), ship("Swift")], [False, False]),
                             name="Source", saved_at=int(__import__("time").time()) + 200)
    assert edits.find(root_of(live, 1), shown).index == 0


def egg_item(n, x=0, amount=1, most=1):
    return {"Type": {"InventoryType": "Product"}, "Id": f"^EGG{n}", "Amount": amount,
            "MaxAmount": most, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": 0}}


def egg(name, seed):
    """An Eggs entry with fields the game keeps."""
    return {"CreatureID": "^QUAD_PET", "CustomName": name, "CreatureSeed": [True, f"0x{seed:X}"],
            "SpeciesSeed": 7 + seed, "GenusSeed": 9 + seed, "BirthTime": 1_700_000_000 + seed,
            "LastEggTime": 1_700_000_100 + seed, "HasBeenSummoned": False,
            "AllowUnmodifiedReroll": True, "EggModified": False, "Biome": {"Biome": "Lush"},
            "Traits": [0.1, 0.2, 0.3]}


def empty_egg(**odd):
    """An empty Eggs entry as the game writes one (the new-game template)."""
    return dict({"CreatureID": "^", "CustomName": "", "CreatureSeed": [False, "0x0"],
                 "SpeciesSeed": 0, "GenusSeed": 0, "BirthTime": 0, "LastEggTime": 0,
                 "HasBeenSummoned": True, "AllowUnmodifiedReroll": True, "EggModified": False,
                 "Biome": {"Biome": "Lush"}, "Traits": [0.0, 0.0, 0.0]}, **odd)


def nest(live, slot_no, eggs, items, **more):
    root = save("Source" if slot_no == 1 else "Target", [tool("Spark", 7), empty_tool()],
                [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = eggs
    psd["Inventory"] = dict(hold(), Slots=items)
    psd.update(more)
    testing.write_steam_save(live, slot_no, root, name="Source" if slot_no == 1 else "Target")


def exosuit_items(root):
    return [(api.get(s, "Id"), api.get(s, "Index", "X")) for s in
            api.items(root, "BaseContext", "PlayerStateData", "Inventory", "Slots")]


def eggs_of(root, context="BaseContext"):
    return api.items(root, context, "PlayerStateData", "Eggs")


def sequencer(*items):
    """An egg sequencer's input, where real saves hold egg items too; not an
    inventory the core lists."""
    return [{"InventoryContainer": dict(hold(), Slots=list(items))}]


def test_an_egg_goes_in_as_a_pair_at_the_lowest_slot_no_item_there_names(world):
    """The game takes the entry at the lowest empty index i that no ^EGG<i+1> names
    anywhere in the save (a dead item would hatch it too), and one item ^EGG<i+1>, amount 1
    of 1."""
    live, vault = world
    nest(live, 1, [empty_egg(), egg("Speckled", 4)], [egg_item(2, amount=2, most=601)])
    nest(live, 2, [egg("Mine", 5), empty_egg(), empty_egg(), empty_egg()], [egg_item(1)],
         MaintenanceInteractions=sequencer(egg_item(2)))
    _wanted, edit = copy_into_target(live, vault, "egg", "Speckled")
    assert edit.what == "copy egg 'Speckled' in from another save, to Exosuit" and edit.ask == ""
    target = root_of(live, 2)
    eggs = eggs_of(target)
    assert api.get(eggs[2], "CustomName") == "Speckled" and eggs[2] == eggs_of(root_of(live, 1))[1]
    assert eggs[1] == testing.obfuscated(empty_egg())         # named by the sequencer's item
    assert exosuit_items(target) == [("^EGG1", 0), ("^EGG3", 1)]
    new = api.items(target, "BaseContext", "PlayerStateData", "Inventory", "Slots")[1]
    assert (api.get(new, "Amount"), api.get(new, "MaxAmount")) == (1, 1)


def test_an_identical_egg_is_copied_again_as_an_egg_of_its_own(world):
    """The game has no egg-uniqueness id; two copies are two eggs."""
    live, vault = world
    nest(live, 1, [egg("Speckled", 4)], [egg_item(1)])
    nest(live, 2, [empty_egg(), empty_egg(), empty_egg()], [])
    copy_into_target(live, vault, "egg", "Speckled")
    copy_into_target(live, vault, "egg", "Speckled")
    eggs = eggs_of(root_of(live, 2))
    assert eggs[0] == eggs[1] == eggs_of(root_of(live, 1))[0]
    assert exosuit_items(root_of(live, 2)) == [("^EGG1", 0), ("^EGG2", 1)]


def test_taking_the_last_free_egg_slot_asks_first(world):
    """With every egg slot used, companions cannot lay and egg gifts and
    rewards fail; the user decides."""
    live, _vault = world
    nest(live, 1, [egg("Speckled", 4)], [egg_item(1)])
    source = root_of(live, 1)
    nest(live, 2, [egg("Mine", 5), empty_egg(), empty_egg()], [egg_item(1)])
    assert copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2)).ask == ""
    nest(live, 2, [egg("Mine", 5), empty_egg()], [egg_item(1)])
    edit = copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    assert "last free egg slot" in edit.ask and "cannot lay" in edit.ask and edit.changes


def test_an_egg_with_no_item_or_no_free_slot_is_not_copied(world):
    live, _vault = world
    nest(live, 1, [egg("Speckled", 4), egg("Loose", 6)], [egg_item(1)])
    source = root_of(live, 1)
    nest(live, 2, [empty_egg()], [])
    with pytest.raises(EditError, match="no egg to copy"):
        copies.copy_asset(source, asset(source, "egg", "Loose"), root_of(live, 2))
    nest(live, 2, [egg("Mine", 5)], [])
    with pytest.raises(EditError, match="no free egg slot"):
        copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    nest(live, 2, [egg("Mine", 5), empty_egg()], [egg_item(1), egg_item(2, x=1)])
    with pytest.raises(EditError, match="named by an egg's item"):   # a dead item names it
        copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    eighteen = [egg("Mine", 5)] * 18 + [empty_egg()]
    nest(live, 2, eighteen, [])
    with pytest.raises(EditError, match="no free egg slot"):         # never index 18 or more
        copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))


def test_an_egg_goes_into_the_freighter_before_an_exocraft(world):
    """With the exosuit full it went into an exocraft (built or not), ahead of
    the freighter."""
    live, vault = world
    nest(live, 1, [egg("Speckled", 4)], [egg_item(1)])
    root = save("Target", [tool("Mine", 9), empty_tool()], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [empty_egg(), empty_egg()]
    psd["Inventory"] = dict(hold(), Slots=[egg_item(9, x) for x in range(4)])     # full
    psd["ShipOwnership"][0]["Inventory"] = dict(hold(), Slots=[egg_item(9, x) for x in range(4)])
    psd["VehicleOwnership"] = [exocraft("")]
    psd["FreighterInventory"] = hold()
    psd["CurrentFreighter"] = FREIGHTER_OWNED          # the freighter takes an egg once owned
    testing.write_steam_save(live, 2, root, name="Target")
    _wanted, edit = copy_into_target(live, vault, "egg", "Speckled")
    assert edit.what.endswith("to Freighter")


def test_an_egg_goes_into_a_storage_container_but_never_the_bait_box(world):
    """Where an egg's item sits does not matter to the game: with the
    exosuit and the freighter full it goes into a storage container, never into the bait box."""
    live, vault = world
    nest(live, 1, [egg("Speckled", 4)], [egg_item(1)])
    root = save("Target", [tool("Mine", 9), empty_tool()], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [empty_egg(), empty_egg()]
    psd["Inventory"] = dict(hold(), Slots=[egg_item(9, x) for x in range(4)])     # full
    psd["ShipOwnership"][0]["Inventory"] = dict(hold(), Slots=[egg_item(9, x) for x in range(4)])
    psd["FishBaitBoxInventory"] = hold()
    testing.write_steam_save(live, 2, root, name="Target")
    source = root_of(live, 1)
    with pytest.raises(EditError, match="free slot for the egg"):
        copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    psd["Chest4Inventory"] = dict(hold(), Name="Eggs")     # the target's own name for it
    testing.write_steam_save(live, 2, root, name="Target")
    _wanted, edit = copy_into_target(live, vault, "egg", "Speckled")
    assert edit.what.endswith("to Container 3 - Eggs")


def test_an_egg_moves_to_another_save_and_leaves_no_item_or_entry_behind(world):
    """The pair goes into the target, re-indexed; in the source every item
    of it goes and its entry becomes the empty one the game writes. Both in one write."""
    live, vault = world
    nest(live, 1, [egg("Speckled", 4), empty_egg()], [egg_item(1), egg_item(1, x=1)])
    nest(live, 2, [egg("Mine", 5), empty_egg(), empty_egg()], [egg_item(1)])
    leave, _arrive = copies.move_asset(root_of(live, 1), asset(root_of(live, 1), "egg", "Speckled"),
                                       root_of(live, 2))
    assert leave.what == "move egg 'Speckled' out to another save"
    _wanted, ready = move_into_target(live, vault, "egg", "Speckled")
    assert ready.edit.what == "move egg 'Speckled' in from another save, to Exosuit"
    source, target = root_of(live, 1), root_of(live, 2)
    assert eggs_of(source) == [testing.obfuscated(empty_egg())] * 2
    assert exosuit_items(source) == []
    assert api.get(eggs_of(target)[1], "CustomName") == "Speckled"
    assert exosuit_items(target) == [("^EGG1", 0), ("^EGG2", 1)]


def test_an_egg_is_moved_only_when_every_item_of_it_can_go(world):
    """An item Savecraft cannot reach (an egg sequencer's) would be left dead."""
    live, _vault = world
    nest(live, 1, [egg("Speckled", 4), empty_egg()], [egg_item(1)],
         MaintenanceInteractions=sequencer(egg_item(1)))
    source = root_of(live, 1)
    nest(live, 2, [empty_egg(), empty_egg()], [])
    with pytest.raises(EditError, match="egg sequencer"):
        copies.move_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    assert copies.copy_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2)).changes


def test_an_egg_s_slot_is_emptied_only_as_the_game_empties_one(world):
    """The empty entry is written whole, as the game writes it; with none in
    either save to take it from (one cleared by hand differs), the egg is not moved."""
    live, _vault = world
    nest(live, 1, [egg("Speckled", 4)], [egg_item(1)])
    source = root_of(live, 1)
    nest(live, 2, [egg("Mine", 5), empty_egg(HasBeenSummoned=False), empty_egg(HasBeenSummoned=False)],
         [egg_item(1)])
    with pytest.raises(EditError, match="empty egg slot"):
        copies.move_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    nest(live, 2, [egg("Mine", 5), empty_egg(HasBeenSummoned=False), empty_egg()], [egg_item(1)])
    leave, _arrive = copies.move_asset(source, asset(source, "egg", "Speckled"), root_of(live, 2))
    assert api.Replace(("BaseContext", "PlayerStateData", "Eggs", 0),
                       api.dumps(testing.obfuscated(empty_egg()))) in leave.changes


def test_an_egg_moves_between_the_main_game_and_the_expedition_of_its_save(world):
    """S26: its pair goes into the other game's eggs, re-indexed."""
    live, vault = world
    base = save("X", [tool("Main", 1), empty_tool()], [ship("Home")], [False])
    base["BaseContext"]["PlayerStateData"].update(
        Eggs=[egg("Speckled", 4), empty_egg()], Inventory=dict(hold(), Slots=[egg_item(1)]))
    exp = save("X", [tool("Trip", 2), empty_tool()], [ship("Flown")], [False])
    exp["BaseContext"]["PlayerStateData"].update(
        Eggs=[egg("Mine", 5), empty_egg()], Inventory=dict(hold(), Slots=[egg_item(1)]))
    root = {"CommonStateData": base["CommonStateData"], "ActiveContext": "Season",
            "BaseContext": base["BaseContext"], "ExpeditionContext": exp["BaseContext"]}
    testing.write_steam_save(live, 1, root, name="X")
    now = root_of(live, 1)
    speckled = asset(now, "egg", "Speckled")
    ready = writer.prepare(Place(live, "steam", 1, "A"), lambda r: copies.move_between_games(
        r, speckled, "expedition"), vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = root_of(live, 1)
    assert eggs_of(after) == [testing.obfuscated(empty_egg())] * 2 and exosuit_items(after) == []
    assert api.get(eggs_of(after, "ExpeditionContext")[1], "CustomName") == "Speckled"
    held = [api.get(s, "Id") for s in api.items(after, "ExpeditionContext", "PlayerStateData",
                                                  "Inventory", "Slots")]
    assert held == ["^EGG1", "^EGG2"]


def test_an_expedition_asset_goes_into_an_expedition_not_played_only_after_a_warning(world):
    """S26: into a target's expedition the game does not load now, warn that it may be
    erased when a new expedition starts, and let the user decide (Edit.ask)."""
    live, _vault = world
    def two(active):
        base = save("X", [tool("Main", 1), empty_tool()], [ship("Home")], [False])
        exp = save("X", [tool("Trip", 2), empty_tool()],
                   [ship("Flown", seed=0x76), ship("Away", seed=0x77), empty_ship()],
                   [False, False, False])                   # the one in use there: Flown
        root = {"CommonStateData": base["CommonStateData"], "ActiveContext": active,
                "BaseContext": base["BaseContext"], "ExpeditionContext": exp["BaseContext"]}
        return root
    testing.write_steam_save(live, 1, two("Season"), name="Source")
    testing.write_steam_save(live, 2, two("Main"), name="Target")
    source = root_of(live, 1)
    away = next(a for a in api.assets_of(source) if a.name == "Away" and a.context == "expedition")
    copied = copies.copy_asset(source, away, root_of(live, 2))
    assert "may be erased when a new expedition starts" in copied.ask and copied.changes
    _leave, arrive = copies.move_asset(source, away, root_of(live, 2))
    assert "may be erased" in arrive.ask
    assert copies.copy_asset(source, away, root_of(live, 1)).ask == ""   # one being played


def test_a_ship_holding_an_egg_does_not_leave_its_save_and_says_how_it_can(world):
    """Its cargo carried ^EGG1, which named the target's own egg there."""
    live, _vault = world
    nested = ship("Nest", seed=0x61)
    nested["Inventory"] = dict(hold(), Slots=[egg_item(1)])
    root = save("Source", [tool("Spark", 7), empty_tool()], [ship("Swift"), nested], [False, False])
    root["BaseContext"]["PlayerStateData"]["Eggs"] = [egg("Speckled", 4)]
    testing.write_steam_save(live, 1, root, name="Source")
    source = root_of(live, 1)
    nest_asset = asset(source, "ship", "Nest")
    for build in (lambda: copies.copy_asset(source, nest_asset, root_of(live, 2)),
                  lambda: copies.move_asset(source, nest_asset, root_of(live, 2))):
        with pytest.raises(EditError, match="holds an egg.*exosuit or the freighter first"):
            build()


def test_a_ship_s_egg_moves_out_to_the_exosuit_or_the_freighter_and_then_the_ship_may_go(world):
    """S25: instead of only refusing, the egg's item moves to the exosuit or the
    freighter of its save (where it sits does not matter to the game)."""
    live, vault = world
    nested = ship("Nest", seed=0x61)
    nested["Inventory"] = dict(hold(), Slots=[egg_item(1), egg_item(2, x=2)])
    root = save("Source", [tool("Spark", 7), empty_tool()], [ship("Swift"), nested], [False, False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd.update(Eggs=[egg("Speckled", 4), egg("Spotted", 5)],
               Inventory=dict(hold(), Slots=[egg_item(9, x) for x in range(3)]),   # one free
               FreighterInventory=hold(), FreighterInventory_TechOnly=hold(),
               CurrentFreighter=FREIGHTER_OWNED)
    testing.write_steam_save(live, 1, root, name="Source")
    source = root_of(live, 1)
    nest_asset = asset(source, "ship", "Nest")
    assert len(copies.eggs_held(source, nest_asset)) == 2
    assert [i.field for i in copies.egg_homes(source, "base")] == ["Inventory", "FreighterInventory"]
    for _ in range(2):
        ready = writer.prepare(Place(live, "steam", 1, "A"), lambda r: copies.egg_out(
            r, nest_asset, ("BaseContext", "PlayerStateData", "FreighterInventory")),
            vault_root=vault, live_dirs=[live])
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = root_of(live, 1)
    assert copies.eggs_held(after, nest_asset) == []
    freighter = api.items(after, "BaseContext", "PlayerStateData", "FreighterInventory", "Slots")
    assert sorted(api.get(s, "Id") for s in freighter) == ["^EGG1", "^EGG2"]
    with pytest.raises(EditError, match="holds no egg"):
        copies.egg_out(after, nest_asset, ("BaseContext", "PlayerStateData", "FreighterInventory"))
    assert copies.copy_asset(after, asset(after, "ship", "Nest"), root_of(live, 2)).changes


def test_a_ship_takes_the_look_of_another_of_its_model_in_its_save(world):
    live, vault = world
    root = save("Source", [tool("Spark", 7), empty_tool()],
                [ship("Swift"), ship("Plain", seed=0x52), ship("Hall", CORVETTE, 1_760_000_000)],
                [True, False, False])
    looks = [look() for _ in range(26)]
    looks[copies.look_index(0)] = look(chosen=True)
    with_looks(live, 1, root, looks)
    source = root_of(live, 1)
    plain, swift = asset(source, "ship", "Plain"), asset(source, "ship", "Swift")
    assert [a.name for a in copies.look_donors(source, plain)] == ["Swift"]   # not a corvette
    ready = writer.prepare(Place(live, "steam", 1, "A"),
                           lambda r: copies.take_look(r, plain, swift), vault_root=vault, live_dirs=[live])
    assert ready.edit.what == "give ship 'Plain' the look of 'Swift'"
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = root_of(live, 1)
    held = api.items(after, "BaseContext", "PlayerStateData", "CharacterCustomisationData")
    assert held[copies.look_index(1)] == held[copies.look_index(0)]
    assert api.items(after, "BaseContext", "PlayerStateData", "ShipUsesLegacyColours")[1] is True
    with pytest.raises(EditError, match="already"):
        copies.take_look(after, asset(after, "ship", "Plain"), asset(after, "ship", "Swift"))
    with pytest.raises(EditError, match="same model"):
        copies.take_look(after, asset(after, "ship", "Plain"), asset(after, "corvette", "Hall"))


def test_a_ship_moves_between_the_main_game_and_the_expedition_of_one_save(world):
    """S26: things move between a save's two games. One save changes, as one edit."""
    live, vault = world
    base = save("X", [tool("Main", 1), empty_tool()], [ship("Home"), empty_ship()], [False, False])
    exp = save("X", [tool("Trip", 2), empty_tool()],
               [ship("Flown", seed=0x76), ship("Away", seed=0x77), empty_ship()],
               [False, False, False])
    root = {"CommonStateData": base["CommonStateData"], "ActiveContext": "Main",
            "BaseContext": base["BaseContext"], "ExpeditionContext": exp["BaseContext"]}
    testing.write_steam_save(live, 1, root, name="X")
    now = root_of(live, 1)
    away = next(a for a in api.assets_of(now) if a.name == "Away" and a.context == "expedition")
    edit = copies.move_between_games(now, away, "base")
    assert edit.what == "move 'Away' from the expedition to the main game" and edit.ask == ""
    ready = writer.prepare(Place(live, "steam", 1, "A"), lambda r: copies.move_between_games(
        r, away, "base"), vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    ships = {(a.context, a.name) for a in api.assets_of(root_of(live, 1)) if a.kind == "ship"}
    assert ("base", "Away") in ships and ("expedition", "Away") not in ships
    home = next(a for a in api.assets_of(root_of(live, 1)) if a.name == "Home")
    back = copies.move_between_games(root_of(live, 1), next(
        a for a in api.assets_of(root_of(live, 1)) if a.name == "Away"), "expedition")
    assert "may be erased" in back.ask                  # that expedition is not played now
    with pytest.raises(EditError, match="already"):
        copies.move_between_games(root_of(live, 1), home, "base")


def expedition(indices, affected=(), repairing=()):
    """A FleetExpeditions entry: which frigates are on it, and one event."""
    return {"ActiveFrigateIndices": list(indices), "AllFrigateIndices": list(indices),
            "DamagedFrigateIndices": [], "DestroyedFrigateIndices": [],
            "Events": [{"AffectedFrigateIndices": list(affected),
                        "AffectedFrigateResponses": [1] * len(affected),
                        "RepairingFrigateIndices": list(repairing)}]}


def test_a_frigate_moves_and_the_expeditions_still_name_their_own_frigates(world):
    """A frigate leaves its fleet; every index list of the expeditions (the 7
    the game keeps) is shifted past the gap; one on an
    expedition stays."""
    live, vault = world
    fleet(live, 1, [frigate("Scout", 1), frigate("Hauler", 2), frigate("Away", 3)],
          expeditions=[expedition([2], affected=[2], repairing=[2])])
    fleet(live, 2, [frigate("Mine", 4)])
    source = root_of(live, 1)
    with pytest.raises(EditError, match="on an expedition"):
        copies.move_asset(source, asset(source, "frigate", "Away"), root_of(live, 2))
    move_into_target(live, vault, "frigate", "Hauler")
    after = root_of(live, 1)
    assert [api.get(f, "CustomName") for f in frigates_of(after)] == ["Scout", "Away"]
    trip = api.items(after, "BaseContext", "PlayerStateData", "FleetExpeditions")[0]
    for name in ("ActiveFrigateIndices", "AllFrigateIndices"):
        assert api.items(trip, name) == [1]
    event = api.items(trip, "Events")[0]
    assert api.items(event, "AffectedFrigateIndices") == [1]
    assert api.items(event, "RepairingFrigateIndices") == [1]
    assert api.items(event, "AffectedFrigateResponses") == [1]          # not an index
    assert [api.get(f, "CustomName") for f in frigates_of(root_of(live, 2))] == ["Mine", "Hauler"]


def test_a_moved_ship_s_slot_is_freed_as_the_game_frees_one(world):
    """The source slot used to take the target save's empty entry, and a corvette left
    all but one of its designs. Now as Delete ship... frees it: the empty
    form built from no other slot, every design naming the slot removed, its flag left."""
    from nms_savecraft import shipslots
    _live, _vault = world
    root = testing.obfuscated(save("Source", [tool("Spark", 7), empty_tool()],
                                   [ship("Swift"), ship("Old", seed=0x60)], [False, True]))
    target = testing.obfuscated(save("Target", [tool("Mine", 9), empty_tool()],
                                     [ship("Home", seed=0x70), empty_ship()], [False, False]))
    leave, _arrive = copies.move_asset(root, asset(root, "ship", "Old"), target)
    after = api.parse_text(api.edit_text(api.dumps(root), leave.changes))
    psd = api.get(after, "BaseContext", "PlayerStateData")
    entry = api.items(psd, "ShipOwnership")[1]
    assert entry == shipslots.empty_entry(api.items(api.get(root, "BaseContext",
                                                            "PlayerStateData"),
                                                    "ShipOwnership")[1])
    assert api.items(psd, "ShipUsesLegacyColours") == [False, True]      # left
