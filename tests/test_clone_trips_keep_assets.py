"""Clones keep their assets: a "loose" continuation of held trips (reverted) lost assets in these
scenarios; with content identity they stay safe: at every point of the write order each
asset is in some save, or the change is refused. Made-up saves only; no Tk dialog."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, share, writer
from nms_savecraft.saveindex import Place

from .test_install_offers_and_exosuit_slots import BLUE, RED, _blue_in_some_save_at_every_step, _ship_save
from .test_learn_from_all_and_unplugged_vault import _ctx_save


def _now(store, place):
    return store.root(place) or api.read_member(writer.current_member(place)).root


def _move(store, source, target, pick, context=None):
    wanted = next(a for a in api.assets_of(_now(store, source)) if pick(a))
    _a, made = writer.make_held_move(
        store, source, target, lambda s, t: copies.move_asset(s, wanted, t, context),
        carries=wanted)
    store.hold(made)
    return made.change


def _edit(store, place, build, reads=()):
    _e, made = writer.make_held(store, place, build, reads=reads)
    store.hold(made)
    return made.change


def _three(tmp_path):
    from .test_copies import empty_ship, ship
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _ship_save("S1", [ship("Home1", seed=0x70), ship("Twin"),
                                                        empty_ship(), empty_ship()], {1: BLUE}),
                             name="S1", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _ship_save("S2", [ship("Home2", seed=0x71),
                                                        ship("Other", seed=0x75), empty_ship(),
                                                        empty_ship()], {}),
                             name="S2", saved_at=1_790_000_002)
    testing.write_steam_save(live, 3, _ship_save("S3", [ship("Home3", seed=0x72), ship("Twin"),
                                                        empty_ship(), empty_ship()], {1: RED}),
                             name="S3", saved_at=1_790_000_003)
    return [Place(live, "steam", n, "A") for n in (1, 2, 3)]


def _ship_at(index):
    return lambda a: a.kind == "ship" and a.index == index


# --- F1: a held COPY of the same key in the giver is taken for the trip that came there -------

def test_a_copied_clone_moved_on_does_not_take_the_moved_twin_s_trip(tmp_path):
    _p1(tmp_path)


def _p1(tmp_path):
    """Blue Twin 1 -> 2 (held move); a red Twin (same key, another look) COPIED from 3 into
    2; the red clone moved 2 -> 3; save 2's own Other 2 -> 3; save 1 renamed first. The red
    clone's move 'follows' the blue Twin's trip (the one trip into 2 of that key), so the
    blue Twin's 1 -> 2 binds nothing: order [3, 1, 2], and after 3 and 1 blue is in no save."""
    one, two, three = _three(tmp_path)
    store = held.Held()
    with testing.game_closed():
        _edit(store, one, lambda r: edits.rename_save(r, "S1 renamed"))
        _move(store, one, two, _ship_at(1))                       # blue Twin into slot 2
        red = next(a for a in api.assets_of(_now(store, three)) if _ship_at(1)(a))
        src = _now(store, three)
        _edit(store, two, lambda r: copies.copy_asset(src, red, r), reads=(three,))  # slot 3
        _move(store, two, three, _ship_at(3))              # the red clone on
        _move(store, two, three, lambda a: a.kind == "ship" and a.name == "Other")
        seen = _blue_in_some_save_at_every_step(store)
        assert all(found for _w, found in seen), seen


# --- F2: a trip's content names the game it LEFT, so another game's trip is "the one" --------

def test_a_twin_moved_into_the_expedition_there_is_not_taken_for_another(tmp_path):
    _p2(tmp_path)


def _p2(tmp_path):
    """TwinA main game 1 -> main game 2, then into 2's expedition (one-save edit); TwinB
    (same key) expedition 3 -> expedition 2; TwinA expedition 2 -> expedition 4. TwinA's
    trip still reads 'main game', so TwinB's is the one trip into 2's expedition of that key:
    TwinA's move continues TwinB's (3 -> 4) and TwinA's own 1 -> 2 -> 4 binds only 1 after 2.
    Order [2, 1, 4, 3]: after 2 and 1 TwinA is in no save."""
    from .test_copies import empty_ship, ship
    live = tmp_path / "st_76561198000000001"
    for n, base, exp in ((1, [ship("H1", seed=0x70), ship("TwinA"), empty_ship()],
                          [ship("E1", seed=0x80), empty_ship()]),
                         (2, [ship("H2", seed=0x71), empty_ship(), empty_ship()],
                          [ship("E2", seed=0x81), empty_ship(), empty_ship(), empty_ship()]),
                         (3, [ship("H3", seed=0x72), empty_ship()],
                          [ship("E3", seed=0x82), ship("TwinB"), empty_ship()]),
                         (4, [ship("H4", seed=0x73), empty_ship()],
                          [ship("E4", seed=0x83), empty_ship(), empty_ship()])):
        testing.write_steam_save(live, n, _ctx_save(f"S{n}", base, exp), name=f"S{n}",
                                 saved_at=1_790_000_000 + n)
    one, two, three, four = (Place(live, "steam", n, "A") for n in (1, 2, 3, 4))
    store = held.Held()

    def named(name, context):
        return lambda a: a.kind == "ship" and a.name == name and a.context == context

    with testing.game_closed():
        _move(store, one, two, named("TwinA", "base"))
        a = next(x for x in api.assets_of(_now(store, two)) if named("TwinA", "base")(x))
        _edit(store, two, lambda r: copies.move_between_games(r, a, "expedition"))
        _move(store, three, two, named("TwinB", "expedition"))
        _move(store, two, four, named("TwinA", "expedition"))
        order = store.write_order()
        for k in range(len(order) + 1):
            total = sum(
                sum(1 for x in api.assets_of(api.parse_text(
                    store.text(p) if p in order[:k] else store.base(p).text()))
                    if x.kind == "ship" and x.name == "TwinA")
                for p in store.places())
            assert total >= 1, ([p.slot for p in order[:k]], [p.slot for p in order])


