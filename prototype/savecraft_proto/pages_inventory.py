"""The Inventories page: one container's slots as a grid, with every slot action.

Viewing is in release A (phase 4); editing is phase 7 (inventory management)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import demo
from .widgets import Card, scrolled_tree

EDIT = 7
GAP = 5


class InventoriesPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.save = tk.StringVar(value=demo.SAVES[0].label)
        self.container: demo.Container | None = None
        self.sel: demo.Slot | None = None
        self._drag: demo.Slot | None = None
        self._build()

    def _build(self) -> None:
        app = self.app
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Inventories", font=app.f["title"]).pack(side="left")
        ttk.Label(head, text="   drag to move, right-click for actions", style="Muted.TLabel").pack(side="left", pady=(6, 0))

        body = ttk.Frame(self, padding=(0, 8))
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        box = ttk.Combobox(left, textvariable=self.save, values=[s.label for s in demo.SAVES],
                           state="readonly", width=30)
        box.pack(fill="x")
        box.bind("<<ComboboxSelected>>", lambda e: self._fill_containers())
        tf, self.containers = scrolled_tree(left, [("name", "Inventory", 190)], height=20)
        tf.pack(fill="y", expand=True, pady=(6, 0))
        self.containers.bind("<<TreeviewSelect>>", self._on_container)
        self.detail = Card(body, app, "Slot")
        self.detail.pack(side="right", fill="y")

        mid = ttk.Frame(body, padding=(12, 0))
        mid.pack(side="left", fill="both", expand=True)
        tools = ttk.Frame(mid)
        tools.pack(fill="x")
        app.gate(ttk.Button(tools, text="Add item...", command=self._add), EDIT).pack(side="left")
        sort = ttk.Menubutton(tools, text="Sort")
        menu = tk.Menu(sort, tearoff=False)
        for label in ("By name", "By category", "By amount", "Stack duplicates together"):
            menu.add_command(label=label, command=lambda l=label: self._sort(l))
        sort["menu"] = menu
        app.gate(sort, EDIT).pack(side="left", padx=4)
        app.gate(ttk.Button(tools, text="Resize...", command=self._resize), EDIT).pack(side="left", padx=4)
        more = ttk.Menubutton(tools, text="More")
        mm = tk.Menu(more, tearoff=False)
        for label in ("Enable all slots", "Repair all", "Recharge all", "Fill all stacks",
                      "Supercharge slots..."):
            mm.add_command(label=label, command=lambda l=label: app.set_status(f"{l} (prototype)"))
        more["menu"] = mm
        app.gate(more, EDIT).pack(side="left", padx=4)
        infobar = ttk.Frame(mid)
        infobar.pack(fill="x", pady=(8, 4))
        self.info = ttk.Label(infobar, style="Muted.TLabel")
        self.info.pack(side="left")
        self.owner_btn = ttk.Button(infobar, style="Accent.TButton")
        wrap = ttk.Frame(mid)
        wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, background=app.p["bg"], highlightthickness=0)
        vbar = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-e.delta // 120, "units"))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._context)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Motion>", self._hover)
        self._fill_containers()

    # --- data ---------------------------------------------------------------------------

    def _save_id(self) -> str:
        return next(s.id for s in demo.SAVES if s.label == self.save.get())

    def _fill_containers(self) -> None:
        self.containers.delete(*self.containers.get_children())
        for i, c in enumerate(demo.INVENTORIES[self._save_id()]):
            self.containers.insert("", "end", iid=str(i), values=(c.name,))
        self.containers.selection_set("0")
        self._on_container()

    def _on_container(self, _e=None) -> None:
        sel = self.containers.selection()
        if sel:
            chosen = demo.INVENTORIES[self._save_id()][int(sel[0])]
            if chosen is self.container:        # a jump already chose it (and its slot)
                return
            self.container = chosen
            self.sel = None
            self.draw()
            self._show_slot()
            self._owner_button()

    def focus(self, save_id: str, index: int, x: int | None, y: int | None) -> None:
        """Show one container of one save, with the slot at (x, y) selected and in view."""
        self.save.set(demo.SAVE_BY_ID[save_id].label)
        self._fill_containers()
        self.container = demo.INVENTORIES[save_id][index]
        self.containers.selection_set(str(index))
        self.containers.see(str(index))
        self.sel = next((s for s in self.container.slots if s.x == x and s.y == y), None)
        self.update_idletasks()
        self.draw()
        self._show_slot()
        self._owner_button()
        if self.sel is not None:
            step = self.cell + GAP
            total = self.container.max_height * step
            self.canvas.yview_moveto(max(0.0, (self.sel.y * step - step) / total))
            name = demo.ITEMS[self.sel.item][0] if self.sel.item else "slot"
            self.app.set_status(f"{name} in {self.container.name}, {self.save.get()}")

    def _owner_button(self) -> None:
        """Ship and exocraft inventories offer to make their owner the current one."""
        self.owner_btn.pack_forget()
        name = self.container.name if self.container else ""
        kind = "ship" if name.startswith("Ship:") else "exocraft" if name.startswith("Exocraft:") else ""
        if kind:
            owner = name.split(":", 1)[1].split(" - ")[0].strip()
            self.owner_btn.configure(text=f"Make {owner} my current {kind}",
                                     command=lambda: self.app.set_status(
                                         f"{owner} is now the current {kind}  (prototype: nothing written)"))
            self.app._apply_gate(self.owner_btn, 6, f"Make {owner} my current {kind}")
            self.owner_btn.pack(side="right")

    # --- drawing ------------------------------------------------------------------------

    def draw(self) -> None:
        c, p, cv = self.container, self.app.p, self.canvas
        cv.delete("all")
        if not c:
            return
        avail_w = max(cv.winfo_width(), 200)
        self.cell = CELL = max(34, min(96, avail_w // c.max_width - GAP))
        cv.configure(scrollregion=(0, 0, c.max_width * (CELL + GAP), c.max_height * (CELL + GAP)))
        cv.xview_moveto(0)
        used = sum(1 for s in c.slots if s.item)
        self.info.configure(text=f"{c.width} x {c.height} slots, {used} used  -  can grow to "
                                 f"{c.max_width} x {c.max_height} (limit: {c.limit_source})")
        for y in range(c.max_height):                     # the room it could grow into
            for x in range(c.max_width):
                if x >= c.width or y >= c.height:
                    x0, y0 = x * (CELL + GAP), y * (CELL + GAP)
                    cv.create_rectangle(x0, y0, x0 + CELL, y0 + CELL, outline=p["border"], dash=(2, 3))
        for s in c.slots:
            x0, y0 = s.x * (CELL + GAP), s.y * (CELL + GAP)
            fill = p["slot_bg"] if s.item else p["slot_empty"]
            if not s.enabled:
                fill = p["bg"]
            width, outline = (3, p["accent"]) if s is self.sel else (1, p["border"])
            if s.supercharged:
                width, outline = (3, p["super"]) if s is not self.sel else (3, p["accent"])
            cv.create_rectangle(x0, y0, x0 + CELL, y0 + CELL, fill=fill, outline=outline, width=width)
            if not s.enabled:
                cv.create_line(x0, y0, x0 + CELL, y0 + CELL, fill=p["border"])
                continue
            if s.item:
                name, cat = demo.ITEMS[s.item]
                cv.create_rectangle(x0 + 1, y0 + CELL - 4, x0 + CELL - 1, y0 + CELL - 1,
                                    fill=demo.CATEGORY_COLOURS[cat], width=0)
                img = self.app.icon(s.item, CELL - 8)
                if img is not None:
                    cv.create_image(x0 + CELL // 2, y0 + CELL // 2 - 2, image=img)
                else:
                    short = name if len(name) <= max(4, CELL // 9) else name[:max(3, CELL // 9 - 1)] + "."
                    cv.create_text(x0 + 5, y0 + 5, text=short, anchor="nw",
                                   font=self.app.f["slot"], fill=p["fg"])
                if demo.STACK[cat] > 1:
                    tx, ty = x0 + CELL - 4, y0 + CELL - 6
                    amount = self._fit_amount(s.amount, CELL - 8)
                    cv.create_text(tx + 1, ty + 1, text=amount, anchor="se",
                                   font=self.app.f["bold"], fill="#000000")
                    cv.create_text(tx, ty, text=amount, anchor="se",
                                   font=self.app.f["bold"], fill="#ffffff")
                if s.damaged:
                    cv.create_text(x0 + CELL - 5, y0 + 5, text="damaged", anchor="ne",
                                   font=self.app.f["small"], fill=p["danger"])

    def _fit_amount(self, n: int, width: int) -> str:
        """The amount as "7,350", or "7.3k" when the slot is too narrow for the full number."""
        full = f"{n:,}"
        if self.app.f["bold"].measure(full) <= width or n < 1000:
            return full
        return f"{n / 1000:.1f}k".replace(".0k", "k")

    def _slot_at(self, x: int, y: int) -> demo.Slot | None:
        c = self.container
        if not c:
            return None
        x, y = int(self.canvas.canvasx(x)), int(self.canvas.canvasy(y))
        step = getattr(self, "cell", 64) + GAP
        cx, cy = x // step, y // step
        return next((s for s in c.slots if s.x == cx and s.y == cy), None)

    # --- interaction --------------------------------------------------------------------

    def _hover(self, e) -> None:
        s = self._slot_at(e.x, e.y)
        if s and s.item:
            name, cat = demo.ITEMS[s.item]
            self.app.set_status(f"{name}  -  {cat}  -  {s.amount:,}")

    def _press(self, e) -> None:
        self.sel = self._slot_at(e.x, e.y)
        self._drag = self.sel if self.sel and self.sel.item else None
        self.draw()
        self._show_slot()

    def _release(self, e) -> None:
        target = self._slot_at(e.x, e.y)
        src, self._drag = self._drag, None
        if not src or not target or target is src:
            return
        if not self.app.allowed(EDIT):
            self.app.set_status("Moving items comes with inventory management (phase 7)")
            return
        src.item, target.item = target.item, src.item
        src.amount, target.amount = target.amount, src.amount
        self.sel = target
        self.draw()
        self._show_slot()
        self.app.set_status("Moved (prototype: nothing written)")

    def _actions(self) -> list[tuple[str, callable]]:
        s = self.sel
        return [("Move to another inventory or save...", lambda: self.app.pick_target(
                    demo.ITEMS[s.item][0] if s and s.item else "item", "Move")),
                ("Duplicate", lambda: self._status("Duplicated")),
                ("Delete", self._delete),
                ("Fill stack", lambda: self._status("Filled")),
                ("Repair", lambda: self._status("Repaired")),
                ("Supercharge this slot", self._supercharge),
                ("Add item here...", self._add)]

    def _context(self, e) -> None:
        self._press(e)
        m = tk.Menu(self, tearoff=False)
        ok = self.app.allowed(EDIT)
        for label, cmd in self._actions():
            m.add_command(label=label if ok else f"{label}  (later)", command=cmd,
                          state="normal" if ok else "disabled")
        m.tk_popup(e.x_root, e.y_root)

    def _show_slot(self) -> None:
        for w in self.detail.winfo_children()[1:]:
            w.destroy()
        ttk.Frame(self.detail, style="Card.TFrame", width=250, height=1).pack(side="bottom")
        s = self.sel
        if not s:
            ttk.Label(self.detail, text="Click a slot", style="CardMuted.TLabel").pack(anchor="w")
            return
        if s.item:
            name, cat = demo.ITEMS[s.item]
            img = self.app.icon(s.item, 128)
            if img is not None:
                ttk.Label(self.detail, image=img, style="Card.TLabel").pack(anchor="w", pady=(0, 6))
            ttk.Label(self.detail, text=name, style="Card.TLabel", font=self.app.f["h2"]).pack(anchor="w")
            facts = [("Category", cat), ("Amount", f"{s.amount:,} of {demo.STACK[cat]:,}"),
                     ("Id", s.item), ("Slot", f"{s.x + 1}, {s.y + 1}")]
            if s.supercharged:
                facts.append(("Slot", "supercharged"))
            if s.damaged:
                facts.append(("State", "damaged"))
        else:
            ttk.Label(self.detail, text="Empty slot", style="Card.TLabel", font=self.app.f["h2"]).pack(anchor="w")
            facts = [("Slot", f"{s.x + 1}, {s.y + 1}"), ("Enabled", "yes" if s.enabled else "no")]
        for k, v in facts:
            row = ttk.Frame(self.detail, style="Card.TFrame")
            row.pack(fill="x")
            ttk.Label(row, text=k, style="CardMuted.TLabel", width=10).pack(side="left")
            ttk.Label(row, text=v, style="Card.TLabel").pack(side="left")
        ttk.Separator(self.detail).pack(fill="x", pady=8)
        for label, cmd in self._actions():
            self.app.gate(ttk.Button(self.detail, text=label, command=cmd), EDIT).pack(fill="x", pady=2)

    def _status(self, verb: str) -> None:
        self.app.set_status(f"{verb} (prototype: nothing written)")

    def _delete(self) -> None:
        if self.sel:
            self.sel.item, self.sel.amount = None, 0
            self.draw()
            self._show_slot()
            self._status("Deleted")

    def _supercharge(self) -> None:
        if self.sel:
            self.sel.supercharged = not self.sel.supercharged
            self.draw()
            self._show_slot()

    def _add(self) -> None:
        def put(item: str, amount: int) -> None:
            target = self.sel if self.sel and not self.sel.item else next(
                (s for s in self.container.slots if not s.item and s.enabled), None)
            if target is None:
                self.app.set_status("No empty slot")
                return
            cat = demo.ITEMS[item][1]
            target.item, target.amount = item, min(amount, demo.STACK[cat])
            self.sel = target
            self.draw()
            self._show_slot()
            self._status(f"Added {demo.ITEMS[item][0]}")
        self.app.pick_item(put)

    def _sort(self, how: str) -> None:
        c = self.container
        filled = [(s.item, s.amount) for s in c.slots if s.item and s.enabled]
        keyf = {"By name": lambda t: demo.ITEMS[t[0]][0], "By category": lambda t: (demo.ITEMS[t[0]][1], demo.ITEMS[t[0]][0]),
                "By amount": lambda t: -t[1], "Stack duplicates together": lambda t: demo.ITEMS[t[0]][0]}[how]
        filled.sort(key=keyf)
        slots = [s for s in c.slots if s.enabled]
        for s in slots:
            s.item, s.amount = None, 0
        for s, (item, amount) in zip(slots, filled):
            s.item, s.amount = item, amount
        self.draw()
        self._status(f"Sorted {how.lower()}")

    def _resize(self) -> None:
        c = self.container
        win = tk.Toplevel(self)
        win.title("Resize inventory")
        win.configure(background=self.app.p["bg"])
        frm = ttk.Frame(win, padding=16)
        frm.pack()
        w, h = tk.IntVar(value=c.width), tk.IntVar(value=c.height)
        ttk.Label(frm, text=c.name, font=self.app.f["h2"]).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frm, text="Width").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Spinbox(frm, from_=1, to=c.max_width, textvariable=w, width=5).grid(row=1, column=1)
        ttk.Label(frm, text=f"max {c.max_width}", style="Muted.TLabel").grid(row=1, column=2, padx=6)
        ttk.Label(frm, text="Height").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Spinbox(frm, from_=1, to=c.max_height, textvariable=h, width=5).grid(row=2, column=1)
        ttk.Label(frm, text=f"max {c.max_height}", style="Muted.TLabel").grid(row=2, column=2, padx=6)
        src = ("from the game's data" if c.limit_source == "game data"
               else "from a hand-made table (the game data has no limit for this inventory)")
        ttk.Label(frm, text=f"Limits {src}.", style="Muted.TLabel", wraplength=300).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))

        def apply():
            nw, nh = min(w.get(), c.max_width), min(h.get(), c.max_height)
            keep = {(s.x, s.y): s for s in c.slots}
            c.slots = [keep.get((x, y), demo.Slot(x, y, None)) for y in range(nh) for x in range(nw)]
            c.width, c.height = nw, nh
            self.draw()
            win.destroy()

        ttk.Button(frm, text="Resize", style="Accent.TButton", command=apply).grid(row=4, column=2, pady=(12, 0))
