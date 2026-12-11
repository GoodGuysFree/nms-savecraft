"""A planet or space base copied to another save of the same user: the record (made the target
player's in the core), with its teleporter; refused without a place, parts or one base computer,
within 300 u of a base of the target's on that planet; asked first between 300 and 1050 u, at the
game's claim limit, and when its terrain edits stay behind (tests/test_terrain.py). Made-up saves
only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies
from nms_savecraft.edits import EditError

THEIRS = {"UID": "1001", "LID": "L1", "USN": "", "PTK": "ST"}
MINE = {"UID": "2002", "LID": "L2", "USN": "", "PTK": "ST"}
HOME_GA = (1 << 52) | (2 << 40) | (3 << 32) | (4 << 24) | (5 << 12) | 6


def K(name):
    return next(iter(testing.obfuscated({name: 0})))


#: Where a part stands, as every part of a real save holds it (an import refuses one without).
PLACE = {"Position": [0.0, 0.0, 0.0], "Up": [0.0, 1.0, 0.0], "At": [0.0, 0.0, 1.0]}


def base(kind, owner, name="Home", ga=HOME_GA, pos=(10.0, 20.0, 30.0), flag="^BASE_FLAG",
         parts=3):
    objects = [{"ObjectID": flag, "UserData": 0, **PLACE}] if flag else []
    objects += [{"ObjectID": "^WALL", "UserData": 0, **PLACE} for _ in range(parts)]
    return {"BaseVersion": 8, "OriginalBaseVersion": 8, "GalacticAddress": ga,
            "Position": list(pos), "Forward": [0.0, 0.0, 1.0], "UserData": 0,
            "LastUpdateTimestamp": 5, "Objects": objects, "RID": "",
            "Owner": {**owner, "TS": 7}, "Name": name,
            "BaseType": {"PersistentBaseTypes": kind}, "LastEditedById": "",
            "LastEditedByUsername": "", "IsReported": False, "IsFeatured": False}


def endpoint(ga, pos, name="Home", kind="Base"):
    g = {"VoxelX": ga & 0xFFF, "VoxelY": (ga >> 24) & 0xFF, "VoxelZ": (ga >> 12) & 0xFFF,
         "SolarSystemIndex": (ga >> 40) & 0xFFF, "PlanetIndex": (ga >> 52) & 0xF}
    return {"UniverseAddress": {"RealityIndex": (ga >> 32) & 0xFF, "GalacticAddress": g},
            "Position": list(pos), "Facing": [0.0, 0.0, 1.0], "TeleporterType": kind,
            "Name": name, "CalcWarpOffset": True, "IsFeatured": False, "IsFavourite": False}


def save(bases, ports=(), terrain=()):
    """A save; ``terrain``: the planet addresses with a terrain buffer (one edit each), in a
    store of 3 more free buffers and 10 edits, as the game keeps it."""
    n = len(terrain) + 3
    edits = [{"Position": i + 1, "Data": 7} for i in range(len(terrain))]
    store = {"BufferAnchors": [[0.0, 0.0, 0.0]] * n,
             "GalacticAddresses": list(terrain) + [0] * 3,
             "Edits": edits + [{"Position": 0, "Data": 0}] * (10 - len(edits)),
             "BufferSizes": [1] * len(terrain) + [0] * 3, "BufferAges": list(range(n)),
             "BufferProtected": [True] * len(terrain) + [False] * 3}
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"PersistentPlayerBases": list(bases),
                            "TeleportEndpoints": list(ports),
                            "TerrainEditData": store}}})


def P(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def home(root, name="Home"):
    return next(a for a in api.assets_of(root) if a.kind == "base" and a.name == name)


def source():
    return save([base("HomePlanetBase", THEIRS)], ports=[endpoint(HOME_GA, (10.0, 20.0, 30.0))])


def target(*more):
    return save([base("HomePlanetBase", MINE, "Mine", ga=99), *more])


def test_a_planet_base_goes_in_with_its_teleporter_owned_there():
    src, dst = source(), target()
    edit = copies.copy_asset(src, home(src), dst)
    assert edit.what == "copy base 'Home' in from another save"
    # only the uploaded-copy warning
    assert edit.ask == f"{copies.UPLOADED_COPY_WARNING} Put it in?"
    after = P(applied(dst, edit))
    bases = api.items(after, "PersistentPlayerBases")
    assert [api.get(b, "Name") for b in bases] == ["Mine", "Home"]
    owner = bases[1][K("Owner")]
    assert (owner[K("UID")], owner[K("LID")]) == ("2002", "L2")
    assert len(api.items(bases[1], "Objects")) == 4
    ports = api.items(after, "TeleportEndpoints")
    assert [api.get(p, "Name") for p in ports] == ["Home"]


def test_a_space_base_goes_in_too():
    src = save([base("PlayerSpaceBase", THEIRS, "Orbit", flag="^SB_BEACON")])
    dst = target()
    after = P(applied(dst, copies.copy_asset(src, home(src, "Orbit"), dst)))
    assert [api.get(b, "Name") for b in api.items(after, "PersistentPlayerBases")] == [
        "Mine", "Orbit"]


@pytest.mark.parametrize("record, match", [
    (base("HomePlanetBase", THEIRS, pos=(0.0, 0.0, 0.0)), "place"),
    (base("HomePlanetBase", THEIRS, flag="", parts=2), "base computer"),
    (base("HomePlanetBase", THEIRS, flag="", parts=0), "parts|base computer"),
])
def test_a_base_the_game_would_drop_is_not_copied(record, match):
    src = save([record])
    with pytest.raises(EditError, match=match):
        copies.copy_asset(src, home(src), target())


def test_a_base_within_300_u_of_one_of_the_target_s_on_that_planet_is_refused():
    src = source()
    dst = target(base("HomePlanetBase", MINE, "Near", pos=(110.0, 20.0, 30.0)))
    with pytest.raises(EditError, match="300"):
        copies.copy_asset(src, home(src), dst)


def test_a_base_near_one_of_the_target_s_asks_first_and_its_terrain_goes_with_it():
    src = save([base("HomePlanetBase", THEIRS)], terrain=[HOME_GA])
    dst = target(base("HomePlanetBase", MINE, "Far", pos=(610.0, 20.0, 30.0)))
    edit = copies.copy_asset(src, home(src), dst)
    assert "600 u" in edit.ask and "terrain" not in edit.ask
    store = api.get(P(applied(dst, edit)), "TerrainEditData")
    assert HOME_GA in api.get(store, "GalacticAddresses")


def test_a_freighter_s_or_a_corvette_s_base_is_not_copied_alone():
    src = save([base("FreighterBase", THEIRS, "Deck")])
    with pytest.raises(EditError, match="freighter"):
        copies.copy_asset(src, home(src, "Deck"), target())


def test_a_target_with_no_base_of_its_player_takes_none():
    src = source()
    with pytest.raises(EditError, match="no base of yours"):
        copies.copy_asset(src, home(src), save([]))


def test_a_built_teleporter_s_address_keeps_negative_voxels():
    """The game keeps voxels signed (X, Z in 12 bits, Y in 8): an address unpacked from a
    base's packed one reads back the same, also below zero."""
    ua = testing.obfuscated({"RealityIndex": 7, "GalacticAddress": {
        "VoxelX": -5, "VoxelY": -2, "VoxelZ": -700, "SolarSystemIndex": 300, "PlanetIndex": 2}})
    packed = copies.packed_address(ua)
    again = copies.unpacked_address(packed, ua)
    assert again == ua and copies.packed_address(again) == packed
