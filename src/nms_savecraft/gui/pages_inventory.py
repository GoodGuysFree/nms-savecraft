"""The Inventories page: one inventory of one save as the game lays it out, with the game's
icons (U2), and what can be changed in it (phase 7): drag a stack to move or swap it;
right-click a slot to fill, set, repair, duplicate, move to another inventory or save, or remove it;
add an item; repair or fill everything. Every change goes through :mod:`.actions`."""
from __future__ import annotations

import dataclasses
import gc
import logging
import math
import re
import os
import time
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import exocraft, freighter
from .. import inventory_edits as ie
from .. import clipboard, config, edits, gamedata, itemclip, present, rewards, writer
from ..held import CELL
from . import actions, dots, itemactions, savelist, timing
from .gamechoice import PickedGames
from .messagebox import window_title
from .waiting import wait_cursor, waits
from .pages_items import owner_names
from .scrolling import Scrolled, fit_rows, x11_wheel
from .widgets import (bind_context, unbind_context, popup, MARK_RISK, MARK_WIDTH, Card, Selectable, cell_tips,
                      centre_over, closes_on_escape, copies_rows, placing, follows_sorting,
                      holds, key_words, make_sortable, menu_keys, open_menu_at, px,
                      scrolled_tree, types_in, with_command, bind_letters)

log = logging.getLogger(__name__)
GAP = 5
#: A storage container's entry on the list's right-click menu.
RENAME_CHEST = "Rename container..."
#: Another save's container names, into this save's containers.
COPY_CHEST_NAMES = "Copy container names..."
SHIFT = 0x0001                  # a key event's state with Shift held
#: Copy and paste of stacks (need 26 subset).
COPY_STACKS, PASTE_HERE, PASTE_EMPTY = "Copy to clipboard", "Paste here", "Paste into empty slots"
#: Sort, with its ways: it asks how.
SORT = "Sort..."
#: The widest amount a slot shows: every cell holds it, one size everywhere.
FIT = "9,999/9,999"
SUPERCHARGED = "TechBonus"
OPEN_ALL = "Open all slots"
SUPERCHARGE_ALL, REVERT_SUPERCHARGED = itemactions.SUPERCHARGE_ALL, itemactions.REVERT_SUPERCHARGED
UNBUILT = "unbuilt"              # an exocraft the save cannot summon: its row muted
BROKEN_SLOT = ie.BROKEN_SLOT    # a Broken entry: the game drops what the slot holds on load
#: The asset kinds an inventory's owner may be, for its card (pages_assets.INVENTORY_OWNERS
#: the other way round)
OWNER_KINDS = {"ship": ("ship", "corvette"), "multitool": ("multitool",),
               "exocraft": ("exocraft",), "freighter": ("freighter",)}
OWNER_WORDS = {"ship": "ship", "multitool": "multi-tool", "exocraft": "exocraft",
               "freighter": "freighter"}
ELLIPSIS = "\u2026"
#: A storage container's colour, a square by its name: its
#: side in the list and by the title (at 96 dpi), and its edge, which shows it on any look.
LIST_SWATCH, TITLE_SWATCH = 11, 15
SWATCH_EDGE = "#808080"


def listed(inv, no_freighter: frozenset = frozenset()) -> bool:
    """Whether the page lists ``inv``: a cargo inventory, which the game no longer uses
    (:func:`inventory_edits.retired`), only while it holds something to take out; not an
    empty grave (I don't think it makes sense to show the 'Grave'); no freighter inventory of
    a game in ``no_freighter`` (:func:`freighter.without`: its starting grids, not the
    player's yet)."""
    if freighter.hides_inventory(inv, no_freighter):
        return False
    empty = not any(s.item for s in inv.slots)
    if ie.retired(inv):
        return not empty
    if exocraft.never_owned(inv.owner, inv.index):
        return False                    # the cut Hovercraft: no player owns one
    return not (inv.owner == "grave" and not inv.valid and empty)


#: The slot's edge the icon leaves showing: the supercharged and selected edges are 3 px.
EDGE = 3
#: How much of the slot inside its edge the icon takes (80% of full size).
ICON_SHARE = 0.75                # 75%, after 80% and the whole slot


def _outlined(cv, x: int, y: int, text: str, anchor: str, font, tags: tuple, p: dict) -> None:
    """``text`` over an icon, as it reads in either theme: an outline 1 px all round, the
    words on top (black outlined in white in the light theme, white outlined in black in the
    dark; a grey shadow was tried and taken back)."""
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx or dy:
                cv.create_text(x + dx, y + dy, text=text, anchor=anchor, font=font,
                               fill=p["slot_outline"], tags=tags)
    cv.create_text(x, y, text=text, anchor=anchor, font=font, fill=p["slot_text"], tags=tags)


#: The class shields' colours, from the game's CLASSMINI textures (approximate).
BADGE_COLOURS = {"C": "#30a080", "B": "#4090f0", "A": "#8830c8", "S": "#f0a000",
                 "X": "#505050", "?": "#9040f0", "!": "#505050"}


def _badge(cv, left: int, bottom: int, letter: str, font, tags: tuple) -> None:
    """A slot's class as the game draws it: a small shield in its colour, the
    letter in white, at the slot's left edge."""
    h = font.metrics("linespace") + 6
    w = max(font.measure(letter) + 8, round(h * 0.8))
    top, mid = bottom - h, left + w / 2
    cv.create_polygon(left, top, left + w, top, left + w, top + h * 0.62, mid, bottom,
                      left, top + h * 0.62, fill=BADGE_COLOURS.get(letter, "#505050"),
                      outline="#ffffff", width=1, tags=tags)
    cv.create_text(mid, top + h * 0.4, text=letter, font=font, fill="#ffffff", tags=tags)


def _cell_look(p: dict, special: str | None, slot) -> tuple[str, int, str]:
    """An open cell's fill, edge width and edge colour, in every inventory of the page: a
    supercharged slot a strong yellow tint and edge; a broken technology red, one not installed
    blue, as the game draws them; a broken slot red, whatever it holds."""
    fill = p["slot_bg"] if slot is not None and slot.item else p["slot_empty"]
    width, outline = 1, p["border"]
    if special == SUPERCHARGED:
        fill, width, outline = p["slot_super"], 3, p["super"]
    if slot is not None and slot.item and ie.broken(slot):
        fill = p["slot_damaged"] if slot.installed is not False else p["slot_install"]
    if special == BROKEN_SLOT:
        fill = p["slot_damaged"]
    return fill, width, outline


