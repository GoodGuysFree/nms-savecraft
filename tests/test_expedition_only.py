"""A save that has only an expedition (Multi-tools used to say "That save cannot be read now: This
save has no main game."): Ship slots, Multi-tools and Eggs/Companions show its expedition, say so,
and their changes go into it. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, shipslots, toolrack, writer
from nms_savecraft.gui import actions, pages_companions, pages_multitools

from .test_companions_page import _menagerie
from .test_gui import close, open_app, pump
from .test_multitools_page import _armoury
from .test_play_unlocks import data_root
from .test_shipslots_page import egg_gifting


def _expedition_only(root: dict) -> dict:
    root = dict(root)
    root["ExpeditionContext"] = root.pop("BaseContext")
    root["ActiveContext"] = "Season"
    return root


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    for slot, (root, name) in enumerate(((_armoury(), "Armoury"), (_menagerie(), "Menagerie"),
                                         (egg_gifting(), "Hatchery Run")), start=1):
        testing.write_steam_save(live, slot, _expedition_only(root), name=name,
                                 saved_at=1_790_000_000 + slot)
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


def _page(window, key: str, slot: int):
    page = window.show(key)
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _psd(window, place) -> dict:
    root = writer.root_seen(window.held, place)
    return api.get(root, "ExpeditionContext", "PlayerStateData")


def _named(root: dict) -> dict:
    """``root`` as a save holds it (its names hashed), as the pages read it."""
    return json.loads(api.dumps_named(root))


def test_the_game_shown_is_the_main_one_else_the_expedition():
    psd = {"Multitools": []}
    assert edits.game_of(_named({"BaseContext": {"PlayerStateData": psd}})) == "base"
    assert edits.game_of(_named({"BaseContext": {"PlayerStateData": psd},
                                 "ExpeditionContext": {"PlayerStateData": psd}})) == "base"
    assert edits.game_of(_named({"PlayerStateData": psd})) == "base"   # before expeditions
    only = _named({"ExpeditionContext": {"PlayerStateData": psd}})
    assert edits.game_of(only) == "expedition"
    assert edits.game_of({}) == "base"                                 # says it has none


def test_multi_tools_shows_the_expedition_and_stores_there(window):
    page = _page(window, "multitools", 1)
    assert page.context == "expedition"
    assert page.game_note.cget("text") == edits.GAME_WORDS["expedition"]
    assert page.tool_name(0) == "Blaster"
    assert "2 of 18" in page.rack_title.cget("text")
    entries = {label: cmd for label, cmd, on in page.menu_entries(2) if on}
    with testing.game_closed():
        entries[pages_multitools.STORE]()
    assert window.held.changes[0].what == "store the multi-tool 'Spare' in the rack"
    names = [api.get(r, "ArchivedName") for r in api.items(_psd(window, page.shown),
                                                          toolrack.LIST)]
    assert "Spare" in names


def test_eggs_and_companions_shows_the_expedition_and_unlocks_there(window, monkeypatch):
    page = _page(window, "companions", 2)
    assert page.context == "expedition"
    assert page.game_note.cget("text") == edits.GAME_WORDS["expedition"]
    assert page.pet_name(0) == "Tom"
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *_a, **_k: True)
    with testing.game_closed():
        dict((label, cmd) for label, cmd, on in page.menu_entries(("pet", 8))
             if on)[pages_companions.UNLOCK]()
    assert [c.what for c in window.held.changes] == ["unlock companion slot 9"]
    assert api.items(_psd(window, page.shown), "UnlockedPetSlots")[8] is True


def test_ship_slots_shows_the_expedition_and_says_so(window):
    page = window.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 3))
    page._picked()
    pump(window, lambda: page.root is not None)
    assert page.context == "expedition"
    assert page.game_note.cget("text") == edits.GAME_WORDS["expedition"]
    assert len(page.cards) == 12
    assert page.slots.context == "expedition"
    assert any(c.asset is not None and c.corvette for c in page.slots.cards)
    # its corvette problems are the expedition's, the "(!)" the page can show
    assert shipslots.has_problems(writer.root_seen(window.held, page.chosen())) == bool(
        page.slots.problems())
