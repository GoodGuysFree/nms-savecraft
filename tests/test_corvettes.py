"""A corvette copied or moved to another save with its interior: the interior
is a base record (``PlayerShipBase``) naming the corvette's ship slot in ``UserData``; in the
target it names the slot the corvette took and is owned by the
target's player (the core's ``api.rehomed``: the ids never reach Savecraft)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
CORVETTE = "MODELS/COMMON/SPACECRAFT/BIGGS/BIGGS.SCENE.MBIN"
SEED = 1_760_000_000
THEIRS = {"UID": "1001", "LID": "L1", "USN": "", "PTK": "ST"}
MINE = {"UID": "2002", "LID": "L2", "USN": "", "PTK": "ST"}


def K(name: str) -> str:
    return next(iter(testing.obfuscated({name: 0})))


def ship(name, model=SHIP, seed=0x51):
    return {"Name": name, "Resource": {"Filename": model, "Seed": [True, f"0x{seed:X}"]},
            "Inventory": {"Slots": [], "ValidSlotIndices": [], "Width": 4, "Height": 1}}


def empty_ship():
    return {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
            "Inventory": {"Slots": [], "ValidSlotIndices": [], "Width": 4, "Height": 1}}


#: Where a part stands, as every part of a real save holds it (an import refuses one without).
PLACE = {"Position": [0.0, 0.0, 0.0], "Up": [0.0, 1.0, 0.0], "At": [0.0, 0.0, 1.0]}


def part(n):
    return {"ObjectID": "^S_PART", "Part": n, **PLACE}


def base(kind, owner, user_data=0, parts=3, ts=SEED):
    return {"BaseType": {"PersistentBaseTypes": kind}, "UserData": user_data,
            "Owner": {**owner, "TS": ts}, "Objects": [part(n) for n in range(parts)],
            "Name": "", "LastEditedById": "", "LastEditedByUsername": "", "RID": ""}


def save(name, ships, bases, primary=0):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "PrimaryShip": primary, "ShipOwnership": ships,
        "ShipUsesLegacyColours": [False] * len(ships), "PersistentPlayerBases": bases}}}


def source_save():
    return save("Source", [ship("Swift"), ship("Hall", CORVETTE, SEED)],
                [base("HomePlanetBase", THEIRS), base("PlayerShipBase", THEIRS, 1, parts=7)])


def target_save(bases=None):
    return save("Target", [ship("Home", seed=0x70), empty_ship(), empty_ship()],
                [base("HomePlanetBase", MINE), base("FreighterBase", MINE)] if bases is None
                else bases)


def applied(root, edit):
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def interiors(root):
    return [b for b in psd(root)[K("PersistentPlayerBases")]
            if b[K("BaseType")][K("PersistentBaseTypes")] == "PlayerShipBase"]


def owner(record):
    return {f: record[K("Owner")][K(f)] for f in ("UID", "LID", "USN", "PTK", "TS")}


def hall(root):
    return next(a for a in api.assets_of(root) if a.kind == "corvette")


def test_a_corvette_is_copied_with_its_interior_named_for_its_new_slot_and_owned_there():
    source, target = testing.obfuscated(source_save()), testing.obfuscated(target_save())
    edit = copies.copy_asset(source, hall(source), target)
    assert edit.what == "copy 'Hall' in from another save"
    after = applied(target, edit)
    assert hall(after).index == 1
    (inside,) = interiors(after)
    assert inside[K("UserData")] == 1 and len(inside[K("Objects")]) == 7
    assert owner(inside) == {**MINE, "TS": SEED}        # the target's player; when made stays
    assert len(psd(after)[K("PersistentPlayerBases")]) == 3


def test_an_interior_left_behind_on_the_free_slot_is_replaced_not_doubled():
    source = testing.obfuscated(source_save())
    target = testing.obfuscated(target_save([base("HomePlanetBase", MINE),
                                             base("PlayerShipBase", MINE, 1, parts=2)]))
    after = applied(target, copies.copy_asset(source, hall(source), target))
    (inside,) = interiors(after)
    assert len(inside[K("Objects")]) == 7 and len(psd(after)[K("PersistentPlayerBases")]) == 2


def test_a_corvette_whose_interior_the_game_cannot_find_is_not_copied():
    for bases in ([base("HomePlanetBase", THEIRS)],                          # none names it
                  [base("PlayerShipBase", THEIRS, 1), base("PlayerShipBase", THEIRS, 1)]):
        source = testing.obfuscated(save("Source", [ship("Swift"), ship("Hall", CORVETTE, SEED)],
                                         bases))
        with pytest.raises(EditError, match="interior"):
            copies.copy_asset(source, hall(source), testing.obfuscated(target_save()))


def test_a_target_with_no_base_of_its_player_takes_no_corvette():
    source = testing.obfuscated(source_save())
    with pytest.raises(EditError, match="no base of yours"):
        copies.copy_asset(source, hall(source), testing.obfuscated(target_save([])))


def test_a_moved_corvette_takes_its_interior_out_of_the_source():
    source, target = testing.obfuscated(source_save()), testing.obfuscated(target_save())
    leave, arrive = copies.move_asset(source, hall(source), target)
    gone = applied(source, leave)
    assert not interiors(gone) and len(psd(gone)[K("PersistentPlayerBases")]) == 1
    assert not [a for a in api.assets_of(gone) if a.kind == "corvette"]
    (inside,) = interiors(applied(target, arrive))
    assert inside[K("UserData")] == 1 and owner(inside)["LID"] == "L2"


def test_the_corvette_in_use_is_not_moved():
    source = testing.obfuscated(save("Source", [ship("Swift"), ship("Hall", CORVETTE, SEED)],
                                     [base("PlayerShipBase", THEIRS, 1)], primary=1))
    with pytest.raises(EditError, match="in use"):
        copies.move_asset(source, hall(source), testing.obfuscated(target_save()))


def test_a_corvette_moves_between_saves_in_one_write(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, source_save(), name="Source")
    testing.write_steam_save(live, 2, target_save(), name="Target")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        source = api.read_member(api.scan_save_dir(live).slots[1].newest).root
        wanted = hall(source)
        ready = writer.prepare_move(
            Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A"),
            lambda src, dst: copies.move_asset(src, wanted, dst), vault_root=vault,
            live_dirs=[live])
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = api.read_member(api.scan_save_dir(live).slots[2].newest).root
    assert hall(after).name == "Hall" and interiors(after)[0][K("UserData")] == 1
    assert not interiors(api.read_member(api.scan_save_dir(live).slots[1].newest).root)
