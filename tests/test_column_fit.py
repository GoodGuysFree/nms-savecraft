"""Double-clicking the divider between two column headings fits the column on its left to its
widest cell, the heading included: never wider than the table leaves room for, and kept when the
window is resized. A double-click there opens nothing. Made-up rows only."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import pytest

from nms_savecraft.gui import widgets

LONG = "A very long name of a starship that the column cuts short"


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    r.geometry("900x300+0+0")
    yield r
    r.destroy()


def _table(root, rows=(("Short", "S1"), (LONG, "S2"))):
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 100), ("where", "Save", 100)])
    for row in rows:
        tree.insert("", "end", values=row)
    frame.pack(fill="both", expand=True)
    root.update()
    return tree


def _divider_x(tree, cid):
    """The x of the divider on ``cid``'s right, as the heading shows it."""
    x = 0
    for c in tree["columns"]:
        x += int(tree.column(c, "width"))
        if c == cid:
            return x - 1
    raise AssertionError(cid)


def _heading_y(tree):
    return 5


def test_the_divider_is_where_the_heading_says(root):
    tree = _table(root)
    assert tree.identify_region(_divider_x(tree, "name"), _heading_y(tree)) == "separator"


def test_a_double_click_on_the_divider_fits_the_column_to_its_widest_cell(root):
    tree = _table(root)
    cell = tkfont.nametofont("TkDefaultFont")
    wanted = cell.measure(LONG)
    got = tree.fit_divider(_divider_x(tree, "name"), _heading_y(tree))
    root.update()
    width = int(tree.column("name", "width"))
    assert got == "break"                                   # nothing else runs on it
    assert wanted < width <= wanted + widgets.px(tree, 24)
    assert tree.fitted == {"name": width}


def test_the_fit_is_kept_when_the_window_is_resized(root):
    tree = _table(root)
    tree.fit_divider(_divider_x(tree, "name"), _heading_y(tree))
    root.update()
    fitted = int(tree.column("name", "width"))
    root.geometry("1000x300")
    root.update()
    tree.refit()
    assert int(tree.column("name", "width")) == fitted
    # the other columns share what is left
    assert int(tree.column("where", "width")) >= widgets.px(tree, 30)


def test_a_column_is_never_fitted_wider_than_the_list_s_view(root):
    tree = _table(root, rows=(("x" * 400, "S1"),))
    tree.fit_divider(_divider_x(tree, "name"), _heading_y(tree))
    root.update()
    assert int(tree.column("name", "width")) <= tree.winfo_width()


def test_a_narrower_fit_too(root):
    """A column wider than what it holds is fitted down to it."""
    tree = _table(root, rows=(("Short", "S1"),))
    before = int(tree.column("name", "width"))
    tree.fit_divider(_divider_x(tree, "name"), _heading_y(tree))
    root.update()
    assert int(tree.column("name", "width")) < before


def test_a_double_click_on_a_row_is_left_to_the_table(root):
    tree = _table(root)
    row_y = tree.bbox(tree.get_children()[0])[1] + 2
    assert tree.fit_divider(20, row_y) is None              # a row: the page opens it
    assert getattr(tree, "fitted", {}) == {}


def _click(tree, x, y, at):
    """A click at ``x``, ``y`` at the time ``at`` (ms): two within Tk's double-click time make
    a double-click, however long the test takes between them."""
    tree.event_generate("<ButtonPress-1>", x=x, y=y, time=at)
    tree.event_generate("<ButtonRelease-1>", x=x, y=y, time=at + 5)
    tree.update()                       # a heading's click sorts once Tk is idle


def test_a_double_click_anywhere_on_a_heading_fits_its_column(root):
    """A double-click anywhere in a column heading fits that column."""
    tree = _table(root)
    cell = tkfont.nametofont("TkDefaultFont")
    _click(tree, 20, _heading_y(tree), 1000)
    _click(tree, 20, _heading_y(tree), 1100)
    width = int(tree.column("name", "width"))
    assert cell.measure(LONG) < width <= cell.measure(LONG) + widgets.px(tree, 24)
    assert tree.fitted == {"name": width}


def test_a_double_click_on_a_heading_leaves_the_sort_as_it_was(root):
    """Its first click sorts (a click on a heading always does); the second puts the sort back
    as it was before the first: a double-click fits and sorts nothing."""
    tree = _table(root, rows=())
    sorter = widgets.make_sortable(tree)                    # as a page: before its rows
    came = [tree.insert("", "end", values=row)
            for row in (("Beta", "S2"), ("Alpha", "S3"), ("Gamma", "S1"))]
    root.update()
    _click(tree, 20, _heading_y(tree), 2000)
    assert sorter.state() == ("name", False, 0)             # a single click sorts
    assert list(tree.get_children()) != came
    _click(tree, 20, _heading_y(tree), 2100)
    assert sorter.state() == (None, False, 0)
    assert list(tree.get_children()) == came
    assert "name" in tree.fitted
    # sorted before: a double-click keeps that sort
    sorter.by("where")
    by_save = list(tree.get_children())
    assert by_save != came
    _click(tree, 20, _heading_y(tree), 9000)
    _click(tree, 20, _heading_y(tree), 9100)
    assert sorter.state() == ("where", False, 0)
    assert list(tree.get_children()) == by_save


