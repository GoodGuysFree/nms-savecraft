"""Traits... on a squadron pilot: on a pilot's menu wherever the Assets page's actions
are; a window shows the six lines as the game shows them and holds the TraitsSeed and class
chosen. Made-up saves in temp folders; the window itself is answered here."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import pilots
from nms_savecraft.gui import itemactions, pilottraits

from .test_copies import empty_pilot, pilot, save, ship, tool, empty_tool
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    root = save("Squadron", [tool("Spark", 7), empty_tool()], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["SquadronPilots"] = [pilot(0x10), empty_pilot(), empty_pilot(), empty_pilot()]
    psd["SquadronUnlockedPilotSlots"] = [True, False, False, False]
    testing.write_steam_save(live, 1, root, name="Squadron", saved_at=1_790_000_000)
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


def _pilot_copy(win):
    return next(c for c in win.snapshot.index.copies if c.asset.kind == "pilot")


def test_traits_is_on_a_pilot_s_menu_and_holds_what_the_window_chose(window, monkeypatch):
    copy = _pilot_copy(window)
    entry = next(a for g in itemactions.of_asset(window, copy, here="assets") for a in g
                 if a.text == "Traits...")
    assert entry.on(False)
    shown = []
    monkeypatch.setattr(pilottraits, "dialog",
                        lambda app, p, name, data: shown.append((p.seed, p.rank)) or (0x1, 3))
    with testing.game_closed():
        entry.command()
    assert shown == [(0x12, 2)]                 # the pilot as the save keeps it
    assert len(window.held) == 1
    assert window.held.changes[0].what.endswith("new traits, class S")


def test_cancel_holds_nothing(window, monkeypatch):
    monkeypatch.setattr(pilottraits, "dialog", lambda *a: None)
    with testing.game_closed():
        pilottraits.set_pilot_traits(window, _pilot_copy(window))
    assert not window.held


def test_the_lines_are_the_game_s_words():
    words = pilottraits.lines(pilots.traits(0, 0x1), None)
    assert words[:2] == ["Atmospheric Flight Ability: Average", "Intelligence: Below Average"]
    assert words[2].endswith(": Poor") and words[3].endswith(": Poor")
    assert words[4] == "Confirmed Kills: 3"


def test_the_window_rerolls_and_changes(window):
    import tkinter as tk
    from tkinter import ttk
    p = pilots.Pilot(0, True, 0x12, 2)
    pressed = []

    def drive():
        win = next(w for w in window.winfo_children() if isinstance(w, tk.Toplevel))
        buttons = {}
        stack = [win]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if isinstance(w, ttk.Button):
                buttons[w.cget("text")] = w
        pressed.append(sorted(buttons))
        buttons["Reroll"].invoke()
        buttons["Change"].invoke()
    window.after(300, drive)
    got = pilottraits.dialog(window, p, "Vex", None)
    assert pressed == [["Cancel", "Change", "Find", "Reroll"]]
    assert got is not None and got[1] == 2 and got[0] != 0x12
