"""The Saves page's right-click menu (the same options as the buttons
above): the buttons' actions, in their order and words,
each greyed exactly when its button is. Made-up saves (tests/test_gui.py); no real dialog opens:
the actions run are recorded instead."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

from nms_savecraft.gui import actions
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it

from .test_greyed_buttons import game
from .test_gui import app, world  # noqa: F401 - the fixtures

ACTIONS = ["Rename save...", "Title...", "Currencies...", "Get unstuck...", "Go to a planet...",
           "Learn from another save...",
           "Copy a settlement or song...", "Raw view...", "Copy title and banner",
           "Paste title and banner", "Copy title and banner to other saves...",
           "Duplicate as a new playthrough...",
           "Fix a mission...", "Unlock a pilot slot",
           "Unlock purple systems"]
BUTTONS = ["rename_btn", "title_btn", "money_btn", "unstuck_btn", "planet_btn", "learn_btn",
           "settlement_btn", "raw_btn", "clip_copy_btn", "clip_paste_btn", "clip_to_btn",
           "duplicate_btn", "mission_btn", "pilot_btn", "purple_btn"]


def right_click(app, page, monkeypatch, iid):
    """Right-click row ``iid``: the menu shown (None for none), as the user sees it."""
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: shown.append(m))
    monkeypatch.setattr(page.tree, "identify_row", lambda y: iid)
    page._on_right(SimpleNamespace(x=5, y=5, x_root=0, y_root=0))
    app.update()
    return shown[-1] if shown else None


def entries(menu) -> list[tuple[str, str]]:
    """The menu's entries made from the buttons: not Copy location, the menu's own
    (tests/test_copy_location.py)."""
    # a greyed entry's reason after its words (": the clipboard is empty") left out
    return [(str(menu.entrycget(i, "label")).split(": ")[0], entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"
            and not str(menu.entrycget(i, "label")).startswith("Copy location")]


def index_of(menu, label: str) -> int:
    return next(i for i in range(menu.index("end") + 1)
                if menu.type(i) == "command" and str(menu.entrycget(i, "label")) == label)


def buttons(page) -> list[tuple[str, str]]:
    return [(str(getattr(page, b).cget("text")),
             "disabled" if getattr(page, b).instate(["disabled"]) else "normal") for b in BUTTONS]


def test_the_menu_offers_the_buttons_actions_in_their_order_and_words(app, monkeypatch):
    game(app, False)
    page = app.show("saves")
    first = list(page.rows)[0]
    page.tree.selection_set([])
    app.update()
    menu = right_click(app, page, monkeypatch, first)
    assert menu is not None
    assert page.tree.selection() == (first,)            # the row right-clicked is selected
    assert [label for label, _ in entries(menu)] == ACTIONS
    assert entries(menu) == buttons(page)
    assert "Paste title and banner: the clipboard is empty" in [
        str(menu.entrycget(i, "label")) for i in range(menu.index("end") + 1)
        if menu.type(i) == "command"]
    # all but Paste, with nothing on the clipboard
    assert all(state == ("disabled" if label == "Paste title and banner" else "normal")
               for label, state in entries(menu))
    assert "Clear sort" not in [label for label, _ in entries(menu)]   # not an action on a save


def test_the_entries_are_greyed_as_the_buttons_are(app, monkeypatch):
    game(app, False)
    page = app.show("saves")
    rows = list(page.rows)
    page.tree.selection_set(rows[:2])
    app.update()
    menu = right_click(app, page, monkeypatch, rows[1])  # one of several: they all stay
    assert page.tree.selection() == tuple(rows[:2])
    assert entries(menu) == buttons(page)
    assert dict(entries(menu)) == {label: "normal" if label == "Currencies..." else "disabled"
                                   for label in ACTIONS}
    game(app, True)                                     # the game runs: only Raw view... reads
    menu = right_click(app, page, monkeypatch, rows[0])
    assert page.tree.selection() == tuple(rows[:2])
    assert all(state == "disabled" for _, state in entries(menu))
    page.tree.selection_set([])
    app.update()
    menu = right_click(app, page, monkeypatch, rows[0])
    assert entries(menu) == buttons(page)
    reads = ("Raw view...", "Copy title and banner")      # they only read
    assert dict(entries(menu)) == {label: "normal" if label in reads else "disabled"
                                   for label in ACTIONS}


def test_an_entry_runs_its_button_s_action_and_a_greyed_one_nothing(app, monkeypatch):
    game(app, False)
    page = app.show("saves")
    first = list(page.rows)[0]
    ran = []
    monkeypatch.setattr(actions, "rename_save", lambda app_, place, name: ran.append(place))
    menu = right_click(app, page, monkeypatch, first)
    menu.invoke(index_of(menu, "Rename save..."))
    assert ran == [page.rows[first].place]
    game(app, True)
    menu = right_click(app, page, monkeypatch, first)
    menu.invoke(index_of(menu, "Rename save..."))
    assert ran == [page.rows[first].place]              # greyed: nothing more ran


def test_no_row_no_menu(app, monkeypatch):
    page = app.show("saves")
    assert right_click(app, page, monkeypatch, "") is None
