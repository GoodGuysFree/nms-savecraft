"""The Assets page: everything you own, every copy in every save (one row per asset when
asked), with its copies badge (U3) and a detail card."""
from __future__ import annotations

import base64
import json
import logging
import time
import webbrowser
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .. import (authentication, clipboard, copies, eggcheck, exocraft, goto, pictures, present,
               saveindex, share, travel, upgrades)
from ..assets import Copy, beacon_copies, egg_item_copies, settlement_copies, system_copies
from . import actions, dots, itemactions
from .waiting import wait_cursor, waits
from .itemactions import INVENTORY_OWNERS  # noqa: F401 - kept here too, as it was
from .scrolling import Scrolled
from .widgets import (bind_context, unbind_context, popup, GALAXY_SORTS, MARK_OTHER, chip, MARK_RISK, MARK_WIDTH, OTHER_CONTEXT, Card, Selectable, cell_tips,
                      copies_rows, follows_sorting, make_sortable, px,
                      scrolled_tree, types_in, bind_letters, wrap_to)

log = logging.getLogger(__name__)

#: An exocraft the save cannot summon: its row muted, as on the Inventories page
UNBUILT = "unbuilt"
#: What a change not applied yet takes out: struck through until it is applied
GONE = "gone"
#: A ship that lost its authentication to Fabricator parts left in its look: red, as an egg
#: whose record and item do not match ("Mark + per-ship action")
LOST_AUTH = "lost_auth"
GROUPS = {"Nothing": None, "Save": "save", "Type": "type", "Platform": "platform",
          "Galaxy": "galaxy", "Kind": "kind"}
#: What several selected can have done at once, by the words of each one's card
#: (itemactions.action_key: "Several assets at once: grey out
#: what can't go"), and Copy to clipboard, which puts one ship on the clipboard as it was.
COPY = "Copy to another save..."
PARK = "Park in storage"
MOVE = "Move to another save..."
DELETE = "Delete ship..."
CLIP_ONE = "Copy to clipboard"
#: Why several cannot have it done, by what the one whose card has it not is.
NOT_FOR = {itemactions.EXPORT: "{one} does not go to a file",
           COPY: "{one} is not copied to another save",
           PARK: "{one} is not parked in storage",
           MOVE: "{one} does not move to another save",
           DELETE: "only a ship or a corvette is deleted"}
#: Copied one at a time, its own way (a settlement: with its songs, after its questions).
SINGLY = frozenset({"settlement"})
ONE_AT_A_TIME = "a settlement is copied one at a time, from its card"
#: A base is parked after its own question.
BASE_ALONE = "a base is parked one at a time, from its card"
#: The several's own of a kind, listed when one of them has
#: it on its card: by the words of each one's card (itemactions.action_key).
LOCATION = itemactions.COPY_LOCATION
OTHER_GAME = "Copy to the other game"           # Copy to the expedition / to the main game
SET_CLASS = "Set class..."
FORGET = "Take off the teleporter's list"
REMOVE = itemactions.REMOVE_PLACED
COPY_IN = "Copy into the save that loads"
NOT_FOR.update({LOCATION: "{one} has no place to copy",
                OTHER_GAME: "{one} is not copied to the other game",
                SET_CLASS: "{one} has no class to set",
                FORGET: "only a saved location is taken off the teleporter's list",
                REMOVE: "only a save beacon, a save point or a Geobay is removed here",
                COPY_IN: "it is in the save that loads already"})
#: Why several of saves of more than one platform are not changed together: Apply All Changes
#: writes Steam (and GOG) saves and Xbox saves apart.
APART = {MOVE: actions.MOVE_PLATFORM,
         **{key: "one platform at a time"
            for key in (PARK, DELETE, OTHER_GAME, SET_CLASS, FORGET, REMOVE, COPY_IN)}}
#: What several selected with one of a slot's other save get (S47).
FROM_OTHER = "From the slot's other save: one at a time, from its card"
#: Why one of a slot's other save has none of the several's actions but its copy (S47).
IN_OTHER = "it is in the slot's other save: copy it into the save that loads first"
#: Where a clip the Assets page does not paste is pasted.
PASTED_ON = {"corvette-design": "the Ship slots page", "items": "the Inventories page",
             "save": "the Saves page"}
#: The bar's button and the right-click menus' entry.
IMPORT_WORDS = "Import from a file..."
COLUMNS = [("name", "Name", 170), ("loads", "(!)", 95), ("kind", "Kind", 100), ("type", "Type", 120), ("cls", "Class", 46),
           ("parts", "Parts", 56), ("save", "Save", 190), ("platform", "Platform", 70), ("galaxy", "Galaxy", 90),
           # a visited system's (sort them by ... date of first visitation),
           # shown while systems are listed
           ("seen", "First seen", 90), ("copies", "Copies", 150)]
HEADINGS = {cid: heading for cid, heading, _w in COLUMNS}
#: How long typing in the Filter pauses before keys typed fast are listed (s).
TYPING_PAUSE_S = 0.15
IN_USE = " *"                           # after the name of the ship, multi-tool, ... in use


def kept_sorts(text: str, sorter) -> dict[str, tuple]:
    """The sorts a setting kept ({kind: [column, reversed, mode]}), each kept only when this
    page has that column; a mode it lacks reads as the first. Unreadable: none."""
    try:
        held = json.loads(text) if text else {}
    except ValueError:
        return {}
    if not isinstance(held, dict):
        return {}
    columns = set(sorter.tree["columns"])
    out: dict[str, tuple] = {}
    for kind, state in held.items():
        if not (isinstance(kind, str) and isinstance(state, list) and len(state) == 3):
            continue
        col, rev, mode = state
        if col not in columns or not isinstance(rev, bool):
            continue
        modes = sorter.modes.get(col, ())
        ok = isinstance(mode, int) and not isinstance(mode, bool) and 0 <= mode < len(modes)
        out[kind] = (col, rev, mode if ok else 0)
    return out


def sorts_text(page) -> str:
    """What :func:`kept_sorts` reads back: every kind's sort, the shown one as it is now."""
    sorts = {**page.sorts, page.kind: page.sorter.state()}
    kept = {k: list(s) for k, s in sorts.items() if s and s[0] is not None}
    return json.dumps(kept, sort_keys=True) if kept else ""


def star(asset) -> str:
    """What follows ``asset``'s name in the list: the star of the one in use, never for a
    kind a save has one of (the freighter)."""
    return IN_USE if present.in_use(asset) is True else ""


#: Where each kind's card finds its parts: a base's own, a corvette's layout (its base).
PARTS_FACT = {"base": "parts", "corvette": "layout_parts"}


def egg_mark(issue) -> str:
    """The (!) column's words for an egg whose record and item do not match ("NO ITEM",
    "2 ITEMS"); "" for none."""
    return eggcheck.mark_of(issue)[0] if issue is not None else ""


def parts_text(asset) -> str:
    """A base's or a corvette's parts, as its card counts them ("a 'parts'
    column to the assets page, listing number of parts in a base"; "Need to also show
    base-parts for corvette-bases!"); blank for every other kind."""
    fact = PARTS_FACT.get(asset.kind)
    n = (asset.facts or {}).get(fact) if fact else None
    return f"{n:,}" if isinstance(n, int) and not isinstance(n, bool) else ""


def same_asset(a: Copy, b: Copy) -> bool:
    """Whether two reads show the same asset of the same save (its state, time or the member
    the game loads may differ). A row of the slot's other save is never its twin in the
    save that loads: Place equality ignores the member."""
    return (a.place, a.load, a.asset.context, a.asset.kind, a.asset.key, a.asset.index) == (
        b.place, b.load, b.asset.context, b.asset.kind, b.asset.key, b.asset.index)


#: The kinds whose picture says it may be inaccurate ("When we start rendering
#: Corvettes, we should include a line (maybe in red) saying 'May be inaccurate'"; companions
#: too, drawn without fur, bone scaling or accessories: "Yes.")
INACCURATE = frozenset({"corvette", "companion", "frigate", "pilot"})
#: Said when the pointer is on "May be inaccurate" (a Mac tester could not find out why).
INACCURATE_WHY = ("Savecraft draws this picture itself, from the game's data. It has not been "
                  "compared with how the game shows it yet, so colours, parts or details may "
                  "differ. The save is not affected: only the picture.")   # the game's data: not
#                                     compared with the game yet
#: The widest an asset's picture is shown, at 96 dpi; the picture set's are up to ~460 px
#: (I want the ship about 20% larger).
PICTURE_ROOM = 320


