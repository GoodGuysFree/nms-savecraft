"""Unlocks written after a stop. Made-up saves in temp folders only; no real dialog opens.

Closing with changes held, Yes (apply them), when the saves were written but an
unlock held with them could not be: the window closed and the unlock was lost.
An unlock, or the undo of one, that the core finished but whose line in Savecraft's
list of changes was not written (a crash between them) was never listed: the unlock could
not be undone, and an undone one stayed undoable."""
from __future__ import annotations

import tkinter as tk
from nms_savecraft.gui import messagebox

from nms_save_vault.core import api, testing

from nms_savecraft import writer
from nms_savecraft.edits import Edit

from .test_gui import close
from .test_unlock_held import _held_unlock, quiet  # noqa: F401 - fixture
from .test_unlock_rewards import _window, unlocked, world  # noqa: F401 - fixture


def _alive(window) -> bool:
    try:
        return bool(window.winfo_exists())
    except tk.TclError:
        return False


def test_closing_with_apply_stays_open_while_an_unlock_still_waits(world, tmp_path, quiet,
                                                                   monkeypatch):
    live, data, vault = world
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: True)   # Yes: apply
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            place = window.snapshot.live.saves[0].place
            _edit, made = writer.make_held(window.held, place, lambda root: Edit(
                "rename the save", (api.Replace(("CommonStateData", "SaveName"),
                                                api.dumps("Renamed")),)))
            window.held.hold(made)
            window.on_held()
            _held_unlock(window, live)
            assert len(window.held) == 2
            (live / "accountdata.hg").unlink()      # the unlock cannot be written now
            window._close()
            assert _alive(window), "closed although an unlock still waits (it was lost)"
            assert len(window.held) == 1 and window.held.unlocks()        # it still waits
            assert "still waits" in window.status_text.get()
        finally:
            close(window)


def _lose_done_lines(monkeypatch):
    """Savecraft's 'done' line of a change never comes (the core finished it)."""
    real = writer._append

    def crash_before_done(entry):
        if "op_id" not in entry:
            real(entry)
    monkeypatch.setattr(writer, "_append", crash_before_done)
    return lambda: monkeypatch.setattr(writer, "_append", real)


def _unlock(live, vault):
    prepared = writer.prepare_unlock(live, {"UnlockedSeasonRewards": ["^CASING"]},
                                     "unlock 1 reward", vault_root=vault, live_dirs=[live])
    return writer.write_held_unlock(prepared, live, "unlock 1 reward", ["Metal Plating"], vault)


def test_an_unlock_finished_after_it_stopped_is_listed_to_undo(world, monkeypatch):
    live, _data, vault = world
    restore = _lose_done_lines(monkeypatch)
    with testing.game_closed():
        result = _unlock(live, vault)
    assert result.status == "done"
    restore()
    (listed,) = writer.changes(vault)
    assert listed["op_id"] == result.op_id and listed["unlock"] == [["UnlockedSeasonRewards",
                                                                     "^CASING"]]
    assert "finished after it stopped" in listed["what"] and listed["undoable"]
    with testing.game_closed():
        session, plan = writer.prepare_unlock_undo(listed, vault_root=vault, live_dirs=[live])
        assert writer.undo_unlock(session, plan, listed).status == "done"
    assert "^CASING" not in unlocked(live, "UnlockedSeasonRewards")


def test_an_unlock_undo_finished_after_it_stopped_is_listed_and_the_unlock_is_undone(
        world, monkeypatch):
    live, _data, vault = world
    with testing.game_closed():
        result = _unlock(live, vault)
        (listed,) = writer.changes(vault)
        session, plan = writer.prepare_unlock_undo(listed, vault_root=vault, live_dirs=[live])
        restore = _lose_done_lines(monkeypatch)
        undo = writer.undo_unlock(session, plan, listed)
    assert undo.status == "done"
    restore()
    now = {c["op_id"]: c for c in writer.changes(vault)}
    assert set(now) == {result.op_id, undo.op_id}
    assert now[undo.op_id]["undoes"] == result.op_id
    assert now[result.op_id]["undone"] and not now[result.op_id]["undoable"]


def test_an_unlock_another_unlock_finished_is_not_taken_for_it(world, monkeypatch):
    """Only the core's record of this unlock settles it: one of other ids does not."""
    live, _data, vault = world
    with testing.game_closed():
        other = writer.prepare_unlock(live, {"UnlockedSeasonRewards": ["^OTHER"]}, "unlock",
                                      vault_root=vault, live_dirs=[live])
        restore = _lose_done_lines(monkeypatch)
        assert other.session.write_account(other.plan).status == "done"    # not listed
        writer._append({"pending": "t1", "at": 0, "what": "unlock 1 reward",
                        "folder": str(live), "platform": "steam", "slot": writer.ACCOUNT_SLOT,
                        "save": "", "unlock": [["UnlockedSeasonRewards", "^CASING"]],
                        "names": ["Metal Plating"], "vault": str(vault)})
    restore()
    assert writer.changes(vault) == []


def test_an_unlock_is_listed_as_what_was_written_when_the_account_has_some_already(
        world, tmp_path, quiet):
    """An unlock of two rewards, one of them on the account since it was held, is
    listed as the one it wrote."""
    from nms_savecraft.gui import actions
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            window.held.hold_unlock("unlock 2 rewards", live,
                                    [("UnlockedSeasonRewards", "^CASING"),
                                     ("UnlockedSeasonRewards", "^OTHER")],
                                    ["Metal Plating", "Other Thing"])
            window.on_held()
            testing.write_account(live, {"UserSettingsData": {
                "UnlockedSeasonRewards": ["^OTHER"], "UnlockedTitles": ["^T_ONE"],
                "UnlockedSpecials": [], "UnlockedTwitchRewards": []}})
            result = actions.apply_all(window)
            assert result is not None and result.status == "done", (result, quiet)
            assert unlocked(live, "UnlockedSeasonRewards") == ["^OTHER", "^CASING"]
            (entry,) = [c for c in writer.changes(vault) if c.get("unlock")]
            assert entry["unlock"] == [["UnlockedSeasonRewards", "^CASING"]]
            assert entry["names"] == ["Metal Plating"]
            assert entry["what"] == "unlock 1 reward for the account (Metal Plating)"
        finally:
            close(window)


def test_a_held_unlock_keeps_the_names_of_the_ids_it_keeps():
    from nms_savecraft.held import Held
    store = Held()
    store.hold_unlock("unlock 1", "F", [("L", "^A")], ["Alpha"])
    made = store.hold_unlock("unlock 2", "F", [("L", "^A"), ("L", "^B")], ["Alpha", "Beta"])
    assert made.unlock[1] == (("L", "^B"),) and made.unlock[2] == ("Beta",)


def test_a_wheel_or_touchpad_move_scrolls_the_same_either_way():
    """-(delta // 120) dropped a touchpad's small move one way and made it a
    whole notch the other."""
    from nms_savecraft.gui.app import wheel_steps
    assert [wheel_steps(d) for d in (120, -120, 240, -240, 30, -30, 0)] == [-1, 1, -2, 2, -1, 1, 0]
