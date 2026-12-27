"""The Unlocks page, reorganised: on the left the kinds, grouped (Rewards, for the account; In play, Recipes and
Words, in this save), each with how many are unlocked of how many; on the right the rows of the
kind picked, the page saying where an unlock is written; one search over every kind, each hit
naming its kind; Learn all of this kind for what a save learns; Find items opens a row in its
kind. Made-up saves, account file and game data."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import rewards
from nms_savecraft.gui.pages_rewards import FREE, NOT_IN_SAVE, NOT_UNLOCKED, STATUS_ALL

from .test_gui import close
from .test_unlock_rewards import _row, _window, world  # noqa: F401 - the fixture


@pytest.fixture
def page(world, tmp_path):  # noqa: F811
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            yield window.show("rewards")
        finally:
            close(window)


def _kinds(page) -> dict[str, tuple]:
    return {i: tuple(page.kinds.item(i, "values")) for i in page.kinds.get_children()}


def _pick(page, iid):
    page.kinds.selection_set(iid)
    page.update()


def _names(page) -> list[str]:
    return [page.tree.set(i, "name") for i in page.tree.get_children()]


def _counted(found, kinds) -> str:
    rows = [r for r in found if r.kind in kinds]
    return f"{sum(r.unlocked for r in rows):,} / {len(rows):,}"


def test_the_kinds_are_grouped_with_how_many_are_unlocked_of_how_many(page):
    kinds = _kinds(page)
    order = list(kinds)
    assert order[0] == "all"
    assert order.index("group/account") < order.index("season") < order.index("titles") \
        < order.index("group/play") < order.index("glyphs")
    assert kinds["all"] == ("Every kind", _counted(page.found, {r.kind for r in page.found}))
    assert kinds["group/account"][0] == "Rewards (account)"
    assert kinds["group/play"][0] == "In play (this save)"
    assert kinds["season"] == ("    Expedition rewards", "0 / 1")
    assert kinds["titles"] == ("    Titles", "1 / 1")
    assert kinds["glyphs"] == ("    Portal glyphs", _counted(page.found, {"glyphs"}))
    assert kinds["group/account"][1] == "1 / 2"
    assert "twitch" not in kinds                    # nothing of it in the game data: not listed
    assert page.kinds.selection() == ("all",)       # every kind, at first


def test_a_kind_picked_lists_its_rows_and_says_where_they_are_written(page):
    _pick(page, "titles")
    assert _names(page) == ["the First"]
    assert "account" in page.where.cget("text")
    _pick(page, "glyphs")
    assert _names(page) == [f"Glyph {n}" for n in range(1, rewards.GLYPHS + 1)]
    assert "this save" in page.where.cget("text") and "account" not in page.where.cget("text")
    _pick(page, "group/account")                    # a group: its kinds
    assert sorted(_names(page)) == ["Metal Plating", "the First"]
    _pick(page, "all")
    assert len(_names(page)) == 2 + rewards.GLYPHS
    assert "account" in page.where.cget("text") and "this save" in page.where.cget("text")


def test_the_search_looks_in_the_kind_picked_and_every_kind_in_every_kind(page):
    """With a kind picked (titles), the search looks only among that kind; to search
    everything, select every kind and search."""
    _pick(page, "titles")
    page.search_text.set("plat")
    page.update()
    assert _names(page) == []                       # Metal Plating is no title
    page.search_text.set("fir")
    page.update()
    assert _names(page) == ["the First"]
    page.search_text.set("plat")
    _pick(page, "all")                              # every kind: each hit names its kind
    (row,) = page.tree.get_children()
    assert page.tree.set(row, "name") == "Metal Plating"
    assert page.tree.set(row, "kind") == "Expedition rewards"
    _pick(page, "group/account")                    # a group: its kinds
    assert _names(page) == ["Metal Plating"]
    _pick(page, "glyphs")
    assert _names(page) == []
    page.search_text.set("")
    page.update()
    assert len(_names(page)) == rewards.GLYPHS      # the kind picked, all of it again


def test_the_status_choice_still_filters_the_kind_picked(page):
    _pick(page, "group/account")
    page._only_status(NOT_UNLOCKED)
    assert _names(page) == ["Metal Plating"]
    page._only_status(FREE)
    assert _names(page) == []


def test_learn_all_of_this_kind_holds_every_one_the_save_does_not_know(page):
    _pick(page, "season")                           # the account's: unlocked one by one
    assert page.learn_all_btn.instate(["disabled"])
    _pick(page, "all")
    assert page.learn_all_btn.instate(["disabled"])
    _pick(page, "glyphs")
    unknown = [r for r in page.found if r.kind == "glyphs" and not r.unlocked]
    assert unknown and page.learn_all_btn.instate(["!disabled"])
    assert page.learn_all_btn.cget("text") == "Learn all"
    page.learn_all_btn.invoke()
    from .test_gui import pump
    assert pump(page.app, lambda: page.app.held.changes and not page.app._loading)
    change = page.app.held.changes[-1]
    assert change.learns[1] == tuple(r.id for r in unknown)
    page.update()
    assert page.learn_all_btn.instate(["disabled"])     # every one held already


def test_find_items_opens_a_row_in_its_kind(page):
    _pick(page, "titles")
    page.search_text.set("first")
    page._only_status(FREE)
    page.show_reward("season", "CASING")
    assert page.kinds.selection() == ("season",)
    assert page.search_text.get() == "" and page.status.get() == STATUS_ALL
    (chosen,) = page.tree.selection()
    assert page.tree.set(chosen, "name") == "Metal Plating"


def test_the_kind_and_the_search_stay_when_the_page_is_left_and_shown_again(page):
    _pick(page, "glyphs")
    page.search_text.set("glyph 1")
    page.update()
    shown = _names(page)
    page.app.show("saves")
    page.app.show("rewards")
    page.update()
    assert page.kinds.selection() == ("glyphs",) and page.search_text.get() == "glyph 1"
    assert _names(page) == shown


# --- the reorganised page's edges ----------------------------------------------------------------

def test_the_kind_list_keeps_its_focus_so_the_arrow_keys_still_move(page):
    """Each fill made the kind list again and lost its focus row: the arrow keys did
    nothing in it after a click."""
    page.kinds.focus("glyphs")
    _pick(page, "glyphs")
    assert page.kinds.focus() == "glyphs"


def test_one_kind_is_picked_at_a_time(page):
    """Ctrl+click picked a second kind, both highlighted, the rows the first's."""
    _pick(page, "season")
    # what Ctrl+click does once it found the row clicked (Tk's ttk/treeview.tcl)
    cell = ("",) if str(page.kinds.tk.call("info", "patchlevel")).startswith("9") else ()
    page.kinds.tk.call("ttk::treeview::SelectOp", page.kinds, "glyphs", *cell, "toggle")
    page.update()
    assert page.kinds.selection() == ("glyphs",) == (page.kind,)
    assert {page.tree.set(i, "kind") for i in page.tree.get_children()} == {"Portal glyphs"}


