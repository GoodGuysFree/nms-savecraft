"""The Saves page's Game version column sorts by release ('before 7.03' used to sort
above 7.14). "before 7.03"
comes just below 7.03 and "after 7.14" just above 7.14; a version the data does not place, or
none, comes last."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft.gui import widgets


def test_releases_sort_by_number_with_before_and_after_beside_their_release():
    values = ["7.14", "before 7.03", "", "7.03", "after 7.14", "7.10", "version 4720"]
    assert sorted(values, key=widgets._release) == [
        "before 7.03", "7.03", "7.10", "7.14", "after 7.14", "", "version 4720"]


def test_7_3_would_sort_below_7_13_as_a_release_does():
    assert widgets._release("7.3") < widgets._release("7.13")


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    r.withdraw()
    yield r
    r.destroy()


def test_the_saves_page_sorts_its_game_version_column_by_release(root):
    tree = ttk.Treeview(root, columns=("version",), show="headings")
    for v in ("7.14", "before 7.03", "7.03"):
        tree.insert("", "end", values=(v,))
    sorter = widgets.make_sortable(tree, modes={"version": widgets.RELEASE_SORTS})
    sorter.by("version")
    assert [tree.set(k, "version") for k in tree.get_children()] == ["before 7.03", "7.03", "7.14"]
    sorter.by("version")
    assert [tree.set(k, "version") for k in tree.get_children()] == ["7.14", "7.03", "before 7.03"]
    assert tree.heading("version", "text").endswith(widgets.SORT_DOWN)


def test_the_saves_page_uses_it():
    import inspect
    from nms_savecraft.gui import pages_other
    assert 'modes={"version": RELEASE_SORTS}' in inspect.getsource(pages_other)
