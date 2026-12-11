"""One rule for every "into which save?" list (a save unsuitable for its version is clearly
marked): every save is listed but the one the
thing is in (the Outfits page lists that one too, as "(this save)": an outfit may go into another
of its slots); one Savecraft does not change is greyed, saying why, and cannot be picked.
Made-up saves; no real dialog waits."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import testing

from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixture


@pytest.fixture
def three(world, monkeypatch):
    """First and Second (game 7.13, the test game data's newest), and Ancient, older: the window
    and what each picker was asked to list."""
    live, settings, cache = world
    testing.write_steam_save(live, 3, save("Ancient"), name="Ancient", saved_at=1_790_000_200,
                             base_version=4200)
    asked = []

    def choose(_parent, _app, question, names, why=None, **_k):
        asked.append((question, list(names), list(why or [""] * len(names))))
        return None                                     # cancelled: nothing changes
    monkeypatch.setattr(actions, "choose", choose)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        try:
            yield window, asked
        finally:
            close(window)


def _name(label: str) -> str:
    return label.split("  ")[0].split(" [")[0].strip()


def _listed(asked) -> dict[str, str]:
    (_question, names, why), = asked
    return {_name(name): w for name, w in zip(names, why)}


def _first_ship(window):
    return next(c for c in window.snapshot.index.copies
                if c.place.slot == 1 and c.asset.kind == "ship")


def test_copy_to_another_save_lists_the_others_and_greys_one_too_old(three):
    window, asked = three
    with testing.game_closed():
        actions.copy_to(window, _first_ship(window))
    listed = _listed(asked)
    assert set(listed) == {"Second", "Ancient"}           # never the save it is in
    # the made-up saves hold the same ship: Second has it already
    assert listed["Second"] == actions.HOLDS_IT
    # "save-version < 7.00 - upgrade first"
    assert listed["Ancient"] == "save-version < 7.13 - upgrade first"


def test_move_to_another_save_follows_the_same_rule(three):
    window, asked = three
    with testing.game_closed():
        actions.move_to(window, _first_ship(window))
    listed = _listed(asked)
    assert set(listed) == {"Second", "Ancient"} and "upgrade first" in listed["Ancient"]


def test_ship_slots_lists_no_longer_the_save_shown(three):
    """Ship slots' Copy to another save... used to list every save, the one shown too."""
    window, asked = three
    page = window.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == 1))
    page._picked()
    page.select(0)
    with testing.game_closed():
        page.copy_to_other()
    listed = _listed(asked)
    assert set(listed) == {"Second", "Ancient"} and "upgrade first" in listed["Ancient"]


def test_an_outfit_may_go_into_its_own_save_and_says_so(three):
    window, asked = three
    first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    outfit = type("Outfit", (), {"empty": False})()
    with testing.game_closed():
        actions.copy_outfit(window, first, outfit)
    (_q, names, why), = asked
    assert any("(this save)" in n and n.startswith("First") for n in names)
    assert "upgrade first" in dict(zip((_name(n) for n in names), why))["Ancient"]


def test_the_list_greys_a_save_it_cannot_take_and_will_not_take_it(world, monkeypatch):
    """choose: an entry with a reason is greyed, the reason after it; OK on it says the reason
    and the window stays; another is taken."""
    live, settings, cache = world
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()
        got = {}

        def wait(win):
            frame = win.winfo_children()[0]
            box = next(w for w in frame.winfo_children() if isinstance(w, tk.Listbox))
            note = next(w for w in frame.winfo_children()
                        if isinstance(w, ttk.Label) and str(w.cget("style")) == "Danger.TLabel")
            ok = next(w for w in frame.winfo_children()
                      if isinstance(w, ttk.Button) and str(w.cget("style")) == "Accent.TButton")
            got["shown"] = [box.get(i) for i in range(box.size())]
            got["grey"] = str(box.itemcget(1, "foreground"))
            got["ok at start"] = ok.instate(["!disabled"])     # the first that can be picked
            box.selection_clear(0, "end")
            box.selection_set(1)
            box.on_pick()                       # as the selection's event does
            # targets greyed out used to be selectable with OK on: OK is greyed while one is
            # selected
            got["ok on grey"] = ok.instate(["!disabled"])
            ok.invoke()                                     # greyed: does nothing
            got["note"], got["open"] = str(note.cget("text")), bool(win.winfo_exists())
            box.selection_clear(0, "end")
            box.selection_set(0)
            box.on_pick()                       # as the selection's event does
            got["ok again"] = ok.instate(["!disabled"])
            ok.invoke()
        try:
            monkeypatch.setattr(window, "wait_window", wait)
            monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
            picked = actions.choose(window, window, "Copy it into which save?",
                                    ["Second [S2]", "Ancient [S3]"],
                                    why=["", "too old to change: older than 7.13"],
                                    title="Copy to another save")
        finally:
            close(window)
    assert picked == 0
    assert got["shown"] == ["Second [S2]", "Ancient [S3]  (too old to change: older than 7.13)"]
    assert got["grey"] == window.p["muted"]
    assert got["open"] and "too old to change" in got["note"] and "cannot be picked" in got["note"]
    assert got["ok at start"] and not got["ok on grey"] and got["ok again"]


