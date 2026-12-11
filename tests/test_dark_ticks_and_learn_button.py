"""The Learn window: its highlight could not be read in dark mode (a tick box under the mouse,
or one greyed, took the clam theme's light background); and the button is greyed unless
exactly one save is selected (Learn from another save..., on the Saves page). Made-up saves."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft.gui import theme

from .test_greyed_buttons import game
from .test_gui import app, world  # noqa: F401 - the fixtures


@pytest.mark.parametrize("name", ["dark", "light"])
def test_a_tick_box_keeps_the_page_s_colours_under_the_mouse_and_greyed(app, name):
    p = theme.apply(app, name)
    style = ttk.Style(app)
    for kind, bg in (("TCheckbutton", p["bg"]), ("Card.TCheckbutton", p["card"]),
                     ("TRadiobutton", p["bg"])):
        for state in (["active"], ["disabled"], ["active", "selected"], ["pressed"]):
            assert style.lookup(kind, "background", state) == bg, (kind, state)
        assert style.lookup(kind, "foreground", ["active"]) == p["fg"], kind
        assert style.lookup(kind, "foreground", ["disabled"]) == p["disabled_fg"], kind
        # the box itself: a field of the page's look, never a white square on a dark page
        assert style.lookup(kind, "indicatorbackground") == p["field"], kind
        assert style.lookup(kind, "indicatorbackground", ["disabled"]) == bg, kind
        assert style.lookup(kind, "indicatorforeground") == p["fg"], kind


def _select(app, page, iids):
    page.tree.selection_set(iids)
    app.update()


def test_learn_from_another_save_waits_for_exactly_one_save(app):
    game(app, False)                    # the real game running greys it too: not this test's
    page = app.show("saves")
    rows = list(page.rows)
    assert len(rows) >= 2
    _select(app, page, [])
    assert page.learn_btn.instate(["disabled"])
    _select(app, page, rows[:1])
    assert not page.learn_btn.instate(["disabled"])
    _select(app, page, rows[:2])
    assert page.learn_btn.instate(["disabled"])
    _select(app, page, rows[1:2])
    assert not page.learn_btn.instate(["disabled"])


def test_learning_takes_the_one_save_selected(app, monkeypatch):
    from nms_savecraft.gui import actions
    page = app.show("saves")
    taken = []
    monkeypatch.setattr(actions, "learn_from", lambda app_, place: taken.append(place))
    game(app, False)
    first = next(iter(page.rows))
    _select(app, page, [first])
    page.learn_btn.invoke()
    assert taken == [page.rows[first].place]


def test_read_only_greys_it_whatever_is_selected(app, monkeypatch):
    page = app.show("saves")
    _select(app, page, list(page.rows)[:1])
    monkeypatch.setattr(type(app), "read_only", property(lambda self: True), raising=False)
    page.on_read_only()
    assert page.learn_btn.instate(["disabled"])
    _ = tk                                  # noqa: the module keeps Tk's import for the fixture