def test_show_only_kind_during_a_search_shows_that_kind(page):
    """While the search had words, Show only Kind and Clear Filter moved only the
    highlight on the left."""
    def invoke(iid, column, label):
        menu = page.row_menu(iid, column)
        menu.invoke(next(i for i in range(menu.index("end") + 1)
                         if menu.type(i) == "command" and menu.entrycget(i, "label") == label))
        page.update()

    _pick(page, "all")                          # a search in every kind
    page.search_text.set("plat")
    page.update()
    (row,) = page.tree.get_children()
    invoke(row, "kind", "Show only Kind: Expedition rewards")
    # the search stays: it looks in the kind picked
    assert page.search_text.get() == "plat" and page.kinds.selection() == ("season",)
    assert _names(page) == ["Metal Plating"]
    _pick(page, "titles")
    page.search_text.set("first")
    page.update()
    invoke(page.tree.get_children()[0], "name", "Clear Filter")
    assert page.search_text.get() == "" and page.kinds.selection() == ("all",)
    assert len(_names(page)) == 2 + rewards.GLYPHS


def test_learn_all_waits_while_the_list_shows_only_part_of_the_kind(page):
    """With a search or a Status choice that lists only part of what it learns, Learn all
    learned rows not shown."""
    _pick(page, "glyphs")
    page.search_text.set("glyph 1")
    page.update()
    assert page.learn_all_btn.instate(["disabled"])
    page.search_text.set("")
    page._only_status(FREE)
    assert page.learn_all_btn.instate(["disabled"])
    page._only_status(NOT_UNLOCKED)             # the account's: none of the save's listed
    assert page.learn_all_btn.instate(["disabled"])
    page._only_status(NOT_IN_SAVE)              # every one it does not know: what it learns
    assert page.learn_all_btn.instate(["!disabled"])