def fitted(image: tk.PhotoImage, room: int) -> tk.PhotoImage:
    """``image`` as it is when it fits in ``room`` pixels across, else shrunk by the largest
    of a few fractions that fits (Tk scales only by whole numbers: up by one, down by
    another), never to half its size when less would do."""
    width = image.width()
    if width <= room:
        return image
    best = None
    for down in range(2, 7):
        for up in range(1, down):
            if width * up <= room * down and (best is None or up * best[1] > best[0] * down):
                best = (up, down)
    up, down = best if best else (1, -(-width // room))
    return (image.zoom(up) if up > 1 else image).subsample(down)


def _gone_place(rows: list | None, now: tuple | None) -> tuple[str | None, int]:
    """Where a row taken out goes among ``rows`` ((place in its list, row) of the list it
    stood in): (the row now at its place or after it, 0: before it), else (that list's
    last row, 1: after it); (None, 0) when none of the list is shown."""
    if not rows or not now or not isinstance(now[-1], int):
        return None, 0
    after = [r for r in rows if r[0] >= now[-1]]
    if after:
        return min(after)[1], 0
    return max(rows)[1], 1


def haystack(snap, c: Copy) -> str:
    """What the Filter looks in for ``c``: the name shown, its kind, type, save and galaxy."""
    data = snap.data
    return " ".join((present.shown_name(c, data), present.SINGULAR[c.asset.kind],
                     present.type_name(data, c.asset), snap.save_label(c.place, c.save_name,
                                                                c.asset.context),
                     present.galaxy_text(data, c.galaxy))).casefold()


#: The group of saved locations of a type no group names (the Kind list's "Other").
OTHER_PLACES = "other"


#: Several kinds picked in the list (Ctrl+click), as the page keeps them: "multitool+freighter".
KINDS_JOIN = "+"


def first_seen(c) -> str:
    """When a visited system was first seen (the oldest save or vault version listing it), as
    the list shows it; "" for anything else."""
    f = c.asset.facts if isinstance(c.asset.facts, dict) else {}
    seen = f.get("first_seen") if c.asset.kind == "system" else None
    return time.strftime("%Y-%m-%d", time.localtime(seen)) if seen else ""


def column_of(tree, col: str) -> str:
    """The id of the column ``identify_column`` named ("#3"): counted over the columns shown,
    not all of them (First seen hidden); "" for the tree's own."""
    n = int(col[1:]) if col.startswith("#") and col[1:].isdigit() else 0
    shown = _shown_ids(tree)
    return shown[n - 1] if 0 < n <= len(shown) else ""


def _shown_ids(tree) -> list[str]:
    shown = tree["displaycolumns"]
    shown = [shown] if isinstance(shown, str) else list(shown)
    return [cid for cid, _h, _w in COLUMNS] if not shown or "#all" in shown else \
        [str(c) for c in shown]


def in_kind(c, kind: str) -> bool:
    """Whether ``c`` is listed under ``kind``: a kind of asset ("ship"), or a group of saved
    locations ("location/Spacestation"; "location/other": a type no group names), or any of
    several ("multitool+freighter": Ctrl+click in the kind list)."""
    if KINDS_JOIN in kind:
        return any(in_kind(c, k) for k in kind.split(KINDS_JOIN) if k)
    base, _sep, group = kind.partition("/")
    if c.asset.kind != base:
        return False
    if not group:
        return True
    named = {key for key, _words in present.LOCATION_GROUPS} | set(present.LOCATIONS_LISTED_APART)
    return c.asset.model not in named if group == OTHER_PLACES else c.asset.model == group


class AssetsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.kind = ""
        self.filter_text = tk.StringVar()
        # Group by and the sorts as they were left
        kept_group = getattr(getattr(app, "settings", None), "assets_group", "")
        self.group = tk.StringVar(value=kept_group if kept_group in GROUPS else "Nothing")
        # the groups the user closed, by what they group, kept when the list is filled again
        # (When assets are grouped by something, let's have a collapse-all
        # button); forgotten when the rows are grouped by another column
        self._closed: set[str] = set()
        self._closed_of: str | None = None
        self._group_ids: dict[str, str] = {}
        # the ticks as they were left
        kept = getattr(app, "settings", None)
        hidden = set(getattr(kept, "hidden", "").split(","))
        # GOG is a store of its own, not counted as Steam
        self.platforms = {p: tk.BooleanVar(value=p not in hidden)
                          for p in ("steam", "gog", "xbox")}
        # every copy in every save, unless asked for one row per asset
        self.one_per_asset = tk.BooleanVar(value=getattr(kept, "one_row", "") == "1")
        # exocraft that cannot be made current hidden
        self.hide_exo = tk.BooleanVar(value=getattr(kept, "exo_all", "") != "1")
        self.rows: dict[str, Copy] = {}
        self.only: dict[str, str] = {}              # column -> the value its rows must have
        # each kind keeps its own sort
        self.sorts: dict[str, tuple] = {}         # kind -> Sorter.state()
        self._build()
        self.sorts = kept_sorts(getattr(kept, "assets_sorts", ""), self.sorter)
        self.sorter.restore(self.sorts.get(self.kind))
        self._typed_at = 0.0                # when the last listing for the Filter ended
        self._typed_job = None
        self._quiet = False                 # the box set by the page itself, listed by it
        self.filter_text.trace_add("write", lambda *_: self._filter_changed())

    def _filter_changed(self) -> None:
        """The Filter's text changed: listed at once, unless it changed again right after the
        last listing (keys typed faster than it lists): then once typing pauses
        (responsiveness: a word rebuilt the thousands of rows once per key)."""
        if self._quiet:
            return
        if self._typed_job is None and time.monotonic() - self._typed_at > TYPING_PAUSE_S:
            self._list_filtered()
            return
        if self._typed_job is not None:
            self.after_cancel(self._typed_job)
        self._typed_job = self.after(int(TYPING_PAUSE_S * 1000), self._list_filtered)

    def _list_filtered(self) -> None:
        self._typed_job = None
        self.refresh()
        self._typed_at = time.monotonic()   # keys queued meanwhile wait for the pause

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Assets", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   everything you own, in every save",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Filter").pack(side="left")
        ttk.Entry(bar, textvariable=self.filter_text, width=26).pack(side="left", padx=(4, 14))
        ttk.Label(bar, text="Group by").pack(side="left")
        g = ttk.Combobox(bar, textvariable=self.group, values=list(GROUPS), state="readonly", width=10)
        g.pack(side="left", padx=(4, 6))
        g.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.collapse_btn = ttk.Button(bar, text="Collapse all", command=self.collapse_all)
        self.collapse_btn.pack(side="left", padx=(0, 14))
        for p, var in self.platforms.items():
            box = ttk.Checkbutton(bar, text=present.PLATFORM_NAMES[p], variable=var,
                                  command=self.fold)
            box.pack(side="left", padx=2)
            self.app.follow_platform(box, p)    # greyed while no save of that platform is here
        ttk.Checkbutton(bar, text="One row per asset", variable=self.one_per_asset,
                        command=self.fold).pack(side="left", padx=(14, 0))
        ttk.Checkbutton(bar, text="Hide exocraft I can't make current", variable=self.hide_exo,
                        command=self.fold).pack(side="left", padx=(14, 0))
        self.import_btn = ttk.Button(bar, text=IMPORT_WORDS,
                                     command=lambda: actions.import_from(self.app))
        self.import_btn.pack(side="right")
        clear_sort = ttk.Button(bar, text="Clear sort", command=self.app.clear_sort)
        clear_sort.pack(side="right", padx=(0, 8))
        # in sight while "Show only" holds: what it filters for, in bold
        self.only_bar = ttk.Frame(bar)
        if self.app.read_only:
            self.import_btn.state(["disabled"])

        # the panels' dividers drag; the list takes what the window gains
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        kinds_frame, self.kinds = scrolled_tree(body, [("kind", "Kind", 120), ("n", "#", 50)], height=18)
        self.kinds.bind("<<TreeviewSelect>>", self._on_kind)
        bind_context(self.kinds, self._on_kind_right)
        copies_rows(self.kinds, ctrl_c=False)      # Ctrl+C copies the assets selected
        self.kinds_menu = tk.Menu(self, tearoff=False)
        mid = ttk.Frame(body, padding=(10, 0))
        # the card; under it, for a freighter base, its freighter's card, the panel split as
        # the Inventories page splits its own
        # under the split, Where you are, as tall as its lines (in the split it was cut off:
        # "it only says" the save's name)
        self.side_outer = ttk.Frame(body)
        self.side = ttk.PanedWindow(self.side_outer, orient="vertical")
        # the card scrolls: with every action listed, greyed where it does not apply
        # (Make them the same ... grey it out), a ship's is taller than the window
        panel = Card(self.side, self.app)
        self.detail_view = Scrolled(panel, self.app, back="card", inner_style="Card.TFrame",
                                    style="Card.TFrame")
        self.detail_view.pack(fill="both", expand=True)
        self.detail_view.canvas.configure(width=px(self, 262))     # the card's own width
        self.detail = self.detail_view.inner
        self.side.add(panel, weight=1)
        self.freighter_card = Card(self.side, self.app, "Its freighter")
        # where the player of the selected asset's save is, at the bottom
        # ("Your position panel is required. Otherwise it's confusing")
        self.where_card = Card(self.side_outer, self.app, "Where you are")
        self.where_body = ttk.Frame(self.where_card, style="Card.TFrame")
        self.where_body.pack(fill="both", expand=True)
        self.where_card.pack(side="bottom", fill="x", pady=(6, 0))
        self.side.pack(side="top", fill="both", expand=True)
        self._where_lines: list[str] = []
        self._where_mark: str | None = None
        body.add(kinds_frame, weight=0)
        body.add(mid, weight=1)
        body.add(self.side_outer, weight=0)
        tf, self.tree = scrolled_tree(mid, COLUMNS, show_tree=True, height=20, floors={"loads": MARK_WIDTH})
        copies_rows(self.tree, ctrl_c=False)       # Ctrl+C copies the assets; Ctrl+Shift+C text
        tf.pack(fill="both", expand=True)
        self.sorter = make_sortable(self.tree, modes={"galaxy": GALAXY_SORTS})
        follows_sorting(clear_sort, self.tree)
        self.tree.tag_configure("group", font=self.app.f["bold"])
        for seq in ("<<TreeviewOpen>>", "<<TreeviewClose>>"):
            # sent before the group opens or closes: read once it has
            self.tree.bind(seq, lambda e: self.after_idle(self._groups_toggled), add="+")
        self.app.paint_tag(self.tree, OTHER_CONTEXT, background="other_context")
        self.app.paint_tag(self.tree, MARK_RISK, foreground="mark_risk")
        self.app.paint_tag(self.tree, MARK_OTHER, foreground="mark_other")
        self.app.paint_tag(self.tree, UNBUILT, foreground="muted")
        self.app.paint_tag(self.tree, GONE, foreground="muted")
        self.tree.tag_configure(GONE, font=self.app.f["strike"])
        # an egg whose record and item do not match: red
        self.app.paint_tag(self.tree, eggcheck.TAG, foreground="danger")
        # another item of it in a machine or a grave: grey
        self.app.paint_tag(self.tree, eggcheck.STRAY_TAG, foreground="muted")
        self.app.paint_tag(self.tree, LOST_AUTH, foreground="danger")
        cell_tips(self.tree, "loads", self._mark_tip)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda e: self._open_selected())
        self.menu = tk.Menu(self, tearoff=False)
        bind_context(self.tree, self._on_right)
        # Ctrl+C and Ctrl+V while this page shows ("Ctrl+C/V
        # of several assets"; a text box keeps its own)
        bind_letters(self, self.app.bind_all, {
            "<Control-c>": self.key_copy, "<Control-C>": self.key_copy,
            "<Control-v>": self.key_paste, "<Control-V>": self.key_paste})
        self.count = ttk.Label(mid, style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(4, 0))
        self._show_detail(None)

    # --- data ---------------------------------------------------------------------------

    def _ancestor(self, c, kept: dict) -> str:
        """An egg's ancestor in words: the companion of its save whose creature it carries,
        all its seeds alike (need 33); with several of its line,
        the earliest-born as likely; "" for none."""
        if c.asset.kind != "egg":
            return ""
        line = saveindex.line_of(kept, c.asset)
        if not line:
            return ""
        pets = {saveindex.name_key(o.asset): o for o in self.snap.index.copies
                if o.place == c.place and o.load == c.load and o.asset.kind == "companion"
                and o.asset.context == c.asset.context and o.asset.model == c.asset.model}
        found = [pets[key] for key, _born in line if key in pets]
        if not found:
            return ""
        name = present.shown_name(found[0], self.snap.data)
        return name if len(found) == 1 else (
            f"{name} (likely: the earliest-born of {len(found)} companions of its line)")

    def _egg_place(self, c: Copy) -> str:
        """Where an egg of the save that loads is: the inventory holding its item
        ("For eggs - it should say where they are (which inventory like in ship:
        <name>)"); "" for another kind, the slot's other save, or an item not found. An egg
        item with no record: where that item is; a duplicate: where each is."""
        issue = self.egg_issue(c)
        if issue is not None and issue.kind in (eggcheck.NO_RECORD, eggcheck.DUPLICATE):
            facts = c.asset.facts if isinstance(c.asset.facts, dict) else {}
            held = [eggcheck.Holder(*facts["holder"])] if facts.get("holder") else issue.items
            return "; ".join(self.holder_label(c, h) for h in held)
        if c.asset.kind != "egg" or c.load == "other" or not isinstance(c.asset.index, int):
            return ""
        snap = self.snap
        held = getattr(self, "_eggs_of", None)
        if held is None or held[0] is not snap:
            from .pages_items import chest_names, owner_names
            found = getattr(snap, "found", None)
            held = self._eggs_of = (snap, present.egg_places(
                found.stacks if found is not None else (), owner_names(snap),
                chest_names(snap)))
        return held[1].get((c.place, c.asset.context, c.asset.index + 1), "")

    def on_snapshot(self, snap) -> None:
        """A new read: listed at once when the page is in view, else when it is next shown
        (responsiveness: a page out of view filled on every read, after
        every change)."""
        self.snap = snap
        if self.app.current != "assets":
            self._stale = True
            return
        self._stale = False
        self._fill_kinds()
        self.refresh()

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._stale = False
            self._fill_kinds()
            self.refresh()

    def _visible(self, kind: str | None = None, wanted: str | None = None) -> list[Copy]:
        """The copies listed for ``kind`` and the Filter's ``wanted`` (the page's own by
        default), before Show only."""
        snap = getattr(self, "snap", None)
        if snap is None:
            return []
        kept = self._kept(kind, wanted)
        out = [c for c in snap.index.copies if kept(c)] + [c for c in self._egg_issues()[2]
                                                            if kept(c)]
        shown = snap.index.latest(out) if self.one_per_asset.get() else out
        # what is only in a slot's other save, or differs there: always, marked (S47)
        return shown + [c for c in getattr(snap.index, "others", ()) if kept(c)]

    def _kept(self, kind: str | None = None, wanted: str | None = None) -> Callable[[Copy], bool]:
        """Whether a copy is listed for ``kind`` and the Filter's ``wanted`` (the page's own
        by default), before Show only."""
        kind = self.kind if kind is None else kind
        wanted = (self.filter_text.get() if wanted is None else wanted).strip().casefold()

        def kept(c: Copy) -> bool:
            return (not kind or in_kind(c, kind)) and self._listed(c) \
                and (not wanted or wanted in self._haystack(c))
        return kept

    def _shown_platform(self, c: Copy) -> bool:
        var = self.platforms.get(present.platform_key(c.place))
        return var is None or var.get()

    def _listed(self, c: Copy) -> bool:
        """By the platform ticks, and the exocraft box: one the save cannot summon (its Geobay
        gone, never built) is left out while it is ticked."""
        if not self._shown_platform(c):
            return False
        if c.asset.kind != "exocraft" or not self.hide_exo.get():
            return True
        snap = getattr(self, "snap", None)
        saves = snap.live.saves if snap is not None else ()
        facts = next((s.facts for s in saves if s.place == c.place), None)
        state = ((facts.vehicles if facts is not None else None) or {}).get(
            f"{c.asset.context}|{c.asset.index}")
        return state in (None, exocraft.SUMMON)

    def would_list(self, query: str) -> int:
        """How many rows the list shows with ``query`` in Filter and every kind, Show only
        as it stands (the top search's question counts them so)."""
        return sum(1 for c in self._visible("", query)
                   if all(self.cells(c)[col] == v for col, v in self.only.items()))

    def _haystack(self, c: Copy) -> str:
        return haystack(self.snap, c)

    def _fill_kinds(self) -> None:
        sel = self.kind or "all"
        self.kinds.delete(*self.kinds.get_children())
        # the rows each kind shows: every copy (or the newest of each, one row per asset), and
        # what a slot's other save holds apart (S47), so a count is what the table lists
        # with the platform ticks: a count is what its kind lists
        copies = [c for c in [*self.snap.index.copies, *self._egg_issues()[2]]
                  if self._listed(c)]
        folded = self.snap.index.latest(copies) if self.one_per_asset.get() else copies
        listed = folded + [c for c in getattr(self.snap.index, "others", ())
                           if self._listed(c)]
        self.kinds.insert("", "end", iid="all", values=("All", f"{len(listed):,}"))
        for key, label, _one in present.KINDS:
            n = sum(c.asset.kind == key for c in listed)
            if n:
                self.kinds.insert("", "end", iid=key, values=(label, f"{n:,}"))
            if n and key == "location":     # its groups under it, indented
                for group, words in (*present.LOCATION_GROUPS, (OTHER_PLACES, "Other")):
                    sub = f"location/{group}"
                    n = sum(in_kind(c, sub) for c in listed)
                    if n:
                        self.kinds.insert("", "end", iid=sub, values=(f"    {words}", f"{n:,}"))
        picked = [k for k in sel.split(KINDS_JOIN) if self.kinds.exists(k)]
        if picked:
            self.kinds.selection_set(picked)

    def fold(self) -> None:
        """The box was ticked or unticked: the counts and the rows follow."""
        if getattr(self, "snap", None) is None:
            return
        self._fill_kinds()
        self.refresh()

    def show_kind(self, kind: str) -> None:
        """Show a kind, or several ("" for every kind), as if chosen in the list."""
        picked = [k for k in (kind or "all").split(KINDS_JOIN) if self.kinds.exists(k)]
        if picked:
            self.kinds.selection_set(picked)
        self._switch(kind)

    def _on_kind(self, _e=None) -> None:
        # every kind picked (Ctrl+click), in the list's order (showing me
        # everything that is either a multi-tool or a freighter); All among them: every kind
        sel = self.kinds.selection()
        kind = "" if not sel or "all" in sel else KINDS_JOIN.join(sel)
        if kind != self.kind:
            self.app.step()                         # another kind: a step Back returns from
        self._switch(kind)

    def kind_menu(self, iid: str) -> tk.Menu:
        """A kind's right-click menu (a beta tester "can't find Import"):
        show only it, show every other kind, and Import from a file... for a kind a file can
        hold (and on All)."""
        menu = self.kinds_menu
        menu.delete(0, "end")
        act, groups = itemactions.Action, []
        if iid != "all":
            others = [k for k in self.kinds.get_children() if k not in ("all", iid)
                      and not k.startswith(iid + "/") and not iid.startswith(k + "/")]
            groups.append([act("Filter only this kind", lambda: self._pick_kinds([iid])),
                           act("Show only other kinds", lambda: self._pick_kinds(others),
                               "" if others else "there is no other kind")])
        if iid == "all" or iid.split("/", 1)[0] in share.SHAREABLE:
            groups.append([act(IMPORT_WORDS, lambda: actions.import_from(self.app),
                               changes=True)])
        itemactions.fill_menu(menu, groups, self.app.read_only)
        return menu

    def _pick_kinds(self, iids: list[str]) -> None:
        """Show ``iids`` as if picked in the list (each kind of them)."""
        picked = [k for k in iids if self.kinds.exists(k)]
        if picked:
            self.kinds.selection_set(picked)
            self.kinds.see(picked[0])

    def _on_kind_right(self, e) -> None:
        iid = self.kinds.identify_row(e.y)
        if not iid:
            return
        menu = self.kind_menu(iid)
        if menu.index("end") is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def view(self) -> tuple:
        """What Back returns to: the kind, the filters and the row chosen."""
        sel = self.tree.selection()
        return (self.kind, self.filter_text.get(), tuple(self.only.items()),
                self.rows.get(sel[0]) if sel else None)

    def show_copy(self, c: Copy) -> None:
        """``c`` listed, chosen and in view, its card shown: its kind, no Filter or Show only,
        and every copy when one row per asset would not list it."""
        var = self.platforms.get(present.platform_key(c.place))
        if var is not None and not var.get():      # its platform ticked
            var.set(True)
            self._fill_kinds()
        if c.asset.kind == "exocraft" and self.hide_exo.get() and not self._listed(c):
            self.hide_exo.set(False)                # else nothing is chosen
            self._fill_kinds()
        self.restore((c.asset.kind, "", (), c))
        if not any(same_asset(r, c) for r in self.rows.values()) and self.one_per_asset.get():
            self.one_per_asset.set(False)
            self._fill_kinds()                      # its counts as listed
            self.restore((c.asset.kind, "", (), c))

    def restore(self, view: tuple) -> None:
        kind, text, only, chosen = view
        self.only = dict(only)
        self._show_filtering()
        self.show_kind(kind)
        if self.filter_text.get() != text:
            self._quiet = True              # listed once, just below
            try:
                self.filter_text.set(text)
            finally:
                self._quiet = False
        self.refresh()
        again = next((iid for iid, c in self.rows.items()
                      if chosen is not None and same_asset(c, chosen)), None)
        if again is not None:
            self.tree.selection_set(again)
            self.tree.see(again)
        elif self.tree.selection():
            self.tree.selection_remove(*self.tree.selection())
        self._on_select()

    def _switch(self, kind: str) -> None:
        """Show ``kind``, sorted as it was when it was last shown; one never sorted shows its
        rows as they come."""
        if kind == self.kind:
            return
        self.sorts[self.kind] = self.sorter.state()
        self.sorter.restore(self.sorts.get(kind))
        self.kind = kind
        self.refresh()

    def _tree_column(self, grouped: bool) -> None:
        """The tree's own column (a row's change dot) one indent wider while the rows are
        grouped: a grouped row sits one level down ("The red dot is too
        far right, touching the "M" of Minotaur. This happens when grouping by something")."""
        flat = getattr(self, "_flat_first", None)
        if flat is None:
            flat = self._flat_first = int(self.tree.column("#0", "width"))
        indent = 20
        try:
            indent = int(self.tree.winfo_fpixels(
                str(ttk.Style(self.tree).lookup("Treeview", "indent") or 20)))
        except (tk.TclError, ValueError):
            pass
        want = flat + (indent if grouped else 0)
        if int(self.tree.column("#0", "width")) != want:
            self.tree.column("#0", width=want)
            refit = getattr(self.tree, "refit", None)
            if refit is not None:
                refit()

    @waits                               # every row again: thousands of them
    def refresh(self) -> None:
        if getattr(self, "snap", None) is None:
            return
        chosen = self.tree.selection()
        keep = self.rows.get(chosen[0]) if chosen else None
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        key = GROUPS[self.group.get()]
        self._tree_column(bool(key))
        groups: dict[str, str] = {}
        if key != self._closed_of:
            self._closed, self._closed_of = set(), key
        self._group_ids = groups
        active = self.snap.active_contexts()
        marks = dots.Marks(self.app.held)
        # each save's exocraft, as the Inventories page marks them
        vehicles = {s.place: (s.facts.vehicles or {}) for s in self.snap.live.saves}
        lists: dict[tuple, list] = {}       # (place, list in the save) -> (place in it, row)
        visible = self._visible()
        # First seen while visited systems are listed, and only then
        want = [cid for cid, _h, _w in COLUMNS
                if cid != "seen" or any(c.asset.kind == "system" for c in visible)]
        if _shown_ids(self.tree) != want:
            self.tree["displaycolumns"] = want
        self._memo = {}                     # each row's facts worked out once (cells and tags)
        try:
            self._fill_rows(visible, key, groups, active, vehicles, marks, lists, keep)
        finally:
            self._memo = None
        shown_n, other_n, again = self._filled
        # what a change not applied yet takes out: struck through, with that change's dot,
        # where it stood until it is applied; nothing on it to act on
        self.gone_rows = {}
        kept = self._kept()
        gone = list(enumerate(self.app.held.gone()))

        def step(s) -> tuple:               # a path's steps compared as numbers or words
            return (0, s, "") if isinstance(s, int) else (1, 0, str(s))

        def stood(g) -> tuple:              # two before one row: in the order they stood in
            c, now, first = g[1][0], g[1][3], g[1][4]   # (as numbers: ...10 after ...9,
            last = tuple(first or ())[-1:]              #), before every change
            return (str(c.place), tuple(step(s) for s in now or ()),     # held
                    last[0] if last and isinstance(last[0], int) else -1)
        gone.sort(key=stood)
        tails: dict[str, str] = {}          # the last row put after a list's last row
        for n, (c, newest, what, now, _first) in gone:
            if not kept(c):
                continue
            cells = self.cells(c)
            if any(cells[col] != value for col, value in self.only.items()):
                continue
            parent, at = "", "end"
            if key:
                gval = {"save": cells["save"], "type": cells["type"],
                        "platform": cells["platform"], "galaxy": cells["galaxy"] or "(none)",
                        "kind": present.PLURAL[c.asset.kind]}[key]
                if gval not in groups:
                    groups[gval] = self.tree.insert("", "end", open=gval not in self._closed,
                                                    values=(gval,), tags=("group",))
                parent = groups[gval]
            anchor, past = _gone_place(lists.get((c.place, now[:-1])) if now else None, now)
            near = tails.get(anchor, anchor) if past else anchor
            placed = near is not None and self.tree.parent(near) == parent
            if placed:
                at = self.tree.index(near) + past
            values = [cells[cid] for cid, _h, _w in COLUMNS]
            iid = self.tree.insert(parent, at, iid=f"g{n}", values=values, tags=(GONE,),
                                   image=dots.image(self.app, dots.NEW if newest else dots.OLD))
            if placed and past:
                tails[anchor] = iid
            self.gone_rows[iid] = (c, what)
        for g, gid in groups.items():
            self.tree.item(gid, values=(f"{g}  ({len(self.tree.get_children(gid))})",))
        self._collapse_state()
        self.sorter.again()
        shown = ("one row per asset, its newest copy" if self.one_per_asset.get()
                 else "every copy in every save")
        apart = f" ({other_n:,} from a slot's other save)" if other_n else ""
        self.count.configure(text=f"{shown_n:,} shown{apart}  -  {shown}; older states live in "
                                  f"the vault")
        self._show_filtering()
        if again is not None:
            self.tree.selection_set(again)
            self.tree.see(again)
        else:
            self._show_detail(None)

    def _fill_rows(self, visible, key, groups, active, vehicles, marks, lists, keep) -> None:
        """The rows of :meth:`refresh`: (shown, from a slot's other save, the row to select
        again) kept in ``self._filled``."""
        shown_n = other_n = 0
        again = None
        for n, c in enumerate(visible):
            cells = self.cells(c)

            if any(cells[col] != value for col, value in self.only.items()):
                continue
            shown_n += 1
            other_n += c.load == "other"
            parent = ""
            if key:
                gval = {"save": cells["save"], "type": cells["type"], "platform": cells["platform"],
                        "galaxy": cells["galaxy"] or "(none)",
                        "kind": present.PLURAL[c.asset.kind]}[key]
                if gval not in groups:
                    groups[gval] = self.tree.insert("", "end", open=gval not in self._closed,
                                                    values=(gval,), tags=("group",))
                parent = groups[gval]
            values = [cells[cid] for cid, _h, _w in COLUMNS]
            # the star, the part's tint and the change dot are the save that loads' (S47)
            mine = c.load != "other"
            values[0] += star(c.asset) if mine else ""
            note = exocraft.NOTE.get(vehicles.get(c.place, {}).get(
                f"{c.asset.context}|{c.asset.index}")) if mine and c.asset.kind == "exocraft" \
                else None
            if note:
                values[0] += f" ({note})"
            other = mine and active.get(c.place) not in (None, c.asset.context)
            dot = dots.image(self.app, marks.of(c.place, c.asset.where) if mine else None)
            tags = (OTHER_CONTEXT,) if other else ()
            tags += (UNBUILT,) if note else ()
            if c.load == "other":
                tags += (MARK_OTHER,)
            elif c.asset.context == "expedition" and self.mark_of(c):
                tags += (MARK_RISK,)
            issue = self.egg_issue(c)
            if issue is not None:               # red, or grey for an item in a machine or grave
                tags += (eggcheck.STRAY_TAG if issue.kind in (eggcheck.STRAY, eggcheck.UNKNOWN)
                         else eggcheck.TAG,)
            if self.lost_auth(c):
                tags += (LOST_AUTH,)
            iid = self.tree.insert(parent, "end", iid=f"c{n}", values=values, image=dot,
                                   tags=tags)
            self.rows[iid] = c
            where = tuple(c.asset.where or ())
            if mine and where and isinstance(where[-1], int):
                lists.setdefault((c.place, where[:-1]), []).append((where[-1], iid))
            if keep is not None and again is None and same_asset(c, keep):
                again = iid
        self._filled = (shown_n, other_n, again)

    def cells(self, c: Copy) -> dict[str, str]:
        """What the list shows of ``c``, by column (the name without its in-use mark)."""
        data = self.snap.data
        issue = self.egg_issue(c)
        kind = present.SINGULAR[c.asset.kind]
        if issue is not None and issue.kind == eggcheck.NO_ITEM:
            kind = "Egg record"             # the game shows no egg
        elif issue is not None and issue.kind == eggcheck.NO_RECORD:
            kind = "Egg item"
        mark = self.mark_of(c)
        loads = " ".join(t for t in (mark.text if mark else "", egg_mark(issue),
                                     authentication.MARK if self.lost_auth(c) else "") if t)
        return {"name": present.shown_name(c, data), "kind": kind,
                "type": present.type_name(data, c.asset), "cls": c.asset.cls or "",
                "parts": parts_text(c.asset),
                "save": self.snap.save_label(c.place, c.save_name, c.asset.context),
                "platform": present.platform_name(c.place), "galaxy": present.galaxy_text(data, c.galaxy),
                "seen": first_seen(c),
                "copies": present.copies_short(self.snap.index, c),
                "loads": loads}

    def _memoed(self, what: str, c, work):
        """``work()`` once per row while :meth:`refresh` fills the list (its cells and its
        tags ask the same), else each time."""
        memo = getattr(self, "_memo", None)
        if memo is None or c is None:
            return work()
        key = (what, id(c))
        if key not in memo:
            memo[key] = work()
        return memo[key]

    def mark_of(self, c: Copy):
        """Where ``c`` is and whether the game loads it (S46): the live save's part."""
        return self._memoed("mark", c, lambda: self.snap.mark_of(c))

    def _mark_tip(self, iid: str) -> str:
        c = self.rows.get(iid)
        mark = self.mark_of(c) if c is not None else None
        issue = self.egg_issue(c) if c is not None else None
        parts = [mark.tooltip() if mark is not None else "", self.egg_words(c, issue),
                 authentication.words_of(c.asset.kind) if self.lost_auth(c) else ""]
        return "\n\n".join(p for p in parts if p)

    def lost_auth(self, c: Copy | None) -> bool:
        """Whether ``c`` is a ship that lost its authentication to Fabricator parts left in
        its look: its (!) mark, its red row and its card's
        line; Restore authentication on its menu puts it right."""
        return c is not None and self._memoed("auth", c,
                                              lambda: itemactions.lost_auth(self.app, c))

    def _egg_issues(self) -> tuple:
        """(the read, (place, part, egg number) -> eggcheck.Issue, the rows of egg items with
        no record), worked out once per read."""
        snap = self.snap
        held = getattr(self, "_issues_of", None)
        if held is None or held[0] is not snap:
            found = {}
            live = getattr(snap, "live", None)
            for s in getattr(live, "saves", ()):
                info = getattr(s.member, "info", None)
                for i in eggcheck.judged(eggcheck.of_facts(s.facts), getattr(snap, "data", None),
                                         getattr(info, "base_version", None)):
                    found[(s.place, i.context, i.egg)] = i
            # Savecraft's own rows: egg items with no record, claimed settlements, save beacons
            items = [*egg_item_copies(live), *settlement_copies(live),
                     *beacon_copies(live),
                     # every system visited, the vault's versions too
                     *system_copies(live, getattr(snap, "index", None))] \
                if live is not None else []
            held = self._issues_of = (snap, found, items)
        return held

    def egg_issue(self, c: Copy):
        """The eggcheck.Issue of an egg row whose record and item do not match (of the save
        the slot loads); None for any other."""
        if c is None or c.asset.kind != "egg" or c.load == "other":
            return None
        return self._memoed("egg", c, lambda: self._egg_issue_of(c))

    def _egg_issue_of(self, c: Copy):
        facts = c.asset.facts if isinstance(c.asset.facts, dict) else {}
        n = facts.get(eggcheck.ITEM_ROW) or (
            c.asset.index + 1 if isinstance(c.asset.index, int) else None)
        return self._egg_issues()[1].get((c.place, c.asset.context, n)) if n else None

    def holder_label(self, c: Copy, h) -> str:
        """Where the egg item ``h`` (eggcheck.Holder) of ``c``'s save is: "Exosuit (column 5,
        row 1)", "Container 3 - Eggs (column 1, row 1)", as the Inventories page names it."""
        from .pages_items import chest_names, owner_names
        owner = owner_names(self.snap).get((c.place, c.asset.context, h.owner, h.index), "")
        where = present.inventory_label(
            h.owner, h.field, owner,
            chest_name=chest_names(self.snap).get((c.place, c.asset.context, h.field)))
        found = getattr(self.snap, "found", None)
        at = next((s for s in getattr(found, "stacks", ()) if (
            s.place, s.context, s.owner, s.index, s.field, s.number) == (
            c.place, c.asset.context, h.owner, h.index, h.field, h.number)), None)
        spot = present.slot_text(at.x, at.y) if at is not None else ""
        return f"{where} ({spot})" if spot else where

    def egg_words(self, c: Copy, issue) -> str:
        """The hover's and the card's words for ``issue`` (short, one thing
        each; where the items are is the card's Location)."""
        return eggcheck.mark_of(issue)[1] if issue is not None else ""

    def egg_fixes(self, c: Copy, issue) -> list[itemactions.Action]:
        """What puts ``issue`` right, from the row's menu and the card."""
        act = itemactions.Action
        if issue.kind == eggcheck.NO_ITEM:
            return [act("Add its missing egg item", lambda: actions.add_egg_item(self.app, c),
                        changes=True)]
        if issue.kind == eggcheck.DUPLICATE:
            return [act(f"Remove the egg item in {self.holder_label(c, h)}",
                        lambda h=h: actions.remove_egg_item(self.app, c, issue.egg, h),
                        changes=True) for h in issue.items]
        if issue.kind == eggcheck.NO_RECORD:
            h = eggcheck.Holder(*c.asset.facts["holder"])
            # "Offer both"
            return [act("Remove this egg item",
                        lambda: actions.remove_egg_item(self.app, c, issue.egg, h), changes=True),
                    act("Rebuild its egg record from the vault...",
                        lambda: actions.rebuild_egg_record(self.app, c, issue.egg), changes=True)]
        return []

    def collapse_all(self) -> None:
        """Close every group while one is open, else open them all."""
        groups = self._live_groups()
        close = any(self.tree.item(gid, "open") for gid in groups.values())
        for gid in groups.values():
            self.tree.item(gid, open=not close)
        self._closed = set(groups) if close else set()
        self._collapse_state()

    def _live_groups(self) -> dict[str, str]:
        return {g: gid for g, gid in self._group_ids.items() if self.tree.exists(gid)}

    def _groups_toggled(self) -> None:
        """A group opened or closed by hand: kept so, and the button says what it does now."""
        if not self.winfo_exists():
            return
        groups = self._live_groups()
        self._closed = {g for g, gid in groups.items() if not self.tree.item(gid, "open")}
        self._collapse_state()

    def _collapse_state(self) -> None:
        """Collapse all while a group is open, Expand all once every one is closed; off while
        the rows are not grouped."""
        groups = self._live_groups()
        if not groups:
            self.collapse_btn.configure(text="Collapse all")
            self.collapse_btn.state(["disabled"])
            return
        self.collapse_btn.state(["!disabled"])
        shut = not any(self.tree.item(gid, "open") for gid in groups.values())
        self.collapse_btn.configure(text="Expand all" if shut else "Collapse all")

    def _show_filtering(self) -> None:
        """"Currently filtering for: <value>, <value> [Clear Filter]" while Show only holds."""
        for w in self.only_bar.winfo_children():
            w.destroy()
        if not self.only:
            self.only_bar.pack_forget()
            return
        ttk.Label(self.only_bar, text="Currently filtering for:").pack(side="left")
        for n, value in enumerate(self.only.values()):
            if n:
                ttk.Label(self.only_bar, text=",").pack(side="left")
            ttk.Label(self.only_bar, text=value or "(none)", font=self.app.f["bold"]).pack(
                side="left", padx=(4, 0))
        ttk.Button(self.only_bar, text="Clear Filter", command=self.show_all).pack(
            side="left", padx=(10, 0))
        self.only_bar.pack(side="left", padx=(40, 0))

    def show_only(self, column: str, value: str) -> None:
        """Show only the rows whose ``column`` holds ``value`` (with any shown only so far)."""
        self.only[column] = value
        self.refresh()

    def show_all(self) -> None:
        self.only.clear()
        self.refresh()

    # --- the row's menu -----------------------------------------------------------------

    def _on_right(self, e) -> None:
        iid = self.tree.identify_row(e.y)
        column = column_of(self.tree, self.tree.identify_column(e.x))   # "#0": the tree's own
        menu = self.row_menu(iid, column)
        if menu.index("end") is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _many_menu(self, menu: tk.Menu, chosen: list) -> None:
        """What every selected asset can have done at once (each its own held change)."""
        itemactions.fill_menu(menu, self._many_actions(chosen), self.app.read_only)

    def _many_actions(self, chosen: list) -> list[list[itemactions.Action]]:
        """Only what works on several, every one of ``chosen`` at once
        ("Several assets at once: grey out what can't go"): export, the clipboard,
        copy, park, move and delete; and, when one of them has it on its card, Copy location,
        Copy to the other game, Set class..., Take off the teleporter's list, Remove... and
        Copy into the save that loads. Each done as one's own card does it, one held
        change for each asset; each greyed when one of them cannot, the reason naming that one
        and why, in its own card's words (said, never left out). Rows of a slot's
        other save (S47) have only Copy into the save that loads."""
        n, act = len(chosen), itemactions.Action
        why, has = self._several(chosen)
        app = self.app
        copy_in = [act(f"Copy the {n} selected into the save that loads",
                       lambda: actions.copy_from_others(app, chosen), why(COPY_IN), True)] \
            if any(c.load == "other" for c in chosen) else []
        if all(c.load == "other" for c in chosen):
            return [copy_in]
        games = {actions.other_game(c) for c in chosen if c.load != "other"}
        into = copies.GAMES[next(iter(games))] if len(games) == 1 else "their other game"
        return [
            # export, the clipboard and the locations only read: also while the game runs
            [act(f"Export the {n} selected to files...",
                 lambda: actions.export_many(app, chosen), why(itemactions.EXPORT)),
             act(f"Copy the {n} selected to clipboard", lambda: self.copy_to_clipboard(chosen),
                 why(COPY)),
             *([act(f"Copy the locations of the {n} selected",
                    lambda: itemactions.copy_locations(app, chosen), why(LOCATION))]
               if has(LOCATION) else [])],
            [act(f"Copy the {n} selected to another save...",
                 lambda: actions.copy_many(app, chosen), why(COPY), True),
             *([act(f"Copy the {n} selected to {into}",
                    lambda: actions.copy_to_games(app, chosen), why(OTHER_GAME), True)]
               if has(OTHER_GAME) else []),
             act(f"Park the {n} selected in storage", lambda: actions.park_many(app, chosen),
                 why(PARK), True),
             act(f"Move the {n} selected to another save...",
                 lambda: actions.move_many(app, chosen), why(MOVE), True),
             *([act(f"Set the class of the {n} selected...",
                    lambda: actions.set_class_many(app, chosen), why(SET_CLASS), True)]
               if has(SET_CLASS) else []),
             *([act(f"Take the {n} selected off the teleporter's list",
                    lambda: actions.forget_locations(app, chosen), why(FORGET), True)]
               if has(FORGET) else []),
             *copy_in],
            [act(f"Delete the {n} selected...", lambda: actions.delete_many(app, chosen),
                 why(DELETE), True),
             *([act(f"Remove the {n} selected...",
                    lambda: actions.remove_placed_many(app, chosen), why(REMOVE), True)]
               if has(REMOVE) else [])]]

    def _several_why(self, chosen: list) -> Callable[[str], str]:
        """Why an action (by its words on one asset's card) cannot be done to every one of
        ``chosen``: :meth:`_several`'s first."""
        return self._several(chosen)[0]

    def _several(self, chosen: list) -> tuple[Callable[[str], str], Callable[[str], bool]]:
        """(why an action, by its words on one asset's card: Copy to another save..., Park in
        storage, ..., cannot be done to every one of ``chosen``, "" when it can: the first one
        whose own card has it greyed, named, with its card's reason; or that has it not, with
        what it is; whether one of them has it on its card at all). Each card's actions are
        made once."""
        cards: dict[int, dict[str, itemactions.Action]] = {}

        def card(i: int) -> dict[str, itemactions.Action]:
            if i not in cards:
                cards[i] = {itemactions.action_key(a.text): a
                            for group in self.actions_of(chosen[i]) for a in group}
                c = chosen[i]
                # a ship's class is set in Edit ship..., off its card; the
                # several's Set class sets it still, as its card's did
                if c.asset.kind in itemactions.IN_EDITOR and c.asset.kind in upgrades.FIELDS \
                        and c.load != "other":      # a ship's, not a companion's
                    cards[i].setdefault(SET_CLASS, itemactions.set_class_action(self.app, c))
            return cards[i]

        def has(key: str) -> bool:
            return any(key in card(i) for i in range(len(chosen)))

        def why(key: str) -> str:
            # what changes their own saves changes one platform at a time (a move, a park and
            # a delete; a copy only reads them)
            if key in APART and len({c.place.platform for c in chosen}) > 1:
                other = next(c for c in chosen if c.place.platform != chosen[0].place.platform)
                return (f"{actions.called(self.app, chosen[0])} and "
                        f"{actions.called(self.app, other)}: {APART[key]}")
            for i, c in enumerate(chosen):
                said = self._refusal(c, key, card(i).get(key))
                if said:
                    return f"{actions.called(self.app, c)}: {said}"
            return ""
        return why, has

    def _refusal(self, c: Copy, key: str, a) -> str:
        """Why ``c`` cannot have the action ``key`` done with several, its card's ``a`` (None
        when its card has it not); "" when it can."""
        if c.load == "other" and key != COPY_IN:        # S47: only copied into the save
            return IN_OTHER                             # that loads
        if a is None:
            if key == COPY_IN and c.load == "other":
                return f"{self._one(c)} is not copied"
            return NOT_FOR[key].format(one=self._one(c))
        if key == COPY and c.asset.kind in SINGLY:
            return ONE_AT_A_TIME
        if key == PARK and c.asset.kind == "base" and not a.why:
            return BASE_ALONE
        if key == SET_CLASS and not a.why:      # what refuses every one of its kind, said
            snap = getattr(self, "snap", None)  # before the click
            return upgrades.class_why(snap.data if snap is not None else None, c.asset.kind)
        return a.why

    def _one(self, c: Copy) -> str:
        """One of ``c``'s kind in words, as its row's Kind says it: "a multi-tool", "an egg
        item"."""
        kind = self.cells(c)["kind"].lower()
        return f"{'an' if kind[:1] in 'aeiou' else 'a'} {kind}"

    # --- Ctrl+C and Ctrl+V  --------------------------------

    def chosen(self) -> list[Copy]:
        """The assets selected, in the list's order (a group's row, or one a change not
        applied yet takes out, is none)."""
        return [self.rows[i] for i in self.tree.selection() if i in self.rows]

    def _typing(self, widget) -> bool:
        """Whether a key goes to a text box (its own copy and paste), another window or another
        page."""
        top = getattr(widget, "winfo_toplevel", None)
        return getattr(self.app, "current", "") != "assets" or top is None \
            or top() is not self.app or types_in(widget)

    def key_copy(self, event) -> str | None:
        """Ctrl+C: the assets selected on the clipboard (:meth:`copy_to_clipboard`)."""
        if self._typing(event.widget):
            return None
        chosen = self.chosen()
        if not chosen:
            return None
        self.copy_to_clipboard(chosen)
        return "break"

    def key_paste(self, event) -> str | None:
        """Ctrl+V: what the clipboard holds into the save selected (:meth:`paste`)."""
        if self._typing(event.widget):
            return None
        self.paste()
        return "break"

    def copy_to_clipboard(self, chosen: list):
        """``chosen`` on the clipboard: one ship or corvette as its card's Copy to clipboard
        puts it there (as it was: Ship slots pastes it too); else every one, as long as each
        can be copied to another save (Ctrl+V on this page pastes them so), or the status bar
        says which one cannot, and why. The clip, or None."""
        if len(chosen) == 1:
            one = next((a for group in self.actions_of(chosen[0]) for a in group
                        if a.text == CLIP_ONE), None)
            if one is not None:
                if one.on(False):
                    return one.command()
                self.app.set_status(f"Not copied: {one.why}.")
                return None
        if any(c.load == "other" for c in chosen):
            self.app.set_status(f"Not copied: {FROM_OTHER[:1].lower()}{FROM_OTHER[1:]}.")
            return None
        why = self._several_why(chosen)(COPY)
        if why:
            self.app.set_status(f"Not copied: {why}.")
            return None
        snap = self.snap
        clip = clipboard.assets_clip(
            chosen, [present.shown_name(c, snap.data) for c in chosen],
            [snap.save_label(c.place, c.save_name, c.asset.context) for c in chosen])
        self.app.clipboard.copy(clip)
        return clip

    def paste_into(self) -> tuple | None:
        """(the save, its game) the rows selected are of, where Ctrl+V pastes; None when no
        row is selected, or rows of more than one."""
        found = {(c.place, c.asset.context) for c in self.chosen() if c.load != "other"}
        return next(iter(found)) if len(found) == 1 else None

    def paste_check(self, clip) -> str | None:
        """Whether ``clip`` goes into the save of the rows selected (clipboard.light): None
        with no row selected, or rows of more than one save (Ctrl+V asks which), "" when it
        does, else why not, as Ctrl+V's paste refuses that save before anything changes
        (actions.copy_many, itemactions.paste_ship). Kept for the clip, the read and the save:
        another row of the same save asks nothing again."""
        into = self.paste_into()
        if clip is None or into is None:
            return None
        kept = getattr(self, "_paste_checked", None)
        if kept is not None and kept[0] is clip and kept[1] is self.snap and kept[2] == into:
            return kept[3]
        if clip.kind == clipboard.ASSETS:
            why = actions.target_why(self.app, into[0]) or actions.several_why(
                self.app, list(clip.payload), actions._target_why)(*into)
        elif clip.kind in itemactions.SHIPS:
            why = actions.target_why(self.app, into[0]) or itemactions.ship_target_why(
                self.app)(*into)
        else:
            page = PASTED_ON.get(clip.kind) or clipboard.PAGES.get(clip.kind, "another page")
            why = (f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}: "
                   f"paste {'them' if clip.kind == 'items' else 'it'} on {page}")
        self._paste_checked = (clip, self.snap, into, why)
        return why

    def paste(self) -> object:
        """Ctrl+V: the assets on the clipboard copied into the save selected
        ("Ctrl+V on Assets pastes them all into the save selected"), as Copy to another
        save... copies them, one held change each; refused, saying why, when that save cannot
        take them all. A ship or a corvette into its first empty ship slot, fitted to it as
        Ship slots fits one. With no save selected, it asks which."""
        board = getattr(self.app, "clipboard", None)
        clip = board.clip if board is not None else None
        if clip is None:
            self.app.set_status(f"Nothing pasted: {itemactions.CLIP_EMPTY}.")
            return None
        if self.app.read_only:              # a paste changes a save: asked about no more
            self.app.set_status("Close No Man's Sky to change anything.")
            return None
        into = self.paste_into()
        if clip.kind == clipboard.ASSETS:
            return actions.copy_many(self.app, list(clip.payload), into=into, paste=True)
        if clip.kind in itemactions.SHIPS:
            return itemactions.paste_ship(self.app, clip, into)
        page = PASTED_ON.get(clip.kind) or clipboard.PAGES.get(clip.kind, "another page")
        self.app.set_status(f"Nothing pasted: the clipboard holds "
                            f"{clipboard.KIND_WORDS.get(clip.kind, clip.kind)}: paste "
                            f"{'them' if clip.kind == 'items' else 'it'} on {page}.")
        return None

    def row_menu(self, iid: str, column: str) -> tk.Menu:
        """The right-click menu of row ``iid`` ("" for none), at ``column`` ("" for none): what
        its card offers, then showing only its cell's value, then sorting by the column. The
        row is selected first."""
        menu = self.menu
        menu.delete(0, "end")
        c = self.rows.get(iid)
        chosen = [self.rows[i] for i in self.tree.selection() if i in self.rows]
        if c is not None and len(chosen) > 1 and iid in self.tree.selection():
            # several selected (Ctrl or Shift) and one of them clicked: what all of them can do
            self._many_menu(menu, chosen)
            c = None
        elif iid and self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        # on every row and off them (a tester "can't find Import"), right
        # after Export to a file... ("Import and export should be together.")
        imp = itemactions.Action(IMPORT_WORDS, lambda: actions.import_from(self.app),
                                 changes=True)
        groups = itemactions.beside_export(self.actions_of(c) if c is not None else [], imp)
        itemactions.fill_menu(menu, groups, self.app.read_only)
        heading = HEADINGS.get(column)
        if c is not None and heading:
            value = self.cells(c)[column]
            menu.add_separator()
            menu.add_command(label=f"Show only {heading}: {value or '(none)'}",
                             command=lambda: self.show_only(column, value))
        if self.only:
            if c is None or not heading:
                menu.add_separator()
            # the bar's button's words (it said "Show all again")
            menu.add_command(label="Clear Filter", command=self.show_all)
        if heading:
            down, mode = self.sorter.following(column)
            word = self.sorter.word(column, mode)
            menu.add_separator()
            menu.add_command(label=f"Sort by {heading}{' ' + word if word else ''} "
                                   f"({'descending' if down else 'ascending'})",
                             command=lambda: self.sorter.by(column))
        return menu

    # --- the detail card ----------------------------------------------------------------

    def on_read_only(self) -> None:
        self.import_btn.state(["disabled"] if self.app.read_only else ["!disabled"])
        self._on_select()                           # the card's buttons follow the game

    def on_theme(self) -> None:
        self._on_select()                           # the card, in the new look

    def _on_select(self, _e=None) -> None:
        check = getattr(self.app, "clip_check_soon", None)
        if check is not None:
            check()                             # the clipboard line's colour
        sel = self.tree.selection()
        if len(sel) > 1:                    # "clear the asset card, no?"
            self.card(None, self.detail, none=f"{len(sel)} selected")
            self._show_freighter(None)
            return
        gone = getattr(self, "gone_rows", {}).get(sel[0]) if sel else None
        if gone is not None:
            self._show_gone(*gone)
            return
        self._show_detail(self.rows.get(sel[0]) if sel else None)

    def _show_gone(self, c: Copy, what: str) -> None:
        """The card of a row a change not applied yet takes out: what does, and how to keep it."""
        self._show_detail(None)
        for w in self.detail.winfo_children():
            if isinstance(w, ttk.Label):
                w.destroy()
        Selectable(self.detail, self.app, present.shown_name(c, self.snap.data), px(self, 250),
                   font=self.app.f["strike"]).pack(anchor="w", fill="x")
        self._ruled(ttk.Label(self.detail, text=f"A pending change takes it out: {what}. It goes "
                                                f"when you apply the changes; Undo or Discard all "
                                                f"pending changes keeps it.",
                              style="CardMuted.TLabel", wraplength=px(self, 250), justify="left"),
                    self.detail).pack(anchor="w", pady=(8, 0))

    def _ruled(self, label: ttk.Label, into: tk.Misc) -> ttk.Label:
        """``label`` wrapped at the width of the card ``into``, however wide its pane is dragged,
        as the card's selectable words are (Why does the text fill only the
        left-side???)."""
        wrap_to(label, into.ruler, pad=px(self, 4), floor=px(self, 120))
        return label

    @waits                               # the asset drawn, pixel by pixel
    def _picture(self, c: Copy, into: tk.Misc) -> None:
        """The asset as the game draws it, under its name, when the game data can draw it with
        its colours right (none otherwise, and no room kept for one)."""
        live = self.snap.live
        saves = live.others if c.load == "other" else live.saves
        facts = next((s.facts for s in saves if s.place == c.place), None)
        looks = getattr(facts, "looks", None) or {}
        try:
            png = pictures.of_asset(self.snap.data, c.asset, looks.get(saveindex.name_key(c.asset)))
        except Exception:  # noqa: BLE001 - a picture is extra: the card is made whole all the same
            log.warning("an asset's picture failed", exc_info=True)
            return
        if not png:
            return
        try:
            image = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
        except tk.TclError:
            return
        image = fitted(image, px(self, PICTURE_ROOM))
        label = tk.Label(into, image=image, borderwidth=0,
                         background=self.app.p.get("card", self.app.p["bg"]))
        label.picture = image               # kept with the label, or Tk lets it go
        label.pack(anchor="center", pady=(0, 8))
        if c.asset.kind in INACCURATE:      # "(maybe in red)"
            note = ttk.Label(into, text="May be inaccurate", style="Card.TLabel",
                             foreground=self.app.p["danger"])
            note.pack(anchor="center", pady=(0, 8))
            itemactions.tip(note, INACCURATE_WHY)

    def _show_detail(self, c: Copy | None) -> None:
        self.card(c, self.detail)
        self._show_freighter(c)
        self._show_where(c)

    def facts_of(self, c: Copy):
        """The facts of ``c``'s save as the window shows it (with the changes held)."""
        live = getattr(self.snap, "live", None)
        saves = (live.others if c.load == "other" else live.saves) if live is not None else ()
        return next((s.facts for s in saves if s.place == c.place), None)

    def _show_where(self, c: Copy | None) -> None:
        """Where the player of ``c``'s save is: how, the planet, the galaxy, the portal glyphs and
        the places there; the dot of a change not applied yet that moves them
        ("that is the thing that will get the red dot after I click go there")."""
        for w in self.where_body.winfo_children():
            w.destroy()
        self._where_lines, self._where_mark = [], None
        lines: list[tuple[str, bool]] = []         # (words, muted)
        if c is None or self.snap is None:
            lines.append(("Select an asset to see where you are in its save.", True))
        else:
            player = getattr(self.facts_of(c), "player", None) or {}
            # "Main - Expedition [S3]" when it loads its expedition
            label = " ".join(self.snap.save_label(c.place, c.save_name,
                                                  player.get("context") or "").split())
            if not player:
                lines.append((f"Save '{label}' does not say where you are.", True))
            else:
                self._where_mark = dots.Marks(self.app.held).of(
                    c.place, goto.PLAYER_MARK.get(player["context"], goto.PLAYER_MARK["base"]))
                # one sentence, selectable for copy
                lines.append((goto.where_sentence(
                    player, label, present.galaxy_name(self.snap.data, player["galaxy"])), False))
                if self._where_mark is not None:
                    lines.append(("After the changes not applied yet.", True))
        head = ttk.Frame(self.where_body, style="Card.TFrame")
        head.pack(fill="x")
        dot = dots.image(self.app, self._where_mark)
        if dot:
            tk.Label(head, image=dot, borderwidth=0,
                     background=self.app.p.get("card", self.app.p["bg"])).pack(side="left",
                                                                               anchor="n",
                                                                               padx=(0, 4))
        for n, (text, muted) in enumerate(lines):
            words = Selectable(head if n == 0 else self.where_body, self.app, text,
                               px(self, 250), muted=muted)
            words.pack(side="left" if n == 0 else "top", anchor="w", fill="x", expand=n == 0)
            self._where_lines.append(text)

    def where_text(self) -> str:
        """Where you are's lines, as shown (for the tests)."""
        return " | ".join(self._where_lines)

    def where_mark(self) -> str | None:
        """The dot Where you are shows: dots.NEW, dots.OLD or None."""
        return self._where_mark

    def freighter_of(self, c: Copy | None) -> Copy | None:
        """The freighter a freighter base ``c`` is on: the current one, of the same save, the
        same half of its slot and the same game; None for any other asset."""
        if c is None or self.snap is None or c.asset.kind != "base" \
                or c.asset.model != "FreighterBase":
            return None
        return next((f for f in self.snap.index.copies
                     if f.place == c.place and f.load == c.load
                     and f.asset.context == c.asset.context and f.asset.kind == "freighter"
                     and f.asset.index is None), None)

    def _show_freighter(self, c: Copy | None) -> None:
        """The freighter's card under a freighter base's, with the way to it; no such pane for
        any other asset."""
        owner = self.freighter_of(c)
        shown = str(self.freighter_card) in [str(pane) for pane in self.side.panes()]
        if owner is None:
            if shown:
                self.side.forget(self.freighter_card)
            return
        if not shown:
            self.side.add(self.freighter_card, weight=1)
        for w in self.freighter_card.winfo_children()[1:]:     # its title stays
            w.destroy()
        body = ttk.Frame(self.freighter_card, style="Card.TFrame")
        body.pack(fill="both", expand=True)
        self.card(owner, body, jump=lambda: self.show_copy(owner))

    def card(self, c: Copy | None, into: tk.Misc, *, jump: Callable[[], object] | None = None,
             none: str = "Select an asset", here: str = "assets") -> None:
        """``c``'s card in ``into`` (emptied first): this page's, and the Inventories page's
        for the asset whose inventory it shows. ``jump``: instead of the
        card's buttons, one, "Jump to asset page", that does it, and the card's right-click
        menu has them all, as they are on the page ``here``. ``none``: what it says when
        there is no asset.

        A card asked for in ``into`` while one is built there (its rows are measured after
        ``update_idletasks``, which runs whatever was queued meanwhile) is not built inside
        it, over rows still in use ("bad window path name"): the last one asked for is drawn
        once the first is done."""
        if getattr(into, "card_building", False):
            into.card_again = (c, dict(jump=jump, none=none, here=here))
            return
        into.card_building, into.card_again = True, None
        try:
            self._card(c, into, jump=jump, none=none, here=here)
        finally:
            into.card_building = False
        again, into.card_again = into.card_again, None
        if again is not None:
            self.after_idle(lambda: into.winfo_exists() and self.card(again[0], into, **again[1]))

    def _card(self, c: Copy | None, into: tk.Misc, *, jump: Callable[[], object] | None,
              none: str, here: str) -> None:
        for w in into.winfo_children():
            w.destroy()
        unbind_context(into)           # the menu of the asset shown before it went too
        # at least this wide, and as wide as the card: the width its words wrap at
        into.ruler = ttk.Frame(into, style="Card.TFrame", width=px(self, 260), height=1)
        into.ruler.pack(side="bottom", fill="x")
        if c is None:
            self._ruled(ttk.Label(into, text=none, style="CardMuted.TLabel",
                                  wraplength=px(self, 250), justify="left"), into).pack(anchor="w")
            return
        data, f = self.snap.data, self.app.f
        # its words may be selected and copied
        Selectable(into, self.app, present.shown_name(c, data), px(self, 250),
                   font=f["h2"]).pack(anchor="w", fill="x")
        sub = present.type_name(data, c.asset) + (f"  -  {c.asset.cls} class" if c.asset.cls else "")
        Selectable(into, self.app, sub, px(self, 250), muted=True).pack(
            anchor="w", fill="x", pady=(0, 8))
        self._picture(c, into)
        mark = self.mark_of(c)
        facts = present.facts(c, data, c.save_name or "unnamed save",   # its chip: where
                              location=self._egg_place(c))
        # a ship's and a multi-tool's base stats (need 35)
        held = self.facts_of(c)
        from .. import upgrades
        kept = getattr(held, "stats", None) or {}
        stats = kept.get(saveindex.name_key(c.asset))
        facts = [*facts, *present.stat_rows(c.asset.kind, stats)]
        # each one's range for its type and class, on hover (need 36); a
        # multi-tool's type told from its stats and seeds (N1)
        seeds = [s for _n, s in kept.get(saveindex.name_key(c.asset) + saveindex.SEEDS) or []]
        a = c.asset
        types = upgrades.stat_types(data, a.kind, a.model, a.cls, stats, seeds)
        tips = present.stat_tips(
            a.kind, stats, upgrades.stat_ranges(data, a.kind, a.model, a.cls, stats, seeds),
            a.cls, who=present.stat_type_words(a.kind, types),
            fixed=upgrades.fixed_stats(data, a.kind, types))
        ancestor = self._ancestor(c, kept)
        if ancestor:                            # an egg's likely parent
            facts = [*facts, ("Ancestor", ancestor)]
        issue = self.egg_issue(c)
        if issue is not None:                   # an egg's record and item that do not match
            facts = [*facts, ("Egg check", self.egg_words(c, issue))]
        if self.lost_auth(c):                   # Fabricator parts left in its look
            facts = [*facts, ("Authenticated", "No. " + authentication.words_of(c.asset.kind))]
        if mark is not None:                    # S46: every letter in words, and what it means
            facts = [*facts, ("Loads", f"{mark.text}: {', '.join(mark.words)}. "
                                       + " ".join(mark.explained[1:]))]
        rows = []
        for k, v in facts:
            if k in ("Type", "Class"):          # in the line above
                continue
            if c.load == "other":               # S47: of the slot's other save, said so
                if k == "In use":
                    continue
                if k == "Lives in":
                    half = "restore point" if c.place.member == "B" else "auto-save"
                    v = f"{v}: its {half}, which the game does not load next"
            row = ttk.Frame(into, style="Card.TFrame")
            row.pack(fill="x")
            label = ttk.Label(row, text=k, style="CardMuted.TLabel")
            label.grid(row=0, column=0, sticky="nw")
            if k in tips:
                itemactions.tip(label, tips[k])
            if k == "Lives in":                 # its chip under the words
                chip(row, self.app, c.place, self.snap.place_code(c.place)).grid(
                    row=1, column=0, sticky="nw", pady=(2, 0))
            rows.append((row, v, tips.get(k, "")))
        # the labels' column as wide as its widest label, the values wrapped in the rest
        into.update_idletasks()
        side = max((max(w.winfo_reqwidth() for w in r.winfo_children()) for r, _v, _t in rows),
                   default=0) + px(self, 10)
        for row, v, tip in rows:
            row.columnconfigure(0, minsize=side)
            row.columnconfigure(1, weight=1)
            value = Selectable(row, self.app, v, max(px(self, 120), px(self, 250) - side))
            value.grid(row=0, column=1, rowspan=2, sticky="new")
            if tip:
                itemactions.tip(value, tip)
        url = present.glyphs_url(c)
        if url:                                 # a link to glyphs.had.sh
            link = tk.Label(into, text="Show on glyphs.had.sh", cursor="hand2")
            self.app.paint(link, foreground="accent", background="card")
            link.pack(anchor="w", pady=(4, 0))
            link.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
            self.glyphs_link = link
        ttk.Label(into, text=f"Saved {time.strftime('%Y-%m-%d %H:%M', time.localtime(c.saved_at))}",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))
        badge = present.copies_text(self.snap.index, c) or "no other copies, none earlier in vault"
        # its own colour, not the link's above it ("making you think that the
        # "also in 2 other saves" is also a link")
        self._ruled(ttk.Label(into, text=badge, style="CardBadge.TLabel",
                              wraplength=px(self, 250)),
                    into).pack(anchor="w", pady=(8, 2))
        if jump is not None:            # elsewhere: only the way to it
            ttk.Button(into, text="Jump to asset page", command=jump).pack(fill="x", pady=(8, 2))
            # ... and the rest from its right-click menu, as on its own page
            # (Make them the same)
            for w in self._inside(into):
                bind_context(w, lambda e: self._card_menu(e, c, here, jump))
            return
        read_only = self.app.read_only
        groups = self.actions_of(c)
        for n, group in enumerate(groups):
            if n:
                ttk.Separator(into).pack(fill="x", pady=8)
            for a in group:
                b = ttk.Button(into, text=a.text, command=a.command or (lambda: None))
                b.pack(fill="x", pady=2)
                if not a.on(read_only):
                    b.state(["disabled"])
                if a.why:               # greyed, and why when the mouse is over it
                    itemactions.tip(b, a.why)
        if read_only and any(a.changes for group in groups for a in group):
            self._ruled(ttk.Label(into, text="Close No Man's Sky to change anything.",
                                  style="CardMuted.TLabel", wraplength=px(self, 250)),
                        into).pack(anchor="w")

    @staticmethod
    def _inside(w: tk.Misc) -> list:
        return [w] + [d for c in w.winfo_children() for d in AssetsPage._inside(c)]

    def _card_menu(self, e, c: Copy, here: str, jump: Callable[[], object]) -> None:
        """The right-click menu of a card shown elsewhere: everything ``c``'s card offers on
        its own page, greyed as there, with the way to it."""
        menu = getattr(self, "card_menu", None)
        if menu is None:
            menu = self.card_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        itemactions.fill_menu(menu, itemactions.of_asset(self.app, c, here=here, jump=jump),
                              self.app.read_only)
        if menu.index("end") is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def actions_of(self, c: Copy) -> list[list[itemactions.Action]]:
        """What can be done with ``c`` here (itemactions.of_asset): the card's buttons and the
        row's menu are both made from it. An egg whose record and item do not match: what puts
        it right first; an egg item with no record: only that (it is no egg)."""
        where = [itemactions.copy_location(self.app, c)]
        if c.asset.kind == "settlement":    # minimal: the copy the Saves page has
            return [where, [itemactions.go_there(self.app, c),
                     itemactions.Action("Copy to another save...",
                                        lambda: actions.copy_this_settlement(self.app, c),
                                        changes=True)]]
        if c.asset.kind == "system":        # wake in its station; copy it (U30)
            return [where, [itemactions.go_to_system(self.app, c),
                     itemactions.Action("Copy to another save...",
                                        lambda: actions.copy_to(self.app, c),
                                        itemactions.copy_to_why(self.app, c), True)]]
        if c.asset.kind in ("beacon", "geobay"):    # Go there (2026-11-28)
            # and Remove... (need 52), as itemactions.of_asset makes it
            # (Go there alone here hid it from the card and the menu)
            remove = [a for g in itemactions.of_asset(self.app, c, here="assets") for a in g
                      if a.text == itemactions.REMOVE_PLACED]
            return [where, [itemactions.go_there(self.app, c)], remove] if remove else \
                [where, [itemactions.go_there(self.app, c)]]
        issue = self.egg_issue(c)
        fixes = self.egg_fixes(c, issue) if issue is not None else []
        if isinstance(c.asset.facts, dict) and c.asset.facts.get(eggcheck.ITEM_ROW):
            return [fixes] if fixes else []
        groups = itemactions.of_asset(self.app, c, here="assets")
        return [fixes, *groups] if fixes else groups

    def _open_selected(self) -> None:
        sel = self.tree.selection()
        c = self.rows.get(sel[0]) if sel else None
        if c is not None:
            self._open(c)

    def _open(self, c: Copy) -> None:
        """A double-click on a row: Open its inventory; a companion's or a
        frigate's editor ("opened ... by a
        double-click"), as its menu offers it; on the freighter, Edit freighter...
        (its editor "and a double-click"), its inventory where that cannot open, the status
        bar saying why."""
        if c.asset.kind == "companion" and c.load != "other":
            itemactions.run_first(self.app, self.actions_of(c), itemactions.EDIT_COMPANION)
            return
        if c.asset.kind == "frigate" and c.load != "other":
            # a frigate has no inventory: its editor
            action = next((a for group in self.actions_of(c) for a in group
                           if a.text == itemactions.EDIT_FRIGATE), None)
            if action is not None and action.on(bool(getattr(self.app, "read_only", False))):
                action.command()
            elif action is not None:
                self.app.set_status(f"{itemactions.EDIT_FRIGATE[:-3]}: "
                                    f"{action.why or 'not while the game runs'}.")
            return
        edit = None
        if c.asset.kind == "freighter":
            edit = next((a for g in self.actions_of(c) for a in g
                         if a.text == itemactions.EDIT_FREIGHTER), None)
        if edit is not None and edit.on(self.app.read_only):
            edit.command()
            return
        itemactions.open_inventory(self.app, c)
        if edit is not None:
            why = edit.why or "nothing is changed while the game runs"
            self.app.set_status(f"{itemactions.EDIT_FREIGHTER[:-3]}: {why}. Its inventory is "
                                "shown instead.")

    def _copies(self, c: Copy) -> None:
        itemactions.every_copy(self.app, c, self)
