"""A view that scrolls asks for the same size whether its scrollbar shows or not: in the
Inventories page's side pane (two halves, each sized by what it asks for) a card of the right
height made the bar come and go without end, and the window stopped answering."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest

from nms_savecraft.gui.scrolling import Scrolled


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    r.withdraw()
    yield r
    r.destroy()


def test_the_bar_coming_and_going_changes_no_size_asked_for(root):
    view = Scrolled(root, SimpleNamespace(paint=lambda w, **_k: w))
    view.pack(fill="both", expand=True)
    asked = []
    for first, last in (("0.0", "1.0"), ("0.0", "0.5"), ("0.0", "1.0")):  # hidden, shown, hidden
        view._moved(first, last)
        root.update_idletasks()
        asked.append((view.winfo_reqwidth(), view.winfo_reqheight()))
    assert view.bar.winfo_manager() == ""   # hidden at the end
    assert asked[0] == asked[1] == asked[2], asked
