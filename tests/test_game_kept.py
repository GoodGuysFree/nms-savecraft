"""The game a page shows of a save (main game or expedition) is kept per save and per page for
the next start, and falls back when the save no longer has it; a save with only an expedition
(a new game started on one, not finished: no main game in it) opens on its expedition on every
page, Inventories too, and never shows an empty main game. Made-up saves in temp folders; a
restart is a new window made with the settings the last one kept; no real dialog opens."""
from __future__ import annotations

import dataclasses
import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import storage

from .test_expedition_corvettes import on_expedition
from .test_expedition_pages import _expedition, _main
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root

PAGES = ("inventories", "shipslots", "multitools", "companions")


def _both_at_home() -> dict:
    """A main game and an expedition, the game playing the main game."""
    root = dict(_main())
    root["ExpeditionContext"] = _expedition()["BaseContext"]
    root["ActiveContext"] = "Main"
    return root


def _expedition_only() -> dict:
    """A new game started on an expedition: only an expedition, the one the game plays."""
    return {"CommonStateData": {"SaveName": "Only"}, "ActiveContext": "Season",
            "ExpeditionContext": _expedition()["BaseContext"]}


@pytest.fixture
def world(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    for slot, (root, name) in enumerate(((_both_at_home(), "Both"),
                                         (on_expedition(_main(), _expedition()), "Away"),
                                         (_expedition_only(), "Only"),
                                         (_main(), "Home")), start=1):
        testing.write_steam_save(live, slot, root, name=name, saved_at=1_790_000_000 + slot)
    api.create_vault(tmp_path / "vault")
    first = config.Settings(game_data=str(data_root(tmp_path / "nmsdata")))
    windows = []

    def start(settings=first):
        """A window, as Savecraft starts with ``settings``."""
        win = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                       history=False, watch=False, vault_root=tmp_path / "vault")
        windows.append(win)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        return win

    with testing.game_closed():
        try:
            yield start
        finally:
            for win in windows:
                try:
                    close(win)
                except Exception:   # noqa: BLE001 - closed by the test already
                    pass


def _place(win, slot):
    return next(s.place for s in win.snapshot.live.saves if s.place.slot == slot)


def _show(win, key: str, slot: int):
    """Page ``key`` showing the save in ``slot``, as a user picks it in its save box."""
    page = win.show(key)
    win.update()
    if key == "inventories":
        place = _place(win, slot)
        if page.shown != place:
            page.save.set(page._label_of(place))
            page._on_save()
            win.update()
        return page
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    shown = page._read_place if key == "shipslots" else lambda: page.shown
    pump(win, lambda: page.root is not None and shown() == _place(win, slot))
    return page


def _game(page) -> str:
    """The game the page shows."""
    if hasattr(page, "inventories"):
        games = {i.context for i in page.inventories}
        assert len(games) == 1, games
        return games.pop()
    return page.context


def _pick(win, page, game: str) -> None:
    """The user picks ``game`` ("base", "expedition") in the page's Game choice."""
    if hasattr(page, "inventories"):
        page.save.set(page._label_of(page.shown, game))
        page._on_save()
    else:
        box = page.game_box if hasattr(page, "game_box") else page.games.box
        box.set({"base": "Main game", "expedition": "Expedition"}[game])
        page._game_picked()
    win.update()


def _restart(win, start, slot):
    """Close ``win`` and start again with the settings it kept, the save in ``slot`` picked
    last (what a real close keeps)."""
    kept = dataclasses.replace(win.settings, inventory_save=storage.key_of(_place(win, slot)))
    close(win)
    return start(kept)


@pytest.mark.parametrize("key", PAGES)
def test_the_game_picked_is_shown_again_after_a_restart(world, key):
    win = world()
    page = _show(win, key, 1)
    assert _game(page) == "base"                # the game the save plays
    _pick(win, page, "expedition")
    assert _game(page) == "expedition"
    assert json.loads(win.settings.games_shown)[key] == {
        storage.key_of(_place(win, 1)): "expedition"}
    win = _restart(win, world, 1)
    page = _show(win, key, 1)
    assert _game(page) == "expedition"
    # each page its own: another page still shows the game the save plays
    other = next(k for k in PAGES if k != key)
    assert _game(_show(win, other, 1)) == "base"


@pytest.mark.parametrize("key", PAGES)
def test_a_save_opens_on_the_game_it_plays_until_another_is_picked(world, key):
    win = world()
    win = _restart(win, world, 2)               # "Away": on its expedition
    page = _show(win, key, 2)
    assert _game(page) == "expedition"
    _pick(win, page, "base")
    win = _restart(win, world, 2)
    assert _game(_show(win, key, 2)) == "base"


@pytest.mark.parametrize("key", PAGES)
def test_a_game_kept_for_a_save_that_no_longer_has_it_falls_back(world, key):
    win = world()
    home = storage.key_of(_place(win, 4))       # one game only
    kept = dataclasses.replace(win.settings, inventory_save=home,
                               games_shown=json.dumps({key: {home: "expedition"}}))
    close(win)
    win = world(kept)
    assert _game(_show(win, key, 4)) == "base"


@pytest.mark.parametrize("key", PAGES)
def test_a_save_with_only_an_expedition_opens_on_it(world, key):
    win = world()
    win = _restart(win, world, 3)
    page = _show(win, key, 3)
    assert _game(page) == "expedition"
    if key == "inventories":
        # listed once, as the save it is: no empty main game to pick
        assert [k for k, s in page.places.items() if s.place == _place(win, 3)] == [
            page.save.get()]
        assert page.inventories
    else:
        box = page.game_box if hasattr(page, "game_box") else page.games.box
        assert box.winfo_manager() == ""        # no Game choice
