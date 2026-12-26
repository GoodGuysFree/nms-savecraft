"""tests/test_ui_list_menus.py on a Mac (the macOS suite, tests/macos/conftest.py). Where a list
must have no menu, every right-click of the Mac's (widgets.right_buttons) is checked, not
Windows' <Button-3>, which a Mac never binds."""
from __future__ import annotations

from nms_savecraft.gui.widgets import right_buttons

from .. import test_ui_list_menus as main
from .mac import adapts, again

globals().update(again(
    main,
    "test_a_difference_s_menu_gets_it_back",
    "test_a_difference_that_cannot_come_back_says_why_greyed",
    "test_a_parked_thing_s_menu_holds_what_its_card_does",
    "test_a_past_change_s_menu_compares_with_before_greyed_as_its_button",
    "test_a_raw_view_row_s_menu_copies_its_path_and_value",
    "test_an_outfit_s_menu_copies_it_to_another_save",
    "test_fetch_back_is_greyed_while_the_game_runs_and_the_rest_still_works",
    "test_find_items_has_no_menu_off_its_rows",
    "test_find_items_rows_offer_their_button_and_act_on_the_row_clicked",
    "test_one_of_two_differences_right_clicked_keeps_both_and_greys_as_the_button",
    "test_ownership_data_s_value_is_greyed_with_why_and_a_more_row_has_no_menu",
    "test_storage_has_no_menu_off_its_rows",
    "test_the_saves_menu_sorts_by_the_column_clicked",
))
adapts(main, "test_history_has_no_menu_where_nothing_can_be_done",
       "test_the_before_window_s_differences_bring_back_the_selected")
shows, entries, press, game, is_off = main.shows, main.entries, main.press, main.game, main.is_off


def _no_menu(widget) -> bool:
    return not any(widget.bind(s) for s in right_buttons(widget))


def test_history_has_no_menu_where_nothing_can_be_done(app, tmp_path, monkeypatch):
    page = main._compared(app, tmp_path, monkeypatch)
    assert shows(page.changes, monkeypatch, "") is None
    assert _no_menu(page.items)                         # the items that differ: nothing to do


def test_the_before_window_s_differences_bring_back_the_selected(app, monkeypatch):
    game(app, False)
    win = main._before_window(app)
    try:
        brought = []
        monkeypatch.setattr(win, "bring_back", lambda: brought.append(win.diffs.selection()))
        went, came = win.diffs.get_children()
        menu = shows(win.diffs, monkeypatch, went)
        assert win.diffs.selection() == (went,)
        assert entries(menu) == [("Get the selected back into the save now", "normal")]
        press(menu, "Get the selected back into the save now")
        assert brought == [(went,)]
        menu = shows(win.diffs, monkeypatch, came)          # it came since: nothing to bring
        assert entries(menu) == [("Get the selected back into the save now: it came since then",
                                  "disabled")]
        assert is_off(win.back_btn) == "disabled"
        win.diffs.selection_set([went, came])
        menu = shows(win.diffs, monkeypatch, came)          # one of several: they all stay
        assert set(win.diffs.selection()) == {went, came}
        assert entries(menu) == [("Get the selected back into the save now", "normal")]
        game(app, True)
        menu = shows(win.diffs, monkeypatch, came)
        assert entries(menu) == [("Get the selected back into the save now", "disabled")]
        assert shows(win.diffs, monkeypatch, "") is None
        assert _no_menu(win.items)                          # the items: nothing to do
    finally:
        win.destroy()
