"""Selecting words in one card line clears what was selected in every other: one selection in the window at a time,
as in a web page. No real dialog."""
from __future__ import annotations

import pytest

from nms_savecraft.gui.widgets import Selectable

from .test_gui import app, world  # noqa: F401 - the fixtures


def _selected(w) -> str:
    ranges = w.tag_ranges("sel")
    return w.get(*ranges) if ranges else ""


@pytest.fixture
def lines(app):
    made = [Selectable(app.content, app, text, 300) for text in ("Title words", "Subtitle words")]
    for w in made:
        w.pack()
    app.update()
    yield made
    for w in made:
        w.destroy()


def test_a_click_in_one_line_clears_the_selection_in_the_other(app, lines):
    title, sub = lines
    title.tag_add("sel", "1.0", "1.5")
    assert _selected(title) == "Title"
    sub.event_generate("<Button-1>", x=2, y=2)
    app.update()
    assert _selected(title) == ""


def test_a_click_in_the_same_line_leaves_it_to_tk(app, lines):
    """Tk itself moves the selection within the line clicked; only the others are cleared."""
    title, sub = lines
    sub.tag_add("sel", "1.0", "1.8")
    title.tag_add("sel", "1.0", "1.5")
    title.event_generate("<Button-1>", x=2, y=2)
    app.update()
    assert _selected(sub) == ""


def test_a_line_gone_is_skipped(app, lines):
    title, sub = lines
    title.tag_add("sel", "1.0", "1.5")
    title.destroy()
    sub.event_generate("<Button-1>", x=2, y=2)          # no TclError
    app.update()
