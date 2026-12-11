"""Choosing a save's title: every title is offered, the locked ones marked in another colour;
applying a locked one asks whether to unlock it too or only to use the title without
unlocking it; in both places: the Unlocks page and the Saves page's Title.... Made-up saves, account files and game data."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import rewards, titles
from nms_savecraft.gui import actions

from .test_gamedata import TABLES, build_root
from .test_gui import close, open_app, pump, save


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A Steam save using the title 'the First', unlocked for its account; 'the Second' is a
    title of the game the account has not unlocked."""
    monkeypatch.setitem(TABLES["rewards.titles"], "T_TWO",
                        {"game": {"ID": "T_TWO"}, "name_id": "T_TWO_NAME"})
    monkeypatch.setitem(TABLES["text.english"], "T_TWO_NAME", "the Second")
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["BannerTitleId"] = "^T_ONE"
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, build_root(tmp_path / "nmsdata"), tmp_path / "vault"


@pytest.fixture
def window(world, tmp_path):
    from nms_savecraft import config
    live, data, vault = world
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=vault)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


@pytest.fixture
def asked(monkeypatch):
    """The unlock question's answers, in turn (Yes True, No False, Cancel None)."""
    got = {"questions": [], "answers": []}

    def ask(_title, message, **_k):
        got["questions"].append(message)
        return got["answers"].pop(0)
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", ask)
    for name in ("askokcancel", "askyesno"):        # Apply All Changes' own questions
        monkeypatch.setattr(actions.messagebox, name, lambda *a, **k: True)
    return got


def _titles_page(window):
    page = window.show("rewards")
    page.kind = "titles"
    page.fill(note=page._note)
    return page


def _row(page, name):
    return next(i for i in page.tree.get_children() if page.tree.set(i, "name") == name)


def _invoke(menu, label):
    i = next(i for i in range(menu.index("end") + 1)
             if menu.type(i) == "command" and menu.entrycget(i, "label") == label)
    assert menu.entrycget(i, "state") == "normal"
    menu.invoke(i)


def _labels(menu):
    return [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
            if menu.type(i) == "command"]


def _title_of(live):
    return titles.title_of(api.read_member(api.scan_save_dir(live).slots[1].newest).root)


def _unlocked(live):
    return api.get(api.read_account(live), "UserSettingsData", "UnlockedTitles")


def test_the_unlocks_page_colours_the_locked_titles_and_names_the_save_s(window):
    page = _titles_page(window)
    second, first = _row(page, "the Second"), _row(page, "the First")
    assert "locked" in page.tree.item(second, "tags")
    assert "locked" not in page.tree.item(first, "tags")
    assert str(page.tree.tag_configure("locked", "foreground")) == window.p["locked"]
    assert page.tree.set(first, "status") == rewards.IN_USE
    assert page.tree.set(second, "status") == rewards.LOCKED


def test_a_locked_title_asks_and_no_only_uses_it(window, world, asked):
    live = world[0]
    asked["answers"] = [False]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)
    (question,) = asked["questions"]
    assert "'the Second' is not unlocked" in question
    assert [c.what for c in window.held.changes] == ["use the title 'the Second'"]
    assert page.tree.set(_row(page, "the Second"), "status") == rewards.IN_USE   # as held
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _title_of(live) == "T_TWO" and _unlocked(live) == ["^T_ONE"]


def test_a_locked_title_asks_and_yes_unlocks_it_too(window, world, asked):
    live = world[0]
    asked["answers"] = [True]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)
    whats = [c.what for c in window.held.changes]
    assert whats[0] == "use the title 'the Second'" and len(whats) == 2
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _title_of(live) == "T_TWO" and _unlocked(live) == ["^T_ONE", "^T_TWO"]


def test_cancel_uses_nothing(window, asked):
    asked["answers"] = [None]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)
    assert not window.held.changes


def test_an_unlocked_title_is_used_without_a_question(window, asked):
    asked["answers"] = [False]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)   # asked: not unlocked
    _invoke(page.row_menu(_row(page, "the First"), "name"), titles.USE)    # unlocked: no question
    assert len(asked["questions"]) == 1
    assert [c.what for c in window.held.changes] == ["use the title 'the Second'",
                                                     "use the title 'the First'"]


def test_the_save_s_own_title_is_offered_greyed(window):
    page = _titles_page(window)
    menu = page.row_menu(_row(page, "the First"), "name")
    assert titles.IN_USE_ALREADY in _labels(menu)
    assert titles.USE not in _labels(menu)


