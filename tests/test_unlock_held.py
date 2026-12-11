"""Unlocking a reward for the account is a pending change like any other: held with a dot on its row, written by Apply All
Changes, taken back by Undo or Discard while it waits, and undone from the past changes once
written (the core takes out what it added). Made-up saves, account files and game data only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import rewards, writer
from nms_savecraft.edits import Edit
from nms_savecraft.gui import actions, dots

from .test_gui import close, pump
from .test_unlock_rewards import _row, _window, unlocked, world  # noqa: F401 - the fixture


@pytest.fixture
def quiet(monkeypatch):
    """No real dialog: every question answered yes, every note kept."""
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    return told


def _held_unlock(window, live, name="Metal Plating"):
    page = window.show("rewards")
    page.tree.selection_set([_row(page, name)])
    made = page._unlock()
    return page, made


def _settled(window):
    assert pump(window, lambda: not window._loading and not window.stale)


def test_an_unlock_waits_as_a_pending_change_and_writes_nothing(world, tmp_path, quiet):
    live, data, vault = world
    before = (live / "accountdata.hg").read_bytes()
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page, made = _held_unlock(window, live)
            assert made is not None and len(window.held) == 1
            assert window.held.changes[-1].unlock is not None
            assert (live / "accountdata.hg").read_bytes() == before         # nothing written
            row = _row(page, "Metal Plating")
            assert page.tree.set(row, "status") == rewards.PENDING
            assert page.tree.item(row, "image")                             # its dot
            assert "Apply All Changes (1)" in window.apply_top.cget("text")
            changes = window.show("changes")
            (only,) = changes.held_tree.get_children()
            assert "unlock 1 reward" in changes.held_tree.set(only, "what")
        finally:
            close(window)


def test_apply_all_writes_the_unlock_and_lists_it_with_its_undo(world, tmp_path, quiet):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            _held_unlock(window, live)
            result = actions.apply_all(window)
            assert result is not None and result.status == "done", (result, quiet)
            assert unlocked(live, "UnlockedSeasonRewards") == ["^CASING"]
            assert not window.held
            (entry,) = [c for c in writer.changes(vault) if c.get("unlock")]
            assert entry["unlock"] == [["UnlockedSeasonRewards", "^CASING"]]
            assert entry["undoable"] and entry["what"].startswith("unlock 1 reward")
            _settled(window)
            page = window.show("rewards")
            page.read()
            assert page.tree.set(_row(page, "Metal Plating"), "status") == rewards.CLAIMABLE
        finally:
            close(window)


@pytest.mark.parametrize("how", ["undo", "discard"])
def test_a_pending_unlock_taken_back_writes_nothing(world, tmp_path, quiet, how):
    live, data, vault = world
    before = (live / "accountdata.hg").read_bytes()
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page, _made = _held_unlock(window, live)
            if how == "undo":
                assert actions.undo_held(window) is not None
            else:
                assert actions.discard_held(window) == 1
            assert not window.held and (live / "accountdata.hg").read_bytes() == before
            _settled(window)
            page = window.show("rewards")
            assert page.tree.set(_row(page, "Metal Plating"), "status") == rewards.LOCKED
            assert not page.tree.item(_row(page, "Metal Plating"), "image")
        finally:
            close(window)


def test_an_applied_unlock_is_undone_from_the_past_changes(world, tmp_path, quiet):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            _held_unlock(window, live)
            assert actions.apply_all(window).status == "done"
            _settled(window)
            (entry,) = [c for c in writer.changes(vault) if c.get("unlock")]
            result = actions.undo_change(window, entry)
            assert result is not None and result.status == "done", (result, quiet)
            assert unlocked(live, "UnlockedSeasonRewards") == []
            listed = writer.changes(vault)
            assert any(c.get("undoes") == entry["op_id"] for c in listed)
            assert next(c for c in listed if c["op_id"] == entry["op_id"])["undone"]
        finally:
            close(window)


def test_a_save_change_and_an_unlock_are_applied_together(world, tmp_path, quiet):
    live, data, vault = world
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
            assert actions.apply_all(window).status == "done"
            assert not window.held
            assert unlocked(live, "UnlockedSeasonRewards") == ["^CASING"]
            newest = api.scan_save_dir(live).slots[1].newest
            assert newest.save_name == "Renamed"
        finally:
            close(window)


def test_a_reward_pending_already_is_not_held_twice(world, tmp_path, quiet):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            _held_unlock(window, live)
            _page, again = _held_unlock(window, live)
            assert again is None and len(window.held) == 1
        finally:
            close(window)


def test_the_newest_pending_unlock_has_the_red_dot(world, tmp_path, quiet):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page, _made = _held_unlock(window, live)
            row = _row(page, "Metal Plating")
            assert str(page.tree.item(row, "image")[0]) == str(dots.image(window, dots.NEW))
        finally:
            close(window)


def test_after_unlock_the_row_stays_chosen_and_is_scrolled_into_view(world, tmp_path, quiet,
                                                                     monkeypatch):
    """The page shows the unlocked item with its dot, scrolled into view even when the current
    sorting would move it out of sight. The list is filled again (its dot), sorted by Status so the row moves:
    it is still the one chosen, and the list scrolls to it."""
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.sorter.by("status")
            seen = []
            real_see = page.tree.see
            monkeypatch.setattr(page.tree, "see", lambda iid: (seen.append(iid), real_see(iid)))
            page, made = _held_unlock(window, live)
            assert made is not None
            row = _row(page, "Metal Plating")
            assert page.tree.selection() == (row,)
            assert page.tree.item(row, "image")                             # its dot
            assert seen and seen[-1] == row
        finally:
            close(window)