def test_the_line_over_the_rows_says_what_is_true_of_them(page):
    """Titles are the account's alone, no save claims them; and the line followed the
    kind, not the rows the ticks leave."""
    _pick(page, "titles")
    assert "account" in page.where.cget("text") and "claim" not in page.where.cget("text")
    _pick(page, "all")
    free = rewards.Reward("season", "FREE", "Free Thing", True, False)    # free to claim
    page.found = [free, *page.found]
    page._only_status(FREE)                     # only rewards can be claimed: the account's
    assert _names(page) == ["Free Thing"]
    assert "account" in page.where.cget("text") and "this save" not in page.where.cget("text")


def test_a_save_s_other_kinds_are_learned_and_counted_as_the_in_play_unlocks():
    """The page sends every kind of the save to rewards.learn, which wrote only the
    in-play kinds; the status and the summary counted only those too."""
    import json

    from nms_save_vault.core import api, testing as core_testing

    from .test_gui import save
    root = core_testing.obfuscated(save("First"))
    tech = rewards.Reward("tech", "JET1", "Jetpack", False, None, list="KnownTech")
    known = rewards.Reward("products", "CASING", "Metal Plating", True, None,
                           list="KnownProducts")
    assert tech.status == rewards.UNKNOWN and known.status == rewards.KNOWN
    assert "1 of 2" in rewards.summary([tech, known])
    edit = rewards.learn(root, [tech])
    text = api.edit_text(json.dumps(root).encode("utf-8"), list(edit.changes))
    after = api.get(api.parse_text(text), "BaseContext", "PlayerStateData")
    assert "^JET1" in api.items(after, "KnownTech")


# --- scrollbar, Ctrl+A and the buttons' words ------------------------------------------------------

def test_the_rows_scrollbar_is_in_sight_however_narrow_the_window(page):
    """The scrollbar right of the Status column was missing: the list took the width it wanted first and the bar was left out of sight."""
    from tkinter import ttk
    window = page.app
    window.deiconify()                              # shown (on the hidden desktop)
    frame = page.tree.master
    (bar,) = [w for w in frame.winfo_children() if isinstance(w, ttk.Scrollbar)
              and str(w.cget("orient")) == "vertical"]      # a wide list has its own sideways one
    for wide in (1100, 800):
        window.geometry(f"{wide}x700")
        window.update()
        right = window.winfo_rootx() + window.winfo_width()       # the window's own edge
        assert bar.winfo_ismapped() and bar.winfo_width() > 0, wide
        assert bar.winfo_rootx() + bar.winfo_width() <= right, (wide, bar.winfo_rootx(), right)


def test_ctrl_a_selects_every_row_listed(page):
    """After selecting a row on the right, Ctrl+A selects them all."""
    page.app.deiconify()                    # shown (on the hidden desktop): it takes keys
    page.kinds.selection_set("glyphs")
    page.update()
    rows = page.tree.get_children()
    page.tree.selection_set(rows[0])
    # the keys go where the focus is; other tests' windows on the hidden desktop may take it
    # while they run beside this one: asked for again until it is here (it failed so once)
    import time
    end = time.monotonic() + 5
    while True:
        page.tree.focus_force()
        page.update()
        if page.focus_get() is page.tree or time.monotonic() > end:
            break
    _press_ctrl_a(page.tree)
    page.update()
    assert set(page.tree.selection()) == set(rows)


