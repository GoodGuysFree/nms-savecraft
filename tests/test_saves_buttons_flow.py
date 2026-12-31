"""The Saves page's buttons flow and wrap at the page's width (they used to be held to a
small part on the left, or forced 3 per line). Made-up saves."""
from __future__ import annotations

import pytest

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_saves_menu import BUTTONS


def _buttons(page):
    return [getattr(page, b) for b in BUTTONS]


def test_a_wide_window_has_every_button_on_one_line(app):
    app.deiconify()                         # shown (on the hidden desktop)
    app.geometry("3000x800")
    page = app.show("saves")
    app.update()
    if app.winfo_width() < 3000:            # the screen holds no window that wide
        pytest.skip(f"the screen allows {app.winfo_width()} pixels, not 3000")
    buttons = _buttons(page)
    assert len({b.winfo_rooty() for b in buttons}) == 1
    xs = [b.winfo_rootx() for b in buttons]
    assert xs == sorted(xs)                 # in their order


def test_a_narrow_window_wraps_them_and_cuts_none_off(app):
    app.deiconify()
    app.geometry("800x800")
    page = app.show("saves")
    app.update()
    buttons = _buttons(page)
    assert len({b.winfo_rooty() for b in buttons}) > 1
    right = app.winfo_rootx() + app.winfo_width()
    assert all(b.winfo_ismapped() and b.winfo_rootx() + b.winfo_width() <= right for b in buttons)
