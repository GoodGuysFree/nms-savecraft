"""Currencies on the Saves page: a save that keeps an expedition part shows its Units, Nanites
and Quicksilver beside the main game's, and the ones changed in either are one held change
(one Undo puts all back). Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits
from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def _psd(units, nanites, qs):
    return {"Units": units, "Nanites": nanites, "Specials": qs, "PrimaryShip": 0,
            "ShipOwnership": [], "ShipUsesLegacyColours": [],
            "UniverseAddress": {"RealityIndex": 0}}


def _save(name, expedition=True):
    root = {"CommonStateData": {"SaveName": name}, "ActiveContext": "Main",
            "BaseContext": {"PlayerStateData": _psd(10, 20, 30)}}
    if expedition:
        root["ExpeditionContext"] = {"PlayerStateData": _psd(1, 2, 3)}
    return root


def _read(tmp_path, root):
    """``root`` as the core reads it back from a save file (its keys as the game spells them)."""
    folder = tmp_path / "st_76561198000000002"
    testing.write_steam_save(folder, 1, root, name="x")
    slot = next(iter(api.scan_save_dir(folder).slots.values()))
    return api.read_member(slot.present_members[0]).root


def test_both_parts_change_as_one_edit(tmp_path):
    root = _read(tmp_path / "a", _save("Trip"))
    assert edits.has_expedition(root)
    assert not edits.has_expedition(_read(tmp_path / "b", _save("Home", False)))
    edit = edits.set_currencies_of(root, {"base": {"Units": 500},
                                          "expedition": {"Nanites": 70}})
    assert edit.what == "main game: set Units to 500; expedition: set Nanites to 70"
    assert len(edit.changes) == 2
    only_main = edits.set_currencies_of(root, {"base": {"Units": 5}, "expedition": {}})
    assert only_main.what == "set Units to 5"
    with pytest.raises(edits.EditError):
        edits.set_currencies_of(root, {"base": {}})


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save("Trip"), name="Trip", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _save("Home", False), name="Home", saved_at=1_790_000_002)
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


def _window_parts(win):
    top = next(w for w in win.winfo_children() if isinstance(w, tk.Toplevel))
    found, todo = [], [top]
    while todo:
        w = todo.pop()
        todo += w.winfo_children()
        found.append(w)
    entries = {(int(e.grid_info()["row"]), int(e.grid_info()["column"])): e
               for e in found if isinstance(e, ttk.Entry)}
    labels = [w.cget("text") for w in found if isinstance(w, ttk.Label)]
    buttons = {w.cget("text"): w for w in found if isinstance(w, ttk.Button)}
    return top, entries, labels, buttons


def test_a_save_with_an_expedition_shows_and_changes_its_currencies_too(window):
    with testing.game_closed():
        actions.set_currencies(window, _place(window, 1))
        _top, entries, labels, buttons = _window_parts(window)
        assert "Main game" in labels and "Expedition" in labels
        # rows 1-3 under the headings: Units, Nanites, Quicksilver; column 1 main, 2 expedition
        assert [entries[(r, 1)].get() for r in (1, 2, 3)] == ["10", "20", "30"]
        assert [entries[(r, 2)].get() for r in (1, 2, 3)] == ["1", "2", "3"]
        entries[(1, 2)].delete(0, "end")
        entries[(1, 2)].insert(0, "4,000")
        entries[(2, 1)].delete(0, "end")
        entries[(2, 1)].insert(0, "99")
        buttons["Change"].invoke()
    assert len(window.held.changes) == 1
    root = window.held.shared_root(_place(window, 1))
    assert edits.currencies(root, "base") == {"Units": 10, "Nanites": 99, "Quicksilver": 30}
    assert edits.currencies(root, "expedition") == {"Units": 4000, "Nanites": 2,
                                                    "Quicksilver": 3}


def test_a_save_without_an_expedition_shows_one_column(window):
    with testing.game_closed():
        actions.set_currencies(window, _place(window, 2))
        top, entries, labels, _buttons = _window_parts(window)
        assert "Expedition" not in labels and {c for _r, c in entries} == {1}
        top.destroy()


def test_the_saves_page_marks_a_save_that_keeps_an_expedition_part(window):
    from nms_savecraft.gui import pages_other
    page = window.show("saves")
    names = {page.rows[i].place.slot: page.tree.set(i, "name") for i in page.tree.get_children()}
    assert names == {1: "Trip" + pages_other.EXPEDITION_MARK, 2: "Home"}
    trip = next(i for i in page.rows if page.rows[i].place.slot == 1)
    home = next(i for i in page.rows if page.rows[i].place.slot == 2)
    assert page.name_tip(trip) == pages_other.EXPEDITION_PART and page.name_tip(home) == ""
