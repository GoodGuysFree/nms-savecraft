"""A player's base parked in storage and fetched back (matches the game's own behaviour on 7.16;
not tried in the game yet). Parking takes out what the game's
Delete Base takes: the record, its own Base teleporter entries (the same system, within 1 u),
and for a planet base the protected terrain buffers in its area (by direction from the
planet's centre, within 1,050 u, nearer it than to another base of the player's there),
cleared as the game clears them; nothing else (no refund, workers stay). Fetching back puts
them where they were, with their refusals and questions. Made-up saves only; no Tk."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, parkbase, share, storage, terrain
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_base_copy import MINE, THEIRS, K, P, applied, base, endpoint, home

#: The planet: its address, and its radius (a base stands that far from its centre).
GA = (1 << 52) | (2 << 40) | (3 << 32) | (4 << 24) | (5 << 12) | 6
OTHER_PLANET = (GA & ~(0xF << 52)) | (2 << 52)          # the same system, another planet
OTHER_SYSTEM = (GA & ~(0xFFF << 40)) | (9 << 40)
R = 3000.0
POOL = 20


def at(lateral, scale=1.0):
    """The point ``lateral`` u along the ground from (0, R, 0), towards +x, ``scale`` times as
    far from the planet's centre (an anchor lies on its base's line, not at its distance)."""
    a = lateral / R
    return [R * math.sin(a) * scale, R * math.cos(a) * scale, 0.0]


HOME = at(0)


def e(n, data=7):
    return {"Position": n, "Data": data}


def store(buffers, n=8, pool=POOL, ages=None):
    """A TerrainEditData of ``n`` buffers: ``buffers`` maps an index to (address, anchor,
    edits, protected); the rest are free, address 0."""
    sizes, gas, prot = [0] * n, [0] * n, [False] * n
    anchors = [[0.0, 0.0, 0.0] for _ in range(n)]
    edits = []
    for i in range(n):
        if i in buffers:
            ga, anchor, mine, protected = buffers[i]
            gas[i], anchors[i], prot[i] = ga, anchor, protected
            sizes[i] = len(mine)
            edits += mine
    edits += [e(0, 0) for _ in range(pool - len(edits))]
    order = ages or ([i for i in range(n) if sizes[i]] + [i for i in range(n) if not sizes[i]])
    return {"BufferAnchors": anchors, "GalacticAddresses": gas, "Edits": edits,
            "BufferSizes": sizes, "BufferAges": order, "BufferProtected": prot}


def save(bases, ports=(), ted=None, workers=()):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"PersistentPlayerBases": list(bases),
                            "TeleportEndpoints": list(ports),
                            "TerrainEditData": ted if ted is not None else store({}),
                            "NPCWorkers": list(workers),
                            "Units": 100}}})


def the_planet():
    """Home and Near (800 u away) on one planet, a freighter; Home's teleporter entries, and
    entries that are not its own; buffers of Home's and others'."""
    bases = [base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME),
             base("HomePlanetBase", MINE, "Near", ga=GA, pos=at(800)),
             base("FreighterBase", MINE, "Deck", ga=7)]
    ports = [endpoint(OTHER_PLANET, HOME),                          # its own: any planet
             endpoint(GA, HOME, "Station", kind="Spacestation"),   # not a Base entry
             endpoint(GA, at(800), "Near"),                         # Near's
             endpoint(OTHER_SYSTEM, HOME),                          # another system's
             endpoint(GA, [HOME[0] + 0.5, HOME[1], HOME[2]])]       # its own, the newest
    ted = store({0: (GA, at(10, 1.2), [e(1), e(2)], True),         # Home's
                 1: (GA, at(20, 1.2), [e(3, 0)], False),           # not protected: stays
                 2: (GA, at(300, 1.3), [e(4)], True),               # nearer Home than Near
                 3: (GA, at(500, 1.3), [e(5)], True),               # nearer Near
                 4: (GA, at(-1200, 1.1), [e(6)], True),             # past 1,050 u
                 5: (99, at(0, 1.2), [e(7)], True),                 # another planet
                 7: (GA, at(-600, 1.2), [], False)},                # cleared before
                ages=[3, 0, 2, 1, 4, 5, 6, 7])
    return save(bases, ports, ted, workers=[{"HiredWorker": True, "FreighterBase": False,
                                             "BaseUA": GA}])


def parked(root=None, name="Home"):
    root = root or the_planet()
    data, edit, details = parkbase.park(root, home(root, name), f"'{name}'", 4234)
    return root, data, edit, details


def T(root):
    return api.get(P(root), "TerrainEditData")


def names(root, field="PersistentPlayerBases"):
    return [api.get(b, "Name") for b in api.items(P(root), field)]


# --- parking --------------------------------------------------------------------------------------

def test_a_planet_base_leaves_with_its_own_teleporter_entries_and_its_own_ground():
    root, data, edit, details = parked()
    assert edit.what == "park 'Home' in storage" and edit.ask == ""
    # only what Delete Base changes: no refund, no worker, no other list
    assert {c.where[2] for c in edit.changes} == {"PersistentPlayerBases", "TeleportEndpoints",
                                                  "TerrainEditData"}
    after = applied(root, edit)
    assert names(after) == ["Near", "Deck"]
    assert [api.get(p, "Name") for p in api.items(P(after), "TeleportEndpoints")] == [
        "Station", "Near", "Home"]                  # the other system's entry stays
    assert api.items(P(after), "NPCWorkers") == api.items(P(root), "NPCWorkers")
    assert api.get(P(after), "Units") == 100
    ted, was = T(after), T(root)
    assert api.get(ted, "BufferSizes") == [0, 1, 0, 1, 1, 1, 0, 0]
    assert api.get(ted, "BufferProtected") == [False, False, False, True, True, True, False,
                                               False]
    # the rest move down, empty edits fill the end; addresses, anchors and order stay
    edits = api.items(ted, "Edits")
    assert [api.get(x, "Position") for x in edits[:4]] == [3, 5, 6, 7] and len(edits) == POOL
    assert all(api.get(x, "Position") == 0 for x in edits[4:])
    for field in ("GalacticAddresses", "BufferAnchors", "BufferAges"):
        assert api.get(ted, field) == api.get(was, field)
    assert {k: details[k] for k in ("owner_time", "teleporters", "terrain", "workers")} == {
        "owner_time": 7, "teleporters": 2, "terrain": 2, "workers": 0}
    # no ownership fields at all, not even for the storage file
    assert set(details) == {"owner_time", "teleporters", "terrain", "workers"}


def test_its_file_holds_its_record_without_ownership_its_newest_entry_and_its_buffers():
    root, data, _edit, _details = parked()
    doc = json.loads(data)
    assert (doc["kind"], doc["name"]) == ("base", "Home")
    for field in ("Owner", "RID", "LastEditedById", "LastEditedByUsername"):
        assert K(field) not in doc["entry"]
    assert doc["teleporter"][K("Position")] == [HOME[0] + 0.5, HOME[1], HOME[2]]
    # the most recently used first, as BufferAges had them
    assert [[api.get(x, "Position") for x in b["edits"]] for b in doc["terrain"]] == [[1, 2], [4]]
    assert all(b["protected"] for b in doc["terrain"])
    shared = share.read_shared(data)
    assert shared.kind == "base" and len(shared.terrain) == 2


def test_a_space_base_leaves_without_any_ground():
    root = save([base("PlayerSpaceBase", MINE, "Orbit", ga=GA, pos=HOME, flag="^SB_BEACON"),
                 base("FreighterBase", MINE, "Deck", ga=7)],
                [endpoint(GA, HOME, "Orbit")], store({0: (GA, at(10, 1.2), [e(1)], True)}))
    _root, data, edit, _details = parked(root, "Orbit")
    assert {c.where[2] for c in edit.changes} == {"PersistentPlayerBases", "TeleportEndpoints"}
    assert json.loads(data)["terrain"] == []
    assert api.items(P(applied(root, edit)), "TeleportEndpoints") == []


def test_only_planet_and_space_bases_are_parked():
    root = the_planet()
    with pytest.raises(EditError, match="freighter"):
        parked(root, "Deck")
    deck, planet = home(root, "Deck"), home(root, "Home")
    assert storage.parkable(planet) and not storage.parkable(deck)
    # the storage save of before never offers a base (its bases are the player's own)
    assert "base" not in storage.PARKABLE


def test_a_hired_worker_at_a_base_alone_on_its_planet_is_said():
    root = save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME),
                 base("FreighterBase", MINE, "Deck", ga=7)],
                workers=[{"HiredWorker": True, "FreighterBase": False, "BaseUA": GA},
                         {"HiredWorker": True, "FreighterBase": True, "BaseUA": 7}])
    _root, _data, edit, details = parked(root)
    assert "A worker you hired at this base stays in the save" in edit.ask
    assert "not known yet" in edit.ask and edit.ask.endswith(" Go ahead?")
    assert details["workers"] == 1


#: The save's own player records (CommonStateData.UsedDiscoveryOwnersV2), by platform code.
PLAYERS = {"ST": {"LID": "", "UID": "7656119", "USN": "Traveller", "PTK": "ST", "TS": 3},
           "XB": {"LID": "", "UID": "2535411", "USN": "Wanderer", "PTK": "XB", "TS": 4},
           "GX": {"LID": "", "UID": "4910022", "USN": "Gogger", "PTK": "GX", "TS": 5}}


def _with_players(root, *codes):
    """``root`` (a save of :func:`save`) with its player records of the platforms ``codes``."""
    common = api.get(root, "CommonStateData")
    common[K("UsedDiscoveryOwnersV2")] = testing.obfuscated([dict(PLAYERS[c]) for c in codes])
    return root


def _only_base_parked():
    root = save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME)])
    _root, data, edit, details = parked(root)
    assert edit.ask == "" and "own" not in details and "fields" not in details
    left = applied(root, edit)
    assert names(left) == []
    return data, left


@pytest.mark.parametrize("codes", [("ST",), ("XB", "ST")])
def test_the_only_base_of_a_steam_save_comes_back_owned_by_its_player_record(codes):
    """Core 0.7.0.1: with no other base of the player's there, the core makes it
    the player's from the Steam save's own player record (the Steam one of a cross-save
    player's); Savecraft keeps no ownership fields."""
    data, left = _only_base_parked()
    _with_players(left, *codes)
    for other in (False, True):                 # another account's Steam save too: a copy
        with copies.target_platform("steam"):
            edit = parkbase.put_back(share.read_shared(data), left, "base",
                                     other_account=other, made=7)
        assert (parkbase.OTHER_ACCOUNT in edit.ask) is other
        (record,) = api.items(P(applied(left, edit)), "PersistentPlayerBases")
        owner = record[K("Owner")]
        assert {k: owner[K(k)] for k in ("LID", "UID", "USN", "PTK", "TS")} == {
            "LID": "7656119", "UID": "7656119", "USN": "Traveller", "PTK": "ST", "TS": 7}
        for field in ("RID", "LastEditedById", "LastEditedByUsername"):
            assert record[K(field)] == ""
        assert api.get(record, "Name") == "Home" and api.get(record, "Position") == HOME
    assert b"7656119" not in data and b"Traveller" not in data      # never in its file


@pytest.mark.parametrize("platform, codes, words", [
    ("xbox", ("XB",), "An Xbox save needs a base of yours in it first"),
    ("xbox", ("XB", "ST"), "An Xbox save needs a base of yours in it first"),
    ("gog", ("GX",), "A GOG save needs a base of yours in it first")])
def test_the_only_base_of_a_save_is_refused_by_an_xbox_or_gog_save_with_no_base(platform,
                                                                              codes, words):
    """An Xbox or GOG base's owner cannot be told from the player's record, so the
    core refuses; said plainly, with what to do."""
    data, left = _only_base_parked()
    _with_players(left, *codes)
    with copies.target_platform(platform), pytest.raises(EditError) as refused:
        parkbase.put_back(share.read_shared(data), left, "base", made=7)
    said = str(refused.value)
    assert said == parkbase.no_base_there(platform) and said.startswith(words)
    assert "claim any base or a freighter in that save, save in the game" in said


def test_a_steam_save_with_no_player_record_and_no_base_is_refused():
    data, left = _only_base_parked()
    with pytest.raises(EditError) as refused:
        parkbase.put_back(share.read_shared(data), left, "base", made=7)
    assert str(refused.value) == parkbase.NO_OWNER_THERE == parkbase.no_base_there("steam")
    assert "Claim any base or a freighter in that save" in str(refused.value)


def test_with_another_base_there_it_is_made_yours_from_that_one():
    _root, data, _edit, details = parked()
    other = {"UID": "3003", "LID": "L3", "USN": "", "PTK": "ST"}
    dst = save([base("FreighterBase", other, "Deck", ga=7)])
    edit = parkbase.put_back(share.read_shared(data), dst, "base", made=7)
    owner = api.items(P(applied(dst, edit)), "PersistentPlayerBases")[1][K("Owner")]
    assert (owner[K("UID")], owner[K("TS")]) == ("3003", 7)


def test_ground_that_could_not_come_back_into_its_save_is_said_at_park():
    """Fetching back needs BufferAges in the game's order (terrain.ordered);
    a store the game's loader repairs parks, but the question says so."""
    ted = store({0: (GA, at(10, 1.2), [e(1)], True)})
    ted["BufferAges"] = [0, 0, 2, 3, 4, 5, 6, 7]       # not a permutation
    root = save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME),
                 base("FreighterBase", MINE, "Deck", ga=7)], ted=ted)
    _root, _data, edit, details = parked(root)
    assert "can't be put back into this save, only into another one" in edit.ask
    assert details["terrain"] == 1
    ordered = save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME),
                    base("FreighterBase", MINE, "Deck", ga=7)],
                   ted=store({0: (GA, at(10, 1.2), [e(1)], True)}))
    assert parked(ordered)[2].ask == ""


