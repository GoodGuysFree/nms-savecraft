"""Every place the window can keep the user waiting a second or more on a slow computer shows
the busy pointer while it works (36 places on the
window's thread, the pages' fill after every read the main one). Made-up saves."""
from __future__ import annotations

import inspect

import pytest

from nms_savecraft.gui import (actions, app as app_mod, pages_assets, pages_inventory,
                               pages_items, pages_other, pages_rewards, pages_shipslots,
                               pages_storage, waiting, widgets)

from .test_gui import app, world  # noqa: F401 - the fixtures


@pytest.mark.parametrize("method", [
    app_mod.App.show,                       # a page built and filled
    app_mod.App.open_inventory,
    app_mod.App.retheme,
    pages_assets.AssetsPage.refresh,        # thousands of rows, on every filter key
    pages_assets.AssetsPage._picture,       # the asset drawn pixel by pixel
    pages_inventory.InventoriesPage._fill_asset,
    pages_items.ItemsPage.run,              # every stack of every save
    pages_other.SettingsPage._clear,
    pages_other.HistoryPage._fill,
    pages_other.HistoryPage.compare,
    pages_shipslots.ShipSlotsPage._save_chosen,
    pages_shipslots.ShipSlotsPage.fill,
    pages_storage.StoragePage.refresh,
    pages_rewards.RewardsPage.read,
    pages_rewards.RewardsPage.fill,
])
def test_a_slow_handler_waits_under_the_busy_pointer(method):
    assert getattr(method, "__wrapped__", None) is not None, method.__qualname__


@pytest.mark.parametrize("function", [
    app_mod.App._show_read,                 # every page fills from the new read
    app_mod.App.zoom,                       # after it says no to a change being written
    app_mod.App._global_search,             # looks through every stack, then asks where
    app_mod.App.reload,                     # each save with changes held looked at again
    actions._member_now,                    # a folder's saves read (about 25 actions)
    actions.duplicate_save,
    pages_inventory.add_item_dialog,        # every item of the game, and each key's refill
    widgets.Sorter.again,
    widgets.Sorter.clear,
])
def test_the_slow_part_waits_under_the_busy_pointer(function):
    assert "wait_cursor" in inspect.getsource(function), function.__qualname__


def test_no_action_scans_a_folder_without_the_busy_pointer():
    source = inspect.getsource(actions)
    assert source.count("writer.current_member(") == 1      # inside _member_now only


def test_a_save_s_member_is_read_under_the_busy_pointer(app, monkeypatch):
    seen = []
    monkeypatch.setattr(actions.writer, "current_member",
                        lambda place: seen.append(waiting.is_held(app)) or "member")
    assert actions._member_now(app, object()) == "member"
    assert seen == [True] and not waiting.is_held(app)


def test_the_pages_fill_from_a_read_under_the_busy_pointer(app, monkeypatch):
    seen = []
    page = next(iter(app.pages.values()))
    monkeypatch.setattr(app, "_deliver", lambda page_, value: seen.append(waiting.is_held(app))
                        or True)
    app._show_read("done", app.snapshot)
    assert seen and all(seen) and not waiting.is_held(app)
    assert page is not None
