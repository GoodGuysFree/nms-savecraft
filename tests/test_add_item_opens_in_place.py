"""Add item's window is first seen where it belongs: it was drawn at the screen's top left
while every item was read, then jumped to the middle. Made-up saves and game data."""
from __future__ import annotations

from nms_savecraft.gui import pages_inventory, widgets

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_the_window_stays_off_the_screen_until_it_is_placed(app, monkeypatch):
    states = {}
    real = widgets.centre_over

    def centre(win, parent):
        states["before"] = win.state()              # still off the screen
        real(win, parent)
        states["after"] = win.state()               # in place, shown
        app.after(50, win.destroy)
    monkeypatch.setattr(pages_inventory, "centre_over", centre)
    pages_inventory.add_item_dialog(app, app, app.snapshot.data, None)
    assert states == {"before": "withdrawn", "after": "normal"}


def test_a_window_kept_hidden_stays_hidden(app):
    import tkinter as tk
    win = tk.Toplevel(app)
    try:
        win.withdraw()
        widgets.placing(win)
        widgets.centre_over(win, app)
        assert win.state() == "withdrawn"
    finally:
        win.destroy()
