"""The Optimize page: a save's size as a bar of blocks, its base parts and claimed stations, and the
changes it holds (duplicate parts, an ended expedition part). Made-up saves in temp folders; no
real dialog opens (each question is answered here)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, optimize
from nms_savecraft.gui import messagebox

from .test_construction import base
from .test_gui import close, open_app, pump, save
from .test_optimize import NOW, a_base, part, season
from .test_play_unlocks import data_root


def a_save(name, redeemed="Redeemed"):
    root = save(name)
    root["ActiveContext"] = "Main"
    home = a_base("HomePlanetBase", "Home", [part(), part(ts=2), part(pos=(9.0, 0.0, 0.0))])
    root["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"] = [
        home, base("PlayerSpaceStationBase", 200, name="Station A")]
    root["ExpeditionContext"] = {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0},
        "PersistentPlayerBases": [base("ExternalPlanetBase", 40)]}}
    root.setdefault("CommonStateData", {}).update(season(ends=NOW - 100, redeemed=redeemed))
    return root


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, a_save("First"), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, a_save("Second", redeemed="Available"), name="Second",
                             saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        data = data_root(tmp_path / "nmsdata")
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _page(window, slot=1):
    page = window.show("optimize")
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()
    return page


def test_the_page_comes_after_terrain(window):
    keys = [k for k, _label, _cls in window.page_defs]
    assert keys[keys.index("rewards") + 1:keys.index("rewards") + 3] == ["terrain", "optimize"]
    assert dict((k, label) for k, label, _c in window.page_defs)["optimize"] == "Optimize"


def test_the_page_shows_the_size_parts_stations_and_what_can_go(window):
    page = _page(window)
    r = page.result
    assert r is not None and sum(b.size for b in r.blocks) == r.total
    assert page.size_title.cget("text").startswith("Size: ")
    assert r.parts == 3 + 200
    assert page.now["parts"].cget("text") == "203 / 21,000"
    assert [(s.name, s.parts) for s in r.stations] == [("Station A", 200)]
    assert "Manage Station > Delete Base" in page.station_hint.cget("text")
    assert [page.station_tree.item(i, "values")[0] for i in page.station_tree.get_children()] \
        == ["Station A"]
    assert r.duplicate_count == 1
    assert page.buttons["duplicates"].cget("text") == "Remove 1 duplicate"
    assert not page.buttons["duplicates"].instate(["disabled"])
    assert not page.buttons["expedition"].instate(["disabled"])
    # point at a block: its name and size
    window.deiconify()
    window.geometry("1200x900")
    window.update()
    b = page.block_under(2, 5)
    assert b is not None and b.words in page.block_tip(b)


def test_remove_duplicates_holds_one_change(window, monkeypatch):
    page = _page(window)
    asked = []
    monkeypatch.setattr(messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or True)
    with testing.game_closed():
        page.remove_duplicates()
    assert len(window.held) == 1 and "duplicate base part" in window.held.changes[0].what
    assert "The copy you see stays" in asked[0]
    page = _page(window)                                # as held
    assert page.result.duplicate_count == 0
    assert page.buttons["duplicates"].instate(["disabled"])


def test_remove_expedition_asks_first_and_holds_the_removal(window, monkeypatch):
    page = _page(window)
    asked = []
    monkeypatch.setattr(messagebox, "askyesnocancel",
                        lambda title, text, **k: asked.append((text, k)) or True)
    with testing.game_closed():
        page.remove_expedition()
    text, words = asked[0]
    assert text.endswith(optimize.FINISHED_QUESTION)
    assert "context" not in optimize.FINISHED_QUESTION       # no jargon (review 2 E4)
    assert "Copy to the main game" in text and words["no"] == "No, go to Assets"
    assert len(window.held) == 1 and "expedition part" in window.held.changes[0].what
    page = _page(window)
    assert page.result.expedition is None


def test_no_goes_to_assets_and_changes_nothing(window, monkeypatch):
    page = _page(window)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)
    page.remove_expedition()
    assert window.current == "assets" and len(window.held) == 0


def test_an_expedition_with_end_rewards_waiting_is_not_offered(window):
    page = _page(window, slot=2)
    b = page.buttons["expedition"]
    assert b.instate(["disabled"]) and "end rewards are still waiting" in b.tip_text


def test_go_there_opens_ship_slots_on_the_same_save(window):
    page = _page(window, slot=2)
    page.go_to_workshop()
    assert window.current == "shipslots"
    assert window.pages["shipslots"].chosen().slot == 2
