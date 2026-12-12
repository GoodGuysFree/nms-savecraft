"""Unlocks in Find items (a quick way to find an unlock and go to the Unlocks page to unlock
it): every reward and in-play unlock whose name matches is listed under the stacks;
opening one shows it chosen on the Unlocks page. Made-up saves and game data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config

from .test_gui import close, open_app, pump, save
from .test_play_unlocks import data_root


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": [], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    data = data_root(tmp_path / "nmsdata")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _unlock_rows(page):
    return [i for i in page.tree.get_children() if i in page.unlock_rows]


def test_a_matching_unlock_is_listed_with_its_kind(window):
    page = window.show("items")
    page.search("casing")
    (row,) = _unlock_rows(page)
    values = page.tree.item(row, "values")
    assert values[0] == "Casing of the Hunt"
    assert values[3] == "Unlock: Autophage parts"
    assert "1 unlock" in page.count.cget("text")
    page.search("no such thing at all")
    assert not _unlock_rows(page)


def test_the_top_search_box_takes_an_unlock_s_name_to_find_items(window):
    window.show("saves")
    window.search.delete(0, "end")
    window.search.insert(0, "Casing of the")
    window._global_search()
    assert window.current == "items"
    assert window.pages["items"].unlock_rows


def test_the_top_search_box_asks_when_an_asset_and_an_unlock_match(window, monkeypatch):
    """"covered" went to Assets, where an asset matched, and the Covered
    Crate unlock was never shown: unlocks count as Find items' matches, so it asks."""
    from nms_savecraft.gui import actions
    asked = []
    monkeypatch.setattr(window.pages["assets"], "would_list", lambda q: 1)
    monkeypatch.setattr(actions, "which_list",
                        lambda parent, q, n_assets, n_items, n_unlocks=0:
                        asked.append((q, n_assets, n_items, n_unlocks)) or "items")
    window.show("saves")
    window.search.delete(0, "end")
    window.search.insert(0, "Casing of the")
    window._global_search()
    assert asked == [("Casing of the", 1, 0, 1)]
    assert window.current == "items"
    assert window.pages["items"].unlock_rows


def test_which_list_names_the_unlocks_it_counts(window, monkeypatch):
    from tkinter import ttk

    from nms_savecraft.gui import actions
    seen = []

    def wait(win):
        for frame in win.winfo_children():
            for row in frame.winfo_children():
                for w in row.winfo_children():
                    if isinstance(w, ttk.Button):
                        seen.append(w.cget("text"))
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr("tkinter.Toplevel.grab_set", lambda self: None)
    actions.which_list(window, "covered", 1, 0, 4)
    assert "Inventory items and unlocks (4)" in seen
    seen.clear()
    actions.which_list(window, "glass", 2, 3)
    assert "Inventory items (3)" in seen


def test_opening_an_unlock_shows_it_chosen_on_the_unlocks_page(window):
    page = window.show("items")
    page.search("casing")
    (row,) = _unlock_rows(page)
    page.tree.selection_set([row])
    window.update()
    assert page.go.cget("text") == "Show on the Unlocks page"
    page._open()
    assert window.current == "rewards"
    unlocks = window.pages["rewards"]
    (chosen,) = unlocks.tree.selection()
    assert unlocks.tree.set(chosen, "name") == "Casing of the Hunt"
    # in its kind, picked on the left
    assert unlocks.kinds.selection() == ("autophage",) and unlocks.status.get() == "All"
