"""The Traits window has the companion's size: its own row, the game's
words under it (Scale m, Scale x 40 kg, and what the game makes for the species),
following what is typed; a size past 0.1 to 8 is refused there. The window is never on the
screen."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft import edits
from nms_savecraft.gui import actions

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_gui_edge_cases import _hidden_toplevels


def _widgets(win, kind):
    found, out = [win], []
    while found:
        w = found.pop()
        found.extend(w.winfo_children())
        if isinstance(w, kind):
            out.append(w)
    return out


def _run(app, monkeypatch, typed: str, said: list):
    made = _hidden_toplevels(monkeypatch)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    notes = []

    def act():
        win = made[-1]
        entries = sorted(_widgets(win, ttk.Entry), key=lambda e: e.winfo_y())
        size = entries[-1]                                  # the last row: Size
        size.delete(0, "end")
        size.insert(0, typed)
        win.update()
        notes.extend(w.cget("text") for w in _widgets(win, ttk.Label) if " kg" in str(w.cget("text")))
        (change,) = [b for b in _widgets(win, ttk.Button) if b.cget("text") == "Change"]
        change.invoke()
        if win.winfo_exists():
            win.destroy()
    app.after(50, act)
    now = {"Helpfulness": 0.25, "Aggression": -0.5, "Independence": 1.0, edits.SIZE: 1.0}
    return actions.traits_dialog(app, now, normal=(0.5, 1.5)), notes


def test_the_size_row_is_set_and_its_words_follow_what_is_typed(app, monkeypatch):
    said = []
    wanted, notes = _run(app, monkeypatch, "2", said)
    assert wanted == {edits.SIZE: 2.0} and not said
    assert notes == ["2.0 m, 80.0 kg; the game makes 0.5 to 1.5 for this species"]


def test_a_size_past_the_game_s_widest_limits_is_refused_in_the_window(app, monkeypatch):
    said = []
    wanted, _notes = _run(app, monkeypatch, "9", said)
    assert wanted is None and said == ["Size goes from 0.1 to 8."]
