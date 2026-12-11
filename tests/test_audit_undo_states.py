"""Two cases in Savecraft's past changes that could lead to a wrong undo:

1. After the newest change to a save was undone elsewhere (NMS Save Vault), the Changes page
offered Undo on the one before it, and the Undo refused it ("Only the newest change...").
2. A move over two saves, one of them since replaced, was all "gone", so an older change on
the save that still holds the move was offered for an undo out of order. Made-up data."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import writer

A = {"folder": r"C:\x\st_1", "platform": "steam", "slot": 1}
B = {"folder": r"C:\x\st_1", "platform": "steam", "slot": 2}


def _key(s):
    return (os.path.normcase(s["folder"]), s["platform"], s["slot"])


def _change(op, slot, *, also=(), undoable=False):
    return dict(slot, op_id=op, what=op, undoes="", undone=False, undoable=undoable,
                also=[dict(s) for s in also])


# --- a move over two saves, one since replaced -----------------------------------------------

def test_a_move_still_in_one_of_its_saves_is_not_gone_and_covers_that_save():
    move = _change("m", A, also=[B], undoable=True)
    older = _change("e0", A)
    states = writer.States({"m": "replaced", "e0": "same"},
                           per_slot={"m": {_key(A): "same", _key(B): "replaced"}})
    m, e0 = writer.marked([move, older], states)
    assert not m.get("gone")                       # its half in save A is still there
    assert not e0["undoable"]                      # never undone from under the move


def test_a_move_gone_from_both_its_saves_is_gone():
    move = _change("m", A, also=[B], undoable=True)
    older = _change("e0", A)
    states = writer.States({"m": "replaced", "e0": "same"},
                           per_slot={"m": {_key(A): "put_back", _key(B): "replaced"}})
    m, e0 = writer.marked([move, older], states)
    assert m.get("gone") and e0["undoable"]


def test_plain_states_without_the_slots_read_as_before():
    move = _change("m", A, also=[B], undoable=True)
    (m,) = writer.marked([move], {"m": "replaced"})
    assert m.get("gone")


def test_read_states_tells_each_slot_of_a_move(monkeypatch, tmp_path):
    folder = tmp_path / "st_1"
    folder.mkdir()
    a, b = dict(A, folder=str(folder)), dict(B, folder=str(folder))
    move = _change("m", a, also=[b])

    def target(slot):
        return SimpleNamespace(platform="steam", account_key=folder.name, slot=slot)
    done = [SimpleNamespace(op_id="m", target=target(1), placed=("p1", None), evicted=("e1", None)),
            SimpleNamespace(op_id="m", target=target(2), placed=("p2", None), evicted=("e2", None))]
    monkeypatch.setattr(writer.api, "open_history",
                        lambda root: SimpleNamespace(changes_by=lambda app: done))
    now = {1: (("p1", None), None), 2: (("other", None), None)}
    monkeypatch.setattr(writer, "_slot_now", lambda f, slot, seen: now[slot])
    monkeypatch.setattr(writer, "_version_facts", lambda root: {})
    states = writer.read_states([move], tmp_path)
    assert states["m"] == "replaced"                                  # as least kept, as before
    assert states.per_slot["m"] == {_key(a): "same", _key(b): "replaced"}


# --- the newest change undone elsewhere -------------------------------------------------------

def test_undo_takes_the_change_as_the_changes_page_shows_it(monkeypatch, tmp_path):
    """op-2 was put back by NMS Save Vault: op-1 is the newest still in the save."""
    vault = tmp_path / "vault"
    vault.mkdir()
    newest = _change("op-2", A, undoable=True)
    before = _change("op-1", A)                     # raw list: not the newest, so not undoable
    for c in (newest, before):
        c["vault"] = str(vault)
    monkeypatch.setattr(writer, "changes", lambda root=None: [dict(newest), dict(before)])
    monkeypatch.setattr(writer, "read_states",
                        lambda listed, root=None, live=None: {"op-2": "put_back", "op-1": "same"})
    planned = []
    session = SimpleNamespace(plan_undo=lambda op: planned.append(op) or "plan")
    monkeypatch.setattr(writer, "open_session", lambda root=None, live=None: session)
    monkeypatch.setattr(writer, "_check_folder", lambda s, place: None)
    with testing.game_closed():
        assert writer.prepare_undo(before, vault_root=vault) == (session, "plan")
    assert planned == ["op-1"]


def test_undo_still_refuses_an_older_change_under_one_in_the_save(monkeypatch, tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    newest = _change("op-2", A, undoable=True)
    before = _change("op-1", A)
    for c in (newest, before):
        c["vault"] = str(vault)
    monkeypatch.setattr(writer, "changes", lambda root=None: [dict(newest), dict(before)])
    monkeypatch.setattr(writer, "read_states",
                        lambda listed, root=None, live=None: {"op-2": "same", "op-1": "same"})
    monkeypatch.setattr(writer, "open_session",
                        lambda root=None, live=None: SimpleNamespace(plan_undo=lambda op: "plan"))
    monkeypatch.setattr(writer, "_check_folder", lambda s, place: None)
    with testing.game_closed(), pytest.raises(writer.EditError, match="Only the newest"):
        writer.prepare_undo(before, vault_root=vault)
    assert Path(vault).is_dir()


def test_an_unlock_undo_takes_the_change_as_the_changes_page_shows_it(monkeypatch, tmp_path):
    """An account's newer unlock was put back by NMS Save Vault: the one before it is the
    newest still in the account, and its Undo is planned, as the Changes page offers it."""
    vault = tmp_path / "vault"
    vault.mkdir()
    account = dict(A, slot=writer.ACCOUNT_SLOT)
    newest = dict(_change("u-2", account, undoable=True), unlock=[["UnlockedTitles", "^T_2"]])
    before = dict(_change("u-1", account), unlock=[["UnlockedTitles", "^T_1"]])
    for c in (newest, before):
        c["vault"] = str(vault)
    monkeypatch.setattr(writer, "changes", lambda root=None: [dict(newest), dict(before)])
    monkeypatch.setattr(writer, "read_states",
                        lambda listed, root=None, live=None: {"u-2": "put_back", "u-1": "same"})
    planned = []
    session = SimpleNamespace(plan_unlock_undo=lambda op: planned.append(op) or "plan")
    monkeypatch.setattr(writer, "open_session", lambda root=None, live=None: session)
    with testing.game_closed():
        assert writer.prepare_unlock_undo(before, vault_root=vault) == (session, "plan")
    assert planned == ["u-1"]
