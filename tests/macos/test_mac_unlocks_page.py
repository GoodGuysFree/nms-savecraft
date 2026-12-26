"""tests/test_unlocks_page.py on a Mac (the macOS suite, tests/macos/conftest.py): Tk 9 (the
Python a source run uses on a Mac) gives ttk::treeview::SelectOp the cell clicked as well."""
from __future__ import annotations

from .. import test_unlocks_page as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_one_kind_is_picked_at_a_time")


def test_one_kind_is_picked_at_a_time(page):
    """Ctrl+click picked a second kind, both highlighted, the rows the first's."""
    main._pick(page, "season")
    # what Ctrl+click does once it found the row clicked (Tk's ttk/treeview.tcl)
    cell = ("",) if str(page.kinds.tk.call("info", "patchlevel")).startswith("9") else ()
    page.kinds.tk.call("ttk::treeview::SelectOp", page.kinds, "glyphs", *cell, "toggle")
    page.update()
    assert page.kinds.selection() == ("glyphs",) == (page.kind,)
    assert {page.tree.set(i, "kind") for i in page.tree.get_children()} == {"Portal glyphs"}
