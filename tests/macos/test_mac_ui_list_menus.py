"""tests/test_ui_list_menus.py on a Mac (the macOS suite, tests/macos/conftest.py)."""
from __future__ import annotations

from .. import test_ui_list_menus as main
from .mac import again

globals().update(again(main,
                       "test_a_difference_s_menu_gets_it_back",
                       "test_a_difference_that_cannot_come_back_says_why_greyed",
                       "test_a_parked_thing_s_menu_holds_what_its_card_does",
                       "test_a_past_change_s_menu_compares_with_before_greyed_as_its_button",
                       "test_a_raw_view_row_s_menu_copies_its_path_and_value",
                       "test_an_outfit_s_menu_copies_it_to_another_save",
                       "test_fetch_back_is_greyed_while_the_game_runs_and_the_rest_still_works",
                       "test_find_items_has_no_menu_off_its_rows",
                       "test_find_items_rows_offer_their_button_and_act_on_the_row_clicked",
                       "test_history_has_no_menu_where_nothing_can_be_done",
                       "test_one_of_two_differences_right_clicked_keeps_both_and_greys_as_the_button",
                       "test_ownership_data_s_value_is_greyed_with_why_and_a_more_row_has_no_menu",
                       "test_storage_has_no_menu_off_its_rows",
                       "test_the_before_window_s_differences_bring_back_the_selected",
                       "test_the_saves_menu_sorts_by_the_column_clicked",
                       ))