def _press_ctrl_a(tree):
    """Ctrl+A as the keyboard sends it: on Windows the A key's virtual key code, which Tk
    names by the active layout's character (with a non-Latin layout no key gives an "a")."""
    from nms_savecraft.gui.widgets import windowing_system
    if windowing_system(tree) == "win32":
        tree.event_generate("<KeyPress>", keycode=ord("A"), state=4, when="now")
    else:
        tree.event_generate("<Control-a>", when="now")


def test_ctrl_a_selects_every_row_with_any_keyboard_layout(page):
    """With a non-Latin layout active, Tk names the A key by the layout's character (the
    Hebrew layout: "Arabic_alefmaksura"), not "a": the <Control-a> binding never fired. The
    key is the A key whatever its character (tests/test_any_layout_keys.py)."""
    from .test_any_layout_keys import press
    from nms_savecraft.gui.widgets import windowing_system
    page.kinds.selection_set("glyphs")
    page.update()
    rows = list(page.tree.get_children())
    assert rows
    page.tree.selection_set(rows[0])
    assert "<Control-Key-a>" in page.tree.bind()     # a Latin layout's A
    if windowing_system(page.tree) == "win32":
        press(page.tree, "a")
        assert set(page.tree.selection()) == set(rows)


def test_the_buttons_say_learn_or_unlock_as_the_rows_are_and_selected_comes_first(page):
    """The selected-rows button comes first and says what is relevant: with learned rows
    selected, "Learn selected" and "Learn all"; with unlocked rows or a mixture, "Unlock
    selected" and "Unlock all"."""
    slaves = page.top.pack_slaves()                 # packed from the right: the last, leftmost
    assert slaves.index(page.learn_all_btn) < slaves.index(page.unlock_btn)
    _pick(page, "season")
    page.tree.selection_set([_row(page, "Metal Plating")])
    page.update()
    assert (page.unlock_btn.cget("text"), page.learn_all_btn.cget("text")) == (
        "Unlock selected", "Unlock all")
    _pick(page, "glyphs")
    page.tree.selection_set([_row(page, "Glyph 1")])
    page.update()
    assert (page.unlock_btn.cget("text"), page.learn_all_btn.cget("text")) == (
        "Learn selected", "Learn all")
    _pick(page, "all")                              # a mixture: unlock
    page.tree.selection_set([_row(page, "Glyph 1"), _row(page, "Metal Plating")])
    page.update()
    assert page.unlock_btn.cget("text") == "Unlock selected"
    page.tree.selection_set([_row(page, "Glyph 2")])
    page.update()
    assert page.unlock_btn.cget("text") == "Learn selected"


def test_the_status_choice_tells_the_save_from_the_account(page):
    """Not in this save: what the save does not hold, whatever the account; Not unlocked for
    the account: whatever the save holds (a Twitch drop the game listed as claimed in the
    save, the account never unlocking it, shows there and says so)."""
    _pick(page, "all")
    twin = rewards.Reward("twitch", "TWIN", "Twin Drop", False, True)    # listed, not unlocked
    free = rewards.Reward("season", "FREE", "Free Thing", True, False)
    locked = rewards.Reward("twitch", "LOCKED", "Locked Drop", False, False)
    page.found = [twin, free, locked]
    page._only_status(STATUS_ALL)
    rows = {page.tree.set(i, "name"): page.tree.set(i, "status")
            for i in page.tree.get_children()}
    assert rows["Twin Drop"] == "Not unlocked; listed as claimed in this save"
    page._only_status(NOT_UNLOCKED)
    assert sorted(_names(page)) == ["Locked Drop", "Twin Drop"]
    page._only_status(NOT_IN_SAVE)
    assert sorted(_names(page)) == ["Free Thing", "Locked Drop"]
    page._only_status(FREE)
    assert _names(page) == ["Free Thing"]
    assert tuple(page.status_box.cget("values")) == (STATUS_ALL, NOT_IN_SAVE, FREE,
                                                     NOT_UNLOCKED)
    assert str(page.status_box.cget("takefocus")) != "0"        # reached by Tab
