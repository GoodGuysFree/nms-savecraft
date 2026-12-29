"""The Multi-tools page (for the official release: "Multitools page, including
multitool cold-storage (which a player can access from a multitool-rack they build on any
base)"). One game of a save (a save holding a main game and an expedition: the one the Game
choice shows): the multi-tools it carries (its six slots) and the ones stored in its racks (one
list of 18 every rack shares), each drawn as the game draws it.
Store in the rack, Take out and Delete... act on the rack; a carried tool's menu and the bar
below hold everything the Assets page offers for a multi-tool. Copy to clipboard (Ctrl+C) takes
a carried or a stored multi-tool; Paste... (Ctrl+V) puts it into an empty slot of the save shown,
as Import from a file puts one in, or with the rack chosen (a stored tool or its empty tile) into
the rack, as Store in the rack puts one there. Pictures are drawn one at a time, so the window
answers while they come."""
from __future__ import annotations

import base64
import dataclasses
import logging
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import (clipboard, edits, multitools, pictures, present, saveindex, toolrack, upgrades,
               writer)
from . import actions, dots, itemactions, messagebox, savelist
from .gamechoice import GameChoice, PickedGames, both_games, game_for, note_words
from .scrolling import Scrolled
from .widgets import (bind_context, bind_letters, FlowBar, card_keys, follow_save, popup, px,
                      types_in, wrap_to)

log = logging.getLogger(__name__)

#: How tall a multi-tool's picture is drawn, in pixels at 100%.
PICTURE_HEIGHT = 110
#: Tiles in a row: the six carried in one.
ACROSS = 6
#: The rack's last tile while it has room.
DROP_TOOL = "Drop a multi-tool here to store it"
#: What the page says where the rack would be, when the save has none.
NO_RACK = ("No multi-tool rack built in this save: build one at a base, on the freighter or "
           "in a corvette, and its storage shows here.")
#: The page's own entry on a carried tool's menu, and the rack's buttons.
STORE = "Store in the rack"
TAKE_OUT = "Take out"
DELETE = "Delete..."
#: Copy and paste, worded as on the Ship slots page.
COPY = "Copy to clipboard"
PASTE = "Paste..."
#: Why Paste... is greyed with no empty carried slot chosen.
CHOOSE_EMPTY = "choose an empty slot"
#: What the rack's heading says of its store, by the game shown.
RACK_NOTES = {game: (
    f"One store, shared by every multi-tool rack of {words}: a rack built on any base, the "
    f"freighter or a corvette reaches them all ({other} has its own). A stored multi-tool "
    f"keeps everything.") for game, words, other in (
        ("base", "the main game", "an expedition"),
        ("expedition", "the expedition", "the main game"))}
#: Why the rack's buttons are greyed with nothing chosen there.
CHOOSE_STORED = "choose a stored multi-tool"
#: Why the rack's Paste... is greyed with nothing of the rack chosen.
CHOOSE_RACK = "choose the rack's empty place or a stored multi-tool"
CHOOSE_TOOL = "choose a multi-tool"
CONTEXT = "base"
#: A stored multi-tool's type as Savecraft says it (the save's WeaponClass names the game's
#: own: Robot is the Sentinel one, Royal the Exotic one).
TOOL_TYPES = {"Robot": "Sentinel", "Royal": "Exotic", "AtlasBlue": "Atlas", "AtlasYellow": "Atlas"}


def tool_type_words(kind: str) -> str:
    return TOOL_TYPES.get(kind, kind)


def room_width(room, fallback: int) -> int:
    """How wide a picture's room is: ``fallback`` before it is laid out (Tk says 1 then:
    the first picture came out a third of the size)."""
    wide = room.winfo_width()
    return wide if wide > 1 else fallback


def _inside(widget: tk.Misc) -> list:
    out = []
    for child in widget.winfo_children():
        out += [child, *_inside(child)]
    return out


class MultitoolsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.shown = None                       # the save the tiles show
        # the game shown (self.context); of a save with both, the one picked for it, by place
        self._games = PickedGames(app, "multitools")    # kept for the next start
        self.root: dict | None = None
        self.entries: list = []                 # Multitools, as the save holds them
        self.assets: dict[int, api.Asset] = {}  # the carried tools, by slot
        self.rack: toolrack.Rack | None = None
        self.selected: int | None = None        # the carried tool chosen (its slot)
        self.stored: int | None = None          # the stored tool chosen (its place)
        self.drop_chosen = False                # the rack's empty tile chosen (a paste's place)
        self.rings: dict[tuple, tk.Frame] = {}  # ("tool", slot) / ("stored", at)
        self.rooms: dict[tuple, ttk.Label] = {}
        self.dots: dict[tuple, ttk.Label] = {}  # each tile's dot of a change held
        self.images: dict[tuple, tk.PhotoImage] = {}
        self.drop_tile: tk.Frame | None = None  # the rack's "drop here" tile, while room
        self._drag: dict | None = None          # a tile being dragged: what, where it started
        self._ghost: tk.Toplevel | None = None  # what a drag carries, under the mouse
        self._rack_row = 0                     # the grid row of the rack's heading
        self.bar_buttons: list[ttk.Button] = []
        self._todo: list[tuple] = []            # the pictures left to draw
        self._left = 0
        self._lists: tuple | None = None        # what the two lists held when last read
        self._read_state: tuple | None = None   # what the page last read depends on
        self._gen = 0
        self._job: str | None = None
        self._build()
        board = getattr(app, "clipboard", None)
        if board is not None:
            board.listen(self._clip_changed)
        self.bind("<Destroy>", lambda e: self._stop() if e.widget is self else None, add="+")

    def _stop(self) -> None:
        self._gen += 1
        if self._job is not None:
            try:
                self.app.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    # --- layout ----------------------------------------------------------------------------

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Multi-tools", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the multi-tools a save carries, and those stored in its racks",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=48)
        self.save_box.pack(side="left", padx=(4, 12))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        # its expedition when that is all the save has; of a save with both, the one picked
        self.context = CONTEXT
        self.game_note = ttk.Label(top, text=edits.GAME_WORDS[CONTEXT], style="Muted.TLabel")
        self.game_note.pack(side="left")
        self.games = GameChoice(top, self.game_note, self._game_picked)
        # its save list's platforms and order, its own (each page its own state)
        self.filter = savelist.SaveFilter(self.app, "multitools", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        bottom = ttk.Frame(self, padding=(0, 6, 0, 0))
        bottom.pack(side="bottom", fill="x")
        line = ttk.Frame(bottom)
        line.pack(fill="x")
        self.what = ttk.Label(line, font=self.app.f["bold"])
        self.what.pack(side="left", padx=(0, 10))
        self.note = ttk.Label(line, style="Muted.TLabel")
        self.note.pack(side="left", padx=(6, 0))
        # a button for every entry of a carried tool's menu, greyed with it (as Ship slots)
        self.flow = FlowBar(bottom)
        self.flow.pack(fill="x", pady=(4, 0))
        self._template = [[a.text for a in group] for group in self._groups(None)]
        for n, group in enumerate(self._template):
            for i, text in enumerate(group):
                b = ttk.Button(self.flow, text=text, command=lambda t=text: self._bar(t))
                self.flow.add(b, group=n > 0 and i == 0)
                self.bar_buttons.append(b)
        self.view_box = Scrolled(self, self.app)
        self.view_box.pack(fill="both", expand=True)
        self.grid_frame = g = self.view_box.inner
        for c in range(ACROSS):
            g.columnconfigure(c, weight=1, uniform="tool")
        self.carried_head = ttk.Frame(g, padding=(4, 0, 4, 2))
        self.carried_title = ttk.Label(self.carried_head, text="Carried",
                                       font=self.app.f["bold"])
        self.carried_title.pack(anchor="w")
        self.rack_head = ttk.Frame(g, padding=(4, 16, 4, 2))
        line = ttk.Frame(self.rack_head)
        line.pack(fill="x")
        self.rack_title = ttk.Label(line, text="Rack storage", font=self.app.f["bold"])
        self.rack_title.pack(side="left")
        self.rack_buttons: dict[str, ttk.Button] = {}
        for text, command in ((DELETE, self.delete_stored), (TAKE_OUT, self.take_out),
                              (PASTE, self.paste_rack), (COPY, self.copy_stored)):
            b = ttk.Button(line, text=text, command=command)
            b.pack(side="right", padx=(6, 0))
            self.rack_buttons[text] = b
        self.rack_note = ttk.Label(self.rack_head, style="Muted.TLabel", justify="left",
                                   text=RACK_NOTES[CONTEXT])
        self.rack_note.pack(anchor="w", fill="x")
        wrap_to(self.rack_note, g, pad=px(self, 30), floor=px(self, 200))
        # where the rack would be, when the save has none
        self.no_rack = ttk.Label(g, style="Muted.TLabel", justify="left", text=NO_RACK,
                                 padding=(4, 16, 4, 2))
        wrap_to(self.no_rack, g, pad=px(self, 30), floor=px(self, 200))
        # Ctrl+C and Ctrl+V while this page shows (a text box keeps its own)
        bind_letters(self, self.app.bind_all, {
            "<Control-c>": self.key_copy, "<Control-C>": self.key_copy,
            "<Control-v>": self.key_paste, "<Control-V>": self.key_paste})

    # --- the save --------------------------------------------------------------------------

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
            self.on_snapshot(self.snap)

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        keep = self.chosen()
        self.saves = self.filter.shown(snap.live.saves)
        self.save_box.configure(values=[snap.picker_label_of(s) for s in self.saves])
        at = next((i for i, s in enumerate(self.saves) if keep is not None and s.place == keep), 0)
        if self.saves:
            self.save_box.current(at)
        else:
            self.save_box.set("")
        follow_save(self.app, self.saves, self.save_box, self.chosen(),
                    in_view=self.app.current == "multitools")
        if self.winfo_ismapped():
            self.read()

    def _state(self) -> tuple:
        """What the page shows depends on: the save, the saves read, the changes held and
        whether the game runs (as Ship slots: coming back draws nothing again)."""
        held = getattr(self.app, "held", None)
        changes = tuple(id(c) for c in getattr(held, "changes", ()) or ())
        return (self.chosen(), self._games.get(self.chosen()), id(self.snap), changes,
                bool(getattr(self.app, "read_only", False)))

    def on_show(self) -> None:
        follow_save(self.app, self.saves, self.save_box, self.chosen())
        if self.root is not None and self._read_state == self._state():
            return
        self.read()

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        if self.chosen() != self.shown and self.shown is not None:
            self.app.step()                 # another save is a step Back returns from
        self.app.pick_save(self.chosen())
        self.read()

    def _game_picked(self) -> None:
        """The main game or the expedition of the save shown: a step Back returns from."""
        place, game = self.shown, self.games.picked()
        if place is None or game is None or game == self.context:
            return
        self.app.step()
        self._games[place] = game
        self.selected, self.stored = None, None
        self.read()

    def view(self) -> tuple:
        return (self.shown, self.selected, self.stored, self.context)

    def restore(self, view: tuple) -> None:
        """Back, and Go there: the save, its game (when given) and what was chosen."""
        place, selected, stored, *game = view
        at = next((i for i, s in enumerate(self.saves) if s.place == place), None)
        if at is None:
            return
        if game and game[0]:
            self._games[place] = game[0]
        self.save_box.current(at)
        self.app.pick_save(place)
        self.read()
        self.choose(selected)
        self.choose_stored(stored)

    def show_origin(self, view: tuple) -> None:
        """Show me: the save, its game and the multi-tool a clip was copied from (``view``)."""
        self.filter.reveal(view[0])         # a save of a platform unticked here
        self.restore(view)

    def on_held(self) -> None:
        if self.winfo_ismapped():
            self.read()

    def on_read_only(self) -> None:
        self._states()

    def chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    def can_change(self) -> bool:
        return self.root is not None and not self.app.read_only

    def read(self) -> None:
        """The chosen save's multi-tools and rack, as held (with its changes not applied
        yet)."""
        place = self.chosen()
        if place != self.shown:
            self.selected, self.stored, self._lists = None, None, None
            self.drop_chosen = False
            self.view_box.canvas.yview_moveto(0.0)      # another save: from its top
        self.shown = place
        if place is None:
            self.root, self.entries, self.assets, self.rack = None, [], {}, None
            self.games.show(self.context, False)
            self.fill("No save is here.")
            return
        store = self.app.held                   # read here, never on the work's thread
        try:
            root = actions.busy(self.app, "Reading the save...",
                                lambda: writer.root_seen(store, place))
            context = game_for(self._games, place, root)
            both = both_games(root)
            psd = api.get(root, *edits.psd_path(root, context))
            entries = list(api.items(psd, multitools.LIST))
            assets = {a.index: a for a in api.assets_of(root)
                      if a.kind == "multitool" and a.context == context and a.index is not None}
            rack = toolrack.rack_of(root, context)
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            log.warning("multi-tools: the save could not be read: %s", type(exc).__name__)
            self.root, self.entries, self.assets, self.rack = None, [], {}, None
            self.games.show(self.context, False)
            self.fill(f"That save cannot be read now: {actions.why(exc)}")
            return
        lists = (context, tuple(multitools._key(e) for e in entries),
                 tuple((r.name, r.model, r.seed) for r in rack.records))
        if lists != self._lists:        # the places shifted (a tool stored or taken out)
            self.selected, self.stored, self.drop_chosen = None, None, False
        self._lists = lists
        self.root, self.entries, self.assets, self.rack = root, entries, assets, rack
        self.context = context
        self.game_note.configure(text=note_words(context, both, edits.GAME_WORDS["base"]))
        self.games.show(context, both)
        self.rack_note.configure(text=RACK_NOTES[context])
        self._read_state = self._state()
        self.fill()

    # --- the tiles -------------------------------------------------------------------------

    def _data(self):
        return self.snap.data if self.snap is not None else None

    def tool_name(self, slot: int) -> str:
        a = self.assets.get(slot)
        return present.version_name(a, None, self._data()) if a is not None else ""

    def _kind(self, a: api.Asset) -> str:
        kind = present.type_name(self._data(), a)
        return f"{kind} · {a.cls}" if a.cls else kind

    def fill(self, note: str = "") -> None:
        self._stop()
        self._gen += 1
        keep = {self.carried_head, self.rack_head, self.no_rack}
        self.drop_tile = None                   # made again below, with the tiles
        for w in self.grid_frame.winfo_children():
            if w not in keep:
                w.destroy()
        self.rings, self.rooms, self.images, self._todo, self.dots = {}, {}, {}, [], {}
        if self._drag is not None:          # its tiles are made again: the drag ends
            self._drag = None
            self._end_drag()
        self._left = 0                 # no hourglass left on with no save
        self._marks = dots.Marks(self.app.held) if self.root is not None \
            and getattr(self.app, "held", None) is not None else None
        self.note.configure(text=note)
        if self.root is None:
            self.carried_head.grid_remove()
            self.rack_head.grid_remove()
            self.no_rack.grid_remove()
            self.selected, self.stored = None, None
            self._states()
            return
        filled = sum(1 for e in self.entries if multitools.filled(e))
        self.carried_title.configure(text=f"Carried: {filled} of {len(self.entries)}")
        self.carried_head.grid(row=0, column=0, columnspan=ACROSS, sticky="ew")
        for slot, entry in enumerate(self.entries):
            self._tool_tile(slot, entry, 1 + slot // ACROSS, slot % ACROSS)
        rows = 1 + -(-max(len(self.entries), 1) // ACROSS)
        rack = self.rack
        self._rack_row = rows
        if rack is not None and rack.size:
            self.no_rack.grid_remove()
            self.rack_title.configure(text=f"Rack storage: {len(rack.records)} of {rack.size}")
            self.rack_head.grid(row=rows, column=0, columnspan=ACROSS, sticky="ew")
            for i, r in enumerate(rack.records):
                self._stored_tile(r, *self._rack_place(i))
            if len(rack.records) < rack.size:   # room: where a dragged tool goes
                self._drop_tile(*self._rack_place(len(rack.records)))
        else:
            self.rack_head.grid_remove()
            self.no_rack.grid(row=rows, column=0, columnspan=ACROSS, sticky="ew")
        if self.selected is not None and not (0 <= self.selected < len(self.entries)):
            self.selected = None
        if self.stored is not None and ("stored", self.stored) not in self.rings:
            self.stored = None
        self._mark()
        self._states()
        self._left = len(self._todo)
        if self._todo:
            self._job = self.app.after(1, self._draw_next, self._gen)

    def _dot(self, top, key: tuple) -> None:
        """The tile's dot: red where the newest change held touched it, yellow an older one
."""
        lists = multitools.LIST if key[0] == "tool" else toolrack.LIST
        which = None
        if self._marks is not None:
            try:
                which = self._marks.of(self.shown, edits.psd_path(self.root, self.context)
                                       + (lists, key[1]))
            except edits.EditError:
                which = None
        self.dots[key] = label = ttk.Label(top, image=dots.image(self.app, which))
        label.pack(side="left", padx=(0, 4))

    def _tile(self, key: tuple, row: int, column: int) -> tuple[ttk.Frame, ttk.Label]:
        ring = tk.Frame(self.grid_frame, borderwidth=0, highlightthickness=px(self, 3),
                        highlightbackground=self.app.p["border"],
                        highlightcolor=self.app.p["border"], background=self.app.p["bg"])
        ring.grid(row=row, column=column, padx=4, pady=4, sticky="nsew")
        frame = ttk.Frame(ring, padding=6)
        frame.pack(fill="both", expand=True)
        self.rings[key] = ring
        return frame, ring

    def _room(self, frame, key: tuple, text: str = "") -> ttk.Label:
        box = ttk.Frame(frame, height=px(self, PICTURE_HEIGHT))
        box.pack(fill="x", pady=4)
        box.pack_propagate(False)
        room = ttk.Label(box, anchor="center", style="Muted.TLabel", text=text)
        room.pack(fill="both", expand=True)
        self.rooms[key] = room
        return room

    def _tool_tile(self, slot: int, entry: object, row: int, column: int) -> None:
        key = ("tool", slot)
        frame, ring = self._tile(key, row, column)
        # the keyboard chooses it, opens it and shows its menu too
        card_keys(ring, frame, lambda n=slot: self.choose(n), lambda n=slot: self._open(n))
        a = self.assets.get(slot) if multitools.filled(entry) else None
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self._dot(top, key)
        ttk.Label(top, text=str(slot + 1), font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        if a is not None:
            ttk.Label(top, text="  " + self._kind(a), style="Muted.TLabel").pack(side="left")
            if api.get(self._psd(), multitools.ACTIVE) == slot:
                ttk.Label(top, text="In use", style="Ok.TLabel").pack(side="right")
        self._room(frame, key, "" if a is not None else "Empty")
        if a is not None:
            ttk.Label(frame, text=self.tool_name(slot), font=self.app.f["bold"],
                      wraplength=px(self, 160), justify="left").pack(anchor="w")
            if not multitools.counted(entry):
                ttk.Label(frame, text="The game drops it at its next save (nothing in its "
                                      "Store)", style="Warn.TLabel", wraplength=px(self, 160),
                          justify="left").pack(anchor="w")
            look = saveindex.looks_of(self.root, [a]).get(saveindex.name_key(a), {})
            self._todo.append((key, lambda a=a, look=look: pictures.of_asset(self._data(), a,
                                                                             look)))
        for w in (frame, *_inside(frame)):
            w.bind("<Button-1>", lambda e, n=slot: self.choose(n), add="+")
            bind_context(w, lambda e, n=slot: self._menu(e, n), add="+")
            w.bind("<Double-1>", lambda e, n=slot: self._open(n), add="+")
        if a is not None:
            self._draggable(frame, key)

    def _rack_place(self, i: int) -> tuple[int, int]:
        """The grid row and column of the rack's tile ``i``."""
        return self._rack_row + 1 + i // ACROSS, i % ACROSS

    def _drop_tile(self, row: int, column: int) -> None:
        """The rack's "drop here" tile, after its tools while it has room
        ("should show a 'drop here' slot for drag-and-drop")."""
        frame, ring = self._tile(("drop",), row, column)
        card_keys(ring, frame, self.choose_drop)
        ttk.Label(frame, text="Empty", font=self.app.f["bold"],
                  style="Muted.TLabel").pack(anchor="w")
        room = self._room(frame, ("drop",), DROP_TOOL)
        room.configure(wraplength=px(self, 130), justify="center")
        self.drop_tile = ring
        for w in (frame, *_inside(frame)):     # chosen, it is where Paste... puts a tool
            w.bind("<Button-1>", lambda e: self.choose_drop(), add="+")
            bind_context(w, self._drop_menu, add="+")

    # --- drag and drop ----------------------------------------------------------------

    def _draggable(self, frame, what: tuple) -> None:
        """A tile that can be dragged: a carried tool onto the rack, a stored one onto an
        empty slot."""
        for w in (frame, *_inside(frame)):
            w.bind("<Button-1>", lambda e, k=what: self._press(e, k), add="+")
            w.bind("<B1-Motion>", self._motion, add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")

    def _press(self, event, what: tuple) -> None:
        self._drag = {"what": what, "x": event.x_root, "y": event.y_root, "moved": False}

    def _motion(self, event) -> None:
        drag = self._drag
        if drag is None:
            return
        if not drag["moved"] and (abs(event.x_root - drag["x"]) <= 6
                                  and abs(event.y_root - drag["y"]) <= 6):
            return                              # not a drag yet
        drag["moved"] = True
        try:
            self.configure(cursor="fleur")
        except tk.TclError:
            pass
        # the tool's picture follows the mouse, as on Ship slots and Inventories
        if self._ghost is None:
            self._ghost = self._make_ghost(drag["what"])
        try:
            self._ghost.geometry(f"+{event.x_root + 14}+{event.y_root + 10}")
        except tk.TclError:
            pass

    def _make_ghost(self, what: tuple) -> tk.Toplevel:
        """A small window at the pointer showing what is dragged: its picture, or its name
        while the picture is not drawn yet."""
        ghost = tk.Toplevel(self)
        ghost.wm_overrideredirect(True)        # placed at the pointer, as a tooltip
        try:
            ghost.attributes("-topmost", True)
            ghost.attributes("-alpha", 0.8)
        except tk.TclError:
            pass
        image = self.images.get(what)
        if image is not None:
            label = tk.Label(ghost, image=image, borderwidth=0, background=self.app.p["bg"])
        else:
            if what[0] == "tool":
                text = self.tool_name(what[1]) or f"Slot {what[1] + 1}"
            else:
                r = next((r for r in self.rack.records if r.at == what[1]), None) \
                    if self.rack is not None else None
                text = (r.name if r is not None else "") or "A multi-tool"
            label = tk.Label(ghost, text=text, font=self.app.f["bold"],
                             background=self.app.p["card"], foreground=self.app.p["fg"],
                             padx=8, pady=4)
        label.pack()
        return ghost

    def _end_drag(self) -> None:
        if self._ghost is not None:
            try:
                self._ghost.destroy()
            except tk.TclError:
                pass
            self._ghost = None
        try:
            self.configure(cursor="")
        except tk.TclError:
            pass

    def _release(self, event) -> None:
        drag, self._drag = self._drag, None
        self._end_drag()
        if not drag or not drag["moved"]:
            return
        target = self._target_at(event.x_root, event.y_root)
        if target is not None:
            self.drop(drag["what"], target)

    def _target_at(self, x: int, y: int) -> tuple | None:
        """What lies under the pointer at screen ``x``, ``y``: ("rack",) for the rack (its
        heading, a stored tool, the drop tile), ("tool", slot) for a carried tile, else None."""
        try:
            under = self.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            return None
        if under is None:
            return None
        path = str(under)

        def within(widget) -> bool:
            return widget is not None and (path == str(widget) or path.startswith(str(widget) + "."))
        if within(self.drop_tile) or within(self.rack_head):
            return ("rack",)
        for key, ring in self.rings.items():
            if within(ring):
                return ("rack",) if key[0] in ("stored", "drop") else key
        return None

    def drop(self, what: tuple, target: tuple) -> None:
        """What a drag does when let go over ``target``: a carried tool on the rack is stored,
        as Store in the rack does; a stored one on an empty slot is taken out, as Take out does:
        into the first empty slot, as the carried tools must stay together (multitools.py: the
        game drops a tool past an empty entry). Anything else changes nothing (said)."""
        read_only = bool(getattr(self.app, "read_only", False))
        if what[0] == "tool" and target == ("rack",):
            action = self._store_action(what[1])
            if action.on(read_only):
                action.command()
            elif action.why:
                self.app.set_status(f"Not stored: {action.why}.")
            return
        if what[0] == "stored" and target[0] == "tool":
            slot, j = target[1], what[1]
            entry = self.entries[slot] if 0 <= slot < len(self.entries) else None
            if read_only or entry is None or multitools.filled(entry):
                self.app.set_status("A stored multi-tool goes into an empty slot.")
                return
            ctx = self.context
            self._hold(lambda root: toolrack.take_out(root, j, ctx))
            return
        if what[0] == "tool" and target[0] == "tool":
            self.app.set_status("A carried multi-tool goes onto the rack to be stored.")
        elif what[0] == "stored" and target == ("rack",):
            self.app.set_status("A stored multi-tool goes onto an empty slot to be taken out.")

    def _stored_tile(self, r: toolrack.Stored, row: int, column: int) -> None:
        key = ("stored", r.at)
        frame, ring = self._tile(key, row, column)
        card_keys(ring, frame, lambda j=r.at: self.choose_stored(j))
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self._dot(top, key)
        ttk.Label(top, text="Stored", font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        kind = " · ".join(x for x in (tool_type_words(r.weapon_class), r.inventory_class) if x)
        ttk.Label(top, text="  " + kind, style="Muted.TLabel").pack(side="left")
        self._room(frame, key)
        ttk.Label(frame, text=r.name or "(no name)", font=self.app.f["bold"],
                  wraplength=px(self, 160), justify="left").pack(anchor="w")
        legacy = api.get(r.tool, "UseLegacyColours") is True
        self._todo.append((key, lambda r=r, legacy=legacy: pictures.picture(
            self._data(), r.model, pictures.seed_of(r.seed), legacy=legacy)))
        for w in (frame, *_inside(frame)):
            w.bind("<Button-1>", lambda e, j=r.at: self.choose_stored(j), add="+")
            bind_context(w, lambda e, j=r.at: self._stored_menu(e, j), add="+")
        self._draggable(frame, key)

    def _psd(self) -> object:
        try:
            return api.get(self.root, *edits.psd_path(self.root, self.context))
        except (edits.EditError, TypeError):
            return None

    def reading(self) -> bool:
        """While this page is shown: pictures left to draw (the arrow with the hourglass)."""
        return getattr(self.app, "current", "") == "multitools" and getattr(self, "_left", 0) > 0

    def _draw_next(self, gen: int) -> None:
        """Draw the next picture, then the one after once the window had its turn."""
        self._job = None
        if gen != self._gen or not self.winfo_exists():
            return
        if not self._todo:
            self._left = 0
            return
        key, draw = self._todo.pop(0)
        self._left = len(self._todo)
        try:
            png = draw()
        except Exception:  # noqa: BLE001 - a picture is extra: the tile stands without it
            log.warning("a multi-tool's picture failed", exc_info=True)
            png = None
        room = self.rooms.get(key)
        if room is not None and room.winfo_exists():
            if png:
                try:
                    image = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                    tall = px(self, PICTURE_HEIGHT) - px(self, 8)
                    wide = max(px(self, 60), room_width(room, px(self, 160)))
                    step = max(-(-image.height() // tall), -(-image.width() // wide), 1)
                    if step > 1:
                        image = image.subsample(step, step)
                    self.images[key] = image
                    room.configure(image=image, text="")
                except tk.TclError:
                    pass
            else:
                room.configure(text="(no picture)")
        self._job = self.app.after(1, self._draw_next, gen)

    # --- choosing and the menus ------------------------------------------------------------

    def _mark(self) -> None:
        chosen = {("tool", self.selected), ("stored", self.stored)}
        if self.drop_chosen:
            chosen.add(("drop",))
        for key, ring in self.rings.items():
            colour = self.app.p["accent"] if key in chosen else self.app.p["border"]
            try:
                ring.configure(highlightbackground=colour, highlightcolor=colour)
            except tk.TclError:
                pass

    def choose(self, slot: int | None) -> None:
        self.selected = slot if slot is not None and 0 <= slot < len(self.entries) else None
        if self.selected is not None:
            self.stored, self.drop_chosen = None, False     # one thing chosen at a time
        self._mark()
        self._states()

    def choose_stored(self, at: int | None) -> None:
        self.stored = at if at is not None and ("stored", at) in self.rings else None
        if self.stored is not None:
            self.selected, self.drop_chosen = None, False   # one thing chosen at a time
        self._mark()
        self._states()

    def choose_drop(self) -> None:
        """The rack's empty tile chosen: Paste... puts the copied tool into the rack."""
        self.drop_chosen = ("drop",) in self.rings
        if self.drop_chosen:
            self.selected, self.stored = None, None
        self._mark()
        self._states()

    def rack_chosen(self) -> bool:
        """Whether the rack is what is chosen (a stored tool or its empty tile)."""
        return self.stored is not None or self.drop_chosen

    def _copy_of(self, slot: int | None):
        """The carried tool ``slot`` as the Assets page lists it (what its actions act on);
        None when the saves read do not show it as the page does (a change held moved it)."""
        a = self.assets.get(slot) if slot is not None else None
        if a is None or self.snap is None:
            return None
        place = self.shown
        return next((c for c in self.snap.index.copies
                     if c.place == place and c.load != "other" and c.asset.context == self.context
                     and c.asset.kind == "multitool" and c.asset.index == a.index
                     and c.asset.key == a.key), None)

    def _store_action(self, slot: int | None) -> itemactions.Action:
        rack = self.rack
        entry = self.entries[slot] if slot is not None and 0 <= slot < len(self.entries) else None
        why = (CHOOSE_TOOL if slot is None else
               itemactions.EMPTY if not multitools.filled(entry) else
               itemactions.IN_USE if api.get(self._psd(), multitools.ACTIVE) == slot else
               "nothing in its Store" if not api.items(api.get(entry, "Store"), "Slots") else
               "this save has no rack storage" if rack is None or not rack.size else
               "the rack storage is full" if rack.full else "")
        return itemactions.Action(STORE, lambda: self.store(slot), why, True)

    def _groups(self, slot: int | None) -> list[list[itemactions.Action]]:
        """The menu of carried tool ``slot`` (None: the bar's words with none chosen): the
        page's own entry first, then the Assets page's for a multi-tool."""
        copy = self._copy_of(slot)
        why = (CHOOSE_TOOL if slot is None else itemactions.EMPTY
               if self.assets.get(slot) is None else itemactions.READING)
        groups = itemactions.of_asset(self.app, copy, here="multitools", kind="multitool",
                                      missing="" if copy is not None else why)
        entry = self.entries[slot] if slot is not None and 0 <= slot < len(self.entries) else None
        if copy is not None and multitools.translucent(entry):   # this page reads its parts
            groups = [[dataclasses.replace(a, why=itemactions.TRANSLUCENT_ALREADY)
                       if a.text == itemactions.TRANSLUCENT and not a.why else a for a in group]
                      for group in groups]
        here = itemactions.import_here(self.app, self.chosen(), game=self.context)
        return itemactions.beside_export([[self._store_action(slot)], self._clip_actions(slot)]
                                         + groups, here)

    def _clip_actions(self, slot: int | None) -> list[itemactions.Action]:
        """Copy to clipboard and Paste... of carried slot ``slot`` (None: none chosen)."""
        act = itemactions.Action
        filled = slot is not None and self.assets.get(slot) is not None
        copy_why = CHOOSE_TOOL if slot is None else "" if filled else itemactions.EMPTY
        return [act(COPY, lambda: self.copy_selected(slot), copy_why),
                act(PASTE, self.paste, self._paste_why(slot, self._clip()), True)]

    def _clip(self):
        return getattr(getattr(self.app, "clipboard", None), "clip", None)

    def _paste_why(self, slot: int | None, clip) -> str:
        """Why Paste... cannot be done into carried slot ``slot`` ("" when it can): an empty
        slot chosen, a multi-tool on the clipboard, and a save that takes a change."""
        entry = self.entries[slot] if slot is not None and 0 <= slot < len(self.entries) else None
        if entry is None:
            return CHOOSE_EMPTY
        if multitools.filled(entry):
            return itemactions.ONLY_EMPTY
        if clip is None:
            return itemactions.CLIP_EMPTY
        if clip.kind != clipboard.MULTITOOL:
            return f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}"
        return actions.target_why(self.app, self.shown) if self.shown is not None else ""

    def _rack_paste_why(self, clip) -> str:
        """Why Paste... cannot put ``clip`` into the rack ("" when it can): a multi-tool on the
        clipboard, a save with rack storage that has room (and no gap, which Savecraft leaves
        alone), and a save that takes a change."""
        if clip is None:
            return itemactions.CLIP_EMPTY
        if clip.kind != clipboard.MULTITOOL:
            return f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}"
        rack = self.rack
        if rack is None or not rack.size:
            return "this save has no rack storage"
        if rack.gap:
            return "the rack storage has an empty place between its multi-tools"
        if rack.full:
            return "the rack storage is full"
        return actions.target_why(self.app, self.shown) if self.shown is not None else ""

    def _target_paste_why(self, clip) -> str:
        """Why Paste... cannot put ``clip`` where the page's choice is: the rack, else the
        carried slot chosen."""
        if self.rack_chosen():
            return self._rack_paste_why(clip)
        return self._paste_why(self.selected, clip)

    def paste_check(self, clip) -> str | None:
        """Whether ``clip`` goes where the page's choice is (clipboard.light): None with
        nothing chosen, "" when it does, else why not, as Paste... greys itself: the carried
        slot chosen, or the rack (a stored tool or its empty tile chosen)."""
        if clip is None or self.root is None or (self.selected is None
                                                 and not self.rack_chosen()):
            return None
        return self._target_paste_why(clip)

    def menu_entries(self, slot: int) -> list[tuple[str, object, bool]]:
        """The right-click menu of carried tool ``slot``: (label, command, enabled)."""
        read_only = bool(getattr(self.app, "read_only", False))
        return [(a.label, a.command, a.on(read_only)) for group in self._groups(slot)
                for a in group]

    def _menu(self, event, slot: int) -> None:
        self.choose(slot)
        self._popup(event, self._groups(slot))

    def _stored_menu(self, event, at: int) -> None:
        self.choose_stored(at)
        self._popup(event, [self.rack_actions()])

    def _drop_menu(self, event) -> None:
        self.choose_drop()
        self._popup(event, [self.rack_actions()])

    def _popup(self, event, groups: list) -> None:
        menu = getattr(self, "_the_menu", None)
        if menu is None:
            menu = self._the_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        itemactions.fill_menu(menu, groups, bool(getattr(self.app, "read_only", False)))
        try:
            popup(menu, event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def rack_actions(self) -> list[itemactions.Action]:
        """The rack's buttons, for the stored multi-tool chosen."""
        act = itemactions.Action
        chosen = "" if self.stored is not None else CHOOSE_STORED
        room = "" if any(not multitools.filled(e) for e in self.entries) else \
            "six multi-tools carried already"
        paste = self._rack_paste_why(self._clip()) if self.rack_chosen() else CHOOSE_RACK
        return [act(TAKE_OUT, self.take_out, chosen or room, True),
                act(DELETE, self.delete_stored, chosen, True),
                act(COPY, self.copy_stored, chosen),
                act(PASTE, self.paste_rack, paste, True)]

    def _bar_actions(self) -> list[itemactions.Action]:
        slot = self.selected
        now = {itemactions.action_key(a.text): a for group in self._groups(slot) for a in group}
        why = CHOOSE_TOOL if slot is None else itemactions.EMPTY
        return [now.get(itemactions.action_key(text)) or itemactions.Action(text, None, why)
                for group in self._template for text in group]

    def _bar(self, text: str) -> None:
        read_only = bool(getattr(self.app, "read_only", False))
        key = itemactions.action_key(text)
        action = next((a for a in self._bar_actions()
                       if itemactions.action_key(a.text) == key), None)
        if action is not None and action.on(read_only):
            action.command()

    def _states(self) -> None:
        read_only = bool(getattr(self.app, "read_only", False))
        for b, action in zip(self.bar_buttons, self._bar_actions()):
            if b.cget("text") != action.text:
                b.configure(text=action.text)
            b.state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(b, action.why)
        for action in self.rack_actions():
            b = self.rack_buttons[action.text]
            b.state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(b, action.why)
        slot = self.selected
        self.what.configure(text="" if slot is None else
                            f"Multi-tool {slot + 1}, {self.tool_name(slot) or 'empty'}:")
        self.flow.lay_out()
        check = getattr(self.app, "clip_check_soon", None)
        if check is not None:
            check()                             # the clipboard line's colour

    def _clip_changed(self) -> None:
        try:
            if self.winfo_exists():
                self._states()
        except tk.TclError:
            pass

    def _open(self, slot: int) -> None:
        copy = self._copy_of(slot)
        if copy is not None:
            itemactions.open_inventory(self.app, copy)

    # --- doing -----------------------------------------------------------------------------

    def _type_of(self, model: str, seed: str) -> str | None:
        return upgrades.tool_type(self._data(), model, pictures.seed_of(seed))

    def _hold(self, build) -> None:
        place = self.shown
        if place is None or not self.can_change():
            return
        actions.run_edit(self.app, place, build, reads=(place,))

    def store(self, slot: int | None) -> None:
        if slot is None:
            return
        a = self.assets.get(slot)
        # the name the rack keeps: its own or the game's, never its type
        name = present.own_or_generated(a, self._data()) if a is not None else ""
        ctx = self.context
        self._hold(lambda root: toolrack.store(root, slot, ctx, shown_name=name,
                                               type_of=self._type_of))

    def take_out(self) -> None:
        j = self.stored
        if j is not None:
            ctx = self.context
            self._hold(lambda root: toolrack.take_out(root, j, ctx))

    def delete_stored(self) -> None:
        j = self.stored
        if j is not None:
            ctx = self.context
            self._hold(lambda root: toolrack.delete(root, j, ctx))

    # --- copy and paste ----------------------------------------------------------------------

    def _live(self):
        """The save shown, as the saves read list it; None."""
        live = getattr(self.snap, "live", None) if self.snap is not None else None
        return next((s for s in (live.saves if live is not None else ()) if s.place == self.shown),
                    None)

    def _version(self) -> int:
        info = getattr(getattr(self._live(), "member", None), "info", None)
        return int(getattr(info, "base_version", 0) or 0)

    def _source(self) -> str:
        member = getattr(self._live(), "member", None)
        return f"{getattr(member, 'save_name', '') or 'a save'}, live"

    def _to_clipboard(self, make, origin: tuple) -> clipboard.Clip | None:
        try:
            clip = make()
        except edits.EditError as exc:
            messagebox.showinfo("Copy", str(exc), parent=self.app)
            return None
        # where it came from, for Show me: the save, its game and what was chosen
        clip = dataclasses.replace(clip, origin=origin)
        self.app.clipboard.copy(clip)
        return clip

    def copy_selected(self, slot: int | None = None) -> clipboard.Clip | None:
        """The carried multi-tool ``slot`` (default: the one chosen) on the clipboard."""
        slot = self.selected if slot is None else slot
        if slot is None or self.root is None or self.assets.get(slot) is None:
            return None
        root, ctx, version, source = self.root, self.context, self._version(), self._source()
        name, place = self.tool_name(slot), self.shown
        return self._to_clipboard(
            lambda: clipboard.copy_multitool(root, slot, version, source, ctx, name=name,
                                             place=place),
            ("multitools", place, (place, slot, None, ctx)))

    def copy_stored(self) -> clipboard.Clip | None:
        """The stored multi-tool chosen on the clipboard."""
        j = self.stored
        r = next((r for r in self.rack.records if r.at == j), None) \
            if j is not None and self.rack is not None else None
        if r is None:
            return None
        version, source, place, ctx = self._version(), self._source(), self.shown, self.context
        return self._to_clipboard(
            lambda: clipboard.copy_stored_multitool(r.tool, version, source, name=r.name,
                                                    place=place),
            ("multitools", place, (place, None, j, ctx)))

    def paste(self) -> None:
        """The multi-tool on the clipboard into the save shown: its first empty slot (the
        carried tools stay together), fitted to the save's game version as Import from a file
        fits a file, after a question when that changes it."""
        clip = self._clip()
        if clip is None or clip.kind != clipboard.MULTITOOL or self.shown is None:
            return
        live = self._live()
        info = getattr(getattr(live, "member", None), "info", None)
        target = getattr(info, "base_version", None) or None    # read here, not in the build
        data_root, data, ctx = self.app.settings.game_data_dir(), self._data(), self.context

        def build(root):
            why, fit, newer = clipboard.paste_fit(clip, data_root, target)
            if why:
                raise edits.EditError(why)
            return clipboard.paste_multitool(clip, root, ctx, upgrade=fit, newer=newer,
                                             data=data)
        place = self.shown
        if not self.can_change():
            return
        reads = (clip.place,) if clip.place is not None and clip.place != place else ()
        actions.run_edit(self.app, place, build, reads=(place, *reads), title="Paste")

    def paste_rack(self) -> None:
        """The multi-tool on the clipboard into the rack storage of the save shown: its first
        free place, as Store in the rack puts one there, fitted to the save's game version as
        Paste... fits one, after a question when that changes it."""
        clip = self._clip()
        if clip is None or clip.kind != clipboard.MULTITOOL or self.shown is None:
            return
        live = self._live()
        info = getattr(getattr(live, "member", None), "info", None)
        target = getattr(info, "base_version", None) or None    # read here, not in the build
        data_root, data, ctx = self.app.settings.game_data_dir(), self._data(), self.context

        def build(root):
            why, fit, newer = clipboard.paste_fit(clip, data_root, target)
            if why:
                raise edits.EditError(why)
            return clipboard.paste_multitool_rack(
                clip, root, ctx, upgrade=fit, newer=newer, data=data,
                name_of=lambda a: present.own_or_generated(a, data), type_of=self._type_of)
        place = self.shown
        if not self.can_change():
            return
        reads = (clip.place,) if clip.place is not None and clip.place != place else ()
        actions.run_edit(self.app, place, build, reads=(place, *reads), title="Paste")

    def _typing(self, widget) -> bool:
        """Whether a key goes to a text box (its own copy and paste), another window or another
        page."""
        top = getattr(widget, "winfo_toplevel", None)
        return getattr(self.app, "current", "") != "multitools" or top is None \
            or top() is not self.app or types_in(widget)

    def key_copy(self, event) -> str | None:
        """Ctrl+C: Copy to clipboard - the carried multi-tool chosen, else the stored one."""
        if self._typing(event.widget):
            return None
        if self.selected is not None and self.assets.get(self.selected) is not None:
            self.copy_selected()
            return "break"
        if self.stored is not None:
            self.copy_stored()
            return "break"
        return None

    def key_paste(self, event) -> str | None:
        """Ctrl+V: Paste... as its button does; else the status bar says why not."""
        if self._typing(event.widget):
            return None
        clip = self._clip()
        if clip is None:
            return None
        why = self._target_paste_why(clip) or (
            "Close No Man's Sky to change anything." if self.app.read_only else "")
        if why:
            if clip.kind != clipboard.MULTITOOL:
                why = (f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}: "
                       f"paste {'them' if clip.kind in ('items', clipboard.ASSETS) else 'it'} "
                       f"on {clipboard.PAGES.get(clip.kind, 'another page')}")
            self.app.set_status(f"Nothing pasted: {why[:1].lower()}{why[1:].rstrip('.')}.")
            return "break"
        if self.rack_chosen():
            self.paste_rack()
        else:
            self.paste()
        return "break"