def test_the_saves_page_title_button_lists_every_title(window, world, asked, monkeypatch):
    live = world[0]
    got = {}

    def ask_title(_app, rows, current, known, **_k):
        got.update(names=[r.name for r in rows], current=current, known=known)
        return next(r for r in rows if r.id == "T_TWO")
    monkeypatch.setattr(actions, "ask_title", ask_title)
    asked["answers"] = [False]
    page = window.show("saves")
    page.tree.selection_set(page.tree.get_children()[0])
    page._buttons()
    assert page.title_btn.instate(["!disabled"])
    page.title_btn.invoke()
    assert got == {"names": ["the First", "the Second"], "current": "T_ONE", "known": True}
    assert [c.what for c in window.held.changes] == ["use the title 'the Second'"]
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _title_of(live) == "T_TWO"


def _parts(win):
    widgets, todo = [], list(win.winfo_children())
    while todo:
        w = todo.pop(0)
        widgets.append(w)
        todo.extend(w.winfo_children())
    box = next(w for w in widgets if isinstance(w, tk.Listbox))
    search = next(w for w in widgets if isinstance(w, ttk.Entry))
    ok = next(w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == "Use")
    note = [str(w.cget("text")) for w in widgets if isinstance(w, ttk.Label)]
    return box, search, ok, note


def _rows():
    return [rewards.Reward("titles", "T_ONE", "the First", True, None),
            rewards.Reward("titles", "T_TWO", "the Second", False, None),
            rewards.Reward("titles", "T_FISH", "Fishmonger", False, None)]


def test_the_title_window_colours_the_locked_marks_the_save_s_and_searches(window,
                                                                           monkeypatch):
    got = {}

    def wait(win):
        box, search, ok, note = _parts(win)
        got["shown"] = [box.get(i) for i in range(box.size())]
        got["colours"] = [str(box.itemcget(i, "foreground")) for i in range(box.size())]
        got["note"] = note
        search.delete(0, "end")
        search.insert(0, "SEC")                 # any case, part of the words
        win.update()
        got["found"] = [box.get(i) for i in range(box.size())]
        box.selection_clear(0, "end")
        box.selection_set(0)
        ok.invoke()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    picked = actions.ask_title(window, _rows(), "T_ONE", True)
    assert got["shown"] == [f"the First  ({titles.THIS_SAVES})", "the Second", "Fishmonger"]
    locked = window.p["locked"]
    assert got["colours"][0] != locked and got["colours"][1:] == [locked, locked]
    assert any("not unlocked" in n for n in got["note"])
    assert got["found"] == ["the Second"] and picked.id == "T_TWO"


def test_with_the_account_unread_no_title_is_coloured(window, monkeypatch):
    """An Xbox account (the core reads none yet): which are unlocked is not known."""
    got = {}

    def wait(win):
        box, _search, _ok, note = _parts(win)
        got["colours"] = {str(box.itemcget(i, "foreground")) for i in range(box.size())}
        got["note"] = note
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    assert actions.ask_title(window, _rows(), None, False) is None
    assert window.p["locked"] not in got["colours"]
    assert any("cannot tell" in n for n in got["note"])


def test_an_xbox_save_whose_account_has_no_record_uses_a_title_without_a_question(
        tmp_path, monkeypatch, asked):
    """Title... on an Xbox save whose account keeps no AccountData record: no
    title is known as locked and none is unlocked; the one picked is written."""
    from nms_savecraft import config
    from nms_savecraft.saveindex import Place
    monkeypatch.setitem(TABLES["rewards.titles"], "T_TWO",
                        {"game": {"ID": "T_TWO"}, "name_id": "T_TWO_NAME"})
    monkeypatch.setitem(TABLES["text.english"], "T_TWO_NAME", "the Second")
    root = save("Xbox")
    root["BaseContext"]["PlayerStateData"]["BannerTitleId"] = "^T_ONE"
    acct = testing.write_xbox_save(tmp_path / "SystemAppData", 1, root, name="Xbox")
    data = build_root(tmp_path / "nmsdata")
    api.create_vault(tmp_path / "vault")
    got = {}

    def ask_title(_app, rows, current, known, **_k):
        got.update(current=current, known=known)
        return next(r for r in rows if r.id == "T_TWO")
    monkeypatch.setattr(actions, "ask_title", ask_title)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[acct],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        try:
            assert pump(win, lambda: win.snapshot is not None)
            assert actions.choose_title(win, Place(acct, "xbox", 1, "A")) is not None
            assert got == {"current": "T_ONE", "known": False} and not asked["questions"]
            assert actions.apply_all(win).status == "done"
        finally:
            close(win)
    assert _title_of(acct) == "T_TWO"