def test_a_base_with_no_place_or_unreadable_ground_is_not_parked():
    with pytest.raises(EditError, match="no place"):
        parked(save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=(0.0, 0.0, 0.0))]))
    broken = store({0: (GA, at(10, 1.2), [e(1)], True)})
    broken["BufferSizes"][0] = POOL + 5                 # more than the store holds
    with pytest.raises(EditError, match="terrain"):
        parked(save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME)], ted=broken))


# --- fetching back ------------------------------------------------------------------------------

def fetched(root, data, *, other=False, made=7, context="base"):
    edit = parkbase.put_back(share.read_shared(data), root, context, other_account=other,
                             made=made)
    return edit, applied(root, edit)


def test_a_file_whose_ground_cannot_be_read_asks_first():
    """Never put back bare without a word."""
    import dataclasses
    _root, data, _edit, _details = parked()
    shared = dataclasses.replace(share.read_shared(data), terrain=[{"anchor": "here"}])
    edit = parkbase.put_back(shared, target(), "base", made=7)
    assert "cannot go back: its file's terrain edits cannot be read" in edit.ask


def test_its_own_entry_of_another_planet_comes_back_as_it_was_a_favourite_still():
    """Park takes its entries of any planet of its system; the file's
    entry was then rebuilt on fetch (share._own_teleporter wanted its planet), its favourite
    lost."""
    port = endpoint(OTHER_PLANET, HOME)
    port["IsFavourite"] = True
    root = save([base("HomePlanetBase", MINE, "Home", ga=GA, pos=HOME),
                 base("FreighterBase", MINE, "Deck", ga=7)], [port])
    _root, data, edit, _details = parked(root)
    _edit2, after = fetched(applied(root, edit), data)
    assert api.items(P(after), "TeleportEndpoints") == api.items(P(root), "TeleportEndpoints")


