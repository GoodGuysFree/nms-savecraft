"""The Terrain page's engine (terrainstore): how full a part's store of terrain edits is, and
what each change frees, counted exactly; every change keeps the six lists as the game keeps
them; another player's base goes only with the terrain copied from it, never one without the
other; keeping the digs near your bases is refused when it would reach the game's 128. Made-up
saves on a made-up planet of radius 1,000 u."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import terrain, terrainstore as ts
from nms_savecraft.edits import EditError

PSD = ("BaseContext", "PlayerStateData")
A, B, C = 0x1000000A, 0x1000000B, 0x1000000C        # three planets
R = 1000.0


def edit(x=0, y=0, z=0, kind=0, shape=1):
    return {"Position": ts._packed(x, y, z), "Data": kind | (shape << 3)}


def at(east: float, north: float = 0.0) -> list:
    """An anchor that far along the ground from the planet's top, east and north."""
    return [east, R, north]


def ted(buffers: list, slots: int = 12, pool: int = 80) -> dict:
    """``buffers``: (address, anchor, edits, protected), given buffer 0, 1, ..."""
    sizes, gas, anchors, prot, edits = [0] * slots, [0] * slots, [], [False] * slots, []
    anchors = [[0.0, 0.0, 0.0] for _ in range(slots)]
    for i, (ga, anchor, mine, protected) in enumerate(buffers):
        sizes[i], gas[i], anchors[i], prot[i] = len(mine), ga, anchor, protected
        edits += mine
    edits += [{"Position": 0, "Data": 0}] * (pool - len(edits))
    return {"BufferAnchors": anchors, "GalacticAddresses": gas, "Edits": edits,
            "BufferSizes": sizes, "BufferAges": list(range(slots)),
            "BufferProtected": prot}


def home(name="Home", ga=A, pos=None, parts=((0.0, 0.0, 0.0),)):
    return {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": name,
            "GalacticAddress": ga, "Position": pos or [0.0, R, 0.0], "Forward": [0.0, 0.0, 1.0],
            "Objects": [{"ObjectID": "^FLOOR", "Position": list(p)} for p in parts]}


def cached(name="Hub", ga=C, pos=None):
    return {"BaseType": {"PersistentBaseTypes": "ExternalPlanetBase"}, "Name": name,
            "GalacticAddress": ga, "Position": pos or [0.0, R, 0.0], "Forward": [0.0, 0.0, 1.0],
            "Objects": []}


def save(bases, buffers, **kw):
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"}, "BaseContext": {
        "PlayerStateData": {"PersistentPlayerBases": list(bases),
                            "TerrainEditData": ted(buffers, **kw)}}})


def applied(root, edit_):
    text = json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape")
    return api.parse_text(api.edit_text(text, list(edit_.changes)))


def store_of(root):
    return api.get(root, *PSD, "TerrainEditData")


def valid(root) -> dict:
    """The six lists, checked as the game keeps them."""
    lists = terrain._lists(store_of(root))
    assert lists is not None
    sizes = lists["BufferSizes"]
    assert sum(sizes) <= len(lists["Edits"]) == 80
    assert all(lists["BufferProtected"][i] is not True for i, s in enumerate(sizes) if not s)
    ages = lists["BufferAges"]
    used = [i for i in ages if sizes[i]]
    assert ages[:len(used)] == used                     # the ones in use first
    return lists


def world():
    """One base of yours on planet A (a part 100 u east of it), another player's base on C."""
    d1, d2 = edit(1, 1, 1), edit(2, 2, 2)
    buffers = [
        (A, at(0), [edit(0, 0, 0, 7), edit(5, 0, 0, 7)], True),            # 0 your base's floor
        (A, at(3000), [edit(1, 0, 0, 0, 0), edit(2, 0, 0, 0, 0)], True),   # 1 left by a delete
        (B, at(0), [edit(3, 0, 0, 0, 0)], True),                           # 2 a planet of none
        (A, at(10, 10), [edit(0, 0, 0, 7)], True),                         # 3 } merge into one
        (A, at(20, 20), [edit(0, 0, 0, 7), edit(4, 0, 0, 7)], True),       # 4 }
        (A, at(3000, 50), [d1, d1, edit(9, 9, 9, 2), d1, d2, d2], False),  # 5 far, repeats
        (A, at(130), [edit(1, 1, 1)], False),                              # 6 near the part
        (C, at(5, 5), [edit(1, 1, 1), edit(1, 1, 1)], False),              # 7 the hub's
    ]
    return save([home(parts=((0.0, 0.0, 0.0), (100.0, 0.0, 0.0))), cached()], buffers)


def test_the_readout_counts_the_four_limits_and_says_the_state():
    p = ts.Planner(world())
    assert p.readout() == ts.Readout(edits=17, buffers=8, protected=5, protected_edits=8)
    assert p.readout().state == "fine" and p.readout().left == 123
    assert ts.Readout(0, 0, 127, 0).state == "close" and ts.Readout(0, 0, 127, 0).left == 1
    assert ts.Readout(0, 0, 128, 0).state == "over"
    assert ts.Readout(0, 0, 1, 23_000).state == "over"


