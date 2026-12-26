"""A planet's name is the one its player gave it: a save keeps only the names its own player
gave (its Planet discoveries), so a name given in another of the player's saves is shown when
this save has none; this save's own name wins. Kept with each save's other facts. Made-up saves."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, loadline, saveindex, travel
from nms_savecraft.gui import actions

from .test_gamedata import build_root
from .test_gui import close, open_app, save
from .test_terrain_page import terrain_save
from .test_terrainstore import A

SYSTEM = (10, 1, 30, 0x55)
PLANET = travel.address_of(1, SYSTEM, 3)


def _discoveries(plain: dict, records: list) -> dict:
    plain["DiscoveryManagerData"] = {"DiscoveryData-v1": {"Store": {"Record": records}}}
    return plain


def _planet(ua: int, name: str | None = None, seed: str = "0x3") -> dict:
    return {"DD": {"UA": f"0x{ua:X}", "DT": "Planet", "VP": [seed, 0]},
            "DM": {"CN": name} if name is not None else {}}


def _root(records: list) -> dict:
    return api.parse_text(api.dumps(testing.obfuscated(_discoveries(save("First"), records))))


def _live(place: str, saved: int, planets: list | None) -> SimpleNamespace:
    return SimpleNamespace(place=place, member=SimpleNamespace(effective_timestamp=saved),
                           facts=SimpleNamespace(planets=planets))


def test_a_save_keeps_the_names_its_player_gave_planets():
    root = _root([_planet(PLANET, "Home Rock"), _planet(PLANET + 1), _planet(PLANET + 2, "  "),
                  {"DD": {"UA": f"0x{PLANET & ~(0xF << 52):X}", "DT": "SolarSystem",
                          "VP": ["0x1", 0]}, "DM": {"CN": "Sol"}}])
    assert saveindex.root_facts(root).planets == [[PLANET, "Home Rock"]]


def test_the_newest_save_s_name_wins_and_the_skipped_save_is_left_out():
    saves = [_live("old", 100, [[PLANET, "Old Name"], [A, "Only Here"]]),
             _live("new", 200, [[PLANET, "New Name"]]),
             _live("this", 300, [[PLANET, "This Save"]]),
             _live("unread", 400, None)]
    assert saveindex.given_planet_names(saves, skip="this") == {PLANET: "New Name",
                                                                A: "Only Here"}


def test_this_save_s_own_name_wins_then_another_save_s_then_the_game_s():
    galaxy, planet = 1, 3
    elsewhere = {PLANET: "Named Elsewhere"}
    own = _root([_planet(PLANET, "Named Here")])
    assert loadline.planet_name(own, None, galaxy, SYSTEM, planet, elsewhere) == "Named Here"
    unnamed = _root([_planet(PLANET)])
    assert loadline.planet_name(unnamed, None, galaxy, SYSTEM, planet, elsewhere) \
        == "Named Elsewhere"
    # a planet this save never discovered still has the name given elsewhere
    none = _root([])
    assert loadline.planet_name(none, None, galaxy, SYSTEM, planet, elsewhere) \
        == "Named Elsewhere"
    assert loadline.planet_name(none, None, galaxy, SYSTEM, planet) is None
    assert loadline.planet_name(unnamed, None, galaxy, SYSTEM, planet, {}) is None   # no data


def test_a_cached_save_without_its_planet_names_is_read_again(tmp_path):
    live = tmp_path / "st_1"
    testing.write_steam_save(live, 1, _discoveries(save("First"), [_planet(PLANET, "Rock")]),
                             name="First")
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    first = saveindex.facts_of(data, cache_dir=cache)
    assert first.planets == [[PLANET, "Rock"]]
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    assert held["planets_v"] == saveindex.PLANETS_VERSION
    assert saveindex.cached_facts(cached.stem, cache).planets == first.planets   # kept
    held.pop("planets")                 # cached by an older Savecraft
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.cached_facts(cached.stem, cache).planets is None
    assert saveindex.facts_of(data, cache_dir=cache).planets == first.planets    # read again


def test_the_terrain_page_shows_a_planet_s_name_given_in_another_save(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, terrain_save("First"), name="First",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _discoveries(save("Second"), [_planet(A, "Glyph Planet")]),
                             name="Second", saved_at=1_790_000_100)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: None)
    with testing.game_closed():
        try:
            app = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                           history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        app.withdraw()
        deadline = time.time() + 30
        while app.snapshot is None and time.time() < deadline:
            app.update()
            time.sleep(0.02)
        try:
            page = app.show("terrain")
            app.update()
            first = next(i for i, s in enumerate(page.saves) if s.place.slot == 1)
            if page.save_box.current() != first:
                page.save_box.current(first)
                page._picked()
                app.update()
            assert page._labels[A] == "Glyph Planet"
            shown = [page.planets.item(k, "values") for k in page.planets.get_children()]
            assert any("Glyph Planet" in v for v in shown)
        finally:
            close(app)
