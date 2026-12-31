"""The Ship slots page (docs/ship-slots-design.md: "Let's build a special tab for
ship slot maintenance ... The page itself shows each slot, and a drawing of the ship in that
slot ... 4 columns and 3 lines ... If there are any orphans, they are listed in the side-panel").

A save, then one of its versions (live with its changes held, or one the Vault keeps); its ship
slots as cards with each ship's picture, name, class and problems (shipslots.py); the designs
no ship uses in a side panel. Fixes, copy and paste act on the live version only, as held
changes; an older version is read-only and copies from. Drag: a side-panel design onto a
corvette links it; a ship onto another slot moves it (swaps with the ship there); Ctrl+drag onto
an empty slot copies it; Alt+drag (Option+drag on a Mac) a corvette onto another copies its
design only. On a Mac, Command+drag is the copy (:func:`widgets.holds`)."""
from __future__ import annotations

import dataclasses
import base64
import contextlib
import functools
import hashlib
import json
import logging
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from nms_save_vault.core import api

from .. import (authentication, clipboard, construction, edits, fabparts, fabship, history,
               pictures, present, saveindex, shiparchive, shipeditor, shipslots, slotflags,
               writer)
from . import messagebox
from . import actions, dots, editship, itemactions, savelist
from .gamechoice import GAMES, PickedGames, game_for
from .waiting import wait_cursor, waits
from .scrolling import Scrolled
from .widgets import (bind_context, FlowBar, card_keys, popup, follow_save, holds, px, types_in,
                      bind_letters, wrap_to)

log = logging.getLogger(__name__)

#: How tall a ship's picture is drawn on its card, in pixels at 100%.
PICTURE_HEIGHT = 140
#: A side-panel design's picture.
THUMB_HEIGHT = PICTURE_HEIGHT     # as big as a card's ship
#: Fitted pictures kept on disk between runs (a few saves' worth).
PICTURES_KEPT = 600
#: The side panel's width, in pixels at 100%.
SIDE_WIDTH = 300
#: Cards in a row (4 columns and 3 lines).
ACROSS = 4
#: What this page pastes.
PASTE_KINDS = frozenset({"ship", "corvette", "corvette-design"})
LIVE = "Live (with your changes)"
#: The bottom bar's buttons, by their words: the card menu holds each of them.
BAR = (("copy", "Copy to clipboard"), ("copy_design", "Copy design only"),
       ("copy_other", "Copy to another save..."), ("copy_live", "Copy to the live slot"),
       ("paste", "Paste..."), ("paste_design", "Paste design only..."))
#: The side panel's buttons, in the order of its designs' menu.
SIDE = ("use", "remove", "copy_side", "put_back")
#: The Starship Archive's last tile while it has room.
DROP_SHIP = "Drop a ship here to archive it"
#: Why Put it back is greyed for a design whose corvette is not known.
MADE_FOR_UNKNOWN = "the slot it was made for is not known"
#: The Starship Archive's buttons, in their order.
ARCHIVE_BUTTONS = ("restore", "delete_archived")
#: The workshop draft's button.
CLEAR_DRAFT = "Clear draft..."

#: A corvette dropped on the Starship Archive: storage offered instead.
CORVETTE_ARCHIVE = "Starship Archive"
CORVETTE_NO_ARCHIVE = "The Starship Archive keeps no corvettes."
CORVETTE_NOT_READ = "the saves read don't show it yet"
#: The draft box's heading, above the draft drawn.
DRAFT_HEADING = "DRAFT"
#: The pictures drawn again at their box's new size on a resize.
REFITTED = ("card", "archived", "draft")


def shrunk(frame) -> None:
    """``frame``, its last child gone, as small as it is empty: Tk keeps the size its children
    asked for (the packer leaves a frame with no child as it was), so an emptied side list stayed
    as tall as its designs and its view scrolled over nothing (the scroll test with the bar a row
    taller). Asking a height of its own once makes it ask anew."""
    try:
        frame.configure(height=1)
        frame.configure(height=0)
    except tk.TclError:
        pass


def _date(stamp: int | None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(stamp)) if stamp else "unknown date"


def draft_words(d, for_words: str = "") -> str:
    """A workshop draft in words: the parts the game shows (the game showed 3 where
    Savecraft said 173), then, when they differ, how many count toward the limit (the game's data:
    the workshop's hidden Auto-Power part counts too, and its build grid up to 7.15)."""
    shown = d.parts if d.shown is None else d.shown
    words = f"{shown:,} parts{for_words}"
    if shown != d.parts:
        words += (f" ({d.parts:,} count toward the limit, with the workshop's own hidden "
                  "parts)")
    return words + "."


#: The background check's first answer: what it found to check (each save's sha256, every
#: save's Vault version ids), not a version checked.
INDEX = object()


@functools.lru_cache(maxsize=1)
def _drawing_code() -> str:
    """What draws the pictures, as a short hash of its source: pictures kept on disk by an
    older drawing are drawn again."""
    h = hashlib.sha1()
    for f in sorted(Path(pictures.__file__).parent.glob("*.py")):
        try:
            h.update(f.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:12]


def _read_kept(folder: Path | None, name: str | None) -> bytes | None:
    """The fitted picture kept on disk as ``name``; None when there is none."""
    if folder is None or name is None:
        return None
    try:
        return (folder / name).read_bytes()
    except OSError:
        return None


def _file_of(s) -> tuple:
    """A live save's data file as last read: its path and time."""
    return (str(s.member.data_path), s.member.data_mtime)


def _sha_of(s, shas: dict) -> str:
    """The sha256 of a live save's data file (its Vault version id), read when ``shas`` does
    not know it; "" when unreadable."""
    at = _file_of(s)
    if at not in shas:
        try:
            shas[at] = slotflags.sha_of(Path(s.member.data_path).read_bytes())
        except OSError:
            return ""
    return shas[at]


def _jobs_for(saves: list, known: dict, shas: dict, vault) -> tuple[list, dict, dict]:
    """What is not checked yet: each live save, then each Vault version of each, with the
    shas found (by file) and every save's version ids (by playthrough). A file is known by its
    sha256, the Vault's version id: what Savecraft wrote was recorded then. Every save's
    versions come from one read of the vault (once per save took seconds)."""
    shas = dict(shas)
    jobs: list[tuple[str, object]] = []
    queued: set[str] = set()
    for s in saves:
        key = _sha_of(s, shas)
        if key and key not in known and key not in queued:
            jobs.append((key, s.member))
            queued.add(key)
    by_pid = history.versions_by_playthrough(vault_root=vault)
    vids: dict[str, set] = {}
    for s in saves:
        pid = api.playthrough_of(s.member)
        if not pid:
            continue
        found = by_pid.get(pid, [])
        vids[pid] = {v.vid for v in found}
        for v in found:
            if v.vid not in known and v.vid not in queued:
                jobs.append((v.vid, v))
                queued.add(v.vid)
    return jobs, shas, vids


def ask_create(app, data, kinds: list) -> tuple | None:
    """Create ship...'s window: Type (every type), Class (the classes the game gives it),
    Fabricate (only for the Fabricator's types, greyed otherwise). (type, class, fabricate),
    or None."""
    from .widgets import centre_over, closes_on_escape
    win = tk.Toplevel(app)
    win.title(messagebox.window_title("Create ship"))
    win.configure(background=app.p["bg"])
    win.transient(app)
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    names = [fabship.label(data, k) or shipeditor._type_words(data, k) for k in kinds]
    ttk.Label(frm, text="Type").grid(row=0, column=0, sticky="w", pady=2)
    type_box = ttk.Combobox(frm, state="readonly", width=24, values=names)
    type_box.grid(row=0, column=1, sticky="w", padx=8, pady=2)
    type_box.current(0)
    ttk.Label(frm, text="Class").grid(row=1, column=0, sticky="w", pady=2)
    class_box = ttk.Combobox(frm, state="readonly", width=10)
    class_box.grid(row=1, column=1, sticky="w", padx=8, pady=2)
    fab = tk.BooleanVar(win, value=True)
    fab_box = ttk.Checkbutton(frm, text="Fabricate (random parts)", variable=fab)
    fab_box.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
    note = ttk.Label(frm, style="Muted.TLabel", wraplength=360, justify="left")
    note.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
    win.parts = {"type": type_box, "class": class_box, "fabricate": fab_box, "fab_var": fab,
                 "note": note}
    state = {"classes": []}

    def follow(_e=None) -> None:
        kind = kinds[type_box.current()]
        classes = fabship.classes_of(data, kind) or list("CBAS")
        state["classes"] = classes
        keep = class_box.get()
        class_box.configure(values=[f"{c} class" for c in classes])
        class_box.current(classes.index(keep[:1]) if keep[:1] in classes else len(classes) - 1)
        can = bool(fabparts.slots_of(data, kind))
        fab_box.state(["!disabled"] if can else ["disabled"])
        note.configure(text="")
    type_box.bind("<<ComboboxSelected>>", follow)
    follow()
    picked: dict = {}

    def create() -> None:
        kind = kinds[type_box.current()]
        cls = state["classes"][class_box.current()]
        picked["it"] = (kind, cls, bool(fab.get()) and bool(fabparts.slots_of(data, kind)))
        win.destroy()
    buttons = ttk.Frame(frm)
    buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
    ok = ttk.Button(buttons, text="Create", style="Accent.TButton", command=create)
    ok.pack(side="right")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=6)
    win.parts["create"] = ok
    closes_on_escape(win)
    centre_over(win, app)
    win.grab_set()
    win.wait_window()
    return picked.get("it")