def test_a_double_click_on_a_heading_opens_nothing(root):
    """A page's own double-click (open the row selected) does not run on a heading."""
    tree = _table(root)
    opened = []
    tree.bind("<Double-1>", lambda e: opened.append(e))
    tree.selection_set(tree.get_children()[0])
    _click(tree, 20, _heading_y(tree), 3000)
    _click(tree, 20, _heading_y(tree), 3100)
    assert opened == []


def test_a_real_double_click_on_the_divider_fits(root):
    """As the mouse does it: press, release, press, release (a tester's note, 2026-12-06: the
    fit seemed not to work)."""
    tree = _three(root)
    x = _divider_x(tree, "name")
    _click(tree, x, 5, 4000)
    _click(tree, x, 5, 4100)
    cell = tkfont.nametofont("TkDefaultFont")
    width = int(tree.column("name", "width"))
    assert cell.measure(LONG) < width <= cell.measure(LONG) + widgets.px(tree, 24)
    assert tree.fitted == {"name": width}


def test_a_fit_measures_a_bold_row_in_bold(root):
    """An Assets group's row is bold: its count "(25)" was left cut off by a fit that measured
    it in the plain font (a tester's note, 2026-12-06)."""
    tree = _table(root, rows=(("Short", "S1"),))
    plain = tkfont.nametofont("TkDefaultFont")
    bold = tkfont.Font(root, family=plain.cget("family"), size=plain.cget("size"), weight="bold")
    tree.tag_configure("group", font=bold)
    group = "A save with a long name  (25)"
    tree.insert("", "end", values=(group,), tags=("group",))
    tree.fit_divider(_divider_x(tree, "name"), _heading_y(tree))
    root.update()
    assert int(tree.column("name", "width")) > bold.measure(group) + 5


def test_the_fit_comes_before_the_table_s_own_double_click(root):
    """A page binds <Double-1> to open the row selected: the fit's binding runs first and
    stops it on a divider."""
    tree = _table(root)
    assert tree.bindtags()[0] == widgets.FIT_TAG


def _three(root):
    """As the Assets page: Name, (!), Save."""
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 170), ("loads", "(!)", 95),
                                               ("where", "Save", 190)])
    for row in ((LONG, "L", "S1"), ("Short", "LRO", "S2")):
        tree.insert("", "end", values=row)
    frame.pack(fill="both", expand=True)
    root.update()
    return tree


def _widths(tree):
    return {c: int(tree.column(c, "width")) for c in tree["columns"]}


def test_a_fit_changes_only_its_column(root):
    """Double-clicking the divider right of the (!) used to change the Name column's size.
    Only the column fitted changes: the columns on its right keep their widths and move."""
    tree = _three(root)
    before = _widths(tree)
    tree.fit_divider(_divider_x(tree, "loads"), 5)
    root.update()
    after = _widths(tree)
    assert after["name"] == before["name"] and after["where"] == before["where"]
    assert after["loads"] != before["loads"]


def test_a_width_dragged_after_a_fit_is_kept_by_the_next_fit(root):
    """Any double-click used to bring the Name column back to its widest: Name fitted, then dragged
    narrower, came back at its fitted width on the next fit."""
    tree = _three(root)
    tree.fit_divider(_divider_x(tree, "name"), 5)          # Name to its widest
    root.update()
    tree.pressed(_divider_x(tree, "name"), 5)              # a drag of Name's divider
    tree.column("name", width=150)
    tree.column("where", width=int(tree.column("where", "width")) + 100)
    tree.released()
    root.update()
    tree.fit_divider(_divider_x(tree, "loads"), 5)         # another column fitted
    root.update()
    assert int(tree.column("name", "width")) == 150
    assert "name" not in tree.fitted


def test_the_clicks_of_a_double_click_are_no_drag(root):
    tree = _three(root)
    x = _divider_x(tree, "name")
    tree.pressed(x, 5)                                      # the first click
    tree.released()
    root.update()
    tree.fit_divider(x, 5)                                  # the second: the fit
    fitted = int(tree.column("name", "width"))
    tree.released()
    root.update()
    assert tree.fitted == {"name": fitted}


def test_a_window_resize_keeps_the_layout_the_user_made(root):
    """A dragged width is kept in proportion when the window is resized, not reset."""
    tree = _three(root)
    tree.pressed(_divider_x(tree, "name"), 5)
    tree.column("name", width=120)
    tree.column("where", width=int(tree.column("where", "width")) + 300)
    tree.released()
    root.update()
    before = _widths(tree)
    root.geometry("1200x300")
    root.update()
    tree.refit()
    after = _widths(tree)
    assert abs(after["name"] / after["where"] - before["name"] / before["where"]) < 0.03


