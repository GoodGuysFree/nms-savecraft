"""Small building blocks shared by the prototype's pages."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class Card(ttk.Frame):
    """A titled white panel."""

    def __init__(self, master, app, title: str = "", **kw):
        super().__init__(master, style="Card.TFrame", padding=12, **kw)
        if title:
            ttk.Label(self, text=title, style="Card.TLabel", font=app.f["h2"]).pack(anchor="w", pady=(0, 6))


def scrolled_tree(master, columns: list[tuple[str, str, int]], show_tree: bool = False, height: int = 10):
    """A Treeview with a vertical scrollbar. ``columns`` = (id, heading, width)."""
    frame = ttk.Frame(master)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns],
                        show=("tree headings" if show_tree else "headings"), height=height)
    for cid, heading, width in columns:
        tree.heading(cid, text=heading)
        tree.column(cid, width=width, stretch=cid == columns[0][0], anchor="w")
    if show_tree:
        tree.column("#0", width=28, stretch=False)
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return frame, tree


def make_sortable(tree: ttk.Treeview) -> None:
    """Clicking a heading sorts by that column (numbers as numbers), again to reverse."""
    state = {"col": None, "rev": False}

    def key(v: str):
        s = v.replace(",", "").replace("+", "").split(" ")[0]
        try:
            return (0, float(s))
        except ValueError:
            return (1, v.lower())

    def sort(col: str) -> None:
        state["rev"] = not state["rev"] if state["col"] == col else False
        state["col"] = col
        for parent in ("", *tree.get_children("")):
            kids = list(tree.get_children(parent))
            kids.sort(key=lambda k: key(str(tree.set(k, col))), reverse=state["rev"])
            for i, k in enumerate(kids):
                tree.move(k, parent, i)

    for col in tree["columns"]:
        tree.heading(col, command=lambda c=col: sort(c))


def later_banner(master, text: str) -> ttk.Label:
    return ttk.Label(master, text=text, style="Later.TLabel")


class ToggleChip(ttk.Checkbutton):
    def __init__(self, master, text: str, var: tk.BooleanVar, command=None):
        super().__init__(master, text=text, variable=var, command=command)