def test_parked_and_fetched_back_it_is_as_it_was():
    root, data, edit, details = parked()
    left = applied(root, edit)
    back_edit, back = fetched(left, data, made=details["owner_time"])
    assert back_edit.what == "put base 'Home' back where it stood"
    # Near stands 800 u away along the ground: they overlap, as they did (asked, not refused)
    assert back_edit.ask == ("That save has a base of yours 797 u from where this one stood; "
                             "the two overlap. Put it in?")
    before = api.items(P(root), "PersistentPlayerBases")[0]
    assert names(back) == ["Near", "Deck", "Home"]
    assert api.items(P(back), "PersistentPlayerBases")[2] == before        # every field
    ports = api.items(P(back), "TeleportEndpoints")
    assert ports[-1] == api.items(P(root), "TeleportEndpoints")[4]
    ted, was = T(back), T(root)
    # into the very buffers it was cleared from: the store as it was, the two first in use
    for field in ("BufferSizes", "BufferProtected", "GalacticAddresses", "BufferAnchors",
                  "Edits"):
        assert api.get(ted, field) == api.get(was, field), field
    assert api.get(ted, "BufferAges") == [0, 2, 3, 1, 4, 5, 6, 7]


def target(*more, ports=(), ted=None):
    """A save of the same player with a freighter, and ``more`` bases."""
    return save([base("FreighterBase", MINE, "Deck", ga=7), *more], ports, ted)


