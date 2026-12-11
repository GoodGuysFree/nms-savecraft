"""The prototype's main window: navigation, the release-preview switch, search, status bar.

Clickable design prototype of the end-state UI. Nothing is read from or written to any save.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import demo, theme

#: The release-preview choices and the last roadmap phase each one includes
#: (docs/roadmap.md: release A ends after phase 4, release B after phase 8).
PREVIEWS = {"End state": 99, "Release A (read-only)": 4, "Release B (editing)": 8}

PHASE_NAMES = {5: "edit engine", 6: "first edits", 7: "inventory management", 8: "copy and move",
               9: "share", 10: "account and travel", 11: "hard assets", 12: "breadth",
               13: "advanced"}


def phase_text(phase: int) -> str:
    return f"phase {phase}, {PHASE_NAMES.get(phase, '')}".rstrip(", ")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("NMS Savecraft - UI prototype")
        self.geometry("1600x940")
        self.minsize(1100, 680)
        self.theme_choice = tk.StringVar(value="system")
        self.p = theme.apply(self, theme.resolve(self.theme_choice.get()))
        self.f = theme.fonts(self)
        self.preview = tk.StringVar(value="End state")
        self.status_text = tk.StringVar()
        self._gated: list[tuple[tk.Widget, int, str]] = []
        self._page_phase: dict[str, int] = {}
        self.pages: dict[str, ttk.Frame] = {}
        self.current = ""
        self._build()

    # --- release gating -----------------------------------------------------------------

    @property
    def max_phase(self) -> int:
        return PREVIEWS[self.preview.get()]

    def gate(self, widget: tk.Widget, phase: int) -> tk.Widget:
        """Grey ``widget`` out when the previewed release does not include ``phase``."""
        text = str(widget.cget("text")) if "text" in widget.keys() else ""
        self._gated.append((widget, phase, text))
        self._apply_gate(widget, phase, text)
        return widget

    def allowed(self, phase: int) -> bool:
        return phase <= self.max_phase

    def _apply_gate(self, widget, phase: int, text: str) -> None:
        on = self.allowed(phase)
        try:
            widget.state(["!disabled"] if on else ["disabled"])
        except (AttributeError, tk.TclError):
            widget.configure(state="normal" if on else "disabled")
        if text:
            widget.configure(text=text if on else f"{text}  (later)")

    def _regate(self, *_):
        for widget, phase, text in self._gated:
            if widget.winfo_exists():
                self._apply_gate(widget, phase, text)
        self._refresh_nav()
        self.show(self.current)

    # --- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        top = ttk.Frame(self, style="Top.TFrame", padding=(14, 8))
        top.pack(side="top", fill="x")
        ttk.Label(top, text="NMS Savecraft", style="Top.TLabel", font=self.f["title"]).pack(side="left")
        ttk.Label(top, text="   everything you own, in every save", style="Top.TLabel",
                  foreground=self.p["muted"]).pack(side="left")
        right = ttk.Frame(top, style="Top.TFrame")
        right.pack(side="right")
        ttk.Label(right, text="Preview:", style="Top.TLabel").pack(side="left", padx=(16, 4))
        box = ttk.Combobox(right, textvariable=self.preview, values=list(PREVIEWS), state="readonly", width=22)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", self._regate)
        self.search = ttk.Entry(top, width=46)
        self.search.pack(side="right", padx=(0, 8))
        self.search.insert(0, "Find anything: a ship, a base, Oxygen...")
        self.search.bind("<FocusIn>", lambda e: self.search.select_range(0, "end"))
        self.search.bind("<Return>", self._global_search)

        status = ttk.Frame(self, style="Top.TFrame")
        status.pack(side="bottom", fill="x")
        ttk.Label(status, textvariable=self.status_text, style="Status.TLabel").pack(side="left")
        ttk.Label(status, text="Prototype: demo data, nothing is read or written", style="Status.TLabel",
                  foreground=self.p["warn"]).pack(side="right")
        self.set_status()

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.nav = tk.Frame(body, background=self.p["nav_bg"], width=190)
        self.nav.pack(side="left", fill="y")
        self.nav.pack_propagate(False)
        self.content = ttk.Frame(body, padding=(14, 10))
        self.content.pack(side="left", fill="both", expand=True)

        from . import pages_assets, pages_inventory, pages_other
        self.page_defs = [
            ("assets", "Assets", 4, pages_assets.AssetsPage),
            ("items", "Find items", 4, pages_assets.ItemsPage),
            ("inventories", "Inventories", 4, pages_inventory.InventoriesPage),
            ("saves", "Saves", 4, pages_other.SavesPage),
            ("history", "History", 4, pages_other.HistoryPage),
            ("account", "Account", 10, pages_other.AccountPage),
            ("tools", "Tools", 4, pages_other.ToolsPage),
            ("settings", "Settings", 4, pages_other.SettingsPage),
        ]
        self.nav_buttons: dict[str, tk.Label] = {}
        tk.Frame(self.nav, background=self.p["nav_bg"], height=10).pack()
        for key, label, phase, _cls in self.page_defs:
            self._page_phase[key] = phase
            b = tk.Label(self.nav, text="   " + label, anchor="w", font=self.f["nav"], padx=6, pady=7,
                         background=self.p["nav_bg"], foreground=self.p["fg"], cursor="hand2")
            b.pack(fill="x")
            b.bind("<Button-1>", lambda e, k=key: self.show(k))
            self.nav_buttons[key] = b
        self.show("assets")

    def _refresh_nav(self) -> None:
        for key, b in self.nav_buttons.items():
            later = not self.allowed(self._page_phase[key])
            b.configure(background=self.p["nav_sel"] if key == self.current else self.p["nav_bg"],
                        foreground=self.p["disabled_fg"] if later else self.p["fg"])

    def show(self, key: str) -> None:
        if key not in self.pages:
            cls = next(c for k, _l, _p, c in self.page_defs if k == key)
            self.pages[key] = cls(self.content, self)
        for k, page in self.pages.items():
            if k != key:
                page.pack_forget()
        page = self.pages[key]
        page.pack(fill="both", expand=True)
        self.current = key
        if hasattr(page, "on_show"):
            page.on_show()
        self._refresh_nav()

    def icon(self, item: str, size: int) -> tk.PhotoImage | None:
        """The item's icon shrunk to at most ``size`` px (integer steps), cached."""
        path = demo.ICON_FILES.get(item)
        if not path:
            return None
        full = self.__dict__.setdefault("_icon_full", {})
        if item not in full:
            try:
                full[item] = tk.PhotoImage(file=str(path))
            except tk.TclError:
                full[item] = None
        img = full[item]
        if img is None:
            return None
        factor = max(1, -(-max(img.width(), img.height()) // max(size, 16)))
        cache = self.__dict__.setdefault("_icons", {})
        if (item, factor) not in cache:
            cache[(item, factor)] = img.subsample(factor) if factor > 1 else img
        return cache[(item, factor)]

    def open_inventory(self, save_id: str, container: int, x: int | None = None, y: int | None = None) -> None:
        """Jump to the Inventories page, showing one container, optionally with a slot selected."""
        self.show("inventories")
        self.pages["inventories"].focus(save_id, container, x, y)

    def set_status(self, text: str = "") -> None:
        saves = len(demo.SAVES)
        self.status_text.set(text or f"{saves} saves on Steam and Xbox  -  vault: 1,284 versions  -  "
                                     f"game data: 7.13 (from the game-data export)")

    def _global_search(self, _e=None) -> None:
        q = self.search.get().strip()
        if not q:
            return
        if any(q.lower() in name.lower() for name, _c in demo.ITEMS.values()):
            self.show("items")
            self.pages["items"].search(q)
        else:
            self.show("assets")
            self.pages["assets"].filter_text.set(q)

    # --- shared dialogs -----------------------------------------------------------------

    def pick_target(self, what: str, verb: str, exclude: str | None = None) -> None:
        """The Copy to / Move to dialog: choose the destination save, see what will happen."""
        win = tk.Toplevel(self)
        win.title(f"{verb} to another save")
        win.configure(background=self.p["bg"])
        win.transient(self)
        frm = ttk.Frame(win, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"{verb} {what} to:", font=self.f["h2"]).pack(anchor="w")
        lst = ttk.Treeview(frm, columns=("save", "platform", "room"), show="headings", height=6)
        for c, h, w in (("save", "Save", 220), ("platform", "Platform", 90), ("room", "Room for it", 140)):
            lst.heading(c, text=h)
            lst.column(c, width=w)
        for s in demo.SAVES:
            if s.id != exclude:
                lst.insert("", "end", iid=s.id, values=(s.label, s.platform.title(),
                                                       "yes" if s.slot % 3 else "full - 1 slot short"))
        lst.pack(fill="x", pady=8)
        note = ttk.Label(frm, wraplength=460, foreground=self.p["muted"], justify="left",
                         text="Both saves are kept in the vault first. The change can be undone "
                              "at any time from History. The game must be closed.")
        note.pack(anchor="w")
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=(12, 0))

        def go():
            sel = lst.selection()
            if sel:
                self.set_status(f"{verb}: {what} -> {demo.SAVE_BY_ID[sel[0]].label}  (prototype: nothing written)")
                win.destroy()

        ttk.Button(row, text=verb, style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=6)

    def pick_item(self, on_pick) -> None:
        """The Add item dialog: search the game build's catalog, choose an amount."""
        win = tk.Toplevel(self)
        win.title("Add item")
        win.configure(background=self.p["bg"])
        win.transient(self)
        frm = ttk.Frame(win, padding=16)
        frm.pack(fill="both", expand=True)
        q = tk.StringVar()
        ttk.Label(frm, text="Add an item (catalog: game 7.13)", font=self.f["h2"]).pack(anchor="w")
        ent = ttk.Entry(frm, textvariable=q, width=40)
        ent.pack(fill="x", pady=6)
        lst = ttk.Treeview(frm, columns=("name", "cat", "stack"), show="tree headings", height=8,
                           style="Icon.Treeview")
        lst.column("#0", width=52, stretch=False)
        for c, h, w in (("name", "Item", 200), ("cat", "Category", 110), ("stack", "Stack limit", 90)):
            lst.heading(c, text=h)
            lst.column(c, width=w)
        lst.pack(fill="both", expand=True)

        def refill(*_):
            lst.delete(*lst.get_children())
            for iid, (name, cat) in sorted(demo.ITEMS.items(), key=lambda kv: kv[1][0]):
                if q.get().lower() in name.lower():
                    lst.insert("", "end", iid=iid, image=self.icon(iid, 40) or "",
                               values=(name, cat, f"{demo.STACK[cat]:,}"))

        q.trace_add("write", refill)
        refill()
        amt = tk.IntVar(value=1)
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=(10, 0))
        ttk.Label(row, text="Amount").pack(side="left")
        ttk.Spinbox(row, from_=1, to=9999, textvariable=amt, width=8).pack(side="left", padx=6)

        def add():
            sel = lst.selection()
            if sel:
                on_pick(sel[0], amt.get())
                win.destroy()

        ttk.Button(row, text="Add", style="Accent.TButton", command=add).pack(side="right")
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        ent.focus_set()


def main() -> None:
    App().mainloop()
