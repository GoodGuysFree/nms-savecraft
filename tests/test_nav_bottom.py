"""Settings, Credits and Changelog sit at the bottom of the page list, right above the status
line, so they appear right above the status line; the other pages stay at the top."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures

BOTTOM = ["settings", "howto", "credits", "changelog"]


def _bottom_edge(widget) -> int:
    return widget.winfo_rooty() + widget.winfo_height()


def _shown(app):
    app.deiconify()                     # shown (on the hidden desktop): laid out
    app.geometry("1200x900")
    app.update()


def test_settings_credits_and_changelog_sit_at_the_bottom_of_the_side_bar(app):
    _shown(app)
    buttons = app.nav_buttons
    top = [k for k, _l, _c in app.page_defs if k not in BOTTOM]
    # in their order, one under the other
    ys = [buttons[k].winfo_rooty() for k in BOTTOM]
    assert ys == sorted(ys)
    # the last one ends where the side bar ends, right above the status line
    assert abs(_bottom_edge(buttons["changelog"]) - _bottom_edge(app.nav)) <= 12
    # and a gap parts them from the other pages
    assert buttons["settings"].winfo_rooty() - _bottom_edge(buttons[top[-1]]) > 20


def test_clicking_a_bottom_page_still_shows_it(app):
    _shown(app)
    for key in BOTTOM:
        app.nav_buttons[key].event_generate("<Button-1>")
        app.update()
        assert app.current == key


def test_every_page_name_fits_the_side_bar_at_every_text_size(app):
    """The word Eggs was clipped; the page is "Eggs/Companions" and the side bar is as wide as
    its longest page name, at every text size (Ctrl and + or -)."""
    _shown(app)
    labels = {k: label for k, label, _c in app.page_defs}
    assert labels["companions"] == "Eggs/Companions"
    try:
        for step in (0, +1, +1, +1, +1, +1, -1, -1, -1, -1, -1, -1, -1):
            app.zoom(step)
            app.update()
            room = app.nav.winfo_width()
            for key, button in app.nav_buttons.items():
                assert button.winfo_reqwidth() <= room, (app.zoom_percent, key, room)
    finally:
        app.zoom(0)