@pytest.mark.parametrize("pos, match", [(HOME, "very spot"), ([200.0, R, 0.0], "200 u"),
                                        ([299.0, R, 0.0], "300 u")])
def test_a_base_of_yours_within_300_u_refuses_it(pos, match):
    _root, data, _edit, _details = parked()
    with pytest.raises(EditError, match=match):
        fetched(target(base("HomePlanetBase", MINE, "Mine", ga=GA, pos=pos)), data)


def test_a_base_of_yours_300_to_1050_u_away_asks_first():
    _root, data, _edit, _details = parked()
    edit, after = fetched(target(base("HomePlanetBase", MINE, "Mine", ga=GA,
                                      pos=[600.0, R, 0.0])), data)
    assert "a base of yours 600 u from where this one stood; the two overlap" in edit.ask
    assert names(after) == ["Deck", "Mine", "Home"]


def test_another_player_s_base_there_does_not_refuse_it():
    _root, data, _edit, _details = parked()
    _edit2, after = fetched(target(base("ExternalPlanetBase", THEIRS, "Theirs", ga=GA,
                                        pos=[100.0, R, 0.0])), data)
    assert names(after) == ["Deck", "Theirs", "Home"]


def test_the_servers_copy_of_it_goes():
    _root, data, _edit, _details = parked()
    dst = target(base("ExternalPlanetBase", THEIRS, "Copy", ga=GA, pos=[0.5, R, 0.0]),
                 base("ExternalPlanetBase", THEIRS, "Other", ga=GA, pos=[50.0, R, 0.0]),
                 base("ExternalPlanetBase", THEIRS, "Home", ga=GA, pos=[2000.0, R, 0.0]))
    edit, after = fetched(dst, data)
    assert "copy of this base from the game's servers" in edit.ask
    bases = api.items(P(after), "PersistentPlayerBases")
    assert [(api.get(b, "Name"), api.get(b, "BaseType", "PersistentBaseTypes"))
            for b in bases] == [("Deck", "FreighterBase"), ("Home", "HomePlanetBase"),
                                ("Other", "ExternalPlanetBase")]


