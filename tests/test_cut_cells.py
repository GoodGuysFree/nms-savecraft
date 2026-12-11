"""A cell cut short by its column's width ends in "…" (a tester's note: on Assets a group's
count "(25)" after the save's name was cut off with no sign). The list shows the cut text;
everything the code reads back is the whole text. Made-up rows only."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import pytest

from nms_savecraft.gui import theme, widgets

LONG = "A very long name of a starship that the column cuts short (25)"


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    r.geometry("300x300+0+0")              # two columns, each narrower than LONG
    theme.apply(r, "light")
    yield r
    r.destroy()


def _table(root, rows=((LONG, "S1"), ("Short", "S2"))):
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 100), ("where", "Save", 100)])
    iids = [tree.insert("", "end", values=row) for row in rows]
    frame.pack(fill="both", expand=True)
    root.update()
    return tree, iids


def _held(tree, iid, k=0):
    """What the list itself holds (and shows) in the cell."""
    return tree.text_fit._item(iid, "values")[k]


def _room(tree, cid):
    return int(tree.column(cid, "width")) - widgets.CELL_TEXT_PAD


def _plain():
    return tkfont.nametofont("TkDefaultFont").measure


# --- the fitting --------------------------------------------------------------------------

def _by_letters(s: str) -> int:
    return 7 * len(s)


def test_a_text_that_fits_is_left_whole():
    assert widgets.fit_text("Short", 100, _by_letters) == "Short"
    assert widgets.fit_text("", 0, _by_letters) == ""


def test_a_text_cut_short_ends_in_an_ellipsis_within_its_room():
    shown = widgets.fit_text(LONG, 140, _by_letters)
    assert shown.endswith(widgets.ELLIPSIS)
    assert _by_letters(shown) <= 140
    assert LONG.startswith(shown[:-1])
    # as much of it as fits: its next letter would not
    after = len(shown) - 1
    while LONG[after] == " ":
        after += 1
    assert _by_letters(LONG[:after + 1] + widgets.ELLIPSIS) > 140


def test_no_space_before_the_ellipsis():
    shown = widgets.fit_text("Twelve letters and more", 7 * 8, _by_letters)
    assert shown == "Twelve" + widgets.ELLIPSIS


def test_a_cell_too_narrow_for_any_letter_shows_the_ellipsis_alone():
    assert widgets.fit_text(LONG, 3, _by_letters) == widgets.ELLIPSIS


# --- in a list ---------------------------------------------------------------------------

def test_a_cut_cell_shows_an_ellipsis_and_one_that_fits_shows_whole(root):
    tree, (long, short) = _table(root)
    held = _held(tree, long)
    assert held.endswith(widgets.ELLIPSIS) and LONG.startswith(held[:-1])
    assert _plain()(held) <= _room(tree, "name")
    assert _held(tree, short) == "Short"
    assert _held(tree, long, 1) == "S1"


def test_the_code_reads_the_whole_text_back(root):
    tree, (long, _short) = _table(root)
    assert _held(tree, long) != LONG                        # shown cut
    assert tree.item(long, "values") == (LONG, "S1")
    assert tree.item(long)["values"] == [LONG, "S1"]
    assert tree.set(long, "name") == LONG
    assert tree.set(long) == {"name": LONG, "where": "S1"}
    assert widgets.cropped(tree, long, "name")


def test_every_read_is_as_a_plain_list_gives_it(root):
    """Numbers, spaces, braces and empty cells read back as tkinter reads them from a list
    that cuts nothing."""
    rows = [(LONG + " 007", "007"), ("12345678901234567890123456789", 5), ("{a b} c" * 9, ""),
            ("Short", "x y")]
    tree, iids = _table(root, rows=rows)
    plain = ttk.Treeview(root, columns=("name", "where"))
    others = [plain.insert("", "end", values=row) for row in rows]
    assert any(tree.text_fit.cut.get(i) for i in iids)
    for iid, other in zip(iids, others):
        assert tree.item(iid, "values") == plain.item(other, "values")
        assert tree.item(iid)["values"] == plain.item(other)["values"]
        assert tree.set(iid) == plain.set(other)
        for cid in ("name", "where", "#1", "#2"):
            assert tree.set(iid, cid) == plain.set(other, cid)


def test_a_wider_column_shows_it_whole_and_a_narrower_one_cuts_it_again(root):
    """Each width the column is given (Tk shares out what is left of the list's own), the
    cell shows as much as fits it."""
    tree, (long, _short) = _table(root)
    root.geometry("1000x300")
    root.update()
    tree.column("name", width=widgets.px(tree, 700))
    root.update()
    assert _held(tree, long) == LONG
    assert long not in tree.text_fit.cut
    for width in (90, 400, 150):
        tree.column("name", width=widgets.px(tree, width))
        root.update()
        assert _held(tree, long) == widgets.fit_text(LONG, _room(tree, "name"), _plain())


def test_a_window_resize_fits_the_cells_again(root):
    tree, (long, _short) = _table(root)
    before = _held(tree, long)
    root.geometry("1400x300")
    root.update()
    after = _held(tree, long)
    assert len(after) > len(before)                         # the columns shared more room
    assert after == widgets.fit_text(LONG, _room(tree, "name"), _plain())


def test_a_row_written_again_is_fitted_again_and_read_whole(root):
    tree, (long, short) = _table(root)
    tree.item(short, values=(LONG + " too", "S2"))
    tree.set(long, "name", "Now short")
    root.update()
    assert tree.set(short, "name") == LONG + " too"
    assert _held(tree, short).endswith(widgets.ELLIPSIS)
    assert _held(tree, long) == "Now short" == tree.set(long, "name")
    assert long not in tree.text_fit.cut


def test_sorting_sorts_by_the_whole_text(root):
    """Two names the cut leaves alike sort by what follows."""
    stem = "The same long beginning of two names, cut off before "
    tree, (b, a) = _table(root, rows=((stem + "B", "S1"), (stem + "A", "S2")))
    assert _held(tree, a) == _held(tree, b)
    widgets.make_sortable(tree).by("name")
    assert list(tree.get_children()) == [a, b]


def test_only_the_rows_near_the_view_are_fitted(root):
    """Thousands of rows: those in view, and a view's worth above and below, no more."""
    tree, iids = _table(root, rows=[(f"{n} {LONG}", f"S{n}") for n in range(3000)])
    fit = tree.text_fit
    assert _held(tree, iids[0]).endswith(widgets.ELLIPSIS)
    assert len(fit.done) < 100
    assert iids[-1] not in fit.done
    tree.yview_moveto(1.0)
    root.update()
    assert _held(tree, iids[-1]).endswith(widgets.ELLIPSIS)
    assert tree.item(iids[-1], "values")[0] == f"2999 {LONG}"


def test_a_row_in_bold_is_fitted_in_bold(root):
    """Assets' group rows are bold."""
    tree, (long, _short) = _table(root)
    bold = tkfont.Font(root, family=tkfont.nametofont("TkDefaultFont").cget("family"),
                       size=tkfont.nametofont("TkDefaultFont").cget("size"), weight="bold")
    tree.tag_configure("group", font=bold)
    tree.item(long, tags=("group",))
    root.update()
    held = _held(tree, long)
    assert held.endswith(widgets.ELLIPSIS)
    assert bold.measure(held) <= _room(tree, "name")


def test_a_larger_text_size_fits_the_cells_again(root):
    tree, (long, _short) = _table(root)
    before = _held(tree, long)
    font = tkfont.nametofont("TkDefaultFont")
    size = font.cget("size")
    try:
        widgets.refit_texts()
        font.configure(size=(abs(size) + 6) * (-1 if size < 0 else 1))
        root.update()
        after = _held(tree, long)
        assert len(after) < len(before)
        assert font.measure(after) <= _room(tree, "name")
    finally:
        font.configure(size=size)


def test_the_tree_s_own_column_ends_in_an_ellipsis_too(root):
    """The Raw view's names, in the tree's own column (indent and all)."""
    tree = ttk.Treeview(root, columns=("value",), show="tree headings")
    tree.column("#0", width=widgets.px(tree, 120), stretch=False)
    tree.pack(fill="both", expand=True)
    widgets.fits_text(tree)
    top = tree.insert("", "end", text="Top", values=("1",), open=True)
    child = tree.insert(top, "end", text=LONG, values=("2",))
    root.update()
    held = tree.text_fit._item(child, "text")
    assert held.endswith(widgets.ELLIPSIS)
    box = tree.bbox(child, "#0")
    assert _plain()(held) <= box[2] - tree.text_fit.item_pad
    assert tree.item(child, "text") == LONG
    assert tree.item(child)["text"] == LONG
    assert tree.text_fit._item(top, "text") == "Top"


def test_a_cut_cell_s_tip_is_its_whole_text(root):
    tree, (long, short) = _table(root)
    fit = tree.text_fit
    assert fit.tip(long, "name") == LONG
    assert fit.tip(short, "name") == ""
    assert fit.tip(long, "where") == ""
    # a column with its own tooltip keeps it: no second one
    widgets.cell_tips(tree, "name", lambda iid: "its own")
    assert fit.tip(long, "name") == ""


def test_rows_deleted_leave_nothing_behind(root):
    tree, (long, short) = _table(root)
    tree.delete(long)
    assert long not in tree.text_fit.cut and long not in tree.text_fit.done
    tree.delete(*tree.get_children())
    assert not tree.text_fit.cut and not tree.text_fit.done


def _raw_view(root):
    """As the Raw view's list: its own Treeview (no scrolled_tree), whose names and values
    columns stretch with the window."""
    tree = ttk.Treeview(root, columns=("value", "kind"), show="tree headings")
    for cid, width, stretch in (("#0", 120, True), ("value", 120, True), ("kind", 60, False)):
        tree.column(cid, width=widgets.px(tree, width), stretch=stretch)
    tree.pack(fill="both", expand=True)
    widgets.fits_text(tree)
    iid = tree.insert("", "end", text=LONG, values=(LONG, "string"))
    root.update()
    return tree, iid


def test_a_list_resized_is_fitted_to_the_widths_tk_gives_its_columns(root):
    """On a resize Tk gives the stretching columns their widths when it lays
    the list out again, after the window's <Configure>; the Raw view's were fitted to the
    widths before (no scroll, no column() call came after to fit them again)."""
    tree, iid = _raw_view(root)
    fit = tree.text_fit
    narrow = fit._item(iid, "values")[0]
    assert narrow.endswith(widgets.ELLIPSIS)
    root.geometry("1400x300")
    root.update()
    assert int(tree.column("value", "width")) - widgets.CELL_TEXT_PAD > _plain()(LONG)
    assert fit._item(iid, "values")[0] == LONG
    assert fit._item(iid, "text") == LONG
    root.geometry("300x300")
    root.update()
    held = fit._item(iid, "values")[0]
    assert held == widgets.fit_text(LONG, _room(tree, "value"), _plain())
    assert held.endswith(widgets.ELLIPSIS)


def test_a_row_taken_out_of_the_list_keeps_its_whole_text(root):
    """A row detached (out of the list, not deleted) is read whole, also after
    every other row went."""
    tree, (long, short) = _table(root)
    assert _held(tree, long).endswith(widgets.ELLIPSIS)
    tree.detach(long)
    tree.delete(short)
    assert tree.item(long, "values") == (LONG, "S1")
    tree.reattach(long, "", "end")
    root.update()
    assert tree.set(long, "name") == LONG
    assert _held(tree, long).endswith(widgets.ELLIPSIS)


def test_new_columns_leave_every_cell_whole(root):
    """The list's columns changed: its values mean other columns, so each cut
    cell is put back whole, in the list too, before they are fitted again."""
    tree, (long, _short) = _table(root)
    assert _held(tree, long).endswith(widgets.ELLIPSIS)
    tree.configure(columns=("name", "where", "more"))
    assert tree.item(long, "values") == (LONG, "S1")
    assert _held(tree, long) == LONG