def test_a_tree_s_first_column_fits_too(root):
    """The Raw view's tree (its own Treeview): the names column, indent and all."""
    tree = ttk.Treeview(root, columns=("value",), show="tree headings")
    tree.insert("", "end", text=LONG, values=("1",))
    tree.pack(fill="both", expand=True)
    widgets.fits_columns(tree)
    root.update()
    x = int(tree.column("#0", "width")) - 1
    assert tree.identify_region(x, 5) == "separator"
    assert tree.fit_divider(x, 5) == "break"
    root.update()
    assert int(tree.column("#0", "width")) > tkfont.nametofont("TkDefaultFont").measure(LONG)


# --- a drag pushes the columns on its right, a fit near the divider ----------------------------

def _edge(tree, cid):
    """Where Tk draws the divider right of ``cid``'s heading now (its own count)."""
    x = widgets._area_left(tree) - widgets._x_offset(tree)
    for c in tree["columns"]:
        x += int(tree.column(c, "width"))
        if c == cid:
            return x
    raise AssertionError(cid)


def _drag(tree, x0, dx, at=20000):
    """A divider dragged as the mouse does it: pressed at ``x0``, moved ``dx``, let go."""
    y = _heading_y(tree)
    tree.event_generate("<Motion>", x=x0, y=y)
    tree.event_generate("<ButtonPress-1>", x=x0, y=y, time=at)
    tree.event_generate("<B1-Motion>", x=x0 + dx // 2, y=y)
    tree.event_generate("<B1-Motion>", x=x0 + dx, y=y)
    tree.event_generate("<ButtonRelease-1>", x=x0 + dx, y=y, time=at + 300)
    tree.update()


def test_a_drag_widens_its_column_and_pushes_the_others_right(root):
    """A tester's note: "dragging a column's right edge should push the
    columns right, not shrink the next one". The list scrolls sideways once wider than its
    view."""
    tree = _three(root)
    before = _widths(tree)
    _drag(tree, _divider_x(tree, "name"), 120)
    after = _widths(tree)
    assert abs(after["name"] - (before["name"] + 120)) <= 1
    assert after["loads"] == before["loads"] and after["where"] == before["where"]
    assert tree.side_bar.winfo_manager() == "pack"          # wider than the view: scrolls
    root.geometry("1100x300")                               # a wider window shares nothing out
    root.update()
    assert _widths(tree) == after


def test_a_drag_narrows_its_column_only(root):
    tree = _three(root)
    before = _widths(tree)
    _drag(tree, _divider_x(tree, "name"), -80)
    after = _widths(tree)
    assert abs(after["name"] - (before["name"] - 80)) <= 1
    assert after["loads"] == before["loads"] and after["where"] == before["where"]
    assert not tree.side_bar.winfo_manager()                # it fits: no bar


def test_a_drag_never_makes_a_column_narrower_than_30(root):
    tree = _three(root)
    _drag(tree, _divider_x(tree, "loads"), -400)
    assert int(tree.column("loads", "width")) >= widgets.px(tree, 30)


def test_a_press_by_a_divider_drags_and_sorts_nothing(root):
    """A press a few pixels beside the divider (past Tk's own four, which a mouse at a larger
    text scale hardly hits) drags it; the heading it is on is not sorted."""
    tree = _three(root)
    sorter = widgets.make_sortable(tree)
    near = _edge(tree, "name") + widgets.px(tree, 5)
    assert tree.identify_region(near, _heading_y(tree)) == "heading"     # not Tk's divider
    before = _widths(tree)
    _drag(tree, near, 60)
    assert sorter.state() == (None, False, 0)
    assert abs(_widths(tree)["name"] - (before["name"] + 60)) <= 1


def test_a_double_click_by_a_divider_fits_the_column_left_of_it(root):
    """A tester's note: a double-click on a heading's divider "did not fit the
    column for him": a few pixels right of it, it fitted the column on its right."""
    tree = _three(root)
    for side in (+1, -1):
        tree.fitted.clear()
        x = _edge(tree, "name") + side * widgets.px(tree, 5)
        assert tree.fit_divider(x, _heading_y(tree)) == "break"
        root.update()
        assert list(tree.fitted) == ["name"]
        cell = tkfont.nametofont("TkDefaultFont")
        assert cell.measure(LONG) < int(tree.column("name", "width"))


def test_the_pointer_shows_the_divider_where_a_drag_takes_it(root):
    tree = _three(root)
    near = _edge(tree, "name") + widgets.px(tree, 5)
    tree.event_generate("<Motion>", x=near, y=_heading_y(tree))
    assert str(tree.cget("cursor")) == widgets._resize_pointer(tree)
    tree.event_generate("<Motion>", x=40, y=_heading_y(tree))
    assert str(tree.cget("cursor")) in ("", "arrow")


def test_a_list_scrolled_sideways_drags_and_fits_by_what_it_shows(root):
    tree = _three(root)
    _drag(tree, _divider_x(tree, "name"), 300)              # wider than the view
    tree.xview_moveto(1.0)
    root.update()
    assert widgets._x_offset(tree) > 0
    x = _edge(tree, "loads")
    before = _widths(tree)
    _drag(tree, x, 40, at=30000)
    assert abs(_widths(tree)["loads"] - (before["loads"] + 40)) <= 1
