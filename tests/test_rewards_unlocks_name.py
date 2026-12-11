"""The Rewards page is "Unlocks" (first named 'Rewards & Unlocks'), in the side
bar and as its title, whole."""
from __future__ import annotations

from tkinter import font as tkfont

from .test_gui import app, world  # noqa: F401 - the fixtures

NAME = "Unlocks"


def test_the_page_is_named_unlocks(app):
    button = app.nav_buttons["rewards"]
    assert button.cget("text").strip() == NAME
    page = app.show("rewards")
    titles = [w.cget("text") for w in page.winfo_children()[0].winfo_children()
              if w.winfo_class() == "TLabel"]
    assert titles[0] == NAME


def test_the_search_follows_the_save_box_and_the_kinds_are_on_the_left(app):
    """The "Filter:" label stood before the kind drop-box; reorganised, the
    kinds are a list on the left of the rows, and the search, named, follows the save box."""
    page = app.show("rewards")
    order = page.search_box.master.pack_slaves()
    between = order[order.index(page.save_box) + 1:order.index(page.search_box)]
    assert [w.cget("text") for w in between] == ["Search:"]
    app.update()
    assert page.kinds.winfo_rootx() < page.tree.winfo_rootx()


def test_the_name_fits_the_side_bar(app):
    app.update()
    button = app.nav_buttons["rewards"]
    needed = tkfont.Font(font=button.cget("font")).measure(button.cget("text")) \
        + 2 * int(button.cget("padx"))
    assert needed <= app.nav.winfo_width(), (needed, app.nav.winfo_width())
