"""A freighter copied to another save:
the freighter record, its captain, name and engine effect, its looks (customisation 15 and
23), its interior (the one FreighterBase, made the target player's in the core, at the
freighter's packed address) and its teleporter replace the target's; the fleet and squadron
stay the target's. Made-up saves only."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies
from nms_savecraft.edits import EditError

FREIGHTER = "MODELS/COMMON/SPACECRAFT/FREIGHTERS/FREIGHTER_PROC.SCENE.MBIN"
CAPITAL = "MODELS/COMMON/SPACECRAFT/FREIGHTERS/CAPITALFREIGHTER_PROC.SCENE.MBIN"
THEIRS = {"UID": "1001", "LID": "L1", "USN": "", "PTK": "ST"}
MINE = {"UID": "2002", "LID": "L2", "USN": "", "PTK": "ST"}


def K(name):
    return next(iter(testing.obfuscated({name: 0})))


def address(x, planet=0):
    return {"RealityIndex": 1, "GalacticAddress": {"VoxelX": x, "VoxelY": 2, "VoxelZ": 3,
                                                   "SolarSystemIndex": 4, "PlanetIndex": planet}}


def base(kind, owner, objects=3, ga=0):
    return {"BaseType": {"PersistentBaseTypes": kind}, "UserData": 0, "GalacticAddress": ga,
            "Owner": {**owner, "TS": 7}, "Objects": [{"Part": n} for n in range(objects)],
            "Name": "", "LastEditedById": "", "LastEditedByUsername": "", "RID": ""}


def inventory(n):
    return {"Slots": [{"Id": "^FUEL1", "Amount": n, "Index": {"X": 0, "Y": 0},
                       "Type": {"InventoryType": "Substance"}, "MaxAmount": 9999}],
            "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1}


def psd(model, name, x, owner, bases_extra=(), frigates=1, workers=()):
    looks = [{"N": i} for i in range(26)]
    looks[15], looks[23] = {"Look": f"{name}-15"}, {"Look": f"{name}-23"}
    out = {
        "CurrentFreighter": {"Filename": model, "Seed": [True, f"0x{x:X}"]},
        "CurrentFreighterHomeSystemSeed": [True, "0x5"],
        "FreighterLayout": {"L": name}, "FreighterCargoLayout": {"C": name},
        "FreighterInventory": inventory(x), "FreighterInventory_TechOnly": inventory(1),
        "FreighterInventory_Cargo": inventory(2), "FreighterLastSpawnTime": x,
        "FreighterUniverseAddress": address(x), "FreighterDismissed": False,
        "FreighterMatrixAt": [0, 0, 1], "FreighterMatrixUp": [0, 1, 0],
        "FreighterMatrixPos": [x, 0, 0], "CurrentFreighterNPC": {"Filename": "NPC", "Seed": [True, "0x1"]},
        "PlayerFreighterName": name, "FreighterEngineEffect": "^DEFAULT",
        "CharacterCustomisationData": looks,
        "PersistentPlayerBases": [base("HomePlanetBase", owner),
                                  base("FreighterBase", owner, objects=x, ga=1), *bases_extra],
        "TeleportEndpoints": [{"UniverseAddress": address(9), "TeleporterType": "Base", "Name": "b"},
                              {"UniverseAddress": address(x), "TeleporterType": "Freighter",
                               "Name": name}],
        "FleetFrigates": [{"CustomName": f"{name} frigate {i}"} for i in range(frigates)],
        "SquadronPilots": [{"P": name}], "NPCWorkers": list(workers),
    }
    return out


def save(p):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": p}})


def freighter(root):
    return next(a for a in api.assets_of(root) if a.kind == "freighter" and a.index is None)


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def P(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def readable(node):
    return json.loads(api.dumps_named(node)) if hasattr(api, "dumps_named") else node


def test_a_freighter_replaces_the_target_s_with_its_look_interior_and_teleporter():
    source = save(psd(CAPITAL, "Ark", 40, THEIRS))
    target = save(psd(FREIGHTER, "Home", 7, MINE, frigates=3))
    edit = copies.copy_asset(source, freighter(source), target)
    assert "freighter" in edit.what and edit.ask and "Home" in edit.ask
    after = P(applied(target, edit))
    get = lambda *path: api.get(after, *path)  # noqa: E731
    assert get("CurrentFreighter", "Filename") == CAPITAL
    assert get("PlayerFreighterName") == "Ark" and get("FreighterLastSpawnTime") == 40
    assert get("FreighterUniverseAddress", "GalacticAddress", "VoxelX") == 40
    assert api.items(after, "CharacterCustomisationData")[15] == testing.obfuscated({"Look": "Ark-15"})
    assert api.items(after, "CharacterCustomisationData")[23] == testing.obfuscated({"Look": "Ark-23"})
    bases = [b for b in api.items(after, "PersistentPlayerBases")
             if api.get(b, "BaseType", "PersistentBaseTypes") == "FreighterBase"]
    assert len(bases) == 1 and len(api.items(bases[0], "Objects")) == 40
    owner = bases[0][K("Owner")]
    assert owner[K("UID")] == "2002" and owner[K("LID")] == "L2"          # the target player's
    packed = (4 << 40) | (1 << 32) | (2 << 24) | (3 << 12) | 40
    assert api.get(bases[0], "GalacticAddress") == packed
    ports = [e for e in api.items(after, "TeleportEndpoints")
             if api.get(e, "TeleporterType") == "Freighter"]
    assert len(ports) == 1 and api.get(ports[0], "UniverseAddress", "GalacticAddress", "VoxelX") == 40
    assert len(api.items(after, "TeleportEndpoints")) == 2
    assert len(api.items(after, "FleetFrigates")) == 3                   # the fleet stays
    assert api.items(after, "SquadronPilots") == testing.obfuscated([{"P": "Home"}])


def test_a_save_with_no_freighter_gets_one_with_its_interior_and_teleporter():
    target_psd = psd(FREIGHTER, "Home", 7, MINE)
    target_psd["CurrentFreighter"] = {"Filename": "", "Seed": [False, "0x0"]}
    target_psd["PersistentPlayerBases"] = [base("HomePlanetBase", MINE)]
    target_psd["TeleportEndpoints"] = [{"UniverseAddress": address(9), "TeleporterType": "Base",
                                        "Name": "b"}]
    source, target = save(psd(FREIGHTER, "Ark", 40, THEIRS)), save(target_psd)
    edit = copies.copy_asset(source, freighter(source), target)
    after = P(applied(target, edit))
    kinds = [api.get(b, "BaseType", "PersistentBaseTypes") for b in api.items(after, "PersistentPlayerBases")]
    assert kinds == ["HomePlanetBase", "FreighterBase"]
    assert [api.get(e, "TeleporterType") for e in api.items(after, "TeleportEndpoints")] == \
        ["Base", "Freighter"]
    assert not edit.ask or "replaced" not in edit.ask


@pytest.mark.parametrize("change, match", [
    (lambda p: p.update(CurrentFreighter={"Filename": "", "Seed": [False, "0x0"]}),
     "no longer holds"),                                  # not the one listed any more
    (lambda p: p.update(CurrentFreighter={"Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/"
                                          "FIGHTER_PROC.SCENE.MBIN", "Seed": [True, "0x1"]}),
     "no longer holds"),
    (lambda p: p.update(FreighterMatrixAt=[0, 0, 0]), "where"),
    (lambda p: p["PersistentPlayerBases"].append(base("FreighterBase", THEIRS)), "two"),
])
def test_a_freighter_the_game_would_not_load_as_one_is_not_copied(change, match):
    p = psd(FREIGHTER, "Ark", 40, THEIRS)
    asset = freighter(save(p))          # as listed before the save changed
    change(p)
    source = save(p)
    with pytest.raises(EditError, match=match):
        copies.copy_asset(source, asset, save(psd(FREIGHTER, "Home", 7, MINE)))


def test_a_target_with_no_base_of_its_player_takes_no_freighter():
    target_psd = psd(FREIGHTER, "Home", 7, MINE)
    target_psd["PersistentPlayerBases"] = []
    source = save(psd(FREIGHTER, "Ark", 40, THEIRS))
    with pytest.raises(EditError, match="no base of yours"):
        copies.copy_asset(source, freighter(source), save(target_psd))


def test_the_copy_is_offered_and_the_ids_never_reach_savecraft_s_text():
    assert "freighter" in copies.COPIES and "freighter" not in copies.MOVABLE
    source = save(psd(CAPITAL, "Ark", 40, THEIRS))
    target = save(psd(FREIGHTER, "Home", 7, MINE))
    edit = copies.copy_asset(source, freighter(source), target)
    assert "1001" not in edit.what + (edit.ask or "")


def test_a_large_address_is_written_as_the_game_writes_one():
    """Real saves (2026-11-10, 252 bases): a GalacticAddress up to 53 bits is a number, a
    longer one "0x" and capital hex digits (JSON's safe range)."""
    p = psd(CAPITAL, "Ark", 40, THEIRS)
    p["FreighterUniverseAddress"] = address(40, planet=3)
    source, target = save(p), save(psd(FREIGHTER, "Home", 7, MINE))
    after = P(applied(target, copies.copy_asset(source, freighter(source), target)))
    (fb,) = [b for b in api.items(after, "PersistentPlayerBases")
             if api.get(b, "BaseType", "PersistentBaseTypes") == "FreighterBase"]
    packed = (3 << 52) | (4 << 40) | (1 << 32) | (2 << 24) | (3 << 12) | 40
    assert api.get(fb, "GalacticAddress") == f"0x{packed:X}"
    assert copies.address_value(1 << 52) == 1 << 52 and copies.address_value(1 << 53) == "0x20000000000000"
    assert copies.packed_address(testing.obfuscated(address(40, planet=3))) == packed
