"""Unlock purple systems (set the flag and say what's missing): the Saves page sets PlayerStateData.HasDiscoveredPurpleSystems of the game the
save loads, the expedition's on an expedition; its question says when the current ship lacks
the Atlantid Drive (HDRIVEBOOST4) a warp to a purple star needs, unless the difficulty needs no
drive, and adds nothing to the ship; greyed, saying why, for a save that has them. Made-up
saves; no real dialog opens."""
from __future__ import annotations

import copy
import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import saveindex, travel
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, pages_other

from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixtures

BASE = ("BaseContext", "PlayerStateData")
EXPEDITION = ("ExpeditionContext", "PlayerStateData")


def _drive(raw, context="BaseContext"):
    ship = raw[context]["PlayerStateData"]["ShipOwnership"][0]
    ship["Inventory_TechOnly"] = {"Slots": [{"Id": "^HDRIVEBOOST4", "Amount": 1}]}


def _expedition(raw, unlocked_by_season=False):
    raw["ActiveContext"] = "Season"
    raw["ExpeditionContext"] = {"PlayerStateData": copy.deepcopy(
        raw["BaseContext"]["PlayerStateData"])}
    raw["CommonStateData"]["SeasonData"] = {"PurpleSystemsUnlocked": unlocked_by_season}
    return raw


def _after(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def _flag(root, where):
    return api.get(api.get(root, *where), "HasDiscoveredPurpleSystems")


def test_the_flag_is_set_and_a_missing_atlantid_drive_is_said():
    root = testing.obfuscated(save("First"))
    edit = travel.unlock_purple(root)
    assert edit.what == "unlock purple systems"
    assert _flag(_after(root, edit), BASE) is True
    assert len(edit.changes) == 1                       # nothing else: no drive added
    assert travel.PURPLE_NO_DRIVE in edit.ask and travel.PURPLE_UNTESTED in edit.ask
    assert travel.PURPLE_EXPEDITION not in edit.ask


def test_a_ship_with_the_drive_or_a_save_that_needs_none_hears_nothing_of_it():
    raw = save("First")
    _drive(raw)
    assert travel.PURPLE_NO_DRIVE not in travel.unlock_purple(testing.obfuscated(raw)).ask
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"]["DifficultyState"] = {
        "Settings": {"WarpDriveRequirements": False}}       # the Creative preset, or custom
    assert travel.PURPLE_NO_DRIVE not in travel.unlock_purple(testing.obfuscated(raw)).ask


def test_a_save_that_has_them_is_refused():
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"]["HasDiscoveredPurpleSystems"] = True
    with pytest.raises(EditError, match="already"):
        travel.unlock_purple(testing.obfuscated(raw))
    with pytest.raises(EditError, match="already"):         # the season unlocked them
        travel.unlock_purple(testing.obfuscated(_expedition(save("First"), True)))


def test_on_an_expedition_the_expedition_s_flag_is_set_and_said():
    root = testing.obfuscated(_expedition(save("First")))
    edit = travel.unlock_purple(root)
    after = _after(root, edit)
    assert _flag(after, EXPEDITION) is True
    assert _flag(after, BASE) is not True                   # the main game keeps its own
    assert edit.what == "unlock purple systems in the expedition"
    assert travel.PURPLE_EXPEDITION in edit.ask


def test_each_game_s_access_is_kept_with_the_save_s_facts(tmp_path):
    raw = _expedition(save("First"))
    raw["BaseContext"]["PlayerStateData"]["HasDiscoveredPurpleSystems"] = True
    facts = saveindex.root_facts(testing.obfuscated(raw))
    assert facts.purple == {"base": True, "expedition": False}
    path = tmp_path / ("0" * 64 + ".json")
    saveindex._store(path, facts)
    assert saveindex._load(path).purple == facts.purple


# --- on the Saves page -------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config

    from .test_gui import build_root
    live = tmp_path / "st_76561198000000001"
    has = save("Has")
    has["BaseContext"]["PlayerStateData"]["HasDiscoveredPurpleSystems"] = True
    testing.write_steam_save(live, 1, save("Lacks"), name="Lacks", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, has, name="Has", saved_at=1_790_000_100)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _select(page, slot):
    iid = next(i for i, r in page.rows.items() if r.place.slot == slot)
    page.tree.selection_set(iid)
    page._buttons()
    return iid


def test_the_button_is_greyed_saying_why_for_a_save_that_has_them(window, monkeypatch):
    from nms_savecraft.gui import itemactions
    page = window.show("saves")
    window.update()
    assert page.purple_btn.cget("text") == pages_other.UNLOCK_PURPLE
    iid = _select(page, 2)
    assert page.purple_btn.instate(["disabled"])
    assert itemactions.tip_of(page.purple_btn) == travel.PURPLE_HAS
    menu = page.row_menu(iid)
    labels = [str(menu.entrycget(i, "label")) for i in range(menu.index("end") + 1)
              if menu.type(i) == "command"]
    assert f"{pages_other.UNLOCK_PURPLE}: {travel.PURPLE_HAS}" in labels
    _select(page, 1)
    assert page.purple_btn.instate(["!disabled"]) and not itemactions.tip_of(page.purple_btn)


def test_the_button_asks_then_holds_the_change(window, monkeypatch):
    page = window.show("saves")
    window.update()
    _select(page, 1)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    first = window.snapshot
    with testing.game_closed():
        page.purple_btn.invoke()
    assert asked and travel.PURPLE_NO_DRIVE in asked[0]     # the ship lacks the drive: said
    assert window.held.changes[-1].what == "unlock purple systems"
    assert pump(window, lambda: window.snapshot is not first and not window._loading)
    _select(page, 1)                                        # as held: it has them now
    assert page.purple_btn.instate(["disabled"])


# --- on the Unlocks page too (a tester looked for it there) ------------------------------------

def _show_unlocks(window, slot):
    page = window.show("rewards")
    window.update()
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()
    window.update()
    return page


def test_the_unlocks_page_offers_it_greyed_as_the_saves_page(window, monkeypatch):
    from nms_savecraft.gui import itemactions, pages_rewards
    page = _show_unlocks(window, 2)
    assert page.purple_btn.cget("text") == pages_rewards.UNLOCK_PURPLE
    assert page.purple_btn.instate(["disabled"])
    assert itemactions.tip_of(page.purple_btn) == travel.PURPLE_HAS
    page = _show_unlocks(window, 1)
    assert page.purple_btn.instate(["!disabled"])
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        page.purple_btn.invoke()
    assert asked and travel.PURPLE_NO_DRIVE in asked[0]     # the same question
    assert window.held.changes[-1].what == "unlock purple systems"


@pytest.mark.parametrize("query", ["purple", "purple systems", "galaxy map"])
def test_the_search_box_finds_it_on_both_pages(query):
    from nms_savecraft.gui import finder
    found = [(s.name, s.page) for s in finder.matches(query)]
    assert ("Unlock purple systems", "rewards") in found
    assert ("Unlock purple systems", "saves") in found
