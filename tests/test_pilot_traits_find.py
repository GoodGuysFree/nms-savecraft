"""Pilot traits: each case proven by a failing test first. Made-up saves."""
from __future__ import annotations

import random
import time

from nms_save_vault.core import testing

from nms_savecraft import pilots, present
from nms_savecraft.gui import pilottraits

from .test_corvettes import K, applied
from .test_pilot_traits_menu import _pilot_copy
from .test_pilot_traits_menu import window  # noqa: F401 - the fixture
from .test_pilots import _squadron


def test_the_window_and_the_change_name_the_pilot_as_the_game_does(window, monkeypatch):  # noqa: F811
    # the game's name comes from what the saves read keep for it (Copy.gen), as on Assets
    monkeypatch.setattr(present, "generated_name",
                        lambda copy, data: "Vex Ultrak" if getattr(copy, "gen", None) else "")
    names = []
    monkeypatch.setattr(pilottraits, "dialog",
                        lambda app, p, name, data: names.append(name) or (0x1, 3))
    with testing.game_closed():
        pilottraits.set_pilot_traits(window, _pilot_copy(window))
    assert names == ["Vex Ultrak"]
    assert window.held.changes[0].what == "give 'Vex Ultrak' new traits, class S"


def _drive(window, act):
    import tkinter as tk
    from tkinter import ttk

    def run():
        win = next(w for w in window.winfo_children() if isinstance(w, tk.Toplevel))
        found, stack = {}, [win]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if isinstance(w, (ttk.Button, ttk.Combobox)):
                found.setdefault(w.winfo_class(), []).append(w)
        act(win, found)
    window.after(300, run)


def test_cancel_during_find_leaves_no_error_and_the_picks_wait(window):  # noqa: F811
    errors, seen = [], []
    window.report_callback_exception = lambda *a: errors.append(a)

    def act(win, found):
        buttons = {b.cget("text"): b for b in found["TButton"]}
        buttons["Find"].invoke()
        seen.append(all(b.instate(["disabled"]) for b in found["TCombobox"]))
        buttons["Cancel"].invoke()
    _drive(window, act)
    assert pilottraits.dialog(window, pilots.Pilot(0, True, 0x12, 0), "Vex", None) is None
    end = time.time() + 0.5
    while time.time() < end:
        window.update()
    assert seen == [True] and errors == []


def test_best_grades_stop_at_the_best_a_class_can_give_or_in_time():
    assert pilots.BEST_SCORE == (13, 10, 7, 4)
    start = time.time()
    assert pilots.search(pilots.Wanted(), 0, seconds=0.5, rng=random.Random(1)) is not None
    assert time.time() - start < 2.0


def test_all_five_picked_are_found_given_the_time():
    w = pilots.Wanted(skills=frozenset({1, 3}), quality=3, quirk=5, note=7, best_grades=False)
    seed = pilots.search(w, 2, seconds=60, rng=random.Random(11))
    assert seed is not None and pilots.fits(pilots.traits(2, seed), w)


def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def test_a_class_alone_keeps_a_seed_of_0():
    root = _squadron()
    _psd(root)[K("SquadronPilots")][2][K("NPCResource")][K("Seed")] = [False, "0x0"]
    p = next(x for x in pilots.pilots_of(root) if x.bay == 2)
    assert p.seed == 0
    after = applied(root, pilots.set_traits(root, 2, 0, 3))
    pilot = _psd(after)[K("SquadronPilots")][2]
    assert pilot[K("TraitsSeed")] == "0x0" and pilot[K("PilotRank")] == 3


def test_a_pilot_in_a_locked_bay_is_asked_about():
    root = _squadron()
    _psd(root)[K("SquadronUnlockedPilotSlots")][0] = False
    edit = pilots.set_traits(root, 0, 0x1, 1)
    assert "locked" in edit.ask


def test_a_pilot_with_no_ship_file_is_still_a_pilot():
    root = _squadron()
    _psd(root)[K("SquadronPilots")][0][K("ShipResource")][K("Filename")] = ""
    assert 0 in [p.bay for p in pilots.pilots_of(root)]


def test_a_second_traits_change_before_apply_finds_the_pilot(window, monkeypatch):  # noqa: F811
    """The core's key of a pilot holds its TraitsSeed: after a first change is held, the
    pilot is still found, in its own bay, by its NPC and its ship."""
    from nms_savecraft.gui import actions
    picks = iter([(0x1, 3), (0x2, 1)])
    said = []
    monkeypatch.setattr(pilottraits, "dialog", lambda app, p, name, data: next(picks))
    monkeypatch.setattr(pilottraits.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    from .test_gui import pump
    copy = _pilot_copy(window)                  # as the menu had it, before the first change
    with testing.game_closed():
        pilottraits.set_pilot_traits(window, copy)
        assert pump(window, lambda: not getattr(window, "stale", False))
        pilottraits.set_pilot_traits(window, copy)
    assert said == [] and len(window.held.changes) == 2


def test_change_is_greyed_until_the_seed_or_class_differs(window):  # noqa: F811
    """GGF 2026-12-29: greyed when it cannot do anything."""
    seen = {}

    def act(win, found):
        buttons = {b.cget("text"): b for b in found["TButton"]}
        seen["start"] = buttons["Change"].instate(["disabled"])
        buttons["Reroll"].invoke()
        seen["rerolled"] = buttons["Change"].instate(["disabled"])
        buttons["Cancel"].invoke()
    _drive(window, act)
    assert pilottraits.dialog(window, pilots.Pilot(0, True, 0x12, 0), "Vex", None) is None
    assert seen == {"start": True, "rerolled": False}
