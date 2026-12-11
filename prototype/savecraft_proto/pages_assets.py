"""The Assets page (everything you own, in every save) and the Find items page."""
from __future__ import annotations

import random
import tkinter as tk
from tkinter import ttk

from . import demo
from .widgets import Card, make_sortable, scrolled_tree

#: Assets whose copy/move waits until their ties are mapped (roadmap phase 11); the rest move in phase 8.
HARD_KINDS = {"base", "corvette", "companion", "egg", "settlement", "freighter", "bytebeat"}
GROUPS = {"Nothing": None, "Save": "save", "Type": "type", "Platform": "platform", "Galaxy": "galaxy",
          "Kind": "kind"}


class AssetsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.kind = tk.StringVar(value="")
        self.filter_text = tk.StringVar()
        self.group = tk.StringVar(value="Nothing")
        self.platforms = {p: tk.BooleanVar(value=True) for p in ("steam", "xbox", "gog")}
        self.show_copies = tk.BooleanVar(value=False)
        self._build()
        self.filter_text.trace_add("write", lambda *_: self.refresh())

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Assets", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the latest copy of everything you own, across every save",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))

        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Filter").pack(side="left")
        ttk.Entry(bar, textvariable=self.filter_text, width=26).pack(side="left", padx=(4, 14))
        ttk.Label(bar, text="Group by").pack(side="left")
        g = ttk.Combobox(bar, textvariable=self.group, values=list(GROUPS), state="readonly", width=10)
        g.pack(side="left", padx=(4, 14))
        g.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        for p, var in self.platforms.items():
            ttk.Checkbutton(bar, text=p.title() if p != "gog" else "GOG", variable=var,
                            command=self.refresh).pack(side="left", padx=2)
        ttk.Checkbutton(bar, text="Show older copies", variable=self.show_copies,
                        command=self.refresh).pack(side="left", padx=(14, 0))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        kinds_frame, self.kinds = scrolled_tree(body, [("kind", "Kind", 140), ("n", "#", 36)], height=18)
        kinds_frame.pack(side="left", fill="y")
        self.kinds.bind("<<TreeviewSelect>>", self._on_kind)
        self.detail = Card(body, self.app)
        self.detail.pack(side="right", fill="y", padx=(10, 0))

        mid = ttk.Frame(body, padding=(10, 0))
        mid.pack(side="left", fill="both", expand=True)
        cols = [("name", "Name", 150), ("kind", "Kind", 90), ("type", "Type", 110), ("cls", "Class", 44),
                ("save", "Save", 150), ("platform", "Platform", 64), ("galaxy", "Galaxy", 100),
                ("copies", "Elsewhere / history", 170)]
        tf, self.tree = scrolled_tree(mid, cols, show_tree=True, height=20)
        tf.pack(fill="both", expand=True)
        make_sortable(self.tree)
        self.tree.tag_configure("copy", foreground=self.app.p["muted"])
        self.tree.tag_configure("group", font=self.app.f["bold"])
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Button-3>", self._context)
        self.count = ttk.Label(mid, style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(4, 0))
        self._fill_kinds()
        self.refresh()
        self._show_detail(None)

    def _fill_kinds(self) -> None:
        self.kinds.insert("", "end", iid="all", values=("All", len(demo.ASSETS)))
        for key, label in demo.KINDS:
            n = sum(a.kind == key for a in demo.ASSETS)
            self.kinds.insert("", "end", iid=key, values=(label, n))
        self.kinds.selection_set("all")

    def _on_kind(self, _e=None) -> None:
        sel = self.kinds.selection()
        self.kind.set(sel[0] if sel and sel[0] != "all" else "")
        self.refresh()

    def _visible(self) -> list[demo.Asset]:
        q = self.filter_text.get().lower()
        out = []
        for a in demo.ASSETS:
            if self.kind.get() and a.kind != self.kind.get():
                continue
            if not self.platforms[a.save.platform].get():
                continue
            hay = f"{a.name} {a.type} {a.save.name} {a.galaxy} {demo.KIND_LABEL[a.kind]}".lower()
            if q and q not in hay:
                continue
            out.append(a)
        return out

    def _copies_text(self, a: demo.Asset) -> str:
        bits = []
        if a.other_platform:
            bits.append(f"also in {a.other_platform} other save{'s' if a.other_platform > 1 else ''}")
        if a.vault_copies:
            bits.append(f"{a.vault_copies} earlier state{'s' if a.vault_copies > 1 else ''}")
        return ", ".join(bits) or "-"

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        rows = self._visible()
        key = GROUPS[self.group.get()]
        groups: dict[str, str] = {}
        for a in rows:
            parent = ""
            if key:
                gval = {"save": a.save.label, "type": a.type, "platform": a.save.platform.title(),
                        "galaxy": a.galaxy, "kind": demo.KIND_LABEL[a.kind]}[key]
                if gval not in groups:
                    groups[gval] = self.tree.insert("", "end", text="", open=True, values=(gval,), tags=("group",))
                parent = groups[gval]
            iid = self.tree.insert(parent, "end", iid=a.id, values=(
                a.name, demo.KIND_LABEL[a.kind], a.type, a.cls, a.save.label, a.save.platform.title(),
                a.galaxy, self._copies_text(a)))
            if self.show_copies.get() and a.vault_copies:
                for i in range(min(a.vault_copies, 3)):
                    self.tree.insert(iid, "end", values=(f"  older copy {i + 1}", "", "", a.cls,
                                                         f"vault: {a.save.name} #{120 - i * 7}", "", "", ""),
                                     tags=("copy",))
        for g, gid in groups.items():
            n = len(self.tree.get_children(gid))
            self.tree.item(gid, values=(f"{g}  ({n})",))
        self.count.configure(text=f"{len(rows)} assets shown  -  latest copy of each; "
                                  f"older copies live in the vault")

    def _on_select(self, _e=None) -> None:
        sel = self.tree.selection()
        a = next((x for x in demo.ASSETS if sel and x.id == sel[0]), None)
        self._show_detail(a)

    def _show_detail(self, a: demo.Asset | None) -> None:
        for w in self.detail.winfo_children():
            w.destroy()
        ttk.Frame(self.detail, style="Card.TFrame", width=270, height=1).pack(side="bottom")
        if a is None:
            ttk.Label(self.detail, text="Select an asset", style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(self.detail, text="Right-click a row for actions.", style="CardMuted.TLabel").pack(anchor="w")
            return
        p, f = self.app.p, self.app.f
        ttk.Label(self.detail, text=a.name, style="Card.TLabel", font=f["h2"]).pack(anchor="w")
        ttk.Label(self.detail, text=f"{a.type}{'  -  ' + a.cls + ' class' if a.cls else ''}",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(0, 8))
        facts = [("Lives in", a.save.label), ("Galaxy", a.galaxy), ("First seen", a.first_seen),
                 *a.detail.items()]
        if a.kind in demo.CURRENT:
            facts.insert(1, ("Current", "yes" if demo.CURRENT[a.kind].get(a.save_id) == a.id else "no"))
        for k, v in facts:
            row = ttk.Frame(self.detail, style="Card.TFrame")
            row.pack(fill="x")
            ttk.Label(row, text=k, style="CardMuted.TLabel", width=11).pack(side="left")
            ttk.Label(row, text=str(v), style="Card.TLabel").pack(side="left")
        ttk.Label(self.detail, text=self._copies_text(a), style="Card.TLabel",
                  foreground=p["accent"]).pack(anchor="w", pady=(8, 2))
        ttk.Button(self.detail, text="Show every copy", command=lambda: self._copies(a)).pack(fill="x", pady=2)
        ttk.Separator(self.detail).pack(fill="x", pady=8)
        move_phase = 11 if a.kind in HARD_KINDS else 8
        if a.kind in demo.CURRENT:
            what = "ship" if a.kind == "ship" else "exocraft"
            if demo.CURRENT[a.kind].get(a.save_id) == a.id:
                ttk.Label(self.detail, text=f"This is the current {what} in its save.",
                          style="Card.TLabel", foreground=self.app.p["ok"]).pack(anchor="w", pady=2)
            else:
                self.app.gate(ttk.Button(self.detail, text=f"Make this my current {what}", style="Accent.TButton",
                                         command=lambda: self._make_current(a)), 6).pack(fill="x", pady=2)
        for text, phase, cmd in [
            ("Copy to another save...", move_phase, lambda: self.app.pick_target(a.name, "Copy", a.save_id)),
            ("Move to another save...", move_phase, lambda: self.app.pick_target(a.name, "Move", a.save_id)),
            ("Export to a file...", 9, None),
            ("Rename...", 6, None),
            ("Upgrade / customize...", 12, None),
            ("Open its inventory", 4, lambda: self.app.open_inventory(a.save_id, 3 if a.kind == "ship" else 0)),
            ("Delete", 8, None),
        ]:
            self.app.gate(ttk.Button(self.detail, text=text, command=cmd), phase).pack(fill="x", pady=2)
        if a.kind in HARD_KINDS:
            ttk.Label(self.detail, text="Moving this kind needs more study first,\nso it can't break either save.",
                      style="CardMuted.TLabel", justify="left").pack(anchor="w", pady=(6, 0))

    def _make_current(self, a: demo.Asset) -> None:
        demo.CURRENT[a.kind][a.save_id] = a.id
        self.app.set_status(f"{a.name} is now the current {'ship' if a.kind == 'ship' else 'exocraft'} "
                            f"in {a.save.label}  (prototype: nothing written)")
        self._show_detail(a)

    def _copies(self, a: demo.Asset) -> None:
        win = tk.Toplevel(self)
        win.title(f"Every copy of {a.name}")
        win.configure(background=self.app.p["bg"])
        frm = ttk.Frame(win, padding=12)
        frm.pack(fill="both", expand=True)
        cols = [("where", "Where", 260), ("when", "Saved", 140), ("same", "Same as latest?", 140)]
        tf, t = scrolled_tree(frm, cols, height=12)
        tf.pack(fill="both", expand=True)
        r = random.Random(a.id)
        t.insert("", "end", values=(f"{a.save.label}  (live, latest)", "2026-11-07 21:14", "-"))
        for i in range(min(a.vault_copies, 30)):
            t.insert("", "end", values=(f"vault: {a.save.name} version #{120 - i * 3}",
                                        f"2026-{r.randint(1, 10):02d}-{r.randint(1, 28):02d}",
                                        r.choice(["yes", "yes", "inventory differs", "name differs"])))
        if a.other_platform:
            t.insert("", "end", values=("Xbox: Couch Save (live)", "2026-10-30 22:55", "class differs"))
        row = ttk.Frame(frm)
        row.pack(fill="x", pady=(8, 0))
        self.app.gate(ttk.Button(row, text="Bring this copy back into a save...",
                                 command=lambda: self.app.pick_target(f"{a.name} (older copy)", "Copy")),
                      11 if a.kind in HARD_KINDS else 8).pack(side="left")
        ttk.Button(row, text="Close", command=win.destroy).pack(side="right")

    def _context(self, e) -> None:
        iid = self.tree.identify_row(e.y)
        a = next((x for x in demo.ASSETS if x.id == iid), None)
        if not a:
            return
        self.tree.selection_set(iid)
        m = tk.Menu(self, tearoff=False)
        move_phase = 11 if a.kind in HARD_KINDS else 8
        for label, phase, cmd in [("Copy to another save...", move_phase, lambda: self.app.pick_target(a.name, "Copy", a.save_id)),
                                  ("Move to another save...", move_phase, lambda: self.app.pick_target(a.name, "Move", a.save_id)),
                                  ("Export to a file...", 9, None), ("Show every copy", 4, lambda: self._copies(a)),
                                  ("Open its inventory", 4, lambda: self.app.show("inventories"))]:
            ok = self.app.allowed(phase)
            m.add_command(label=label if ok else f"{label}  (later)", command=cmd or (lambda: None),
                          state="normal" if ok else "disabled")
        m.tk_popup(e.x_root, e.y_root)


def amount_text(item: str, amount: int) -> str:
    """ "1,674 / 9,999" when the stack limit is known (game data), else just the amount."""
    limit = demo.STACK.get(demo.ITEMS[item][1])
    return f"{amount:,} / {limit:,}" if limit and limit > 1 else f"{amount:,}"


class ItemsPage(ttk.Frame):
    """Find any item in any inventory of any save: "where is my stack of Oxygen?"."""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.q = tk.StringVar(value="Oxygen")
        self.older = tk.BooleanVar(value=False)
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Find items", font=app.f["title"]).pack(side="left")
        ttk.Label(head, text="   every inventory of every save", style="Muted.TLabel").pack(side="left", pady=(6, 0))
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ent = ttk.Entry(bar, textvariable=self.q, width=40, font=app.f["h2"])
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: self.refresh())
        ttk.Button(bar, text="Find", style="Accent.TButton", command=self.refresh).pack(side="left", padx=6)
        ttk.Checkbutton(bar, text="Also search older versions in the vault", variable=self.older,
                        command=self.refresh).pack(side="left", padx=10)
        self.summary = ttk.Label(self, font=app.f["bold"])
        self.summary.pack(anchor="w", pady=(0, 6))
        cols = [("item", "Item", 160), ("amount", "Amount / stack", 130), ("save", "Save", 200),
                ("inv", "Inventory", 240), ("slot", "Slot", 60), ("platform", "Platform", 70),
                ("ver", "Version", 120)]
        tf, self.tree = scrolled_tree(self, cols, show_tree=True, height=12)
        self.tree.configure(style="Icon.Treeview")
        self.tree.column("#0", width=52, stretch=False)
        measure = app.f["nav"].measure
        self.tree.column("item", width=measure("Chromatic Metal") + 16, stretch=False)
        self.tree.column("amount", width=measure("9,999 / 9,999") + 20, stretch=False)
        self.tree.column("inv", stretch=True)
        tf.pack(fill="both", expand=True)
        make_sortable(self.tree)
        self.tree.tag_configure("old", foreground=app.p["muted"])
        self.tree.bind("<Double-1>", lambda e: self.jump())
        row = ttk.Frame(self, padding=(0, 8))
        row.pack(fill="x")
        ttk.Button(row, text="Show in its inventory", style="Accent.TButton", command=self.jump).pack(side="left")
        ttk.Label(row, text="(or double-click a row)", style="Muted.TLabel").pack(side="left", padx=(6, 12))
        app.gate(ttk.Button(row, text="Move to another inventory or save...",
                            command=lambda: app.pick_target("the selected stack", "Move")), 8).pack(side="left", padx=6)
        app.gate(ttk.Button(row, text="Gather all into one place...",
                            command=lambda: app.pick_target("every stack found", "Move")), 8).pack(side="left")
        self.refresh()

    def search(self, q: str) -> None:
        self.q.set(q)
        self.refresh()

    def jump(self) -> None:
        """Open the inventory that holds the selected stack, with its slot selected."""
        sel = self.tree.selection()
        if not sel:
            self.app.set_status("Select a result first")
            return
        parts = sel[0].split("|")
        if len(parts) != 4:
            self.app.set_status("That stack is in an older version in the vault; open it from History")
            return
        save_id, ci, x, y = parts
        self.app.open_inventory(save_id, int(ci), int(x), int(y))

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        q = self.q.get().strip().lower()
        total, places, saves = 0, 0, set()
        for save in demo.SAVES:
            for ci, c in enumerate(demo.INVENTORIES[save.id]):
                for s in c.slots:
                    if s.item and q and q in demo.ITEMS[s.item][0].lower():
                        self.tree.insert("", "end", iid=f"{save.id}|{ci}|{s.x}|{s.y}",
                                         image=self.app.icon(s.item, 40) or "",
                                         values=(demo.ITEMS[s.item][0], amount_text(s.item, s.amount), save.label,
                                                            c.name, f"{s.x + 1},{s.y + 1}", save.platform.title(),
                                                            "live"))
                        total += s.amount
                        places += 1
                        saves.add(save.id)
        older = 0
        if self.older.get() and places:
            r = random.Random(q)
            for _ in range(r.randint(6, 14)):
                save = r.choice(demo.SAVES)
                self.tree.insert("", "end", values=(q.title(), f"{r.randint(1, 9999):,}", save.label,
                                                    r.choice(demo.INVENTORIES[save.id]).name, "-",
                                                    save.platform.title(), f"vault #{r.randint(20, 140)}"),
                                 tags=("old",))
                older += 1
        text = (f"{total:,} in {places} places across {len(saves)} saves" if places else "Nothing found")
        if older:
            text += f"  -  and {older} more places in older versions"
        self.summary.configure(text=text)