# --- the save's own title, and a save that cannot be changed ---


def _fake_ask_title(got, pick):
    """ask_title stand-in: what it was given kept in ``got``; the row ``pick`` (an id) back."""
    def ask_title(_app, rows, current, known, **kw):
        got.update(rows={r.id: r for r in rows}, current=current, known=known, **kw)
        return next((r for r in rows if r.id == pick), None)
    return ask_title


def _saves_title(window):
    page = window.show("saves")
    page.tree.selection_set(page.tree.get_children()[0])
    page._buttons()
    page.title_btn.invoke()


def test_the_save_s_own_unlocked_title_is_no_change_and_asks_nothing(window, asked,
                                                                          monkeypatch):
    reloads = []
    monkeypatch.setattr(window, "reload", lambda *a, **k: reloads.append(a))
    monkeypatch.setattr(actions, "ask_title", _fake_ask_title({}, "T_ONE"))
    _saves_title(window)
    assert not asked["questions"] and not window.held.changes and not reloads


def test_the_save_s_own_locked_title_offers_its_unlock_only(window, asked, monkeypatch):
    asked["answers"] = [False, True]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)   # used, not unlocked
    monkeypatch.setattr(actions, "ask_title", _fake_ask_title({}, "T_TWO"))
    _saves_title(window)
    assert "this save's title already" in asked["questions"][1]
    whats = [c.what for c in window.held.changes]
    assert whats[0] == "use the title 'the Second'" and len(whats) == 2   # and its unlock


def test_a_save_that_cannot_be_changed_is_said_before_the_list(window, monkeypatch):
    opened = []
    monkeypatch.setattr(actions, "ask_title", lambda *a, **k: opened.append(a))
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a))
    monkeypatch.setattr(actions.writer, "readiness", lambda *a, **k: "Close the game first.")
    _saves_title(window)
    assert not opened and said and "Close the game" in said[0][1]


def test_the_window_s_note_is_in_the_locked_colour(window, monkeypatch):
    got = {}

    def wait(win):
        widgets, todo = [], list(win.winfo_children())
        while todo:
            w = todo.pop(0)
            widgets.append(w)
            todo.extend(w.winfo_children())
        note = next(w for w in widgets if isinstance(w, ttk.Label)
                    and "not unlocked" in str(w.cget("text")))
        got["colour"] = str(note.cget("foreground"))
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    actions.ask_title(window, _rows(), None, True)
    assert got["colour"] == window.p["locked"]


def test_a_title_whose_unlock_waits_is_not_asked_about_or_coloured(window, asked,
                                                                         monkeypatch):
    asked["answers"] = [True]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)   # Yes: unlock held
    _invoke(page.row_menu(_row(page, "the First"), "name"), titles.USE)
    got = {}
    monkeypatch.setattr(actions, "ask_title", _fake_ask_title(got, "T_TWO"))
    _saves_title(window)
    assert got["rows"]["T_TWO"].unlocked                 # not coloured locked
    assert len(asked["questions"]) == 1                  # not asked again
    assert [c.what for c in window.held.changes][-1] == "use the title 'the Second'"


def test_a_steam_account_that_cannot_be_read_says_so(window, world, monkeypatch):
    got = {}
    monkeypatch.setattr(actions, "ask_title", _fake_ask_title(got, None))
    monkeypatch.setattr(actions.api, "read_account", lambda folder: None)
    _saves_title(window)
    assert got["known"] is False and "cannot read" in got["note"]


def test_an_undone_title_shows_at_once_on_the_unlocks_page(window, asked):
    asked["answers"] = [False]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "the Second"), "name"), titles.USE)
    assert page.tree.set(_row(page, "the Second"), "status") == rewards.IN_USE
    actions.undo_held(window)                       # before any reload comes back
    assert page.tree.set(_row(page, "the First"), "status") == rewards.IN_USE
    assert page.tree.set(_row(page, "the Second"), "status") == rewards.LOCKED


def test_the_player_s_name_is_shown_never_kept(window, asked, monkeypatch):
    data = window.snapshot.data                     # a title with the player's name in it
    monkeypatch.setitem(data.table("rewards.titles"), "T_NAME",
                        {"game": {"ID": "T_NAME"}, "name_id": "T_NAME_NAME"})
    monkeypatch.setitem(data.table("text.english"), "T_NAME_NAME", "%NAME% the Brave")
    monkeypatch.setattr(actions.api, "player_name", lambda root, platform: "Nova")
    asked["answers"] = [False]
    got = {}
    monkeypatch.setattr(actions, "ask_title", _fake_ask_title(got, "T_NAME"))
    _saves_title(window)
    assert got["rows"]["T_NAME"].name == "Nova the Brave"
    (change,) = window.held.changes
    assert change.what == "use the title 'the Brave'"


