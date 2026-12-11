"""Unlock rewards for the whole account (the core writes the account file): chosen on the Rewards page, written at once after a question (the
account file is no save, so it is not held with the save changes), kept in the vault first.
Made-up saves, account files and game data only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import rewards, writer

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, build_root(tmp_path / "nmsdata"), tmp_path / "vault"


def unlocked(live, name):
    return api.get(api.read_account(live), "UserSettingsData", name)


def test_the_writer_adds_the_ids_to_the_account(world):
    live, _data, vault = world
    with testing.game_closed():
        prepared = writer.prepare_unlock(live, {"UnlockedSeasonRewards": ["^CASING"]},
                                         "unlock 1 reward", vault_root=vault, live_dirs=[live])
        assert not prepared.plan.blocked
        assert writer.write_unlock(prepared).status == "done"
    assert unlocked(live, "UnlockedSeasonRewards") == ["^CASING"]


def test_what_the_account_has_already_is_not_written_again(world):
    live, _data, vault = world
    with testing.game_closed():
        prepared = writer.prepare_unlock(live, {"UnlockedTitles": ["^T_ONE"]}, "x",
                                         vault_root=vault, live_dirs=[live])
    assert [b.code for b in prepared.plan.blocked] == ["NOTHING_TO_UNLOCK"]


def _window(live, data, vault, tmp_path):
    from nms_savecraft import config
    window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                      cache_dir=tmp_path / "cache", history=False, watch=False,
                      vault_root=vault)
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def _row(page, name):
    return next(i for i in page.tree.get_children() if page.tree.set(i, "name") == name)


def test_a_locked_reward_chosen_on_the_page_is_held_then_written_by_apply(world, tmp_path,
                                                                          monkeypatch):
    """A pending change like any other, no question; Apply All Changes
    writes only the locked one of those chosen."""
    from nms_savecraft.gui import actions
    live, data, vault = world
    asked = []
    for name in ("askokcancel", "askyesno"):
        monkeypatch.setattr(actions.messagebox, name, lambda *a, **k: asked.append(a) or True)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.selection_set([_row(page, "Metal Plating"), _row(page, "the First")])
            made = page._unlock()
            assert made is not None and made.unlock[1] == (("UnlockedSeasonRewards", "^CASING"),)
            assert not asked and unlocked(live, "UnlockedSeasonRewards") == []
            assert actions.apply_all(window).status == "done"
            assert unlocked(live, "UnlockedSeasonRewards") == ["^CASING"]
            assert not window.held
            page.read()
            assert page.tree.set(_row(page, "Metal Plating"), "status") == rewards.CLAIMABLE
        finally:
            close(window)


def test_nothing_is_held_while_the_game_runs(world, tmp_path, monkeypatch):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
    try:
        window._running = True                      # what the game check sets
        page = window.show("rewards")
        page.tree.selection_set([_row(page, "Metal Plating")])
        assert page._unlock() is None
        assert not window.held and unlocked(live, "UnlockedSeasonRewards") == []
    finally:
        close(window)


def test_choosing_only_unlocked_rewards_says_so(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live, data, vault = world
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.selection_set([_row(page, "the First")])
            assert page._unlock() is None
            assert told and "already" in told[0]
        finally:
            close(window)