def test_its_teleporter_entry_replaces_one_of_the_same_destination_at_the_end():
    _root, data, _edit, _details = parked()
    station = endpoint(GA, HOME, "Station", kind="Spacestation")
    for ports, kept in (([endpoint(GA, [50.0, R, 0.0]), station], ["Station", "Home"]),
                        ([station, endpoint(OTHER_PLANET, [70.0, R, 0.0])], ["Station", "Home"]),
                        ([station, endpoint(GA, [9.0, R, 0.0], "Old")], ["Station", "Old",
                                                                         "Home"])):
        _edit2, after = fetched(target(ports=ports), data)
        assert names(after, "TeleportEndpoints") == kept


def test_at_the_game_s_cap_of_base_entries_the_oldest_goes_asked():
    _root, data, _edit, _details = parked()
    full = [endpoint(OTHER_SYSTEM, [float(n), 0.0, 1.0], f"B{n}") for n in range(500)]
    edit, after = fetched(target(ports=full), data)
    assert "keeps 500 bases; 'B0', the oldest, goes" in edit.ask
    got = names(after, "TeleportEndpoints")
    assert len(got) == 500 and got[0] == "B1" and got[-1] == "Home"


def test_a_teleporter_entry_is_built_when_none_was_parked():
    _root, data, _edit, _details = parked()
    doc = json.loads(data)
    del doc["teleporter"]
    edit, after = fetched(target(ports=[endpoint(OTHER_SYSTEM, HOME, "Far")]),
                          json.dumps(doc).encode("ascii"))
    (port,) = [p for p in api.items(P(after), "TeleportEndpoints") if api.get(p, "Name") == "Home"]
    assert api.get(port, "TeleporterType") == "Base" and api.get(port, "Position") == HOME