def _parts(win):
    frame = win.winfo_children()[0]
    widgets = []
    todo = list(frame.winfo_children())
    while todo:
        w = todo.pop(0)
        widgets.append(w)
        todo.extend(w.winfo_children())
    box = next(w for w in widgets if isinstance(w, tk.Listbox))
    ok = next(w for w in widgets if isinstance(w, ttk.Button)        # its action, the accent
              and str(w.cget("style")) == "Accent.TButton")
    sort = [w for w in widgets if isinstance(w, ttk.Checkbutton)
            and w.cget("text") == "Sort by name"]
    return box, ok, sort


def _pick_with(window, monkeypatch, then, **kwargs):
    """actions.choose over three saves, ``then(win, box, ok, sort, got)`` in place of waiting."""
    got = {}

    def wait(win):
        then(win, *_parts(win), got)
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    picked = actions.choose(window, window, "Copy it into which save?",
                            ["Zeta  [S1]", "alpha  [S2]", "Mid  [S3]"],
                            why=["", "", "too old to change: older than 7.13"],
                            title="Copy to another save", **kwargs)
    return picked, got


def test_a_save_list_sorts_by_name_and_gives_back_the_save_picked(world, monkeypatch):
    """The dialog to pick a target save sorts by name: Sort by name orders the list by the saves' names (any case); the greyed one
    stays greyed with its reason; the one picked is the one named, whatever the order."""
    live, settings, cache = world
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()

        def then(win, box, ok, sort, got):
            got["sort"] = len(sort)
            got["before"] = [box.get(i) for i in range(box.size())]
            sort[0].invoke()                                # Sort by name
            got["after"] = [box.get(i) for i in range(box.size())]
            got["grey"] = str(box.itemcget(1, "foreground"))
            box.selection_clear(0, "end")
            box.selection_set(2)                            # Zeta
            box.on_pick()
            ok.invoke()
        try:
            picked, got = _pick_with(window, monkeypatch, then, sortable=True)
            kept = window.settings.saves_by_name
        finally:
            close(window)
    assert got["sort"] == 1
    assert got["before"] == ["Zeta  [S1]", "alpha  [S2]",
                             "Mid  [S3]  (too old to change: older than 7.13)"]
    assert got["after"] == ["alpha  [S2]", "Mid  [S3]  (too old to change: older than 7.13)",
                            "Zeta  [S1]"]
    assert got["grey"] == window.p["muted"]
    assert picked == 0                                      # Zeta, as it was given
    assert kept == "1"                                      # the next list sorts by name too


def test_the_next_save_list_is_sorted_as_the_last_was(world, monkeypatch):
    from dataclasses import replace
    live, settings, cache = world
    with testing.game_closed():
        window = open_app(settings=replace(settings, saves_by_name="1"), folders=[live],
                          cache_dir=cache, history=False, watch=False)
        window.withdraw()

        def then(win, box, ok, sort, got):
            got["checked"] = sort[0].instate(["selected"])
            got["shown"] = [box.get(i) for i in range(box.size())]
            got["selected"] = box.get(box.curselection()[0])     # the first that can be picked
            ok.invoke()
        try:
            picked, got = _pick_with(window, monkeypatch, then, sortable=True)
        finally:
            close(window)
    assert got["checked"]
    assert got["shown"][0] == "alpha  [S2]" and got["selected"] == "alpha  [S2]"
    assert picked == 1


def test_a_list_that_is_not_of_saves_has_no_sort(world, monkeypatch):
    live, settings, cache = world
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()

        def then(win, box, ok, sort, got):
            got["sort"] = len(sort)
            ok.invoke()
        try:
            _picked, got = _pick_with(window, monkeypatch, then)
        finally:
            close(window)
    assert got["sort"] == 0


def test_the_learn_list_keeps_every_save_first_when_sorted(world, monkeypatch):
    """Learn from another save... lists "Every other save" first: Sort by name leaves it there."""
    live, settings, cache = world
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
        window.withdraw()
        got = {}

        def wait(win):
            box, ok, sort = _parts(win)
            sort[0].invoke()
            got["shown"] = [box.get(i) for i in range(box.size())]
            box.selection_clear(0, "end")
            box.selection_set(0)
            box.on_pick()
            ok.invoke()
        try:
            monkeypatch.setattr(window, "wait_window", wait)
            monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
            picked = actions.choose(window, window, "Learn what which save knows?",
                                    ["Every other save", "Zeta  [S1]", "alpha  [S2]"],
                                    sortable=True, fixed=1, title="Learn from another save")
        finally:
            close(window)
    assert got["shown"] == ["Every other save", "alpha  [S2]", "Zeta  [S1]"]
    assert picked == 0


def test_every_save_picker_offers_the_sort(three, monkeypatch):
    """ask_save (every "into which save?" list) asks choose for it."""
    window, asked = three
    seen = []

    def choose(_parent, _app, question, names, why=None, **k):
        seen.append(k.get("sortable"))
        return None
    monkeypatch.setattr(actions, "choose", choose)
    with testing.game_closed():
        actions.copy_to(window, _first_ship(window))
    assert seen == [True]
