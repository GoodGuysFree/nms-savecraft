"""The raw view window (DESIGN S30): a save's JSON as held when it opens, read only, with the
game data's field names; members are read when their row opens, a page at a time. Find a
name or a value, copy a path or a value. Nothing here writes, so it opens while the game
runs too. Ownership data shows only as hidden (:mod:`..rawview`)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, rawview, writer
from ..saveindex import Place
from . import messagebox
from . import actions, listmenus
from .widgets import (centre_over, closes_on_escape, copies_rows, fits_columns, fits_text, px,
                      scrolls_sideways, bind_letters, wrap_to)


def to_clipboard(widget: tk.Misc, text: str) -> None:
    widget.clipboard_clear()
    widget.clipboard_append(text)


def open_view(app, place: Place, title: str) -> RawView | None:
    """Read the save at ``place`` as held (off the Tk thread) and show it; None when it
    cannot be read now."""
    if actions._working(app):
        return None
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...", lambda: writer.root_seen(store, place))
    except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
        messagebox.showinfo("Raw view",
                            f"That save cannot be read now: {actions.why(exc)}",
                            parent=app)
        return None
    snap = app.snapshot
    return RawView(app, root, rawview.names_of(snap.data if snap is not None else None), title)


class RawView:
    def __init__(self, app, root: dict, names: rawview.Names, title: str) -> None:
        self.app, self.root, self.names = app, root, names
        self.rows: dict[str, rawview.Row] = {}
        self.iids: dict[tuple, str] = {}
        self._made = 0
        win = self.win = tk.Toplevel(app)
        win.title(messagebox.window_title(f"Raw view - {title}"))
        win.configure(background=app.p["bg"])
        win.transient(app)
        frm = ttk.Frame(win, padding=14)
        frm.pack(fill="both", expand=True)
        bar = ttk.Frame(frm)
        bar.pack(fill="x")
        ttk.Label(bar, text="Find").pack(side="left")
        self.query = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.query, width=32)
        entry.pack(side="left", padx=6)
        entry.bind("<Return>", lambda e: self.next())
        self.next_btn = ttk.Button(bar, text="Next", command=self.next)
        self.next_btn.pack(side="left")
        self.prev_btn = ttk.Button(bar, text="Previous", command=self.previous)
        self.prev_btn.pack(side="left", padx=6)
        self.copy_value_btn = ttk.Button(bar, text="Copy value", command=self.copy_value)
        self.copy_value_btn.pack(side="right")
        self.copy_path_btn = ttk.Button(bar, text="Copy path", command=self.copy_path)
        self.copy_path_btn.pack(side="right", padx=6)
        self.query.trace_add("write", lambda *_: self._buttons())

        body = ttk.Frame(frm)
        body.pack(fill="both", expand=True, pady=8)
        tree = self.tree = ttk.Treeview(body, columns=("value", "kind"), show="tree headings",
                                        height=24, selectmode="browse")
        for cid, heading, width, stretch in (("#0", "Name", 320, True), ("value", "Value", 440, True),
                                             ("kind", "Kind", 80, False)):
            tree.heading(cid, text=heading, anchor="w")
            tree.column(cid, width=px(tree, width), minwidth=px(tree, 40), stretch=stretch)
        scroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        scrolls_sideways(tree, body)   # its columns widened past it
        fits_columns(tree)             # a double-click on a divider fits its column
        fits_text(tree)                # a name or a value cut short ends in "…"
        tree.bind("<<TreeviewOpen>>", lambda e: self.expand(tree.focus()))
        tree.bind("<Double-1>", lambda e: self.more(tree.focus()))
        tree.bind("<Return>", lambda e: self.more(tree.focus()))
        tree.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # the buttons on a field's row; Ctrl+C copies its value, in this
        # window's list only: the Find box copies its own words
        listmenus.on_right(tree, self.row_menu)
        bind_letters(tree, tree.bind, {"<Control-c>": lambda e: self.copy_value() or "break",
                                       "<Control-C>": lambda e: self.copy_value() or "break"},
                     add=None)
        copies_rows(tree, ctrl_c=False)  # its rows as text: Ctrl+Shift+C, Copy text

        foot = ttk.Frame(frm)
        foot.pack(fill="x")
        self.note = ttk.Label(foot, style="Muted.TLabel", wraplength=px(win, 700), justify="left")
        self.note.pack(side="left")
        close = ttk.Button(foot, text="Close", command=win.destroy)
        close.pack(side="right")
        # a long path as wide as the window less Close beside it (Why does
        # the text fill only the left-side???), which it no longer pushes out of sight
        wrap_to(self.note, foot, pad=close.winfo_reqwidth() + px(win, 16), floor=px(win, 200))
        closes_on_escape(win)
        centre_over(win, app)
        self._fill("", ())
        self._say(self._about())
        self._buttons()
        entry.focus_set()

    def _buttons(self) -> None:
        """Next and Previous wait for a text to find, Copy path and Copy value for a field
        selected (check if there are other buttons that need to be greyed out
        depending on the situation); Copy value of ownership data says why not."""
        find = bool(self.query.get().strip())
        for b in (self.next_btn, self.prev_btn):
            b.state(["!disabled"] if find else ["disabled"])
        row = self.selected()
        field = row is not None and row.more is None
        for b in (self.copy_path_btn, self.copy_value_btn):
            b.state(["!disabled"] if field else ["disabled"])

    def _about(self) -> str:
        if self.names.known:
            return "Read only. Field names come from the game data; ownership data is hidden."
        return ("Read only. The game data names no fields: each shows the key the save holds. "
                "Ownership data is hidden.")

    def _say(self, text: str) -> None:
        self.note.configure(text=text)

    def _fill(self, parent: str, path: tuple, start: int = 0) -> None:
        for row in rawview.children(self.root, path, self.names, start):
            self._made += 1
            iid = f"n{self._made}"
            self.tree.insert(parent, "end", iid=iid, text=row.key,
                             values=(row.value, "" if row.kind == "more" else row.kind))
            self.rows[iid] = row
            if row.kind != "more":
                self.iids[row.path] = iid
            if row.opens:                           # read when it opens
                self.tree.insert(iid, "end", iid=f"{iid}_")

    def expand(self, iid: str) -> None:
        """Open the row ``iid``, reading its members the first time."""
        row = self.rows.get(iid)
        if row is None or not row.opens:
            return
        if self.tree.exists(f"{iid}_"):
            self.tree.delete(f"{iid}_")
            self._fill(iid, row.path)
        self.tree.item(iid, open=True)

    def more(self, iid: str) -> None:
        """A MORE row: show the next page in its place."""
        row = self.rows.get(iid)
        if row is None or row.more is None:
            return
        parent = self.tree.parent(iid)
        self.tree.delete(iid)
        del self.rows[iid]
        self._fill(parent, row.path, row.more)
        self._buttons()                 # the row selected may be the one gone

    def reveal(self, path: tuple) -> str | None:
        """Open the rows down to ``path`` (pages after pages where it is far down a long
        list), select it and show it."""
        parent, iid = "", None
        for depth in range(1, len(path) + 1):
            while path[:depth] not in self.iids:
                kids = self.tree.get_children(parent)
                last = self.rows.get(kids[-1]) if kids else None
                if last is None or last.more is None:
                    return None
                self.more(kids[-1])
            iid = self.iids[path[:depth]]
            if depth < len(path):
                self.expand(iid)
            parent = iid
        if iid is not None:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)
        return iid

    def row_menu(self, iid: str) -> tk.Menu | None:
        """The menu of field row ``iid``: Copy path, Copy value (greyed for ownership data,
        saying so); none on a "more..." row, which only shows the next page."""
        row = self.rows.get(iid)
        if row is None or row.more is not None:
            return None
        listmenus.pick(self.tree, iid)
        menu = listmenus.menu_of(self.tree)
        menu.add_command(label="Copy path", command=self.copy_path)
        listmenus.entry(menu, "Copy value", self.copy_value, ok=row.kind != "hidden",
                        why="ownership data is never copied")
        return menu

    def selected(self) -> rawview.Row | None:
        sel = self.tree.selection()
        return self.rows.get(sel[0]) if sel else None

    def next(self) -> None:
        self._find(backwards=False)

    def previous(self) -> None:
        self._find(backwards=True)

    def _find(self, backwards: bool) -> None:
        query = self.query.get().strip()
        if not query:
            self._say("Type a field name or a value to find.")
            return
        if getattr(self.app, "working", False):
            self._say("A change is being written; try again when it is done.")
            return
        row = self.selected()
        after = row.path if row is not None and row.more is None else None
        root, names = self.root, self.names
        found = actions.busy(self.app, "Searching the save...",
                             lambda: rawview.find(root, names, query, after, backwards))
        if not self.win.winfo_exists():         # closed while it searched
            return
        if found is None:
            self._say("Not found.")
            return
        self.reveal(found)
        self._say(rawview.path_text(found, names))

    def copy_path(self) -> None:
        row = self.selected()
        if row is None or row.more is not None:
            self._say("Select a field first.")
            return
        text = rawview.path_text(row.path, self.names)
        to_clipboard(self.win, text)
        self._say(f"Copied the path {text}")

    def copy_value(self) -> None:
        row = self.selected()
        if row is None or row.more is not None:
            self._say("Select a field first.")
            return
        if row.kind == "hidden":
            self._say("Ownership data is never shown or copied.")
            return
        root, names, path = self.root, self.names, row.path
        if row.kind in ("object", "list"):      # JSON of a big part of a save takes a while
            if getattr(self.app, "working", False) or getattr(self.app, "checking", False):
                self._say("A change is being written; try again when it is done.")
                return
            text = actions.busy(self.app, "Copying...",
                                lambda: rawview.value_text(root, path, names))
            if not self.win.winfo_exists():
                return
        else:
            text = rawview.value_text(root, path, names)
        if text is None:
            self._say("That is too big to copy.")
            return
        to_clipboard(self.win, text)
        self._say(f"Copied the value ({len(text):,} characters).")