# --- F1b: the same through a file import (no trip) into the giver -----------------------------

def test_an_imported_clone_moved_on_does_not_take_the_moved_twin_s_trip(tmp_path):
    """As p1, but the red Twin comes into 2 from its own file (share.import_asset)."""
    one, two, three = _three(tmp_path)
    store = held.Held()
    with testing.game_closed():
        _edit(store, one, lambda r: edits.rename_save(r, "S1 renamed"))
        _move(store, one, two, _ship_at(1))
        src = _now(store, three)
        red = next(a for a in api.assets_of(src) if _ship_at(1)(a))
        data = share.export_asset(src, red, writer.current_member(three).info.base_version)
        shared = share.read_shared(data)
        _edit(store, two, lambda r: share.import_asset(shared, r))
        _move(store, two, three, _ship_at(3))
        _move(store, two, three, lambda a: a.kind == "ship" and a.name == "Other")
        seen = _blue_in_some_save_at_every_step(store)
        assert all(found for _w, found in seen), seen


# --- F2b: a stale trip (its asset left by another game) is taken by a lone copied clone -------

def test_a_lone_clone_takes_a_trip_whose_asset_left_by_the_other_game(tmp_path):
    """TwinA main 1 -> main 2, into 2's expedition, expedition 2 -> 4 (a new trip: its own
    still reads 'main game' and ends at 2). TwinB copied from 3 into 2's main game, the only
    main-game Twin there, moved 2 -> 3: it takes TwinA's old trip (1 -> 3). Save 4 gives
    another ship to 1. Edges 1->3, 2->4, 4->1, none 'TwinA 1 before 4': order [3, 1, 4, 2]
    and after 3 and 1 TwinA is in no save (counting the giver's clones would not catch it)."""
    from .test_copies import empty_ship, ship
    live = tmp_path / "st_76561198000000001"
    for n, base, exp in ((1, [ship("H1", seed=0x70), ship("TwinA"), empty_ship(), empty_ship()],
                          [ship("E1", seed=0x80), empty_ship()]),
                         (2, [ship("H2", seed=0x71), empty_ship(), empty_ship()],
                          [ship("E2", seed=0x81), empty_ship()]),
                         (3, [ship("H3", seed=0x72), ship("TwinB"), empty_ship()],
                          [ship("E3", seed=0x82), empty_ship()]),
                         (4, [ship("H4", seed=0x73), ship("Spare", seed=0x90), empty_ship()],
                          [ship("E4", seed=0x83), empty_ship()])):
        testing.write_steam_save(live, n, _ctx_save(f"S{n}", base, exp), name=f"S{n}",
                                 saved_at=1_790_000_000 + n)
    one, two, three, four = (Place(live, "steam", n, "A") for n in (1, 2, 3, 4))
    store = held.Held()

    def named(name, context):
        return lambda a: a.kind == "ship" and a.name == name and a.context == context

    with testing.game_closed():
        _move(store, one, two, named("TwinA", "base"))
        a = next(x for x in api.assets_of(_now(store, two)) if named("TwinA", "base")(x))
        _edit(store, two, lambda r: copies.move_between_games(r, a, "expedition"))
        _move(store, two, four, named("TwinA", "expedition"))
        src = _now(store, three)
        b = next(x for x in api.assets_of(src) if named("TwinB", "base")(x))
        _edit(store, two, lambda r: copies.copy_asset(src, b, r), reads=(three,))
        _move(store, two, three, named("TwinB", "base"))
        try:
            _move(store, four, one, named("Spare", "base"))
        except edits.EditError:
            return                              # refused: safe
        order = store.write_order()
        for k in range(len(order) + 1):
            total = sum(
                sum(1 for x in api.assets_of(api.parse_text(
                    store.text(p) if p in order[:k] else store.base(p).text()))
                    if x.kind == "ship" and x.name == "TwinA")
                for p in store.places())
            assert total >= 1, ([p.slot for p in order[:k]], [p.slot for p in order])
