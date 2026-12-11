"""Ship slots after scrolling, and the red dots of a held change: each finding proven by a
failing test first. Made-up saves in temp folders."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import shiparchive

from .test_corvettes import MINE, base, empty_ship, save, ship
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root
from .test_ship_archive_page import _stored
from .test_shipslots import FIGHTER
from .test_shipslots_scroll import _in_view, _settle, _shown, quiet  # noqa: F401 - fixture


def _archive(psd, stored):
    psd[shiparchive.LIST] = list(stored) + [copy.deepcopy(shiparchive.EMPTY_RECORD)
                                            for _ in range(18 - len(stored))]


def _saves():
    tall = save("Givers", [ship("Dart", FIGHTER, 0x11), ship("Lance", FIGHTER, 0x13)] + [
        empty_ship() for _ in range(10)],
                [base("HomePlanetBase", MINE)])
    tall["BaseContext"]["PlayerStateData"]["CurrentFreighter"] = {
        "Filename": "MODELS/COMMON/SPACECRAFT/INDUSTRIAL/FREIGHTERS/FREIGHTER.SCENE.MBIN"}
    _archive(tall["BaseContext"]["PlayerStateData"],
             [_stored(f"Wraith {n}", 0x200 + n) for n in range(17)])
    short = save("Fresh", [ship("Starter", FIGHTER, 0x12)] + [empty_ship() for _ in range(11)],
                 [base("HomePlanetBase", MINE)])
    short["BaseContext"]["PlayerStateData"]["CurrentFreighter"] = {"Filename": ""}
    _archive(short["BaseContext"]["PlayerStateData"], [])
    return tall, short


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    tall, short = _saves()
    testing.write_steam_save(live, 1, tall, name="Givers", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, short, name="Fresh", saved_at=1_790_000_100)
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


def _pick(page, slot):
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()


def test_a_shorter_save_after_scrolling_down_is_seen_from_its_top(window):
    """Scrolled down to the 18 archived ships of one save, another save "became empty":
    its cards were above the view, which stayed where it was."""
    page = window.show("shipslots")
    _shown(window, page)
    _pick(page, 1)
    _settle(window, page)
    page.grid_view.canvas.yview_moveto(1.0)
    _settle(window)
    assert page.grid_view.canvas.yview()[0] > 0
    _pick(page, 2)
    _settle(window, page)
    assert _in_view(page.grid_view, page.rings[0])


def test_a_save_with_no_freighter_says_how_to_use_the_archive(window):
    page = window.show("shipslots")
    _pick(page, 2)
    text = page.archive_title.cget("text")
    assert "No freighter owned" in text and "0 of 18" not in text
    _pick(page, 1)
    assert page.archive_title.cget("text") == "Starship Archive: 17 of 18"


def _dot(label):
    image = label.cget("image")             # Tk gives a tuple of one name, or ""
    return str(image[0]) if isinstance(image, tuple) and image else str(image)


def test_what_a_change_held_touched_has_its_red_dot(window):
    """The new archive slot and the now empty slot used to have no red dot."""
    from nms_savecraft.gui import dots
    page = window.show("shipslots")
    _pick(page, 1)
    with testing.game_closed():
        page.archive_ship(0)
    page.read()                                 # as on_held does while the page shows
    red = str(dots.image(window, dots.NEW))
    assert _dot(page.card_dots[0]) == red       # the slot it left
    assert _dot(page.card_dots[1]) == ""
    new = max(page.archive_cards)
    assert _dot(page.archived_dots[new]) == red  # where it went


def test_the_new_pages_dot_what_a_change_touched(tmp_path, monkeypatch):
    from nms_savecraft.gui import dots

    from .test_multitools_page import _armoury
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _armoury(), name="Armoury", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        try:
            assert pump(win, lambda: win.snapshot is not None)
            page = win.show("multitools")
            page.save_box.current(0)
            page._picked()
            page.store(2)
            page.read()
            red = str(dots.image(win, dots.NEW))
            assert _dot(page.dots[("stored", 2)]) == red      # where it went
            assert _dot(page.dots[("tool", 2)]) == red        # the place it left
            assert _dot(page.dots[("tool", 0)]) == ""         # a tool it did not move
            assert _dot(page.dots[("stored", 0)]) == ""
        finally:
            close(win)
