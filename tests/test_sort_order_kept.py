"""Clear sort, and a double-click on a heading (which fits its column), put a
list's rows back where they were: in the order the page put them, a row it put among the others
too (Assets puts the struck-out row of a removal not applied yet where the asset stood), not
merely in the order they were put in. Made-up rows only."""
from __future__ import annotations

import tkinter as tk

import pytest

from nms_savecraft.gui import widgets


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.geometry("700x300+0+0")
    yield r
    r.destroy()


def _sorted_list(root):
    """As Assets fills a group: its rows, then a struck-out one put back where it stood (the
    second place), the sorter made before the rows."""
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 200), ("where", "Save", 100)],
                                        show_tree=True)
    sorter = widgets.make_sortable(tree)
    frame.pack(fill="both", expand=True)
    _fill(tree)
    root.update()
    return tree, sorter


def _fill(tree):
    group = tree.insert("", "end", iid="group", values=("Saves (4)",), open=True)
    for iid, name in (("c1", "Delta"), ("c2", "Bravo"), ("c3", "Charlie")):
        tree.insert(group, "end", iid=iid, values=(name, "S1"))
    tree.insert(group, 1, iid="gone", values=("Alpha", "S1"))        # where it stood


def _rows(tree):
    return list(tree.get_children("group"))


AS_PUT = ["c1", "gone", "c2", "c3"]


def _double_click(tree, at):
    """On the Name heading."""
    x = int(tree.column("#0", "width")) + 30
    for t in (at, at + 100):
        tree.event_generate("<ButtonPress-1>", x=x, y=5, time=t)
        tree.event_generate("<ButtonRelease-1>", x=x, y=5, time=t + 5)
        tree.update()


def test_clear_sort_puts_the_rows_where_the_page_put_them(root):
    tree, sorter = _sorted_list(root)
    assert _rows(tree) == AS_PUT
    sorter.by("name")
    assert _rows(tree) == ["gone", "c2", "c3", "c1"]
    assert sorter.clear()
    assert _rows(tree) == AS_PUT


def test_clear_sort_after_the_list_was_filled_again_while_sorted(root):
    """Filled again while sorted (a change held, a read): the new rows sort, and Clear sort
    puts them where the page put them this time."""
    tree, sorter = _sorted_list(root)
    sorter.by("name")
    tree.delete(*tree.get_children())
    _fill(tree)
    sorter.again()
    assert _rows(tree) == ["gone", "c2", "c3", "c1"]
    sorter.clear()
    assert _rows(tree) == AS_PUT


def test_a_double_click_on_a_heading_of_a_list_not_sorted_leaves_every_row_in_place(root):
    """Its first click sorted, and putting that back moved the struck-out row
    to its group's end."""
    tree, sorter = _sorted_list(root)
    _double_click(tree, 5000)
    assert sorter.state() == (None, False, 0)
    assert _rows(tree) == AS_PUT
    assert "name" in tree.fitted


def test_a_double_click_on_a_heading_of_a_sorted_list_leaves_every_row_in_place(root):
    """Rows alike in the sorted column stay in the order they had, not in the order a sort
    again from the first click's would give them."""
    tree, sorter = _sorted_list(root)
    sorter.by("where")                      # all in S1: the order the page put them in
    before = _rows(tree)
    _double_click(tree, 7000)
    assert sorter.state() == ("where", False, 0)
    assert _rows(tree) == before
