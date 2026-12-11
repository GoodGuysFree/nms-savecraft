"""The Companions & Eggs page: a save's companion
slots (locked ones too), the battle team and its eggs as tiles; drag or Move to slot...,
Release..., Unlock slot and Make ready to hatch act here; a tile's menu holds the Assets page's
actions too. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import time

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft.gui import actions, pages_companions

from .test_companions import accessories, pet
from .test_copies import egg_item
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def _menagerie():
    pets = [pet("CAT", "Tom"), pet(), pet("DOG", "Rex"), pet("BIRD", "Tweety")] + [
        pet() for _ in range(26)]
    # Kit has no egg item anywhere (Egg check's NO ITEM); Pip's is in the exosuit
    eggs = [pet("EGGCAT", "Kit"), pet(), pet("EGGDOG", "Pip")] + [pet() for _ in range(15)]
    eggs[0]["BirthTime"] = eggs[2]["BirthTime"] = int(time.time()) - 3600   # not ready yet
    psd = {"Inventory": {"Slots": [egg_item(3)], "ValidSlotIndices": [{"X": 0, "Y": 0}],
                         "Width": 1, "Height": 1},
           "Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(30)],
           "UnlockedPetSlots": [i < 6 for i in range(30)], "Eggs": eggs,
           "PetBattleTeam": {"TeamMembers": [{"PetIndex": 0}, {"PetIndex": -1},
                                             {"PetIndex": 2}]},
           "PrimaryShip": 0, "ShipOwnership": [], "ShipUsesLegacyColours": []}
    return {"CommonStateData": {"SaveName": "Menagerie"}, "BaseContext": {"PlayerStateData": psd}}


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _menagerie(), name="Menagerie", saved_at=1_790_000_000)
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


def _page(window):
    page = window.show("companions")
    page.save_box.current(0)
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _on(page, key):
    return {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(key)}


def _do(page, key, text):
    return next(cmd for label, cmd, on in page.menu_entries(key) if label == text and on)


def test_the_page_follows_multi_tools(window):
    keys = [k for k, _label, _cls in window.page_defs]
    assert keys[keys.index("multitools") + 1] == "companions"


def test_slots_eggs_and_the_team_are_shown(window):
    page = _page(window)
    assert len([k for k in page.rings if k[0] == "pet"]) == 30
    assert len([k for k in page.rings if k[0] == "egg"]) == 18
    assert "3 of 30" in page.pets_title.cget("text")
    assert "2 of 18" in page.eggs_title.cget("text")
    assert page.team_line.cget("text") == "Battle team: Tom, Rex"


def test_a_companion_dropped_on_another_slot_moves_there(window):
    page = _page(window)
    with testing.game_closed():
        page.move(0, 4)
    assert window.held.changes[0].what == "move companion 'Tom' to slot 5"


def test_the_page_s_own_entries_are_greyed_where_they_do_not_apply(window):
    page = _page(window)
    on = _on(page, ("pet", 1))                      # empty, unlocked
    assert not on[pages_companions.MOVE] and not on[pages_companions.UNLOCK]
    on = _on(page, ("pet", 8))                      # empty, locked
    assert on[pages_companions.UNLOCK] and not on[pages_companions.RELEASE]
    on = _on(page, ("pet", 0))
    assert on[pages_companions.MOVE] and on[pages_companions.RELEASE]
    assert on["Traits..."]                          # the Assets page's too


def test_release_asks_and_unlock_holds(window, monkeypatch):
    page = _page(window)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        _do(page, ("pet", 2), pages_companions.RELEASE)()
        page.read()
        _do(page, ("pet", 8), pages_companions.UNLOCK)()
    assert asked and "Rex" in asked[0]
    assert [c.what for c in window.held.changes] == ["release companion 'Rex'",
                                                     "unlock companion slot 9"]


def test_an_egg_is_made_ready_to_hatch(window):
    page = _page(window)
    on = _on(page, ("egg", 1))
    assert not on[pages_companions.HATCH]           # empty
    with testing.game_closed():
        _do(page, ("egg", 2), pages_companions.HATCH)()
    assert window.held.changes[0].what == "make 'Pip' ready to hatch"


def test_the_bar_follows_the_tile_chosen(window):
    page = _page(window)
    page.choose(("egg", 0))
    assert [b.cget("text") for b in page.bar_buttons][0] == pages_companions.HATCH
    page.choose(("pet", 3))
    assert [b.cget("text") for b in page.bar_buttons][0] == pages_companions.MOVE
    assert page.what.cget("text").startswith("Companion slot 4, Tweety")
    with testing.game_closed():
        page.move(3, 5)
    assert window.held.changes[0].what == "move companion 'Tweety' to slot 6"


def test_a_companion_moved_has_its_red_dot_in_both_slots(window):
    """What a change held touched shows its dot."""
    from nms_savecraft.gui import dots
    page = _page(window)
    with testing.game_closed():
        page.move(0, 4)
    page.read()
    red = str(dots.image(window, dots.NEW))

    def dot(key):
        image = page.dots[key].cget("image")
        return str(image[0]) if isinstance(image, tuple) and image else str(image)
    assert dot(("pet", 0)) == red and dot(("pet", 4)) == red and dot(("pet", 2)) == ""
