"""The Rewards list's right-click menu: the row clicked is selected unless it is one of several selected; it offers to
unlock, to show only rows like the cell clicked, and to sort by its column. Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import rewards
from nms_savecraft.gui.pages_rewards import FREE, NOT_IN_SAVE, NOT_UNLOCKED, STATUS_ALL
from nms_savecraft.rewards import GLYPHS              # the save's 16 portal glyphs, listed too

from .test_gui import close
from .test_unlock_rewards import _row, _window, world  # noqa: F401 - the fixture
from nms_savecraft.gui.widgets import entry_state  # a greyed entry, as the user sees it


def _labels(menu):
    return [(menu.entrycget(i, "label"), entry_state(menu, i))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"] \
        if menu.index("end") is not None else []


def _invoke(menu, label):
    i = next(i for i in range(menu.index("end") + 1)
             if menu.type(i) == "command" and menu.entrycget(i, "label") == label)
    menu.invoke(i)


def _choose(page, choice):
    """Pick ``choice`` in the Status box, as the user does."""
    assert choice in page.status_box.cget("values")
    page.status_box.set(choice)
    page.status_box.event_generate("<<ComboboxSelected>>")
    page.update()


def test_the_status_choice_lists_one_status_at_a_time(world, tmp_path):
    """One Status choice (it was two tick boxes): not in this save, free to claim, not
    unlocked for the account, or all."""
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            assert page.status.get() == STATUS_ALL
            _choose(page, NOT_UNLOCKED)
            names = {page.tree.set(i, "name") for i in page.tree.get_children()}
            assert names == {r.name for r in page.found
                             if not rewards.in_save(r.kind) and not r.unlocked}
            assert "Metal Plating" in names and "the First" not in names
            _choose(page, FREE)
            assert len(page.tree.get_children()) == sum(1 for r in page.found if r.claimable)
            _choose(page, NOT_IN_SAVE)
            names = {page.tree.set(i, "name") for i in page.tree.get_children()}
            assert names == {r.name for r in page.found
                             if (not r.unlocked if rewards.in_save(r.kind)
                                 else r.claimed is False)}
            _choose(page, STATUS_ALL)
            assert len(page.tree.get_children()) == 2 + GLYPHS
        finally:
            close(window)


def test_the_hint_names_the_quicksilver_shop_not_the_expedition_terminal(world, tmp_path):
    """The hint does not say 'the expedition terminal'."""
    from tkinter import ttk
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            (hint,) = [w.cget("text") for w in page.winfo_children()
                       if isinstance(w, ttk.Label) and str(w.cget("text")).startswith("Claim")]
            assert "Quicksilver shop" in hint and "expedition terminal" not in hint
        finally:
            close(window)


def test_a_right_click_selects_the_row_and_offers_to_unlock_it(world, tmp_path, monkeypatch):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            called = []
            monkeypatch.setattr(page, "_unlock", lambda: called.append(page.tree.selection()))
            row = _row(page, "Metal Plating")
            menu = page.row_menu(row, "name")
            assert page.tree.selection() == (row,)
            assert ("Unlock for the account", "normal") in _labels(menu)
            _invoke(menu, "Unlock for the account")
            assert called == [(row,)]
        finally:
            close(window)


def test_a_right_click_on_one_of_several_selected_keeps_them_all(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            both = (_row(page, "Metal Plating"), _row(page, "the First"))
            page.tree.selection_set(both)
            menu = page.row_menu(both[1], "name")
            assert set(page.tree.selection()) == set(both)
            # one of the two is unlocked already: the entry counts the one it unlocks
            assert ("Unlock for the account", "normal") in _labels(menu)
            page.row_menu(both[0], "name")
            assert set(page.tree.selection()) == set(both)
        finally:
            close(window)


def test_a_right_click_outside_the_selection_moves_it(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.selection_set((_row(page, "Metal Plating"),))
            other = _row(page, "the First")
            menu = page.row_menu(other, "name")
            assert page.tree.selection() == (other,)
            # unlocked already: said, not offered
            assert ("Unlocked for the account already", "disabled") in _labels(menu)
        finally:
            close(window)


def test_the_menu_shows_only_rows_like_the_cell_and_sorts_by_its_column(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            row = _row(page, "Metal Plating")
            kind = page.tree.set(row, "kind")
            menu = page.row_menu(row, "kind")
            labels = [label for label, _s in _labels(menu)]
            assert any(label.startswith("Sort by Kind") for label in labels)
            _invoke(menu, f"Show only Kind: {kind}")
            assert page.kinds.selection() == (page.kind,)       # picked on the left
            assert rewards.kind_title(page.kind) == kind
            assert {page.tree.set(i, "kind") for i in page.tree.get_children()} == {kind}
            menu = page.row_menu(_row(page, "Metal Plating"), "name")
            _invoke(menu, "Clear Filter")       # was "Show every kind again"; as on Assets
            assert len(page.tree.get_children()) == 2 + GLYPHS
            menu = page.row_menu(_row(page, "Metal Plating"), "status")
            _invoke(menu, "Show only what I can claim")
            assert page.status.get() == FREE
            assert len(page.tree.get_children()) == sum(1 for r in page.found if r.claimable)
            menu = page.row_menu("", "")
            _invoke(menu, "Show everything again")
            assert page.status.get() == STATUS_ALL
            assert len(page.tree.get_children()) == 2 + GLYPHS
        finally:
            close(window)


def test_nothing_is_offered_to_unlock_while_the_game_runs(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
    try:
        window._running = True                      # what the game check sets
        page = window.show("rewards")
        menu = page.row_menu(_row(page, "Metal Plating"), "name")
        assert ("Unlock for the account", "disabled") in _labels(menu)
    finally:
        close(window)


def test_every_status_choice_has_its_menu_entry_and_a_way_back(world, tmp_path):
    """The menu once offered "Show only what I can claim" and a way back, but nothing for
    the other filter: every Status choice has its entry, and the way back."""
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            iid = _row(page, "Metal Plating")
            labels = [label for label, _state in _labels(page.row_menu(iid, "status"))]
            assert {"Show only what is not in this save", "Show only what I can claim",
                    "Show only what is not unlocked for the account"} <= set(labels)
            _invoke(page.row_menu(iid, "status"),
                    "Show only what is not unlocked for the account")
            assert page.status.get() == NOT_UNLOCKED
            _invoke(page.row_menu(_row(page, "Metal Plating"), "name"), "Show everything again")
            assert page.status.get() == STATUS_ALL
            assert len(page.tree.get_children()) == 2 + GLYPHS
        finally:
            close(window)