def test_each_change_alone_is_counted_exactly():
    items = {i.key: i for i in ts.Planner(world()).items()}
    assert list(items) == list(ts.ORDER)
    # rule D: the first d1 has a later twin with only digs between; the second d1 has an add
    # between it and the third; one d2 of two; the hub's twin too
    assert (items["repeats"].edits, items["repeats"].buffers) == (3, 2)
    assert items["repeats"].after.edits == 14
    # the buffers far from every base of yours, and the one on a planet with none
    assert (items["orphans"].buffers, items["orphans"].edits) == (2, 3)
    assert items["orphans"].after.protected == 3 and items["orphans"].after.protected_edits == 5
    # 3 and 4 join (with 0: all three are your base's floor, close together)
    assert items["merge"].after.protected < 5 and items["merge"].after.edits == 17
    # far: buffer 5 only; the hub's terrain stays (it goes only with its base)
    assert (items["far"].buffers, items["far"].edits) == (1, 6)
    assert (items["near"].buffers, items["near"].edits) == (1, 1)
    assert items["near"].after.protected == 6 and not items["near"].note


def test_every_change_together_keeps_the_lists_as_the_game_keeps_them():
    root = world()
    e = ts.free_room(root, "base", ts.ORDER)
    after = applied(root, e)
    lists = valid(after)
    p = ts.Planner(after)
    assert p.readout() == ts.Planner(root).after(ts.ORDER)
    assert "free room in the terrain store" in e.what and "fill back in" in e.ask
    # the hub's terrain is there still, with its twin (repeats ran) dropped
    hub = [i for i, s in enumerate(lists["BufferSizes"]) if s and
           terrain._number(lists["GalacticAddresses"][i]) == C]
    assert len(hub) == 1 and lists["BufferSizes"][hub[0]] == 1


def test_merging_keeps_every_edit_where_it_was():
    root = world()
    before = ts.Planner(root)
    after = before.run(["merge", "repack"])

    def points(store):
        out = []
        for b in store.used():
            for e in b.edits:
                s = ts._steps(e)
                out.append((b.address, b.protected, ts._num(api.get(e, "Data")),
                            tuple(round(b.anchor[i] + ts.STEP * s[i], 6) for i in range(3))))
        return sorted(out)
    assert points(after) == points(before.store)
    assert after.readout().buffers < before.readout().buffers


def test_buffers_that_add_ground_join_only_when_their_boxes_lie_apart():
    adds = [edit(0, 0, 0, 2)]
    near = save([home()], [(A, at(500), adds, False), (A, at(501), [edit(1, 0, 0)], False)])
    assert ts.Planner(near).after(["repack"]).buffers == 2          # overlapping: never
    apart = save([home()], [(A, at(500), adds, False), (A, at(560), [edit(1, 0, 0)], False)])
    assert ts.Planner(apart).after(["repack"]).buffers == 1


def test_a_box_too_big_for_one_buffer_is_not_joined():
    far_apart = save([home()], [(A, at(500), [edit(0)], False), (A, at(700), [edit(0)], False)])
    assert ts.Planner(far_apart).after(["repack"]).buffers == 2


def test_another_player_s_base_goes_only_with_its_terrain():
    root = world()
    p = ts.Planner(root)
    (hub,) = p.others()
    assert (hub.name, hub.edits, hub.repeats, hub.buffers, hub.blocked) == ("Hub", 2, 1, (7,), "")
    e = ts.remove_others(root, "base", [hub.at])
    after = applied(root, e)
    valid(after)
    names = [api.get(b, "Name") for b in api.items(after, *PSD, "PersistentPlayerBases")]
    assert names == ["Home"]                                        # the record went
    assert ts.Planner(after).readout().edits == 15                  # and its terrain
    assert "remove another player's base with the terrain copied from it" in e.what


def test_a_base_next_to_yours_or_with_no_terrain_is_never_removed():
    next_to_mine = save([home(), cached(ga=A, pos=[200.0, R, 0.0])],
                        [(A, at(210), [edit(1)], False)])
    (o,) = ts.Planner(next_to_mine).others()
    assert o.blocked == "next to a base of yours"
    with pytest.raises(EditError, match="cannot be removed"):
        ts.remove_others(next_to_mine, "base", [o.at])
    bare = save([home(), cached()], [])
    (o,) = ts.Planner(bare).others()
    assert o.blocked and o.edits == 0
    with pytest.raises(EditError):
        ts.remove_others(bare, "base", [o.at])


def test_clearing_far_digs_never_takes_another_player_s_terrain_alone():
    root = save([cached()], [(C, at(5), [edit(1)], False), (C, at(3000), [edit(1)], False)])
    items = {i.key: i for i in ts.Planner(root).items()}
    assert items["far"].buffers == 1                    # only the one far from the hub


