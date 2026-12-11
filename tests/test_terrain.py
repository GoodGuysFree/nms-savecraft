"""A planet base's terrain edits copied with it, as the game handles them (build 185034):
every buffer of its planet's address goes into free buffers of the target,
protected and first in BufferAges, Edits rebuilt in buffer order and padded, never more edits
than the pool holds; not on top of the target's own buffers of that planet. Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import copies, terrain

from .test_base_copy import HOME_GA, MINE, THEIRS, K, P, applied, base, endpoint, home

POOL, BUFFERS = 20, 6


def edit(n, kind=7):
    return {"Position": n, "Data": kind}


def ted(buffers):
    """A TerrainEditData of BUFFERS buffers and a POOL of edits: ``buffers`` maps a buffer
    index to (address, edits, protected)."""
    sizes, gas, anchors, prot, edits = [0] * BUFFERS, [0] * BUFFERS, [], [False] * BUFFERS, []
    anchors = [[0.0, 0.0, 0.0] for _ in range(BUFFERS)]
    for i in range(BUFFERS):
        if i in buffers:
            ga, mine, protected = buffers[i]
            sizes[i], gas[i], prot[i] = len(mine), ga, protected
            anchors[i] = [float(i), 1.0, 2.0]
            edits += mine
    order = [i for i in range(BUFFERS) if i in buffers] + [i for i in range(BUFFERS)
                                                           if i not in buffers]
    edits += [edit(0, 0)] * (POOL - len(edits))
    return {"BufferAnchors": anchors, "GalacticAddresses": gas, "Edits": edits,
            "BufferSizes": sizes, "BufferAges": order, "BufferProtected": prot}


def save(bases, ports=(), buffers=None):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"PersistentPlayerBases": list(bases),
                            "TeleportEndpoints": list(ports),
                            "TerrainEditData": ted(buffers or {})}}})


def source():
    return save([base("HomePlanetBase", THEIRS)], [endpoint(HOME_GA, (10.0, 20.0, 30.0))],
                {1: (HOME_GA, [edit(11), edit(12), edit(13)], True),
                 3: (99, [edit(31)], False),
                 4: (HOME_GA, [edit(41), edit(42)], False)})


def target(buffers=None):
    return save([base("HomePlanetBase", MINE, "Mine", ga=77)], (),
                buffers if buffers is not None else {0: (77, [edit(1), edit(2), edit(3),
                                                              edit(4)], True)})


def T(root):
    return api.get(P(root), "TerrainEditData")


def test_a_base_s_terrain_buffers_go_with_it_into_free_buffers():
    src, dst = source(), target()
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "terrain" not in (edit_.ask or "")
    t = T(applied(dst, edit_))
    sizes = api.get(t, "BufferSizes")
    assert sizes == [4, 3, 2, 0, 0, 0]                  # the first free buffers, 1 and 2
    assert api.get(t, "GalacticAddresses")[1:3] == [HOME_GA, HOME_GA]
    assert api.get(t, "BufferProtected")[1:3] == [True, True]
    assert api.get(t, "BufferAnchors")[1:3] == [[1.0, 1.0, 2.0], [4.0, 1.0, 2.0]]
    ages = api.get(t, "BufferAges")
    assert sorted(ages) == list(range(BUFFERS)) and set(ages[:2]) == {1, 2}
    edits = api.get(t, "Edits")
    assert len(edits) == POOL
    positions = [api.get(e, "Position") for e in edits[:9]]
    assert positions == [1, 2, 3, 4, 11, 12, 13, 41, 42]          # in buffer order
    assert all(api.get(e, "Position") == 0 for e in edits[9:])


def test_edits_that_would_overflow_a_pool_of_protected_ones_stay_behind_after_a_question():
    full = {0: (77, [edit(1)] * 10, True), 1: (78, [edit(2)] * 3, True),
            2: (79, [edit(3)] * 3, True)}             # 16 of 20, all protected: 5 do not fit
    src, dst = source(), target(full)
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "terrain" in edit_.ask and "room" in edit_.ask
    t = T(applied(dst, edit_))
    assert sum(api.get(t, "BufferSizes")) <= POOL
    assert HOME_GA not in api.get(t, "GalacticAddresses")


def test_no_terrain_goes_on_top_of_the_target_s_own_on_that_planet():
    src = source()
    dst = target({0: (77, [edit(1)], True), 2: (HOME_GA, [edit(5)], True)})
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "terrain" in edit_.ask and "its own" in edit_.ask
    sizes = api.get(T(applied(dst, edit_)), "BufferSizes")
    assert sizes == [1, 0, 1, 0, 0, 0]


def test_a_base_with_no_terrain_buffers_copies_none():
    src = save([base("HomePlanetBase", THEIRS)], buffers={3: (99, [edit(31)], False)})
    dst = target()
    edit_ = copies.copy_asset(src, home(src), dst)
    assert edit_.ask == f"{copies.UPLOADED_COPY_WARNING} Put it in?"   # only the uploaded-copy warning
    assert api.get(T(applied(dst, edit_)), "BufferSizes") == [4, 0, 0, 0, 0, 0]


def test_the_buffers_of_an_address_are_read_in_buffer_order():
    data = testing.obfuscated(ted({1: (HOME_GA, [edit(11)], True), 4: (HOME_GA, [edit(41)], False)}))
    (one, four) = terrain.buffers_at(data, HOME_GA)
    assert (one.index, four.index) == (1, 4)
    assert [api.get(e, "Position") for e in one.edits] == [11]


def test_a_base_file_carries_its_terrain_and_puts_it_in():
    import json

    from nms_savecraft import share
    src = source()
    doc = json.loads(share.export_asset(src, home(src), 4234))
    assert len(doc["terrain"]) == 2 and doc["terrain"][0]["protected"] is True
    shared = share.read_shared(json.dumps(doc).encode("ascii"))
    dst = target()
    t = T(applied(dst, share.import_asset(shared, dst)))
    assert api.get(t, "BufferSizes") == [4, 3, 2, 0, 0, 0]


def test_room_is_made_as_the_game_makes_it_and_said_first():
    """When the store is full the game drops the least recently used
    buffers that are not protected. A copy does the same to fit, after saying how many."""
    full = {0: (77, [edit(1)] * 10, True), 1: (78, [edit(2)] * 3, False),
            2: (79, [edit(3)] * 3, False), 3: (80, [edit(4)] * 2, False)}
    store = ted(full)
    store["BufferAges"] = [0, 3, 1, 2, 4, 5]          # 2 the least recently used, then 1
    dst = save([base("HomePlanetBase", MINE, "Mine", ga=77)])
    P(dst)[K("TerrainEditData")] = testing.obfuscated(store)
    src = source()
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "terrain" in edit_.ask and "3 older terrain edits" in edit_.ask
    t = T(applied(dst, edit_))
    sizes = api.get(t, "BufferSizes")
    assert sizes[0] == 10 and sizes[2] == 0          # the protected one kept, the oldest gone
    assert sum(sizes) <= POOL and HOME_GA in api.get(t, "GalacticAddresses")
    assert sorted(api.get(t, "BufferAges")) == list(range(BUFFERS))


def test_a_partly_trimmed_buffer_loses_its_oldest_edits_that_are_not_a_base_s():
    old = [edit(21, 7), edit(22, 1), edit(23, 7), edit(24, 1), edit(25, 1)]
    dst = target({0: (77, [edit(1)] * 12, True), 1: (78, old, False)})   # 17 + 5 = 22 of 20
    src = source()
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "2 older terrain edits" in edit_.ask
    t = T(applied(dst, edit_))
    sizes, edits = api.get(t, "BufferSizes"), api.get(t, "Edits")
    assert sizes[:2] == [12, 3] and sum(sizes) == POOL
    assert [api.get(e, "Position") for e in edits[12:15]] == [21, 23, 25]


def test_with_every_buffer_in_use_the_least_recently_used_unprotected_ones_are_reused():
    used = {0: (77, [edit(1)] * 5, True), **{i: (70 + i, [edit(i)], False) for i in range(1, 6)}}
    dst = target(used)                                   # all 6 in use, 10 of 20 edits
    src = source()
    edit_ = copies.copy_asset(src, home(src), dst)
    assert "2 older terrain edits" in edit_.ask
    t = T(applied(dst, edit_))
    assert api.get(t, "GalacticAddresses")[4:] == [HOME_GA, HOME_GA]
    assert api.get(t, "BufferSizes") == [5, 1, 1, 1, 2, 3]
    assert api.get(t, "BufferAges")[:2] == [5, 4]