def test_its_ground_is_left_out_where_the_player_edited_since():
    _root, data, _edit, _details = parked()
    live = store({4: (GA, at(10, 1.2), [e(40), e(41), e(42)], True)})
    _edit2, after = fetched(target(ted=live), data)
    ted = T(after)
    sizes = api.get(ted, "BufferSizes")
    assert sizes[4] == 3 and sum(sizes) == 4         # the live one stays, the other goes in
    assert api.get(ted, "BufferAges")[0] == 0        # into the first free one never used


def test_its_ground_prefers_a_buffer_never_used():
    _root, data, _edit, _details = parked()
    stale = store({}, n=4)
    stale["GalacticAddresses"] = [99, 0, 98, 0]       # 0 and 2 cleared before, of others
    _edit2, after = fetched(target(ted=stale), data)
    assert api.get(T(after), "BufferSizes") == [0, 2, 0, 1]


@pytest.mark.parametrize("ted, why", [
    (store({i: (99, at(5 * i), [e(i)], False) for i in range(8)}), terrain.NO_FREE),
    (store({0: (99, at(5), [e(n) for n in range(POOL - 1)], False)}), terrain.NO_ROOM),
])
def test_its_ground_that_cannot_go_back_is_asked(ted, why):
    _root, data, _edit, _details = parked()
    dst = target(ted=ted)
    edit, after = fetched(dst, data)
    assert f"cannot go back: {why}" in edit.ask and "float or sink" in edit.ask
    assert T(after) == T(dst)                         # nothing evicted


def test_past_the_game_s_128_protected_buffers_it_is_asked(monkeypatch):
    _root, data, _edit, _details = parked()
    monkeypatch.setattr(terrain, "CAP", 2)
    mine = store({0: (99, at(5), [e(1)], True)})
    edit, after = fetched(target(ted=mine), data)
    assert "protects 2 at most: 1 of this base's are not protected" in edit.ask
    assert api.get(T(after), "BufferProtected").count(True) == 2     # the save's own kept


def test_into_a_save_of_another_account_it_is_a_copy():
    _root, data, _edit, _details = parked()
    edit, _after = fetched(target(), data, other=True)
    assert parkbase.OTHER_ACCOUNT in edit.ask and "don't upload it" in edit.ask


def test_a_save_with_no_base_of_yours_takes_none():
    _root, data, _edit, _details = parked()
    with pytest.raises(EditError, match="no base of yours"):
        fetched(save([]), data)


def test_the_account_is_kept_as_a_digest_never_its_folder_name():
    one = Place(Path("C:/saves/st_123"), "steam", 1, "A")
    two = Place(Path("C:/saves/st_123"), "steam", 5, "B")
    other = Place(Path("C:/saves/st_456"), "steam", 1, "A")
    assert storage.account_of(one) == storage.account_of(two) != storage.account_of(other)
    assert "123" not in storage.account_of(one) and len(storage.account_of(one)) == 16
