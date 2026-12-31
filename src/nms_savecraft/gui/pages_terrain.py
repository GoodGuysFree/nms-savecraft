"""The Terrain page: how full each save's store of ground changes is, and what Savecraft can
free in it (:mod:`..terrainstore`). One save and one part of it (the main game, or its
expedition) at a time: a band saying whether new base parts still flatten the ground, four
meters (base areas, edits in base areas, terrain edits, terrain areas), the changes Savecraft can make,
ticked one by one or "Tick recommended", their effect counted before anything is written, and
"Add ticked to Changes": ONE held change for all of them, written by Apply All Changes like any
other. Under them, stacked: other players' bases the save keeps with the terrain copied from
them (removed only together, a held change too), the digs your bases keep away from their
buildings with Go there on each (a held change), and a read-only table by planet.

Words: "base areas" are protected terrain buffers, "terrain areas" buffers, "terrain edits"
edits; the technical words are in the tooltips."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import loadline, present, saveindex, terrainstore, travel, writer
from ..edits import EditError
from . import actions, listmenus, messagebox, savelist
from .itemactions import tip
from .scrolling import Scrolled
from .waiting import waits
from .widgets import Card, _widest, cell_tips, follow_save, make_sortable, px, scrolled_tree, \
    wrap_to

log = logging.getLogger(__name__)

ARROW = " \N{RIGHTWARDS ARROW} "
BOX, TICKED = "\N{BALLOT BOX}", "\N{BALLOT BOX WITH CHECK}"
OFF = "off"                     # a row with nothing to do, or one that cannot run now
MAIN, EXPEDITION = "base", "expedition"
GAME_RUNS = "Close No Man's Sky to change anything."

#: The four meters: (key, label, its tooltip, the most, the gate or None).
METERS = (
    ("protected", "Base areas",
     "Patches of ground in and around your bases that the game keeps changed for good. "
     "When 128 are in use, new floors and other base parts stop flattening the ground under "
     "them: the ground pokes through. (The game calls them protected terrain buffers.)",
     terrainstore.BUFFERS, terrainstore.GATE_BUFFERS),
    ("protected_edits", "Edits in base areas",
     "How many changes to the ground those base areas hold. Around 23,000, new base parts "
     "are expected to stop flattening the ground too (not yet tried in the game). These are "
     "changes to the ground, not base parts.",
     terrainstore.EDITS, terrainstore.GATE_EDITS),
    ("edits", "Terrain edits",
     "Every change to the ground this save remembers: holes you dug, ground you flattened, "
     "floors you built, and ground copied from other players' bases you visited. At 30,000 "
     "the game starts forgetting the oldest changes outside your bases, and those holes fill "
     "back in.",
     terrainstore.EDITS, None),
    ("buffers", "Terrain areas",
     "The game keeps the changes to the ground in up to 256 patches, each around one spot. "
     "When all 256 are in use, it reuses the least used patch outside your bases. (The game "
     "calls them terrain buffers.)",
     terrainstore.BUFFERS, None),
)
#: What to know of each change, in a line.
KNOW = {"repeats": "the same change stored twice or more; the ground looks the same",
        "orphans": "kept for bases you no longer have; the ground looks the same",
        "merge": "fewer, larger base areas; the ground looks the same",
        "far": "holes you dug far from your bases fill back in",
        "repack": "fewer, larger patches; the ground looks the same",
        "near": "your digs near your bases are kept for good; uses base areas"}
NOTHING = {"repeats": "none found", "orphans": "none found", "merge": "none to merge",
           "far": "none found", "repack": "none to repack", "near": "none found"}
PART_TIP = ("A save that played an expedition keeps the expedition's world apart from the "
            "main game's. Each remembers its own changes to the ground, with its own limits.")
DIGS_TITLE = "Digs away from your bases' buildings"
DIGS_ABOUT = ("Some holes and mounds you made with the Terrain Manipulator near a base are kept "
              "for good, as base areas, and they stay kept even after you delete the base "
              "(tested in the game). Here are the kept ones away from the buildings, which are "
              "hard to find. Go there "
              "takes you to one. To fill a hole back in, use the Terrain Manipulator's Restore "
              "mode there, on all of it: a hole restored whole is gone from the save, and when "
              "it was all its base area held, that base area is freed (tested in the game). "
              "Restoring only the top of a deep hole leaves the rest dug underneath: restore a "
              "deep hole from the bottom up.")
DIGS_TIP = ("Changes to the ground made with the Terrain Manipulator inside base areas, more "
            "than 20 u from every part of your bases. Changes that lie close together are "
            "one dig.")
DELETED = "Left by a deleted base"
GO_TIP = ("Puts a trip on the Changes page: when you load the save, you stand at the dig. For "
          "ground a deleted base left, you arrive in your ship above it and fly down. The "
          "save is changed only when you click Apply All Changes. Tested in the game for a dig "
          "a base keeps (you land about 2 u from it); for ground a deleted base left, not yet "
          "tried.")
#: Each column of the digs table, and its tooltip.
DIG_TIPS = {
    "base": "The base the dig belongs to: the nearest base of yours, within 1,050 u.",
    "planet": "The planet the dig is on.",
    "distance": "How far it is from the base, along the ground (the game's u, about a metre "
                "each).",
    "direction": "Which way it is from the base: north is towards the planet's north pole, "
                 "as the game's latitude shows.",
    "latlong": "Its latitude and longitude, as the game shows them in the ship and in the "
               "Analysis Visor.",
    "edits": "How many changes to the ground it holds.",
    "frees": "Whether restoring all of this dig frees a base area: yes when the dig is all its "
             "base area holds (tested in the game). Where the area also keeps other changes, "
             "the area stays.",
}
FREES_NOTE = "Restoring all of these digs, each one whole, frees {n} base area{s}."

#: One planet holding this share of a store's edits or more is named under By planet (an idea
#: from a contributor's terrain tool, GGF 2026-12-29).
HEAVY_SHARE = 0.25
HEAVY_NOTE = "{planet} holds {pct}% of the terrain edits listed here."


def heavy_planets(planets, total: int) -> list:
    """The planets holding :data:`HEAVY_SHARE` of ``total`` edits or more, the most first;
    none when there is only one planet (it holds them all)."""
    planets = list(planets)
    if total <= 0 or len(planets) < 2:
        return []
    return sorted((p for p in planets if p.edits / total >= HEAVY_SHARE),
                  key=lambda p: -p.edits)


def frees_words(n: int) -> str:
    """The digs table's "Frees a base area" cell."""
    return "No" if not n else "Yes" if n == 1 else f"Yes, {n}"