class ShipSlotsPage(ttk.Frame):
    paste_kinds = PASTE_KINDS

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.versions: list[history.Version] = []
        self.root: dict | None = None
        # the game shown: the main game or the expedition (GAMES); of a save with both, the
        # one picked for it (_games), else the one the game loads
        self.context = "base"
        self._games = PickedGames(app, "shipslots")    # kept for the next start
        self.slots: shipslots.Slots | None = None
        # the save's Starship Archive, and the archived ship chosen there (its place)
        self.archive: shiparchive.Archive | None = None
        self.archived: int | None = None
        self.archive_cards: dict[int, ttk.Frame] = {}   # the archived ships, by place
        self.archive_drop: tk.Frame | None = None       # its "drop here" tile, while room
        # each card's dot of a change held ("no red dot on the new
        # archive slot and no red dot on the now empty slot"), set in place: a card is never
        # made again for it
        self.card_dots: dict[int, ttk.Label] = {}
        self.archived_dots: dict[int, ttk.Label] = {}
        self.archive_rings: dict[int, tk.Frame] = {}
        self._archive_shown: tuple | None = None         # what the archive's cards show
        self.selected: int | None = None        # the card chosen
        self.design: int | None = None          # the side-panel design chosen (its place)
        self.cards: dict[int, ttk.Frame] = {}
        self.rings: dict[int, tk.Frame] = {}    # the ring round each card (the chosen: accent)
        self._fixes_of: dict[int, list] = {}    # each card's Put it back
        self._card_sigs: dict[int, tuple] = {}  # what each card shows (_card_sig)
        self._side_shown: tuple | None = None   # what the side panel shows (_side_sig)
        self.side_rings: dict[int, tk.Frame] = {}
        self.line_labels: dict[int, list] = {}  # each card's problem lines, wrapped to it
        self.rows: dict[int, ttk.Frame] = {}    # side-panel designs by place
        self.buttons: dict[str, ttk.Button] = {}
        # a button for every entry of a card's menu, in its order
        self.card_buttons: list[ttk.Button] = []
        self.fixes: list[ttk.Button] = []       # every Put it back
        # the picture each card or design shows, kept alive while shown (a
        # list of every picture drawn only grew, by six a resize)
        self.images: dict[tuple, tk.PhotoImage] = {}
        self.flags: dict[str, bool] = slotflags.load(getattr(app, "cache_dir", None))
        self._shas: dict[tuple, str] = {}       # a live file's (path, time) -> its sha256
        self._vids: dict[str, set] = {}         # a playthrough -> its Vault versions' ids
        self._found: queue.Queue = queue.Queue()
        self._scanning = False
        self._busy_until = 0.0                  # the check waits until then (hold_check)
        self._gen = 0
        self._job: str | None = None
        self._drag: dict | None = None
        self._shown: tuple | None = None        # the state the page last read (_state)
        self._read_for: tuple | None = None     # the save and version last read
        self._shown_vid: str | None = None      # that version's id in the vault (None: live)
        self._drawn: list[tuple] = []           # the cards' pictures: refitted on a resize
        self._pending: dict[int, tuple] = {}    # pictures asked for, not shown yet, by room
        self._resize_job: str | None = None
        self._fitted: dict[tuple, tk.PhotoImage] = {}   # (png's hash, box): drawn already
        self._by_sig: dict[tuple, tk.PhotoImage] = {}   # (what it is of, box): drawn already
        self._ghost: tk.Toplevel | None = None  # what a drag carries, under the mouse
        self.pictures: dict[tuple, tk.PhotoImage] = {}  # ("card", slot) / ("design", at)
        self._build()
        board = getattr(app, "clipboard", None)
        if board is not None:
            board.listen(self._clip_changed)
        self.bind("<Destroy>", lambda e: self._stop() if e.widget is self else None, add="+")
        # Del on a design chosen in the side panel: Remove..., which asks first; on a card,
        # nothing
        for seq in ("<Delete>", "<KP_Delete>"):
            self.app.bind_all(seq, self.key_delete, add="+")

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
        ttk.Label(head, text="Ship slots", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the 12 ship slots of a save, and its corvettes' designs",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=40)
        self.save_box.pack(side="left", padx=(4, 12))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        ttk.Label(top, text="Version:").pack(side="left")
        self.version_box = ttk.Combobox(top, state="disabled", width=40)
        self.version_box.pack(side="left", padx=(4, 12))
        # another version is a step Back returns from (need 29); the one shown
        # picked again is none
        self.version_box.bind("<<ComboboxSelected>>", lambda e: self._version_picked())
        self.game_note = ttk.Label(top, style="Muted.TLabel")    # said for an expedition
        self.game_note.pack(side="left", padx=(0, 12))
        # a save with a main game and an expedition: which one is shown (packed then)
        self.game_label = ttk.Label(top, text="Game:")
        self.game_box = ttk.Combobox(top, state="readonly", width=12, values=list(GAMES.values()))
        self.game_box.bind("<<ComboboxSelected>>", lambda e: self._game_picked())
        ttk.Label(top, text="(!) = a corvette problem in this save; (!) backups = only in its "
                            "backups (pick one in Version)",
                  style="Muted.TLabel").pack(side="left")
        # its save list's platforms and order, its own ("Each
        # page should have its own stored state")
        self.filter = savelist.SaveFilter(self.app, "shipslots", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        bottom = ttk.Frame(self, padding=(0, 6, 0, 0))
        bottom.pack(side="bottom", fill="x")
        line = ttk.Frame(bottom)
        line.pack(fill="x")
        self.what = ttk.Label(line, font=self.app.f["bold"])
        self.what.pack(side="left", padx=(0, 10))
        self.note = ttk.Label(line, style="Muted.TLabel")
        self.note.pack(side="left", padx=(6, 0))
        # a button for every entry of a ship card's menu, in its order and words, greyed and
        # enabled with it ("buttons for every right-click action on Ship slots,
        # greyed and enabled together with the menu items"), in as many rows as
        # the window's width needs
        self.flow = FlowBar(bottom)
        self.flow.pack(fill="x", pady=(4, 0))
        keys = {text: key for key, text in BAR}
        self._template = self._card_template()
        for n, group in enumerate(self._template):
            for i, text in enumerate(group):
                b = ttk.Button(self.flow, text=text, command=lambda t=text: self._card_button(t))
                self.flow.add(b, group=n > 0 and i == 0)
                self.card_buttons.append(b)
                if text in keys:
                    self.buttons[keys[text]] = b
        # the cards beside the side panel, a line between them to drag (need 30:
        # "other places that could use a drag line"): the cards take what the
        # window gains
        self.body = body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        # the cards and the side list scroll when they do not fit (It should.)
        self.grid_view = Scrolled(body, self.app)
        body.add(self.grid_view, weight=1)
        self.grid_frame = self.grid_view.inner
        # the cards' lines wrap at a card's width (Why does the text only
        # occupy the left half side of the box?): taken from the grid's view, which the window
        # sizes, never from a card, which its lines size (that would feed back)
        self._cell = 0
        self.grid_view.canvas.bind("<Configure>", self._grid_resized, add="+")
        # Ctrl+C and Ctrl+V while this page shows (a text box keeps its own)
        bind_letters(self, self.app.bind_all, {
            "<Control-c>": self.key_copy, "<Control-C>": self.key_copy,
            "<Control-v>": self.key_paste, "<Control-V>": self.key_paste})
        self.side = ttk.Frame(body, padding=(10, 0, 0, 0), width=px(self, SIDE_WIDTH))
        body.add(self.side, weight=0)
        self.side.pack_propagate(False)
        # the corvette workshop's draft, above the designs, shown while the save has one (need
        # 50: "What can we do to help users see that they have such parts?")
        self.draft_box = ttk.Frame(self.side, padding=(0, 0, 0, 10))
        # a big heading, then the draft drawn (Can we render the draft in the
        # box on the right, with a big heading 'DRAFT'?), then its words and Clear draft...
        head = ttk.Frame(self.draft_box)
        head.pack(fill="x")
        self.draft_title = ttk.Label(head, text=DRAFT_HEADING, font=self.app.f["title"])
        self.draft_title.pack(side="left")
        ttk.Label(head, text="  corvette workshop", style="Muted.TLabel").pack(
            side="left", anchor="s", pady=(0, 3))
        # one picture a draft, drawn away from the window as the designs below are
        self.draft_pics = ttk.Frame(self.draft_box)
        self.draft_pics.pack(fill="x")
        self.draft_rooms: dict[int, ttk.Label] = {}     # each draft's picture, by its place
        self._drafts_shown: tuple | None = None         # what they show (_draft_pictures)
        self.draft_note = ttk.Label(self.draft_box, style="Warn.TLabel", wraplength=px(self, 280),
                                    justify="left")
        self.draft_note.pack(anchor="w")
        # its parts back into the Corvette Workshop Cache, then the draft removed, as the game's
        # Start fresh design does
        self.clear_draft_btn = ttk.Button(self.draft_box, text=CLEAR_DRAFT,
                                          command=self.clear_draft)
        self.clear_draft_btn.pack(anchor="w", pady=(4, 0))
        self.side_title = ttk.Label(self.side, text="Designs no ship uses", font=self.app.f["bold"])
        self.side_title.pack(anchor="w")
        self.side_note = ttk.Label(self.side, style="Muted.TLabel", wraplength=px(self, 280),
                                   justify="left")
        self.side_note.pack(anchor="w")
        self.side_view = Scrolled(self.side, self.app)
        self.side_view.pack(fill="both", expand=True, pady=(6, 0))
        self.side_list = self.side_view.inner
        # the panel wider by the scrollbar's room: each design is as wide as before
        self.side.configure(width=px(self, SIDE_WIDTH) + self.side_view.gutter)
        # its words, its designs' pictures and its buttons follow its width once its line is
        # dragged; never narrower than its buttons
        self._side_px = 0
        for words in (self.draft_note, self.side_note):
            wrap_to(words, self.side, pad=px(self, 30) + self.side_view.gutter,
                    floor=px(self, 120))
        self.side.bind("<Configure>", self._side_resized, add="+")
        # shown only while the panel lists designs: they act on one (I don't
        # see them ever becoming active)
        self.side_bar = sb = ttk.Frame(self.side)
        # two rows: three buttons in one are wider than the panel ("what
        # is this on the bottom right?" - Copy to clipboard was cut off)
        for key, text, command, row, col, span in (
                ("use", "Use for slot...", self.use_for_slot, 0, 0, 1),
                ("remove", "Remove...", self.remove_design, 0, 1, 1),
                ("copy_side", "Copy design to clipboard", self.copy_design_chosen, 1, 0, 2),
                # onto the corvette it was made for
                ("put_back", "Put it back", self.put_back_chosen, 2, 0, 2)):
            b = ttk.Button(sb, text=text, command=command)
            b.grid(row=row, column=col, columnspan=span, sticky="ew", padx=(0, 6), pady=(4, 0))
            self.buttons[key] = b
        sb.columnconfigure((0, 1), weight=1, uniform="side")
        # the save's Starship Archive, the freighter's cold storage for ships: below the 12
        # slots, its ships as cards ("Ships cold-storage (freighter)").
        # Its heading stays while its cards are made again.
        self.archive_head = head = ttk.Frame(self.grid_frame, padding=(4, 16, 4, 2))
        line = ttk.Frame(head)
        line.pack(fill="x")
        self.archive_title = ttk.Label(line, text="Starship Archive", font=self.app.f["bold"])
        self.archive_title.pack(side="left")
        for key, text, command in (("delete_archived", "Delete...", self.delete_archived),
                                   ("restore", "Restore to a slot", self.restore_archived)):
            b = ttk.Button(line, text=text, command=command)
            b.pack(side="right", padx=(6, 0))
            self.buttons[key] = b
        self.archive_note = ttk.Label(head, style="Muted.TLabel", justify="left", text=(
            "Ships kept at the freighter's fleet terminal. Drag a ship here to archive it (the "
            "game empties its inventory and cargo; its technology stays), or an archived ship "
            "onto an empty slot."))
        self.archive_note.pack(anchor="w", fill="x")
        wrap_to(self.archive_note, self.grid_frame, pad=px(self, 30), floor=px(self, 200))

    # --- saves and versions ----------------------------------------------------------------

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
            self.on_snapshot(self.snap)

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        # a write of Savecraft's recorded its saves before and after (slotflags.record_places)
        self.flags.update(slotflags.load(getattr(self.app, "cache_dir", None)))
        keep = self.chosen()
        self.saves = self.filter.shown(snap.live.saves)
        self._label_saves()
        at = next((i for i, s in enumerate(self.saves) if keep is not None and s.place == keep), 0)
        if self.saves:
            self.save_box.current(at)
        else:
            self.save_box.set("")
        # the save picked last: at start, the one kept at the last close
        follow_save(self.app, self.saves, self.save_box, self.chosen(),
                    in_view=self.app.current == "shipslots")
        if self.winfo_ismapped():
            self._save_chosen()
            self._scan()                # shown before the saves were read (the first page)

    def _state(self) -> tuple:
        """What the page shows depends on: the save, the version, the snapshot read and the
        changes held. The same on coming back: nothing is read or drawn again (even switching to
        setting and back to ship slots causes a long clear and
        redraw of all images)."""
        held = getattr(self.app, "held", None)
        changes = tuple(id(c) for c in getattr(held, "changes", ()) or ())
        return (self.chosen(), self.version_box.current(), id(self.snap), changes,
                bool(getattr(self.app, "read_only", False)))

    def on_show(self) -> None:
        if follow_save(self.app, self.saves, self.save_box, self.chosen()):
            self._label_saves()
        if self.slots is None or self._shown != self._state():
            self._save_chosen()
        self._scan()

    def _read_place(self):
        """The save whose cards are shown (read last), None before any."""
        return self._read_for[0] if self._read_for else None

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        if self.chosen() != self._read_place():
            self.app.step()             # another save: a step Back returns from (need 29)
        self.app.pick_save(self.chosen())
        self._save_chosen()

    def _version_picked(self) -> None:
        if actions.after_write(self.app, self._version_picked):
            return                      # read once the change being written ends
        if not self._read_for or self.version_box.current() != self._read_for[1]:
            self.app.step()
        self.read()

    def _game_picked(self) -> None:
        """The main game or the expedition of the save shown: a step Back returns from."""
        if actions.after_write(self.app, self._game_picked):
            return                      # read once the change being written ends
        place = self._read_place()
        game = next((k for k, v in GAMES.items() if v == self.game_box.get()), None)
        if place is None or game is None or game == self.context:
            return
        self.app.step()
        self._games[place] = game
        self.selected, self.design, self.archived = None, None, None
        self.read()

    def _game_for(self, place, root: dict) -> str:
        """The game of ``root`` to show: of a save with both, the one picked for it, else the
        one the game loads; else the one it has (edits.game_of)."""
        return game_for(self._games, place, root)

    def _show_games(self, both: bool) -> None:
        """The Game choice, shown for a save with a main game and an expedition."""
        if both:
            if not self.game_box.winfo_manager():
                self.game_label.pack(side="left", before=self.game_note)
                self.game_box.pack(side="left", padx=(4, 12), before=self.game_note)
            self.game_box.set(GAMES[self.context])
        elif self.game_box.winfo_manager():
            self.game_label.pack_forget()
            self.game_box.pack_forget()

    def view(self) -> tuple:
        """What Back returns to (need 29): the save and the version shown, the
        card and the side panel's design chosen."""
        place = self._read_for[0] if self._read_for else None
        return (place, self._shown_vid, self.selected, self.design, self.context)

    def restore(self, view: tuple) -> None:
        place, vid, slot, design, *game = view
        if place is not None:
            self.show_origin(place, vid, slot, design, None, *game)

    def on_held(self) -> None:
        if self.winfo_ismapped() and self.live():
            self.read()

    def on_read_only(self) -> None:
        self._states()

    def chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    def _chosen_save(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i] if 0 <= i < len(self.saves) else None

    def live(self) -> bool:
        return self.version_box.current() <= 0

    def _live_key(self, s, read: bool = False) -> str:
        """The sha256 of a live save's data file (its Vault version id), "" when unreadable or,
        unless ``read``, not known yet: the window never reads a save file for it, the
        background check does (on open, loading the ship images took 6-7
        seconds)."""
        return _sha_of(s, self._shas) if read else self._shas.get(_file_of(s), "")

    def _versions_of(self, s) -> list[history.Version]:
        pid = api.playthrough_of(s.member)
        if not pid:
            return []
        found = history.versions(pid, vault_root=self.app.vault_root)
        self._vids[pid] = {v.vid for v in found}
        return found

    def _save_flag(self, s) -> str:
        """The save's mark: "(!)" when its live save has a corvette problem, "(!) backups" when
        only Vault versions of it have one (make it '(!) backups'), else ""."""
        if self.flags.get(self._live_key(s)):
            return "(!)"
        pid = api.playthrough_of(s.member)
        if pid and any(self.flags.get(v) for v in self._vids.get(pid, ())):
            return "(!) backups"
        return ""

    def _label_saves(self) -> None:
        snap = self.snap
        if snap is None:
            return
        labels = [snap.picker_label_of(s)
                  + (f"  {mark}" if (mark := self._save_flag(s)) else "") for s in self.saves]
        at = self.save_box.current()
        self.save_box.configure(values=labels)
        if 0 <= at < len(labels):
            self.save_box.set(labels[at])

    @waits                               # the vault's versions of the save listed
    def _save_chosen(self) -> None:
        s = self._chosen_save()
        self.versions = []
        if s is not None:
            self.versions = self._versions_of(s)
        self._label_versions(0)
        self.version_box.configure(state="readonly" if s is not None else "disabled")
        self.read()

    @staticmethod
    def _version_key(v: history.Version) -> str:
        return v.vid

    def _label_versions(self, at: int | None = None) -> None:
        keep = self.version_box.current() if at is None else at
        labels = [LIVE] + [
            time.strftime("%Y-%m-%d %H:%M", time.localtime(v.saved_at)) + f"  {v.name}"
            + ("  (!)" if self.flags.get(self._version_key(v)) else "") for v in self.versions]
        self.version_box.configure(values=labels)
        self.version_box.current(keep if 0 <= keep < len(labels) else 0)

    # --- the "(!)": every save's versions, checked away from the window ---------------------

    def _save_flags(self) -> None:
        slotflags.record(getattr(self.app, "cache_dir", None), self.flags)

    def _jobs(self) -> list[tuple[str, object]]:
        """What is not checked yet (:func:`_jobs_for`), here; what it learnt kept."""
        jobs, shas, vids = _jobs_for(list(self.saves), dict(self.flags), dict(self._shas),
                                     self.app.vault_root)
        self._shas.update(shas)
        self._vids.update(vids)
        return jobs

    @staticmethod
    def _check(what: object, vault) -> bool:
        if isinstance(what, history.Version):
            root = history.read_root(what, vault_root=vault)
        else:
            root = api.read_member(what).root
        return shipslots.has_problems(root)

    def scan_now(self) -> None:
        """Check everything not checked yet, here (the tests; the window uses :meth:`_scan`)."""
        for key, what in self._jobs():
            try:
                self.flags[key] = self._check(what, self.app.vault_root)
            except Exception:  # noqa: BLE001 - not read now: checked again next time
                log.info("a save version could not be checked", exc_info=True)
        self._flagged()

    def _scan(self) -> None:
        """Check, away from the window, what is not checked yet: what that is (each save's
        sha256, every save's Vault versions) is found there too (starting on
        this page froze the window 4 s while it was found here)."""
        if self._scanning or not self.saves:
            return
        self._scanning = True
        saves, known, shas = list(self.saves), dict(self.flags), dict(self._shas)
        vault = self.app.vault_root

        def work() -> None:
            try:
                while getattr(self.app, "working", False):     # it reads every live save
                    time.sleep(0.1)
                jobs, found_shas, vids = _jobs_for(saves, known, shas, vault)
                self._found.put((INDEX, found_shas, vids))
                for key, what in jobs:
                    self._wait_quiet()          # the page's reads and pictures come first
                    try:
                        self._found.put((key, self._check(what, vault)))
                    except Exception:  # noqa: BLE001 - not read now: checked again next time
                        pass
            except Exception:  # noqa: BLE001 - checked again when next shown
                log.info("the ship slots check could not list the saves", exc_info=True)
            finally:
                self._found.put(None)
        threading.Thread(target=work, daemon=True, name="ship-slots-scan").start()
        self.app.after(200, self._collect)

    def _collect(self) -> None:
        done, got = False, False
        try:
            while True:
                item = self._found.get_nowait()
                if item is None:
                    done = True
                    break
                if item[0] is INDEX:                # what the check found to check
                    self._shas.update(item[1])
                    self._vids.update(item[2])
                else:
                    self.flags[item[0]] = item[1]
                got = True
        except queue.Empty:
            pass
        # every answer is kept as it comes: closing Savecraft before the check ends keeps what
        # it found, and the next start checks only the rest
        if got or done:
            self._flagged()
        if done:
            self._scanning = False
        elif self.winfo_exists():
            self.app.after(300, self._collect)

    def _flagged(self) -> None:
        self._save_flags()
        self._label_saves()
        self._label_versions()

    # --- reading the version shown ---------------------------------------------------------

    def hold_check(self, seconds: float) -> None:
        """Hold the background check for ``seconds`` from now (About 8-9
        seconds between ships showing): reading a whole Vault version holds Python's lock for a
        second at a time, so the check steps aside while the page reads a save or draws."""
        self._busy_until = max(self._busy_until, time.monotonic() + seconds)

    def _quiet(self):
        """Hold the window's background read while this page draws (waiting.Quiet)."""
        quiet = getattr(self.app, "quiet", None)
        return quiet.held() if quiet is not None else contextlib.nullcontext()

    def _wait_quiet(self) -> None:
        """In the check's thread: wait while the page is busy (:meth:`hold_check`) or a change
        is being written (on Windows a save open for reading cannot be
        replaced, so a read then could make the write fail)."""
        while time.monotonic() < self._busy_until or getattr(self.app, "working", False):
            time.sleep(0.1)

    def read(self) -> None:
        self.hold_check(2.0)            # the save read, then its pictures, before the check
        s = self._chosen_save()
        # the choice stays while the same save and version are shown (a change held, applied)
        shown = (s.place if s is not None else None, self.version_box.current())
        if shown != self._read_for:
            self.selected, self.design, self.archived = None, None, None
            # another save or version is seen from its top (one after
            # scrolling down to an archive "became empty")
            self.grid_view.canvas.yview_moveto(0.0)
            self.side_view.canvas.yview_moveto(0.0)
        self._read_for = shown
        if s is None:
            self.root, self.slots, self.archive = None, None, None
            self._show_games(False)
            self.fill("No save is here.")
            return
        at = self.version_box.current()
        self._shown_vid = self.versions[at - 1].vid if 0 < at <= len(self.versions) else None
        store, vault = self.app.held, self.app.vault_root     # read here, never on the work's thread
        try:
            if at <= 0:
                self.root = actions.busy(self.app, "Reading the save...",
                                         lambda: writer.root_seen(store, s.place))
            else:
                v = self.versions[at - 1]
                self.root = actions.busy(self.app, "Reading that version from the Vault...",
                                         lambda: history.read_root(v, vault_root=vault))
            self.context = self._game_for(s.place, self.root)
            both = len(api.contexts_of(self.root)[1]) > 1
            self.game_note.configure(text="" if self.context == "base" or both
                                     else edits.GAME_WORDS[self.context])
            self._show_games(both)
            self.slots = shipslots.slots_of(self.root, self.context)
            self.archive = shiparchive.archive_of(self.root, self.context)
            self._shown = self._state()
        except (OSError, ValueError, api.SaveDecodeError, api.StoreError,
                edits.EditError) as exc:
            log.warning("ship slots: the save could not be read: %s", type(exc).__name__)
            self.root, self.slots, self.archive = None, None, None
            self._show_games(False)
            self.fill(f"That save cannot be read now: {actions.why(exc)}")
            return
        if at <= 0 and not self.app.held.holds(s.place):       # as on disk: its answer
            key = self._live_key(s, read=True)          # the one save shown
            problems = shipslots.has_problems(self.root)
            if key and self.flags.get(key) != problems:
                self.flags[key] = problems
                self._flagged()
        self.fill()

    # --- the cards -------------------------------------------------------------------------

    def ship_name(self, card: shipslots.Card) -> str:
        data = self.snap.data if self.snap is not None else None
        if card.asset is None:
            return ""
        return present.version_name(card.asset, None, data) or f"Slot {card.slot + 1}"

    def _kind(self, card: shipslots.Card) -> str:
        data = self.snap.data if self.snap is not None else None
        if card.asset is None:
            return ""
        kind = "Corvette" if card.corvette else present.type_name(data, card.asset)
        return f"{kind} · {card.asset.cls}" if card.asset.cls else kind

    def _designs(self) -> list[shipslots.Design]:
        s = self.slots
        return [] if s is None else list(s.orphans) + [d for c in s.cards for d in c.designs]

    def _own_elsewhere(self, slot: int) -> shipslots.Design | None:
        """A design made for the corvette in ``slot`` that names another slot: Put it back."""
        return next((d for d in self._designs() if d.made_for == slot and d.slot != slot), None)

    def lines(self, card: shipslots.Card) -> list[tuple[str, str]]:
        """What a card says under its name: (tone, text), tone "danger", "warn" or "ok"."""
        out: list[tuple[str, str]] = []
        s = self.slots
        own = self._own_elsewhere(card.slot) if card.corvette else None
        if card.corvette and not card.designs:
            out.append(("danger", "Design not linked: the game won't offer it"))
        if card.designs and card.designs[0].temporary:
            out.append(("warn", f"Shows the game's temporary layout ({card.designs[0].parts} "
                                "parts)"))
        if len(card.designs) > 1:
            out.append(("danger", f"Two designs: the game uses the first ({card.designs[0].parts} "
                                  "parts)"))
        if own is not None:
            where = ("in the side panel" if own in s.orphans else f"on slot {own.slot + 1}")
            mine = "Its design" if not card.designs else "Its own design"
            out.append(("warn", f"{mine} ({own.parts} parts) is {where}"))
        for d in ([] if card.corvette else [d for d in s.orphans if d.slot == card.slot]):
            # whose it is, when known (say "the design on the right panel is
            # incorrectly linked to it")
            here = f"The {d.parts}-part design in the side panel is linked to this slot"
            if d.made_for is not None:
                owner = self.ship_name(s.cards[d.made_for])
                out.append(("warn", f"{here} by mistake: it belongs to slot {d.made_for + 1}"
                                    + (f", {owner}" if owner else "")))
            elif card.asset is None:
                out.append(("warn", f"{here}: a corvette put here gets it"))
            else:
                out.append(("warn", f"{here}: the game ignores it"))
        # a ship whose look holds Fabricator parts left behind: not authenticated
        # ("Mark + per-ship action")
        if card.asset is not None and self.root is not None and authentication.lost_in(
                self.root, self.context, card.slot, self._data()):
            out.append(("warn", authentication.CARD_LINE))
        if self.live() and card.asset is not None and card.corvette:
            why = shipslots.refusal(self.root, card.slot, self.context)
            if why:
                out.append(("warn", why.split(":")[0]))
        if s.primary == card.slot and card.asset is not None:
            out.append(("ok", "You fly this ship"))
        return out

    def _card_sig(self, card: shipslots.Card) -> tuple:
        """What a card shows: the same, and it is kept as it is (a flicker of
        the entire set): its ship (name, class, model, look), its designs and their parts, its
        lines."""
        a = card.asset
        look = ""
        if a is not None and self.root is not None:
            look = json.dumps(saveindex.looks_of(self.root, [a]).get(saveindex.name_key(a), {}),
                              sort_keys=True, default=str)
        return (a and (a.key, a.name, a.cls, a.model, a.kind), look, card.corvette,
                tuple((d.at, d.parts, d.made, self._objects_sig(d.at)) for d in card.designs),
                tuple(self.lines(card)), self.ship_name(card), self._kind(card),
                getattr(card.corvette and self._own_elsewhere(card.slot), "at", None))

    def _objects_sig(self, at: int) -> str:
        return hashlib.sha1(json.dumps(self._objects(at), sort_keys=True,
                                       default=str).encode("utf-8")).hexdigest()

    def _side_sig(self) -> tuple:
        s = self.slots
        if s is None:
            return ()
        return tuple((d.at, d.slot, d.parts, d.made, d.made_for, d.aside, self._objects_sig(d.at),
                      d.made_for is not None and self.ship_name(s.cards[d.made_for]))
                     for d in s.orphans)

    @waits                               # every design and card again
    def fill(self, note: str = "") -> None:
        """Show the slots read: a card that shows the same as before stays as it is; only the
        ones that changed are made again, in their place (no flicker of the whole set)."""
        self._stop()
        self._gen += 1
        self.note.configure(text=note)
        s = self.slots
        if s is None:
            for w in self.grid_frame.winfo_children() + self.side_list.winfo_children():
                if w is not self.archive_head:
                    w.destroy()
            self.archive_rings, self.archive_cards, self._archive_shown = {}, {}, None
            self.archive_drop = None
            self.cards, self.rows, self.rings, self.side_rings = {}, {}, {}, {}
            self._fixes_of, self._card_sigs, self._side_shown = {}, {}, None
            self.pictures, self.line_labels, self.images = {}, {}, {}
            self._pending = {}
            shrunk(self.side_list)
            self._draft_pictures()
            self._side_text()
            self._archive_fill()
            self._dots()
            self._states()
            return
        for c in range(ACROSS):
            self.grid_frame.columnconfigure(c, weight=1, uniform="card")
        draw: list[tuple] = []
        wanted = {c.slot for c in s.cards}
        for slot in [n for n in self.cards if n not in wanted]:
            self._drop_card(slot)
        for card in s.cards:
            sig = self._card_sig(card)
            if self._card_sigs.get(card.slot) == sig and card.slot in self.cards:
                continue                        # shows the same: kept
            old = self.rings.get(card.slot)
            draw += self._card(card)            # made in its place, over the old one
            if old is not None:
                old.destroy()
            self._card_sigs[card.slot] = sig
        side = self._side_sig()
        if side != self._side_shown:
            for w in self.side_list.winfo_children():
                w.destroy()
            self.rows, self.side_rings = {}, {}
            self.pictures = {k: v for k, v in self.pictures.items() if k[0] != "design"}
            for d in s.orphans:
                draw += self._row(d)
            if not s.orphans:
                shrunk(self.side_list)
            self._side_shown = side
        draw += self._draft_pictures()
        self.fixes = [b for slot in sorted(self._fixes_of) for b in self._fixes_of[slot]]
        was = getattr(self, "_design_was", None)
        if self.design is not None and was is not None and self._design_id(self.design) != was:
            # the places shifted (a removal before it): the same design, where it is now, or
            # none
            self.design = next((d.at for d in s.orphans if self._design_id(d.at) == was), None)
        if self.design is not None and self.design not in self.rows:
            self.design = None
        if self.selected is not None and self.selected not in self.cards:
            self.selected = None
        self._mark(self.rings, {self.selected})
        self._mark(self.side_rings, {self.design})
        self._side_text()
        draw += self._archive_fill()
        self._mark(self.archive_rings, {self.archived})
        self._dots()
        self._states()
        # a picture drawn before (the same picture in the same box) comes back with its card at
        # once; only new ones are drawn after, one at a time (the display
        # likes to clear and re-draw ... more of a blink)
        # the pictures a refill stopped before they came: their cards and designs were kept as
        # they were, so they are asked for again (the background read landed
        # while they were drawn, and the drawing "stopped in the middle", 5 of 12 shown)
        draw += [d for d in self._pending.values() if d[2].winfo_exists()]
        self._pending = {}
        # the cards', the archived ships' and the drafts' pictures, refitted on a resize (a
        # draft's follows the side panel's width as its line is dragged)
        made = {self._drawn_key(d) for d in draw if d[0] in REFITTED}
        self._drawn = [d for d in self._drawn
                       if d[2].winfo_exists() and self._drawn_key(d) not in made] \
            + [d for d in draw if d[0] in REFITTED]
        later = [d for d in draw if not self._from_memory(*d)]
        self._draw_later(later)

    #: The ring round a card: 3 px, the accent colour when chosen ("The thick
    #: blue rectangle is barely 1 or 2 pixels ... In the inventories, it's easy to see"; there
    #: a 3 px accent box).
    RING = 3

    def _ring(self, parent) -> tk.Frame:
        return tk.Frame(parent, borderwidth=0, highlightthickness=px(self, self.RING),
                        highlightbackground=self.app.p["border"],
                        highlightcolor=self.app.p["border"], background=self.app.p["bg"])

    def _mark(self, rings: dict, chosen: set) -> None:
        for key, ring in rings.items():
            colour = self.app.p["accent"] if key in chosen else self.app.p["border"]
            try:
                ring.configure(highlightbackground=colour, highlightcolor=colour)
            except tk.TclError:
                pass

    def _drop_card(self, slot: int) -> None:
        ring = self.rings.pop(slot, None)
        if ring is not None:
            ring.destroy()
        for d in (self.cards, self._fixes_of, self._card_sigs, self.line_labels):
            d.pop(slot, None)

    def _card(self, card: shipslots.Card) -> list[tuple]:
        ring = self._ring(self.grid_frame)
        ring.grid(row=card.slot // ACROSS, column=card.slot % ACROSS, padx=4, pady=4,
                  sticky="nsew")
        self._fixes_of[card.slot] = []
        self.pictures.pop(("card", card.slot), None)
        frame = ttk.Frame(ring, padding=6)
        frame.pack(fill="both", expand=True)
        self.rings[card.slot] = ring
        self.cards[card.slot] = frame
        # the keyboard chooses it, opens it and shows its menu too
        card_keys(ring, frame, lambda n=card.slot: self.select(n),
                  lambda n=card.slot: self._open_card(n))
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self.card_dots[card.slot] = dot = ttk.Label(top)
        dot.pack(side="left", padx=(0, 4))
        ttk.Label(top, text=str(card.slot + 1), font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        ttk.Label(top, text="  " + self._kind(card), style="Muted.TLabel").pack(side="left")
        if card.corvette:
            note = ttk.Label(top, text="May be inaccurate", style="Danger.TLabel")
            note.pack(side="right")
            from .pages_assets import INACCURATE_WHY
            itemactions.tip(note, INACCURATE_WHY)
        box = ttk.Frame(frame, height=px(self, PICTURE_HEIGHT))
        box.pack(fill="x", pady=4)
        box.pack_propagate(False)
        room = ttk.Label(box, anchor="center", style="Muted.TLabel",
                         text="Empty" if card.asset is None else "")
        room.pack(fill="both", expand=True)
        if card.asset is None:
            ttk.Label(frame, text="drop a ship or a design here", style="Muted.TLabel").pack()
        else:
            ttk.Label(frame, text=self.ship_name(card), font=self.app.f["bold"]).pack(anchor="w")
        labels = []
        for tone, text in self.lines(card):
            label = ttk.Label(frame, text=text, justify="left", wraplength=px(self, 250),
                              style={"danger": "Danger.TLabel", "warn": "Warn.TLabel",
                                     "ok": "Ok.TLabel"}[tone])
            label.pack(anchor="w")
            labels.append(label)
        self.line_labels[card.slot] = labels
        if self._cell:
            self.rewrap(frame, self._cell)
        own = self._own_elsewhere(card.slot) if card.corvette else None
        if own is not None:
            b = ttk.Button(frame, text="Put it back",
                           command=lambda n=card.slot: self._put_back(n))
            b.pack(anchor="e", pady=(4, 0))
            self._fixes_of[card.slot].append(b)
        for w in self._all(frame):
            w.bind("<Button-1>", lambda e, n=card.slot: self._press(e, ("card", n)), add="+")
            w.bind("<B1-Motion>", self._motion, add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")
            bind_context(w, lambda e, n=card.slot: self._menu(e, n), add="+")
            w.bind("<Double-1>", lambda e, n=card.slot: self._open_card(n), add="+")
        if card.asset is None:
            return []
        return [("card", card, room)]

    #: A card's padding on both sides, which its lines do not reach into.
    WRAP_PAD = 16

    def _grid_resized(self, event) -> None:
        cell = max(0, event.width // ACROSS - 8)
        if abs(cell - self._cell) < 4:
            return
        self._cell = cell
        for frame in self.cards.values():
            self.rewrap(frame, cell)
        # the cards' pictures fitted to their new width, after the window settles
        if self._resize_job is not None:
            try:
                self.app.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.app.after(250, self._refit)

    def _side_floor(self) -> int:
        """The side panel's narrowest: its buttons whole, with its edge and scrollbar."""
        return max(px(self, 200), self.side_bar.winfo_reqwidth()) + px(self, 10) \
            + self.side_view.gutter

    def _side_to_floor(self) -> None:
        try:
            whole, floor = self.body.winfo_width(), self._side_floor()
            if self.side.winfo_width() < floor - px(self, 10) and whole > floor:
                self.body.sashpos(0, whole - floor)
        except tk.TclError:
            pass

    def _side_resized(self, event) -> None:
        """The side panel's line dragged: not narrower than its buttons; its pictures drawn
        again at its new width once the drag settles."""
        if str(event.widget) != str(self.side):
            return
        floor = self._side_floor()
        whole = self.body.winfo_width()
        if event.width < floor - px(self, 10) and whole > floor:
            # after the drag's own layout, which would put the line back where it was dragged
            self.after_idle(self._side_to_floor)
            return
        if abs(event.width - self._side_px) < 4:
            return
        known = self._side_px
        self._side_px = event.width
        if not known:
            return                              # its first width: drawn at it already
        if self._resize_job is not None:
            try:
                self.app.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.app.after(250, self._refit)

    @staticmethod
    def _drawn_key(d: tuple) -> tuple:
        return (d[0], d[1].slot if d[0] == "card" else d[1].at)

    def _refit(self) -> None:
        self._resize_job = None
        if self._job is not None or not self.winfo_exists():
            return                              # still drawing: the rest use the new width
        later = [d for d in self._drawn if d[2].winfo_exists() and not self._from_memory(*d)]
        if later:
            self._gen += 1
            self._draw_later(later)

    def rewrap(self, frame, width: int) -> None:
        """Wrap the lines of the card ``frame`` at its ``width``."""
        slot = next((n for n, f in self.cards.items() if f is frame), None)
        for label in self.line_labels.get(slot, ()):
            try:
                label.configure(wraplength=max(80, width - self.WRAP_PAD))
            except tk.TclError:
                pass

    def _all(self, w) -> list:
        out = [w]
        for c in w.winfo_children():
            if not isinstance(c, ttk.Button):
                out += self._all(c)
        return out

    def _row(self, d: shipslots.Design) -> list[tuple]:
        s = self.slots
        ring = self._ring(self.side_list)
        ring.pack(fill="x", pady=3)
        frame = ttk.Frame(ring, padding=4)
        frame.pack(fill="both", expand=True)
        self.side_rings[d.at] = ring
        self.rows[d.at] = frame
        room = ttk.Label(frame, anchor="w")
        room.pack(anchor="w")
        first = (f"{d.parts} parts · the game's temporary layout" if d.temporary
                 else f"{d.parts} parts · made {_date(d.made)}")
        ttk.Label(frame, text=first, font=self.app.f["bold"]).pack(anchor="w")
        if d.aside:
            where = "Kept aside by Savecraft"
        elif isinstance(d.slot, int) and 0 <= d.slot < len(s.cards):
            c = s.cards[d.slot]
            where = f"Linked to slot {d.slot + 1}, " + (
                "empty" if c.asset is None else f"a {self._kind(c).split(' · ')[0].lower()}")
        else:
            where = f"Linked to slot {d.slot if not isinstance(d.slot, int) else d.slot + 1}: " \
                    "no such slot"
        ttk.Label(frame, text=where, style="Muted.TLabel").pack(anchor="w")
        if d.made_for is not None:
            ttk.Label(frame, text=f"Made for slot {d.made_for + 1}: "
                                  f"{self.ship_name(s.cards[d.made_for])}",
                      style="Warn.TLabel").pack(anchor="w")
        elif not d.temporary:
            ttk.Label(frame, text="Made for no ship in this save",
                      style="Muted.TLabel").pack(anchor="w")
        for w in self._all(frame):
            w.bind("<Button-1>", lambda e, at=d.at: self._press(e, ("design", at)), add="+")
            w.bind("<B1-Motion>", self._motion, add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")
            bind_context(w, lambda e, at=d.at: self._design_menu(e, at), add="+")
        return [("design", d, room)]

    def _draft_text(self) -> None:
        """The workshop's draft: its parts, the corvette it is for when the save says, and what
        to do with it (need 50); hidden while there is none."""
        s = self.slots
        drafts = s.drafts if s is not None else ()
        if not drafts:
            self.draft_box.pack_forget()
            return
        lines = []
        for d in drafts:
            what = ""
            if d.for_slot is not None and d.for_slot < len(s.cards):
                name = self.ship_name(s.cards[d.for_slot])
                what = f", for slot {d.for_slot + 1}" + (f": {name}" if name else "")
            elif d.new:                         #  (the game's data: LIKELY; -1
                what = ", most likely for a new corvette"     # is the game's default)
            lines.append(draft_words(d, what))
        self.draft_note.configure(text=" ".join(lines) + " This is an unfinished "
                                  "build at the corvette workshop, not a ship. Its parts count "
                                  "toward the save's base part limit until it is finished or "
                                  f"cancelled there. {CLEAR_DRAFT} removes it here instead: the "
                                  f"parts placed in it go back in the {shipslots.CACHE_NAME}, "
                                  "and your ships don't change.")
        if not self.draft_box.winfo_manager():
            self.draft_box.pack(anchor="w", fill="x", before=self.side_title)

    def _draft_pictures(self) -> list[tuple]:
        """A room for each draft's picture under the DRAFT heading, made again
        only when a draft changed; the pictures to draw, drawn as the designs are."""
        s = self.slots
        drafts = s.drafts if s is not None and self.root is not None else ()
        shown = tuple((d.at, d.parts, self._draft_sig(d.at)) for d in drafts)
        if shown == self._drafts_shown and all(r.winfo_exists()
                                               for r in self.draft_rooms.values()):
            return []
        for w in self.draft_pics.winfo_children():
            w.destroy()
        self.draft_rooms = {}
        self.pictures = {k: v for k, v in self.pictures.items() if k[0] != "draft"}
        self._drafts_shown = shown
        out = []
        for d in drafts:
            room = ttk.Label(self.draft_pics, anchor="w")
            room.pack(anchor="w", pady=(2, 4))
            self.draft_rooms[d.at] = room
            out.append(("draft", d, room))
        return out

    def _draft_objects(self, at: int, root: dict | None = None, game: str | None = None) -> list:
        """The parts of the draft at ``at`` as the game shows them in the workshop: its own build
        grid and Auto-Power part left out (construction.WORKSHOP_OWN), which would dwarf the
        design."""
        return [o for o in self._objects(at, root, game)
                if o.get("ObjectID") not in construction.WORKSHOP_OWN]

    def _draft_sig(self, at: int) -> str:
        return hashlib.sha1(json.dumps(self._draft_objects(at), sort_keys=True,
                                       default=str).encode("utf-8")).hexdigest()

    def _side_text(self) -> None:
        self._draft_text()
        s = self.slots
        n = len(s.orphans) if s is not None else 0
        if n and not self.side_bar.winfo_manager():
            # before the list, which fills the panel: else many designs push it out of sight
            self.side_bar.pack(fill="x", side="bottom", before=self.side_view)
        elif not n and self.side_bar.winfo_manager():
            self.side_bar.pack_forget()
        self.side_note.configure(text=(
            "None: every design belongs to a corvette." if n == 0 else
            f"{n} design{'' if n == 1 else 's'} no ship uses. They still count toward the "
            "save's 21,000-part limit. Drag one onto a "
            "corvette, or use the buttons."))

    def _sig_of(self, what: str, item) -> tuple:
        """What a picture is of: its card's content, or a design's parts."""
        if what == "card":
            return ("card", self._card_sigs.get(item.slot))
        if what == "archived":
            return ("archived",) + self._archived_sig(item)[1:]
        if what == "draft":
            return ("draft", self._draft_sig(item.at))
        return ("design", self._objects_sig(item.at))

    def _from_memory(self, what: str, item, room) -> bool:
        """The picture drawn before for the same thing in the same box, put at once; False when
        there is none (it is drawn in the background)."""
        if not room.winfo_exists():
            return True
        image = self._by_sig.get((self._sig_of(what, item), self._box(what, room)))
        if image is None:
            return False
        self._put(what, item, room, image)
        return True

    def _put(self, what: str, item, room, image) -> None:
        key = (what, item.slot if what == "card" else item.at)
        self.images[key] = self.pictures[key] = image
        room.configure(image=image, text="")

    def _picture_dir(self) -> Path | None:
        cache = getattr(self.app, "cache_dir", None)
        return Path(cache) / "ship-slots-pictures" if cache else None

    def _draw_later(self, draw: list) -> None:
        """Draw ``draw``'s pictures away from the window (the app is really
        slow to load if it's starting on the ship-slots page): each is rendered and fitted in
        a thread (and kept on disk, so the next start reads it back); the window only shows
        them as they come."""
        self._pending = {id(room): (what, item, room) for what, item, room in draw}
        if not draw:
            self._job = None
            self._drawing = False
            return
        self._drawing = True
        gen = self._gen
        # the save, its game and game data each picture is of, taken now: the user may pick
        # another save while the thread draws (it drew that one under this one's name)
        root, data, game = self.root, (self.snap.data if self.snap is not None else None), \
            self.context
        tasks = [(what, item, room, sig, box, self._kept_name(sig, box))
                 for what, item, room in draw
                 for sig, box in [(self._sig_of(what, item), self._box(what, room))]]
        found: queue.Queue = queue.Queue()
        folder = self._picture_dir()
        quiet = self._quiet()

        def work() -> None:
            with quiet:                         # the background read waits meanwhile
                for n, (what, item, _room, _sig, box, name) in enumerate(tasks):
                    if gen != self._gen:
                        break
                    self.hold_check(1.5)        # each picture before the check goes on
                    fitted = None
                    try:
                        # what the card shows, drawn before: read back, not rendered again
                        # (on open, loading the ship images took 6-7 seconds)
                        fitted = _read_kept(folder, name)
                        if fitted is None:
                            png = self._picture(what, item, root, data, game)
                            if png:
                                fitted = self._fitted_bytes(png, box, folder, name)
                    except Exception:  # noqa: BLE001 - a picture is extra
                        log.warning("a ship slot's picture failed", exc_info=True)
                    found.put((n, fitted))
            found.put(None)
        threading.Thread(target=work, daemon=True, name="ship-slots-pictures").start()
        self._job = self.app.after(30, self._take, gen, tasks, found)

    def _kept_name(self, sig, box: tuple) -> str | None:
        """The disk's name for the picture of what ``sig`` says a card or design shows, fitted
        to ``box``, with this game data and this drawing code: the same name, the same
        picture. None for a card not described yet."""
        if sig is None or (sig[0] == "card" and sig[1] is None):
            return None
        data = self.snap.data if self.snap is not None else None
        made = repr((_drawing_code(), getattr(data, "build", ""), sig))
        return f"c-{hashlib.sha1(made.encode('utf-8')).hexdigest()}-{box[0]}x{box[1]}.png"

    @staticmethod
    def _fitted_bytes(png: bytes, box: tuple, folder: Path | None, name: str | None = None) -> bytes:
        """``png`` fitted to ``box``, from the disk when it was fitted before; kept as ``name``
        (else by the picture's own hash)."""
        name = name or f"{hashlib.sha1(png).hexdigest()}-{box[0]}x{box[1]}.png"
        path = folder / name if folder is not None else None
        if path is not None:
            try:
                return path.read_bytes()
            except OSError:
                pass
        fitted = pictures.fitted_png(png, *box)
        if path is not None:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fitted)
                kept = sorted(folder.glob("*.png"), key=lambda f: f.stat().st_mtime)
                for old in kept[:-PICTURES_KEPT]:
                    old.unlink(missing_ok=True)
            except OSError:
                pass
        return fitted

    def reading(self) -> bool:
        """While this page is shown: its check of the saves, or its pictures, still under
        way (App.indicate: the arrow with the hourglass)."""
        return getattr(self.app, "current", "") == "shipslots" and (
            bool(getattr(self, "_scanning", False)) or bool(getattr(self, "_drawing", False)))

    def _take(self, gen: int, tasks: list, found: queue.Queue) -> None:
        """Show the pictures the thread has drawn so far."""
        if gen != self._gen or not self.winfo_exists():
            return
        done = False
        try:
            while True:
                got = found.get_nowait()
                if got is None:
                    done = True
                    break
                n, fitted = got
                what, item, room, sig, box, _name = tasks[n]
                self._pending.pop(id(room), None)
                if not room.winfo_exists():
                    continue
                if fitted is None:
                    if what in ("card", "archived"):
                        room.configure(text="Nothing to draw")
                    continue
                try:
                    image = tk.PhotoImage(data=base64.b64encode(fitted).decode("ascii"))
                except tk.TclError:
                    continue
                self._by_sig[(sig, box)] = image
                while len(self._by_sig) > 200:  # a few saves' worth
                    self._by_sig.pop(next(iter(self._by_sig)))
                self._put(what, item, room, image)
        except queue.Empty:
            pass
        if done:
            self._drawing = False           # every picture shown
        self._job = None if done else self.app.after(40, self._take, gen, tasks, found)

    def _box(self, what: str, room) -> tuple[int, int]:
        """The box a picture is fitted to: a card's as wide as its card (from the grid, which
        the window sizes), a side-panel design's as wide as the panel; both as tall as a
        card's picture."""
        tall = px(self, PICTURE_HEIGHT if what in ("card", "archived") else THUMB_HEIGHT)
        if what in ("card", "archived"):
            wide = self._cell - px(self, 20) if self._cell > px(self, 80) else px(self, 250)
        elif self._side_px > px(self, 80):    # the side panel's width, once laid out
            wide = self._side_px - self.side_view.gutter - px(self, 30)
        else:
            wide = px(self, SIDE_WIDTH - 30)
        pad = px(self, 4)
        return max(1, wide - 2 * pad), max(1, tall - 2 * pad)

    def _show(self, what: str, item, room, cached_only: bool = False) -> bool:
        """Put the picture of ``item`` in ``room``, fitted to its box (the game's data), from the
        pictures drawn before when it is one of them; ``cached_only``: only then. True when
        nothing is left to draw for it."""
        try:
            png = self._picture(what, item)
        except Exception:  # noqa: BLE001 - a picture is extra
            log.warning("a ship slot's picture failed", exc_info=True)
            png = None
        if not room.winfo_exists():
            return True
        if not png:
            if what in ("card", "archived"):
                room.configure(text="Nothing to draw")
            return True
        box = self._box(what, room)
        key = (hashlib.sha1(png).hexdigest(), box)
        image = self._fitted.get(key)
        if image is None:
            if cached_only:
                return False
            try:
                fitted = pictures.fitted_png(png, *box)
                image = tk.PhotoImage(data=base64.b64encode(fitted).decode("ascii"))
            except tk.TclError:
                return True
            self._fitted[key] = image
            while len(self._fitted) > 200:      # a few saves' worth
                self._fitted.pop(next(iter(self._fitted)))
        key = (what, item.slot if what == "card" else item.at)
        self.images[key] = self.pictures[key] = image
        room.configure(image=image, text="")
        return True

    def _picture(self, what: str, item, root: dict | None = None, data=None,
                 game: str | None = None) -> bytes | None:
        """``item``'s picture, of the save ``root`` and its ``game`` with the game data ``data``
        (the page's own when not given)."""
        if root is None:
            root, data = self.root, (self.snap.data if self.snap is not None else None)
            game = self.context
        if data is None or root is None:
            return None
        if what == "card":
            a = item.asset
            look = saveindex.looks_of(root, [a]).get(saveindex.name_key(a), {})
            return pictures.of_asset(data, a, look)
        if what == "archived":              # as its slot drew it: its own look and colours
            return pictures.picture(data, item.model, pictures.seed_of(item.seed),
                                    legacy=item.legacy, custom=item.custom)
        if what == "draft":                 # the workshop's draft, as a design is drawn
            return pictures.corvette_picture(data, self._draft_objects(item.at, root, game))
        return pictures.corvette_picture(data, self._objects(item.at, root, game))

    def _objects(self, at: int, root: dict | None = None, game: str | None = None) -> list:
        if root is None:
            root, game = self.root, self.context
        psd = shipslots.copies._node(root, shipslots._psd_at(root, game or self.context))
        record = api.items(psd, "PersistentPlayerBases")[at]
        return [{f: api.get(o, f) for f in saveindex.CORVETTE_FIELDS if api.get(o, f) is not None}
                for o in api.items(record, "Objects") if isinstance(o, dict)]

    # --- choosing --------------------------------------------------------------------------

    def _put_back(self, slot: int) -> None:
        """Put it back: the design made for the corvette in ``slot``, found where it is now
        (a kept card held its design's old place, which shifts on a removal)."""
        own = self._own_elsewhere(slot)
        if own is not None:
            self.link(own.at, slot)

    def _design_id(self, at: int | None) -> tuple | None:
        """What a design is, whatever its place: its parts, when it was made, what they are."""
        d = next((d for d in (self.slots.orphans if self.slots else ()) if d.at == at), None)
        return None if d is None else (d.parts, d.made, self._objects_sig(d.at))

    def select(self, slot: int | None = None, design: int | None = None) -> None:
        self.selected, self.design = slot, design
        self._design_was = self._design_id(design)
        if slot is not None or design is not None:
            # one thing chosen on the page at a time: the archived ship chosen goes
            self.archived = None
            self._mark(self.archive_rings, set())
        # boxed in the accent colour (missing the blue rectangles that mark
        # 'selected')
        self._mark(self.rings, {slot})
        self._mark(self.side_rings, {design})
        self._states()

    def _card_of(self, slot: int | None) -> shipslots.Card | None:
        s = self.slots
        return s.cards[slot] if s is not None and slot is not None and 0 <= slot < len(
            s.cards) else None

    def can_change(self) -> bool:
        return self.root is not None and self.live() and not self.app.read_only

    def _any(self, fits) -> bool:
        """Whether a slot shown ``fits`` (an empty one, a corvette)."""
        return self.slots is not None and any(fits(c) for c in self.slots.cards)

    def _states(self) -> None:
        card = self._card_of(self.selected)
        live = self.can_change()
        read_only = bool(getattr(self.app, "read_only", False))
        for b, action in zip(self.card_buttons, self._card_buttons()):
            if b.cget("text") != action.text:
                b.configure(text=action.text)   # Copy to the main game, Make it my current
            b.state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(b, action.why)
        for key, action in zip(SIDE, self._design_actions()):
            self.buttons[key].state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(self.buttons[key], action.why)
        for key, action in zip(ARCHIVE_BUTTONS, self.archive_actions()):
            self.buttons[key].state(["!disabled"] if action.on(read_only) else ["disabled"])
            itemactions.tip(self.buttons[key], action.why)
        for b in self.fixes:
            b.state(["!disabled"] if live else ["disabled"])
        why = self.clear_draft_why()
        self.clear_draft_btn.state(["disabled"] if why or read_only else ["!disabled"])
        itemactions.tip(self.clear_draft_btn, why)
        if card is None:
            self.what.configure(text="")
        else:
            self.what.configure(text=f"Slot {card.slot + 1}, "
                                     + (self.ship_name(card) or "empty") + ":")
        if not self.live() and self.root is not None:
            self.note.configure(text="An older version: copy from it; changes go to the live "
                                     "version")
        self.flow.lay_out()                     # a button's words may have changed
        check = getattr(self.app, "clip_check_soon", None)
        if check is not None:
            check()                             # the clipboard line's colour

    @staticmethod
    def _clip_why(clip, kinds: tuple) -> str:
        if clip is None:
            return itemactions.CLIP_EMPTY
        if clip.kind not in kinds:
            return f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}"
        return ""

    def _paste_whys(self, card: shipslots.Card | None, clip, live: bool) -> tuple[str, str]:
        """Why Paste... and Paste design only... cannot be done on ``card`` ("" when they can):
        into the slot chosen, or with none chosen into one it asks for (the question could
        never show)."""
        ia = itemactions
        if not live:
            return ia.OLDER, ia.OLDER
        paste = (ia.ONLY_EMPTY if card is not None and card.asset is not None else
                 ia.NO_EMPTY if card is None and not self._any(lambda c: c.asset is None)
                 else self._clip_why(clip, ("ship", "corvette")))
        paste_design = (ia.CORVETTES if card is not None and not card.corvette else
                        ia.NO_CORVETTE if card is None and not self._any(lambda c: c.corvette)
                        else self._clip_why(clip, ("corvette-design",)))
        return paste, paste_design

    def paste_check(self, clip) -> str | None:
        """Whether ``clip`` goes into the slot chosen (clipboard.light): None with no slot
        chosen, "" when it does, else why not, as Paste... and Paste design only... grey
        themselves, and a design's slot as its paste refuses one (shipslots.refusal)."""
        card = self._card_of(self.selected)
        if clip is None or card is None:
            return None
        if clip.kind not in self.paste_kinds:
            page = clipboard.PAGES.get(clip.kind, "another page")
            return (f"the clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}: "
                    f"paste {'them' if clip.kind in ('items', clipboard.ASSETS) else 'it'} "
                    f"on {page}")
        paste, paste_design = self._paste_whys(card, clip, self.live())
        if clip.kind != "corvette-design":
            return paste
        if paste_design or self.root is None:
            return paste_design
        return shipslots.refusal(self.root, card.slot, self.context) or ""

    def _slot_actions(self, card: shipslots.Card | None) -> dict[str, itemactions.Action]:
        """This page's own actions on ``card`` (None: no card chosen, as the bar has it), by
        their words: the bar's buttons, then the card's own, each with why it cannot be done.
        The bar and the card menu are both made from it (the menu lacked two of the
        bar's buttons and named the others its own way)."""
        ia, act = itemactions, itemactions.Action
        board = getattr(self.app, "clipboard", None)
        clip = board.clip if board is not None else None
        live = self.live()
        older = "" if live else ia.OLDER
        slot = card.slot if card is not None else None
        gone = ia.CHOOSE if card is None else ia.EMPTY if card.asset is None else ""
        whole = gone or (ia.UNLINKED if card.corvette and not card.designs else "")
        design = gone or (ia.CORVETTES if not card.corvette else
                          "" if card.designs else ia.UNLINKED)
        paste, paste_design = self._paste_whys(card, clip, live)
        own = self._own_elsewhere(slot) if card is not None and card.corvette else None
        back = older or gone or (ia.CORVETTES if not card.corvette else "" if own is not None
                                 else ia.IN_PLACE if card.designs else ia.NOT_FOUND)
        remove = older or gone or (ia.CORVETTES if not card.corvette else
                                   "" if card.designs else ia.UNLINKED)
        at = card.designs[0].at if card is not None and card.designs else None
        # a ship of any game version is copied and fitted where it is pasted (which
        # replaced an earlier refusal); a design, which nothing of a save's stands for, is not
        # taken from a save older than Savecraft changes
        old = self._too_old()
        return {
            # the ship editor of this slot, in the game the page shows
            ia.EDIT_SHIP: act(ia.EDIT_SHIP, lambda: self.edit_ship(slot), older or gone or (
                ia.CORVETTE_BUILT if card.corvette else ""), True),
            # a new Fabricator ship in this empty slot ("right-click an empty
            # slot and select Fabricate a Ship"; the game's data, nmsdata 1.29.0)
            ia.FABRICATE: act(ia.FABRICATE, lambda: self.fabricate(slot), older or (
                ia.CHOOSE if card is None else ia.ONLY_EMPTY if card.asset is not None
                else fabship.why_not(self._data())), True),
            # its look entry emptied of Fabricator parts left there
            ia.RESTORE_AUTH: act(ia.RESTORE_AUTH, lambda: self.restore_authentication(slot),
                                 older or gone or authentication.why_not_in(
                                     self.root, self.context, slot, self._data()), True),
            "Copy to clipboard": act("Copy to clipboard", self.copy_selected, whole),
            "Copy design only": act("Copy design only", self.copy_selected_design,
                                    design or old),
            "Copy to another save...": act("Copy to another save...", self.copy_to_other,
                                           whole, True),
            "Copy to the live slot": act("Copy to the live slot", self.copy_to_live,
                                         whole or ("" if older else ia.LIVE_NOW), True),
            "Paste...": act("Paste...", (lambda: self.paste(slot)) if card is not None
                            else (lambda: self.paste_dialog(False)), paste, True),
            "Paste design only...": act("Paste design only...", (lambda: self.paste(slot))
                                        if card is not None else (lambda: self.paste_dialog(True)),
                                        paste_design, True),
            "Put it back": act("Put it back", lambda: self._put_back(slot), back, True),
            "Move to slot...": act("Move to slot...", lambda: self._move_to(slot), older or gone,
                                   True),
            # into the save's Starship Archive
            "Archive ship": act("Archive ship", lambda: self.archive_ship(slot), older or gone or (
                ia.NOT_CORVETTE if card.corvette else
                ia.NO_ARCHIVE if self.archive is None or not self.archive.size else
                ia.NO_FREIGHTER if not self.archive.freighter else
                ia.ARCHIVE_FULL if self.archive.full else
                ia.ONLY_FLYABLE if self.root is not None and not shipslots.others_flying(
                    self.root, slot, self.context, self.slots) else ""), True),
            "Remove design...": act("Remove design...", lambda: self._hold(
                lambda root, c=self.context: shipslots.remove(root, at, c),
                title="Remove design"), remove, True),
            "Delete ship...": act("Delete ship...", lambda: self._hold(
                lambda root, c=self.context: shipslots.delete(root, slot, c,
                                                              name_of=self.ship_name),
                title="Delete ship"),
                older or gone or (ia.IN_USE if card is not None and card.asset is not None
                                  and card.asset.current else ""), True),
        }

    def _card_template(self) -> list[list[str]]:
        """The words of a ship card's menu, in its groups: one button each."""
        groups = itemactions.of_asset(self.app, None, here="shipslots", kind="ship",
                                      slot=self._slot_actions(None))
        # Import from a file... beside Export to a file..., as in the menus
        groups = itemactions.beside_export(groups, itemactions.Action(itemactions.IMPORT))
        words = [[a.text for a in group] for group in groups]
        # an empty slot's Fabricate a ship... has its button too, after Edit ship... (which
        # stays first)
        if not any(itemactions.FABRICATE in group for group in words):
            words.insert(1 if words else 0, [itemactions.FABRICATE])
        return words

    def _card_buttons(self) -> list[itemactions.Action]:
        """What each card button does now, for the card chosen: its menu's entry, else (a
        ship's own entry on an empty slot or with none chosen) greyed, saying why."""
        slot = self.selected
        card = self._card_of(slot)
        groups = self._groups(slot)         # with none chosen: the slot's words, and Import
        now = {itemactions.action_key(a.text): a for group in groups for a in group}
        def why(text: str) -> str:
            if card is None:
                return itemactions.CHOOSE
            # an empty slot's own entry on a ship's card (misc #4)
            if text == itemactions.FABRICATE and card.asset is not None:
                return itemactions.ONLY_EMPTY
            return itemactions.EMPTY
        return [now.get(itemactions.action_key(text)) or itemactions.Action(text, None, why(text))
                for group in self._template for text in group]

    def _card_button(self, text: str) -> None:
        """A card button: what its menu entry does now (worked out again on the click)."""
        read_only = bool(getattr(self.app, "read_only", False))
        key = itemactions.action_key(text)
        action = next((a for a in self._card_buttons()
                       if itemactions.action_key(a.text) == key), None)
        if action is not None and action.on(read_only):
            action.command()

    def _design_actions(self) -> list[itemactions.Action]:
        """The side panel's buttons, for the design chosen: its buttons and its designs' menu
        are both made from it."""
        act = itemactions.Action
        chosen = "" if self.design is not None else itemactions.CHOOSE_DESIGN
        older = "" if self.live() else itemactions.OLDER
        design = self._chosen_design()
        return [act("Use for slot...", self.use_for_slot, chosen or older, True),
                act("Remove...", self.remove_design, chosen or older, True),
                act("Copy design to clipboard", self.copy_design_chosen,
                    chosen or self._too_old()),
                act("Put it back", self.put_back_chosen,
                    chosen or older or self._put_back_why(design), True)]

    def _chosen_design(self) -> shipslots.Design | None:
        """The design no ship uses chosen in the side panel, or None."""
        if self.design is None or self.slots is None:
            return None
        return next((d for d in self.slots.orphans if d.at == self.design), None)

    def _put_back_why(self, design: shipslots.Design | None) -> str:
        """Why the side panel's ``design`` cannot go back onto the corvette it was made for
        ("" when it can: "when the slot it came
        from is known and that slot can take it"). A design the corvette has now is put aside,
        as the card's Put it back does."""
        if design is None:
            return itemactions.CHOOSE_DESIGN
        slot = design.made_for
        if not isinstance(slot, int):
            return MADE_FOR_UNKNOWN
        card = self._card_of(slot)
        if card is None or card.asset is None or not card.corvette:
            return f"slot {slot + 1} holds no corvette"
        return ""

    def put_back_chosen(self) -> None:
        """Put it back: the design chosen in the side panel onto the corvette it was made for."""
        design = self._chosen_design()
        if design is not None and not self._put_back_why(design):
            self.link(design.at, design.made_for)

    # --- the Starship Archive ---------------------------------------------------------------

    def _dots(self) -> None:
        """Each card's and archived ship's dot: red where the newest change held touched it,
        yellow an older one; none on an older version (it never changes)."""
        place = self.chosen()
        live = self.live() and place is not None and self.root is not None
        marks = dots.Marks(self.app.held) if live and getattr(self.app, "held", None) else None
        try:
            psd = edits.psd_path(self.root, self.context) if live else ()
        except edits.EditError:
            psd, marks = (), None
        for at, lists in ((self.card_dots, "ShipOwnership"),
                          (self.archived_dots, shiparchive.LIST)):
            for n, label in list(at.items()):
                if not label.winfo_exists():
                    del at[n]
                    continue
                which = marks.of(place, psd + (lists, n)) if marks is not None else None
                label.configure(image=dots.image(self.app, which))

    def _archived_sig(self, r: shiparchive.Archived) -> tuple:
        return (r.at, r.name, r.ship_class, r.inventory_class, r.model, r.seed, r.legacy,
                json.dumps(r.custom, sort_keys=True) if r.custom else "")

    def _archive_fill(self) -> list[tuple]:
        """The Starship Archive of the version shown, below the slots: its heading, then its
        ships as cards, made again only when what it holds changed (what was chosen then goes:
        the places shift). The pictures to draw."""
        a = self.archive if self.slots is not None and self.root is not None else None
        if a is None or not a.size:         # none read, or a save from before the archive
            self.archive_head.grid_remove()
            self._drop_archived()
            return []
        rows = -(-len(self.slots.cards) // ACROSS)
        self.archive_head.grid(row=rows, column=0, columnspan=ACROSS, sticky="ew")
        #: a save with no freighter cannot reach its archive
        self.archive_title.configure(
            text=f"Starship Archive: {len(a.records)} of {a.size}" if a.freighter else
            "No freighter owned: obtain a freighter to use the Starship Archive" + (
                f" ({len(a.records)} ships kept in it)" if a.records else ""))
        sig = (rows, a.size, bool(a.freighter), tuple(self._archived_sig(r) for r in a.records))
        if sig == self._archive_shown and all(w.winfo_exists()
                                              for w in self.archive_cards.values()):
            return []
        self._drop_archived()
        draw = []
        for i, r in enumerate(a.records):
            draw += self._archived_card(r, rows + 1 + i // ACROSS, i % ACROSS)
        n = len(a.records)
        if a.freighter and n < a.size:      # room: where a dragged ship goes
            self._drop_tile(rows + 1 + n // ACROSS, n % ACROSS)
        self._archive_shown = sig
        self.archived = None
        self._mark(self.archive_rings, set())
        return draw

    def _drop_archived(self) -> None:
        for ring in (*self.archive_rings.values(), self.archive_drop):
            try:
                if ring is not None:
                    ring.destroy()
            except tk.TclError:
                pass
        self.archive_rings, self.archive_cards, self._archive_shown = {}, {}, None
        self.archive_drop = None
        self.pictures = {k: v for k, v in self.pictures.items() if k[0] != "archived"}
        self.archived = None

    def _drop_tile(self, row: int, column: int) -> None:
        """The Starship Archive's "drop here" tile, after its ships while it has room
        ("should show a 'drop here' slot for drag-and-drop")."""
        ring = self._ring(self.grid_frame)
        ring.grid(row=row, column=column, padx=4, pady=4, sticky="nsew")
        frame = ttk.Frame(ring, padding=6)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Empty", font=self.app.f["bold"],
                  style="Muted.TLabel").pack(anchor="w")
        box = ttk.Frame(frame, height=px(self, PICTURE_HEIGHT))
        box.pack(fill="x", pady=4)
        box.pack_propagate(False)
        ttk.Label(box, text=DROP_SHIP, anchor="center", justify="center", style="Muted.TLabel",
                  wraplength=px(self, 140)).pack(fill="both", expand=True)
        self.archive_drop = ring

    def _archived_card(self, r: shiparchive.Archived, row: int, column: int) -> list[tuple]:
        ring = self._ring(self.grid_frame)
        ring.grid(row=row, column=column, padx=4, pady=4, sticky="nsew")
        frame = ttk.Frame(ring, padding=6)
        frame.pack(fill="both", expand=True)
        self.archive_rings[r.at] = ring
        self.archive_cards[r.at] = frame
        # the keyboard reaches it as a stored multi-tool: Tab, the arrows, Space, its menu
        card_keys(ring, frame, lambda j=r.at: self.choose_archived(j))
        top = ttk.Frame(frame)
        top.pack(fill="x")
        self.archived_dots[r.at] = dot = ttk.Label(top)
        dot.pack(side="left", padx=(0, 4))
        ttk.Label(top, text="Archived", font=self.app.f["bold"],
                  style="Muted.TLabel").pack(side="left")
        ttk.Label(top, text="  " + self._archived_kind(r), style="Muted.TLabel").pack(side="left")
        box = ttk.Frame(frame, height=px(self, PICTURE_HEIGHT))
        box.pack(fill="x", pady=4)
        box.pack_propagate(False)
        room = ttk.Label(box, anchor="center", style="Muted.TLabel")
        room.pack(fill="both", expand=True)
        ttk.Label(frame, text=r.name or "(no name)", font=self.app.f["bold"]).pack(anchor="w")
        for w in self._all(frame):
            w.bind("<Button-1>", lambda e, j=r.at: self._press(e, ("archived", j)), add="+")
            w.bind("<B1-Motion>", self._motion, add="+")
            w.bind("<ButtonRelease-1>", self._release, add="+")
            bind_context(w, lambda e, j=r.at: self._archived_menu(e, j), add="+")
        return [("archived", r, room)]

    def _archived_kind(self, r: shiparchive.Archived) -> str:
        data = self.snap.data if self.snap is not None else None
        kind = present.ship_class_name(data, r.ship_class) if r.ship_class else "Ship"
        return f"{kind} · {r.inventory_class}" if r.inventory_class else kind

    def _archived_menu(self, event, at: int) -> None:
        self.choose_archived(at)
        self._popup(event, [self.archive_actions()])

    def _over_archive(self, x: int, y: int) -> bool:
        """Whether the pointer is over the Starship Archive: its heading or one of its ships."""
        target = self.winfo_containing(x, y)
        if target is None:
            return False
        path = str(target)
        return any(path == str(w) or path.startswith(str(w) + ".")
                   for w in (self.archive_head, *self.archive_cards.values(),
                             *((self.archive_drop,) if self.archive_drop is not None else ())))

    def choose_archived(self, at: int | None) -> None:
        """The archived ship at ``at`` (its place in the archive) chosen; None: none."""
        self.archived = at if at is not None and at in self.archive_cards else None
        if self.archived is not None:
            # one thing chosen on the page at a time: the slot or design chosen goes, so the
            # buttons, menus and keys act on the archived ship alone
            self.selected = self.design = None
            self._design_was = None
            self._mark(self.rings, set())
            self._mark(self.side_rings, set())
        self._mark(self.archive_rings, {self.archived})
        self._states()

    def archive_actions(self) -> list[itemactions.Action]:
        """The Starship Archive's buttons, for the archived ship chosen."""
        ia, act = itemactions, itemactions.Action
        chosen = "" if self.archived is not None else ia.CHOOSE_ARCHIVED
        older = "" if self.live() else ia.OLDER
        room = "" if self._any(lambda c: c.asset is None) else ia.NO_EMPTY
        return [act("Restore to a slot", self.restore_archived, chosen or older or room, True),
                act("Delete...", self.delete_archived, chosen or older, True)]

    def _ship_class(self, model: str) -> str | None:
        """The class of a ship's model (Fighter, Royal...), as the game data has it."""
        data = self.snap.data if self.snap is not None else None
        try:
            found = data.table("assets.ships").get(model.upper()) if data is not None else None
        except Exception:  # noqa: BLE001 - older game data: no such table
            found = None
        cls = found.get("ship_class") if isinstance(found, dict) else None
        return cls if isinstance(cls, str) and cls else None

    def archive_ship(self, slot: int) -> None:
        """The ship in ``slot`` into the Starship Archive, held as a change."""
        card = self._card_of(slot)
        data = self.snap.data if self.snap is not None else None
        name = present.own_or_generated(card.asset, data) \
            if card is not None and card.asset is not None else ""
        ctx = self.context
        self._hold(lambda root: shiparchive.archive(root, slot, ctx, shown_name=name,
                                                    class_of=self._ship_class))

    def corvette_to_storage(self, card: shipslots.Card) -> None:
        """A corvette dropped on the Starship Archive, which keeps no corvettes: the vault's
        storage offered instead (dragging a Corvette to the archive will offer
        to move it into storage instead); why not, when it can't be parked now."""
        copy = self._copy_of(card)
        why = CORVETTE_NOT_READ if copy is None else itemactions.park_why(copy)
        if why:
            messagebox.showinfo(CORVETTE_ARCHIVE, f"{CORVETTE_NO_ARCHIVE} It can't go into the "
                                f"vault's storage now either: {why}.", parent=self.app)
            return
        actions.park(self.app, copy, lead=f"{CORVETTE_NO_ARCHIVE} It can go into the vault's "
                                         f"storage instead.\n\n")

    def restore_archived(self) -> None:
        """The archived ship chosen back into the lowest empty slot, as the game does (into
        another empty slot: drag it there)."""
        j = self.archived
        if j is None:
            return
        ctx = self.context
        self._hold(lambda root: shiparchive.restore(root, j, ctx))

    def delete_archived(self) -> None:
        j = self.archived
        if j is not None:
            ctx = self.context
            self._hold(lambda root: shiparchive.delete(root, j, ctx))

    def _copy_of(self, card: shipslots.Card | None):
        """The ship of ``card`` as the Assets page lists it, when the live version is shown and
        the saves read show it: what the Assets page's actions act on."""
        if card is None or card.asset is None or self.snap is None or not self.live() \
                or self.root is None:
            return None
        place, a = self.chosen(), card.asset
        return next((c for c in self.snap.index.copies
                     if c.place == place and c.load != "other" and c.asset.context == a.context
                     and c.asset.kind == a.kind and c.asset.index == a.index
                     and c.asset.key == a.key), None)

    def show_ship(self, place, slot: int | None) -> None:
        """The live version of the save at ``place``, the card ``slot`` chosen (Show on the Ship
        slots page, from another page)."""
        self.filter.reveal(place)           # a save of a platform unticked here
        at = next((i for i, s in enumerate(self.saves) if s.place == place), None)
        if at is None:
            self.app.set_status("That save is not on this machine now.")
            return
        # the save read, not the box: a save ticked again moves the box to it unread
        if self.save_box.current() != at or self._read_place() != place:
            self.save_box.current(at)
            self._save_chosen()
        elif not self.live() or self.slots is None:
            self.version_box.current(0)
            self.read()
        self.select(slot if self._card_of(slot) is not None else None)

    def _open_card(self, slot: int) -> None:
        """A double-click on a card: Edit ship... ("opened by
        double-click on Ship slots"). Where the editor cannot open (a corvette, the game
        running, an older version) it does what it did before, Open its inventory,
        where there is one to open, and the status bar says why the editor did
        not open (3); an empty slot does nothing."""
        card = self._card_of(slot)
        if card is None or card.asset is None:
            return
        self.select(slot)
        action = self._slot_actions(card)[itemactions.EDIT_SHIP]
        if action.on(bool(getattr(self.app, "read_only", False))):
            action.command()
            return
        why = action.why or "nothing is changed while the game runs"
        copy = self._copy_of(card)          # none for an older version's ship
        if copy is not None:
            itemactions.open_inventory(self.app, copy)
        opened = " Its inventory is shown instead." if copy is not None else ""
        self.app.set_status(f"{itemactions.EDIT_SHIP[:-3]}: {why}.{opened}")

    def edit_ship(self, slot: int) -> None:
        """Edit ship... on the card ``slot``: the window for its ship as the page shows it, of
        the game the page shows (an expedition-only save's expedition), then the change
        held. Live version only."""
        card = self._card_of(slot)
        place = self.chosen()
        if card is None or card.asset is None or card.corvette or place is None \
                or not self.can_change():
            return
        if actions._shown_old(self.app) \
                or not actions._ready(self.app, [place], title="Edit ship"):
            return
        data = self.snap.data if self.snap is not None else None
        try:
            ship = shipeditor.read(self.root, self.context, slot, data)
        except edits.EditError as exc:
            messagebox.showinfo(editship.TITLE, str(exc), parent=self.app)
            return
        name = present.own_or_generated(card.asset, data)
        editship.open_editor(self.app, place, ship, name, data, reads=(place,))

    def fabricate(self, slot: int) -> None:
        """Fabricate a ship... on the empty card ``slot``: a type picked, a random part in
        every slot, the new ship held in that slot (It will randomly select
        parts and let you start fiddling with it), then Edit ship... on it, where Random
        parts rolls them again."""
        card = self._card_of(slot)
        place = self.chosen()
        data = self._data()
        if card is None or card.asset is not None or place is None or not self.can_change():
            return
        kinds = fabship.types(data)
        if not kinds:
            messagebox.showinfo("Create ship", f"Not here: {fabship.NO_TEMPLATE}.",
                                parent=self.app)
            return
        # "This opens a dialog that asks - Type (all types), Class, Fabricate?
        # (checkbox). The checkbox is ignored and is greyed out for the types that cannot
        # support fabricator."
        picked = ask_create(self.app, data, kinds)
        if picked is None:
            return
        kind, cls, fabricate = picked
        if fabricate:                   # a Fabricator ship: random parts, the core its class
            chosen = fabparts.random_parts(fabparts.slots_of(data, kind), cls)
            held = self._hold(lambda root, c=self.context: fabship.make(
                root, slot, kind, chosen, data, c), title="Create ship")
        else:                           # built from its seed, as the game gives one
            held = self._hold(lambda root, c=self.context: fabship.make_acquired(
                root, slot, kind, cls, data, c), title="Create ship")
        if held is None:
            return
        # its editor at once, on the save as held (the window reads the saves again after a
        # change, and Edit ship... waits for that)
        try:
            root = writer.root_seen(self.app.held, place)
            new = shipeditor.read(root, self.context, slot, data)
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            log.warning("fabricate: the new ship could not be read: %s", type(exc).__name__)
            return
        editship.open_editor(self.app, place, new, shipeditor.seed_name(new, new.seed, data),
                             data, reads=(place,))

    def clear_draft_why(self) -> str:
        """Why Clear draft... is greyed ("" when it is not): an older version never changes;
        the save's own refusals (a part the cache does not take, no room) are said on the
        click, with the question."""
        if self.slots is None or not self.slots.drafts:
            return "this save has no workshop draft"
        return "" if self.live() else itemactions.OLDER

    def clear_draft(self) -> None:
        """Clear draft...: the workshop draft's parts back into the Corvette Workshop Cache,
        then the draft removed, as the game's Start fresh design does
        (shipslots.clear_draft asks first, saying the parts go back), held. Live
        version only."""
        if self.clear_draft_why() or not self.can_change():
            return
        ctx = self.context
        data = self.snap.data if self.snap is not None else None
        self._hold(lambda root: shipslots.clear_draft(root, ctx, data), title="Clear draft")

    def restore_authentication(self, slot: int) -> None:
        """Restore authentication on the card ``slot``: its look entry emptied of the
        Fabricator parts left there, after the question (authentication.restore), held. Live
        version only."""
        card = self._card_of(slot)
        if card is None or card.asset is None:
            return
        ctx, data = self.context, self._data()
        self._hold(lambda root: authentication.restore(root, slot, ctx, name_of=self.ship_name,
                                                       data=data),
                   title="Restore authentication")

    def _clip_changed(self) -> None:
        try:
            if self.winfo_exists():
                self._states()
        except tk.TclError:
            pass

    # --- doing -----------------------------------------------------------------------------

    def _source(self) -> str:
        s = self._chosen_save()
        name = s.member.save_name if s is not None else ""
        at = self.version_box.current()
        when = "live" if at <= 0 else "Vault version " + time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(self.versions[at - 1].saved_at))
        return f"{name}, {when}"

    def _version_number(self) -> int:
        s = self._chosen_save()
        at = self.version_box.current()
        if at > 0 and self.versions[at - 1].base_version:
            return self.versions[at - 1].base_version
        info = s.member.info if s is not None else None
        return int(getattr(info, "base_version", 0) or 0)

    def _hold(self, build, reads: tuple = (), title: str = ""):
        """Hold ``build(root)`` for the save shown, tied to it (and to ``reads``): a change made
        from it as held is refused if the game saved it since (as).
        ``title``: its command, its question's title. The change held, else None."""
        place = self.chosen()
        if place is None or not self.can_change():
            return None
        return actions.run_edit(self.app, place, build, reads=(place, *reads), title=title)

    def _live_place(self):
        """The save shown, when its live version is shown (a clip's source to tie a paste to);
        None for a vault version, which never changes."""
        return self.chosen() if self.live() else None

    def _pasted(self, clip, root, slot, target: int | None, **kw):
        """``clipboard.paste`` into a save of game save version ``target`` (:meth:`_live_base`,
        read before the edit: this runs off the window's thread and touches no Tk): a ship of
        another game version is fitted to that save's shape, as Import from a file fits one,
        after a question when that changes it ("decide on the
        spot if we can paste"); a design of a version Savecraft does not change is refused, as
        History's Get it back refuses one."""
        why, fit, newer = clipboard.paste_fit(clip, self.app.settings.game_data_dir(), target)
        if why:
            raise edits.EditError(why)
        data = self.snap.data if self.snap is not None else None
        kw.setdefault("context", edits.game_of(root))        # another save: its main game
        return clipboard.paste(clip, root, slot, upgrade=fit, newer=newer, data=data, **kw)

    def _data(self):
        """The window's game data, as read (a build runs off the window's thread); None."""
        return getattr(self.snap, "data", None) if self.snap is not None else None

    def _live_base(self, place) -> int | None:
        """The game save version of the live save at ``place``, as read; None when not known."""
        live = getattr(self.snap, "live", None) if self.snap is not None else None
        found = next((s for s in (live.saves if live is not None else ()) if s.place == place),
                     None)
        info = getattr(getattr(found, "member", None), "info", None)
        return getattr(info, "base_version", None) or None

    @staticmethod
    def _tied(clip) -> tuple:
        return (clip.place,) if clip.place is not None else ()

    def corvette_template(self) -> dict:
        """The game data's corvette record (nmsdata 1.13.0 ``rules.corvette_template``); {}
        when this game data has none (shipslots.new_corvette then says so)."""
        data = self.snap.data if self.snap is not None else None
        try:
            found = data.table("rules.corvette_template") if data is not None else None
        except Exception:  # noqa: BLE001 - older game data: no such table
            found = None
        return found if isinstance(found, dict) else {}

    def link(self, at: int, slot: int) -> None:
        ctx = self.context
        self._hold(lambda root: shipslots.link(root, at, slot, ctx, name_of=self.ship_name))

    def move(self, a: int, b: int) -> None:
        ctx = self.context
        self._hold(lambda root: shipslots.move(root, a, b, ctx, name_of=self.ship_name))

    def _clip(self, make) -> clipboard.Clip | None:
        try:
            clip = make()
        except edits.EditError as exc:
            messagebox.showinfo("Copy", str(exc), parent=self.app)
            return None
        # where it came from, for Show me (need 28): the save, the version, what was chosen
        at = self.version_box.current()
        vid = self.versions[at - 1].vid if 0 < at <= len(self.versions) else None
        card = self._card_of(self.selected)
        key = card.asset.key if card is not None and card.asset is not None else None
        clip = dataclasses.replace(clip, origin=("shipslots", self.chosen(), vid, self.selected,
                                                 self.design, key, self.context))
        self.app.clipboard.copy(clip)
        return clip

    def origin_why(self, place, vid) -> str:
        """Why the save ``place`` and its version ``vid`` cannot be shown ("" when they can),
        checked before anything changes."""
        live = self.snap.live.saves if getattr(self, "snap", None) is not None else self.saves
        s = next((s for s in live if s.place == place), None)    # listed here or not
        if s is None:
            return "That save is not on this machine now."
        if vid is not None and not any(v.vid == vid for v in self._versions_of(s)):
            return "That version is not in the vault now."
        return ""

    def show_origin(self, place, vid, slot, design, key=None, game=None) -> None:
        """Show me (need 28) and Back (need 29): the save ``place``, its version ``vid`` (None:
        live), the card ``slot`` or the side panel's design ``design`` chosen again; with the
        ship's ``key``, the card that holds that ship now (two ships swapped); of its ``game``
        ("base", "expedition") when given."""
        why = self.origin_why(place, vid)
        if why:
            self.app.set_status(why)
            return
        if game is not None:
            self._games[place] = game
        self.filter.reveal(place)           # a save of a platform unticked here
        at = next(i for i, s in enumerate(self.saves) if s.place == place)
        self.app.pick_save(place)           # the save every page follows
        if self.save_box.current() != at or self._read_place() != place:
            self.save_box.current(at)
            self._save_chosen()
        k = 0 if vid is None else next(n + 1 for n, v in enumerate(self.versions)
                                       if v.vid == vid)
        if self.version_box.current() != k or self.slots is None or (
                game is not None and game != self.context):
            self.version_box.current(k)
            self.read()
        if key is not None and self.slots is not None:
            slot = next((c.slot for c in self.slots.cards
                         if c.asset is not None and c.asset.key == key), None)
            if slot is None:
                self.app.set_status("That ship is not in that save now.")
        self.select(slot if self._card_of(slot) is not None else None,
                    design if design is not None and self.slots is not None
                    and any(d.at == design for d in self.slots.orphans) else None)

    def _typing(self, widget) -> bool:
        """Whether a key goes to a text box (its own copy and paste), another window (a dialog,
        the Raw view) or another page."""
        top = getattr(widget, "winfo_toplevel", None)
        return getattr(self.app, "current", "") != "shipslots" or top is None \
            or top() is not self.app or types_in(widget)

    def key_copy(self, event) -> str | None:
        """Ctrl+C: Copy to clipboard - the ship selected, else the design chosen in the side
        panel (I expect CTRL-C to work as Copy when something is selected)."""
        if self._typing(event.widget):
            return None
        designed = self._card_of(self.selected) is None and self.design is not None
        if designed and self._refused_old():
            return "break"                  # a design of a save too old: said
        for key, copy in (("copy", self.copy_selected), ("copy_side", self.copy_design_chosen)):
            if self.buttons[key].instate(["!disabled"]):
                copy()
                return "break"
        return None

    def key_paste(self, event) -> str | None:
        """Ctrl+V: Paste... as its button does (a design alone: Paste design only...)."""
        if self._typing(event.widget):
            return None
        for key, design in (("paste", False), ("paste_design", True)):
            if self.buttons[key].instate(["!disabled"]):
                self.paste_dialog(design)
                return "break"
        clip = getattr(getattr(self.app, "clipboard", None), "clip", None)
        if clip is not None and clip.kind not in self.paste_kinds:     # side
            # several assets: on the Assets page; a multi-tool on the Multi-tools page
            page = clipboard.PAGES.get(clip.kind, "another page")
            them = "them" if clip.kind in ("items", clipboard.ASSETS) else "it"
            self.app.set_status(f"The clipboard holds {clipboard.KIND_WORDS.get(clip.kind, clip.kind)}"
                                f": paste {them} on {page}.")
            return "break"
        return None

    def _too_old(self) -> str:
        """Why a design of the save shown goes not onto the clipboard ("" when it may): older
        than every version Savecraft changes (a
        ship is fitted where it is pasted)."""
        return writer.too_old_to_copy(self._version_number(),
                                      writer.newest_set(self.app.settings.game_data_dir()))

    def _refused_old(self) -> bool:
        """Whether the save shown is too old to copy from, said in the status bar."""
        old = self._too_old()
        if old:
            self.app.set_status(
                f"Not copied: that save is {old.removeprefix('too old to copy: ')}.")
        return bool(old)

    def copy_selected(self) -> clipboard.Clip | None:
        card = self._card_of(self.selected)
        if card is None or self.root is None:
            return None
        root, version, source = self.root, self._version_number(), self._source()
        place = self._live_place()
        return self._clip(lambda: clipboard.copy_ship(root, card.slot, version, source,
                                                       self.context, name_of=self.ship_name,
                                                       place=place))

    def copy_selected_design(self) -> clipboard.Clip | None:
        card = self._card_of(self.selected)
        if card is None or not card.designs or self.root is None or self._refused_old():
            return None
        root, source, version, place = (self.root, self._source(), self._version_number(),
                                        self._live_place())
        return self._clip(lambda: clipboard.copy_design(root, card.designs[0].at, source,
                                                         self.context, base_version=version,
                                                         place=place))

    def copy_design_chosen(self) -> clipboard.Clip | None:
        if self.design is None or self.root is None or self._refused_old():
            return None
        root, at, source = self.root, self.design, self._source()
        version, place = self._version_number(), self._live_place()
        return self._clip(lambda: clipboard.copy_design(root, at, source, self.context,
                                                         base_version=version, place=place))

    def paste(self, slot: int) -> None:
        clip = self.app.clipboard.clip
        if clip is None or clip.kind not in self.paste_kinds:
            return
        target, ctx = self._live_base(self.chosen()), self.context
        self._hold(lambda root: self._pasted(clip, root, slot, target, name_of=self.ship_name,
                                             context=ctx), reads=self._tied(clip))

    def paste_dialog(self, design: bool) -> None:
        """Paste into the slot chosen, else ask which (a paste button that opens a
        dialog (to which slot?))."""
        s = self.slots
        if s is None:
            return
        if self.selected is not None:
            self.paste(self.selected)
            return
        fits = [c for c in s.cards if (c.corvette if design else c.asset is None)]
        if not fits:
            messagebox.showinfo("Paste", "No slot here takes it.", parent=self.app)
            return
        picked = actions.choose(self.app, self.app, "Paste into which slot?",
                                [f"Slot {c.slot + 1}" + (f": {self.ship_name(c)}" if c.asset else
                                                         " (empty)") for c in fits], title="Paste",
                                ok="Paste here")
        if picked is not None:
            self.paste(fits[picked].slot)

    def copy_to_other(self) -> None:
        """Copy, then paste into a save the user picks (its first empty slot)."""
        clip = self.copy_selected()
        if clip is None or self.snap is None:
            return
        # every save but the one shown, those it cannot go into greyed with why
        # (it listed every save, the one shown and other platforms', unmarked)
        place = actions.ask_save(self.app, "Copy it into which save?",
                                 leave_out={self.chosen()}, title="Copy to another save",
                                 ok="Copy here")
        if place is None:
            return
        target = self._live_base(place)         # read here: build runs off the window's thread

        def build(root):
            s = shipslots.slots_of(root, edits.game_of(root))
            free = next((c.slot for c in s.cards if c.asset is None), None)
            if free is None:
                raise edits.EditError("That save has no empty ship slot.")
            return self._pasted(clip, root, free, target)
        # another save, also when a vault version was copied (it reads no live save)
        actions.run_edit(self.app, place, build, reads=self._tied(clip), into=True)

    def copy_to_live(self) -> None:
        """An older version's ship into the live version's slot it was in, when that is empty,
        else the first empty one."""
        clip = self.copy_selected()
        place = self.chosen()
        if clip is None or place is None:
            return
        slot, ctx = self.selected, self.context
        target = self._live_base(place)         # read here: build runs off the window's thread

        def build(root):
            s = shipslots.slots_of(root, ctx)
            free = slot if slot < len(s.cards) and s.cards[slot].asset is None else next(
                (c.slot for c in s.cards if c.asset is None), None)
            if free is None:
                raise edits.EditError("The live save has no empty ship slot.")
            return self._pasted(clip, root, free, target, context=ctx)
        actions.run_edit(self.app, place, build, reads=self._tied(clip))

    def use_for_slot(self) -> None:
        s = self.slots
        if s is None or self.design is None:
            return
        fits = [c for c in s.cards if c.corvette or c.asset is None]
        if not fits:
            messagebox.showinfo("Use for slot", "This save has no corvette and no empty slot to "
                                               "give it to.", parent=self.app)
            return
        picked = actions.choose(
            self.app, self.app, "Give this design to which corvette, or make a new one?",
            [f"Slot {c.slot + 1}: {self.ship_name(c)}" if c.asset is not None else
             f"Slot {c.slot + 1} (empty: a new corvette)" for c in fits], title="Use for slot",
            ok="Use it there")
        if picked is not None:
            self.drop(("design", self.design), fits[picked].slot)

    def remove_design(self) -> None:
        if self.design is not None:
            at = self.design
            ctx = self.context
            self._hold(lambda root: shipslots.remove(root, at, ctx))

    # --- right-click and drag --------------------------------------------------------------

    def menu_groups(self, slot: int) -> list[list[itemactions.Action]]:
        """The right-click menu of card ``slot`` (chosen first): a ship's, every action it has
        on the Assets page too, with this page's own (Make them the same);
        an empty slot's, this page's own. Each that cannot be done greyed with why."""
        self.select(slot)
        return self._groups(slot)

    def _groups(self, slot: int | None) -> list[list[itemactions.Action]]:
        """The menu of card ``slot``, as :meth:`menu_groups` gives it, without choosing it."""
        card = self._card_of(slot)
        own = self._slot_actions(card)
        empty = card is not None and card.asset is None
        # a file's ship into the empty slot right-clicked
        imp = itemactions.import_here(self.app, self.chosen(), live=self.live(),
                                      slot=card.slot if empty else None, game=self.context)
        if card is None or card.asset is None:
            return itemactions.beside_export(itemactions.of_slot(own), imp)
        copy = self._copy_of(card)
        missing = itemactions.OLDER if not self.live() else itemactions.READING if copy is None \
            else ""
        groups = itemactions.beside_export(itemactions.of_asset(
            self.app, copy, here="shipslots", kind=card.asset.kind, missing=missing, slot=own), imp)
        if card.corvette:               # its parts as text, then another player's station parts
            groups[-1] = [*groups[-1], self._part_list_action(card), self._foreign_action(card)]
        return groups

    def foreign_why(self, card: shipslots.Card) -> str:
        """Why Remove foreign parts... is greyed for ``card`` ("" when it is not)."""
        if not self.live():
            return itemactions.OLDER
        if not card.designs:
            return itemactions.UNLINKED
        if self.root is None or not shipslots.foreign_parts(self.root, card.slot, self.context):
            return shipslots.NO_FOREIGN
        why = shipslots.refusal(self.root, card.slot, self.context)
        return why or ""

    def _part_list_action(self, card: shipslots.Card) -> itemactions.Action:
        """Copy part list: the corvette's parts by name and count on the clipboard. Only
        reads: also for an older version and while the game runs."""
        why = "" if card.designs else shipslots.NO_DESIGN
        return itemactions.Action(shipslots.PART_LIST_ACTION,
                                  lambda: self.copy_part_list(card.slot), why)

    def copy_part_list(self, slot: int) -> str | None:
        """The corvette in ``slot``'s parts on the clipboard, one name and count a line; the
        text, or None when it has none to list."""
        card = self._card_of(slot)
        if card is None or self.root is None or not card.corvette or not card.designs:
            return None
        text = shipslots.part_list(self.root, slot, self.context, self._data(),
                                   self.ship_name(card) or f"Slot {slot + 1}")
        self.app.clipboard_clear()
        self.app.clipboard_append(text)
        self.app.set_status(f"Copied the part list of {text.splitlines()[0]}")
        return text

    def _foreign_action(self, card: shipslots.Card) -> itemactions.Action:
        return itemactions.Action(shipslots.FOREIGN_ACTION,
                                  lambda: self.remove_foreign_parts(card.slot),
                                  self.foreign_why(card), True)

    def remove_foreign_parts(self, slot: int) -> None:
        """Remove foreign parts...: the space-station parts another player's game put into the
        corvette in ``slot`` taken out of its design, after the question
        (shipslots.remove_foreign_parts), held. Live version only."""
        card = self._card_of(slot)
        if card is None or not card.corvette or self.foreign_why(card):
            return
        ctx = self.context
        self._hold(lambda root: shipslots.remove_foreign_parts(root, slot, ctx),
                   title="Remove foreign parts")

    def menu_entries(self, slot: int) -> list[tuple[str, object, bool]]:
        """The right-click menu of card ``slot``: (label, command, enabled)."""
        read_only = bool(getattr(self.app, "read_only", False))
        return [(a.label, a.command, a.on(read_only)) for group in self.menu_groups(slot)
                for a in group]

    def _popup(self, event, groups: list) -> None:
        # one menu, filled again each time (a new one a click, never let go)
        menu = getattr(self, "_card_menu", None)
        if menu is None:
            menu = self._card_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        itemactions.fill_menu(menu, groups, bool(getattr(self.app, "read_only", False)))
        try:
            popup(menu, event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _menu(self, event, slot: int) -> None:
        self._popup(event, self.menu_groups(slot))

    def _design_menu(self, event, at: int) -> None:
        """Right-click on a side-panel design: it is chosen; its buttons, in their words and
        greyed as they are."""
        self.select(None, at)
        self._popup(event, [self._design_actions()])

    def key_delete(self, event) -> str | None:
        """Del: Remove... the design chosen in the side panel, asking first as its button does;
        a card chosen, nothing."""
        if self._typing(event.widget) or self.design is None:
            return None
        if not self.buttons["remove"].instate(["!disabled"]):
            return None
        self.remove_design()
        return "break"

    def _move_to(self, slot: int) -> None:
        s = self.slots
        others = [c for c in s.cards if c.slot != slot]
        picked = actions.choose(self.app, self.app, "Move it to which slot? (A ship there "
                                "swaps places with it.)",
                                [f"Slot {c.slot + 1}" + (f": {self.ship_name(c)}" if c.asset else
                                                         " (empty)") for c in others],
                                title="Move to slot", ok="Move here")
        if picked is not None:
            self.move(slot, others[picked].slot)

    def _press(self, event, what: tuple) -> None:
        if what[0] == "card":
            self.select(what[1])
        elif what[0] == "archived":
            self.choose_archived(what[1])
        else:
            self.select(None, what[1])
        self._drag = {"what": what, "x": event.x_root, "y": event.y_root, "moved": False}

    def _motion(self, event) -> None:
        """The picture dragged follows the mouse, and the card it would land on is boxed
        (Make sure dragging drags the image like on inventories)."""
        if self._drag is None:
            return
        if not self._drag["moved"] and (abs(event.x_root - self._drag["x"]) <= 6
                                        and abs(event.y_root - self._drag["y"]) <= 6):
            return                              # not a drag yet
        self._drag["moved"] = True
        self.configure(cursor="fleur")
        if self._ghost is None:
            self._ghost = self._make_ghost(self._drag["what"])
        try:
            self._ghost.geometry(f"+{event.x_root + 14}+{event.y_root + 10}")
        except tk.TclError:
            pass
        self._aim(self._slot_at(event.x_root, event.y_root))

    def _make_ghost(self, what: tuple) -> tk.Toplevel:
        ghost = tk.Toplevel(self)
        ghost.wm_overrideredirect(True)        # placed at the pointer, as a tooltip
        try:
            ghost.attributes("-topmost", True)
            ghost.attributes("-alpha", 0.8)
        except tk.TclError:
            pass
        image = self.pictures.get(what)
        if image is not None:
            label = tk.Label(ghost, image=image, borderwidth=0, background=self.app.p["bg"])
        else:
            if what[0] == "card":
                text = self.ship_name(self._card_of(what[1])) or f"Slot {what[1] + 1}"
            elif what[0] == "archived":
                r = next((r for r in self.archive.records if r.at == what[1]), None) \
                    if self.archive is not None else None
                text = (r.name if r is not None else "") or "An archived ship"
            else:
                d = next((d for d in self._designs() if d.at == what[1]), None)
                text = f"A {d.parts}-part design" if d is not None else "A design"
            label = tk.Label(ghost, text=text, font=self.app.f["bold"],
                             background=self.app.p["card"], foreground=self.app.p["fg"],
                             padx=8, pady=4)
        label.pack()
        return ghost

    def _slot_at(self, x: int, y: int) -> int | None:
        target = self.winfo_containing(x, y)
        if target is None:
            return None
        # the card itself or a widget inside it: "!frame" is a prefix of "!frame10"
        path = str(target)
        return next((n for n, f in self.cards.items()
                     if path == str(f) or path.startswith(str(f) + ".")), None)

    def _aim(self, slot: int | None) -> None:
        self._mark(self.rings, {slot, self.selected})

    def _end_drag(self) -> None:
        if self._ghost is not None:
            try:
                self._ghost.destroy()
            except tk.TclError:
                pass
            self._ghost = None
        self.configure(cursor="")
        self._aim(None)

    def _release(self, event) -> None:
        drag, self._drag = self._drag, None
        self._end_drag()
        if not drag or not drag["moved"]:
            return
        if drag["what"][0] == "card" and self._over_archive(event.x_root, event.y_root):
            if self.can_change():
                card = self._card_of(drag["what"][1])
                if card is not None and card.corvette:
                    self.corvette_to_storage(card)
                else:
                    self.archive_ship(drag["what"][1])
            return
        slot = self._slot_at(event.x_root, event.y_root)
        if slot is None:
            return
        self.drop(drag["what"], slot, ctrl=holds(self, event, "ctrl"),
                  alt=holds(self, event, "alt"))

    def drop(self, what: tuple, slot: int, *, ctrl: bool = False, alt: bool = False) -> None:
        """What a drag does when let go over card ``slot`` (docs/ship-slots-design.md §8)."""
        if not self.can_change():
            return
        if what[0] == "archived":           # out of the archive into that slot
            card, j = self._card_of(slot), what[1]
            if card is None or card.asset is not None:
                messagebox.showinfo("Ship slots", "An archived ship goes into an empty slot.",
                                    parent=self.app)
                return
            ctx = self.context
            self._hold(lambda root: shiparchive.restore(root, j, ctx, slot=slot))
            return
        if what[0] == "design":
            card = self._card_of(slot)
            if card is not None and card.asset is None:     # a new corvette with it
                at, template = what[1], self.corvette_template()
                ctx = self.context
                self._hold(lambda root: shipslots.new_corvette(root, at, slot, template, ctx))
            else:
                self.link(what[1], slot)
            return
        source = what[1]
        if source == slot:
            return
        card = self._card_of(source)
        root, version = self.root, self._version_number()
        try:
            if ctrl:
                clip = clipboard.copy_ship(root, source, version, self._source(), self.context,
                                           name_of=self.ship_name, place=self._live_place())
            elif alt:
                if card is None or not card.designs:
                    return
                clip = clipboard.copy_design(root, card.designs[0].at, self._source(),
                                             self.context, base_version=version,
                                             place=self._live_place())
            else:
                self.move(source, slot)
                return
        except edits.EditError as exc:
            messagebox.showinfo("Ship slots", str(exc), parent=self.app)
            return
        target, ctx = self._live_base(self.chosen()), self.context
        self._hold(lambda r: self._pasted(clip, r, slot, target, name_of=self.ship_name,
                                          context=ctx))
