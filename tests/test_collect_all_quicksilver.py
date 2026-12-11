"""Collect all Quicksilver, each finding proven by a failing test first. Made-up saves in temp
folders; no real dialog opens."""
from __future__ import annotations

from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import writer
from nms_savecraft.gui import actions

from .test_collect_quicksilver import _buttons, _place, _save
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


@pytest.fixture
def two_accounts(tmp_path):
    from nms_savecraft import config
    mine = tmp_path / "st_76561198000000001"
    theirs = tmp_path / "st_76561198000000002"
    for slot, (name, qs) in enumerate((("Main", 100), ("Giver", 3200), ("Other", 385)), 1):
        testing.write_steam_save(mine, slot, _save(name, qs), name=name,
                                 saved_at=1_790_000_000 + slot)
    testing.write_steam_save(theirs, 1, _save("Friend", 999), name="Friend",
                             saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[mine, theirs], cache_dir=tmp_path / "cache", history=False,
                       watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win, mine
        finally:
            close(win)


def _main(win, folder):
    return next(s.place for s in win.snapshot.live.saves
                if s.place.slot == 1 and s.place.folder == folder)


def _asked(monkeypatch, answer=True):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or answer)
    return asked


def test_only_the_saves_of_this_account_give(two_accounts, monkeypatch):
    win, mine = two_accounts
    asked = _asked(monkeypatch)
    with testing.game_closed():
        actions.collect_quicksilver(win, _main(win, mine))
    assert "Friend" not in asked[0] and "3,585 Quicksilver" in asked[0]
    assert {p.folder for p, _e in win.held.changes[0].parts} == {mine}


def test_a_save_that_cannot_be_read_is_left_out_and_said(two_accounts, monkeypatch):
    win, mine = two_accounts
    asked = _asked(monkeypatch)
    real = writer.root_now

    def broken(store, place):
        if place.slot == 3 and place.folder == mine:
            raise api.SaveDecodeError("damaged", "damaged")
        return real(store, place)
    monkeypatch.setattr(writer, "root_now", broken)
    with testing.game_closed():
        actions.collect_quicksilver(win, _main(win, mine))
    assert "3,200 Quicksilver" in asked[0] and "left out" in asked[0]


def test_the_question_and_the_change_name_the_saves_and_the_main_game(
        two_accounts, monkeypatch):
    win, mine = two_accounts
    asked = _asked(monkeypatch)
    with testing.game_closed():
        actions.collect_quicksilver(win, _main(win, mine))
    label = win.snapshot.save_label(_main(win, mine), "Main")
    giver = next(s for s in win.snapshot.live.saves if s.place.folder == mine and s.place.slot == 2)
    assert win.snapshot.save_label(giver.place, "Giver") in asked[0]       # its slot's code
    assert label in asked[0] and "main game" in asked[0]
    what = win.held.changes[0].what
    assert what.startswith("collect 3,585 Quicksilver") and "Main" in what


def test_the_saves_row_of_the_pages_table_is_one_line():
    text = (Path(__file__).resolve().parents[1] / "docs" / "using.md").read_text(encoding="utf-8")
    table = text.split("| Page | What it is for |", 1)[1].split("\n\n", 1)[0]
    assert all(line.startswith("|") for line in table.strip().splitlines())


def test_amounts_typed_are_not_let_go_unasked(two_accounts, monkeypatch):
    win, mine = two_accounts
    asked = _asked(monkeypatch, answer=False)
    with testing.game_closed():
        actions.set_currencies(win, _main(win, mine))
        top, buttons = _buttons(win)
        entry = next(w for w in top.winfo_children()[0].winfo_children()
                     if w.winfo_class() == "TEntry")
        entry.delete(0, "end")
        entry.insert(0, "12345")
        buttons["Collect all Quicksilver"].invoke()
    assert asked and "typed" in asked[0]
    assert top.winfo_exists() and not win.held      # No: the window stays, nothing held
    top.destroy()