def test_the_entries_are_greyed_for_the_save_s_own_and_while_the_game_runs(window):
    from .test_greyed_buttons import game
    page = _titles_page(window)
    menu = page.row_menu(_row(page, "the First"), "name")
    i = _labels(menu).index(titles.IN_USE_ALREADY)
    assert menu.entrycget(i, "state") == "disabled"
    game(window, True)
    menu = page.row_menu(_row(page, "the Second"), "name")
    assert menu.entrycget(_labels(menu).index(titles.USE), "state") == "disabled"
    game(window, False)


def test_use_with_nothing_found_says_so(window, monkeypatch):
    got = {}

    def wait(win):
        widgets, todo = [], list(win.winfo_children())
        while todo:
            w = todo.pop(0)
            widgets.append(w)
            todo.extend(w.winfo_children())
        search = next(w for w in widgets if isinstance(w, ttk.Entry))
        ok = next(w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == "Use")
        search.insert(0, "no such words")
        win.update()
        ok.invoke()
        got["open"] = bool(win.winfo_exists())
        got["said"] = [str(w.cget("text")) for w in widgets if isinstance(w, ttk.Label)]
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    assert actions.ask_title(window, _rows(), None, True) is None
    assert got["open"] and any("Select a title" in s for s in got["said"])


# --- a title's items ---


@pytest.fixture
def items_window(tmp_path, monkeypatch):
    """A Steam save whose account holds 'Angler' (a hat and a float) without its items, and
    not 'Recycler' (a truck body)."""
    from nms_savecraft import config
    monkeypatch.setitem(TABLES["rewards.titles"], "T_FISH", {"game": {
        "ID": "T_FISH", "TitleUnlocksSpecials": ["HAT", "BOB"]}, "name_id": "T_FISH_NAME"})
    monkeypatch.setitem(TABLES["rewards.titles"], "T_BOX", {"game": {
        "ID": "T_BOX", "TitleUnlocksSpecials": ["BODY"], "BlockedInSeasons": [45]},
        "name_id": "T_BOX_NAME"})
    monkeypatch.setitem(TABLES["rewards.titles"], "T_TWO",
                        {"game": {"ID": "T_TWO"}, "name_id": "T_TWO_NAME"})
    monkeypatch.setitem(TABLES["text.english"], "T_TWO_NAME", "the Second")   # no items
    monkeypatch.setitem(TABLES["text.english"], "T_FISH_NAME", "Angler")
    monkeypatch.setitem(TABLES["text.english"], "T_BOX_NAME", "Recycler")
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    root["BaseContext"]["PlayerStateData"].update(KnownSpecials=[], RedeemedSeasonRewards=[])
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE", "^T_FISH"],
        "UnlockedSpecials": [], "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    data = build_root(tmp_path / "nmsdata")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win, live
        finally:
            close(win)


def _specials(live):
    psd = api.read_member(api.scan_save_dir(live).slots[1].newest).root
    return (api.items(psd, "BaseContext", "PlayerStateData", "KnownSpecials"),
            api.get(api.read_account(live), "UserSettingsData", "UnlockedSpecials"))


def test_a_title_held_without_its_items_says_so_and_gives_them(items_window, asked):
    window, live = items_window
    page = _titles_page(window)
    row = _row(page, "Angler")
    assert page.tree.set(row, "status") == rewards.ITEMS_MISSING
    _invoke(page.row_menu(row, "name"), titles.GIVE_ITEMS)
    whats = [c.what for c in window.held.changes]
    assert whats[0] == "give the items of the title 'Angler' (2)" and len(whats) == 2
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _specials(live) == (["^HAT", "^BOB"], ["^HAT", "^BOB"])


def test_unlocking_a_title_gives_its_items_as_the_game_does(items_window, asked):
    window, live = items_window
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "Recycler")])
    assert page._unlock() is not None
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    titles_now = api.get(api.read_account(live), "UserSettingsData", "UnlockedTitles")
    assert "^T_BOX" in titles_now and _specials(live) == (["^BODY"], ["^BODY"])


def test_use_and_unlock_gives_the_items_too(items_window, asked):
    window, live = items_window
    asked["answers"] = [True]
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "Recycler"), "name"), titles.USE)
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _title_of(live) == "T_BOX" and _specials(live) == (["^BODY"], ["^BODY"])