HOLD_TIP = ("Puts the ticked changes on the Changes page, as one change. The save is changed "
            "only when you click Apply All Changes; until then you can take it back there.")


def fit_columns(tree: ttk.Treeview) -> None:
    """Each column as wide as its heading or widest cell, so the table is as wide as what it
    shows, not the page (GGF 2026-12-26)."""
    for cid in tree["columns"]:
        if not tree.column(cid, "stretch") and cid == "tick":
            continue
        tree.column(cid, width=max(_widest(tree, cid), px(tree, 40)), stretch=False)
    tree.user_layout = True             # the window's width no longer shares itself out
    # Tk works out a table's width again only when its columns are set again (a zoom did it:
    # GGF 2026-12-26, the last column was cut off until then)
    tree.configure(displaycolumns=tree.cget("displaycolumns"))


def _n(v: int) -> str:
    return f"{v:,}"


def _areas(n: int, kind: str = "") -> str:
    return f"{n} {kind}area{'s' if n != 1 else ''}"


def planet_label(root: dict, data, address: int, elsewhere: dict | None = None) -> str:
    """A planet's name as the save knows it, else as the player named it in another save
    (``elsewhere``), else the game's (from its discovery), else its portal glyphs, in hex."""
    galaxy = (address >> 32) & 0xFF
    system = (address & 0xFFF, (address >> 24) & 0xFF, (address >> 12) & 0xFFF,
              (address >> 40) & 0xFFF)
    try:
        name = loadline.planet_name(root, data, galaxy, system, (address >> 52) & 0xF,
                                    elsewhere)
    except (KeyError, TypeError, ValueError):
        name = None
    return name or f"portal glyphs {present.portal_glyphs(f'{address:X}')} (hex)"


class TerrainPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.context = MAIN
        self.planner: terrainstore.Planner | None = None
        self.items: dict[str, terrainstore.Item] = {}
        self.others: list[terrainstore.Other] = []
        self.ticked: dict[tuple, set] = {}          # (place, part) -> the changes ticked
        self.base_ticks: dict[tuple, set] = {}      # (place, part) -> the bases ticked
        self._held_note = ""                        # what the effect line says after Optimize
        self.parts: tuple = (MAIN,)
        self._note = ""
        self._planets: list = []
        self._digs: list = []
        self._labels: dict = {}
        self._played = MAIN
        self._build()

    # --- building -------------------------------------------------------------------------------

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Terrain", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the changes to the ground a save remembers, and how to make "
                             "room for more", style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8, 0, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=48)
        self.save_box.pack(side="left", padx=(4, 16))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        ttk.Label(top, text="Part:").pack(side="left")
        self.part = tk.StringVar(value=MAIN)
        self.main_btn = ttk.Radiobutton(top, text="Main game", value=MAIN, variable=self.part,
                                        command=self._part_picked)
        self.main_btn.pack(side="left", padx=(4, 0))
        self.exp_btn = ttk.Radiobutton(top, text="Expedition part", value=EXPEDITION,
                                       variable=self.part,
                                       command=self._part_picked)
        self.exp_btn.pack(side="left")
        hint = ttk.Label(top, text="the main game and an expedition each have their own limits",
                         style="Muted.TLabel")
        hint.pack(side="left", padx=(8, 0))
        tip(hint, PART_TIP)
        # its save list's platforms and order, its own (each page keeps its own state)
        self.filter = savelist.SaveFilter(self.app, "terrain", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))

        view = Scrolled(self, self.app)
        view.pack(fill="both", expand=True)
        body = view.inner
        self.band = ttk.Label(body, style="Later.TLabel", justify="left")
        self.band.pack(fill="x", pady=(2, 6))
        wrap_to(self.band, body, pad=px(self, 24))

        card = Card(body, self.app)
        card.pack(fill="x")
        self.meters: dict[str, dict] = {}
        for row, (key, label, words, _most, _gate) in enumerate(METERS):
            name = ttk.Label(card, text=label, style="Card.TLabel", cursor="question_arrow")
            name.grid(row=row, column=0, sticky="w", pady=3)
            tip(name, words)
            canvas = self.app.paint(tk.Canvas(card, width=px(self, 330), height=px(self, 18),
                                              highlightthickness=0, borderwidth=0),
                                    background="card")
            canvas.grid(row=row, column=1, sticky="w", padx=12, pady=3)
            number = ttk.Label(card, style="Card.TLabel")
            number.grid(row=row, column=2, sticky="w")
            state = ttk.Label(card, style="Card.TLabel", font=self.app.f["bold"])
            state.grid(row=row, column=3, sticky="w", padx=12)
            note = ttk.Label(card, style="CardMuted.TLabel")
            note.grid(row=row, column=4, sticky="w")
            self.meters[key] = {"canvas": canvas, "number": number, "state": state, "note": note}
        card.columnconfigure(4, weight=1)

        head2 = ttk.Frame(body)
        head2.pack(fill="x", pady=(12, 4))
        ttk.Label(head2, text="What Savecraft can free", font=self.app.f["h2"]).pack(side="left")
        ttk.Label(head2, text="   tick what you want; nothing changes until you apply it on "
                              "the Changes page", style="Muted.TLabel").pack(side="left")
        # Tick recommended and Untick all sit with Optimize, under the ticks (GGF 2026-12-26)
        self.rec_btn = ttk.Button(body, text="Tick recommended", command=self.tick_recommended)
        self.untick_btn = ttk.Button(body, text="Untick all", command=self.untick_all)
        tip(self.rec_btn, "Ticks the recommended changes this save has: they free room and "
                          "leave the ground looking exactly the same.")
        tip(self.untick_btn, "Unticks every change in the list.")
        frame, self.tree = scrolled_tree(body, [("tick", "", 34), ("change", "Change", 330),
                                                ("effect", "Effect", 230),
                                                ("know", "What to know", 380)],
                                         height=len(terrainstore.ORDER))
        self.tree.column("tick", anchor="center", stretch=False)
        frame.pack(anchor="w")          # as wide as its columns, not the page (GGF 2026-12-26)
        self.app.paint_tag(self.tree, OFF, foreground="disabled_fg")
        self.tree.bind("<Button-1>", self._click, add="+")
        self.tree.bind("<space>", lambda e: self._toggle_selected())
        cell_tips(self.tree, "change", self.explain)        # each change, in full
        cell_tips(self.tree, "know", self.explain)

        # right under the ticks: what they do, and the button that does it (GGF 2026-12-26)
        foot = ttk.Frame(body)
        foot.pack(fill="x", pady=(6, 0))
        self.hold_btn = ttk.Button(foot, text="Optimize", style="Accent.TButton",
                                   command=self.hold)
        self.hold_btn.pack(side="left")
        tip(self.hold_btn, HOLD_TIP)
        for b in (self.rec_btn, self.untick_btn):
            b.pack(in_=foot, side="left", padx=(6, 0))
            b.lift(foot)                # made before the row: drawn above it, not under it
        self.untick_btn.lift(self.rec_btn)      # Tab goes as they are drawn (review 3 G5)
        # the effect on a line of its own: beside the buttons its end was cut off (G2)
        self.effect = ttk.Label(body, justify="left")
        self.effect.pack(fill="x", pady=(4, 0))
        wrap_to(self.effect, body, pad=px(self, 24))

        head3 = ttk.Frame(body)
        head3.pack(fill="x", pady=(16, 4))
        self.others_head = ttk.Label(head3, text="Other players' bases", font=self.app.f["h2"])
        self.others_head.pack(side="left")
        about = ttk.Label(body, style="Muted.TLabel", justify="left",
                          text="When you visit another player's base, your save keeps a copy of "
                               "it and of the ground they changed around it. These copies take "
                               "room. Remove one, and the game downloads a fresh copy the next "
                               "time you visit that base while online.")
        about.pack(fill="x")
        wrap_to(about, body, pad=px(self, 24))
        frame, self.bases = scrolled_tree(body, [("tick", "", 34), ("name", "Base", 300),
                                                 ("planet", "Planet", 230),
                                                 ("edits", "Terrain edits", 110),
                                                 ("repeats", "Repeated", 90)], height=6)
        self.bases.column("tick", anchor="center", stretch=False)
        for col in ("edits", "repeats"):
            self.bases.column(col, anchor="e")
        frame.pack(anchor="w", pady=(4, 0))
        make_sortable(self.bases)
        self.bases.column("name", stretch=False)            # the planet takes the room left
        cell_tips(self.bases, "edits", lambda iid: "Changes to the ground copied with this base.")
        cell_tips(self.bases, "repeats", lambda iid: "Of those, how many are stored more than "
                                                     "once (the same change saved again).")
        self.app.paint_tag(self.bases, OFF, foreground="disabled_fg")
        self.bases.bind("<Button-1>", self._base_click, add="+")
        self.bases.bind("<space>", lambda e: self._toggle_bases())
        foot2 = ttk.Frame(body)
        foot2.pack(fill="x", pady=(6, 0))
        self.remove_btn = ttk.Button(foot2, text="Remove ticked bases with their terrain...",
                                     command=self.remove_bases)
        self.remove_btn.pack(side="left")
        ttk.Label(foot2, text="   A base always goes together with its ground, never one "
                              "without the other.", style="Muted.TLabel").pack(side="left")

        self.digs_head = ttk.Label(body, text=DIGS_TITLE, font=self.app.f["h2"])
        self.digs_head.pack(anchor="w", pady=(16, 4))
        tip(self.digs_head, DIGS_TIP)
        about = ttk.Label(body, style="Muted.TLabel", justify="left", text=DIGS_ABOUT)
        about.pack(fill="x")
        wrap_to(about, body, pad=px(self, 24))
        frame, self.digs = scrolled_tree(body, [("base", "Base", 260), ("planet", "Planet", 220),
                                                ("distance", "Distance", 90),
                                                ("direction", "Direction", 90),
                                                ("latlong", "Latitude, longitude", 140),
                                                ("edits", "Changes", 80),
                                                ("frees", "Frees a base area", 120)], height=6)
        for col in ("distance", "direction", "latlong", "edits", "frees"):
            self.digs.column(col, anchor="center")
        frame.pack(anchor="w", pady=(4, 0))
        make_sortable(self.digs)
        for col, words in DIG_TIPS.items():
            cell_tips(self.digs, col, lambda iid, w=words, c=col: self._dig_tip(iid, c, w))
        listmenus.on_right(self.digs, self._dig_menu)
        self.digs.bind("<Double-Button-1>", self._dig_double, add="+")
        self.digs.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        foot3 = ttk.Frame(body)
        foot3.pack(fill="x", pady=(6, 0))
        self.go_btn = ttk.Button(foot3, text="Go there", command=self.go_to_dig)
        self.go_btn.pack(side="left")
        tip(self.go_btn, GO_TIP)
        self.frees_note = ttk.Label(foot3, text="", style="Muted.TLabel")
        self.frees_note.pack(side="left", padx=(12, 0))

        planets_head = ttk.Label(body, text="By planet", font=self.app.f["h2"])
        planets_head.pack(anchor="w", pady=(16, 4))
        tip(planets_head, "Each planet where this save remembers changes to the ground: your "
                          "bases there, its base areas (and how many of them deleted bases "
                          "left behind), its patches and its changes to the ground.")
        frame, self.planets = scrolled_tree(body, [("planet", "Planet", 260),
                                                   ("bases", "Your bases", 90),
                                                   ("protected", "Base areas", 90),
                                                   ("orphans", "Left by deleted bases", 150),
                                                   ("buffers", "Terrain areas", 100),
                                                   ("edits", "Terrain edits", 100),
                                                   ("share", "Share", 70)], height=8)
        for col in ("bases", "protected", "orphans", "buffers", "edits", "share"):
            self.planets.column(col, anchor="center")
        frame.pack(anchor="w", pady=(0, 2))
        self.heavy_note = ttk.Label(body, text="", style="Muted.TLabel", justify="left")
        self.heavy_note.pack(anchor="w", pady=(0, 8))
        make_sortable(self.planets)
        self._fill()

    # --- the save and the part ------------------------------------------------------------------

    def _refill_saves(self) -> None:
        if self.snap is not None:
            self.on_snapshot(self.snap)

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        keep = self._chosen()
        self.saves = [s for s in self.filter.shown(snap.live.saves)
                      if writer.changed_place(s.place)]
        # ticks of a save no longer listed can never be seen or cleared again (review 3 G4)
        live = {s.place for s in snap.live.saves}
        for held_ticks in (self.ticked, self.base_ticks):
            for key in [k for k in held_ticks if k[0] not in live]:
                del held_ticks[key]
        self.save_box.configure(values=[snap.picker_label_of(s) for s in self.saves])
        at = next((i for i, s in enumerate(self.saves) if keep is not None and s.place == keep), 0)
        if self.saves:
            self.save_box.current(at)
        else:
            self.save_box.set("")
        follow_save(self.app, self.saves, self.save_box, self._chosen(),
                    in_view=self.app.current == "terrain")
        if self.winfo_ismapped():
            self.read()

    def on_show(self) -> None:
        follow_save(self.app, self.saves, self.save_box, self._chosen())
        self.read()

    def on_held(self) -> None:
        self._held_note = ""            # applied or taken back: the note is no longer true (G3)
        if self.winfo_ismapped():
            self.read()

    def on_zoom(self) -> None:
        """The text grew or shrank: each table fits it again (review 3 G1)."""
        for tree in (self.tree, self.bases, self.digs, self.planets):
            fit_columns(tree)

    def on_read_only(self) -> None:
        self._buttons()

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        self._held_note = ""            # it was said of the save before (G3)
        self.app.pick_save(self._chosen())
        self.read()

    def _part_picked(self) -> None:
        self._held_note = ""
        self.context = self.part.get()
        self.read()

    def _chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    def _key(self) -> tuple:
        return (self._chosen(), self.context)

    @waits
    def read(self) -> None:
        """Read the chosen save as held now, and work out its part."""
        place, snap = self._chosen(), self.snap
        self.planner, self.items, self.others, self._planets = None, {}, [], []
        self._digs = []
        if place is None or snap is None:
            self._note = "No save Savecraft changes is here."
            self._fill()
            return
        store, data = self.app.held, snap.data
        wanted = self.context
        elsewhere = saveindex.given_planet_names(snap.live.saves, skip=place)

        def work():
            root = writer.root_seen(store, place)
            parts = tuple(p for p in (MAIN, EXPEDITION) if terrainstore.has_part(root, p))
            context = wanted if wanted in parts else (parts[0] if parts else MAIN)
            if not parts:
                return root, parts, context, None, "", {}
            try:
                planner = terrainstore.Planner(root, context)
            except EditError as exc:
                return root, parts, context, None, str(exc), {}
            items = {i.key: i for i in planner.items()}
            others = [o for o in planner.others() if o.edits]
            planets = planner.planets()
            digs = planner.digs()
            labels = {a: planet_label(root, data, a, elsewhere)
                      for a in {p.address for p in planets} | {o.address for o in others}
                      | {d.address for d in digs}}
            return root, parts, context, planner, "", {"items": items, "others": others,
                                                       "planets": planets, "labels": labels,
                                                       "digs": digs,
                                                       "played": travel.active_context(root)}

        try:
            root, parts, context, planner, why, found = actions.busy(
                self.app, "Reading the terrain...", work)
        except (OSError, ValueError, api.SaveDecodeError) as exc:
            log.warning("terrain: the save could not be read: %s", exc)
            self._note = "This save could not be read."
            self._fill()
            return
        self.parts, self.context = parts, context
        self.part.set(context)
        self.planner = planner
        self._note = why or ("" if parts else "This save keeps no terrain edits.")
        self.items = found.get("items", {})
        self.others = found.get("others", [])
        self._planets = found.get("planets", [])
        self._digs = found.get("digs", [])
        self._labels = found.get("labels", {})
        self._played = found.get("played", "base")
        self._fill()

    # --- showing --------------------------------------------------------------------------------

    def _ticks(self) -> set:
        return self.ticked.setdefault(self._key(), set())

    def _fill(self) -> None:
        has_exp = EXPEDITION in self.parts
        self.exp_btn.state(["!disabled"] if has_exp else ["disabled"])
        self.exp_btn.configure(text="Expedition part" + (
            " (not played now)" if has_exp and getattr(self, "_played", "base") != "expedition"
            else ""))
        tip(self.exp_btn, "" if has_exp else "This save has no expedition part.")
        p = self.planner
        now = p.readout() if p is not None else None
        self._band(now)
        self._draw_meters(now)
        self.tree.delete(*self.tree.get_children())
        ticks = self._ticks()
        for key in terrainstore.ORDER:
            item = self.items.get(key)
            if item is None:
                self.tree.insert("", "end", iid=key, values=("", terrainstore.TITLES[key], "",
                                                             ""), tags=(OFF,))
                continue
            title = terrainstore.TITLES[key] + ("   (recommended)"
                                                if key in terrainstore.RECOMMENDED else "")
            self.tree.insert("", "end", iid=key, values=(BOX, title, self._effect_of(item, now),
                                                         KNOW[key]))
        ticks &= {k for k in self.items if self.items[k].buffers}
        self._show_ticks()
        fit_columns(self.tree)          # once a fill, not at every tick (review 3 G6)
        self._fill_others()
        self._fill_digs()
        self._fill_planets()

    def _band(self, now) -> None:
        if now is None:
            self.band.configure(text=self._note or "Choose a save.", style="Later.TLabel")
            return
        state = now.state
        if state == "over":
            text, style = ("Full: new floors and other base parts no longer flatten the ground "
                           "under them. Free some room below."), "LaterDanger.TLabel"
        elif state == "close":
            n = now.left
            text, style = (f"Almost full: {n} more base area{'s' if n != 1 else ''}, then new "
                           f"floors and other base parts stop flattening the ground under "
                           f"them. Free some room below.", "Later.TLabel")
        else:
            idle = not any(i.buffers for i in self.items.values())
            text, style = ("Fine: there is room to build." + (" Nothing here needs freeing."
                                                              if idle else "")), \
                "LaterOk.TLabel"
        if self.context == EXPEDITION and self._played != "expedition":
            text = "Expedition part: the game is not playing it now. " + text
        self.band.configure(text=text, style=style)

    def _draw_meters(self, now, after=None) -> None:
        for key, _label, _words, most, gate in METERS:
            m = self.meters[key]
            c: tk.Canvas = m["canvas"]
            c.delete("all")
            w, h = int(c.cget("width")), int(c.cget("height"))
            pal = self.app.p
            c.create_rectangle(0, 3, w - 1, h - 3, fill=pal["heading_bg"], outline=pal["border"])
            if now is None:
                for part in ("number", "state", "note"):
                    m[part].configure(text="")
                continue
            v = getattr(now, key)
            a = getattr(after, key) if after is not None else None
            limit = gate or most
            shown = a if a is not None else v
            frac = shown / limit if limit else 0
            colour = pal["danger"] if frac >= 1 else pal["warn"] if frac >= 0.9 else pal["ok"]
            x = lambda n: min(w - 1, round((w - 1) * n / most))     # noqa: E731
            if a is not None and a < v:      # what the ticked changes free: striped
                c.create_rectangle(x(a), 3, x(v), h - 3, fill=pal["muted"], outline="",
                                   stipple="gray25")
            c.create_rectangle(0, 3, x(shown), h - 3, fill=colour, outline="")
            if gate:
                c.create_line(x(gate), 0, x(gate), h, fill=pal["fg"], width=2)
            if a is not None and a != v:
                number = f"{_n(v)}{ARROW}{_n(a)}"
            else:
                number = _n(v)
            m["number"].configure(text=f"{number} / {_n(limit)}" + (" limit" if gate else ""))
            if gate:
                word = "Over the limit" if frac >= 1 else "Close" if (
                    key == "protected" and shown >= terrainstore.CLOSE_BUFFERS) or (
                    key == "protected_edits" and shown >= terrainstore.CLOSE_EDITS) else "Fine"
            else:
                word = "Full" if frac >= 0.99 else "Nearly full" if frac >= 0.9 else "Fine"
            m["state"].configure(text=word, style={"Fine": "CardOk.TLabel",
                                                   "Nearly full": "CardWarn.TLabel",
                                                   "Close": "CardWarn.TLabel",
                                                   "Full": "CardWarn.TLabel"}.get(
                word, "CardDanger.TLabel"))
            note = ""
            if key == "protected":
                note = "new base parts stop flattening at 128"
            elif key == "edits" and word == "Full":
                note = "the game drops old digs outside base areas when it saves"
            m["note"].configure(text=note)

    def _effect_of(self, item, now) -> str:
        if not item.buffers:
            return NOTHING[item.key]
        a = item.after
        if item.key == "repeats":
            return f"Terrain edits {_n(now.edits)}{ARROW}{_n(a.edits)}"
        if item.key in ("orphans", "merge"):
            return f"Base areas {now.protected}{ARROW}{a.protected}"
        if item.key == "far":
            return f"Terrain edits \N{MINUS SIGN}{_n(item.edits)}"
        if item.key == "repack":
            return f"Terrain areas {now.buffers}{ARROW}{a.buffers}"
        return f"Base areas +{item.buffers}"

    def _near_ok(self, ticks: set) -> bool:
        p = self.planner
        return p is not None and p.after(ticks | {"near"}) is not None

    def _show_ticks(self) -> None:
        """The tick column, the near-base row's room, the effect line and the buttons."""
        ticks = self._ticks()
        near = self.items.get("near")
        if near is not None and near.buffers:
            ok = self._near_ok(ticks - {"near"})
            if not ok:
                ticks.discard("near")
            know = (f"uses {near.buffers} base areas; your digs there stay" if ok else
                    "needs room: free base areas first (it would reach 128)")
            self.tree.set("near", "know", know)
        for key in terrainstore.ORDER:
            if not self.tree.exists(key):
                continue
            item = self.items.get(key)
            usable = item is not None and item.buffers and (key != "near" or self._near_ok(
                ticks - {"near"}))
            self.tree.item(key, tags=() if usable else (OFF,))
            self.tree.set(key, "tick", (TICKED if key in ticks else BOX) if item is not None
                          else "")
        p = self.planner
        after = p.after(ticks) if p is not None and ticks else None
        now = p.readout() if p is not None else None
        self._draw_meters(now, after)
        if after is None or now is None:
            self.effect.configure(text=self._held_note or "Tick changes to see their effect "
                                                          "here.", style="Muted.TLabel")
        else:
            st = {"over": "over the limit", "close": "close", "fine": "fine"}[after.state]
            n = len(ticks)
            self.effect.configure(
                style="TLabel",
                text=(f"After the {n} ticked: Base areas {now.protected}{ARROW}{after.protected} "
                      f"({st}) \N{MIDDLE DOT} Edits in base areas {_n(now.protected_edits)}{ARROW}"
                      f"{_n(after.protected_edits)} \N{MIDDLE DOT} Terrain edits "
                      f"{_n(now.edits)}{ARROW}{_n(after.edits)} \N{MIDDLE DOT} Terrain areas "
                      f"{now.buffers}{ARROW}{after.buffers}"))
        self._buttons()


    def _buttons(self) -> None:
        ro = bool(getattr(self.app, "read_only", False))
        ticks = self._ticks()
        if ticks:
            self._held_note = ""
        self._say_pending()
        self.hold_btn.state(["!disabled"] if ticks and not ro else ["disabled"])
        tip(self.hold_btn, GAME_RUNS if ro else HOLD_TIP if ticks else "Tick a change first.")
        usable = [k for k in terrainstore.RECOMMENDED
                  if self.items.get(k) is not None and self.items[k].buffers]
        self.rec_btn.state(["!disabled"] if usable else ["disabled"])
        self.untick_btn.state(["!disabled"] if ticks else ["disabled"])
        chosen = self._base_ticks()
        n = len(chosen)
        self.remove_btn.configure(text=f"Remove {n} ticked base{'s' if n != 1 else ''} with "
                                       f"their terrain..." if n else
                                  "Remove ticked bases with their terrain...")
        self.remove_btn.state(["!disabled"] if n and not ro else ["disabled"])
        tip(self.remove_btn, GAME_RUNS if ro else "" if n else "tick a base first")
        why = self._go_why()
        self.go_btn.state(["disabled"] if why else ["!disabled"])
        tip(self.go_btn, why or GO_TIP)

    def _say_pending(self) -> None:
        """Choices ticked in any save or part that are no change yet: the page list marks the
        page, and closing asks first."""
        lines = []
        for key in sorted({*self.ticked, *self.base_ticks}, key=str):
            changes = len(self.ticked.get(key, ()))
            bases = len(self.base_ticks.get(key, ()))
            if not (changes or bases):
                continue
            said = []
            if changes:
                said.append(f"{changes} change{'s' if changes != 1 else ''} ticked "
                            f"(Optimize not clicked)")
            if bases:
                said.append(f"{bases} other player{'s' if bases != 1 else ''}' "
                            f"base{'s' if bases != 1 else ''} ticked (Remove not clicked)")
            lines.append(f"Terrain, {self._save_words(key)}: " + " and ".join(said))
        mark = getattr(self.app, "mark_pending", None)
        if mark is not None:
            mark("terrain", "\n\N{BULLET} ".join(lines))

    def _save_words(self, key: tuple) -> str:
        """Which save and part ticks belong to, as the Save box names it (review 3 G4)."""
        place, context = key
        snap = self.snap
        save = next((s for s in (snap.live.saves if snap is not None else ())
                     if s.place == place), None)
        name = snap.picker_label_of(save).strip() if save is not None else "a save"
        return name + (", expedition part" if context == EXPEDITION else "")

    def explain(self, key: str) -> str:
        """What change ``key`` does, in words for a player who never heard of terrain edits:
        the details card and the row's tooltip."""
        item = self.items.get(key) if self.planner is not None else None
        if item is None:
            return ""
        now = self.planner.readout()
        b, e = item.buffers, item.edits
        texts = {
            "repeats": f"{_n(e)} changes to the ground are stored more than once: the same "
                       f"change, saved again and again. Most come from the ground copied from "
                       f"other players' bases you visited. Savecraft keeps one of each, so the "
                       f"ground looks exactly the same.",
            "orphans": f"Changes to the ground a base made can stay kept for good after the "
                       f"base is gone, and still count as base areas. (When you delete a base "
                       f"now, the game keeps the holes dug near it with the Terrain "
                       f"Manipulator; older ones can also hold the ground under its floors.) "
                       f"{b} such {'areas are' if b != 1 else 'area is'} far from every base "
                       f"you have now. Savecraft leaves the ground as it is, but stops counting "
                       f"{'them' if b != 1 else 'it'} as base areas. Tested in game: new "
                       f"floors flatten the ground again afterwards.",
            "merge": f"Base areas that lie close together on one planet are joined into fewer, "
                     f"larger ones holding the same changes: "
                     f"{now.protected - item.after.protected} fewer. The ground looks the "
                     f"same.",
            "far": f"Forgets {_n(e)} changes to the ground more than 200 u from every base of "
                   f"yours ({_areas(b)}). Holes you dug there fill back in the next time you "
                   f"go there. The ground around other players' bases is left alone: it goes "
                   f"only together with their base, in the list below.",
            "repack": f"Puts each planet's changes to the ground into as few patches as they "
                      f"fit, freeing {now.buffers - item.after.buffers} of the 256. The ground "
                      f"looks the same.",
            "near": f"{_areas(b).capitalize()} of digs within 50 u of your bases "
                    f"{'are' if b != 1 else 'is'} not kept for good: when the save is full, the "
                    f"game may forget them, and the holes fill in. This keeps them for good by "
                    f"making them base areas. It uses {_areas(b, 'base ')}, so it can be "
                    f"ticked only when the other changes leave room under 128.",
        }
        if not b and key in ("orphans", "far", "near") and self.planner.lost:
            return (f"{terrainstore.TITLES[key]}: Savecraft leaves this alone in this save: "
                    f"{terrainstore.LOST}.")
        return texts[key] if b else f"{terrainstore.TITLES[key]}: {NOTHING[key]} in this part."

    # --- ticking --------------------------------------------------------------------------------

    def _click(self, e) -> str | None:
        iid = self.tree.identify_row(e.y)
        if iid and self.tree.identify_column(e.x) == "#1":
            self.toggle(iid)
            return "break"
        return None

    def _toggle_selected(self) -> str:
        for iid in self.tree.selection():
            self.toggle(iid)
        return "break"

    def toggle(self, key: str) -> None:
        if OFF in self.tree.item(key, "tags"):
            return
        ticks = self._ticks()
        if key in ticks:
            ticks.discard(key)
        else:
            ticks.add(key)
        self._show_ticks()

    def tick_recommended(self) -> None:
        ticks = self._ticks()
        ticks.clear()
        ticks.update(k for k in terrainstore.RECOMMENDED
                     if self.items.get(k) is not None and self.items[k].buffers)
        self._show_ticks()

    def untick_all(self) -> None:
        self._ticks().clear()
        self._show_ticks()

    def hold(self):
        """One held change for every change ticked, for this save and part."""
        place, ticks, context = self._chosen(), sorted(self._ticks()), self.context
        if place is None or not ticks:
            return None
        made = actions.run_edit(self.app, place,
                                lambda root: terrainstore.free_room(root, context, ticks),
                                title="Free room in the terrain store")
        if made is not None:
            self.ticked.pop((place, context), None)
            # said where it went, not only "tick changes" again (GGF 2026-12-26)
            self._held_note = ("Done: the change waits on the Changes page. Apply All Changes "
                               "writes it into the save.")
            self.read()
        return made

    # --- other players' bases -------------------------------------------------------------------

    def _base_ticks(self) -> set:
        return self.base_ticks.setdefault(self._key(), set())

    def _fill_others(self) -> None:
        self.bases.delete(*self.bases.get_children())
        ticks = self._base_ticks()
        usable = {o.at for o in self.others if not o.blocked}
        ticks &= usable
        for o in self.others:
            name = (o.name or "unnamed") + (f"   ({o.blocked})" if o.blocked else "")
            self.bases.insert("", "end", iid=str(o.at),
                              values=(TICKED if o.at in ticks else BOX if not o.blocked else "",
                                      name, self._labels.get(o.address, ""), _n(o.edits),
                                      _n(o.repeats)),
                              tags=(OFF,) if o.blocked else ())
        self.others_head.configure(text=f"Other players' bases ({len(self.others)})")

    def _base_click(self, e) -> str | None:
        iid = self.bases.identify_row(e.y)
        if iid and self.bases.identify_column(e.x) == "#1":
            self.toggle_base(int(iid))
            return "break"
        return None

    def _toggle_bases(self) -> str:
        for iid in self.bases.selection():
            self.toggle_base(int(iid))
        return "break"

    def toggle_base(self, at: int) -> None:
        o = next((x for x in self.others if x.at == at), None)
        if o is None or o.blocked:
            return
        ticks = self._base_ticks()
        if at in ticks:
            ticks.discard(at)
        else:
            ticks.add(at)
        self.bases.set(str(at), "tick", TICKED if at in ticks else BOX)
        self._buttons()

    def remove_bases(self):
        """Asks first, then holds one change: the bases ticked with their terrain."""
        place, context = self._chosen(), self.context
        chosen = [o for o in self.others if o.at in self._base_ticks()]
        if place is None or not chosen:
            return None
        n = len(chosen)
        lines = "\n".join(f"\N{BULLET} {o.name or 'unnamed'} on {self._labels.get(o.address, '')}"
                          f": {_n(o.edits)} terrain edits" for o in chosen)
        snap = self.snap
        where = snap.picker_label_of(next(s for s in self.saves if s.place == place)) \
            if snap is not None else ""
        part = "expedition part" if context == EXPEDITION else "main game"
        them = "them" if n != 1 else "it"
        text = (f"Savecraft removes your save's {'copies' if n != 1 else 'copy'} of "
                f"{'these bases' if n != 1 else 'this base'} from {where} ({part}), together "
                f"with the ground copied with {them}:\n\n{lines}\n\nThe bases themselves "
                f"stay where their owners built them. The next time you visit {them} while "
                f"online, the game downloads {them} again. Until then you won't see {them}."
                f"\n\nNothing changes until you apply it on the Changes page.")
        title = f"Remove {n} other players' bases?" if n != 1 else \
            "Remove another player's base?"
        if not messagebox.askyesno(title, text, yes="Remove them" if n != 1 else "Remove it",
                                   no="Cancel", parent=self.app):
            return None
        ats = [o.at for o in chosen]
        made = actions.run_edit(self.app, place,
                                lambda root: terrainstore.remove_others(root, context, ats),
                                title="Remove other players' bases")
        if made is not None:
            self.base_ticks.pop((place, context), None)
            self.read()
        return made

    # --- digs away from the buildings -------------------------------------------------------------

    def _fill_digs(self) -> None:
        self.digs.delete(*self.digs.get_children())
        for n, d in enumerate(self._digs if self.planner is not None else []):
            lat, lon = d.latlong
            self.digs.insert("", "end", iid=f"d{n}", values=(
                d.base or DELETED, self._labels.get(d.address, ""),
                "" if d.distance is None else f"{d.distance:,.0f} u", d.direction,
                f"{lat:+.2f}, {lon:+.2f}", _n(d.edits), frees_words(d.frees)))
        self.digs_head.configure(text=f"{DIGS_TITLE} ({len(self._digs)})")
        freed = sum(d.frees for d in self._digs) if self.planner is not None else 0
        self.frees_note.configure(text=FREES_NOTE.format(n=freed, s="" if freed == 1 else "s")
                                  if freed else "")
        if hasattr(self.digs, "sorter"):
            self.digs.sorter.again()
        fit_columns(self.digs)

    def _dig_of(self, iid: str):
        n = int(iid[1:]) if iid.startswith("d") and iid[1:].isdigit() else -1
        return self._digs[n] if 0 <= n < len(self._digs) else None

    def _dig_tip(self, iid: str, column: str, words: str) -> str:
        d = self._dig_of(iid)
        if d is not None and column in ("base", "distance", "direction") and not d.base:
            return ("Ground a base you deleted left behind; the game keeps no name for that "
                    "base." + (f" Distance and direction are from your base '{d.near}'."
                               if d.near and d.distance is not None else ""))
        return words

    def chosen_dig(self):
        sel = self.digs.selection()
        return self._dig_of(sel[0]) if len(sel) == 1 else None

    def _go_why(self) -> str:
        if getattr(self.app, "read_only", False):
            return GAME_RUNS
        return "" if self.chosen_dig() is not None else "Select a dig first."

    def _dig_menu(self, iid: str):
        listmenus.pick(self.digs, iid)
        menu = listmenus.menu_of(self.digs)
        why = self._go_why()
        listmenus.entry(menu, "Go there", self.go_to_dig, not why, why)
        return menu

    def _dig_double(self, event) -> str | None:
        if self.digs.identify_region(event.x, event.y) not in ("cell", "tree"):
            return None
        iid = self.digs.identify_row(event.y)
        if self._dig_of(iid) is not None:
            self.digs.selection_set(iid)
            self.go_to_dig()
            return "break"
        return None

    def go_to_dig(self):
        """Go there to the dig selected: a held change (actions.go_to_dig)."""
        place, dig = self._chosen(), self.chosen_dig()
        if place is None or dig is None or self._go_why():
            return None
        return actions.go_to_dig(self.app, place, dig, self.context)

    def _fill_planets(self) -> None:
        self.planets.delete(*self.planets.get_children())
        planets = self._planets if self.planner is not None else []
        total = sum(p.edits for p in planets)
        for n, p in enumerate(planets):
            share = f"{round(100 * p.edits / total)}%" if total else ""
            self.planets.insert("", "end", iid=f"p{n}", values=(
                self._labels.get(p.address, ""), p.bases, p.protected, p.orphans, p.buffers,
                _n(p.edits), share))
        heavy = heavy_planets(planets, total)
        self.heavy_note.configure(text="\n".join(
            HEAVY_NOTE.format(planet=self._labels.get(p.address, "") or "One planet",
                              pct=round(100 * p.edits / total)) for p in heavy))
        if hasattr(self.planets, "sorter"):
            self.planets.sorter.again()
        if hasattr(self.bases, "sorter"):
            self.bases.sorter.again()
        fit_columns(self.planets)
        fit_columns(self.bases)
