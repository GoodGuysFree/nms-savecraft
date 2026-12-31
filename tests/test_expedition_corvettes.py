"""The corvette problems of a save whose player is on an expedition: the save holds the main
game and the expedition, and the expedition is the one the game loads. The Problems page lists
the corvette problems of both, each naming its game, and Put it back acts on that game; Ship
slots shows the game the save is in, with a choice of the other, and its "(!)" counts both.
Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import problems, shipslots, slotflags, writer

from .test_corvettes import CORVETTE, MINE, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root
from .test_shipslots import FIGHTER, SHUTTLE, T1, T2, T_GONE
from .test_shipslots_page import egg_gifting, other


def on_expedition(main: dict, expedition: dict) -> dict:
    """``main``'s main game with ``expedition``'s as its expedition, the one the game loads
    (plain names)."""
    root = dict(main)
    root["ExpeditionContext"] = expedition["BaseContext"]
    root["ActiveContext"] = "Season"
    return root


def _plain_slot14() -> dict:
    """test_shipslots.slot14, before its names are hashed."""
    return save("Hatchery Run", [
        ship("Golden Vector", FIGHTER, 0x1), ship("", CORVETTE, T1),
        ship("The Hammer of the Deep", CORVETTE, T2), ship("", FIGHTER, 0xA5),
        ship("", SHUTTLE, 0xB5), ship("", FIGHTER, 0xF1), empty_ship()], [
        base("HomePlanetBase", MINE),
        base("PlayerShipBase", MINE, 4, parts=48, ts=T1 + 1),
        base("PlayerShipBase", MINE, 5, parts=85, ts=T2),
        base("PlayerShipBase", MINE, 1, parts=11, ts=T_GONE)], primary=6)


def _healthy_plain() -> dict:
    return save("Fine", [ship("Hall", CORVETTE, T1)],
                [base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 0, parts=7, ts=T1)])


def applied(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


# --- the detector and its fix ------------------------------------------------------------------

def test_an_expedition_s_corvette_problems_are_listed_and_named():
    root = testing.obfuscated(on_expedition(_healthy_plain(), _plain_slot14()))
    found = problems.corvettes(problems.Look(root))
    assert [(p.context, p.where, bool(p.fix)) for p in found] == [
        ("expedition", ("shipslots", 1, None), True),
        ("expedition", ("shipslots", 2, None), True)]
    assert all(" in the expedition " in p.words for p in found)
    assert "The corvette 'The Hammer of the Deep' (slot 3) in the expedition has" in \
        found[1].words


def test_put_it_back_acts_on_the_expedition_and_leaves_the_main_game_alone():
    root = testing.obfuscated(on_expedition(_healthy_plain(), _plain_slot14()))
    hammer = problems.corvettes(problems.Look(root))[1]
    after = applied(root, problems.fix_edit(root, hammer))
    assert [d.parts for d in shipslots.slots_of(after, "expedition").cards[2].designs] == [85]
    assert api.get(after, "BaseContext") == api.get(root, "BaseContext")
    assert not any(p.where == ("shipslots", 2, None)
                   for p in problems.corvettes(problems.Look(after)))


def test_both_games_problems_are_listed_each_with_its_own_game():
    main = _plain_slot14()
    root = testing.obfuscated(on_expedition(main, _plain_slot14()))
    found = problems.corvettes(problems.Look(root))
    assert [p.context for p in found] == ["base", "base", "expedition", "expedition"]
    assert not any("expedition" in p.words for p in found[:2])
    # the same words in each game, yet two problems: each fixed in its own game
    edit = problems.fix_edit(root, found[1])
    after = applied(root, edit)
    left = problems.corvettes(problems.Look(after))
    assert [(p.context, p.where) for p in left] == [
        ("base", ("shipslots", 1, None)), ("expedition", ("shipslots", 1, None)),
        ("expedition", ("shipslots", 2, None))]


def test_an_expedition_s_workshop_draft_and_unused_design_are_listed():
    exp = _healthy_plain()
    bases = exp["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"]
    bases.append(base("PlayerShipBase", MINE, 3, parts=4, ts=1_700_000_000))
    draft = base("UITempShipBase", MINE)
    draft["Objects"] = [{"ObjectID": "^PART", "Timestamp": 1} for _ in range(12)]
    bases.append(draft)
    root = testing.obfuscated(on_expedition(_healthy_plain(), exp))
    (orphan,) = problems.corvettes(problems.Look(root))
    (drafted,) = problems.corvette_drafts(problems.Look(root))
    assert orphan.context == drafted.context == "expedition"
    assert "design in the expedition is linked to slot 4" in orphan.words
    assert drafted.suggestion and "workshop in the expedition holds" in drafted.words


def test_a_save_s_mark_counts_the_expedition_s_corvette_problems():
    """Ship slots can show the expedition, so its problems mark the save too; the answers kept
    when only the main game counted are not read."""
    root = testing.obfuscated(on_expedition(_healthy_plain(), _plain_slot14()))
    assert shipslots.has_problems(root)
    assert not shipslots.has_problems(testing.obfuscated(_healthy_plain()))
    assert slotflags.FILE != "ship-slots-problems-v2.json"


# --- Ship slots and Go there ---------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, on_expedition(other(), egg_gifting()), name="Away",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, egg_gifting(), name="Home", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _ship_slots(window, slot):
    page = window.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def test_ship_slots_shows_the_game_the_save_is_in_and_offers_the_other(window):
    page = _ship_slots(window, 1)
    assert page.context == "expedition"
    assert page.game_box.winfo_manager() == "pack"
    assert page.game_box.get() == "Expedition"
    assert page.slots.problems()                    # egg_gifting's, in the expedition
    page.game_box.set("Main game")
    page._game_picked()
    assert page.context == "base" and page.slots.context == "base"
    assert not page.slots.problems()
    assert page.cards[1] is not None
    # another save, and back: the game picked for it stays
    page = _ship_slots(window, 2)
    assert page.context == "base" and page.game_box.winfo_manager() == ""
    page = _ship_slots(window, 1)
    assert page.context == "base"


def test_a_change_on_the_expedition_shown_goes_into_the_expedition(window):
    page = _ship_slots(window, 1)
    before = api.get(writer.root_seen(window.held, page.chosen()), "BaseContext")
    page._put_back(2)
    assert window.held.changes
    root = writer.root_seen(window.held, page.chosen())
    assert api.get(root, "BaseContext") == before
    assert [d.parts for d in shipslots.slots_of(root, "expedition").cards[2].designs] == [85]


def test_go_there_shows_the_game_of_the_problem(window):
    page = window.show("problems")
    page.check_now()
    rows = [(pl, p) for pl, p in page.listed_problems() if p.kind == "corvette"
            and pl.slot == 1]
    assert rows and all(p.context == "expedition" for _pl, p in rows)
    place, p = rows[0]
    ships = window.page("shipslots")
    ships._games[place] = "base"                    # the main game shown before
    page.go_there(place, p)
    window.update()
    assert window.current == "shipslots"
    assert ships.context == "expedition" and ships.selected == p.where[1]
    window.go_back()
    assert window.current == "problems"