def test_a_title_the_played_expedition_blocks_is_not_unlocked(items_window, asked,
                                                               monkeypatch):
    window, _live = items_window
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(titles, "blocked", lambda root, data, rid: "expedition 45 is played"
                        if rid == "T_BOX" else "")
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "Recycler")])
    assert page._unlock() is None and not window.held.changes
    assert any("expedition 45" in s for s in said)


# --- a title's items after an undo, blocked titles ---


def _unlock_adds(window):
    return [a for c in window.held.changes if c.unlock is not None for a in c.unlock[1]]


def test_unlocked_again_after_an_undo_the_account_still_gets_the_items(items_window,
                                                                            asked):
    window, _live = items_window
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "Recycler")])
    page._unlock()                                   # the items, then the unlock
    actions.undo_held(window)                        # the unlock taken back; the items stay
    page.tree.selection_set([_row(page, "Recycler")])
    page._unlock()
    assert ("UnlockedSpecials", "^BODY") in _unlock_adds(window)


def test_a_blocked_title_is_left_out_and_the_rest_unlocked(items_window, asked,
                                                                 monkeypatch):
    window, _live = items_window
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(titles, "blocked", lambda root, data, rid: "Remnant is played"
                        if rid == "T_BOX" else "")
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "Recycler"), _row(page, "the Second")])
    assert page._unlock() is not None
    adds = _unlock_adds(window)
    assert ("UnlockedTitles", "^T_TWO") in adds and ("UnlockedTitles", "^T_BOX") not in adds
    assert any("Remnant" in s for s in said)


def test_a_title_with_no_items_does_not_read_the_save(items_window, monkeypatch):
    window, _live = items_window
    page = _titles_page(window)

    def no(*_a, **_k):
        raise AssertionError("the save was read")
    monkeypatch.setattr(actions.writer, "root_seen", no)
    page.tree.selection_set([_row(page, "the Second")])
    assert page._unlock() is not None


def test_items_the_account_unlocked_are_not_missing(items_window):
    window, live = items_window
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE", "^T_FISH"],
        "UnlockedSpecials": ["^HAT", "^BOB"], "UnlockedTwitchRewards": []}})
    page = _titles_page(window)
    page.read()
    assert page.tree.set(_row(page, "Angler"), "status") != rewards.ITEMS_MISSING


def test_use_and_unlock_of_a_blocked_title_holds_nothing(items_window, asked,
                                                               monkeypatch):
    window, _live = items_window
    asked["answers"] = [True]
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(titles, "blocked", lambda root, data, rid: "Remnant is played")
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "Recycler"), "name"), titles.USE)
    assert not window.held.changes and any("Remnant" in s for s in said)


def test_the_repair_works_while_the_expedition_blocks_the_unlock(items_window,
                                                                       monkeypatch):
    window, _live = items_window
    monkeypatch.setattr(titles, "blocked", lambda root, data, rid: "Remnant is played")
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "Angler"), "name"), titles.GIVE_ITEMS)
    assert window.held.changes[0].what == "give the items of the title 'Angler' (2)"


def test_an_undone_repair_shows_at_once_and_the_save_s_title_too(items_window):
    window, _live = items_window
    page = _titles_page(window)
    _invoke(page.row_menu(_row(page, "Angler"), "name"), titles.GIVE_ITEMS)
    assert page.tree.set(_row(page, "Angler"), "status") != rewards.ITEMS_MISSING
    while window.held.changes:
        actions.undo_held(window)                   # before any reload comes back
    assert page.tree.set(_row(page, "Angler"), "status") == rewards.ITEMS_MISSING
    page._title = "T_FISH"                           # as if it were the save's title
    page.fill(note=page._note)
    assert page.tree.set(_row(page, "Angler"), "status") == rewards.ITEMS_MISSING_IN_USE


# --- the Changes page and other platforms ---


def test_the_changes_page_names_the_steam_account(window, asked):
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "the Second")])
    page._unlock()
    changes = window.show("changes")
    (row,) = changes.held_tree.get_children()
    assert changes.held_tree.item(row, "values")[2] == "the Steam account (every save)"


def test_unlocks_beside_another_platform_s_changes_hold_nothing_half(window,
                                                                          monkeypatch):
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions, "mixes_platforms", lambda app, places: True)
    page = window.show("rewards")
    page.kind = "all"
    page.fill(note=page._note)
    page.tree.selection_set([_row(page, "the Second"), _row(page, "Glyph 1")])
    assert page._unlock() is None and not window.held.changes
    assert said == [actions.MIXED_PLATFORMS]
