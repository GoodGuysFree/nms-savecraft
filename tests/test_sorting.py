"""Sorting a table: the sorted column's heading shows an arrow for the
direction (none on the others); the galaxy column sorts four ways, by number and by name,
each up and down; a galaxy is shown as "<number>-<name>" ("1-Euclid")."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft import present
from nms_savecraft.gui import widgets

from .test_gui import app, world  # noqa: F401  (the fixtures)
from .test_present import data  # noqa: F401  (the fixture)

UP, DOWN = widgets.SORT_UP, widgets.SORT_DOWN


@pytest.fixture
def tree(app):                          # a list in a window of its own, on the app's Tk
    root = tk.Toplevel(app)
    t = ttk.Treeview(root, columns=("name", "galaxy"), show="headings")
    t.heading("name", text="Name")
    t.heading("galaxy", text="Galaxy")
    for name, galaxy in [("Kiwi", "10-Budullangr"), ("Apple", "2-Hilbert Dimension"),
                         ("Mango", "1-Euclid"), ("Banana", "")]:
        t.insert("", "end", values=(name, galaxy))
    yield t
    root.destroy()


def column(t, col):
    return [t.set(k, col) for k in t.get_children("")]


def headings(t):
    return [t.heading(c, "text") for c in t["columns"]]


def test_the_sorted_column_s_heading_shows_its_direction_and_no_other_does(tree):
    s = widgets.make_sortable(tree)
    assert headings(tree) == ["Name", "Galaxy"]                     # nothing sorted: no arrow
    s.by("name")
    assert headings(tree) == [f"Name {UP}", "Galaxy"]
    assert column(tree, "name") == ["Apple", "Banana", "Kiwi", "Mango"]
    s.by("name")
    assert headings(tree) == [f"Name {DOWN}", "Galaxy"]
    assert column(tree, "name") == ["Mango", "Kiwi", "Banana", "Apple"]
    s.by("name")
    assert headings(tree) == [f"Name {UP}", "Galaxy"]               # a plain column: two ways


def test_the_galaxy_column_sorts_by_number_and_by_name_each_both_ways(tree):
    s = widgets.make_sortable(tree, modes={"galaxy": widgets.GALAXY_SORTS})
    seen = []
    for _ in range(5):
        s.by("galaxy")
        seen.append((headings(tree)[1], column(tree, "galaxy")))
    nums = ["1-Euclid", "2-Hilbert Dimension", "10-Budullangr", ""]
    names = ["10-Budullangr", "1-Euclid", "2-Hilbert Dimension", ""]
    assert seen[0] == (f"Galaxy # {UP}", nums)                      # 2 before 10, as numbers
    assert seen[1] == (f"Galaxy # {DOWN}", nums[::-1])
    assert seen[2] == (f"Galaxy A-Z {UP}", names)
    assert seen[3] == (f"Galaxy A-Z {DOWN}", names[::-1])
    assert seen[4] == seen[0]                                       # and round again
    kiwi = next(k for k in tree.get_children("") if tree.set(k, "name") == "Kiwi")
    tree.set(kiwi, "galaxy", "3-Calypso")
    s.restore(("galaxy", False, 1))                                 # by name, up
    assert headings(tree)[1] == f"Galaxy A-Z {UP}"
    s.again()
    assert column(tree, "galaxy")[:2] == ["3-Calypso", "1-Euclid"]
    assert s.state() == ("galaxy", False, 1)


def test_a_galaxy_is_shown_as_its_number_and_its_name(data):  # noqa: F811
    assert present.galaxy_text(data, 0) == "1-Euclid"
    assert present.galaxy_text(data, 18) == "19"                    # no name in this data set
    assert present.galaxy_text(None, 2) == "3"
    assert present.galaxy_text(data, None) == ""
