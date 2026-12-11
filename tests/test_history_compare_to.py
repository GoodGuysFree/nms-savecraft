"""History: a right-click on a version compares it with another (a tester:
"History compare by Ctrl-click of a second file is not intuitive - a right-click
'Compare to'"). **Compare to...** compares it with the next version clicked; **Compare with
the one selected** with the one selected before; Ctrl+click still works. Made-up saves."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest

from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_history_page import _two_versions


@pytest.fixture
def page(app, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda m, *_a: None)
    return _two_versions(app, tmp_path, monkeypatch)


def _right_click(page, monkeypatch, iid) -> dict:
    """The menu of a right-click on the version ``iid``: label -> its index."""
    monkeypatch.setattr(page.tree, "identify_row", lambda y: iid)
    page._menu(SimpleNamespace(x=5, y=5, x_root=0, y_root=0))
    menu = page._pin_menu
    return {menu.entrycget(i, "label"): i for i in range(menu.index("end") + 1)
            if menu.type(i) == "command"}


def _compared(page) -> list:
    return [page.changes.item(i, "values")[0] for i in page.changes.get_children()]


def test_compare_to_compares_with_the_next_version_clicked(page, monkeypatch):
    window = page.app
    entries = _right_click(page, monkeypatch, "now")
    assert not any(label.startswith("Compare with") for label in entries)   # none selected
    page._pin_menu.invoke(entries["Compare to..."])
    window.update()
    assert page.tree.selection() == ("now",) and not _compared(page)
    assert "click the version to compare" in window.status_text.get()
    page.tree.selection_set(["v0"])                 # the next version clicked
    window.update()
    assert set(page.tree.selection()) == {"now", "v0"}
    assert _compared(page) == ["changed"]           # compared at once
    page.tree.selection_set(["now"])                # done: a click is a click again
    window.update()
    assert page.tree.selection() == ("now",) and not _compared(page)


def test_compare_with_the_one_selected(page, monkeypatch):
    window = page.app
    page.tree.selection_set(["v0"])
    window.update()
    entries = _right_click(page, monkeypatch, "now")
    label = next(t for t in entries if t.startswith("Compare with the one selected ("))
    page._pin_menu.invoke(entries[label])
    window.update()
    assert set(page.tree.selection()) == {"now", "v0"} and _compared(page) == ["changed"]
    # right-clicked again, one of the pair: the pair stays, nothing else to compare it with
    entries = _right_click(page, monkeypatch, "v0")
    assert "Compare to..." in entries and not any(t.startswith("Compare with") for t in entries)
    assert any(t.startswith("Pin") or t == "Unpin" for t in entries)    # Pin as before
    assert set(page.tree.selection()) == {"now", "v0"}


def test_esc_stops_compare_to_and_ctrl_click_still_compares(page, monkeypatch):
    window = page.app
    entries = _right_click(page, monkeypatch, "now")
    page._pin_menu.invoke(entries["Compare to..."])
    window.update()
    assert page.tree.bind("<Escape>")               # Esc, on the list, stops it
    page._stop_compare_to()
    window.update()
    assert "stopped" in window.status_text.get()
    page.tree.selection_set(["v0"])
    window.update()
    assert page.tree.selection() == ("v0",) and not _compared(page)
    # Compare to..., then a Ctrl+click picks the pair itself: compared, and the click ends it
    entries = _right_click(page, monkeypatch, "now")
    page._pin_menu.invoke(entries["Compare to..."])
    window.update()
    page.tree.selection_set(["now", "v0"])
    window.update()
    assert _compared(page) == ["changed"] and page._compare_from is None
