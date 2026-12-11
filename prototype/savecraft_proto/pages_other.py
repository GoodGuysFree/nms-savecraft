"""Saves, History, Account, Tools and Settings pages."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import demo, theme
from .widgets import Card, later_banner, make_sortable, scrolled_tree


def _title(page, text: str, sub: str) -> None:
    head = ttk.Frame(page)
    head.pack(fill="x")
    ttk.Label(head, text=text, font=page.app.f["title"]).pack(side="left")
    ttk.Label(head, text="   " + sub, style="Muted.TLabel").pack(side="left", pady=(6, 0))


def _facts(parent, rows, style="Card") -> None:
    for k, v in rows:
        r = ttk.Frame(parent, style=f"{style}.TFrame")
        r.pack(fill="x", pady=1)
        ttk.Label(r, text=k, style=f"{style}Muted.TLabel" if style == "Card" else "Muted.TLabel",
                  width=18).pack(side="left")
        ttk.Label(r, text=v, style=f"{style}.TLabel").pack(side="left")


class SavesPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        _title(self, "Saves", "every save on this computer, and how healthy it is")
        body = ttk.Frame(self, padding=(0, 8))
        body.pack(fill="both", expand=True)
        self.nb = ttk.Notebook(body)
        self.nb.pack(side="right", fill="both", padx=(10, 0))
        cols = [("name", "Save", 150), ("slot", "Slot", 40), ("mode", "Mode", 90), ("hours", "Hours", 50),
                ("last", "Last saved", 130), ("ver", "Game", 50), ("issues", "Attention", 110)]
        tf, self.tree = scrolled_tree(body, cols, show_tree=True, height=12)
        tf.pack(side="left", fill="both", expand=True)
        make_sortable(self.tree)
        self.tree.tag_configure("warn", foreground=app.p["warn"])
        for platform in ("steam", "xbox"):
            parent = self.tree.insert("", "end", iid=platform, open=True, values=(platform.title(),))
            for s in demo.SAVES:
                if s.platform == platform:
                    self.tree.insert(parent, "end", iid=s.id, values=(
                        s.name, s.slot, s.mode, s.hours, s.last_saved, s.game_version,
                        f"{len(s.issues)} to look at" if s.issues else ""), tags=("warn",) if s.issues else ())
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.selection_set("s1")
        self._fill(demo.SAVE_BY_ID["s1"])

    def _on_select(self, _e=None) -> None:
        sel = self.tree.selection()
        s = demo.SAVE_BY_ID.get(sel[0]) if sel else None
        if s:
            self._fill(s)

    def _fill(self, s: demo.Save) -> None:
        app = self.app
        for tab in self.nb.tabs():
            self.nb.forget(tab)
        # Overview
        ov = Card(self.nb, app, s.label)
        n = sum(a.save_id == s.id for a in demo.ASSETS)
        _facts(ov, [("Mode", s.mode), ("Play time", f"{s.hours} h"), ("Last saved", s.last_saved),
                    ("Game version", s.game_version), ("Galaxy", s.galaxy), ("Assets", f"{n} things")])
        ttk.Separator(ov).pack(fill="x", pady=8)
        ttk.Label(ov, text="Currencies", style="Card.TLabel", font=app.f["bold"]).pack(anchor="w")
        _facts(ov, [("Units", f"{s.units:,}"), ("Nanites", f"{s.nanites:,}"), ("Quicksilver", f"{s.quicksilver:,}")])
        row = ttk.Frame(ov, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        app.gate(ttk.Button(row, text="Edit currencies..."), 6).pack(side="left")
        app.gate(ttk.Button(row, text="Rename save..."), 6).pack(side="left", padx=4)
        app.gate(ttk.Button(ov, text="Duplicate as a new playthrough..."), 13).pack(anchor="w", pady=(10, 0))
        self.nb.add(ov, text="Overview")
        # Health
        h = Card(self.nb, app, "Health and update readiness")
        checks = [("ok", "Backed up in the vault", "latest version kept 2 hours ago"),
                  ("ok", "Game version known", f"{s.game_version}, data from the game-data export"),
                  ("ok" if not s.issues else "warn", "Problems found", "none" if not s.issues else "; ".join(s.issues))]
        for state, what, note in checks:
            r = ttk.Frame(h, style="Card.TFrame")
            r.pack(fill="x", pady=3)
            ttk.Label(r, text="OK " if state == "ok" else "!  ", style="Card.TLabel",
                      foreground=app.p["ok"] if state == "ok" else app.p["warn"], font=app.f["bold"]).pack(side="left")
            ttk.Label(r, text=what, style="Card.TLabel", font=app.f["bold"]).pack(side="left")
            ttk.Label(r, text="  " + note, style="CardMuted.TLabel").pack(side="left")
        app.gate(ttk.Button(h, text="Get ready for a game update"), 6).pack(anchor="w", pady=(10, 2))
        if any("corvette" in i for i in s.issues):
            app.gate(ttk.Button(h, text="Remove unused corvette layouts..."), 11).pack(anchor="w", pady=2)
        app.gate(ttk.Button(h, text="Optimize this save..."), 11).pack(anchor="w", pady=2)
        self.nb.add(h, text="Health")
        # Progress
        pr = Card(self.nb, app, "Missions and progress")
        if not app.allowed(10):
            later_banner(pr, "Progress fixes come in phase 10").pack(fill="x", pady=(0, 6))
        tf, t = scrolled_tree(pr, [("m", "Mission", 200), ("st", "Step", 140), ("flag", "", 90)], height=7)
        tf.pack(fill="both", expand=True)
        for m, st, flag in [("Lost in Transit", "Find the beacon", "stuck?" if s.issues else ""),
                            ("The Atlas Path", "Station 7 of 10", ""), ("Artemis", "Complete", ""),
                            ("Settlement: Haven's Rest", "Waiting for a decision", "")]:
            t.insert("", "end", values=(m, st, flag))
        row = ttk.Frame(pr, style="Card.TFrame")
        row.pack(fill="x", pady=(8, 0))
        app.gate(ttk.Button(row, text="Move to next step"), 10).pack(side="left")
        app.gate(ttk.Button(row, text="Reset this mission"), 10).pack(side="left", padx=4)
        self.nb.add(pr, text="Progress")
        # Location
        lo = Card(self.nb, app, "Where the player is")
        _facts(lo, [("Galaxy", s.galaxy), ("System", "Ostoyama-Jesen"), ("Planet", "Pemberton Prime"),
                    ("Portal address", "1A0B 7F2C 3D09"), ("Standing in", "a ship, landed")])
        app.gate(ttk.Button(lo, text="Get unstuck: move to a safe place..."), 10).pack(anchor="w", pady=(10, 2))
        app.gate(ttk.Button(lo, text="Go to a saved location..."), 10).pack(anchor="w", pady=2)
        self.nb.add(lo, text="Location")
        # Knowledge
        kn = Card(self.nb, app, "What this save knows")
        _facts(kn, [("Recipes", "1,204 of 1,866"), ("Technologies", "388 of 493"), ("Words: Gek", "412"),
                    ("Words: Korvax", "377"), ("Words: Vy'keen", "290"), ("Words: Atlas", "64"),
                    ("Words: Autophage", "51"), ("Glyphs", "16 of 16")])
        row = ttk.Frame(kn, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        app.gate(ttk.Button(row, text="Learn recipes..."), 6).pack(side="left")
        app.gate(ttk.Button(row, text="Learn words..."), 6).pack(side="left", padx=4)
        self.nb.add(kn, text="Knowledge")


class HistoryPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        _title(self, "History", "every version the vault keeps; compare any two, undo any change")
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        self.save = tk.StringVar(value=demo.SAVES[0].label)
        box = ttk.Combobox(bar, textvariable=self.save, values=[s.label for s in demo.SAVES],
                           state="readonly", width=32)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(bar, text="Compare the two selected", command=self.compare).pack(side="left", padx=8)
        app.gate(ttk.Button(bar, text="Undo the last Savecraft change"), 5).pack(side="left")
        app.gate(ttk.Button(bar, text="Put this version back..."), 6).pack(side="left", padx=8)
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.diff = tk.Text(body, width=46, background=app.p["card"], foreground=app.p["fg"],
                            relief="flat", padx=10, pady=10, wrap="word")
        self.diff.pack(side="right", fill="both", padx=(10, 0))
        cols = [("n", "#", 40), ("when", "When", 130), ("by", "By", 80), ("what", "What changed", 300)]
        tf, self.tree = scrolled_tree(body, cols, height=20)
        tf.pack(side="left", fill="both", expand=True)
        self.tree.configure(selectmode="extended")
        self.tree.tag_configure("sc", foreground=app.p["accent"])
        self.diff.tag_configure("add", background=app.p["diff_add"])
        self.diff.tag_configure("del", background=app.p["diff_del"])
        self.diff.tag_configure("h", font=app.f["bold"])
        self.refresh()

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        sid = next(s.id for s in demo.SAVES if s.label == self.save.get())
        for n, when, by, what in demo.history(sid):
            self.tree.insert("", "end", iid=str(n), values=(n, when, by, what),
                             tags=("sc",) if by == "Savecraft" else ())
        kids = self.tree.get_children()
        self.tree.selection_set(kids[:2])
        self.compare()

    def compare(self) -> None:
        sel = sorted(self.tree.selection(), key=int)
        self.diff.delete("1.0", "end")
        if len(sel) != 2:
            self.diff.insert("end", "Select two versions to compare.")
            return
        self.diff.insert("end", f"Version #{sel[0]} -> #{sel[1]}\n\n", "h")
        for tag, line in [("h", "Ships"), ("add", "+ Night Heron (Explorer, S) - moved in from Couch Save"),
                          ("h", "\nExosuit - Cargo"), ("del", "- Oxygen x 2,000"), ("add", "+ Oxygen x 4,000"),
                          ("add", "+ Warp Cell x 5"), ("h", "\nBases"), ("add", "+ 38 parts at Lakeside Farm"),
                          ("h", "\nCurrencies"), ("add", "+ 1,240,000 Units")]:
            self.diff.insert("end", line + "\n", tag)


class AccountPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        _title(self, "Account", "unlocks that apply to every save on one platform")
        self.banner = later_banner(self, "Account unlocks come in phase 10, account and travel")
        self.banner_shown = False
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Platform").pack(side="left")
        ttk.Combobox(bar, values=["Steam", "Xbox"], state="readonly", width=10).pack(side="left", padx=6)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        for group, rewards in demo.REWARDS.items():
            frame = ttk.Frame(nb, padding=8)
            tf, t = scrolled_tree(frame, [("on", "", 40), ("name", "Reward", 360), ("state", "", 140)], height=14)
            tf.pack(fill="both", expand=True)
            for i, r in enumerate(rewards):
                t.insert("", "end", values=("[x]" if i % 2 == 0 else "[ ]", r, "unlocked" if i % 2 == 0 else ""))
            row = ttk.Frame(frame, padding=(0, 6))
            row.pack(fill="x")
            app.gate(ttk.Button(row, text="Unlock selected"), 10).pack(side="left")
            app.gate(ttk.Button(row, text="Unlock all"), 10).pack(side="left", padx=4)
            app.gate(ttk.Button(row, text="Lock selected"), 10).pack(side="left")
            ttk.Label(row, text="The game must be restarted to see account changes.",
                      style="Muted.TLabel").pack(side="right")
            nb.add(frame, text=group)

    def on_show(self) -> None:
        if not self.app.allowed(10):
            self.banner.pack(fill="x", after=self.winfo_children()[0])
        else:
            self.banner.pack_forget()


class ToolsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        _title(self, "Tools", "for power users and helpers")
        grid = ttk.Frame(self, padding=(0, 10))
        grid.pack(fill="both", expand=True)
        cards = [
            ("Optimize a save", "Shrink a save by removing what the game no longer needs.", 11, "Optimize..."),
            ("Unused corvette layouts", "Find and remove corvette layouts no corvette uses.", 11, "Find..."),
            ("Edit many saves at once", "Apply one change, such as learning a recipe, to several saves.", 12, "Choose saves..."),
            ("Import a shared file", "Bring in a ship, multitool or base someone shared (Savecraft, NomNom or goatfungus files).", 9, "Import..."),
            ("Raw save data", "Browse the save as the game wrote it, with readable names.", 12, "Open..."),
        ]
        for i, (title, text, phase, button) in enumerate(cards):
            c = Card(grid, app, title)
            c.grid(row=i // 3, column=i % 3, sticky="nsew", padx=6, pady=6)
            ttk.Label(c, text=text, style="CardMuted.TLabel", wraplength=280, justify="left").pack(anchor="w")
            app.gate(ttk.Button(c, text=button), phase).pack(anchor="w", pady=(10, 0))
        mcp = Card(grid, app, "AI agents (MCP)")
        mcp.grid(row=1, column=2, sticky="nsew", padx=6, pady=6)
        ttk.Label(mcp, text="Let your own AI agents ask Savecraft about your saves while it runs. "
                            "Only this computer can connect.", style="CardMuted.TLabel",
                  wraplength=280, justify="left").pack(anchor="w")
        self.read = tk.BooleanVar(value=False)
        self.write = tk.BooleanVar(value=False)
        app.gate(ttk.Checkbutton(mcp, text="Agents may read my assets", variable=self.read,
                                 style="Card.TCheckbutton"), 4).pack(anchor="w", pady=(8, 0))
        app.gate(ttk.Checkbutton(mcp, text="Agents may make changes (each asks me first)", variable=self.write,
                                 style="Card.TCheckbutton"), 12).pack(anchor="w")
        ttk.Label(mcp, text="Address: 127.0.0.1:8765", style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))
        for col in range(3):
            grid.columnconfigure(col, weight=1)


class SettingsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        _title(self, "Settings", "")
        body = ttk.Frame(self, padding=(0, 10))
        body.pack(fill="both", expand=True)
        left = Card(body, app, "Appearance")
        left.pack(side="left", fill="y", padx=(0, 10))
        for value, label in (("system", "Follow Windows"), ("light", "Light"), ("dark", "Dark")):
            ttk.Radiobutton(left, text=label, value=value, variable=app.theme_choice,
                            command=self._retheme).pack(anchor="w")
        ttk.Label(left, text="Language", style="Card.TLabel", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
        ttk.Combobox(left, values=["English", "Deutsch", "Francais", "Espanol", "Japanese", "Korean"],
                     state="readonly", width=16).pack(anchor="w")
        ttk.Label(left, text="Vault folder", style="Card.TLabel", font=app.f["bold"]).pack(anchor="w", pady=(12, 2))
        ttk.Label(left, text="shared with NMS Save Vault", style="CardMuted.TLabel").pack(anchor="w")
        ttk.Button(left, text="Change...").pack(anchor="w", pady=4)
        right = Card(body, app, "Game data (from the game-data export)")
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="Item names, icons and limits for each game version. Illustrative values.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(0, 6))
        tf, t = scrolled_tree(right, [("rel", "Release", 120), ("steam", "Steam build", 110),
                                      ("xbox", "Xbox version", 110), ("date", "Released", 100)], height=8)
        tf.pack(fill="x")
        for row in demo.GAME_DATA:
            t.insert("", "end", values=row)
        ttk.Label(right, wraplength=520, justify="left", style="CardMuted.TLabel",
                  text="Inventory limits the game data does not hold (exosuit, exocraft, storage, "
                       "corvette chest) come from a hand-made table.").pack(anchor="w", pady=(10, 0))

    def _retheme(self) -> None:
        self.app.set_status("Theme changes apply on restart in the prototype")
        name = theme.resolve(self.app.theme_choice.get())
        self.app.p = theme.apply(self.app, name)
