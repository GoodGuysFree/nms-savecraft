"""Duplicate a save as a new playthrough (user need 11; the core's LiveSession.plan_duplicate): from
the Saves page, into an empty slot of its folder, written at once after a question (it makes a save,
it changes none), kept in the vault first. Made-up saves and game data only."""
from __future__ import annotations

import struct

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save

ID = 0x1A2B3C4D5E6F7788


def with_id(name):
    root = save(name)
    root["CommonStateData"]["SaveUniversalId"] = f"0x{ID:X}"
    root["BaseContext"]["PlayerStateData"]["MultiplayerLobbyID"] = "0x99AA"
    return root


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, with_id("First"), name="First", playthrough=ID)
    testing.write_steam_save(live, 2, with_id("Other"), name="Other", playthrough=ID + 1)
    api.create_vault(tmp_path / "vault")
    return live, build_root(tmp_path / "nmsdata"), tmp_path / "vault"


def ids(live, slot):
    root = api.read_member(api.scan_save_dir(live).slots[slot].newest).root
    return (api.get(root, "CommonStateData", "SaveUniversalId"),
            api.get(root, "BaseContext", "PlayerStateData", "MultiplayerLobbyID"))


def test_the_empty_slots_are_the_ones_with_no_save(world):
    live, _data, _vault = world
    assert writer.empty_slots(live) == list(range(3, 16))


def test_the_writer_puts_a_new_playthrough_in_an_empty_slot(world):
    live, _data, vault = world
    before = (live / "save.hg").read_bytes()
    with testing.game_closed():
        ready = writer.prepare_duplicate(Place(live, "steam", 1, "A"), 4, vault_root=vault,
                                         live_dirs=[live])
        assert not ready.plan.blocked, writer.notices(ready.plan)
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    new, lobby = ids(live, 4)
    assert new != f"0x{ID:X}" and int(new, 16) and lobby == 0
    assert (live / "save.hg").read_bytes() == before
    (change,) = writer.changes()
    assert (change["slot"], change["save"]) == (4, "First")
    assert change["what"] == "duplicate save 'First' into slot 4 as a new playthrough"
    assert 4 not in writer.empty_slots(live)


def test_a_duplicate_that_stopped_part_way_is_still_listed(world, monkeypatch):
    """The core names the version a duplicate makes, so one finished after Savecraft stopped
    is matched to the vault's record and listed."""
    live, _data, vault = world
    with testing.game_closed():
        ready = writer.prepare_duplicate(Place(live, "steam", 1, "A"), 4, vault_root=vault,
                                         live_dirs=[live])
        assert ready.plan.made
        monkeypatch.setattr(writer, "remember", lambda *a, **k: None)   # as if it crashed after
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    (change,) = writer.changes(vault)
    assert change["slot"] == 4
    assert change["what"] == ("duplicate save 'First' into slot 4 as a new playthrough"
                              " (finished after it stopped)")


def test_the_writer_refuses_the_save_s_own_slot_and_one_that_holds_a_save(world):
    live, _data, vault = world
    with testing.game_closed():
        with pytest.raises(EditError, match="another slot"):
            writer.prepare_duplicate(Place(live, "steam", 1, "A"), 1, vault_root=vault,
                                     live_dirs=[live])
        with pytest.raises(api.EditRefused, match="empty"):
            writer.prepare_duplicate(Place(live, "steam", 1, "A"), 2, vault_root=vault,
                                     live_dirs=[live])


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


def test_the_saves_page_duplicates_after_one_question(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live, data, vault = world
    asked, offered = [], []
    monkeypatch.setattr(actions, "choose", lambda p, a, q, names, **_k: offered.append(names) or 1)
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append((a[1], k)) or True)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("saves")
            page.tree.selection_set([_row(page, "First")])
            result = page._duplicate()
            assert result is not None and result.status == "done", result
            assert offered == [[f"Slot {n}" for n in range(3, 16)]]
            (text, options), = asked
            assert "slot 4" in text and "new playthrough" in text
            # all a copy shares with its original
            for said in ("Frigate expeditions", "settlement", "servers", "bases", "upload",
                         "nothing you do in one shows in the other",
                         "discoveries", "rewards", "cannot undo"):
                assert said.lower() in text.lower()
            assert options.get("default") == "cancel"
            assert int(ids(live, 4)[0], 16) != ID
            assert not window.held                          # not a held change
        finally:
            close(window)


def test_cancel_writes_nothing(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live, data, vault = world
    monkeypatch.setattr(actions, "choose", lambda *a, **_k: 0)
    monkeypatch.setattr(actions.messagebox, "askokcancel", lambda *a, **k: False)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("saves")
            page.tree.selection_set([_row(page, "First")])
            assert page._duplicate() is None
            assert writer.empty_slots(live) == list(range(3, 16))
        finally:
            close(window)


def test_a_save_with_changes_waiting_or_with_the_game_running_is_not_duplicated(
        world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live, data, vault = world
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **_k: pytest.fail("no slot is offered"))
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
    try:
        page = window.show("saves")
        page.tree.selection_set([_row(page, "First")])
        monkeypatch.setattr(api, "game_running", lambda: True)
        assert page._duplicate() is None and "running" in told[-1]
        monkeypatch.setattr(type(window.held), "root", lambda self, place: {})
        assert page._duplicate() is None and "changes waiting" in told[-1]
    finally:
        close(window)


def test_the_meta_of_both_files_carries_the_new_id(world):
    live, _data, vault = world
    with testing.game_closed():
        ready = writer.prepare_duplicate(Place(live, "steam", 1, "A"), 5, vault_root=vault,
                                         live_dirs=[live])
        writer.write(ready, ready.plan.confirmations)
    slot = api.scan_save_dir(live).slots[5]
    new = int(ids(live, 5)[0], 16)
    for member in (slot.a, slot.b):
        assert member is not None and member.info is not None
        assert member.info.slot_identifier == new
    assert struct.calcsize("<Q") == 8
