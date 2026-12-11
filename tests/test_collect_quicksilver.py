"""Collect all Quicksilver, a button on the currencies dialog: the Quicksilver
of every other save of the platform goes into this one, as one change (one Undo puts every save
back). Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits
from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root

MOST = edits.CURRENCIES["Quicksilver"][1]


def test_collect_takes_what_fits_from_each_in_turn():
    assert edits.collect(100, [("a", 50), ("b", 0), ("c", 30)]) == (180, [("a", 50), ("c", 30)])
    total, taken = edits.collect(MOST - 10, [("a", 4), ("b", 20), ("c", 5)])
    assert total == MOST and taken == [("a", 4), ("b", 6)]      # the rest stays where it is
    assert edits.collect(MOST, [("a", 5)]) == (MOST, [])


def _save(name, qs):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 10, "Nanites": 20, "Specials": qs, "PrimaryShip": 0, "ShipOwnership": [],
        "ShipUsesLegacyColours": []}}}


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    for slot, (name, qs) in enumerate((("Main", 100), ("Giver", 3200), ("Empty", 0),
                                       ("Other", 385)), 1):
        testing.write_steam_save(live, slot, _save(name, qs), name=name,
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


def _place(win, slot):
    return next(s.place for s in win.snapshot.live.saves if s.place.slot == slot)


def _buttons(win):
    top = next(w for w in win.winfo_children() if isinstance(w, tk.Toplevel))
    found, todo = {}, [top]
    while todo:
        w = todo.pop()
        todo += w.winfo_children()
        if isinstance(w, ttk.Button):
            found[w.cget("text")] = w
    return top, found


def test_the_button_collects_every_other_save_s_quicksilver_as_one_change(window, monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        actions.set_currencies(window, _place(window, 1))
        _top, buttons = _buttons(window)
        buttons["Collect all Quicksilver"].invoke()
    assert asked and "3,585 Quicksilver" in asked[0] and "Giver" in asked[0]
    assert "Other" in asked[0] and "Empty" not in asked[0]
    assert len(window.held.changes) == 1
    change = window.held.changes[0]
    assert change.what == "collect 3,585 Quicksilver from 2 other saves into Main"
    assert sorted(p.slot for p, _edits in change.parts) == [1, 2, 4]
    roots = {slot: window.held.shared_root(_place(window, slot)) for slot in (1, 2, 4)}
    assert [edits.currencies(roots[s], "base")["Quicksilver"] for s in (1, 2, 4)] == [3685, 0, 0]


def test_no_quicksilver_elsewhere_says_so(window, monkeypatch):
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda _t, text, **k: said.append(text))
    with testing.game_closed():
        actions.collect_quicksilver(window, _place(window, 3), others=[_place(window, 3)])
    assert said and "no other save" in said[0].lower() and not window.held


def test_applied_every_save_holds_its_new_amount(window, monkeypatch, tmp_path):
    from nms_savecraft import writer
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        actions.collect_quicksilver(window, _place(window, 1))
        prepared = writer.prepare_apply(window.held, vault_root=tmp_path / "vault",
                                        live_dirs=[_place(window, 1).folder])
        result = writer.write(prepared, confirmed=sorted(prepared.plan.confirmations))
    assert result.status == "done"
    after = {}
    for slot in (1, 2, 3, 4):
        member = writer.current_member(_place(window, slot))
        after[slot] = edits.currencies(api.read_member(member).root, "base")["Quicksilver"]
    assert after == {1: 3685, 2: 0, 3: 0, 4: 0}
