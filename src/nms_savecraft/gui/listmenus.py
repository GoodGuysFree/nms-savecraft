"""Right-click menus on the lists whose rows can be acted on
("Only where it makes sense. I don't want to see a menu that says 'Nothing to do here' greyed
out just to have a menu"). A row's menu holds what its buttons do, in their words, greyed as
they are; one that cannot be done for that row says why after its words (greyed, never
hidden: "Yes"). A list where nothing can be done has no menu."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .widgets import bind_context, popup


def column_at(tree: ttk.Treeview, x: int) -> str:
    """The id of ``tree``'s column at ``x``; "" for the tree's own column ("#0") or none."""
    col = tree.identify_column(x)
    n = int(col[1:]) if col.startswith("#") and col[1:].isdigit() else 0
    columns = tree["columns"]
    return columns[n - 1] if 0 < n <= len(columns) else ""


def pick(tree: ttk.Treeview, iid: str) -> None:
    """Select the row right-clicked, unless it is one of several selected: they all stay, as
    on the Assets, Unlocks and Saves pages."""
    if iid not in tree.selection():
        tree.selection_set(iid)
    tree.focus(iid)


def menu_of(widget: tk.Misc) -> tk.Menu:
    """``widget``'s one menu, emptied to be filled again (a new one a click,
    never let go)."""
    menu = getattr(widget, "_row_menu", None)
    if menu is None:
        menu = widget._row_menu = tk.Menu(widget, tearoff=False)
    menu.delete(0, "end")
    return menu


def entry(menu: tk.Menu, label: str, command, ok: bool = True, why: str = "") -> None:
    """An entry in its button's words, greyed when not ``ok``, then saying ``why`` when there
    is a reason to tell (none while the game runs: the banner tells it)."""
    menu.add_command(label=f"{label}: {why}" if why and not ok else label, command=command,
                     state="normal" if ok else "disabled")


def sort_entry(menu: tk.Menu, tree: ttk.Treeview, column: str, heading: str) -> None:
    """Sort by ``column`` (its ``heading``), as a click on its heading sorts, after a line."""
    sorter = tree.sorter
    down, mode = sorter.following(column)
    word = sorter.word(column, mode)
    if menu.index("end") is not None:
        menu.add_separator()
    menu.add_command(label=f"Sort by {heading}{' ' + word if word else ''} "
                           f"({'descending' if down else 'ascending'})",
                     command=lambda: sorter.by(column))


def show(menu: tk.Menu | None, x_root: int, y_root: int) -> None:
    """Show ``menu`` there, when it has an entry."""
    if menu is None or menu.index("end") is None:
        return
    try:
        popup(menu, x_root, y_root)
    finally:
        menu.grab_release()


def on_right(widget: tk.Misc, menu_for) -> None:
    """A right-click on a row of the list ``widget`` shows ``menu_for(iid)`` (None: no menu);
    off its rows, none."""
    def clicked(e) -> None:
        iid = widget.identify_row(e.y)
        if iid and widget.exists(iid):
            show(menu_for(iid), e.x_root, e.y_root)
    bind_context(widget, clicked, add="+")
