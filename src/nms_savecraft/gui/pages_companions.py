"""The Companions & Eggs page (for the official release: "Companions & Eggs
page"). One game of a save (a save holding a main game and an expedition: the one the Game
choice shows): its companion slots (30; 18 in older saves), the locked ones too,
its battle team, and its 18 eggs with when each hatches and whether its item is where the game
looks (Egg check), each drawn as the game draws the creature (the game's data). Drag a
companion onto another slot to move it there (one there swaps places); Move to slot...,
Release..., Unlock slot and Make ready to hatch act here, and a tile's menu holds everything
the Assets page offers for a companion or an egg. Pictures are drawn one at a time."""
from __future__ import annotations

import base64
import dataclasses
import logging
import time
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import companions, edits, eggcheck, pictures, present, saveindex, writer
from . import actions, dots, itemactions, savelist
from .gamechoice import GameChoice, PickedGames, both_games, game_for, note_words
from .scrolling import Scrolled
from .widgets import bind_context, FlowBar, card_keys, follow_save, popup, px, wrap_to

log = logging.getLogger(__name__)

#: How tall a creature's picture is drawn, in pixels at 100%.
PICTURE_HEIGHT = 100
#: Tiles in a row.
ACROSS = 6
CONTEXT = "base"
#: The page's own entries.
MOVE = "Move to slot..."
RELEASE = "Release..."
UNLOCK = "Unlock slot"
HATCH = "Make ready to hatch"
#: Why an entry is greyed.
CHOOSE_ONE = "choose a companion or an egg"
LOCKED_EMPTY = "the slot is locked"
NOT_LOCKED = "the slot is not locked"
READY = "it is ready to hatch"
NO_ITEM = "its egg item is missing: add it first"
UNKNOWN = "the game data doesn't know its creature: it is left as it is"


def _inside(widget: tk.Misc) -> list:
    out = []
    for child in widget.winfo_children():
        out += [child, *_inside(child)]
    return out


def _wait(seconds: int) -> str:
    hours, minutes = seconds // 3600, (seconds % 3600) // 60
    return f"{hours} h {minutes} min" if hours else f"{max(1, minutes)} min"


def room_width(room, fallback: int) -> int:
    """How wide a picture's room is: ``fallback`` before it is laid out (Tk says 1 then)."""
    wide = room.winfo_width()
    return wide if wide > 1 else fallback


def hatch_words(egg: companions.Egg, now: float, room: bool) -> str:
    """When ``egg`` hatches, as its tile says it: never, with no time laid; at
    once when its time is after now (the game compares unsigned); and that the save needs a
    free unlocked companion slot (``room`` False: it has none)."""
    wait = egg.ready_in(now)
    if wait is None:
        return "Will not hatch: no time laid"
    if wait:
        return f"Hatches in {_wait(wait)}"
    return "Ready to hatch" if room else "Ready to hatch, once a free companion slot is there"


class CompanionsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.shown = None
        # the game shown (self.context); of a save with both, the one picked for it, by place
        self._games = PickedGames(app, "companions")    # kept for the next start
        self.root: dict | None = None
        self.slots: list[companions.Slot] = []
        self.eggs: list[companions.Egg] = []
        self.pets: dict[int, api.Asset] = {}        # the companions' assets, by slot
        self.egg_assets: dict[int, api.Asset] = {}  # the eggs' assets, by record
        self.issues: dict[int, eggcheck.Issue] = {}  # Egg check's, by record
        self.chosen_tile: tuple | None = None       # ("pet", slot) / ("egg", record)
        self.rings: dict[tuple, tk.Frame] = {}
        self.frames: dict[tuple, ttk.Frame] = {}
        self.rooms: dict[tuple, ttk.Label] = {}
        self.dots: dict[tuple, ttk.Label] = {}  # each tile's dot of a change held
        self.images: dict[tuple, tk.PhotoImage] = {}
        self.bar_buttons: list[ttk.Button] = []
        self._bar_kind: str | None = None
        self._todo: list[tuple] = []
        self._left = 0
        self._now = time.time()                    # the time the tiles were made for
        self._read_state: tuple | None = None
        self._drag: dict | None = None
        self._gen = 0
        self._job: str | None = None
        self._build()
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
        ttk.Label(head, text="Eggs/Companions", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   a save's companions, its battle team and its eggs",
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
        self.filter = savelist.SaveFilter(self.app, "companions", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        bottom = ttk.Frame(self, padding=(0, 6, 0, 0))
        bottom.pack(side="bottom", fill="x")
        line = ttk.Frame(bottom)
        line.pack(fill="x")
        self.what = ttk.Label(line, font=self.app.f["bold"])
        self.what.pack(side="left", padx=(0, 10))
        self.note = ttk.Label(line, style="Muted.TLabel")
        self.note.pack(side="left", padx=(6, 0))
        # a button for every entry of the chosen tile's menu, greyed with it (as Ship slots)
        self.flow = FlowBar(bottom)
        self.flow.pack(fill="x", pady=(4, 0))
        self._lay_bar("pet")
        self.view_box = Scrolled(self, self.app)
        self.view_box.pack(fill="both", expand=True)
        self.grid_frame = g = self.view_box.inner
        for c in range(ACROSS):
            g.columnconfigure(c, weight=1, uniform="pet")
        self.pets_head = ttk.Frame(g, padding=(4, 0, 4, 2))
        self.pets_title = ttk.Label(self.pets_head, text="Companions", font=self.app.f["bold"])
        self.pets_title.pack(anchor="w")
        self.team_line = ttk.Label(self.pets_head, style="Muted.TLabel")
        self.team_line.pack(anchor="w")
        self.pets_note = ttk.Label(self.pets_head, style="Muted.TLabel", justify="left", text=(
            "Drag a companion onto another slot to move it there; one there swaps places with "
            "it. Its accessories and its place in the battle team go with it."))
        self.pets_note.pack(anchor="w", fill="x")
        self.eggs_head = ttk.Frame(g, padding=(4, 16, 4, 2))
        self.eggs_title = ttk.Label(self.eggs_head, text="Eggs", font=self.app.f["bold"])
        self.eggs_title.pack(anchor="w")
        self.eggs_note = ttk.Label(self.eggs_head, style="Muted.TLabel", justify="left", text=(
            "An egg hatches a day after it was laid, when the save has a free unlocked "
            "companion slot. Its item in an inventory is what the game shows."))
        self.eggs_note.pack(anchor="w", fill="x")
        for words in (self.pets_note, self.eggs_note):
            wrap_to(words, g, pad=px(self, 30), floor=px(self, 200))

    def _lay_bar(self, kind: str) -> None:
        """The bar's buttons: the words of a companion's or an egg's menu."""
        if kind == self._bar_kind:
            return
        self._bar_kind = kind
        for b in self.bar_buttons:
            b.destroy()
        self.flow.items = []
        self.bar_buttons = []
        self._template = [[a.text for a in group] for group in self._groups((kind, None))]
        for n, group in enumerate(self._template):
            for i, text in enumerate(group):
                b = ttk.Button(self.flow, text=text, command=lambda t=text: self._bar(t))
                self.flow.add(b, group=n > 0 and i == 0)
                self.bar_buttons.append(b)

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
                    in_view=self.app.current == "companions")
        if self.winfo_ismapped():
            self.read()

    def _state(self) -> tuple:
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
            self.app.step()
        self.app.pick_save(self.chosen())
        self.read()

    def _game_picked(self) -> None:
        """The main game or the expedition of the save shown: a step Back returns from."""
        place, game = self.shown, self.games.picked()
        if place is None or game is None or game == self.context:
            return
        self.app.step()
        self._games[place] = game
        self.chosen_tile = None
        self.read()

    def view(self) -> tuple:
        return (self.shown, self.chosen_tile, self.context)

    def restore(self, view: tuple) -> None:
        """Back, and Go there: the save, its game (when given) and the tile chosen."""
        place, tile, *game = view
        at = next((i for i, s in enumerate(self.saves) if s.place == place), None)
        if at is None:
            return
        if game and game[0]:
            self._games[place] = game[0]
        self.save_box.current(at)
        self.app.pick_save(place)
        self.read()
        self.choose(tile)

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
        place = self.chosen()
        if place != self.shown:
            self.chosen_tile = None
            self.view_box.canvas.yview_moveto(0.0)      # another save: from its top
        self.shown = place
        if place is None:
            self._clear()
            self.games.show(self.context, False)
            self.fill("No save is here.")
            return
        store = self.app.held                   # read here, never on the work's thread
        try:
            root = actions.busy(self.app, "Reading the save...",
                                lambda: writer.root_seen(store, place))
            context = game_for(self._games, place, root)
            both = both_games(root)
            edits.psd_path(root, context)
            slots = companions.slots_of(root, context)
            eggs = companions.eggs_of(root, context)
            assets = [a for a in api.assets_of(root) if a.context == context]
            live = next((s for s in getattr(getattr(self.snap, "live", None), "saves", ())
                         if s.place == place), None)
            base = getattr(getattr(getattr(live, "member", None), "info", None), "base_version",
                           None)
            found = {i.egg - 1: i for i in eggcheck.judged(eggcheck.issues(root), self._data(),
                                                           base)
                     if i.context == context and i.kind != eggcheck.STRAY}
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            log.warning("companions: the save could not be read: %s", type(exc).__name__)
            self._clear()
            self.games.show(self.context, False)
            self.fill(f"That save cannot be read now: {actions.why(exc)}")
            return
        if context != self.context:     # the other game: its tiles are others
            self.chosen_tile = None
        self.root, self.slots, self.eggs, self.issues = root, slots, eggs, found
        self.context = context
        self.game_note.configure(text=note_words(context, both, edits.GAME_WORDS["base"]))
        self.games.show(context, both)
        self.pets = {a.index: a for a in assets if a.kind == "companion" and a.index is not None}
        self.egg_assets = {a.index: a for a in assets if a.kind == "egg" and a.index is not None}
        self._read_state = self._state()
        self.fill()

    def _clear(self) -> None:
        self.root, self.slots, self.eggs, self.issues = None, [], [], {}
        self.pets, self.egg_assets = {}, {}

    # --- the tiles -------------------------------------------------------------------------

    def _data(self):
        return self.snap.data if self.snap is not None else None

    def pet_name(self, slot: int) -> str:
        a = self.pets.get(slot)
        return present.version_name(a, None, self._data()) if a is not None else ""

    def egg_name(self, n: int) -> str:
        a = self.egg_assets.get(n)
        return present.version_name(a, None, self._data()) if a is not None else ""

    def fill(self, note: str = "") -> None:
        self._stop()
        self._gen += 1
        keep = {self.pets_head, self.eggs_head}
        for w in self.grid_frame.winfo_children():
            if w not in keep:
                w.destroy()
        self.rings, self.frames, self.rooms, self.images, self._todo = {}, {}, {}, {}, []
        self.dots = {}
        self._marks = dots.Marks(self.app.held) if self.root is not None \
            and getattr(self.app, "held", None) is not None else None
        self._left = 0
        self._now = time.time()
        self.note.configure(text=note)
        if self.root is None:
            self.pets_head.grid_remove()
            self.eggs_head.grid_remove()
            self.chosen_tile = None
            self._states()
            return
        filled = sum(1 for s in self.slots if s.filled)
        self.pets_title.configure(text=f"Companions: {filled} of {len(self.slots)}")
        team = [s for s in sorted((s for s in self.slots if s.team is not None),
                                  key=lambda s: s.team)]
        self.team_line.configure(text="Battle team: " + (", ".join(
            self.pet_name(s.index) or f"slot {s.index + 1}" for s in team) or "none"))
        self.pets_head.grid(row=0, column=0, columnspan=ACROSS, sticky="ew")
        for s in self.slots:
            self._pet_tile(s, 1 + s.index // ACROSS, s.index % ACROSS)
        rows = 1 + -(-max(len(self.slots), 1) // ACROSS)
        if self.eggs:
            laid = sum(1 for e in self.eggs if e.filled)
            self.eggs_title.configure(text=f"Eggs: {laid} of {len(self.eggs)}")
            self.eggs_head.grid(row=rows, column=0, columnspan=ACROSS, sticky="ew")
            for e in self.eggs:
                self._egg_tile(e, rows + 1 + e.index // ACROSS, e.index % ACROSS)
        else:
            self.eggs_head.grid_remove()
        if self.chosen_tile not in self.rings:
            self.chosen_tile = None
        self._mark()
        self._states()
        self._left = len(self._todo)
        if self._todo:
            self._job = self.app.after(1, self._draw_next, self._gen)

    def _tile(self, key: tuple, row: int, column: int) -> ttk.Frame:
        ring = tk.Frame(self.grid_frame, borderwidth=0, highlightthickness=px(self, 3),
                        highlightbackground=self.app.p["border"],
                        highlightcolor=self.app.p["border"], background=self.app.p["bg"])
        ring.grid(row=row, column=column, padx=4, pady=4, sticky="nsew")
        frame = ttk.Frame(ring, padding=6)
        frame.pack(fill="both", expand=True)
        self.rings[key], self.frames[key] = ring, frame
        return frame

    def _dot(self, top, key: tuple) -> None:
        """The tile's dot: red where the newest change held touched it, yellow an older one
."""
        lists = companions.PETS if key[0] == "pet" else companions.EGGS
        which = None
        if self._marks is not None:
            try:
                which = self._marks.of(self.shown, edits.psd_path(self.root, self.context)
                                       + (lists, key[1]))
            except edits.EditError:
                which = None
        self.dots[key] = label = ttk.Label(top, image=dots.image(self.app, which))
        label.pack(side="left", padx=(0, 4))

    def _room(self, frame, key: tuple, text: str = "") -> None:
        box = ttk.Frame(frame, height=px(self, PICTURE_HEIGHT))
        box.pack(fill="x", pady=4)
        box.pack_propagate(False)
        room = ttk.Label(box, anchor="center", style="Muted.TLabel", text=text)
        room.pack(fill="both", expand=True)
        self.rooms[key] = room

    def _picture_of(self, a: api.Asset):
        """The creature's picture as the Assets page draws a companion's (an egg is the
        creature it hatches)."""
        drawn = a if a.kind == "companion" else dataclasses.replace(a, kind="companion")
        look = saveindex.looks_of(self.root, [drawn]).get(saveindex.name_key(drawn), {})
        return lambda: pictures.of_asset(self._data(), drawn, look)

    def _pet_tile(self, s: companions.Slot, row: int, column: int) -> None:
        key = ("pet", s.index)
        frame = self._tile(key, row, column)
        # the keyboard chooses it, opens it and shows its menu too
        card_keys(self.rings[key], frame, lambda k=key: self.choose(k),
                  lambda k=key: self.edit(k))
        a = self.pets.get(s.index) if s.filled else None
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self._dot(top, key)
        ttk.Label(top, text=str(s.index + 1), font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        if a is not None:
            ttk.Label(top, text="  " + present.type_name(self._data(), a),
                      style="Muted.TLabel").pack(side="left")
        if s.team is not None:
            ttk.Label(top, text="Team", style="Ok.TLabel").pack(side="right")
        elif s.locked and s.filled:     # loads and plays; locked again once it leaves
            ttk.Label(top, text="Locked slot", style="Warn.TLabel").pack(side="right")
        self._room(frame, key, "Locked" if s.locked else "" if a is not None else "Empty")
        if a is not None:
            ttk.Label(frame, text=self.pet_name(s.index), font=self.app.f["bold"],
                      wraplength=px(self, 150), justify="left").pack(anchor="w")
            self._todo.append((key, self._picture_of(a)))
        for w in (frame, *_inside(frame)):
            w.bind("<Button-1>", lambda e, k=key: self._press(e, k), add="+")
            w.bind("<B1-Motion>", self._motion, add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")
            bind_context(w, lambda e, k=key: self._menu(e, k), add="+")
            w.bind("<Double-1>", lambda e, k=key: self.edit(k), add="+")

    def edit(self, key: tuple) -> None:
        """A double-click on a companion: Edit companion...
        ("opened ... by a double-click"), as its menu offers it."""
        self._drag = None
        itemactions.run_first(self.app, self._groups(key), itemactions.EDIT_COMPANION)

    def _egg_tile(self, e: companions.Egg, row: int, column: int) -> None:
        key = ("egg", e.index)
        frame = self._tile(key, row, column)
        card_keys(self.rings[key], frame, lambda k=key: self.choose(k))
        a = self.egg_assets.get(e.index) if e.filled else None
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self._dot(top, key)
        ttk.Label(top, text=f"Egg {e.index + 1}", font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        if a is not None:
            ttk.Label(top, text="  " + present.type_name(self._data(), a),
                      style="Muted.TLabel").pack(side="left")
        self._room(frame, key, "" if a is not None else "Empty")
        if a is not None:
            ttk.Label(frame, text=self.egg_name(e.index), font=self.app.f["bold"],
                      wraplength=px(self, 150), justify="left").pack(anchor="w")
            room = self._room_free()
            words = hatch_words(e, self._now, room)
            ttk.Label(frame, text=words, wraplength=px(self, 150), justify="left",
                      style="Ok.TLabel" if words == "Ready to hatch" else "Muted.TLabel"
                      ).pack(anchor="w")
            self._todo.append((key, self._picture_of(a)))
        issue = self.issues.get(e.index)
        if issue is not None:
            mark, words = eggcheck.mark_of(issue)
            if issue.kind == eggcheck.NO_RECORD:    # its fix is on the item's row
                words = "An egg item points at this empty record. Fix it on the Assets page."
            ttk.Label(frame, text=f"{mark}: {words}", style="Warn.TLabel",
                      wraplength=px(self, 150), justify="left").pack(anchor="w")
        for w in (frame, *_inside(frame)):
            w.bind("<Button-1>", lambda e, k=key: self.choose(k), add="+")
            bind_context(w, lambda e, k=key: self._menu(e, k), add="+")

    def reading(self) -> bool:
        return getattr(self.app, "current", "") == "companions" and getattr(self, "_left", 0) > 0

    def _draw_next(self, gen: int) -> None:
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
            log.warning("a creature's picture failed", exc_info=True)
            png = None
        room = self.rooms.get(key)
        if room is not None and room.winfo_exists():
            if png:
                try:
                    image = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                    tall = px(self, PICTURE_HEIGHT) - px(self, 8)
                    wide = max(px(self, 60), room_width(room, px(self, 150)))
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

    # --- choosing, dragging and the menus --------------------------------------------------

    def _mark(self, also: tuple | None = None) -> None:
        for key, ring in self.rings.items():
            colour = self.app.p["accent"] if key in (self.chosen_tile, also) \
                else self.app.p["border"]
            try:
                ring.configure(highlightbackground=colour, highlightcolor=colour)
            except tk.TclError:
                pass

    def choose(self, key: tuple | None) -> None:
        self.chosen_tile = key if key in self.rings else None
        self._mark()
        self._states()

    def _press(self, event, key: tuple) -> None:
        self.choose(key)
        self._drag = {"key": key, "x": event.x_root, "y": event.y_root, "moved": False}

    def _tile_at(self, x: int, y: int) -> tuple | None:
        target = self.winfo_containing(x, y)
        if target is None:
            return None
        path = str(target)
        return next((k for k, f in self.frames.items() if k[0] == "pet"
                     and (path == str(f) or path.startswith(str(f) + "."))), None)

    def _motion(self, event) -> None:
        if self._drag is None:
            return
        if not self._drag["moved"] and abs(event.x_root - self._drag["x"]) <= 6 \
                and abs(event.y_root - self._drag["y"]) <= 6:
            return
        self._drag["moved"] = True
        self.configure(cursor="fleur")
        self._mark(self._tile_at(event.x_root, event.y_root))

    def _release(self, event) -> None:
        drag, self._drag = self._drag, None
        self.configure(cursor="")
        self._mark()
        if not drag or not drag["moved"] or drag["key"][0] != "pet":
            return
        source = drag["key"][1]
        if not (0 <= source < len(self.slots) and self.slots[source].filled):
            return                      # an empty or locked slot carries nothing
        target = self._tile_at(event.x_root, event.y_root)
        if target is not None and target != drag["key"]:
            self.move(source, target[1])

    def _copy_of(self, key: tuple | None):
        """The companion or egg ``key`` as the Assets page lists it (what its actions act
        on); None when the saves read do not show it as the page does."""
        if key is None or self.snap is None:
            return None
        kind = "companion" if key[0] == "pet" else "egg"
        a = (self.pets if kind == "companion" else self.egg_assets).get(key[1])
        if a is None:
            return None
        return next((c for c in self.snap.index.copies
                     if c.place == self.shown and c.load != "other"
                     and c.asset.context == self.context and c.asset.kind == kind
                     and c.asset.index == a.index and c.asset.key == a.key), None)

    def _own(self, key: tuple) -> list[itemactions.Action]:
        act = itemactions.Action
        kind, n = key
        if kind == "pet":
            s = self.slots[n] if n is not None and 0 <= n < len(self.slots) else None
            gone = CHOOSE_ONE if s is None else ("" if s.filled else
                                                 LOCKED_EMPTY if s.locked else itemactions.EMPTY)
            # released as the game releases one, with every slot full too (the game's data,
            # it was greyed then)
            return [act(MOVE, lambda: self._move_to(n), gone, True),
                    act(RELEASE, lambda: self.release(n), gone, True),
                    act(UNLOCK, lambda: self.unlock(n), CHOOSE_ONE if s is None else
                        "" if s.locked else NOT_LOCKED, True)]
        e = self.eggs[n] if n is not None and 0 <= n < len(self.eggs) else None
        issue = self.issues.get(n) if e is not None else None
        why = CHOOSE_ONE if e is None else itemactions.EMPTY if not e.filled else \
            NO_ITEM if issue is not None and issue.kind == eggcheck.NO_ITEM else \
            UNKNOWN if issue is not None and issue.kind == eggcheck.UNKNOWN else \
            READY if e.ready_in(self._now) == 0 else ""
        return [act(HATCH, lambda: self.hatch_ready(n), why, True)]

    def _room_free(self) -> bool:
        """Whether the save has a free unlocked companion slot (an egg hatches into one)."""
        return any(not s.filled and not s.locked for s in self.slots)

    def _egg_fixes(self, copy) -> list[itemactions.Action]:
        """What puts the egg's Egg check mark right, as the Assets page offers it
        (the tile's words point at them)."""
        if copy is None:
            return []
        try:
            assets = self.app.page("assets")
            issue = assets.egg_issue(copy)
            return assets.egg_fixes(copy, issue) if issue is not None else []
        except Exception:  # noqa: BLE001 - the fixes are the Assets page's; the menu stands
            log.warning("the egg's fixes could not be offered", exc_info=True)
            return []

    def _groups(self, key: tuple) -> list[list[itemactions.Action]]:
        """The menu of tile ``key`` (``(kind, None)``: the words with none chosen): the page's
        own entries, then the Assets page's for a companion or an egg."""
        kind = "companion" if key[0] == "pet" else "egg"
        copy = self._copy_of(key) if key[1] is not None else None
        filled = key[1] is not None and (self.pets if kind == "companion"
                                         else self.egg_assets).get(key[1]) is not None
        why = CHOOSE_ONE if key[1] is None else itemactions.READING if filled \
            else itemactions.EMPTY
        groups = itemactions.of_asset(self.app, copy, here="companions", kind=kind,
                                      missing="" if copy is not None else why)
        fixes = self._egg_fixes(copy) if kind == "egg" else []
        return itemactions.beside_export(
            [self._own(key)] + ([fixes] if fixes else []) + groups,
            itemactions.import_here(self.app, self.chosen(), game=self.context))

    def menu_entries(self, key: tuple) -> list[tuple[str, object, bool]]:
        read_only = bool(getattr(self.app, "read_only", False))
        return [(a.label, a.command, a.on(read_only)) for group in self._groups(key)
                for a in group]

    def _menu(self, event, key: tuple) -> None:
        self.choose(key)
        menu = getattr(self, "_the_menu", None)
        if menu is None:
            menu = self._the_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        itemactions.fill_menu(menu, self._groups(key),
                              bool(getattr(self.app, "read_only", False)))
        try:
            popup(menu, event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _bar_actions(self) -> list[itemactions.Action]:
        key = self.chosen_tile or (self._bar_kind or "pet", None)
        now = {itemactions.action_key(a.text): a for group in self._groups(key) for a in group}
        return [now.get(itemactions.action_key(text)) or itemactions.Action(text, None,
                                                                             CHOOSE_ONE)
                for group in self._template for text in group]

    def _bar(self, text: str) -> None:
        read_only = bool(getattr(self.app, "read_only", False))
        key = itemactions.action_key(text)
        action = next((a for a in self._bar_actions()
                       if itemactions.action_key(a.text) == key), None)
        if action is not None and action.on(read_only):
            action.command()

    def _states(self) -> None:
        tile = self.chosen_tile
        self._lay_bar(tile[0] if tile is not None else (self._bar_kind or "pet"))
        read_only = bool(getattr(self.app, "read_only", False))
        for b, action in zip(self.bar_buttons, self._bar_actions()):
            if b.cget("text") != action.text:
                b.configure(text=action.text)
            b.state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(b, action.why)
        if tile is None:
            self.what.configure(text="")
        elif tile[0] == "pet":
            self.what.configure(text=f"Companion slot {tile[1] + 1}, "
                                     f"{self.pet_name(tile[1]) or 'empty'}:")
        else:
            self.what.configure(text=f"Egg {tile[1] + 1}, {self.egg_name(tile[1]) or 'empty'}:")
        self.flow.lay_out()

    # --- doing -----------------------------------------------------------------------------

    def _hold(self, build, title: str = "") -> None:
        place = self.shown
        if place is None or not self.can_change():
            return
        actions.run_edit(self.app, place, build, reads=(place,), title=title)

    def move(self, i: int, j: int) -> None:
        held = getattr(self.app, "held", None)
        before = len(getattr(held, "changes", ()) or ())
        ctx = self.context
        self._hold(lambda root: companions.move(root, i, j, ctx, name_of=self.pet_name))
        if len(getattr(held, "changes", ()) or ()) > before:
            self.choose(("pet", j))     # the choice follows the companion

    def _move_to(self, i: int) -> None:
        others = [s for s in self.slots if s.index != i]
        names = [f"Slot {s.index + 1}" + (f": {self.pet_name(s.index)}" if s.filled else
                                          " (locked)" if s.locked else " (empty)")
                 for s in others]
        picked = actions.choose(self.app, self.app, "Move it to which slot? (A companion there "
                                "swaps places with it.)", names, title="Move to slot",
                                ok="Move here")
        if picked is not None:
            self.move(i, others[picked].index)

    def release(self, i: int) -> None:
        ctx = self.context
        self._hold(lambda root: companions.release(root, i, ctx, name_of=self.pet_name),
                   title="Release")

    def unlock(self, i: int) -> None:
        ctx = self.context
        self._hold(lambda root: companions.unlock(root, i, ctx))

    def hatch_ready(self, n: int) -> None:
        ctx = self.context
        self._hold(lambda root: companions.hatch_ready(root, n, ctx, name_of=self.egg_name))