def test_keeping_the_digs_near_your_bases_is_refused_when_it_would_reach_128():
    protected = [(A, at(-200 + 3 * n), [edit(0, 0, 0, 7)], True) for n in range(126)]
    near = [(A, at(130 + 3 * n, 30), [edit(1)], False) for n in range(2)]
    root = save([home(parts=((100.0, 0.0, 0.0),))], protected + near, slots=140, pool=200)
    p = ts.Planner(root)
    item = next(i for i in p.items() if i.key == "near")
    assert item.buffers == 2 and item.note == "full" and item.after.protected == 128
    assert p.after(["near"]) is None
    with pytest.raises(EditError, match="128"):
        ts.free_room(root, "base", ["near"])
    one = save([home(parts=((100.0, 0.0, 0.0),))], protected + near[:1], slots=140, pool=200)
    assert ts.Planner(one).after(["near"]).protected == 127


def test_nothing_to_free_is_refused_and_a_store_not_as_the_game_keeps_it_too():
    root = save([home()], [(A, at(0), [edit(0, 0, 0, 7)], True)])
    with pytest.raises(EditError, match="Nothing to free"):
        ts.free_room(root, "base", ["repeats", "orphans", "merge", "far", "repack"])
    with pytest.raises(EditError, match="Nothing to free"):
        ts.free_room(root, "base", [])
    broken = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "TerrainEditData": {"BufferSizes": [1, 2], "BufferAges": [0], "Edits": [],
                            "BufferAnchors": [], "GalacticAddresses": [],
                            "BufferProtected": []}}}})
    with pytest.raises(EditError, match="not kept the way Savecraft knows"):
        ts.Planner(broken)


def test_the_expedition_part_is_its_own_store():
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "PersistentPlayerBases": [], "TerrainEditData": ted([(A, at(0), [edit(1)], False)])}},
        "ExpeditionContext": {"PlayerStateData": {
            "PersistentPlayerBases": [], "TerrainEditData": ted(
                [(B, at(0), [edit(1), edit(1)], False)])}}})
    assert ts.has_part(root, "expedition")
    e = ts.free_room(root, "expedition", ["repeats"])
    assert all(c.where[0] == "ExpeditionContext" for c in e.changes)
    assert "in the expedition" in e.what
    after = applied(root, e)
    assert ts.Planner(after, "expedition").readout().edits == 1
    assert ts.Planner(after, "base").readout().edits == 1


def test_by_planet_counts_your_bases_areas_and_what_deleted_bases_left():
    rows = {p.address: p for p in ts.Planner(world()).planets()}
    assert rows[A] == ts.Planet(A, 1, 4, 1, 6, 14)
    assert rows[B] == ts.Planet(B, 0, 1, 1, 1, 1)
    assert rows[C].bases == 0 and rows[C].edits == 2


def test_far_s_question_counts_what_it_clears_after_the_changes_before_it():
    """Review 2 A1/A2: the number asked counts the store as "far" finds it; and buffers that
    "orphans" freed in the same run stay (the orphans change promises the ground stays)."""
    root = save([home()], [(A, at(3000), [edit(1), edit(1)], True),        # an orphan
                           (A, at(4000), [edit(2), edit(2), edit(3)], False)])
    p = ts.Planner(root)
    assert p.far_cleared({"far"}) == 3
    assert p.far_cleared({"repeats", "far"}) == 2          # the repeat went first
    assert p.far_cleared({"orphans", "far"}) == 3          # the orphan is not cleared
    e = ts.free_room(root, "base", ["repeats", "orphans", "far"])
    assert e.ask.startswith("2 changes to the ground")
    after = applied(root, e)
    lists = valid(after)
    kept = [i for i, s in enumerate(lists["BufferSizes"]) if s]
    assert len(kept) == 1 and lists["BufferProtected"][kept[0]] is not True


def test_ground_two_other_players_bases_may_use_goes_with_neither():
    """Review 2 A3: a buffer within reach of two other players' bases blocks both."""
    root = save([cached("Left", pos=[0.0, R, 0.0]), cached("Right", pos=[300.0, R, 0.0])],
                [(C, at(150), [edit(1)], False)])
    others = ts.Planner(root).others()
    assert {o.name for o in others} == {"Left", "Right"}
    assert all(o.blocked == "shares copied ground with another player's base" for o in others)


def test_a_base_of_yours_on_no_readable_planet_stops_what_needs_to_know_where_bases_are():
    """Review 2 A6: an own base whose planet can't be read: orphans, far and near find
    nothing anywhere."""
    lost = home()
    lost["GalacticAddress"] = "not a number"
    root = save([home(), lost], [(A, at(3000), [edit(1)], True), (B, at(10), [edit(1)], False)])
    items = {i.key: i for i in ts.Planner(root).items()}
    assert items["orphans"].buffers == items["far"].buffers == items["near"].buffers == 0
    assert ts.Planner(root).lost


def test_an_unplaceable_base_of_yours_gives_other_players_bases_a_true_reason():
    """Review 3 F4: not "next to a base of yours", which is untrue."""
    lost = home()
    lost["GalacticAddress"] = "not a number"
    root = save([lost, cached()], [(C, at(5), [edit(1)], False)])
    (o,) = ts.Planner(root).others()
    assert o.blocked == ts.LOST

