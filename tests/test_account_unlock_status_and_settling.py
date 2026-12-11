"""Unlocking rewards for the account: the status and settling, each a test that failed before
its fix. Made-up saves, account files and game data only; the questions are patched."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import rewards, writer

from .test_gamedata import build_root
from .test_gui import close, save
from .test_unlock_rewards import _row, _window, unlocked


def _account(titles):
    return {"UserSettingsData": {"UnlockedSeasonRewards": [], "UnlockedTitles": titles,
                                 "UnlockedSpecials": [], "UnlockedTwitchRewards": []}}


@pytest.fixture
def both_locked(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    testing.write_account(live, _account([]))
    api.create_vault(tmp_path / "vault")
    return live, build_root(tmp_path / "nmsdata"), tmp_path / "vault"


# --- the status counts the unlocks written ----------------------------------------------------
def test_the_status_counts_the_unlocks_written_not_the_rows_chosen(
        both_locked, tmp_path, monkeypatch):
    """The page read two locked rewards; the game unlocked one of them before the user
    pressed Unlock. The core plans and writes one id (it leaves out what the account holds),
    but unlock_rewards reports n = len(locked) from the page: "Unlocked 2 rewards"."""
    from nms_savecraft.gui import actions
    live, data, vault = both_locked
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            assert page.tree.set(_row(page, "the First"), "status") == rewards.LOCKED
            said = []
            real = window.set_status
            monkeypatch.setattr(window, "set_status",
                                lambda text="": (said.append(text), real(text))[1])
            page.tree.selection_set([_row(page, "Metal Plating"), _row(page, "the First")])
            assert page._unlock() is not None                   # held
            testing.write_account(live, _account(["^T_ONE"]), saved_at=1_790_000_100)  # the game
            result = actions.apply_all(window)
            assert result is not None and result.status == "done", result
            assert unlocked(live, "UnlockedSeasonRewards") == ["^CASING"]
            assert unlocked(live, "UnlockedTitles") == ["^T_ONE"]           # one id written
            told = [s for s in said if s.startswith("Unlocked")]
            assert told and told[-1].startswith("Unlocked 1 reward "), told
        finally:
            close(window)


# --- settling a stopped account write -----------------------------------------------------------
def test_settling_a_stopped_account_write_does_not_offer_to_put_a_save_back(
        both_locked, monkeypatch):
    """An account write that stopped between its two files is offered at the next write.
    settle() names the choices from CHOICE_TEXT, made for slot writes: "Put the save back
    (recommended)" - it puts the account file back, no save."""
    from nms_savecraft.gui import actions
    live, _data, vault = both_locked
    with testing.game_closed():
        prepared = writer.prepare_unlock(live, {"UnlockedTitles": ["^T_ONE"]}, "x",
                                         vault_root=vault, live_dirs=[live])
        with testing.crash_during(prepared.session, "account_data_written"):
            with pytest.raises(testing.SimulatedCrash):
                writer.write_unlock(prepared)
        with pytest.raises(writer.Interrupted) as stopped:
            writer.open_session(vault, [live])
        seen = []
        monkeypatch.setattr(actions, "choose",
                            lambda parent, app, question, names, **_k: seen.append(names) or None)
        actions.settle(None, stopped.value)
    (names,) = seen
    assert names and not any("save" in n.lower() for n in names), names
