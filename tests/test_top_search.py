"""The top search box with a word that matches both inventory items and assets ("Glass"
used to open Find items only, and Glass Arachnid was not seen): it asks which,
the counts on the buttons; Esc cancels and keeps the word in the box. A word that matches
only one goes there at once, as before. Made-up saves; no real dialog opens."""
from __future__ import annotations

import pytest

from nms_savecraft.gui import actions
from nms_savecraft.gui import app as app_module
from nms_savecraft.gui import pages_items

from .test_gui import app, world  # noqa: F401 - the fixtures


@pytest.fixture
def both(app, monkeypatch):
    """'swift' names the ship Swift (in two saves) and, here, three item stacks too."""
    stack = app.snapshot.found.stacks[0]
    real = pages_items.matches
    monkeypatch.setattr(pages_items, "matches", lambda q, snap: [(stack, None)] * 3
                        if q.casefold() == "swift" else real(q, snap))
    asked = []

    def answer(pick):
        monkeypatch.setattr(actions, "which_list",
                            lambda parent, q, n_assets, n_items, n_unlocks=0: asked.append(
                                (q, n_assets, n_items)) or pick)
    return asked, answer


def _search(app, q):
    app.search.delete(0, "end")
    app.search.insert(0, q)
    app._global_search()


def test_a_word_in_both_asks_which_with_the_counts(app, both):
    asked, answer = both
    answer("assets")
    _search(app, "Swift")
    assert asked == [("Swift", 2, 3)]
    assert app.current == "assets" and app.pages["assets"].filter_text.get() == "Swift"
    assert app.search.get() == app_module.SEARCH_HINT


def test_the_items_answer_opens_find_items(app, both):
    asked, answer = both
    answer("items")
    _search(app, "Swift")
    assert app.current == "items" and app.pages["items"].query.get() == "Swift"


def test_cancel_keeps_the_page_and_the_word(app, both):
    asked, answer = both
    answer(None)
    before = app.current
    _search(app, "Swift")
    assert asked and app.current == before and app.search.get() == "Swift"


def test_a_word_in_one_only_asks_nothing(app, both):
    asked, answer = both
    answer("assets")
    _search(app, "oxygen")                      # items only
    assert app.current == "items"
    _search(app, "nothing of the sort")         # neither: the assets, as before
    assert app.current == "assets"
    assert asked == []


def test_the_search_box_hint_names_what_it_finds():
    assert app_module.SEARCH_HINT == "Search actions (help), items, assets, ..."
