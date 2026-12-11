"""Find items: Clear search empties the box and the list at once (a tester's idea); Escape in the
box does the same; it is greyed while there is nothing to clear, and Back returns to the search."""
from __future__ import annotations

from .test_gui import app, fire, world  # noqa: F401 - the fixtures


def test_clear_search_empties_the_box_and_the_list(app):
    page = app.show("items")
    assert page.clear_btn.instate(["disabled"])             # nothing to clear yet
    page.query.set("oxygen")
    page._enter()
    assert page.rows and not page.clear_btn.instate(["disabled"])
    page.clear_btn.invoke()
    assert page.query.get() == "" and not page.rows and not page.tree.get_children()
    assert page.clear_btn.instate(["disabled"])
    app.go_back()                                           # the search comes back
    assert page.query.get() == "oxygen" and page.rows


def test_escape_in_the_box_clears_it_too(app):
    page = app.show("items")
    page.query.set("oxygen")
    page._enter()
    fire(page.search_box, "<Escape>")
    assert page.query.get() == "" and not page.rows