def _hatch(cv, x0: int, y0: int, cell: int, p: dict, tag: str) -> None:
    """A slot not open yet: its own tone and diagonal lines, unlike any open slot in either
    theme (2026-11-16: the dashed outline could hardly be seen)."""
    cv.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill=p["closed_bg"], outline="",
                        tags=("closed", tag))
    step = max(6, cell // 8)
    for d in range(step, 2 * cell, step):           # the lines x + y = d inside the square
        ax, bx = min(d, cell), d - min(d, cell)
        cv.create_line(x0 + ax, y0 + d - ax, x0 + bx, y0 + d - bx, fill=p["closed_hatch"],
                       tags=("closed", tag))


def amount_text(slot) -> str:
    """"250/9,999": how many a slot holds and how many fit (a technology's charge and its
    most, 1/1 too); "" when the save does not say."""
    amount, most = slot.amount, slot.max_amount
    if not (isinstance(amount, (int, float)) and isinstance(most, (int, float))) \
            or isinstance(amount, bool) or isinstance(most, bool):
        return ""
    return f"{amount:,.0f}/{most:,.0f}"


def title_note(vehicles: dict, inv) -> str:
    """" (not owned)" or " (Geobay gone)" after an exocraft's title, by its state in
    ``vehicles`` (:func:`exocraft.states`); "" for one the save can summon, or not an
    exocraft."""
    if inv.owner != "exocraft":
        return ""
    note = exocraft.TITLE_NOTE.get(vehicles.get((inv.context, inv.index)))
    return f" ({note})" if note else ""


def amount_shown(slot, item) -> str:
    """The numbers a slot shows: none on a technology the game does not recharge, which the
    game shows without numbers whatever the save holds ("-1/100")."""
    return amount_text(slot) if present.shows_amount(slot.kind, item) else ""


def cell_lines(name: str, width: int, measure, most: int) -> list[str]:
    """``name`` in at most ``most`` lines of at most ``width`` (``measure(text)`` gives a
    text's width): broken between words, a line that still does not fit cut short with an
    ellipsis."""
    def clip(text: str) -> str:
        if measure(text) <= width:
            return text
        while text and measure(text + ELLIPSIS) > width:
            text = text[:-1]
        return text.rstrip() + ELLIPSIS

    lines: list[str] = []
    line = ""
    for word in name.split():
        if line and measure(f"{line} {word}") > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    if len(lines) > most:
        lines = lines[:most - 1] + [" ".join(lines[most - 1:])]
    return [clip(line) for line in lines]



#: An egg's item: ^EGG<n> names Eggs[n-1] of its save and game.
_EGG_ITEM = re.compile(r"EGG(\d+)")


def _listed(inv) -> bool:
    """An inventory offered as a place for a stack: not one for technology only, not a grave
    (what lies there is lost when the player dies again), not a cargo inventory (the game no
    longer uses them). A full one is listed, marked (:func:`target_name`: "I definitely don't
    see the freighter")."""
    return inv.owner != "grave" and not ie.tech_only(inv) and not ie.retired(inv)


def _takes(inv) -> bool:
    """An inventory a stack may be moved into now: listed, with a free slot."""
    return _listed(inv) and bool(ie.free_slots(inv))


def target_name(name: str, inv) -> str:
    """``name`` as a choice of where a stack goes: "(full)" after a full inventory."""
    return name if ie.free_slots(inv) else f"{name} (full)"


def stack_target_why(here) -> callable:
    """Why a stack of the save at ``here`` does not go to a save (Move, Copy, Fetch): only to
    one of its platform (a move writes both at once, all Steam or all Xbox)."""
    def why(place, game: str) -> str:
        return "" if place.platform == here.platform else actions.MOVE_PLATFORM
    return why

class _Later:
    """Marks read when the held change is made, after its edit is built (writer.make_held):
    what ``made`` holds then."""

    def __init__(self, made: list) -> None:
        self.made = made

    def __iter__(self):
        return iter(list(self.made))


#: A lining's dashes: their length, the gap between them and the line's width, in pixels
#: at 100%; and how far inside the cell it runs, just inside a selected slot's box (1 to 4).
LINING_DASH, LINING_GAP, LINING_WIDTH, LINING_INSET = 7, 4, 2, 5


def _lining(cv, x0: float, y0: float, cell: int, colour: str, tags: tuple) -> None:
    """A dashed lining just inside the cell at (x0, y0) (dashed line
    instead of dotted ... just inside of where the rectangle would be for a selected slot,
    like an inner-lining), drawn as short lines: Tk's own dash pattern draws dots on
    Windows."""
    dash, gap, width = (px(cv, n) for n in (LINING_DASH, LINING_GAP, LINING_WIDTH))
    inset = px(cv, LINING_INSET) + width / 2
    a, b, c, d = x0 + inset, y0 + inset, x0 + cell - inset, y0 + cell - inset
    for sx, sy, ex, ey in ((a, b, c, b), (c, b, c, d), (c, d, a, d), (a, d, a, b)):
        length = abs(ex - sx) + abs(ey - sy)
        if length <= 0:
            continue
        ux, uy, t = (ex - sx) / length, (ey - sy) / length, 0.0
        while t < length:
            u = min(t + dash, length)
            cv.create_line(sx + ux * t, sy + uy * t, sx + ux * u, sy + uy * u, fill=colour,
                           width=width, capstyle="butt", tags=tags)
            t += dash + gap


def _shift_held() -> bool | None:
    """Whether Shift is down now, as Windows says; None elsewhere (its release event says it)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)   # VK_SHIFT
    except (AttributeError, OSError):
        return None


def rows_in_view(view: tuple[float, float], rows: int) -> tuple[int, int]:
    """The first and the last row wholly in sight, from the grid canvas's ``yview()``
    fractions of its ``rows`` rows."""
    top, bottom = view
    return math.ceil(top * rows - 1e-6), math.floor(bottom * rows + 1e-6) - 1


def swatch(app, colour: str | None, size: int = LIST_SWATCH, gap: int = 0
           ) -> tk.PhotoImage | str:
    """A square of ``colour`` ("#RRGGBB") ``size`` across (at 96 dpi) with a grey edge, and
    ``gap`` clear after it, for a list's first column or before a title: a storage
    container's colour; "" for None."""
    if not colour:
        return ""
    side, room = px(app, size), px(app, gap) if gap else 0
    cache = app._icons.setdefault("swatch", {})
    key = (colour, side, room)
    if key not in cache:
        img = tk.PhotoImage(master=app, width=side + room, height=side)
        img.put(SWATCH_EDGE, to=(0, 0, side, side))
        img.put(colour, to=(1, 1, side - 1, side - 1))
        cache[key] = img
    return cache[key]


class InventoriesPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.save = tk.StringVar()
        self.places: dict[str, object] = {}         # combobox label -> LiveSave
        # combobox label -> the game it shows of a save with an expedition ("base" or
        # "expedition", each listed as a save of its own); else None
        self.games: dict[str, str | None] = {}
        # the game shown of each save with both, kept for the next start (gamechoice)
        self.kept_games = PickedGames(app, "inventories")
        self.inventories: list[api.Inventory] = []
        self.container: api.Inventory | None = None
        self.sel: api.Slot | None = None
        self.shown = None                           # the place of the save listed
        self.cell = 60
        # one page per asset: the owner's other inventories drawn above and below the
        # one chosen, with their grids' tops; the height of a block's name line
        self.other_blocks: list = []
        self._block_head = 0
        self._decoded: dict = {}
        self._vehicles: dict = {}                   # each save's exocraft states
        # each save's stack-limit setting, by inventory (the Add item amount)
        self._stack_options: dict = {}
        # each save's storage containers' own names, by inventory
        self._chest_names: dict = {}
        # and the colours their names give them
        self._chest_colours: dict = {}
        # the seed each technology inventory's supercharged layout is drawn from
        self._layout_seeds: dict = {}
        self._primary: dict = {}                    # each save's exocraft in use, by context
        self._drag = None
        self._picked: tuple[int, int] | None = None    # the slot clicked: boxed in blue
        # more cells picked with Ctrl+click, of the inventory at _picks_where (need 26)
        self.picks: set[tuple[int, int]] = set()
        self._picks_where: tuple | None = None
        # several picked in an inventory left for another: {cell: item} by _picks_key, picked
        # again when it is gone back to
        self._kept_picks: dict[tuple, dict] = {}
        self._ctrl_toggle: tuple[int, int] | None = None
        self._build()
        board = getattr(app, "clipboard", None)
        if board is not None:               # what a paste would fill is outlined: drawn again
            board.listen(lambda: self.draw() if getattr(self.app, "current", "") ==
                         "inventories" else None)

    def _build(self) -> None:
        app = self.app
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Inventories", font=app.f["title"]).pack(side="left")
        ttk.Label(head, text="   what each inventory holds, as the game lays it out",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        # the panels' dividers drag; the grid takes what the window gains
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(8, 8))
        # a width of its own: the list stretches with it, and a list that asks for its new
        # width does not pull the divider back where it was
        left = ttk.Frame(body, width=px(self, 460))
        left.pack_propagate(False)
        # the save box labelled, and the list's Clear sort on the right, as on every page
        top = ttk.Frame(left)
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left", padx=(0, 6))
        clear_sort = ttk.Button(top, text="Clear sort", command=self.app.clear_sort)
        clear_sort.pack(side="right", padx=(6, 0))
        self.box = ttk.Combobox(top, textvariable=self.save, state="readonly", width=28)
        self.box.pack(side="left", fill="x", expand=True)
        self.box.bind("<<ComboboxSelected>>", lambda e: self._on_save())
        # by name or by slot, the same choice as the "which save?" lists,
        # and the platforms shown: every save list's, on a line of its own
        # (beside the save box, which takes the room, a narrow list pane left it none:
        # check 7)
        # its own (Each page should have its own stored state); by name at
        # first when the "which save?" lists were
        self.filter = savelist.SaveFilter(self.app, "inventories", self._refill_saves,
                                          by_name_at_first=actions._sorted_by_name(self.app))
        sorting = self.filter.bar(left)
        sorting.pack(fill="x", pady=(4, 0))
        self.by_name, self.by_name_box = self.filter.by_name, self.filter.by_name_box
        # its first column: a storage container's colour, a small square by its name
        # ("Swatch by its name")
        tf, self.containers = scrolled_tree(left, [("name", "Inventory", 230), ("loads", "(!)", 90),
                                                   ("n", "Used / Open / Max", 120)], height=22,
                                            floors={"loads": MARK_WIDTH, "n": 120},
                                            show_tree=True)
        # it takes the room its pane is given, and sorts by its headings
        tf.pack(fill="both", expand=True, pady=(6, 0))
        make_sortable(self.containers)
        follows_sorting(clear_sort, self.containers)
        self.app.paint_tag(self.containers, MARK_RISK, foreground="mark_risk")
        self.app.paint_tag(self.containers, UNBUILT, foreground="muted")
        cell_tips(self.containers, "loads", self._mark_tip)
        self.containers.bind("<<TreeviewSelect>>", self._on_container)
        bind_context(self.containers, self._list_menu)
        copies_rows(self.containers, ctrl_c=False)  # Ctrl+C copies the stacks picked
        # the slot's card over the card of the asset whose inventory it is, its picture too
        # ("I want the asset card on the bottom"; "around half-height"); the
        # line between moves
        side = ttk.PanedWindow(body, orient="vertical")
        self.detail = Card(side, app, "Slot")
        self.asset_card = Card(side, app)
        # it scrolls, as the Assets page's card does: in its half of the side a long card was
        # cut off at the bottom (beta 0.0.2: its last line "clipped below the
        # end of the viewable area")
        self.asset_view = Scrolled(self.asset_card, app, back="card",
                                   inner_style="Card.TFrame", style="Card.TFrame")
        self.asset_view.pack(fill="both", expand=True)
        self.asset_view.canvas.configure(width=px(self, 262))     # the card's own width
        self.asset_body = self.asset_view.inner
        side.add(self.detail, weight=1)
        side.add(self.asset_card, weight=1)
        self._asset_key = None
        self._halved = True                 # half and half, until the line is dragged

        def halve(e) -> None:
            if self._halved and e.height > 1:
                side.sashpos(0, e.height // 2)

        def dragged(_e) -> None:
            self._halved = False
        side.bind("<Configure>", halve, add="+")
        side.bind("<ButtonRelease-1>", dragged, add="+")
        self.side = side
        mid = ttk.Frame(body, padding=(12, 0))
        body.add(left, weight=0)
        body.add(mid, weight=1)
        body.add(side, weight=0)
        tools = ttk.Frame(mid)
        tools.pack(fill="x", pady=(0, 4))
        # a second row: one row of all of them does not fit the window at its default size
        tools2 = ttk.Frame(mid)
        tools2.pack(fill="x", pady=(0, 6))
        self.add_btn = ttk.Button(tools, text="Add item...", command=self._add)
        self.repair_btn = ttk.Button(tools, text="Repair all",
                                     command=lambda: self._whole(ie.repair_all))
        self.fill_btn = ttk.Button(tools, text="Fill all", command=lambda: self._whole(ie.fill_all))
        # Sort asks how ("there should be multiple options here")
        self.sort_btn = ttk.Button(tools, text=SORT, command=self._sort)
        self.tool_buttons = [self.add_btn, self.repair_btn, self.fill_btn, self.sort_btn]
        # a stack split in two: on for the stack picked when it can be
        self.split_btn = ttk.Button(tools, text=SPLIT, command=self._split_picked)
        # off for an exocraft: the game sets its slots by its type
        self.open_btn = ttk.Button(tools2, text=OPEN_ALL, command=lambda: self._whole(
            lambda root, where: ie.open_slots(root, where, None, self._data())))
        self.tool_buttons.append(self.open_btn)
        # a technology inventory's: every open slot supercharged, or the game's own layout
        self.charge_btn = ttk.Button(tools2, text=SUPERCHARGE_ALL,
                                     command=lambda: self._supercharge_all())
        self.revert_btn = ttk.Button(tools2, text=REVERT_SUPERCHARGED,
                                     command=lambda: self._revert_supercharged())
        self.tool_buttons += [self.charge_btn, self.revert_btn]
        # Lay out technology is parked
        for b in self.tool_buttons:
            b.pack(side="left", padx=(0, 6))
        self.split_btn.pack(side="left", padx=(0, 6))
        ttk.Label(tools2, text=key_words(self, "drag to move, Ctrl-drag to copy, Ctrl+click to "
                                                "pick more, Ctrl+C / Ctrl+V to copy and paste, "
                                                "right-click for more"),
                  style="Muted.TLabel").pack(
            side="left", padx=(8, 0))
        # a ship's or an exocraft's inventory offers to make its owner the one in use (U5)
        self.owner_btn = ttk.Button(tools, style="Accent.TButton")
        # the inventory shown, named in bold under the buttons
        self.title = ttk.Label(mid, font=app.f["h2"])
        self.title.pack(anchor="w", pady=(2, 0))
        self.shape_note = ttk.Label(mid, style="Muted.TLabel")
        self.shape_note.pack(anchor="w", pady=(0, 4))
        wrap = ttk.Frame(mid)
        wrap.pack(fill="both", expand=True)
        self.canvas = app.paint(tk.Canvas(wrap, highlightthickness=0), background="bg")
        vbar = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        # cells wide enough for "amount/most" may not all fit across: then it scrolls sideways
        hbar = ttk.Scrollbar(wrap, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.pack(side="right", fill="y")
        hbar.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", self._wheel)
        # the sideways wheel (Tk's Shift-wheel), sideways: without it the line above takes it
        # and the grid went up and down
        self.canvas.bind("<Shift-MouseWheel>", self._wheel_sideways)
        x11_wheel(self.canvas, self.canvas.bind, self._wheel, self._wheel_sideways)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<B1-Motion>", self._motion)
        bind_context(self.canvas, self._context)
        # the keyboard too (picked by the mouse only): Tab to the grid,
        # the arrows move the slot picked, Shift and an arrow picks one more, Ctrl and an arrow
        # moves without picking, Ctrl+Space picks or lets go the one there, Shift+F10 or the
        # Menu key shows its menu
        self.canvas.configure(takefocus=1)
        for name, step in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)),
                           ("Down", (0, 1))):
            self.canvas.bind(f"<{name}>", lambda e, s=step: self.key_move(*s))
            self.canvas.bind(f"<Shift-{name}>", lambda e, s=step: self.key_move(*s, how="more"))
            for key in with_command(self, f"<Control-{name}>"):
                self.canvas.bind(key, lambda e, s=step: self.key_move(*s, how="keep"))
        for key in with_command(self, "<Control-space>"):
            self.canvas.bind(key, lambda e: self.key_toggle())
        menu_keys(self.canvas.bind, lambda _w: self.key_menu())   # as the key is let go
        self.canvas.bind("<Configure>", lambda e: self.draw())
        # Del while this page shows: Remove the item selected (a text box keeps its own)
        for seq in ("<Delete>", "<KP_Delete>"):
            app.bind_all(seq, self.key_delete, add="+")
        # Ctrl+C, Ctrl+V and Ctrl+Shift+V while this page shows (need 26; a text box keeps
        # its own); Ship slots has its own for ships
        bind_letters(self, app.bind_all, {
            "<Control-c>": self.key_copy, "<Control-C>": self.key_copy,
            "<Control-v>": self.key_paste, "<Control-V>": self.key_paste,
            # Shift+V: into the empty slots
            # (Alt+V; Alt was flaky, a check of an early kit: "Let's try
            # with shift? Shift-V for paste-on-empty-slots?"; Caps Lock: v)
            "<Shift-V>": self.key_paste_empty, "<Shift-v>": self.key_paste_empty})
        # Shift held: the outlines show where Shift+V puts the stacks; let go, the arrangement
        # again
        self._shift = False
        # (not "side": __init__'s side panel is that name, and halve() reads it later)
        for key in ("Shift_L", "Shift_R"):
            app.bind_all(f"<KeyPress-{key}>", lambda e: self.key_shift(e, True), add="+")
            app.bind_all(f"<KeyRelease-{key}>", lambda e: self.key_shift(e, False), add="+")
        # Alt+Tab: the window loses the keyboard before Shift is let go
        # in any window (one pressed in a dialog stayed on)
        app.bind_all("<FocusOut>", lambda e: self.key_shift(e, False), add="+")
        self._show_slot()

    # --- data ---------------------------------------------------------------------------

    def on_snapshot(self, snap) -> None:
        """A new read: shown at once when the page is in view, else when it is next shown."""
        self.snap = snap
        self._owners = owner_names(snap)
        self._stale = True
        if self.app.current == "inventories":
            self._refresh()

    def on_read_only(self) -> None:
        self.draw()                                 # the tool buttons follow the game

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._refresh()
        board = getattr(self.app, "clipboard", None)
        if board is not None and board.clip is not getattr(self, "_drawn_clip", None):
            self.draw()                     # the clipboard changed on another page
        # the save picked last on another page, when this one lists it
        want = self.app.picked_save() if hasattr(self.app, "picked_save") else None
        label = self._label_for(want)
        if label is not None and want != self.shown:
            self.save.set(label)
            self._fill_containers()
        elif want is None and hasattr(self.app, "pick_save"):
            self.app.pick_save(self.shown)          # none picked yet: this one

    def on_theme(self) -> None:
        self.draw()                                 # the grid, in the new look
        self._show_slot()

    def _refresh(self) -> None:
        """Fill the lists from the latest read, keeping the save, inventory and slot in view."""
        self._stale = False
        current = self.places.get(self.save.get())
        keep = None if current is None else (current.place, *self._view())
        snap = self.snap
        self.places, self.games = {}, {}
        for s in self.filter.shown(snap.live.saves):            # the platforms ticked, in order
            # a main game and an expedition; a save with only an expedition (a new game
            # started on one) is listed once, as the save it is
            both = {"base", "expedition"} <= set(s.facts.galaxy or ())
            for game in (("base", "expedition") if both else (None,)):
                label = snap.picker_label_of(s, game or "")     # with its game release
                self.places[label], self.games[label] = s, game
        self.box.configure(values=list(self.places))
        # the save shown, else the one picked last (at start: the one picked when the window
        # was last closed: "let's remember the last save file that was
        # selected"), else the first; of a save with both games, the game last shown of it
        # here, else the one the game loads
        want = self.app.picked_save() if hasattr(self.app, "picked_save") else None
        first = next(iter(self.places.values()), None)
        label = next((k for k, s in self.places.items() if keep and s.place == keep[0]
                      and self.games.get(k) in (None, keep[1])),
                     (None if keep else self._label_for(want))
                     or self._label_for(first.place if first is not None else None) or "")
        self.save.set(label)
        self._fill_containers(keep[1:] if keep else None)
        if want is None and hasattr(self.app, "pick_save"):
            # none picked yet (none kept at the last close either): the save shown is, so the
            # pages shown after it show it too; refreshed only in view
            self.app.pick_save(self.shown)
        dropped, self._dropped = getattr(self, "_dropped", None), None
        if dropped is not None and not self.app.stale:
            timing.log.info("drop to shown in %.2fs", time.perf_counter() - dropped)

    def _resort(self) -> None:
        """Sort by name ticked or not: every save list in that order, the save shown kept; the
        choice kept for the next start and the pickers (actions.choose)."""
        self.filter.changed()

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
            self._refresh()

    def _on_save(self) -> None:
        if actions.after_write(self.app, self._on_save):
            return                      # read once the change being written ends
        chosen = self.places.get(self.save.get())
        game = self.games.get(self.save.get())
        now = self.container.context if self.container is not None else None
        if chosen is not None and (chosen.place != self.shown or game not in (None, now)):
            # another save, or its other game, is a step Back returns from
            self.app.step()
        if chosen is not None and hasattr(self.app, "pick_save"):
            self.app.pick_save(chosen.place)        # followed by the other pages (2026-11-21)
        if chosen is not None and game is not None:
            self.kept_games[chosen.place] = game
        self._fill_containers()

    def follow(self, moved) -> None:
        """A change moved multi-tools in their list (multitools.py), ``moved`` (place, context,
        from, to) each: the one shown is shown where it is now, when the next read comes
        ("It switched to show the Heavy Ozniyk MT", the tool moved into its place)."""
        c = self.container
        if c is None or c.owner != "multitool":
            return
        for place, context, was, to in moved:
            if place == self.shown and context == c.context and was == c.index:
                self.container = dataclasses.replace(c, index=to)
                return

    def view(self) -> tuple:
        """What Back returns to: the save, the inventory and the slot shown."""
        return (self.shown, *self._view())

    def restore(self, view: tuple) -> None:
        place, *keep = view
        label = self._label_of(place, keep[0] if keep else None)
        if label is None:
            return
        if hasattr(self.app, "pick_save"):
            self.app.pick_save(place)               # Back to a save picks it again
        if self.games.get(label) is not None:
            self.kept_games[place] = self.games[label]
        self.save.set(label)
        self._fill_containers(tuple(keep))

    def _view(self) -> tuple:
        c = self.container
        if c is None:
            return (None, None, None, None, None, None)
        x, y = self._picked if self._picked is not None else (None, None)
        return (c.context, c.owner, c.index, c.field, x, y)

    def _read(self, live_save) -> list[api.Inventory]:
        # a save the game has not saved again is decoded once; the file's id tells two
        # writes of one size within one second apart (the save time is whole seconds)
        member = live_save.member
        store, place = self.app.held, live_save.place
        if store.holds(place):              # with its changes not applied yet
            key = (place, "held", hash(store.text(place)))
        else:
            try:
                ino = os.stat(member.data_path).st_ino
            except OSError:
                ino = 0
            key = (place, member.data_size, member.data_mtime, ino)
        if key not in self._decoded:
            for old in [k for k in self._decoded if k[0] == live_save.place]:
                del self._decoded[old]          # only the version the slot loads now is kept
            data = self._data()                 # read here: work runs off the Tk thread
            def work():
                # what it finds is handed back, and kept by the page on the window's thread:
                # never the page's own lists changed away from it
                root = writer.root_seen(store, place)       # it only reads the save
                found = api.inventories_of(root)
                kept = ({tuple(i.where): ie.stack_option(root, i) for i in found},
                        {tuple(i.where): ie.chest_name(root, i) for i in found
                         if i.owner == "storage"},
                        {tuple(i.where): ie.chest_colour(root, i, data) for i in found
                         if i.owner == "storage"},
                        {tuple(i.where): ie.layout_seed(root, i) for i in found
                         if i.owner in ("ship", "multitool", "freighter")})
                # a game's freighter inventories are left out while it owns no freighter
                none = freighter.without(root)
                found = [i for i in found if not freighter.hides_inventory(i, none)]
                return found, exocraft.states(root), exocraft.primary(root), kept
            try:                            # a big save takes seconds: off the Tk thread
                inventories, vehicles, primary, kept = actions.busy(
                    self.app, "Reading the save...", work)
                (self._stack_options[place], self._chest_names[place],
                 self._chest_colours[place], self._layout_seeds[place]) = kept
            except (OSError, ValueError, api.SaveDecodeError) as exc:
                log.error("a save could not be read: %s", type(exc).__name__)
                self.app.set_status("Savecraft could not read this save; nothing was changed. "
                                    "The details are in errors.log (Settings > Bug reports).")
                inventories, vehicles, primary = [], {}, {}
            self._decoded[key] = inventories
            self._vehicles[place] = vehicles
            self._primary[place] = primary
        return self._decoded[key]

    def _fill_containers(self, keep: tuple | None = None) -> None:
        """List the chosen save's inventories; select ``keep`` (context, owner, index, field,
        x, y) when it is there, else the first, with nothing picked."""
        label = self.save.get()
        live_save = self.places.get(label)
        # read before the list is emptied: reading answers the window, and an empty list
        # there would be taken for a step to no inventory
        game = self.games.get(label)
        inventories = [i for i in self._read(live_save) if listed(i)
                       and game in (None, i.context)] if live_save is not None else []
        if self.save.get() != label or self.places.get(label) is not live_save:
            return                  # another save was chosen while this one was read: its fill shows it
        self.containers.delete(*self.containers.get_children())
        self.inventories = inventories
        self.shown = live_save.place if live_save is not None else None
        self.container = self.sel = self._picked = None     # no box left behind
        self.picks = set()                                  # nor a pick
        chosen, kept = 0, False
        data = self._data()
        # what is in use, starred as the Assets page stars it
        using = {(c.asset.context, c.asset.kind, c.asset.index) for c in self.snap.index.copies
                 if c.place == live_save.place and c.asset.current is True}
        kinds = {"ship": ("ship", "corvette"), "multitool": ("multitool",),
                 "exocraft": ("exocraft",)}
        for n, inv in enumerate(self.inventories):
            star = any((inv.context, k, inv.index) in using for k in kinds.get(inv.owner, ()))
            # an exocraft the save cannot summon, said so (the game's data)
            note = exocraft.NOTE.get(self._vehicles.get(live_save.place, {}).get(
                (inv.context, inv.index))) if inv.owner == "exocraft" else None
            used = sum(1 for s in inv.slots if s.item)
            mark = self.snap.mark(live_save.place, inv.context)
            risk = mark is not None and inv.context == "expedition"
            # "Used / Open / Max": Max as the game's limit allows; where no
            # limit is known (a fixed store: trade rocket, fishing, the ingestor) its grid's
            most = ie.limits(inv, data, self._model_of(inv, live_save.place))
            grid = (inv.width or 0) * (inv.height or 0)
            top = max(most["max_slots"] if most else grid, len(inv.valid))
            self.containers.insert("", "end", iid=str(n),
                                   image=swatch(self.app, self._chest_colour(inv, live_save)),
                                   values=(self._inventory_name(live_save, inv)
                                           + (f" ({note})" if note else "")
                                           + (" *" if star else ""),
                                           mark.text if mark is not None else "",
                                           f"{used} / {len(inv.valid)} / {top}"),
                                   tags=((MARK_RISK,) if risk else ())
                                   + ((UNBUILT,) if note else ()))
            if keep and (inv.context, inv.owner, inv.index, inv.field) == keep[:4]:
                chosen, kept = n, True
        self.containers.sorter.again()              # as it was sorted
        if self.inventories:
            self.container = self.inventories[chosen]
            self.containers.selection_set(str(chosen))
            self.containers.see(str(chosen))
            if kept and keep[4] is not None:            # the slot kept is of this one
                self._picked = (keep[4], keep[5])
                self.sel = next((s for s in self.container.slots
                                 if (s.x, s.y) == (keep[4], keep[5])), None)
            moved, self._keep_picks = getattr(self, "_keep_picks", None), None
            if kept and moved:                          # several dragged: still picked there
                self.picks, self._picks_where = set(moved), self._picks_key()
            if not kept:
                self._pick_again()
        self.draw()
        self._show_slot()

    def _mark_tip(self, iid: str) -> str:
        """The words of an inventory's (!) mark (S46)."""
        live_save = self.places.get(self.save.get())
        if live_save is None or not iid.isdigit() or int(iid) >= len(self.inventories):
            return ""
        mark = self.snap.mark(live_save.place, self.inventories[int(iid)].context)
        return mark.tooltip() if mark is not None else ""

    def _inventory_name(self, live_save, inv: api.Inventory) -> str:
        name = present.inventory_label(inv.owner, inv.field, self._owner_of(inv, live_save),
                                       chest_name=self._chest_name(inv, live_save))
        return name + (" (expedition)" if inv.context == "expedition" else "")

    def _chest_name(self, inv: api.Inventory, live_save=None) -> str | None:
        """``inv``'s own name when it is a storage container ("" while it has none), else None."""
        live_save = live_save if live_save is not None else self.places.get(self.save.get())
        if live_save is None:
            return None
        return self._chest_names.get(live_save.place, {}).get(tuple(inv.where))

    def _chest_colour(self, inv: api.Inventory, live_save=None) -> str | None:
        """The colour ``inv``'s name gives it when it is a storage container, else None."""
        live_save = live_save if live_save is not None else self.places.get(self.save.get())
        if live_save is None:
            return None
        return self._chest_colours.get(live_save.place, {}).get(tuple(inv.where))

    def _owner_of(self, inv: api.Inventory, live_save=None) -> str:
        """The name shown for ``inv``'s owner: a ship's, a multi-tool's, an exocraft's."""
        live_save = live_save if live_save is not None else self.places.get(self.save.get())
        if live_save is None:
            return ""
        owner = self._owners.get((live_save.place, inv.context, inv.owner, inv.index), "")
        if not owner and inv.owner == "exocraft":
            owner = present.vehicle_name(self.snap.data, inv.index)
        return owner

    def _on_container(self, _e=None) -> None:
        sel = self.containers.selection()
        chosen = self.inventories[int(sel[0])] if sel else None
        if chosen is not self.container:
            self.app.step()                         # another inventory: a step back returns from
            self.container, self.sel, self._picked = chosen, None, None
            self.picks = set()                      # the picks stay with their inventory
            self._pick_again()                      # those left in this one are back
            self.draw()
            self._show_slot()
            if not getattr(self, "_keep_view", False) and self.other_blocks:
                # one page per asset: chosen in the list, it is scrolled into view, under
                # its name ("it opens the same page ... and just scrolls it")
                self._scroll_canvas_to(-self._block_head)

    # --- one page per asset  ---------------------------------------------

    def _page_of(self, c) -> list:
        """The inventories drawn on one page with ``c``: every inventory of its owner,
        technology first, then the others in the list's order ("we put the tech on top and the
        cargo below it in one page"); ``c`` alone for a storage container and the like."""
        if c is None or c.owner in ("storage", "grave"):
            return [c] if c is not None else []
        mine = [i for i in self.inventories
                if (i.context, i.owner, i.index) == (c.context, c.owner, c.index)]
        if c not in mine:
            return [c]
        return sorted(mine, key=lambda i: (not ie.tech_only(i), mine.index(i)))

    def _region(self) -> tuple[float, float] | None:
        """The top and the bottom of what the grid draws (its scroll region), or None."""
        try:
            top, bottom = (float(v) for v in str(self.canvas.cget("scrollregion")).split()[1::2])
        except (ValueError, tk.TclError):
            return None
        return (top, bottom) if bottom > top else None

    def _scroll_canvas_to(self, y: float) -> None:
        """Scroll the grid so the canvas's ``y`` is at the top of the view (as far as the
        drawing reaches)."""
        region = self._region()
        if region is not None:
            top, bottom = region
            self.canvas.yview_moveto(max(0.0, min(1.0, (y - top) / (bottom - top))))

    def _other_at(self, e):
        """The other inventory of the page under the event ``e`` (its grid's top), or None."""
        cv, step = self.canvas, self.cell + GAP
        cx, cy = cv.canvasx(e.x), cv.canvasy(e.y)
        for inv, top in self.other_blocks:
            width, height = self._shape(inv)
            if top <= cy < top + height * step and 0 <= cx < width * step:
                return inv, top
        return None

    def _switch_at(self, e) -> bool:
        """A click on another inventory of the page: that one is chosen, as in the list, and
        the view stays where it was (what was at its top is at 0 now). Whether it was."""
        hit = self._other_at(e)
        if hit is None:
            return False
        inv, top = hit
        before = self.canvas.canvasy(0)
        n = next((k for k, i in enumerate(self.inventories) if i is inv), None)
        if n is None:
            return False
        self._keep_view = True
        try:
            self.containers.selection_set(str(n))
            self.containers.see(str(n))
            self._on_container()
        finally:
            self._keep_view = False
        self._scroll_canvas_to(before - top)
        return True

    def _choose_at(self, e) -> tuple[int, int]:
        """The cell under the event ``e``, its inventory chosen when it is another one of the
        page: the cell is read first, as a page shorter than the window cannot keep its view
        then, and another cell would be under the mouse."""
        hit = self._other_at(e)
        if hit is None:
            return self._cell_at(e)
        step = self.cell + GAP
        x = int(self.canvas.canvasx(e.x) // step)
        y = int((self.canvas.canvasy(e.y) - hit[1]) // step)
        self._switch_at(e)
        return x, y

    def _draw_page(self, cv, c, width: int, height: int, step: int, cell: int) -> list:
        """The other inventories of ``c``'s page, above and below it, each under its name, and
        the grid's scroll region round them all (``c`` is drawn at 0, as it always was). The
        icons not read yet, to come after the grid (:meth:`_icons_after`)."""
        order = self._page_of(c)
        self.other_blocks = []
        if len(order) < 2:
            cv.configure(scrollregion=(0, 0, width * step, height * step))
            return []
        p, font = self.app.p, self.app.f["bold"]
        head = self._block_head = font.metrics("linespace") + px(cv, 8)
        gap = px(cv, 16)
        at = order.index(c)
        y = -head
        for inv in reversed(order[:at]):
            y -= gap + self._shape(inv)[1] * step
            self.other_blocks.insert(0, (inv, y))
            y -= head
        top = y
        y = height * step + gap
        for inv in order[at + 1:]:
            y += head
            self.other_blocks.append((inv, y))
            y += self._shape(inv)[1] * step + gap
        bottom = max(height * step, y - gap)
        right = max([width * step] + [self._shape(i)[0] * step for i, _y in self.other_blocks])
        cv.configure(scrollregion=(0, top, right, bottom))
        owner = self._owner_of(c)
        for inv, y0 in [(c, 0), *self.other_blocks]:
            words = present.inventory_title(inv.owner, inv.field, owner)
            cv.create_text(0, y0 - head + px(cv, 2), text=words, anchor="nw", font=font,
                           fill=p["accent"] if inv is c else p["fg"], tags=("blockname",))
        coming = []
        for k, (inv, y0) in enumerate(self.other_blocks):
            coming += self._draw_other(cv, inv, y0, step, cell, f"o{k}")
        return coming

    def _draw_other(self, cv, c, oy: int, step: int, cell: int, block: str = "o") -> list:
        """Another inventory of the page, at ``oy``: its slots, names, icons and amounts, as the
        one chosen is drawn; a click on it chooses it. ``block``: its cells' tags begin with it.
        The icons not read yet, (x, y, icon, oy, block) each: they come after the grid, as the
        chosen one's do (the others showed only icons read already)."""
        p, small = self.app.p, self.app.f["slot"]
        line = small.metrics("linespace")
        width, height = self._shape(c)
        valid = set(c.valid)
        special = {(s.x, s.y): s.kind for s in c.special}
        by_xy = {(s.x, s.y): s for s in c.slots}
        never = self._never(c)
        data = self.snap.data if self.snap else None
        icon_size = round((cell - 2 * EDGE) * ICON_SHARE)
        lines = 2 if cell >= px(cv, 60) else 1
        coming = []
        kept = self._kept_in(c)
        for y in range(height):
            for x in range(width):
                x0, y0 = x * step, oy + y * step
                slot = by_xy.get((x, y))
                if (x, y) in never:
                    continue
                if (x, y) not in valid and slot is None:
                    _hatch(cv, x0, y0, cell, p, "other")
                    continue
                # as the chosen one's: its supercharged and broken slots show whatever is picked
                fill, width_px, outline = _cell_look(p, special.get((x, y)), slot)
                cv.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill=fill, outline=outline,
                                    width=width_px, tags=("other", f"{block}cell{x}_{y}"))
                if slot is None or not slot.item:
                    continue
                item = self.shown_item(slot, c) if data is not None else None
                icon = item.icon if item is not None else None
                name = item.name if item is not None else present.item_label(slot.item)
                img, queued = None, False
                if not self.app.icon_ready(icon, icon_size, grow=True):
                    coming.append((x, y, icon, oy, block))  # read after the grid is drawn
                    queued = True
                else:
                    img = self.app.icon(icon, icon_size, grow=True)
                    if img is not None:
                        cv.create_image(x0 + cell // 2, y0 + cell // 2, image=img,
                                        tags=("other", f"{block}icon{x}_{y}"))
                most = lines if img is not None or queued else max(1, (cell - 6) // line)
                for n, text in enumerate(cell_lines(name, cell - 6, small.measure, most)):
                    _outlined(cv, x0 + cell // 2, y0 + 2 + n * line, text, "n", small,
                              ("other",), p)
                letter = getattr(item, "cls", None)
                if letter:              # its class badge, whichever grid is the chosen one
                    _badge(cv, x0 + 3, y0 + cell - 4, letter, self.app.f["bold"],
                           ("other", f"{block}class{x}_{y}"))
                text = amount_shown(slot, item)
                if text:
                    _outlined(cv, x0 + cell - 4, y0 + cell - 6, text, "se",
                              self.app.f["bold"], ("other",), p)
        for x, y in kept:               # several picked there: still picked, to go back to
            x0, y0 = x * step, oy + y * step
            cv.create_rectangle(x0 + 1, y0 + 1, x0 + cell - 1, y0 + cell - 1,
                                outline=p["accent"], width=2, tags=("other", "kept"))
        return coming

    def show_inventory(self, place, context: str, owner: str, index: int | None, field: str | None,
              x: int | None, y: int | None) -> None:
        """Show one inventory of one live save with the slot at (x, y) selected and in view;
        without ``field``, the owner's first inventory."""
        self.filter.reveal(place)           # a save of a platform unticked here
        label = self._label_of(place, context)
        if label is None:
            self.app.set_status("That save is not on this machine now; the list was read again.")
            return
        if self.games.get(label) is not None:
            self.kept_games[place] = self.games[label]
        if label != self.save.get():
            self.save.set(label)
            self._fill_containers()
        n = next((n for n, inv in enumerate(self.inventories)
                  if (inv.context, inv.owner, inv.index) == (context, owner, index)
                  and (field is None or inv.field == field)), None)
        if n is None:
            self.app.set_status("That inventory is not in this save now.")
            return
        self.container = self.inventories[n]
        self.containers.selection_set(str(n))
        self.containers.see(str(n))
        self.sel = next((s for s in self.container.slots if (s.x, s.y) == (x, y)), None) \
            if x is not None else None
        self._picked = (x, y) if x is not None and y is not None else None
        self.update_idletasks()
        self.draw()
        self._show_slot()
        if self.sel is not None and self.sel.y is not None:
            self._reveal([self.sel.y])

    def show_general(self) -> None:
        """Show the exosuit's general inventory of the save shown (players call it cargo)."""
        n = next((n for n, inv in enumerate(self.inventories)
                  if (inv.owner, inv.field) == ("exosuit", "Inventory")), None)
        if n is None:
            return
        self.containers.selection_set(str(n))
        self.containers.see(str(n))
        self._on_container()

    def _reveal(self, wanted: list[int]) -> None:
        """Scroll so the rows ``wanted`` show, only when one of them is out of sight: a view
        that shows them already stays (If it's visible, don't move the
        view - it's disorienting)."""
        if self.container is None or not wanted:
            return
        # in the canvas's own measure: the page may draw other inventories above it
        step = self.cell + GAP
        region = self._region()
        if region is None:
            return
        first_f, last_f = (float(v) for v in self.canvas.yview())
        if first_f <= 0.0 and last_f >= 1.0:
            return                          # all of it shows
        span = region[1] - region[0]
        top, bottom = region[0] + first_f * span, region[0] + last_f * span
        if any(not (top <= r * step and (r + 1) * step <= bottom) for r in wanted):
            first = min(wanted)
            self._scroll_canvas_to((first - 1) * step if first > 0 else
                                   -getattr(self, "_block_head", 0) if self.other_blocks else 0)

    # --- drawing ------------------------------------------------------------------------

    def _shape(self, c: api.Inventory) -> tuple[int, int]:
        xs = [x for x, _y in c.valid] + [s.x for s in c.slots if s.x is not None]
        ys = [y for _x, y in c.valid] + [s.y for s in c.slots if s.y is not None]
        width = max([c.width or 0] + [x + 1 for x in xs]) or 1
        height = max([c.height or 0] + [y + 1 for y in ys]) or 1
        return width, height

    def _tools(self, c) -> None:
        """Each tool button on where it has something to do in the inventory shown (check if there are
        other buttons that need to be greyed out depending on
        the situation): a free slot, something damaged, not full, not sorted, a slot to open
        (never an exocraft's; one whose limit the game data does not give says so). Nothing
        changes while the game runs (S11)."""
        whys = dict(self._tool_whys(c)) if c is not None else {}
        # Supercharge all is not offered for an exocraft at all
        if c is not None and not ie.supercharge_all_offered(c):
            self.charge_btn.pack_forget()
        elif not self.charge_btn.winfo_manager():
            self.charge_btn.pack(side="left", padx=(0, 6), before=self.revert_btn)
        for b in self.tool_buttons:
            on = c is not None and not whys.get(b) and not self.app.read_only
            b.state(["!disabled"] if on else ["disabled"])
            itemactions.tip(b, whys.get(b, ""))
        text, tip = self._open_words(c)
        self.open_btn.configure(text=text)
        if not whys.get(self.open_btn):
            itemactions.tip(self.open_btn, tip)
        why = self._split_why(c)
        on = c is not None and not why and not self.app.read_only
        self.split_btn.state(["!disabled"] if on else ["disabled"])
        itemactions.tip(self.split_btn, why)

    def _open_words(self, c) -> tuple[str, str]:
        """Open all slots' words and tooltip for the inventory ``c``. It opens ``c``'s slots
        only: on a page of several inventories (a ship's technology above its general one) the
        words say which ("Open all tech slots"; a tester took the button for the whole ship's)."""
        if c is None or ie.retired(c):
            return OPEN_ALL, ""
        title = present.inventory_title(c.owner, c.field, self._owner_of(c),
                                        chest_name=self._chest_name(c))
        tip = f"Opens every slot the game allows in {title}."
        if len(self._page_of(c)) < 2:
            return OPEN_ALL, tip
        part = present.inventory_part(c.owner, c.field) or "general"
        return (f"Open all {part.lower()} slots",
                tip + " Each inventory on this page has its own: pick one of its slots first.")

    def _sort(self) -> None:
        """Sort the inventory shown, the way chosen (:data:`inventory_edits.SORTS`)."""
        if self.container is None or self._not_now():
            return
        c, data = self.container, self._data()
        # a way with nothing to do is greyed, saying why
        why = ["sorted that way already" if not ie.sorts(c, data, by)
               else "it needs the game data" if by == "value" and data is None else ""
               for by, _w in ie.SORTS]
        chosen = actions.choose(self, self.app, "Sort how?", [words for _k, words in ie.SORTS],
                                why, title="Sort", ok="Sort")
        if chosen is None:
            return
        by = ie.SORTS[chosen][0]
        self._whole(lambda root, where: ie.sort(root, where, data, by=by))

    def _split_why(self, c) -> str:
        """Why Split is greyed for the stack picked in ``c`` ("" when it is not)."""
        sel = getattr(self, "sel", None)
        if c is None or sel is None or not sel.item:
            return "pick a stack first"
        return ie.split_refused(sel, c)

    def _split_picked(self) -> None:
        sel = getattr(self, "sel", None)
        if sel is not None and sel.item:
            self._split(sel)

    def _split(self, slot, place=None) -> None:
        """Split ``slot``'s stack: the window says how many stay; the rest goes into the first
        free slot."""
        if self.container is None or self._not_now():
            return
        why = ie.split_refused(slot, self.container)
        if why:
            self.app.set_status(f"This stack cannot be split: {why}.")
            return
        place = self._place() if place is None else place
        ref = self._ref(slot)                   # before the dialog (a re-read may come)
        spot = ie.free_slots(self.container)[0]
        data = self._data()
        found = data.item(slot.item, slot.kind) if data is not None else None
        name = found.name if found is not None else present.item_label(slot.item)
        keep = split_dialog(self, self.app, int(slot.amount), name)
        if keep is not None:
            self._edit(lambda r: ie.split(r, ref, keep, *spot, data), place)

    def _tool_whys(self, c) -> list[tuple[ttk.Button, str]]:
        """Each tool button for the inventory ``c``, and why it is greyed ("" when it is not):
        the buttons and the list's right-click menu are both made from it."""
        data, model = self._data(), self._model()
        if ie.retired(c):                   # only taking things out of it
            return [(b, ie.RETIRED) for b in (*self.tool_buttons, self.open_btn)]
        if c.owner == "exocraft":
            opens = "the game sets an exocraft's slots"
        else:
            opens = "" if ie.limits(c, data, model) is None or ie.closed_slots(c, data, model) \
                else "every slot is open"
        picked = getattr(self, "_picked", None)
        shut = picked is not None and picked not in set(c.valid) and not any(
            (s.x, s.y) == picked for s in c.slots)
        # a closed slot picked: nothing goes there
        return [(self.add_btn, "that slot is not open" if shut
                 else "" if ie.free_slots(c) else "no free slot"),
                (self.repair_btn, "" if ie.repairs(c) else "nothing to repair"),
                (self.fill_btn, "" if ie.fills(c) else "nothing to fill"),
                (self.sort_btn, "" if any(ie.sorts(c, data, by) for by, _w in ie.SORTS)
                 else "nothing to sort"),
                (self.open_btn, opens),
                (self.charge_btn, ie.supercharge_all_refused(c, data)),
                (self.revert_btn, ie.revert_supercharged_refused(c, data, self._seed_of(c)))]

    def _list_menu(self, e) -> None:
        """Right-click on the list of inventories: the row is chosen, and its buttons offered in
        their words, greyed as they are, with why ("Only where it makes
        sense"; past the rows, no menu)."""
        iid = self.containers.identify_row(e.y)
        if not iid:
            return
        if self.containers.selection() != (iid,):
            self.containers.selection_set(iid)
        self.containers.focus(iid)
        self._on_container()                # the menu is of the one now shown
        c = self.container
        if c is None:
            return
        menu = getattr(self, "list_menu", None)
        if menu is None:
            menu = self.list_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        itemactions.fill_menu(menu, [self._list_actions(c)], self.app.read_only)
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _list_actions(self, c) -> list[itemactions.Action]:
        """The list's right-click menu for the inventory ``c``: its buttons, then for a storage
        container Rename container...  and Copy container
        names...."""
        group = [itemactions.Action(str(b.cget("text")), b.invoke, why, True)
                 for b, why in self._tool_whys(c)
                 if b is not self.charge_btn or ie.supercharge_all_offered(c)]
        if self.owner_btn.winfo_manager():
            group.append(itemactions.Action(str(self.owner_btn.cget("text")),
                                            self.owner_btn.invoke, self._owner_why, True))
        if c.owner == "storage" and c.field.startswith("Chest") and c.field[5:6].isascii() and c.field[5:6].isdigit():
            group.append(itemactions.Action(RENAME_CHEST, lambda: self.rename_chest(c), "",
                                            True))
            group.append(itemactions.Action(COPY_CHEST_NAMES, lambda: self.copy_chest_names(c),
                                            self._names_why(c), True))
        return group

    def _names_why(self, c) -> str:
        """Why Copy container names... is greyed for the container ``c`` ("" when it is not):
        no other save (nor another game of this one) to copy from, or this save takes no
        change."""
        place = self._place()
        if place is None or self.snap is None:
            return "no save shown"
        why = actions.target_why(self.app, place)
        if why:
            return why
        others = actions.save_choices(self.app, leave_out={(place, c.context)}, source=True,
                                      games=True)
        if not others:
            return "there is no other save"
        return "" if any(not why for _r, _l, why, _g in others) else \
            "no other save can be read now"

    def copy_chest_names(self, c) -> None:
        """Copy container names...: the containers of this save's game shown with no name get
        the names of another save's (or this save's other game's), container by number; those
        named otherwise are listed in a question: Yes renames them too, No keeps their names
        ("Copy container names from another save"; "Ask,
        listing them"). One change; the other save is only read."""
        from . import messagebox
        title = "Copy container names"
        live_save = self.places.get(self.save.get())
        if live_save is None or self._not_now():
            return
        place, context = live_save.place, c.context     # the save it began on
        picked = actions.ask_save(self.app, "Copy the container names of which save?",
                                  title=title, leave_out={(place, context)}, this=place,
                                  source=True, games=True, ok="Copy from this save")
        if picked is None:
            return
        there, game = picked
        store = self.app.held
        try:
            member = actions._member_now(self.app, there)
            reason = writer.source_readiness(member, self.app.settings.game_data_dir())
            if reason:
                messagebox.showinfo(title, reason, parent=self)
                return
            source = actions.busy(self.app, "Reading the save...",
                                  lambda: writer.root_now(store, there))
            target = source if there == place else actions.busy(
                self.app, "Reading the save...", lambda: writer.root_now(store, place))
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            messagebox.showinfo("Copy container names",
                                f"That save cannot be read now: {actions.why(exc)}", parent=self)
            return
        snap = self.snap
        expedition = game == "expedition" and snap is not None and snap.has_expedition(there)
        name = actions._save_name(snap, there) if snap is not None else ""
        name = (name or "unnamed save") + (" (expedition)" if expedition else "")
        plan = ie.chest_names_to_copy(source, game, target, context)
        left_out = "".join(f"\nContainer {n}: {why}" for n, why in plan.refused)
        left_out = f"\n\nLeft out, as the game would not take them:{left_out}" if left_out else ""
        if not plan.fill and not plan.change:
            messagebox.showinfo(title, f"There is no container name to copy from '{name}'"
                                + (": every container named there has that name here already."
                                   if not plan.refused else ".") + left_out, parent=self)
            return
        overwrite = False
        if plan.change:
            filled = ("The containers with no name get its names: "
                      + ", ".join(f"Container {n} '{present.container_name(raw)}'"
                                  for n, raw in plan.fill) + ".\n\n") if plan.fill else ""
            named = "\n".join(f"Container {n}: '{present.container_name(old)}' becomes "
                              f"'{present.container_name(new)}'"
                              # the same words, another colour: said so
                              + (" in another colour" if present.container_name(old)
                                 == present.container_name(new) and present.container_colour(
                                     old, self._data()) != present.container_colour(
                                     new, self._data()) else "")
                              for n, old, new in plan.change)
            answer = messagebox.askyesnocancel(
                title, f"Copy the container names of '{name}'.\n\n{filled}These containers have "
                       f"a name of their own:\n{named}{left_out}\n\nGive them its names too?",
                parent=self, yes="Give them its names", no="Keep their names", cancel="Cancel")
            if answer is None:
                return
            overwrite = answer
            if not overwrite and not plan.fill:
                self.app.set_status("Nothing changed: every container named in that save has "
                                    "a name of its own here.")
                return
        elif left_out:
            messagebox.showinfo(title, left_out.strip(), parent=self)
        if there == place:              # this save's other game: read as held when it is made
            self._edit(lambda root: ie.copy_chest_names(root, game, root, context,
                                                        overwrite=overwrite, name=name), place)
        else:
            self._edit(lambda root: ie.copy_chest_names(source, game, root, context,
                                                        overwrite=overwrite, name=name),
                       place, reads=(there,))

    def rename_chest(self, c) -> None:
        """Rename container...: the name asked for, as it shows now (empty: its number back)."""
        live_save = self.places.get(self.save.get())
        if live_save is None:
            return
        place = live_save.place             # the save it began on, whatever a re-read shows then
        shown = self._chest_name(c, live_save) or ""
        name = actions.ask_name(self.app, "New name (empty: its number again):", shown,
                                title="Rename container")
        if name is not None:
            self._edit(lambda root: ie.rename_chest(root, c, name), place)

    def draw(self) -> None:
        c, p, cv = self.container, self.app.p, self.canvas
        self._tools(c)
        self._owner_button()
        self._show_asset()
        cv.delete("all")
        if c is None:
            self.other_blocks = []
            self.shape_note.configure(text="")
            self.title.configure(text="", image="")
            return
        place = getattr(self.places.get(self.save.get()), "place", None)
        # a storage container's colour by its name, as in the list
        self.title.configure(text=present.inventory_title(c.owner, c.field, self._owner_of(c),
                                                          chest_name=self._chest_name(c))
                             + (" (expedition)" if c.context == "expedition" else "")
                             + title_note(self._vehicles.get(place, {}), c),
                             image=swatch(self.app, self._chest_colour(c), TITLE_SWATCH, 6),
                             compound="left")
        self._keep_picked()
        width, height = self._shape(c)
        # every filled slot says "amount/most"; every cell is one square,
        # the same in every inventory and window, that holds the widest
        self.cell = cell = max(px(cv, 72), self.app.f["bold"].measure(FIT) + px(cv, 10))
        step = cell + GAP
        # its owner's other inventories above and below it, one page; their icons not
        # read yet come after the grid with this one's
        others = self._draw_page(cv, c, width, height, step, cell)
        valid = set(c.valid)
        special = {(s.x, s.y): s.kind for s in c.special}
        by_xy = {(s.x, s.y): s for s in c.slots}
        used = sum(1 for s in c.slots if s.item)
        cls = f", class {c.inventory_class}" if c.inventory_class else ""
        data = self.snap.data if self.snap else None
        # more upgrade modules of one group than the game keeps (the game's data)
        over = "".join(f"; {n} {group} modules: the game keeps {ie.MAX_SAME_GROUP}"
                       for group, n in ie.over_group_limit(
                           (c, *ie.owner_pair(c, self.inventories)), data))
        # a Broken entry Savecraft wrote before 0.0.1: the game drops what it holds (the game's data)
        dropped = len(ie.dropped_on_load(c))
        if dropped:
            over += (f"; {dropped} slot{'s' if dropped != 1 else ''} marked broken: the game "
                     "drops what it holds on load (Repair the slot)")
        self.shape_note.configure(
            text=f"{width} x {height}, {len(valid)} slots open, {used} used{cls}{over}")
        small = self.app.f["slot"]
        line = small.metrics("linespace")
        marks = dots.Marks(self.app.held)
        shown = self.places.get(self.save.get())
        place, where = getattr(shown, "place", None), tuple(c.where)
        size = max(6, cell // 7)
        icon_size = round((cell - 2 * EDGE) * ICON_SHARE)
        coming = []                     # icons not read yet: (x, y) -> after the grid is drawn
        # the icon fills the slot (I wanna see what it looks like), inside
        # its edge; the item's name over it on top, in two lines, its numbers at the foot
        lines = 2 if cell >= px(cv, 60) else 1
        never = self._never(c)
        for y in range(height):
            for x in range(width):
                x0, y0 = x * step, y * step
                slot = by_xy.get((x, y))
                if (x, y) in never:                         # no slot can open there: nothing
                    continue
                if (x, y) not in valid and slot is None:    # not open yet: hatched
                    _hatch(cv, x0, y0, cell, p, f"closed{x}_{y}")
                    continue
                fill, width_px, outline = _cell_look(p, special.get((x, y)), slot)
                cv.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill=fill, outline=outline,
                                    width=width_px, tags=("cell", f"cell{x}_{y}"))
                which = marks.cell(place, where, x, y) if place is not None else None
                if which is not None:           # a change not applied yet: red the newest
                    # ringed on a red slot, where a red dot alone does not show
                    ring = p["slot_outline"] if fill == p["slot_damaged"] else ""
                    cv.create_oval(x0 + 3, y0 + 3, x0 + 3 + size, y0 + 3 + size, outline=ring,
                                   width=2 if ring else 1, fill=dots.COLOURS[which],
                                   tags=("dot", f"dot{x}_{y}"))
                if slot is None or not slot.item:
                    continue
                item = self.shown_item(slot, c) if data is not None else None
                icon = item.icon if item is not None else None
                name = item.name if item is not None else present.item_label(slot.item)
                img, queued = None, False
                if not self.app.icon_ready(icon, icon_size, grow=True):
                    coming.append((x, y, icon, 0, ""))  # read after the grid is on the screen
                    queued = True
                else:
                    img = self.app.icon(icon, icon_size, grow=True)
                    if img is not None:
                        cv.create_image(x0 + cell // 2, y0 + cell // 2, image=img,
                                        tags=("icon", f"icon{x}_{y}"))
                most = lines if img is not None or queued else max(1, (cell - 6) // line)
                for n, text in enumerate(cell_lines(name, cell - 6, small.measure, most)):
                    _outlined(cv, x0 + cell // 2, y0 + 2 + n * line, text, "n", small,
                              ("name", f"name{x}_{y}"), p)   # 1 px: 2 was tried, it was kept at 1
                letter = getattr(item, "cls", None)
                if letter:                      # its class: a shield at the foot on the left
                    _badge(cv, x0 + 3, y0 + cell - 4, letter, self.app.f["bold"],
                           ("class", f"class{x}_{y}"))
                text = amount_shown(slot, item)
                if text:                        # white with a dark outline all round: it reads
                    _outlined(cv, x0 + cell - 4, y0 + cell - 6, text, "se",   # on any icon
                              self.app.f["bold"], ("amount", f"amount{x}_{y}"), p)
        # a destination's lining is drawn instead of its box; one
        # the outlines leave out keeps its box
        outlines = self._paste_cells(c)
        self._drawn_outlines = (c, self._picked, getattr(self, "_shift", False), outlines)
        lined = {(x, y) for x, y, _why in outlines or ()}
        for px_, py_ in sorted(self.picked_cells()):   # the slots picked
            if (px_, py_) in lined:                         # (Ctrl+click: more, need 26)
                continue
            px0, py0 = px_ * step, py_ * step
            cv.create_rectangle(px0 + 1, py0 + 1, px0 + cell - 1, py0 + cell - 1,
                                outline=p["accent"], width=3, tags=("picked",))
        self._draw_source(c, step, cell)
        self._draw_paste(c, width, height, step, cell, outlines)
        cv.tag_raise("dot")                     # over the item's name
        self._icons_after(coming + others, icon_size, step, cell)
        check = getattr(self.app, "clip_check_soon", None)
        if check is not None:
            check()                             # the clipboard line's colour

    # --- the grid's icons, after the grid (Do 1 and 2) -------------------

    def _icons_after(self, coming: list, size: int, step: int, cell: int) -> None:
        """Read the icons not read yet a few at a time after the grid is on the screen, the
        cells in view first; a new draw drops what is still to come for this one. ``coming``:
        (x, y, icon, top, block) each, ``top`` where its inventory is drawn on the canvas and
        ``block`` its cells' tags' start ("" for the one chosen; the others of its page)."""
        self._icon_gen = getattr(self, "_icon_gen", 0) + 1
        job, self._icon_job = getattr(self, "_icon_job", None), None
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass
        cv = self.canvas
        view = (cv.canvasx(0), cv.canvasy(0), cv.canvasx(cv.winfo_width()),
                cv.canvasy(cv.winfo_height()))
        first = {at: n for n, at in enumerate(icon_order([(x, y, top) for x, y, _i, top, _b
                                                          in coming],
                                                         view=view, step=step, cell=cell))}
        self._icon_queue = sorted(coming, key=lambda c: first[(c[0], c[1], c[3])])
        self._icon_size, self._icon_grid = size, (step, cell)
        if self._icon_queue:
            # on the main window, whose Tk command outlives this page's
            self._icon_job = self.app.after(1, self._next_icons, self._icon_gen,
                                            list(self._icon_queue), size)

    def _next_icons(self, gen: int, left: list, size: int) -> None:
        self._icon_job = None
        if gen != getattr(self, "_icon_gen", None) or not self.canvas.winfo_exists():
            return                                  # drawn again since, or gone
        cv, (step, cell) = self.canvas, self._icon_grid
        for x, y, path, top, block in left[:GRID_ICON_BATCH]:
            square = cv.find_withtag(f"{block}cell{x}_{y}")
            if not square or cv.find_withtag(f"{block}icon{x}_{y}"):
                continue
            img = self.app.icon(path, size, grow=True)
            if img is not None:
                x0, y0 = x * step, top + y * step
                made = cv.create_image(x0 + cell // 2, y0 + cell // 2, image=img,
                                       tags=("other" if block else "icon", f"{block}icon{x}_{y}"))
                cv.tag_raise(made, square[0])       # over its square, under its name
        if left[GRID_ICON_BATCH:]:
            self._icon_job = self.app.after(1, self._next_icons, gen, left[GRID_ICON_BATCH:],
                                            size)

    def _asset_copy(self):
        """The asset whose inventory is shown (a ship, a multi-tool, an exocraft, the
        freighter); None for the exosuit's and a container's."""
        c, place = self.container, self._place()
        kinds = OWNER_KINDS.get(getattr(c, "owner", None))
        if c is None or place is None or self.snap is None or kinds is None:
            return None
        return next((copy for copy in self.snap.index.copies
                     if copy.place == place and copy.asset.context == c.context
                     and copy.asset.kind in kinds and copy.asset.index == c.index), None)

    def _show_asset(self) -> None:
        """The asset card over the slot's, made again only when the inventory, the read or
        whether the game runs changed; after the read reached every page (the Assets page's
        card is used)."""
        c = self.container
        key = (id(self.snap), self._place(),
               (c.context, c.owner, c.index, c.field) if c is not None else None,
               self.app.read_only, self.app.p.get("card"))     # the look too
        if key == self._asset_key:
            return
        self._asset_key = key
        self.after_idle(self._fill_asset)

    @waits                               # the asset's card and its picture
    def _fill_asset(self) -> None:
        # a fill asked for while one builds the card (its update_idletasks runs what was
        # queued) waits for it: built inside it, it destroyed the rows the first still measured
        if getattr(self, "_filling_asset", False):
            self._fill_asset_again = True
            return
        self._filling_asset, self._fill_asset_again = True, False
        try:
            self._fill_asset_now()
        finally:
            self._filling_asset = False
        if self._fill_asset_again:
            self._fill_asset_again = False
            self.after_idle(self._fill_asset)

    def _fill_asset_now(self) -> None:
        c = self.container
        copy = self._asset_copy()
        if c is None:
            none = "Select an inventory."
        elif c.owner in OWNER_KINDS:            # one never built
            none = ("No asset card: the save does not list this "
                    f"{OWNER_WORDS[c.owner]} among its assets (never built, "
                    "or not owned).")
        else:
            none = ("No asset card: this inventory belongs to no ship, multi-tool, exocraft or "
                    "freighter.")
        assets = self.app.page("assets")
        # instead of its buttons, the way to them (one button 'jump to
        # asset page')
        jump = None if copy is None else (lambda: self._jump(copy))
        assets.card(copy, self.asset_body, none=none, jump=jump, here="inventories")
        # its edges too, around the scrolled words: the card's padding, below a short card
        for w in (self.asset_card, self.asset_view, self.asset_view.canvas):
            if copy is None:
                unbind_context(w)
            else:
                bind_context(w, lambda e: assets._card_menu(e, copy, "inventories", jump))

    def _jump(self, copy) -> None:
        self.app.show("assets").show_copy(copy)

    def _owner_copy(self):
        """The ship, exocraft or multi-tool this inventory belongs to, when it is not the one
        in use."""
        c, place = self.container, self._place()
        if c is None or place is None or self.snap is None \
                or c.owner not in ("ship", "exocraft", "multitool"):
            return None
        kinds = {"ship": ("ship", "corvette"), "exocraft": ("exocraft",),
                 "multitool": ("multitool",)}[c.owner]
        return next((copy for copy in self.snap.index.copies
                     if copy.place == place and copy.asset.context == c.context
                     and copy.asset.kind in kinds and copy.asset.index == c.index
                     and copy.asset.current is False), None)

    def _in_use_copy(self):
        """The ship or multi-tool this inventory belongs to, when it is the one in use."""
        c, place = self.container, self._place()
        if c is None or place is None or self.snap is None or c.owner not in ("ship", "multitool"):
            return None
        kinds = ("ship", "corvette") if c.owner == "ship" else ("multitool",)
        return next((copy for copy in self.snap.index.copies
                     if copy.place == place and copy.asset.context == c.context
                     and copy.asset.kind in kinds and copy.asset.index == c.index
                     and copy.asset.current is True), None)

    def _owner_button(self) -> None:
        """Make it my current ...: offered for a ship's, a multi-tool's or an exocraft's
        inventory; for the one in use greyed, never hidden."""
        c, place = self.container, self._place()
        self._owner_why = ""
        if c is not None and c.owner == "exocraft" and c.index is not None and place is not None:
            # every exocraft not in use, built or not; one the save cannot summon is refused
            # on the click, with why (A click explaining the refusal is needed)
            in_use = self._primary.get(place, {}).get(c.context) == c.index
            context, index = c.context, c.index
            self.owner_btn.configure(
                text="Make it my current exocraft",
                command=(lambda: None) if in_use else lambda: self._edit(
                    lambda root: edits.make_vehicle_current(root, context, index), place,
                    marks=(tuple(c.where[:-1]),)))     # its row dotted
            self._owner_shown(itemactions.IN_USE if in_use else "")
            return
        copy = self._owner_copy()
        using = self._in_use_copy() if copy is None else None
        if copy is None and using is None:
            self.owner_btn.pack_forget()
            return
        what = {"exocraft": "exocraft", "multitool": "multi-tool"}.get((copy or using).asset.kind,
                                                                      "ship")
        self.owner_btn.configure(text=f"Make it my current {what}", command=(
            (lambda: actions.make_current(self.app, copy)) if copy is not None else (lambda: None)))
        self._owner_shown(itemactions.IN_USE if copy is None else "")

    def _owner_shown(self, why: str) -> None:
        self._owner_why = why
        self.owner_btn.state(["disabled"] if self.app.read_only or why else ["!disabled"])
        itemactions.tip(self.owner_btn, why)
        self.owner_btn.pack(side="right")

    def _wheel(self, e) -> str:
        from .app import wheel_steps
        self.canvas.yview_scroll(wheel_steps(e.delta), "units")
        return "break"

    def _wheel_sideways(self, e) -> str:
        """A notch of the sideways wheel: right is a negative delta in Tk. A grid that fits
        across stays where it is."""
        from .app import fits_across, wheel_steps
        if not fits_across(self.canvas):
            self.canvas.xview_scroll(wheel_steps(e.delta), "units")
        return "break"

    def _cell_at(self, e) -> tuple[int, int]:
        step = self.cell + GAP
        return int(self.canvas.canvasx(e.x)) // step, int(self.canvas.canvasy(e.y)) // step

    def _inside(self, x: int, y: int) -> bool:
        """Whether (x, y) is a cell of the inventory shown, open or not (I
        shouldn't be able to select a cell outside of the inventory)."""
        if self.container is None:
            return False
        width, height = self._shape(self.container)
        return 0 <= x < width and 0 <= y < height and (x, y) not in self._never(self.container)

    def _never(self, c) -> set[tuple[int, int]]:
        """The cells of ``c``'s grid no slot can ever open: past the game's most slots for it,
        none open and none holding anything (a multi-tool of 21 slots
        showed 30 cells). Empty when its limits are not known (every cell kept)."""
        data = self.snap.data if self.snap else None
        model = self._model()
        if ie.limits(c, data, model) is None:
            return set()
        width, height = self._shape(c)
        keep = set(c.valid) | {(s.x, s.y) for s in c.slots} | set(ie.closed_slots(c, data, model))
        return {(x, y) for y in range(height) for x in range(width) if (x, y) not in keep}

    def _unpick(self) -> None:
        """No cell picked: a click past the grid."""
        self.sel = self._drag = self._picked = None
        self.picks = set()
        self.draw()
        self._show_slot()

    def _press(self, e) -> None:
        if self.container is None:
            return
        x, y = self._choose_at(e)       # another inventory of the page: chosen first
        if not self._inside(x, y):
            self._unpick()
            return
        # Ctrl+click picks one more (or, on one picked already, lets it go once the click is
        # not a drag: Ctrl+drag copies a stack); a click alone picks only that one (need 26),
        # and on one picked already lets none go: Ctrl+click does that
        ctrl = holds(self.canvas, e, "ctrl")
        held = self.picked_cells()
        stacks = [s for s in self.container.slots if s.item and (s.x, s.y) in held]
        # a press on one of several stacks picked drags them together
        group = (x, y) in held and len(stacks) > 1 and any((s.x, s.y) == (x, y) for s in stacks)
        before = held if ctrl or (x, y) in held else set()
        self._ctrl_toggle = (x, y) if ctrl and (x, y) in before else None
        self._drag_many = [(s, self._ref(s)) for s in stacks] if group else None
        self.picks = before | {(x, y)}
        self._picks_where = self._picks_key()
        self.sel = next((s for s in self.container.slots if (s.x, s.y) == (x, y)), None)
        self._drag = ((self.sel, self._ref(self.sel), self._place())
                      if self.sel is not None and self.sel.item else None)
        self._picked = (x, y)
        self._pressed_at = (self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        self.canvas.focus_set()         # the keys come here, not to the save's box (Del)
        self.draw()
        self._show_slot()

    def _motion(self, e) -> None:
        """The stack dragged follows the mouse, and the slot it would land in is boxed
        (Can we show the item being dragged?)."""
        cv = self.canvas
        cv.delete("ghost", "aim")
        if self._drag is None or self.container is None:
            return
        at = (cv.canvasx(e.x), cv.canvasy(e.y))
        x0, y0 = getattr(self, "_pressed_at", at)
        if abs(at[0] - x0) + abs(at[1] - y0) < 6:   # not a drag yet
            return
        x, y = self._cell_at(e)
        width, height = self._shape(self.container)
        cell, step, p = self.cell, self.cell + GAP, self.app.p
        dragged = self._drag[0]
        many = getattr(self, "_drag_many", None) or []
        # several dragged: a box where each would land
        aims = [(x + s.x - dragged.x, y + s.y - dragged.y) for s, _r in many] or [(x, y)]
        for ax, ay in aims:
            if 0 <= ax < width and 0 <= ay < height:
                cv.create_rectangle(ax * step + 1, ay * step + 1, ax * step + cell - 1,
                                    ay * step + cell - 1, outline=p["accent"], width=3,
                                    dash=(6, 3), tags=("aim",))
        data = self._data()
        item = self.shown_item(dragged) if data is not None else None
        img = self.app.icon(item.icon if item is not None else None, round(cell * 0.6), grow=True)
        if img is not None:
            cv.create_image(at[0], at[1], image=img, tags=("ghost",))
        else:
            name = item.name if item is not None else present.item_label(dragged.item)
            cv.create_text(at[0], at[1], text=name, font=self.app.f["bold"], fill=p["fg"],
                           tags=("ghost",))
        if holds(self.canvas, e, "ctrl"):       # a copy, not a move: a plus beside it
            cv.create_text(at[0] + cell * 0.35, at[1] - cell * 0.35, text="+",
                           font=self.app.f["title"], fill=p["accent"], tags=("ghost",))

    def _release(self, e) -> None:
        """A stack dropped on another slot of the inventory moves there (or trades places);
        with Ctrl held, a copy of it lands there, where the item may appear
        twice (inventory_edits._twice_refused)."""
        self.canvas.delete("ghost", "aim")
        picked, self._drag = self._drag, None
        toggle, self._ctrl_toggle = self._ctrl_toggle, None
        many, self._drag_many = getattr(self, "_drag_many", None), None
        if toggle is not None and self.container is not None:
            at = (self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
            x0, y0 = getattr(self, "_pressed_at", at)
            if abs(at[0] - x0) + abs(at[1] - y0) < 6:   # a Ctrl+click on one picked: it goes
                self.picks.discard(toggle)
                rest = sorted(self.picks, key=lambda c: (c[1], c[0]))
                self._picked = rest[-1] if rest else None
                self.sel = next((s for s in self.container.slots
                                 if (s.x, s.y) == self._picked), None)
                self.draw()
                self._show_slot()
                return
        if picked is None or self.container is None:
            return
        dragged, ref, place = picked            # as it was when it was picked up
        x, y = self._cell_at(e)
        at = (self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))  # on the grid, scrolled or not
        x0, y0 = getattr(self, "_pressed_at", at)
        if not self._inside(x, y):              # dropped past the grid: nothing moves, but
            if abs(at[0] - x0) + abs(at[1] - y0) >= 6:      # onto the owner's other one
                self._drop_across(e, dragged, ref, place, many)
            return
        if abs(at[0] - x0) + abs(at[1] - y0) < 6:   # a click that slipped is no drag
            return
        if (x, y) != (dragged.x, dragged.y) and ie.retired(self.container):
            self.app.set_status(f"Nothing moved: {ie.RETIRED}. Move its stacks to another "
                                "inventory, or remove them.")
            return
        if (x, y) != (dragged.x, dragged.y) and many and len(many) > 1:
            if holds(self.canvas, e, "ctrl"):   # no copies of several by a drag
                self.app.set_status("Ctrl+drag copies one stack; to copy several, use Copy "
                                    "and Paste.")
                return
            dx, dy = x - dragged.x, y - dragged.y
            refs = [r for _s, r in many]
            dropped = time.perf_counter()
            if self._edit(lambda root: ie.move_many(root, refs, dx, dy, self._data()),
                          place) is not None:
                self.picks = {(s.x + dx, s.y + dy) for s, _r in many}
                self._keep_picks = set(self.picks)      # kept over the read that follows
                self._picked = (x, y)           # the card follows the stack dragged
                self._dropped = dropped
            return
        if (x, y) != (dragged.x, dragged.y):
            dropped = time.perf_counter()
            make = ie.duplicate if holds(self.canvas, e, "ctrl") else ie.move
            if self._edit(lambda root: make(root, ref, x, y, self._data()), place) is not None:
                self._picked = (x, y)           # the card follows the stack moved
                self.picks = {(x, y)}
                self._dropped = dropped         # the grid that shows it logs how long it took

    def _drop_across(self, e, dragged, ref, place, many) -> None:
        """A technology or an archived package dropped on a slot of the owner's other
        inventory on this page: installed from its package, or packed, as Paste does it, but
        moved (itemclip.move_across; several picked, together: move_many_across). Any other
        stack stays: it goes there by Move to."""
        hit = self._other_at(e)
        if hit is None or not (dragged.kind == "Technology"
                               or ie.tech_of(dragged.item, dragged.kind, self._data())):
            return
        if holds(self.canvas, e, "ctrl"):
            self.app.set_status("A drag to the other inventory moves; to copy there, use Copy "
                                "and Paste.")
            return
        inv, top = hit
        step = self.cell + GAP
        x = int(self.canvas.canvasx(e.x) // step)
        y = int((self.canvas.canvasy(e.y) - top) // step)
        where = tuple(inv.where)
        dropped = time.perf_counter()
        refs = [r for _s, r in many] if many and len(many) > 1 else []
        stay: list[str] = []            # what the game does not pack: it stays

        def make(root):
            if refs:
                stay[:] = itemclip.staying(root, refs, where, self._data())
                return itemclip.move_many_across(root, refs, where, ref, x, y, self._data())
            return itemclip.move_across(root, ref, where, x, y, self._data())
        if self._edit(make, place) is not None:
            self._dropped = dropped
            if stay:
                self.app.set_status(itemclip.left_words(stay))

    # --- changes ------------------------------------------------------------------------

    def _data(self):
        return self.snap.data if self.snap is not None else None

    def shown_item(self, slot, inv=None):
        """The item a slot holds as the game draws it: an egg's item with its egg's icon
        (the Quad's egg is a robot egg in the game); None without game data."""
        data = self._data()
        if data is None or slot is None or not slot.item:
            return None
        if not ie._egg(slot):
            return data.item(slot.item, slot.kind)
        context = getattr(inv if inv is not None else self.container, "context", "base")
        return data.egg_item(slot.item, self._egg_creature(int(slot.item[3:]), context))

    def _egg_creature(self, n: int, context: str) -> str | None:
        """The creature of egg ``n`` (its item ``EGG<n>``) of the save shown, as read; None for
        an empty record."""
        copy = self._egg_copy(n, context)
        return copy.asset.model if copy is not None else None

    def _egg_copy(self, n: int, context: str):
        """Egg ``n``'s record (its item ``EGG<n>``) in the save shown, as an Assets copy; None
        for an empty one."""
        place = self._place()
        if self.snap is None or place is None:
            return None
        return self._copies()[1].get((place, context, "egg", n - 1))

    def _place(self):
        live_save = self.places.get(self.save.get())
        return live_save.place if live_save is not None else None

    def _model(self) -> str | None:
        """The model of the ship or multi-tool whose inventory is shown (its limits follow
        its type), from the read the window shows."""
        return self._model_of(self.container, self._place())

    def _model_of(self, inv, place) -> str | None:
        """The model of the ship or multi-tool ``inv`` belongs to, in the save at ``place``."""
        snap = self.snap
        if inv is None or snap is None or inv.owner not in ("ship", "multitool"):
            return None
        kinds = ("ship", "corvette") if inv.owner == "ship" else ("multitool",)
        first = self._copies()[0]
        found = [first[k] for k in ((place, inv.context, kind, inv.index) for kind in kinds)
                 if k in first]
        return min(found)[1].asset.model if found else None

    def _copies(self) -> tuple[dict, dict]:
        """The read's copies by (place, part, kind, index), built once per read instead of
        searched through for every inventory and egg slot drawn (GGF 2026-12-24): the first
        copy of each, as (its place in the list, the copy), and the save-that-loads' first."""
        snap = self.snap
        held = getattr(self, "_copies_of", None)
        if held is not None and held[0] is snap:
            return held[1], held[2]
        first, live = {}, {}
        for n, c in enumerate(snap.index.copies if snap is not None else ()):
            key = (c.place, c.asset.context, c.asset.kind, c.asset.index)
            first.setdefault(key, (n, c))
            if c.load != "other":
                live.setdefault(key, c)
        self._copies_of = (snap, first, live)
        return first, live

    def _ref(self, slot) -> ie.SlotRef:
        return ie.SlotRef(tuple(self.container.where), slot.number, slot.item, slot.x, slot.y)

    def _edit(self, build, place=None, marks=(), reads: tuple = ()) -> None:
        """Make ``build`` in the save at ``place``: the one shown when the action began (a
        re-read while its dialog was open can show another; the edit never goes there).
        ``marks``: what else it is about, for the dots (actions.run_edit)."""
        place = self._place() if place is None else place
        if place is None:
            return
        if self.app.stale:              # the view is older than the save just changed: wait
            self.app.set_status("Reading the saves again; try once more in a moment.")
            return
        if self.app.read_only:
            self.app.set_status("Close No Man's Sky to change anything.")
            return
        return actions.run_edit(self.app, place, build, marks=marks, reads=reads)

    def _whole(self, make) -> None:
        if self.container is not None:
            where = tuple(self.container.where)
            self._edit(lambda root: make(root, where))

    def _context(self, e) -> None:
        if self.container is None:
            return
        x, y = self._choose_at(e)       # another inventory of the page: chosen first
        if not self._inside(x, y):              # past the grid: no cell, no menu
            self._unpick()
            return
        slot = next((s for s in self.container.slots if (s.x, s.y) == (x, y)), None)
        # the cell right-clicked is the one selected, boxed in blue; with
        # several picked, a right-click on one of them keeps them all (need 26)
        if (x, y) not in self.picked_cells():
            self.picks, self._picks_where = {(x, y)}, self._picks_key()
        self.sel, self._picked = slot, (x, y)
        self.draw()
        self._show_slot()
        menu = tk.Menu(self, tearoff=False)
        data = self._data()
        place = self._place()
        # a cargo inventory, which the game no longer uses: only taking things out
        old = ie.retired(self.container)
        closed = set() if old else ie.closed_slots(self.container, data, self._model())
        # several picked: each action acts on every slot picked it applies to, in one change
        # ("it should work on all selected slots"); one that moves or
        # makes a stack works on one at a time, and says so
        picks = sorted(self.picked_cells(), key=lambda c: (c[1], c[0]))
        stacks = [s for s in self.container.slots if s.item and (s.x, s.y) in set(picks)]
        alone = ONE_AT_A_TIME if len(picks) > 1 else ""
        act = itemactions.Action
        if slot is None or not slot.item:
            if old:
                pass                            # nothing goes in
            elif (x, y) in set(self.container.valid):
                # one Add item, of what this inventory takes
                itemactions.add(menu, act("Add item here...", lambda: self._add((x, y), place),
                                          alone))
            elif (x, y) in closed:
                where = tuple(self.container.where)
                shut = [c for c in picks if c in closed]
                menu.add_command(label=several("Open this slot", len(shut)),
                                 command=lambda: self._edit(
                                     lambda r: ie.open_slots(r, where, shut, data), place))
                if len(closed) > 1:
                    menu.add_command(label="Open all slots", command=lambda: self._edit(
                        lambda r: ie.open_slots(r, where, None, data, first=(x, y)), place))
        elif ie.placeholder(slot):
            pass                                # a damaged slot: Repair the slot, below
        else:
            ref = self._ref(slot)
            tech = slot.kind == "Technology"
            if not old:
                # greyed with nothing to fill or recharge: its numbers say why
                full = [self._ref(s) for s in stacks
                        if (s.kind == "Technology") == tech and ie.fillable(s)]
                menu.add_command(label=several("Recharge" if tech else "Fill to the limit",
                                               len(full)),
                                 command=lambda: self._edit(lambda r: ie.fill_many(r, full, data),
                                                            place),
                                 state="normal" if full else "disabled")
            if not tech and not old:
                itemactions.add(menu, act("Set amount...", lambda: self._amount(slot, place),
                                          alone))
                why = alone or ie.split_refused(slot, self.container)
                itemactions.add(menu, itemactions.Action(
                    SPLIT, lambda: self._split(slot, place), why, True), self.app.read_only)
            # what is damaged or repaired, said: the technology, or the slot below
            # ('Damage the Tech' and 'Damage the Slot'. Let's be more specific.)
            if old:
                pass
            elif ie.needs_repair(slot):
                mend = [self._ref(s) for s in stacks if ie.needs_repair(s)]
                menu.add_command(label=several("Repair the technology" if tech else
                                               "Repair the item", len(mend)),
                                 command=lambda: self._edit(
                                     lambda r: ie.repair_many(r, mend, data), place))
            elif tech:                          # broken on purpose
                hit = [self._ref(s) for s in stacks
                       if s.kind == "Technology" and not ie.broken(s)]
                menu.add_command(label=several("Damage the technology", len(hit)),
                                 command=lambda: self._edit(
                                     lambda r: ie.damage_many(r, hit, data), place))
            if not tech:
                # what cannot be done is greyed with why, never left out
                # (Duplicate was left out while Move/Copy were greyed)
                free = ie.free_slots(self.container)
                if not old:
                    itemactions.add(menu, act("Duplicate", lambda: self._edit(
                        lambda r: ie.duplicate(r, ref, *free[0], data), place),
                        alone or ("" if free else "no free slot in this inventory")))
                # greyed when no other inventory of this save has room
                room = alone or ("" if any(map(_takes, self._targets()))
                                 else "no other inventory has a free slot")
                itemactions.add(menu, act("Move to another inventory...",
                                          lambda: self._move_to(slot, place), room))
                itemactions.add(menu, act("Copy to another inventory...",
                                          lambda: self._move_to(slot, place, copy=True), room))
                others = self._other_saves()
                steam = place is not None and writer.changed_place(place)
                away = alone or ("" if others else (itemactions.NO_OTHER_SAME if steam
                                                    else itemactions.NOT_CHANGED))
                itemactions.add(menu, act("Move to another save...",
                                          lambda: self._move_to_save(slot, place), away))
                itemactions.add(menu, act("Copy to another save...",
                                          lambda: self._move_to_save(slot, place, copy=True),
                                          away))
                # a stack kept in the vault's storage, each picked its own entry
                # ("park STACKS from Inventories again"); an egg's
                # item goes with its egg
                parked = [s for s in stacks if not ie._egg(s) and s.kind != "Technology"
                          and not ie.placeholder(s)] or [slot]
                why = (itemactions.NOT_CHANGED if not steam else EGG_PARKED if ie._egg(slot)
                       else "")
                itemactions.add(menu, act(several(PARK, len(parked)),
                                          lambda: self._park(parked, place), why, True))
            menu.add_separator()
            if len(stacks) > 1:                 # every stack picked, as Del
                menu.add_command(label=several("Remove", len(stacks)),
                                 command=lambda: self._remove_many(stacks, place))
            else:
                menu.add_command(label="Remove", command=lambda: self._remove(slot, place))
        where = tuple(self.container.where)
        open_ = set() if old else ie.chargeable_cells(self.container, data)
        if (x, y) in open_:
            if menu.index("end") is not None:
                menu.add_separator()
            boost = [c for c in picks if tuple(c) in open_]
            menu.add_command(label=several("Supercharge this slot", len(boost)),
                             command=lambda: self._supercharge(boost, place))
        lit = set() if old else ie.charged_cells(self.container, data)
        if (x, y) in lit:
            if menu.index("end") is not None:
                menu.add_separator()
            off = [tuple(c) for c in picks if tuple(c) in lit]
            menu.add_command(label=several("Unsupercharge this slot", len(off)),
                             command=lambda: self._edit(
                                 lambda r: ie.unsupercharge_slots(r, where, off, data), place))
        charged = not old and ie.supercharge_all_refused(self.container, data) != \
            ie.NOT_CHARGEABLE
        if charged:
            # the whole technology inventory's, greyed with why
            if menu.index("end") is not None and (x, y) not in open_:
                menu.add_separator()
            if ie.supercharge_all_offered(self.container):     # never for an exocraft
                itemactions.add(menu, act(SUPERCHARGE_ALL, lambda: self._supercharge_all(place),
                                          ie.supercharge_all_refused(self.container, data)))
            itemactions.add(menu, act(REVERT_SUPERCHARGED,
                                      lambda: self._revert_supercharged(place),
                                      ie.revert_supercharged_refused(
                                          self.container, data,
                                          self._seed_of(self.container, place))))
        if not old and (x, y) in set(self.container.valid):     # a broken slot, any slot
            if menu.index("end") is not None and (
                    charged or (x, y) not in open_):
                menu.add_separator()
            broke = ie.damaged_cells(self.container)
            if (x, y) in broke:
                mended = [c for c in picks if c in broke]
                menu.add_command(label=several("Repair the slot", len(mended)),
                                 command=lambda: self._edit(
                                     lambda r: ie.repair_slot(r, where, x, y) if len(mended) == 1
                                     else ie.repair_slots(r, where, mended), place))
            elif (self.container.owner, self.container.field) in ie.DAMAGE_FAMILIES:
                # as the game damages one: an empty slot of a ship or a multi-tool (the game's data);
                # not on the menu of an inventory the game never
                # damages (This line should simply not exist on this menu)
                why = ie.slot_damage_refused(self.container, x, y)
                hurt = [c for c in picks if not ie.slot_damage_refused(self.container, *c)]
                itemactions.add(menu, act(several("Damage the slot", len(hurt)), lambda: self._edit(
                    lambda r: ie.damage_slot(r, where, x, y, data) if len(hurt) == 1
                    else ie.damage_slots(r, where, hurt, data), place), why))
        broken = set() if old else ie.damaged_cells(self.container)
        if broken and broken != {(x, y)}:           # one: Repair the slot
            if menu.index("end") is not None and (x, y) not in set(self.container.valid):
                menu.add_separator()
            menu.add_command(label="Repair all slots", command=lambda: self._edit(
                lambda r: ie.repair_slots(r, where), place))
        if closed and (x, y) not in closed:
            # any cell, while a slot could still open (need 32: "if there are
            # any slots that *could* be opened, not if you're right-clicking on a closed slot");
            # a closed cell offers it by its Open this slot, above
            if menu.index("end") is not None and (x, y) not in set(self.container.valid) \
                    and menu.type("end") != "separator":
                menu.add_separator()
            menu.add_command(label="Open all slots", command=lambda: self._edit(
                lambda r: ie.open_slots(r, where, None, data), place))
        self._copy_paste_entries(menu, slot, (x, y))
        while menu.index("end") is not None and menu.type("end") == "separator":
            menu.delete("end")                      # a line with nothing after it
        if menu.index("end") is None:
            return                                  # nothing to offer for this cell
        if self.app.read_only:
            for i in range(menu.index("end") + 1):
                if menu.type(i) == "command" and not str(menu.entrycget(i, "label")).startswith(
                        COPY_STACKS):           # it only reads
                    menu.entryconfigure(i, state="disabled")
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _amount(self, slot, place=None) -> None:
        from . import messagebox
        if self._not_now():
            return
        place = self._place() if place is None else place
        ref = self._ref(slot)                   # before the dialog (a re-read may come)
        most = slot.max_amount if isinstance(slot.max_amount, int) else None
        amount = messagebox.askinteger("Set amount",
                                       f"Amount (1 to {most:,}):" if most else "Amount:",
                                       initialvalue=slot.amount, minvalue=1, maxvalue=most,
                                       parent=self)
        if amount is not None:
            self._edit(lambda r: ie.set_amount(r, ref, amount, self._data()), place)

    def _park(self, stacks, place=None) -> None:
        """Park in storage: each stack of ``stacks``, its own entry of the
        vault's storage, with where it came from; one question for all."""
        if place is None or self.container is None:
            return
        data = self._data()
        live = self.places.get(self.save.get())
        inventory = self._inventory_name(live, self.container)
        refs, shown, details = [], [], []
        for s in stacks:
            item = data.item(s.item, s.kind) if data is not None else None
            name = item.name if item is not None else present.item_label(s.item)
            counted = isinstance(s.amount, int) and not isinstance(s.amount, bool)
            words = f"{s.amount:,} {name}" if counted else name
            refs.append(self._ref(s))
            shown.append(words)
            details.append(actions.stack_details(self.app, place, self.container.context,
                                                 s.kind, words, inventory))
        actions.park_stacks(self.app, place, refs, shown, details)

    def _remove(self, slot, place=None) -> None:
        from . import messagebox
        if self._not_now():
            return
        place = self._place() if place is None else place
        ref = self._ref(slot)                   # before the dialog (a re-read may come)
        data = self._data()
        found = data.item(slot.item, slot.kind) if data is not None else None
        name = found.name if found is not None else present.item_label(slot.item)
        held = _EGG_ITEM.fullmatch(slot.item or "")
        if held is not None and self.container is not None \
                and self._egg_copy(int(held.group(1)), self.container.context) is not None:
            # an egg's item: its own question, naming the egg, comes with the edit
            # (one question, not two); an item of an egg another item
            # still names takes no egg, so it is asked as any Remove
            plain = f"Remove {name} from this inventory?"
            self._edit(lambda r: _asked(ie.delete(r, ref, data), plain), place)
            return
        if messagebox.askyesno("Remove", f"Remove {name} from this inventory?", parent=self,
                               yes="Remove it", no="Keep it"):
            self._edit(lambda r: ie.delete(r, ref, data), place)

    def _supercharge(self, at, place=None) -> None:
        """Supercharge the slot ``at`` ((x, y)), or the slots of a list of them (several
        picked); past the game's own count or corner it asks, once a session:
        after a Yes it does not ask again."""
        if self.container is None:
            return
        where, data = tuple(self.container.where), self._data()
        quiet = getattr(self.app, "supercharge_agreed", False)
        cells = [tuple(at)] if at and isinstance(at[0], int) else [tuple(c) for c in at]

        def build(root):
            edit = ie.supercharge(root, where, *cells[0], data) if len(cells) == 1 \
                else ie.supercharge_slots(root, where, cells, data)
            return edits.Edit(edit.what, edit.changes, "") if quiet else edit
        asked = []

        def watched(root):
            edit = build(root)
            asked.append(bool(edit.ask))
            return edit
        held = self._edit(watched, place)
        if held is not None and any(asked):
            self.app.supercharge_agreed = True

    def _supercharge_all(self, place=None) -> None:
        """Every open slot of the technology inventory shown supercharged, in one change; past
        the game's own count it asks, once."""
        if self.container is not None:
            where, data = tuple(self.container.where), self._data()
            self._edit(lambda root: ie.supercharge_all(root, where, data), place)

    def _revert_supercharged(self, place=None) -> None:
        """The supercharged slots of the inventory shown put back to the game's own layout."""
        if self.container is not None:
            where, data = tuple(self.container.where), self._data()
            self._edit(lambda root: ie.revert_supercharged(root, where, data), place)

    def _typing(self, widget) -> bool:
        """Whether a key goes to a text box (its own Del), a dialog or another page."""
        top = getattr(widget, "winfo_toplevel", None)
        return getattr(self.app, "current", "") != "inventories" or top is None \
            or top() is not self.app or types_in(widget)

    # --- copy and paste of stacks (need 26 subset) -------------

    def key_move(self, dx: int, dy: int, how: str = "one") -> str:
        """An arrow key on the grid: the slot beside the one picked is picked (the first slot
        when none is); ``how`` "more" (Shift): picked as well, "keep" (Ctrl): those picked
        stay as they are. A cell no slot can have is stepped over."""
        c = self.container
        if c is None:
            return "break"
        width, height = self._shape(c)
        if self._picked is None:
            cells = [(x, y) for y in range(height) for x in range(width) if self._inside(x, y)]
            if not cells:
                return "break"
            x, y = cells[0]
        else:
            x, y = self._picked
            while True:
                x, y = x + dx, y + dy
                if not (0 <= x < width and 0 <= y < height):
                    return "break"          # the edge: it stays where it is
                if self._inside(x, y):
                    break
        if how == "keep":
            held = set(self.picks) if self._picks_where == self._picks_key() else set()
            self.picks, self._picks_where = held, self._picks_key()
        else:
            held = self.picked_cells() if how == "more" else set()
            self.picks, self._picks_where = held | {(x, y)}, self._picks_key()
        self.sel = next((s for s in c.slots if (s.x, s.y) == (x, y)), None)
        self._picked = (x, y)
        self.draw()
        self._show_slot()
        self._reveal([y])
        return "break"

    def key_toggle(self) -> str:
        """Ctrl+Space on the grid: the slot with the keyboard picked as well, or let go (as
        Ctrl+click)."""
        if self.container is None or self._picked is None:
            return "break"
        held = set(self.picks) if self._picks_where == self._picks_key() else set()
        cell = self._picked
        self.picks = held - {cell} if cell in held else held | {cell}
        self._picks_where = self._picks_key()
        self.draw()
        self._show_slot()
        return "break"

    def key_menu(self) -> str:
        """Shift+F10 or the Menu key on the grid: the menu of the slot picked, as a
        right-click on it shows it."""
        if self.container is None:
            return "break"
        if self._picked is None:
            self.key_move(0, 0)
        if self._picked is None:
            return "break"
        x, y = self._picked
        step = self.cell + GAP
        self._reveal([y])
        self.canvas.update_idletasks()
        cx = x * step + self.cell // 2 - int(self.canvas.canvasx(0))
        cy = y * step + self.cell // 2 - int(self.canvas.canvasy(0))
        return open_menu_at(self.canvas, cx, cy)

    def _picks_key(self) -> tuple | None:
        """What the picks belong to: the save and the inventory shown (by the
        inventory's path alone, they followed into another save)."""
        c = self.container
        return None if c is None else (self.shown, tuple(c.where))

    def picked_cells(self) -> set[tuple[int, int]]:
        """The cells picked in the inventory shown: the one clicked, and those Ctrl+click
        added."""
        c = self.container
        cells = set(self.picks) if c is not None and self._picks_where == self._picks_key() \
            else set()
        if self._picked is not None:
            cells.add(self._picked)
        return {cell for cell in cells if self._inside(*cell)}

    def _keep_picked(self) -> None:
        """Several stacks picked in the inventory shown are kept for when it is gone back to;
        with fewer picked, none are."""
        cells, key = self.picked_cells(), self._picks_key()
        held = {(s.x, s.y): s.item for s in self.container.slots
                if s.item and (s.x, s.y) in cells}
        if len(held) > 1:
            self._kept_picks[key] = held
        else:
            self._kept_picks.pop(key, None)

    def _kept_in(self, inv) -> list[tuple[int, int]]:
        """The cells kept picked in ``inv`` of the save shown, row by row: those that still hold
        what they held."""
        kept = self._kept_picks.get((self.shown, tuple(inv.where)), {})
        return sorted(((s.x, s.y) for s in inv.slots
                       if s.item and kept.get((s.x, s.y)) == s.item),
                      key=lambda c: (c[1], c[0])) if kept else []

    def _pick_again(self) -> None:
        """Pick what was left picked in the inventory shown."""
        cells = self._kept_in(self.container) if self.container is not None else []
        if not cells:
            return
        self.picks, self._picks_where = set(cells), self._picks_key()
        self._picked = cells[-1]
        self.sel = next((s for s in self.container.slots if (s.x, s.y) == self._picked), None)

    def _items_clip(self):
        board = getattr(self.app, "clipboard", None)
        clip = board.clip if board is not None else None
        return clip if clip is not None and clip.kind == itemclip.KIND else None

    def _paste_why(self, empty_only: bool) -> str:
        """Why a paste cannot be offered now ("" when it can)."""
        board = getattr(self.app, "clipboard", None)
        clip = board.clip if board is not None else None
        if clip is None:
            return itemactions.CLIP_EMPTY
        if clip.kind != itemclip.KIND:
            return f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}"
        if self.container is not None and ie.retired(self.container):
            return ie.RETIRED
        if self.container is not None and ie.tech_only(self.container) \
                and not self._clip_installs():
            return "a technology inventory holds technology only"
        if self.container is not None and self.container.owner == "grave":
            return "nothing is pasted into the grave"
        if not empty_only and self._picked is None:
            return "pick the cell to paste at"
        return ""

    def paste_check(self, clip) -> str | None:
        """Whether ``clip`` goes in at the cell picked (clipboard.light): None with no cell
        picked, "" when it does, else why not: as a paste refuses it (:meth:`_paste_why`), and
        where its stacks would go, as the outlines mark them (Shift held: Shift+V's). Several
        cells picked: from the one clicked last, where Ctrl+V pastes."""
        c = self.container
        if clip is None or c is None or self._picked is None:
            return None
        if clip.kind != itemclip.KIND:
            page = clipboard.PAGES.get(clip.kind, "another page")
            return (f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}: "
                    f"paste {'them' if clip.kind == clipboard.ASSETS else 'it'} on {page}")
        shift = bool(getattr(self, "_shift", False))
        why = self._paste_why(shift)
        if why:
            return why
        drawn = getattr(self, "_drawn_outlines", None)
        cells = drawn[3] if drawn is not None and drawn[0] is c and drawn[1:3] == (
            self._picked, shift) and drawn[3] is not None else self._preview(c)
        for x, y, why in cells:
            if why:
                return f"column {x + 1}, row {y + 1} {why}" if why.startswith(("is ", "holds ")) \
                    else why
        return ""

    def _copy_paste_entries(self, menu: tk.Menu, slot, at: tuple[int, int]) -> None:
        """The slot menu's Copy to clipboard (the stacks picked) and its pastes, greyed with
        why."""
        act = itemactions.Action
        if menu.index("end") is not None and menu.type("end") != "separator":
            menu.add_separator()
        if slot is not None and slot.item:
            picked = self.picked_cells()            # once
            n = sum(1 for s in self.container.slots if s.item and (s.x, s.y) in picked)
            itemactions.add(menu, act(COPY_STACKS, self.copy_picked,
                                      "a damaged slot is not copied" if ie.placeholder(slot)
                                      else "an egg's item goes only with its egg"
                                      if ie._egg(slot) else ""))
            if n > 1:
                menu.entryconfigure("end", label=f"{COPY_STACKS} ({n} stacks)")
        if ie.retired(self.container):
            return                              # nothing goes in: no paste offered
        itemactions.add(menu, act(PASTE_HERE, lambda: self.paste(False),
                                  self._paste_why(False) or ("" if slot is None or not slot.item
                                                             else "this slot holds a stack"),
                                  True), self.app.read_only)
        itemactions.add(menu, act(PASTE_EMPTY, lambda: self.paste(True), self._paste_why(True),
                                  True), self.app.read_only)

    def _paste_target(self, c) -> tuple[int, int] | None:
        """The cell a paste would start at, when the outlines show one: stacks on the clipboard
        and one cell picked (not in a technology inventory); else None."""
        if self._items_clip() is None or c is None or self._picked is None or ie.retired(c) \
                or len(self.picked_cells()) != 1 or (ie.tech_only(c) and not self._clip_installs()):
            return None
        return self._picked

    def _clip_installs(self) -> bool:
        """Whether the clipboard holds technology or an archived package: what a technology
        inventory takes (every paste there was refused)."""
        clip, data = self._items_clip(), self._data()
        return clip is not None and any(ie.tech_of(s.item, s.kind, data) is not None
                                        for s in clip.payload.stacks)

    def _draw_source(self, c, step: int, cell: int) -> None:
        """The stacks on the clipboard, lined in green where they were copied from, while they
        are on it and their inventory shows (show the dashed inner
        lining as long as they are in the clipboard - but in green)."""
        clip = self._items_clip()
        origin = clip.origin if clip is not None else None
        if not origin or origin[0] != "inventories" or c is None:
            return
        _k, place, context, owner, index, field, cells, *key = origin
        if place != self._place() or (c.context, c.owner, c.field) != (context, owner, field):
            return
        if self._origin_index(place, context, owner, index, key[0] if key else None)[0] \
                != c.index:
            return
        held = {(s.x, s.y) for s in c.slots if s.item}     # not an empty cell picked
        for x, y in cells:
            if (x, y) in held:
                _lining(self.canvas, x * step, y * step, cell, self.app.p["ok"],
                        ("clip_source", f"lining{x}_{y}"))

    def _paste_cells(self, c) -> list | None:
        """The cells the outlines show (itemclip.preview: Shift held, where Shift+V puts the
        stacks); None when none show."""
        if self._paste_target(c) is None:
            return None
        return self._preview(c)

    def _preview(self, c) -> list:
        """Where the stacks on the clipboard would go, pasted at the cell picked of ``c`` (Shift
        held: where Shift+V puts them), each with why it cannot (itemclip.preview)."""
        data = self._data()
        return itemclip.preview(c, self._picked, self._items_clip().payload, data,
                                most=self._most_in(c), option=self._option_of(c),
                                empty_only=getattr(self, "_shift", False),
                                pair=ie.owner_pair(c, self.inventories),
                                ship_class=ie.ship_class(data, self._model())
                                if c.owner == "ship" else None)

    def _draw_paste(self, c, width: int, height: int, step: int, cell: int,
                    cells: list | None = None) -> None:
        """With stacks on the clipboard and one cell picked, the cells a paste there would
        fill (Shift held: where Shift+V puts them): lined in blue where a stack can go, in red
        where not ("the set of target cells will be blue ... a red rectangle
        instead of blue"; 2026-11-29: a dashed lining just inside the selection box's place)."""
        self._drawn_clip = self._items_clip()       # what the outline was drawn for
        cells = cells if cells is not None else self._paste_cells(c)
        if cells is None:
            return
        p = self.app.p
        # one that would land past the grid is outlined in red where it would be, beside the
        # grid (it was left out, and the outline looked all blue)
        below = any(top > 0 for _inv, top in self.other_blocks)
        for x, y, why in cells:
            if x < 0 or y < 0:
                continue
            if below and y >= height:       # the next inventory of the page is drawn there
                continue
            _lining(self.canvas, x * step, y * step, cell, p["danger"] if why else p["accent"],
                    ("paste_bad" if why else "paste_ok", f"lining{x}_{y}"))

    def _option_of(self, inv) -> object:
        return self._stack_options.get(self.shown, {}).get(tuple(inv.where))

    def _seed_of(self, inv, place=None) -> int | None:
        """The seed the supercharged layout of ``inv`` is drawn from (ie.layout_seed)."""
        place = self.shown if place is None else place
        return self._layout_seeds.get(place, {}).get(tuple(inv.where))

    def _most_in(self, inv):
        """``most(item, kind)``: how many fit in a stack of ``inv``, as Add item reads it."""
        inventories, option, data = list(self.inventories), self._option_of(inv), self._data()
        return lambda item, kind: ie.most_seen(inventories, option, inv, item, kind, data)

    def copy_picked(self):
        """The stacks picked on the clipboard (need 26), from the save shown as held now."""
        from . import messagebox
        live_save = self.places.get(self.save.get())
        c = self.container
        if c is None or live_save is None or actions._shown_old(self.app):
            return None
        cells, where, data = self.picked_cells(), tuple(c.where), self._data()
        store = self.app.held                   # read here, never on the work's thread
        skipped: list = []                      # an egg's item, a damaged slot: left out
        try:
            root = actions.busy(self.app, "Reading the save...",
                                lambda: writer.root_now(store, live_save.place))
            stacks = itemclip.copy_stacks(root, where, cells, data, skipped)
        except edits.EditError as exc:
            messagebox.showinfo("Copy", str(exc), parent=self)
            return None
        except (OSError, ValueError, api.SaveDecodeError) as exc:
            messagebox.showinfo("Copy",
                                f"This save cannot be read now: {actions.why(exc)}",
                                parent=self)
            return None
        version = int(getattr(getattr(live_save.member, "info", None), "base_version", 0) or 0)
        owner = self._asset_copy()          # the ship, multi-tool... whose inventory
        owner_key = owner.asset.key if owner is not None else None
        title = present.inventory_title(c.owner, c.field, self._owner_of(c),
                                        chest_name=self._chest_name(c))
        source = f"{live_save.member.save_name or 'unnamed save'}, {title}"
        clip = clipboard.Clip(itemclip.KIND, stacks, itemclip.words(stacks, data), source,
                              base_version=version, place=live_save.place,
                              origin=("inventories", live_save.place, c.context, c.owner, c.index,
                                      c.field, tuple(sorted(cells - {
                                          (s.x, s.y) for s in c.slots if skipped
                                          and (ie._egg(s) or ie.placeholder(s))})), owner_key))
        self.app.clipboard.copy(clip)
        self.app.set_status(f"Copied {itemclip.words(stacks, data)} to the clipboard."
                            + (f" {itemclip.left_words(skipped)}" if skipped else ""))
        return clip

    def _origin_index(self, place, context, owner, index, owner_key):
        """(the owner's index now, why not found): the ship, multi-tool, exocraft or
        freighter the stacks were copied from, by its key, wherever it is now
        (by its index, Show me opened the one that took its place)."""
        kinds = OWNER_KINDS.get(owner)
        if owner_key is None or kinds is None or self.snap is None:
            return index, ""
        copy = next((c for c in self.snap.index.copies
                     if c.place == place and c.load != "other" and c.asset.context == context
                     and c.asset.kind in kinds and c.asset.key == owner_key), None)
        if copy is None:
            return None, (f"The {OWNER_WORDS.get(owner, owner)} the stacks were copied from is "
                          "not in that save now.")
        return copy.asset.index, ""

    def origin_why(self, place, context, owner, index, field, cells, owner_key=None) -> str:
        """Why Show me cannot go back to where stacks were copied ("" when it can), checked
        before anything changes."""
        if self.snap is None or not any(s.place == place for s in self.snap.live.saves):
            return "The save it was copied from is not on this machine now."
        return self._origin_index(place, context, owner, index, owner_key)[1]

    def show_origin(self, place, context, owner, index, field, cells, owner_key=None) -> None:
        """Show me (need 28): that inventory of that save, the stacks copied picked again."""
        index, why = self._origin_index(place, context, owner, index, owner_key)
        if why:
            self.app.set_status(why)
            return
        cells = [tuple(c) for c in cells]
        first = min(cells, key=lambda c: (c[1], c[0])) if cells else (None, None)
        self.app.open_inventory(place, context, owner, index, field, *first)
        c = self.container
        if c is None or (c.context, c.owner, c.index, c.field) != (context, owner, index, field):
            return
        self.picks, self._picks_where = set(cells), self._picks_key()
        self.draw()
        self._reveal([y for _x, y in cells])

    def paste(self, empty_only: bool = False) -> None:
        """The stacks on the clipboard into the inventory shown: from the cell picked in their
        arrangement, or (``empty_only``) into its empty slots in order; all or nothing."""
        from . import messagebox
        why = self._paste_why(empty_only)
        if why:
            self.app.set_status(f"Nothing pasted: {why}.")
            return
        clip, c, place = self._items_clip(), self.container, self._place()
        if c is None or place is None or self._not_now():
            return
        # stacks of another game version are fitted to this save's shape, after a question when
        # that changes them ("decide on the spot")
        info = getattr(getattr(self.places.get(self.save.get()), "member", None), "info", None)
        reason, fit, newer = clipboard.paste_fit(clip, self.app.settings.game_data_dir(),
                                                 getattr(info, "base_version", None))
        if reason:
            messagebox.showinfo("Paste", reason, parent=self)
            return
        where, at, data = tuple(c.where), self._picked, self._data()
        # the dots where the paste built from the save as held puts the stacks
        # (the grid shown may be older), read once the edit is made
        made: list = []
        left: list[str] = []            # what the game does not pack: left out

        def build(root):
            # the question says which version it is and, when it is known, the save's
            stacks, ask = itemclip.fitted(root, clip.payload, data, base=clip.base_version,
                                          newer=newer, where=where) if fit else (clip.payload, "")
            edit = itemclip.paste(root, where, at, stacks, data,
                                  same_save=clip.place == place, empty_only=empty_only)
            dst = ie.inventory(root, where)
            stacks, left[:] = itemclip.packable(
                dst, stacks, data, ie.owner_pair(dst, api.inventories_of(root)),
                ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None)
            made[:] = [(CELL, *where, x, y) for x, y in itemclip.spots(
                ie.inventory(root, where), at, stacks, empty_only)]
            if ask:
                edit = dataclasses.replace(edit, ask=f"{ask}\n\n{edit.ask}" if edit.ask else ask)
            return edit
        # pasted from another save as held: its changes taken back take this back too
        # (as Ship slots' paste does)
        reads = (clip.place,) if clip.place is not None and clip.place != place else ()
        if self._edit(build, place, marks=_Later(made), reads=reads) is not None and left:
            self.app.set_status(itemclip.left_words(left))

    def key_copy(self, event) -> str | None:
        """Ctrl+C: the stacks picked on the clipboard (a text box keeps its own)."""
        if self._typing(event.widget) or self.container is None:
            return None
        self.copy_picked()
        return "break"

    def key_paste(self, event) -> str | None:
        """Ctrl+V: paste at the cell picked; Ctrl+Shift+V: into the empty slots (need 26)."""
        if self._typing(event.widget) or self.container is None:
            return None
        self.paste(empty_only=bool(getattr(event, "state", 0) & SHIFT))
        return "break"

    def key_paste_empty(self, event) -> str | None:
        """Shift+V: into the empty slots, from the slot picked onward
        (Alt+V first)."""
        if self.app.current != "inventories" or self._typing(event.widget) \
                or self.container is None:
            return None
        self.paste(empty_only=True)
        return "break"

    def key_shift(self, event, down: bool) -> None:
        """Shift pressed or let go: the paste outlines show where Shift+V or Ctrl+V puts the
        stacks (with Alt: "holding ALT pressed would shift the targeted
        cells being shown to the ones that will receive the items if ALT-V is pressed, and
        releasing ALT returns to showing the pattern of cells to paste as before"; Shift since
        a check of an early kit). Shift for a capital in a text box, or on another page, shows
        nothing."""
        if down == getattr(self, "_shift", False):
            return
        if down and event is not None and self._typing(getattr(event, "widget", None)):
            return
        self._shift = down
        if down and getattr(self, "_shift_job", None) is None:
            # its release can be lost (the window left while it is held): watched while held
            self._shift_job = self.after(60, self._watch_shift)
        if self.app.current == "inventories" and self.container is not None:
            self.draw()                     # the outlines, and the box of the cell picked

    def _watch_shift(self) -> None:
        """Shift held: let go when Windows says the key is up, whatever events came."""
        self._shift_job = None
        if not getattr(self, "_shift", False):
            return
        if _shift_held() is False:
            self.key_shift(None, False)
        else:
            self._shift_job = self.after(60, self._watch_shift)

    def key_delete(self, event) -> str | None:
        """Del: Remove the item or the technology selected, as its menu's Remove does
        ("we want to be able to use 'Del' key to delete a selected item (cargo).
        Deleting tech can be left for later, but write it down"; the technology too,
        2026-11-29: docs/user-needs.md, 31)."""
        if self._typing(event.widget):
            return None
        slot = self.sel
        if self.container is None or slot is None or not slot.item:
            return None
        picked = self.picked_cells()
        stacks = [s for s in self.container.slots if s.item and (s.x, s.y) in picked]
        if len(stacks) > 1:                 # every stack picked
            self._remove_many(stacks, self._place())
            return "break"
        self._remove(slot, self._place())
        return "break"

    def _remove_many(self, stacks, place=None) -> None:
        """Remove the stacks picked, after one question; one change."""
        from . import messagebox
        if self._not_now():
            return
        place = self._place() if place is None else place
        refs, data = [self._ref(s) for s in stacks], self._data()
        if messagebox.askyesno("Remove", f"Remove these {len(stacks)} stacks from this "
                               "inventory?", parent=self, yes="Remove them", no="Keep them"):
            self._edit(lambda r: ie.delete_many(r, refs, data), place)

    def _targets(self) -> list:
        """The other inventories of this save a stack can go to (none holds only technology)."""
        return [inv for inv in self.inventories if inv is not self.container and _listed(inv)]

    def _move_to(self, slot, place=None, copy=False) -> None:
        if self._not_now():
            return
        live_save = self.places.get(self.save.get())
        place = live_save.place if place is None and live_save is not None else place
        ref = self._ref(slot)                   # now: a re-read while the dialog is open moves nothing else
        targets = self._targets()
        if not any(map(_takes, targets)):
            self.app.set_status("No other inventory of this save has a free slot.")
            return
        names = [target_name(self._inventory_name(live_save, inv), inv) for inv in targets]
        chosen = actions.choose(self, self.app, "Copy to which inventory?" if copy
                                else "Move to which inventory?", names,
                                title="Copy" if copy else "Move",
                                ok="Copy here" if copy else "Move here")
        if chosen is not None:
            target = targets[chosen]
            if not ie.free_slots(target):
                from . import messagebox
                messagebox.showinfo("Copy" if copy else "Move", "That inventory is full.",
                                    parent=self)
                return
            x_y = ie.free_slots(target)[0]
            where = tuple(target.where)
            make = ie.copy_to if copy else ie.move_to
            self._edit(lambda r: make(r, ref, where, *x_y, self._data()), place)

    def _label_for(self, place) -> str | None:
        """The list's label of the save at ``place`` when nothing else says which game: of
        the game last shown of it here (kept for the next start), else the one the game
        loads; None when it is not listed."""
        s = next((s for s in self.places.values() if place is not None and s.place == place),
                 None)
        if s is None:
            return None
        return self._label_of(place, self.kept_games.get(place) or s.facts.active)

    def _label_of(self, place, context: str | None = None) -> str | None:
        """The list's label of the save at ``place``: of its game ``context`` when its
        expedition is listed apart."""
        return next((k for k, s in self.places.items() if s.place == place
                     and self.games.get(k) in (None, context)),
                    next((k for k, s in self.places.items() if s.place == place), None))

    def _other_saves(self) -> list:
        """The other saves a stack of this save can move to: of its platform (a move writes
        both saves at once, all Steam or all Xbox)."""
        here = self.places.get(self.save.get())
        if here is None or not writer.changed_place(here.place):
            return []
        seen, out = set(), []
        for s in self.places.values():
            if s.place != here.place and s.place.platform == here.place.platform                     and s.place not in seen:
                seen.add(s.place)
                out.append(s)
        return out

    def _not_now(self) -> bool:
        """Whether a change is being written or not read back yet, or the game runs: an
        action that asks something first does not ask then (said in the status bar)."""
        if actions._shown_old(self.app):
            return True
        if self.app.read_only:
            self.app.set_status("Close No Man's Sky to change anything.")
            return True
        return False

    def _move_to_save(self, slot, place=None, to=None, copy=False) -> None:
        """Pick a save (or take the save ``to``), then one of its inventories
        with a free slot: the stack leaves this save and lands there in one write (both
        change or neither)."""
        here, others = self.places.get(self.save.get()), self._other_saves()
        if place is not None and (here is None or here.place != place):
            return                              # the page shows another save than the menu did
        if here is None or not others or self.container is None:
            return
        ref, data = self._ref(slot), self._data()       # before the dialogs (a re-read may come)
        if self.app.stale:
            self.app.set_status("Reading the saves again; try once more in a moment.")
            return
        if self.app.read_only:
            self.app.set_status("Close No Man's Sky to change anything.")
            return
        if to is None:
            # every save but this one, those it cannot go into greyed with why
            picked = actions.ask_save(self.app, "Copy it into which save?" if copy
                                      else "Move it into which save?", leave_out={here.place},
                                      blocked=stack_target_why(here.place),
                                      title="Copy to another save" if copy
                                      else "Move to another save",
                                      ok="Copy here" if copy else "Move here")
            there = next((s for s in others if s.place == picked), None)
            if there is None:
                return
        else:
            there = next((s for s in others if s.place == to), None)
            if there is None:
                return
        # as its own list shows them: never the cut Hovercraft, nobody reaches
        targets = [inv for inv in self._read(there) if _takes(inv) and listed(inv)]
        if not targets:
            self.app.set_status("No inventory of that save has a free slot.")
            return
        chosen = actions.choose(self, self.app, "Into which of its inventories?",
                                [self._inventory_name(there, inv) for inv in targets],
                                title="Copy to another save" if copy else "Move to another save",
                                ok="Put it here")
        if chosen is None:
            return
        where = tuple(targets[chosen].where)
        if copy:                                # only the other save changes
            try:
                member = actions._member_now(self.app, here.place)    # under the busy pointer
                reason = writer.source_readiness(member, self.app.settings.game_data_dir())
                if reason:                      # S10: only from a save of the newest version
                    from . import messagebox
                    messagebox.showinfo("Copy to another save", reason, parent=self)
                    return
                store = self.app.held
                source = actions.busy(self.app, "Reading the save...",
                                      lambda: writer.root_now(store, here.place))
            except (OSError, ValueError, api.SaveDecodeError) as exc:
                self.app.set_status(f"This save cannot be read now: {type(exc).__name__}")
                return
            actions.run_edit(self.app, there.place,
                             lambda dst: ie.copy_to_save(source, ref, dst, where, data),
                             reads=(here.place,))
            return
        actions.run_move(self.app, here.place, there.place,
                         lambda src, dst: ie.move_to_save(src, ref, dst, where, data),
                         identity=lambda root: ie.stack_identity(root, ref))

    def _add(self, at: tuple[int, int] | None = None, place=None) -> None:
        """Pick what the inventory shown takes: in a technology inventory a technology, else a
        substance or a product of the game data and an amount; it goes in the empty slot
        chosen, else the first free one ("Add Item should do the right thing
        for the context"; no inventory takes both)."""
        if self.container is None or self._not_now():
            return
        if ie.tech_only(self.container):
            free = ie.free_slots(self.container)
            spot = at if at in free else (free[0] if free else None)
            if spot is None:
                self.app.set_status("This inventory has no free slot.")
                return
            self._install(spot, place)
            return
        place = self._place() if place is None else place
        where = tuple(self.container.where)     # before the dialog (a re-read may come)
        data = self._data()
        if data is None:
            self.app.set_status("Adding an item needs the game data. " + config.NO_GAME_DATA)
            return
        free = ie.free_slots(self.container)
        spot = at if at in free else (free[0] if free else None)
        if spot is None:
            self.app.set_status("This inventory has no free slot.")
            return
        inv, inventories = self.container, list(self.inventories)
        options = self._stack_options.get(place, {})

        def most(item: str, kind: str) -> int | None:
            return ie.most_seen(inventories, options.get(tuple(inv.where)), inv, item, kind, data)
        chosen = add_item_dialog(self, self.app, data, self.container, most=most)
        if chosen is not None:
            item, kind, amount = chosen
            # one the game never holds, listed by Show non-item items: added after a question
            tolerated = ie.add_refused(inv, item, kind, data) is not None
            self._edit(lambda r: ie.add_item(r, where, item, kind, amount, *spot, data,
                                             tolerated=tolerated), place)

    def _install(self, at: tuple[int, int], place=None) -> None:
        """Pick a technology this inventory takes; it goes in the empty slot chosen."""
        if self.container is None or self._not_now():
            return
        place = self._place() if place is None else place
        where = tuple(self.container.where)     # before the dialog (a re-read may come)
        data = self._data()
        # never one its owner has installed already, in its other inventory too (the game's data)
        offered = ie.installable(self.container, data,
                                 ie.owner_pair(self.container, self.inventories),
                                 ie.ship_class(data, self._model()))
        if not offered:
            self.app.set_status("No technology can be installed here.")
            return
        picked = actions.choose(self, self.app, "Install which technology?",
                                [name for _t, name in offered], title="Install technology",
                                ok="Install it")
        if picked is not None:
            tech_id = offered[picked][0]
            self._edit(lambda r: ie.install(r, where, tech_id, *at, data), place)

    def _show_slot(self) -> None:
        for w in self.detail.winfo_children()[1:]:
            w.destroy()
        ttk.Frame(self.detail, style="Card.TFrame", width=260, height=1).pack(side="bottom")
        s = self.sel
        if s is None or not s.item:
            ttk.Label(self.detail, text="Select a slot to see what it holds.",
                      style="CardMuted.TLabel").pack(anchor="w")
            return
        data = self.snap.data if self.snap else None
        item = self.shown_item(s) if data is not None else None
        img = self.app.icon(item.icon if item is not None else None, px(self, 72))
        if img is not None:
            ttk.Label(self.detail, image=img, style="Card.TLabel").pack(anchor="w", pady=(0, 6))
        # words that take the card's whole width, however wide it is dragged
        # (the text still doesn't seem to want to use that space), and can be copied
        Selectable(self.detail, self.app,
                   item.name if item is not None else present.item_label(s.item), px(self, 250),
                   font=self.app.f["h2"]).pack(anchor="w", fill="x")
        if getattr(item, "subtitle", ""):           # "Archived Technology Package"
            Selectable(self.detail, self.app, item.subtitle, px(self, 250), muted=True).pack(
                anchor="w", fill="x")
        for k, v in self.card_rows(s, item, data):
            if not v:
                continue
            row = ttk.Frame(self.detail, style="Card.TFrame")
            row.pack(fill="x")
            ttk.Label(row, text=k, style="CardMuted.TLabel", width=9).pack(side="left", anchor="n")
            Selectable(row, self.app, v, px(self, 180)).pack(side="left", fill="x", expand=True)

    def card_rows(self, s, item, data) -> list[tuple[str, str]]:
        """The slot card's rows (name, value) for the stack ``s``; an egg's item also names its
        egg and its creature (show more data on the card when selecting an
        egg)."""
        rows = [("Id", s.item.encode("utf-8", "surrogateescape").hex().upper()
                 if any("\udc80" <= ch <= "\udcff" for ch in s.item) else s.item),
                ("Kind", s.kind or ""), ("Amount", present.amount_text(s.amount, s.max_amount)
                                       if present.shows_amount(s.kind, item) else ""),
                ("Place", present.slot_text(s.x, s.y))]
        if getattr(item, "cls", None):                  # its class badge, in words
            rows.insert(2, ("Class", {"?": "Sentinel", "!": "Trash"}.get(item.cls, item.cls)))
        if ie.broken(s):
            rows.append(("Damage", f"{s.damage:.0%}"))
        if s.installed is False and s.kind == "Technology":
            rows.append(("Installed", "not yet"))
        if item is not None and item.retired:
            rows.append(("Note", "no longer in the game"))
        egg = _EGG_ITEM.fullmatch(s.item or "")
        copy = self._egg_copy(int(egg.group(1)), self.container.context)             if egg is not None and self.container is not None else None
        if copy is not None:
            rows[1:1] = [("Egg", present.shown_name(copy, data)),
                         ("Species", present.species_name(copy, data)),
                         ("Creature", present.type_name(data, copy.asset))]
        elif egg is not None:
            rows.insert(1, ("Egg", "its record is empty: nothing hatches from it"))
        return rows


#: Rows of the Add item list given their icons at a time (the rest come right after): at most
#: this many, and a batch ends once it has taken ICON_BATCH_SECONDS, so the window answers
#: between them however slow the icons are to read
ICON_BATCH = 12
ICON_BATCH_SECONDS = 0.04

_FROZEN = False


def _freeze_once() -> None:
    """Once per process: collect, then freeze what is alive (the game data's tables, the saves
    read), so the garbage collector's full passes no longer scan it and stall the icons (they
    took 0.15-0.3 s each with real game data loaded). Never again later: each freeze keeps
    whatever is alive then, cyclic garbage included, for good."""
    global _FROZEN
    if _FROZEN:
        return
    _FROZEN = True
    gc.collect()
    gc.freeze()


#: Grid cells given their icons at a time after the grid is drawn: each icon read and scaled
#: the first time takes a few milliseconds, so the window answers between batches
GRID_ICON_BATCH = 8


def icon_order(cells: list[tuple], *, view: tuple, step: int, cell: int) -> list[tuple]:
    """``cells`` (x, y) in the order their icons are read: those in ``view`` (left, top,
    right, bottom, in canvas units) first, then the rest; each part row by row, down the
    canvas. A cell (x, y, block_top) is of an inventory drawn at ``block_top`` on the canvas
    (another of the page)."""
    left, top, right, bottom = view

    def at(c) -> tuple[int, int]:
        return c[0] * step, (c[2] if len(c) > 2 else 0) + c[1] * step

    def seen(c) -> bool:
        x0, y0 = at(c)
        return x0 < right and x0 + cell > left and y0 < bottom and y0 + cell > top
    return sorted(cells, key=lambda c: (not seen(c), at(c)[1], c[0]))


def _asked(edit, question: str):
    """``edit``, asking ``question`` when it asks nothing itself."""
    return edit if edit.ask else dataclasses.replace(edit, ask=question)


#: Split a stack in two: its button's and its menu entry's words.
SPLIT = "Split..."
#: A slot's entry that keeps its stack in the vault's storage, and why an
#: egg's item has none (it goes with its egg).
PARK = "Park in storage"
EGG_PARKED = "an egg's item goes with its egg: park the egg itself"
#: Why an action on one stack is greyed while several slots are picked.
ONE_AT_A_TIME = "several slots picked; it works on one at a time"


def several(label: str, n: int) -> str:
    """A slot action's words when it acts on ``n`` slots picked: "Damage the slots (3)",
    "Supercharge these slots (2)"; on one, as they are."""
    if n <= 1:
        return label
    for one, more in (("this slot", "these slots"), ("the slot", "the slots"),
                      ("the item", "the items")):
        label = label.replace(one, more)
    return f"{label} ({n})"


def add_item_rank(wanted: str, name: str, item_id: str) -> int | None:
    """Where an item goes in Add item's list for the words typed (``wanted``, case-folded):
    0 its name starts with them, 1 a word of its name does, 2 its name holds them, 3 only its
    game id does; None: no match."""
    name, item_id = name.casefold(), item_id.casefold()
    if name.startswith(wanted):
        return 0
    if any(word.startswith(wanted) for word in re.split(r"[^\w']+", name)):
        return 1
    if wanted in name:
        return 2
    return 3 if wanted in item_id else None


def catalog(data, inv=None, tolerated: bool = False) -> list[tuple]:
    """What Add item offers for ``inv``, by name: (name, id, kind, icon) of each substance and
    product the game keeps and puts there (inventory_edits.add_refused);
    ``tolerated``: what the game never holds too (Show non-item items). A corvette part a
    player can obtain, once, by the id the Unlocks page lists it by, not each of its rotations
    and flips (rewards.one_per_part). Never a developer leftover (gamedata.leftovers)."""
    out = []
    leftovers = gamedata.leftovers(data)
    for table, kind in ie.add_tables(inv):
        ids = [item_id for item_id in data.table(table) if item_id not in leftovers
               and ie.add_refused(inv, item_id, kind, data, tolerated) is None]
        if inv is not None and inv.field == "CorvetteStorageInventory":
            ids = rewards.one_per_part(data, ids)
        for item_id in ids:
            found = data.item(item_id, kind)
            out.append((found.name, item_id, kind, found.icon))
    return sorted(out, key=lambda row: row[0].casefold())


def split_dialog(parent, app, amount: int, name: str) -> int | None:
    """The Split window: a slider from 1 to ``amount`` - 1, one side what
    stays in the slot, the other the new stack, with a box to type the new stack's amount in,
    the two kept together; an even split at first. Returns what stays, or None."""
    win = tk.Toplevel(parent)
    win.title(window_title("Split"))
    win.configure(background=app.p["bg"])
    win.transient(parent.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=f"Split {amount:,} {name}", font=app.f["h2"]).grid(
        row=0, column=0, columnspan=3, sticky="w")
    top = amount - 1
    keep = tk.IntVar(win, value=ie.even_split(amount))
    moved = tk.StringVar(win, value=str(amount - keep.get()))
    stays = ttk.Label(frm)
    stays.grid(row=1, column=0, sticky="w", pady=(10, 0))
    goes = ttk.Label(frm)
    goes.grid(row=1, column=2, sticky="e", pady=(10, 0))
    busy = [False]

    def show() -> None:
        stays.configure(text=f"Stays in this slot: {keep.get():,}")
        goes.configure(text=f"New stack: {amount - keep.get():,}")

    def slid(value) -> None:            # the slider moved: whole numbers, the box follows
        if busy[0]:
            return
        n = min(max(int(round(float(value))), 1), top)
        busy[0] = True
        keep.set(n)
        scale.set(n)
        moved.set(str(amount - n))
        busy[0] = False
        show()

    scale = ttk.Scale(frm, from_=1, to=top, orient="horizontal", length=px(frm, 320),
                      command=slid)
    scale.set(keep.get())
    scale.grid(row=2, column=0, columnspan=3, sticky="ew", pady=6)
    row = ttk.Frame(frm)
    row.grid(row=3, column=0, columnspan=3, sticky="w")
    ttk.Label(row, text="New stack").pack(side="left")
    box = ttk.Spinbox(row, from_=1, to=top, textvariable=moved, width=8)
    box.pack(side="left", padx=6)

    def typed(*_a) -> None:             # the box typed in: the slider follows a whole number
        if busy[0]:
            return
        try:
            n = int(moved.get())
        except ValueError:
            return
        if 1 <= n <= top:
            busy[0] = True
            keep.set(amount - n)
            scale.set(amount - n)
            busy[0] = False
            show()
    moved.trace_add("write", typed)
    show()
    picked: list[int] = []
    note = ttk.Label(frm, style="Danger.TLabel")
    note.grid(row=4, column=0, columnspan=3, sticky="w")

    def ok() -> None:
        try:
            n = int(moved.get())
        except ValueError:
            n = 0
        if not 1 <= n <= top:
            note.configure(text=f"The new stack takes from 1 to {top:,}.")
            return
        picked.append(amount - n)
        win.destroy()

    buttons = ttk.Frame(frm)
    buttons.grid(row=5, column=0, columnspan=3, sticky="e", pady=(10, 0))
    ttk.Button(buttons, text="Split", style="Accent.TButton", command=ok).pack(side="right")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    frm.columnconfigure(1, weight=1)
    closes_on_escape(win)
    centre_over(win, parent)
    box.focus_set()
    win.grab_set()
    parent.wait_window(win)
    return picked[0] if picked else None


def add_item_dialog(parent, app, data, inv=None, most=None) -> tuple[str, str, int] | None:
    """The Add item window: the game's substances and products that may go in ``inv``, by
    name, with icons; returns (id, kind, amount) or None. ``most(id, kind)``: how many fit in
    a stack there; the amount starts at that for each item chosen ("Add
    item into cargo defaults to max"), else at 1."""
    win = tk.Toplevel(parent)
    placing(win)                        # off the screen while every item is read
    win.title(window_title("Add item"))
    win.configure(background=app.p["bg"])
    win.transient(parent.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    query = tk.StringVar()
    ttk.Label(frm, text="Find an item of the game", font=app.f["h2"]).pack(anchor="w")
    entry = ttk.Entry(frm, textvariable=query, width=40)
    entry.pack(fill="x", pady=6)
    tf, tree = scrolled_tree(frm, [("name", "Item", 260), ("kind", "Kind", 100)], show_tree=True,
                             height=9, style="Icon.Treeview")
    tf.pack(fill="both", expand=True)
    # what the game never holds, listed when asked ("a checkbox - 'Show
    # non-item items' to show anything that the slot may tolerate")
    tolerated = tk.BooleanVar(win, value=False)
    # the words alone; adding one still asks first
    ttk.Checkbutton(frm, text="Show non-item items", variable=tolerated).pack(
        anchor="w", pady=(0, 6))
    with wait_cursor(parent):           # every item the game has, before the window shows
        items = catalog(data, inv)
    _freeze_once()
    lists: dict = {False: items}
    shown: dict[str, tuple] = {}
    icons: dict[str, str] = {}
    job: list = []
    win.icon_batches = []               # each batch's time, in seconds

    def decorate(left: list) -> None:
        """Icons a few rows at a time, top first: every row is listed at once
        (the list ended in the letter C), and the window answers meanwhile."""
        job.clear()
        if not win.winfo_exists():                  # closed meanwhile
            return
        size = px(tree, 40)
        began = time.perf_counter()
        done = 0
        for iid in left[:ICON_BATCH]:
            done += 1
            if tree.exists(iid):
                image = app.icon(icons[iid], size)
                if image:
                    tree.item(iid, image=image)
            if time.perf_counter() - began >= ICON_BATCH_SECONDS:
                break                               # the rest after the window answers
        win.icon_batches.append(time.perf_counter() - began)
        if left[done:]:
            # on the main window, whose Tk command outlives this one's (a
            # batch due after the window closed raised "invalid command name")
            job.append(app.after(1, decorate, left[done:]))

    def stop(*_):
        for pending in job:
            try:
                app.after_cancel(pending)
            except tk.TclError:
                pass
        job.clear()

    adds: list = []                     # the Add button, once made

    amount = tk.IntVar(value=1)
    spins: list = []                    # the amount's box, once made

    def chosen(*_) -> None:             # Add waits for an item chosen
        sel = tree.selection()
        for add in adds:
            add.state(["!disabled"] if sel and sel[0] in shown else ["disabled"])
        if sel and sel[0] in shown and most is not None:
            top = most(*shown[sel[0]])
            known = isinstance(top, int) and not isinstance(top, bool) and top >= 1
            if known:
                amount.set(top)
            for spin in spins:
                spin.configure(to=top if known else ie.SUBSTANCE_CAP)

    def refill(*_):
        with wait_cursor(tree):
            _refill()

    def _refill():
        stop()
        tree.delete(*tree.get_children())
        shown.clear()
        icons.clear()
        wanted = query.get().strip().casefold()
        if tolerated.get() not in lists:
            lists[True] = catalog(data, inv, tolerated=True)
        rows = list(enumerate(lists[tolerated.get()]))
        if wanted:
            # names first, the game's ids last ("salv" listed Alloy Scraps, SALVAGE_TECHMT5,
            # first and the "Salvaged ..." items out of view); what does not match is left
            # out before the sort (its rank, None, cannot be sorted beside a number)
            ranked = [(rank, n, row) for n, row in rows
                      if (rank := add_item_rank(wanted, row[0], row[1])) is not None]
            rows = [(n, row) for _rank, n, row in sorted(ranked, key=lambda r: r[:2])]
        for n, (name, item_id, kind, icon) in rows:
            iid = f"i{n}"
            shown[iid] = (item_id, kind)
            icons[iid] = icon
            tree.insert("", "end", iid=iid, values=(name, kind))
        decorate(list(shown))
        chosen()                        # the list made again: nothing chosen

    query.trace_add("write", refill)
    tolerated.trace_add("write", refill)
    win.bind("<Destroy>", lambda e: stop() if e.widget is win else None, add="+")
    refill()
    row = ttk.Frame(frm)
    row.pack(fill="x", pady=(10, 0))
    ttk.Label(row, text="Amount").pack(side="left")
    spins.append(ttk.Spinbox(row, from_=1, to=9999, textvariable=amount, width=8))
    spins[0].pack(side="left", padx=6)
    picked: list[tuple] = []

    def ok() -> None:
        sel = tree.selection()
        try:
            n = int(amount.get())
        except (tk.TclError, ValueError):
            return
        if sel and sel[0] in shown:
            picked.append((*shown[sel[0]], n))
            win.destroy()

    adds.append(ttk.Button(row, text="Add", style="Accent.TButton", command=ok))
    adds[0].pack(side="right")
    tree.bind("<<TreeviewSelect>>", chosen, add="+")
    chosen()
    ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    closes_on_escape(win)
    fit_rows(win, tree)
    centre_over(win, parent)
    entry.focus_set()
    win.grab_set()
    parent.wait_window(win)
    return picked[0] if picked else None
