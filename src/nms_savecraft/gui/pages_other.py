"""The Saves page (every live save at a glance) and the Settings page."""
from __future__ import annotations

import hashlib
import logging
import os
import queue
import shutil
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass, replace
from pathlib import Path
from tkinter import ttk

from nms_save_vault.core import api

from .. import clipboard, construction, copies, gamedata, goto, history, present, saveclip, travel, updates
from .. import writer
from .. import rawview as savekeys
from . import messagebox
from . import actions, dots, listmenus, rawview, savelist
from .waiting import wait_cursor, waits
from .widgets import (bind_context, RELEASE_SORTS, FlowBar, bind_letters, cell_tips, centre_over,
                      closes_on_escape, copies_rows, cropped, follows_sorting, key_words,
                      make_sortable, popup, px, scrolled_tree, types_in, wrap_to)

log = logging.getLogger(__name__)


#: History's Kept for the save as it is now when the vault has no copy of it yet: the core
#: keeps it before any change Savecraft writes.
NOT_KEPT_YET = "not yet: kept before the next change"


def version_unread(exc: BaseException) -> str:
    """What the status bar says when a vault version cannot be read, without Python's names
    for the error ("That version cannot be read: ValueError"
    read as a damaged save); the error goes to errors.log."""
    log.error("a vault version could not be read: %s", type(exc).__name__)
    return ("That version could not be read; nothing was changed. The details are in "
            "errors.log (Settings > Bug reports).")

#: What changed, while the two versions are read again for it (in the background).
READING = "reading..."
#: The Saves page's button that unlocks purple systems.
UNLOCK_PURPLE = "Unlock purple systems"
#: How often the Saves page says again how long ago each save was saved (ms).
AGES_MS = 60_000


#: After a save's name on the Saves page when it keeps an expedition part beside its main game.
EXPEDITION_MARK = "  + Expedition"
EXPEDITION_PART = ("This save also keeps an expedition part: the expedition's own world, "
                   "inventories, ships and currencies, beside the main game's. Other pages list "
                   "it as \"<name> - Expedition\". Actions on this page work on the whole save; "
                   "Currencies shows both parts.")


def has_expedition_part(snap, place) -> bool:
    """Whether the live save at ``place`` keeps an expedition part beside its main game."""
    games = snap.games_of(place) if hasattr(snap, "games_of") else set()
    return "expedition" in games and "base" in games


class SavesPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Saves", font=app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the save each slot loads, on every platform",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        cols = [("name", "Save", 220), ("platform", "Platform", 80), ("slot", "Slot", 50),
                ("mode", "Mode", 110), ("hours", "Hours played", 100),
                # and how long ago (a tester's note: "show each save's date (how
                # old a save is)": on the Saves page only)
                ("saved", "Last saved", 190),
                ("version", "Game version", 110),
                # how and where its player is (G86)
                ("where", "Current location", 170), ("assets", "Assets", 70),
                ("parts", "Base parts", 90), ("left", "Parts left", 80), ("state", "", 170)]
        # the buttons flow and wrap at the page's width, in three groups (No
        # need [for 3 per line]. We can let them flow and wrap, no?)
        top = ttk.Frame(self, padding=(0, 8, 0, 0))
        top.pack(fill="x")
        # Optimize... is parked
        flow = FlowBar(top)
        self.rename_btn = ttk.Button(flow, text="Rename save...", command=self._rename)
        self.money_btn = ttk.Button(flow, text="Currencies...", command=self._money)
        # the title the player shows: every title of the game, any platform
        self.title_btn = ttk.Button(flow, text="Title...", command=self._title)
        self.unstuck_btn = ttk.Button(flow, text="Get unstuck...", command=self._unstuck)
        # a latitude and longitude on a planet
        self.planet_btn = ttk.Button(flow, text=actions.GO_TO_PLANET, command=self._planet)
        # what comes from another save, and the view that only reads
        self.learn_btn = ttk.Button(flow, text="Learn from another save...", command=self._learn)
        # no Take a look from another save... ("should not exist"; the
        # Outfits page copies a look)
        self.settlement_btn = ttk.Button(flow, text="Copy a settlement or song...",
                                         command=self._settlement)
        # reads only: on while the game runs too
        self.raw_btn = ttk.Button(flow, text="Raw view...", command=self._raw)
        # a whole new save, a mission's progress, a squadron pilot slot on its own
        # (need 42)
        self.duplicate_btn = ttk.Button(flow, text="Duplicate as a new playthrough...",
                                        command=self._duplicate)
        self.mission_btn = ttk.Button(flow, text="Fix a mission...", command=self._mission)
        self.pilot_btn = ttk.Button(flow, text="Unlock a pilot slot", command=self._unlock_pilot)
        # "Flag + say what's missing"
        self.purple_btn = ttk.Button(flow, text=UNLOCK_PURPLE, command=self._unlock_purple)
        # a whole save's clip (saveclip): copied from one save, pasted into the saves selected
        self.clip_copy_btn = ttk.Button(flow, text=actions.SAVE_COPY, command=self.copy_clip)
        self.clip_paste_btn = ttk.Button(flow, text=actions.SAVE_PASTE, command=self.paste_clip)
        self.clip_to_btn = ttk.Button(flow, text=actions.SAVE_COPY_TO, command=self._copy_to)
        groups = ((self.rename_btn, self.title_btn, self.money_btn, self.unstuck_btn,
                   self.planet_btn),
                  (self.learn_btn, self.settlement_btn, self.raw_btn),
                  (self.clip_copy_btn, self.clip_paste_btn, self.clip_to_btn),
                  (self.duplicate_btn, self.mission_btn, self.pilot_btn, self.purple_btn))
        for group in groups:
            for n, b in enumerate(group):
                flow.add(b, group=n == 0)
        # made after the buttons, so Tab reaches them first
        clear_sort = ttk.Button(top, text="Clear sort", command=app.clear_sort)
        clear_sort.pack(side="right", anchor="n")   # on the right, as on every page
        flow.pack(side="left", fill="x", expand=True, padx=(0, 8))
        # the platforms listed, as every save list's
        self.filter = savelist.SaveFilter(app, "saves", self._refill_saves)
        self.platform_bar = self.filter.bar(self, sort=False)
        self.platform_bar.pack(fill="x", pady=(8, 0))
        # the groups of buttons a right-click lists, Clear sort (of the table) left out
        self._groups = groups
        self.on_read_only()
        tf, self.tree = scrolled_tree(self, cols, show_tree=True, height=24)   # the dot's column
        tf.pack(fill="both", expand=True, pady=(8, 0))
        # Ctrl+C copies the rows selected, as every list does (what is selected); Ctrl+V pastes a
        # whole-save clip into every save selected (a text box keeps its own)
        copies_rows(self.tree)
        bind_letters(self, app.bind_all, {"<Control-v>": self.key_paste, "<Control-V>": self.key_paste})
        app.clipboard.listen(self._buttons)
        self.sorter = make_sortable(self.tree, modes={"version": RELEASE_SORTS})
        follows_sorting(clear_sort, self.tree)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # the clipboard line coloured for the saves selected (paste_check)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.app.clip_check_soon(), add="+")
        # one save selected is the save picked: the pages with a save box follow it
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._picked(), add="+")
        self.tree.bind("<ButtonRelease-1>", self._clicked, add="+")
        # Base parts by kind over its cell (need 50: a workshop draft stands out)
        cell_tips(self.tree, "parts", self.parts_tip)
        cell_tips(self.tree, "where", self.where_tip)     # the whole sentence, glyphs too
        cell_tips(self.tree, "name", self.name_tip)       # what "+ Expedition" means
        self._stands_for = None             # the save the selection here stands for now
        # right-click: the buttons' actions (On the saves-page, right-click
        # menu with similar options as the buttons above please)
        self.menu: tk.Menu | None = None
        bind_context(self.tree, self._on_right, add="+")
        self.note = ttk.Label(self, style="Muted.TLabel", wraplength=900, justify="left")
        self.note.pack(anchor="w", pady=(6, 0))
        # the note as wide as the table above it ("about 15% as wide as
        # it could be"); ``wrap_note(width)`` wraps it at a width
        self.wrap_note = wrap_to(self.note, tf, pad=16, floor=300)
        self.rows: dict = {}
        self._buttons()
        # "2 days ago" stays true while the window is open: again each minute (on the main
        # window, which outlives the page)
        self.app.after(AGES_MS, self._ages)

    def _one_selected(self):
        sel = self.tree.selection()
        row = self.rows.get(sel[0]) if len(sel) == 1 else None
        return row.place if row is not None else None

    def _picked(self) -> None:
        """A save selected here is the save picked, when the selection now stands for another
        save than before: a new read selects the same rows again, which picks nothing
        (it took over the save picked since on another page)."""
        place = self._one_selected()
        if place is not None and place != self._stands_for:
            self.app.pick_save(place)
        self._stands_for = place

    def _clicked(self, _event) -> None:
        """A click on a save picks it, even the one selected here already."""
        place = self._one_selected()
        if place is not None:
            self.app.pick_save(place)
        self._stands_for = place

    def on_read_only(self) -> None:
        self._buttons()

    def _buttons(self) -> None:
        """Each button on for the saves it acts on (check if there are other
        buttons that need to be greyed out depending on the situation): one save selected,
        Currencies... one or more (job 18); what changes a save off while the game runs, Raw
        view... (it only reads) not."""
        tree = getattr(self, "tree", None)
        n = len([i for i in tree.selection() if i in self.rows]) if tree is not None else 0
        changes = not self.app.read_only
        for b in (self.rename_btn, self.title_btn, self.unstuck_btn, self.planet_btn,
                  self.mission_btn, self.settlement_btn, self.duplicate_btn, self.pilot_btn):
            b.state(["!disabled"] if n == 1 and changes else ["disabled"])
        # greyed, saying why, for a save that has them
        from . import itemactions
        sel = tree.selection() if tree is not None else ()
        row = self.rows.get(sel[0]) if n == 1 and sel else None
        has = travel.PURPLE_HAS if row is not None and row.purple else ""
        self.purple_btn.state(["!disabled"] if n == 1 and changes and not has else ["disabled"])
        itemactions.tip(self.purple_btn, has)
        self.money_btn.state(["!disabled"] if n and changes else ["disabled"])
        self.raw_btn.state(["!disabled"] if n == 1 else ["disabled"])
        self._clip_state(n, changes)
        self._learn_state()

    def _clip_state(self, n: int, changes: bool) -> None:
        """Copy (and Copy to other saves...) take one save; Paste one or more, while the
        clipboard holds a whole save's clip, greyed saying why."""
        from . import itemactions
        self.clip_copy_btn.state(["!disabled"] if n == 1 else ["disabled"])
        self.clip_to_btn.state(["!disabled"] if n == 1 and changes else ["disabled"])
        why = self.paste_why(n)
        clip = self.app.clipboard.clip
        if not why and clip is not None and clip.kind == clipboard.ASSETS:
            why = "assets copied: Ctrl+V pastes them into the saves selected"
        self.clip_paste_btn.state(["!disabled"] if changes and not why else ["disabled"])
        itemactions.tip(self.clip_paste_btn, why)

    def paste_why(self, n: int | None = None) -> str:
        """Why the clipboard cannot be pasted into the saves selected here ("" when it can):
        it holds no whole save's clip, or no save is selected. The clipboard line's colour
        may ask this page so too."""
        from . import itemactions
        clip = self.app.clipboard.clip
        if clip is None:
            return itemactions.CLIP_EMPTY
        if clip.kind not in (saveclip.KIND, clipboard.ASSETS):
            return "the clipboard holds nothing that goes into whole saves"
        if n is None:
            n = len([i for i in self.tree.selection() if i in self.rows])
        return "" if n else "select one save or more"

    def paste_check(self, clip) -> str | None:
        """Whether ``clip`` can be pasted into the saves selected here, for the clipboard
        line's colour: None (no colour) with no clip or no save selected, "" when it can, else
        why not. Only what is known without reading the saves: a save may still be left out
        when the paste reads it."""
        if clip is None:
            return None
        n = len([i for i in self.tree.selection() if i in self.rows])
        if not n:
            return None
        if self.app.read_only:
            return "No Man's Sky is running"
        if clip.kind not in (saveclip.KIND, clipboard.ASSETS):
            return "the clipboard holds nothing that goes into whole saves"
        return ""

    def _learn_state(self) -> None:
        """Learn from another save... takes exactly one save (The button
        should be greyed out unless exactly one save is selected)."""
        tree = getattr(self, "tree", None)
        one = tree is not None and len([i for i in tree.selection() if i in self.rows]) == 1
        self.learn_btn.state(["!disabled"] if one and not self.app.read_only else ["disabled"])

    def _on_right(self, e) -> None:
        menu = self.row_menu(self.tree.identify_row(e.y), listmenus.column_at(self.tree, e.x))
        if menu is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def row_menu(self, iid: str, column: str = "") -> tk.Menu | None:
        """The menu of row ``iid`` ("" for none: no menu) at ``column``. The row is selected,
        unless it is one of several selected (they all stay); then each button's action, row
        by row, in its words, greyed when the button is: made from the buttons, so the two
        always agree; last, sorting by the column, as on the Assets and Unlocks pages.
        """
        if not iid or not self.tree.exists(iid):
            return None
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        self._buttons()                 # the selection's event comes later; the states now
        if self.menu is not None:       # a new one each time: popup keeps what it greyed
            self.menu.destroy()
        self.menu = menu = tk.Menu(self, tearoff=False)
        from . import itemactions
        for row in self._groups:
            if row and menu.index("end") is not None:
                menu.add_separator()
            for b in row:
                off = b.instate(["disabled"])
                why = itemactions.tip_of(b) if off else ""      # greyed saying why
                menu.add_command(label=f"{b.cget('text')}: {why}" if why else str(b.cget("text")),
                                 command=b.invoke, state="disabled" if off else "normal")
        # where its player is, as a glyphs.had.sh page; only reads
        row = self.rows.get(iid)
        url = goto.where_url(row.player if row is not None else None)
        menu.add_separator()
        menu.add_command(label=itemactions.COPY_LOCATION if url
                         else f"{itemactions.COPY_LOCATION}: the save does not say where",
                         command=lambda: itemactions.put_on_clipboard(self.app, url),
                         state="normal" if url else "disabled")
        heading = self.sorter.titles.get(column, "")     # the heading, not its sort arrow
        if heading:
            listmenus.sort_entry(menu, self.tree, column, heading)
        return menu

    def _selected(self):
        """The one save selected; with several, none, and the user is told."""
        sel = self.tree.selection()
        if len(sel) > 1:
            self.app.set_status("This acts on one save: select only one save.")
            return None
        row = self.rows.get(sel[0]) if sel else None
        if row is None:
            self.app.set_status("Select a save first.")
        return row

    def _rename(self) -> None:
        row = self._selected()
        if row is not None:
            actions.rename_save(self.app, row.place, row.name)

    def _title(self) -> None:
        row = self._selected()
        if row is not None:
            actions.choose_title(self.app, row.place)

    def _money(self) -> None:
        rows = [self.rows[i] for i in self.tree.selection() if i in self.rows]
        if len(rows) > 1:                   # several at once (job 18)
            actions.set_currencies_many(self.app, [r.place for r in rows])
            return
        row = self._selected()
        if row is not None:
            actions.set_currencies(self.app, row.place)

    def _unstuck(self) -> None:
        row = self._selected()
        if row is not None:
            actions.get_unstuck(self.app, row.place)

    def _planet(self) -> None:
        row = self._selected()
        if row is not None:
            actions.go_to_planet(self.app, row.place)

    def _mission(self):
        row = self._selected()
        if row is not None:
            return actions.fix_mission(self.app, row.place)
        return None

    def _unlock_pilot(self):
        """The selected save's next locked squadron pilot slot, unlocked (need 42); held with
        the other changes until Apply All Changes."""
        from .. import copies
        row = self._selected()
        if row is not None:
            return actions.run_edit(self.app, row.place, copies.unlock_pilot_slot)
        return None

    def _unlock_purple(self):
        """Purple systems unlocked for the selected save's game it loads
        ("Flag + say what's missing"): travel.unlock_purple, its question
        saying when the ship lacks the Atlantid Drive; held until Apply All Changes."""
        row = self._selected()
        if row is not None:
            return actions.run_edit(self.app, row.place, travel.unlock_purple,
                                    title="Unlock purple systems")
        return None

    def _typing(self, widget) -> bool:
        """Whether a key goes to a text box (its own copy and paste), another window or another
        page."""
        top = getattr(widget, "winfo_toplevel", None)
        return getattr(self.app, "current", "") != "saves" or top is None \
            or top() is not self.app or types_in(widget)

    def key_paste(self, event) -> str | None:
        """Ctrl+V: the clipboard's whole-save clip into every save selected."""
        if self._typing(event.widget):
            return None
        self.paste_clip()
        return "break"

    def copy_clip(self):
        """The one save selected's clip (its title and banner) on the clipboard."""
        row = self._selected()
        if row is not None:
            return actions.copy_save_clip(self.app, row.place)
        return None

    def paste_clip(self) -> int:
        """The clipboard's whole-save clip pasted into every save selected, each its own
        change; refused, saying why, when it cannot be."""
        if self.app.read_only:
            self.app.set_status("Close No Man's Sky to change anything.")
            return 0
        why = self.paste_why()
        if why:
            self.app.set_status(f"Nothing pasted: {why}.")
            return 0
        rows = self._all_selected()
        clip = self.app.clipboard.clip
        if clip.kind == clipboard.ASSETS:       # assets copied on the Assets page
            return actions.paste_many_saves(self.app, list(clip.payload),
                                            [r.place for r in rows])
        return actions.paste_save_clip(self.app, clip, [r.place for r in rows])

    def _copy_to(self) -> int:
        row = self._selected()
        if row is not None:
            return actions.copy_save_to(self.app, row.place)
        return 0

    def _all_selected(self) -> list:
        """Every save selected (several at once with Ctrl or Shift: job 18)."""
        rows = [self.rows[i] for i in self.tree.selection() if i in self.rows]
        if not rows:
            self.app.set_status("Select a save first.")
        return rows

    def _learn(self) -> None:
        row = self._selected()                  # exactly one
        if row is not None:
            actions.learn_from(self.app, row.place)

    def _settlement(self) -> None:
        row = self._selected()
        if row is not None:
            actions.copy_from_save(self.app, row.place)

    def _duplicate(self):
        row = self._selected()
        if row is not None:
            return actions.duplicate_save(self.app, row.place)
        return None

    def _raw(self):
        row = self._selected()
        if row is None:
            return None
        snap = self.app.snapshot
        name = row.name or "unnamed save"
        return rawview.open_view(self.app, row.place,
                                 snap.save_label(row.place, name) if snap is not None else name)

    def on_snapshot(self, snap) -> None:
        """A new read: listed at once when the page is in view, else when it is next shown
        (responsiveness: a page out of view filled on every read, after
        every change)."""
        self._snap = snap
        if self.app.current == "saves":
            self._stale = False
            self._fill_rows(snap)
        else:
            self._stale = True

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._stale = False
            self._fill_rows(self._snap)

    def _ages(self) -> None:
        """Each save's Last saved, its "how long ago" as it is now, while the page shows."""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self.app.current == "saves":
            now = time.time()
            for iid, row in self.rows.items():
                if self.tree.exists(iid):
                    self.tree.set(iid, "saved", present.saved_text(row.saved_at, now))
        self.app.after(AGES_MS, self._ages)

    def _refill_saves(self) -> None:
        if getattr(self, "_snap", None) is None:
            return
        if self.app.current == "saves":
            self._fill_rows(self._snap)
        else:
            self._stale = True

    def parts_tip(self, iid: str) -> str:
        """The Base parts cell's tooltip: the save's parts by kind (need 50)."""
        row = self.rows.get(iid)
        return construction.split_text(row.parts_by) if row is not None and row.parts_by else ""

    def where_tip(self, iid: str) -> str:
        """The Current location cell's tooltip: where the player is in one sentence, with the
        galaxy and the portal glyphs (as the Assets page's Where you are)."""
        row = self.rows.get(iid)
        snap = getattr(self, "_snap", None)
        if row is None or not row.player or snap is None:
            return ""
        galaxy = present.galaxy_text(snap.data, row.player["galaxy"])
        return goto.where_sentence(row.player, snap.save_label(row.place, row.name), galaxy)

    def name_tip(self, iid: str) -> str:
        """The Save cell's tooltip: for a save that keeps an expedition part, what that is."""
        row = self.rows.get(iid)
        snap = getattr(self, "_snap", None)
        if row is None or snap is None or not has_expedition_part(snap, row.place):
            return ""
        return EXPEDITION_PART

    def _fill_rows(self, snap) -> None:
        # a new read keeps the order chosen and the saves selected
        chosen = {self.rows[i].place for i in self.tree.selection() if i in self.rows}
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        owned: dict = {}
        for c in snap.index.copies:
            owned[c.place] = owned.get(c.place, 0) + 1
        marks = dots.Marks(self.app.held)
        for n, row in enumerate(self.filter.visible(snap.saves)):
            version = row.release
            n_account = (snap.accounts or {}).get(row.place.folder)
            self.rows[f"r{n}"] = row
            self.tree.insert("", "end", iid=f"r{n}", image=dots.image(self.app, marks.of(row.place)),
                             values=(
                (row.name or "unnamed save") + (EXPEDITION_MARK if has_expedition_part(
                    snap, row.place) else ""),
                present.platform_name(row.place) + (f" account {n_account}" if n_account else ""),
                row.place.slot, row.mode,
                f"{row.play_time / 3600:,.1f}",
                present.saved_text(row.saved_at),
                version, goto.short_where(row.player), f"{owned.get(row.place, 0):,}",
                "" if row.parts is None else construction.parts_text(row.parts,
                                                                     row.parts_by or {}),
                # what it may still build (need 49)
                "" if row.parts is None else f"{construction.parts_left(row.parts):,}",
                "" if row.readable else "Savecraft can't read it (the game may still "
                                         "load it)"))
        self.sorter.again()
        keep = [iid for iid, row in self.rows.items() if row.place in chosen]
        if keep:
            self.tree.selection_set(keep)
            self.tree.see(keep[0])
        self._buttons()
        self.note.configure(text="Game version is the release that writes the save, from the game "
                                 f"data. Savecraft edits saves of game {writer.OLDEST} and newer "
                                 f"(one older than {writer.SUPPORTED} after a question; one newer "
                                 f"after a warning); load one older than {writer.OLDEST} in the "
                                 "game and save it there first. Base parts: what the game counts against its limit of "
                                 f"{construction.LIMIT:,} for a whole save ({construction.WHAT_COUNTS}"
                                 "); at the limit it builds nothing more, and Parts left says how many it may "
                                 "still build. A count with "
                                 "(draft ...) after it: that many are the corvette workshop's "
                                 "draft, its work in progress; finish or cancel it there. Point "
                                 "at a count to see it by kind.")


#: The Vault section's switch (storage "always included in full
#: backups", a switch to turn it off).
STORAGE_BACKUP = "Back up the asset storage with full backups"


class SettingsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        s = app.settings
        self.theme = tk.StringVar(value=s.theme)
        # it scrolls: in a small window its last sections were out of reach
        from .scrolling import Scrolled
        self.scroller = Scrolled(self, app)       # not "view": a page's view() is Back's
        self.scroller.pack(fill="both", expand=True)
        body = self.scroller.inner
        ttk.Label(body, text="Settings", font=app.f["title"]).pack(anchor="w")

        box = ttk.LabelFrame(body, text="Look", padding=10)
        box.pack(fill="x", pady=(10, 0))
        for value, label in (("system", "As System"), ("light", "Light"), ("dark", "Dark")):
            ttk.Radiobutton(box, text=label, value=value, variable=self.theme,
                            command=self._save).pack(side="left", padx=(0, 12))

        # what the game data carried with Savecraft covers; nothing to choose (S48)
        data = ttk.LabelFrame(body, text="Game data", padding=10)
        data.pack(fill="x", pady=(10, 0))
        self.data_note = ttk.Label(data, style="Muted.TLabel", wraplength=800, justify="left")
        self.data_note.pack(anchor="w")
        # each note as wide as the page less its box's edges (Why does the
        # text fill only the left-side???)
        edges = px(self, 32)
        wrap_to(self.data_note, self, pad=edges)

        # the vault in use, and a way to another (for the beta)
        vault = ttk.LabelFrame(body, text="Vault", padding=10)
        vault.pack(fill="x", pady=(10, 0))
        self.vault_note = ttk.Label(vault, justify="left")
        self.vault_note.pack(anchor="w")
        wrap_to(self.vault_note, self, pad=edges)
        vrow = ttk.Frame(vault)
        vrow.pack(fill="x", pady=(8, 0))
        self.choose_btn = ttk.Button(vrow, text="Choose vault folder...",
                                     command=lambda: (actions.choose_vault(app),
                                                      self._show_vault()))
        self.choose_btn.pack(side="left")
        self.shared_btn = ttk.Button(vrow, text="Use NMS Save Vault's",
                                     command=lambda: (actions.use_shared_vault(app),
                                                      self._show_vault()))
        self.shared_btn.pack(side="left", padx=6)
        # a full backup of every save folder into the vault, now
        from . import backups
        self.full_backup_btn = ttk.Button(vrow, text=backups.FULL_TITLE,
                                          command=lambda: backups.full_backup(app))
        self.full_backup_btn.pack(side="left")
        # the welcome's zip of every save folder, outside the vault, here too: once the welcome
        # was hidden it could not be made
        from .welcome import BACK_UP
        self.zip_btn = ttk.Button(vrow, text=BACK_UP, command=lambda: backups.zip_saves(app))
        self.zip_btn.pack(side="left", padx=6)
        # what is parked goes with every full backup unless turned off
        self.backup_storage = tk.BooleanVar(value=s.backup_storage != "0")
        self.backup_storage_box = ttk.Checkbutton(
            vault, text=STORAGE_BACKUP, variable=self.backup_storage,
            command=self._toggle_storage_backup)
        self.backup_storage_box.pack(anchor="w", pady=(8, 0))
        # the switch's own note, as wide as the page as every Settings note is
        self.storage_note = ttk.Label(
            vault, text="What you park in storage is kept in this vault. Each full backup keeps a "
                        "dated copy of it too; Put back an older storage..., on the Storage "
                        "page, brings one back.",
            style="Muted.TLabel", wraplength=800, justify="left")
        self.storage_note.pack(anchor="w", pady=(4, 0))
        wrap_to(self.storage_note, self, pad=edges)
        vabout = ttk.Label(vault, text="Before Savecraft changes a save it keeps a copy of it "
                                       "in this vault. With NMS Save Vault installed, Savecraft "
                                       "uses its vault; choose another folder only when the "
                                       "History page shows none of NMS Save Vault's backups.",
                           style="Muted.TLabel", wraplength=800, justify="left")
        vabout.pack(anchor="w", pady=(8, 0))
        wrap_to(vabout, self, pad=edges)
        self._show_vault()

        cache = ttk.LabelFrame(body, text="Cache", padding=10)
        cache.pack(fill="x", pady=(10, 0))
        self.cache_note = ttk.Label(cache, wraplength=800, justify="left")
        self.cache_note.pack(side="left")
        self.clear_btn = ttk.Button(cache, text="Clear", command=self._clear)
        self.clear_btn.pack(side="right")
        # wrapped short of Clear beside it: a long cache folder pushed the button out of sight
        wrap_to(self.cache_note, self, pad=edges + self.clear_btn.winfo_reqwidth() + px(self, 8))

        # page tips: on again here too, not only through a page's "?" (GGF 2026-12-26)
        help_box = ttk.LabelFrame(body, text="Help", padding=10)
        help_box.pack(fill="x", pady=(10, 0))
        self.page_tips = tk.BooleanVar(value=not s.page_tips_hidden)
        ttk.Checkbutton(help_box, text="Show page tips: how to use a page, the first time you "
                                       "open it", variable=self.page_tips,
                        command=self._toggle_tips).pack(anchor="w")
        tips_note = ttk.Label(help_box, text="Each page's ? button, at its top right, shows "
                                             "its tip again. A page new in an update shows "
                                             "its tip once, even with tips off.",
                              style="Muted.TLabel",
                              wraplength=800, justify="left")
        tips_note.pack(anchor="w", pady=(6, 0))
        wrap_to(tips_note, self, pad=edges)

        # a newer Savecraft, as NMS Save Vault checks for its own
        newer = ttk.LabelFrame(body, text="Newer versions", padding=10)
        newer.pack(fill="x", pady=(10, 0))
        row = ttk.Frame(newer)
        row.pack(fill="x")
        self.update_check = tk.BooleanVar(value=s.update_check == updates.ON)
        ttk.Checkbutton(row, text="Check GitHub for a newer Savecraft once a day, at startup",
                        variable=self.update_check, command=self._toggle_updates).pack(side="left")
        ttk.Button(row, text="Check now", command=self._check_now).pack(side="right")
        network = ttk.Label(newer, text="The only thing Savecraft uses the network for. Nothing "
                                        "about you or your saves is sent, and nothing is "
                                        "downloaded unless you choose Install update.",
                            style="Muted.TLabel", wraplength=800, justify="left")
        network.pack(anchor="w", pady=(8, 0))
        wrap_to(network, self, pad=edges)

        # errors.log, for a bug report
        report = ttk.LabelFrame(body, text="Bug reports", padding=10)
        report.pack(fill="x", pady=(10, 0))
        from .. import config
        from .errorlog import NAME
        self.errors_folder = config.app_dir()
        self.errors_note = ttk.Label(
            report, wraplength=800, justify="left",
            text=f"Savecraft writes every error to {NAME} in its folder, "
                 f"{self.errors_folder}. Attach it to a bug report: it holds no account "
                 f"number and not your user name.")
        self.errors_note.pack(side="left")
        self.errors_btn = ttk.Button(report, text="Open the folder",
                                     command=lambda: self._open_folder(self.errors_folder))
        self.errors_btn.pack(side="right")
        wrap_to(self.errors_note, self,
                pad=edges + self.errors_btn.winfo_reqwidth() + px(self, 8))
        self._describe()

    def _open_folder(self, folder: Path) -> None:
        """Show ``folder`` in the computer's file manager (made first, if no error came yet)."""
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(folder)            # noqa:  - a folder of Savecraft's own
            else:
                import subprocess
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([opener, str(folder)])     # noqa:
        except OSError as exc:
            messagebox.showinfo("Open folder",
                                f"The folder could not be opened: {actions.why(exc)}",
                                parent=self)

    def _toggle_tips(self) -> None:
        """Page tips on: every page's tip comes once more on its next visit; off: as the tip's
        own "Don't show page tips again"."""
        from . import pagehelp
        if self.page_tips.get():
            self.app.keep_settings(replace(self.app.settings, page_tips_hidden="",
                                           page_tips_seen=""))
        else:
            self.app.keep_settings(replace(self.app.settings,
                                           page_tips_hidden=pagehelp.hide_value()))

    def on_show(self) -> None:
        self.update_check.set(self.app.settings.update_check == updates.ON)
        self.page_tips.set(not self.app.settings.page_tips_hidden)
        self._show_vault()

    def _show_vault(self) -> None:
        self.vault_note.configure(text=actions.vault_words(self.app))
        # a test run's vault stays: the title says it
        testing = getattr(self.app, "_test_vault", None) is not None
        self.choose_btn.state(["disabled"] if testing else ["!disabled"])
        self.shared_btn.state(["!disabled"] if self.app.settings.vault and not testing
                              else ["disabled"])

    def _toggle_storage_backup(self) -> None:
        on = bool(self.backup_storage.get())
        self.app.keep_settings(replace(self.app.settings, backup_storage="" if on else "0"))
        self.app.set_status("Full backups take what you parked in storage along." if on else
                            "Full backups leave what you parked in storage out.")

    def _toggle_updates(self) -> None:
        from . import updating
        updating.set_on(self.app, bool(self.update_check.get()))
        self.app.set_status("Savecraft checks for a newer version once a day, at startup."
                            if self.app.settings.update_check == updates.ON
                            else "Savecraft does not check for newer versions.")

    def _check_now(self) -> None:
        from . import updating
        updating.check_now(self.app)
        self.on_show()

    def on_snapshot(self, snap) -> None:
        self._describe()

    def _describe(self) -> None:
        root = self.app.settings.game_data_dir()
        if root is None:
            self.data_note.configure(text="No game data came with Savecraft: items and types "
                                          "are shown by their ids. Install Savecraft again.")
        else:
            try:
                releases = ", ".join(s.release for s in gamedata.sets(root))
                self.data_note.configure(text=f"Names, icons and rules of game releases "
                                              f"{releases}, carried with Savecraft.")
            except gamedata.GameDataError as exc:
                self.data_note.configure(text=f"The game data cannot be read: {exc}. Install "
                                              f"Savecraft again.")
        folder = self.app.cache_dir
        size = files = 0
        if folder.is_dir():
            for entry in os.scandir(folder):
                if entry.is_file():
                    files += 1
                    size += entry.stat().st_size
        self.cache_note.configure(text=f"{files:,} save versions read, {size / 1e6:,.1f} MB in "
                                       f"{folder}. Clearing only makes the next start slower.")
        # nothing to clear: greyed (check if there are other buttons that
        # need to be greyed out depending on the situation)
        self.clear_btn.state(["!disabled"] if files else ["disabled"])

    def _save(self) -> None:
        settings = replace(self.app.settings, theme=self.theme.get())
        if settings != self.app.settings:
            self.app.apply_settings(settings)
        self._describe()

    @waits                               # thousands of files deleted
    def _clear(self) -> None:
        folder = self.app.cache_dir
        if folder.is_dir() and folder.name == "cache":
            shutil.rmtree(folder, ignore_errors=True)
        self._describe()


#: What an unlock for an account changed, said where a change's saves are,
#: its platform named (a Steam and an Xbox account may both be unlocked).
ACCOUNT = "the {platform} account (every save)"


def account_words(folder, platform: str | None) -> str:
    """The account of the save folder ``folder`` (``platform`` as a change keeps it; None:
    told by the folder) as the Changes page names it."""
    if platform is None:
        try:
            platform = api.platform_of(folder)
        except (OSError, ValueError):
            platform = ""
    name = ("Xbox" if platform == "xbox" else "GOG" if platform == "steam" and folder
            and Path(folder).name == present.GOG_FOLDER else "Steam" if platform == "steam"
            else "")
    return ACCOUNT.format(platform=name).replace("the  account", "the account")


def slot_text(change: dict) -> str:
    """The slots a change wrote: its own, then the others of a move; none for an account's
    unlock."""
    if change.get("unlock") is not None:
        return ""
    return ", ".join(str(s.get("slot", "")) for s in [change, *change.get("also", [])])


def undo_entry(change: dict | None) -> tuple[str, bool]:
    """The right-click entry for a past change: "Undo", or why it cannot be (greyed), as
    Undo the selected one says it."""
    if change is None:
        return "Undo", False
    if change.get("gone"):
        return "Undo: no longer in your save", False
    if change.get("undone") or change.get("undoes"):
        return "Undo: cannot be undone here", False
    if writer.is_duplicate(change):
        return "Undo: delete the copy in the game's load screen", False
    if not change.get("undoable"):
        return "Undo: undo the newer changes to that save first", False
    return "Undo", True


def compare_entry(change: dict | None) -> tuple[str, bool]:
    """The right-click entry for Compare with before... of a past change, and whether it can
    be pressed, as its button: a change of a save, not an undo, not an
    account's unlock."""
    label = "Compare with before..."
    if change is None:
        return label, False
    if change.get("undoes"):
        return f"{label}: not for an undo", False
    if change.get("unlock") is not None:
        return f"{label}: it changed no save", False
    return label, True


class ChangesPage(ttk.Frame):
    """The changes not applied yet, newest first: Apply All Changes writes them, Undo takes
    back the newest. Below, what Savecraft wrote to your saves, each with its own undo (the
    core puts back what the slots held before)."""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        ttk.Label(self, text="Changes", font=app.f["title"]).pack(anchor="w")

        # two lists, each under its own heading: this session's, and the past ones, split
        # by a line the user drags (we need to be able to enlarge / reduce the
        # Pending Changes area. I expected a drag line)
        self.split = ttk.PanedWindow(self, orient="vertical")
        self.split.pack(fill="both", expand=True)
        top, below = ttk.Frame(self.split), ttk.Frame(self.split)
        self.split.add(top, weight=1)
        self.split.add(below, weight=2)
        pending = ttk.Frame(top, padding=(0, 10, 0, 0))
        pending.pack(fill="x")
        ttk.Label(pending, text="Pending changes", font=app.f["h2"]).pack(side="left")
        ttk.Label(pending, text="   this session: made here, in no save until you apply them",
                  style="Muted.TLabel").pack(side="left", pady=(4, 0))
        wait = ttk.Frame(top, padding=(0, 6, 0, 0))
        wait.pack(fill="x")
        self.apply_btn = ttk.Button(wait, text="Apply All Changes", style="Accent.TButton",
                                    command=lambda: actions.apply_all(self.app))
        self.apply_btn.pack(side="left")
        self.back_btn = ttk.Button(wait, text="Undo", command=lambda: actions.undo_held(self.app))
        self.back_btn.pack(side="left", padx=(8, 0))
        # it says what it does, drop every change not written yet
        self.discard_btn = ttk.Button(wait, text="Discard all pending changes",
                                      command=lambda: actions.discard_held(self.app))
        self.discard_btn.pack(side="left", padx=(8, 0))
        self.held_note = ttk.Label(wait, style="Muted.TLabel")
        self.held_note.pack(side="left", padx=(10, 0))
        # its columns do not sort: the headings do not light up
        tf, self.held_tree = scrolled_tree(top, [("n", "#", 40), ("what", "Change", 520),
                                                 ("saves", "Saves", 300)], height=7,
                                           style="Fixed.Treeview")
        tf.pack(fill="both", expand=True, pady=(8, 8))

        past = ttk.Frame(below, padding=(0, 10, 0, 0))
        past.pack(fill="x")
        ttk.Label(past, text="Past changes", font=app.f["h2"]).pack(side="left")
        ttk.Label(past, text="   applied this session and in earlier sessions; kept after "
                             "Savecraft closes, so you can undo them later. Greyed: no longer "
                             "in your save", style="Muted.TLabel").pack(side="left", pady=(4, 0))
        bar = ttk.Frame(below, padding=(0, 6, 0, 0))
        bar.pack(fill="x")
        self.undo_btn = ttk.Button(bar, text="Undo the selected one", command=self._undo)
        self.undo_btn.pack(side="left")
        self.compare_btn = ttk.Button(bar, text="Compare with before...",
                                      command=self.compare_before)
        self.compare_btn.pack(side="left", padx=(8, 0))
        self.clear_btn = ttk.Button(bar, text="Clear the list...", command=self.clear_past)
        self.clear_btn.pack(side="left", padx=(8, 0))
        self.before: BeforeWindow | None = None     # the one Compare with before... opened
        ttk.Label(bar, text="what was applied together is undone together; the newest change "
                            "to a save first", style="Muted.TLabel").pack(side="left", padx=(10, 0))
        cols = [("when", "When", 140), ("what", "What", 420), ("save", "Save", 220),
                ("slot", "Slot", 50), ("state", "Now", 140)]
        tf, self.tree = scrolled_tree(below, cols, height=14, style="Fixed.Treeview")
        tf.pack(fill="both", expand=True, pady=(8, 0))
        # one change is undone at a time (a move is one row): one is selected
        self.tree.configure(selectmode="browse")
        app.paint_tag(self.tree, "gone", foreground="muted")
        self.rows: dict = {}
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # right-click: Undo, a past one's Compare with before...
        self.menu = tk.Menu(self, tearoff=False)
        for tree in (self.tree, self.held_tree):
            bind_context(tree, lambda e, t=tree: self._on_right(t, e))
        self.on_held()
        self.on_read_only()

    def on_read_only(self) -> None:
        off = ["disabled"] if self.app.read_only else ["!disabled"]
        self.apply_btn.state(off if self.app.held else ["disabled"])
        self._buttons()
        if self.before is not None and self.before.winfo_exists():
            self.before._buttons()

    def _buttons(self) -> None:
        """The past changes' buttons on for the change selected they act on (check if there are other
        buttons that need to be greyed out depending on the
        situation): Undo the selected one as its right-click Undo (the row's Now says why
        not), off while the game runs; Compare with before... for a change of a save (not an
        undo, not an account's unlock); Clear the list... while it lists any."""
        sel = self.tree.selection()
        change = self.rows.get(sel[0]) if sel else None
        undo = change is not None and undo_entry(change)[1] and not self.app.read_only
        self.undo_btn.state(["!disabled"] if undo else ["disabled"])
        self.compare_btn.state(["!disabled"] if compare_entry(change)[1] else ["disabled"])
        self.clear_btn.state(["!disabled"] if self.rows else ["disabled"])

    def on_held(self) -> None:
        store, snap = self.app.held, self.app.snapshot
        self.held_tree.delete(*self.held_tree.get_children())
        n = len(store)
        for i, change in reversed(list(enumerate(store.changes, 1))):
            saves = ", ".join(snap.save_label(p, store.save_name(p) or "") if snap else
                              f"[{present.place_code(p)}]" for p in change.places)
            if change.unlock is not None:
                saves = account_words(change.unlock[0], None)
            self.held_tree.insert("", "end", iid=f"h{i}", values=(i, change.what, saves))
        self.held_note.configure(
            text=f"{n} change{'s' if n != 1 else ''} not applied yet: no save has "
                 f"{'them' if n != 1 else 'it'} until you apply" if n else
                 "nothing waits: every change made here is in your saves")
        for b in (self.back_btn, self.discard_btn):
            b.state(["!disabled"] if n else ["disabled"])
        self.apply_btn.state(["!disabled"] if n and not self.app.read_only else ["disabled"])

    def on_snapshot(self, snap) -> None:
        self.on_held()                  # save names as read now
        # the list read now (a change written while the window read is listed at once),
        # what each is to its save as that read found (the next read tells a newer one);
        # read when in view, else when next shown (responsiveness)
        self._snap = snap
        if self.app.current == "changes":
            self._stale = False
            self._fill_past(snap)
        else:
            self._stale = True

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._stale = False
            self._fill_past(self._snap)

    def _fill_past(self, snap) -> None:
        self._fill(writer.marked(writer.changes(self.app.vault_root),
                                 getattr(snap, "change_states", None) or {}))

    def _fill(self, listed: list[dict]) -> None:
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for n, change in enumerate(listed):
            iid = f"c{n}"
            self.rows[iid] = change
            gone = bool(change.get("gone")) or bool(change.get("undone"))
            self.tree.insert("", "end", iid=iid, tags=("gone",) if gone else (), values=(
                time.strftime("%Y-%m-%d %H:%M", time.localtime(change.get("at", 0))),
                change.get("what", ""), self._saves_text(change), slot_text(change),
                state_text(change)))
        self._buttons()

    def _saves_text(self, change: dict) -> str:
        """The saves a change wrote, its own first: the others of a move by the names they
        had then, or (a change listed before those were kept) as they are called now."""
        if change.get("unlock") is not None:
            return account_words(change.get("folder"), change.get("platform"))
        names = [change.get("save", "")] + list(change.get("also_saves") or [])
        if len(names) == 1 and change.get("also"):
            snap = self.app.snapshot
            now = {(os.path.normcase(str(s.place.folder)), s.place.platform, s.place.slot):
                   s.member.save_name for s in (snap.live.saves if snap is not None else ())}
            names += [now.get((os.path.normcase(str(o.get("folder", ""))), o.get("platform"),
                               o.get("slot")), f"slot {o.get('slot')}")
                      for o in change["also"]]
        return ", ".join(n or "unnamed save" for n in names)     # a save never named too

    def clear_past(self) -> None:
        """Clear the list of past changes, after asking: those still in a save can no longer
        be undone here (the History page still gets things back from the vault)."""
        listed = list(self.rows.values())
        if not listed:
            self.app.set_status("There are no past changes to clear.")
            return
        kept = sum(1 for c in listed if c.get("undoable"))
        text = "Clear the list of past changes?"
        if kept:
            text += (f"\n\n{kept} of them {'is' if kept == 1 else 'are'} still in your saves and "
                     f"could be undone here; after clearing, {'it' if kept == 1 else 'they'} "
                     f"cannot. The vault still holds each save as it was before every change (unless you thinned it): the History page still gets "
                     f"things back.")
        if not messagebox.askyesno("Clear the list", text, parent=self,
                                   yes="Clear the list", no="Keep it"):
            return
        writer.clear_changes()
        self._fill([])

    def _on_right(self, tree, e) -> None:
        menu = self.row_menu(tree, tree.identify_row(e.y))
        if menu.index("end") is None:
            return
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def row_menu(self, tree, iid: str) -> tk.Menu:
        """The menu of row ``iid`` ("" for none) of ``tree`` (the past changes or the pending
        ones): the row is selected; Undo, or greyed with why it cannot be undone; a past one's
        Compare with before... too, greyed as its button."""
        menu = self.menu
        menu.delete(0, "end")
        if not iid or not tree.exists(iid):
            return menu
        tree.selection_set(iid)
        tree.focus(iid)
        if tree is self.tree:
            self._buttons()             # the selection's event comes later; the states now
            change = self.rows.get(iid)
            label, ok = undo_entry(change)
            ok = ok and not self.app.read_only
            menu.add_command(label=label, command=self._undo,
                             state="normal" if ok else "disabled")
            label, ok = compare_entry(change)       # it only reads: also while the game runs
            menu.add_command(label=label, command=lambda: self.compare_before(),
                             state="normal" if ok else "disabled")
        else:                                       # pending: taken back newest first
            ok = iid == f"h{len(self.app.held)}"
            menu.add_command(label="Undo" if ok else "Undo: the newest change first",
                             command=lambda: actions.undo_held(self.app),
                             state="normal" if ok else "disabled")
        return menu

    def _undo(self) -> None:
        sel = self.tree.selection()
        change = self.rows.get(sel[0]) if sel else None
        if change is None:
            self.app.set_status("Select a change first.")
        elif change.get("gone"):
            self.app.set_status("That change is no longer in your save: there is nothing to undo.")
        elif change.get("undone") or change.get("undoes"):
            self.app.set_status("That one cannot be undone from here.")
        elif writer.is_duplicate(change):
            self.app.set_status(writer.duplicate_undo_words(change))
        elif not change.get("undoable"):
            self.app.set_status("Undo the newer changes to that save first.")
        else:
            actions.undo_change(self.app, change)

    def compare_before(self) -> "BeforeWindow | None":
        """What differs between the selected change's save as it was just before it and the
        save now, in a window that brings back what went or changed (S50)."""
        sel = self.tree.selection()
        change = self.rows.get(sel[0]) if sel else None
        if change is None or change.get("undoes"):
            self.app.set_status("Select a change (not an undo) first.")
            return None
        if change.get("unlock") is not None:
            self.app.set_status("That one unlocked rewards for the account: it changed no save.")
            return None
        snap = self.app.snapshot
        here = (os.path.normcase(change.get("folder", "")), change.get("platform"),
                change.get("slot"))
        live_save = next((s for s in (snap.live.saves if snap is not None else ())
                          if (os.path.normcase(str(s.place.folder)), s.place.platform,
                              s.place.slot) == here), None)
        if live_save is None:
            self.app.set_status("That save is not in its slot now.")
            return None
        vault_root, cache = self.app.vault_root, self.app.cache_dir
        where = Path(change["vault"]) if change.get("vault") else vault_root

        def read():
            before = history.version_before(change, writer.APP, vault_root=vault_root)
            facts = None if before is None else history.read(before, vault_root=where,
                                                              cache_dir=cache)
            return before, facts
        try:
            before, facts = actions.busy(self.app, "Reading the save as it was before...", read)
        except history.NothingBefore:
            self.app.set_status("That change went into an empty slot: there was no save there "
                                "before it.")
            return None
        except (OSError, ValueError, api.StoreError, api.SaveDecodeError) as exc:
            self.app.set_status(version_unread(exc))
            return None
        if before is None or facts is None:
            self.app.set_status("The vault holds no copy of that save from before "
                                "this change: it may have been thinned, or it is in another "
                                "vault.")
            return None
        self.before = BeforeWindow(self.app, change, before, live_save,
                                   history.compare(facts, live_save.facts),
                                   history.item_changes(facts, live_save.facts),
                                   names=(facts.names, live_save.facts.names))
        return self.before


#: How a difference is said in the Before window: since then it went, changed or came.
SINCE = {"removed": "went", "changed": "changed", "added": "came"}


#: The Before window's button and menu entry.
BRING_BACK = "Get the selected back into the save now"

class BeforeWindow(tk.Toplevel):
    """A save as it was just before a past change, against the save now (S50): what went,
    changed or came, and the items whose amounts differ. What went or changed is brought back
    into the save as it is now, as the History page brings things back: a copy into a free
    slot (the one there now stays), a frigate onto the end of the fleet, an exocraft in place
    of the one there now after a question."""

    def __init__(self, app, change: dict, before, live_save, diffs, items, *,
                 names: tuple = (None, None)) -> None:
        super().__init__(app)
        self.app, self.change, self.before, self.live_save = app, change, before, live_save
        self.title(messagebox.window_title("Before this change"))
        snap = app.snapshot
        data = snap.data if snap is not None else None
        label = snap.save_label(live_save.place, live_save.member.save_name) if snap else ""
        self.when = (time.strftime("%Y-%m-%d %H:%M", time.localtime(before.saved_at))
                     if before.saved_at else "")
        saved = f" (saved {self.when})" if self.when else ""
        heading = ttk.Label(self, text=f"{label}: as it was before \u201c"
                                       f"{change.get('what', '')}\u201d{saved}, and now",
                            wraplength=px(self, 700), justify="left")
        self.heading = messagebox.heading(self, app, "Before this change", padx=12, pady=(12, 0))
        heading.pack(anchor="w", padx=12, pady=(12, 2))
        note = ttk.Label(self, text="Select what went or changed and bring it back into the save "
                                    "as it is now: a copy goes into a free slot, and the one "
                                    "there now stays.",
                         style="Muted.TLabel", wraplength=px(self, 700), justify="left")
        note.pack(anchor="w", padx=12)
        # the differences above the items, a line between them to drag
        # (need 30: "other places that could use a drag line")
        self.lists = ttk.PanedWindow(self, orient="vertical")
        self.lists.pack(fill="both", expand=True, padx=12, pady=(8, 4))
        tf, self.diffs = scrolled_tree(self.lists, [("since", "Since then", 100),
                                                    ("kind", "Kind", 110),
                                                    ("name", "Before", 230), ("now", "Now", 230)],
                                       height=10)
        self.diffs.configure(selectmode="extended")
        self.lists.add(tf, weight=3)
        # the words as wide as the list under them, the window's width less the same edges
        # (Why does the text fill only the left-side???)
        for words in (heading, note):
            wrap_to(words, tf, pad=px(self, 8), floor=px(self, 200))
        self.rows: dict = {}

        def named(a, held) -> str:      # an unnamed one as the game names it
            return present.version_name(a, held, data) if a is not None else ""
        for n, d in enumerate(diffs):
            self.rows[f"d{n}"] = d
            self.diffs.insert("", "end", iid=f"d{n}", values=(
                SINCE.get(d.kind, d.kind), present.SINGULAR.get(d.asset.kind, d.asset.kind),
                named(d.before if d.kind != "added" else None, names[0]),
                named(d.asset if d.kind != "removed" else None, names[1])))
        itf, self.items = scrolled_tree(self.lists, [("item", "Item", 260),
                                                     ("before", "Before", 100),
                                                     ("now", "Now", 100)], height=7)
        self.lists.add(itf, weight=2)
        for n, (item, kind, was, now) in enumerate(items[:500]):
            found = data.item(item, kind) if data is not None else None
            self.items.insert("", "end", iid=f"i{n}", values=(
                found.name if found is not None else present.item_label(item),
                f"{was:,.0f}", f"{now:,.0f}"))
        bar = ttk.Frame(self, padding=12)
        bar.pack(fill="x")
        # named as History's Get it back into the save now: both hold the change
        self.back_btn = ttk.Button(bar, text=BRING_BACK, style="Accent.TButton",
                                   command=self.bring_back)
        self.back_btn.pack(side="left")
        self.diffs.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # its button, on the differences; the items that differ have nothing to do
        listmenus.on_right(self.diffs, self.diff_menu)
        self._buttons()
        ttk.Button(bar, text="Close", command=self.destroy).pack(side="right")
        centre_over(self, app)
        closes_on_escape(self)

    def _can_bring(self) -> tuple[bool, str]:
        """Whether something picked can come back (what went or changed, of a kind that is
        copied), else why not ("" with nothing picked)."""
        picked = [self.rows[i] for i in self.diffs.selection() if i in self.rows]
        if any(d.before is not None and d.before.kind in copies.COPIES for d in picked):
            return True, ""
        if len(picked) != 1:
            return False, "none of those can be brought back" if picked else ""
        if picked[0].before is None:
            return False, "it came since then"
        kind = picked[0].before.kind
        return False, f"a {present.SINGULAR.get(kind, kind).lower()} is not brought back"

    def _buttons(self) -> None:
        """Get the selected back...: on with something picked that went or changed and is
        copied, the game closed (check if there are other buttons that need
        to be greyed out depending on the situation)."""
        can = self._can_bring()[0]
        self.back_btn.state(["!disabled"] if can and not self.app.read_only else ["disabled"])

    def diff_menu(self, iid: str) -> tk.Menu | None:
        """The menu of the difference ``iid``: its button's entry, greyed as its button,
        saying why when nothing picked can come back."""
        if iid not in self.rows:
            return None
        listmenus.pick(self.diffs, iid)
        self._buttons()
        can, why = self._can_bring()
        menu = listmenus.menu_of(self.diffs)
        listmenus.entry(menu, BRING_BACK, lambda: self.bring_back(),
                        ok=can and not self.app.read_only, why=why)
        return menu

    def bring_back(self) -> None:
        if actions._working(self.app):
            return
        picked = [self.rows[i] for i in self.diffs.selection() if i in self.rows]
        back = [d for d in picked if d.before is not None and d.before.kind in copies.COPIES]
        if not back:
            self.app.set_status("Select a ship, multi-tool, squadron pilot, companion, egg, "
                                "exocraft or frigate that went or changed.")
            return
        reason = writer.version_readiness(self.before.base_version,
                                          self.app.settings.game_data_dir())
        if reason:
            messagebox.showinfo("Get it back", reason, parent=self)
            return
        vault = Path(self.change["vault"]) if self.change.get("vault") else self.app.vault_root
        before = self.before                    # read here, never on the work's thread
        try:
            source = actions.busy(self.app, "Reading that version...",
                                  lambda: history.read_root(before, vault_root=vault))
        except (OSError, ValueError, api.StoreError, api.SaveDecodeError) as exc:
            self.app.set_status(version_unread(exc))
            return
        whence = (f"back from the version of {self.when}" if self.when
                  else "back from an earlier version")
        names = actions.tech_names(self.app)
        place = self.live_save.place
        game = actions.back_into(self.app, place, [d.before for d in back], parent=self)
        if game is None:
            return
        for d in back:
            actions.run_edit(self.app, place, lambda target, a=d.before: copies.copy_asset(
                source, a, target, game or a.context, whence=whence, names=names))
        left = len(picked) - len(back)
        if left:
            self.app.set_status(f"{left} of those cannot be brought back from here (what came "
                                f"since, or a kind that is not copied).")
        self.destroy()


def state_text(change: dict) -> str:
    """What a past change is to its save now, as its row says it."""
    if change.get("undone"):
        return "undone"
    said = writer.STATE_TEXT.get(change.get("state", ""), "")
    if change.get("undoes"):            # what it put back is in the saves, or played over...
        return said
    if change.get("gone") or change.get("undoable"):
        return said
    return "undo newer first"


def game_version(base_version: int | None, data=None) -> str:
    """A save's game version as the History page shows it (a column of game
    version): from the game data's ``rules.save_versions`` (nmsdata 1.14.0, the game's data:
    4115 NEXT 1.65 to 4234) "<release> <update>" ("7.14 Forsaken"), "after
    <update>" when only inferred; without it the release Savecraft knows ("7.14"); else its
    number; "" when not known."""
    if not base_version:
        return ""
    row = None
    if data is not None:
        try:
            row = (data.table("rules.save_versions") or {}).get(str(base_version))
        except Exception:  # noqa: BLE001 - older game data: no such table
            row = None
    if isinstance(row, dict):
        release, name = row.get("release"), str(row.get("name") or "")
        if release:
            return f"{release} {name}".strip()
        if name:
            return f"after {name}"
    if base_version in writer.RELEASES:
        return writer.RELEASES[base_version]
    if base_version > max(writer.RELEASES):     # e.g. "4237"
        return f"newer than {writer.SUPPORTED}"
    return str(base_version)


@dataclass(frozen=True)
class AsSaved:
    """The History page's "now, as saved" row: the live save at ``place`` as the game has it,
    without the changes held."""

    place: object


class HistoryPage(ttk.Frame):
    """A save's versions in the vault, and what differs between two of them (phase 4)."""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.save = tk.StringVar()
        self.places: dict = {}
        self.versions: dict = {}
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="History", font=app.f["title"]).pack(side="left")
        ttk.Label(head, text=key_words(self, "   a save's versions in the vault; select two "
                                             "(Ctrl+click the second) to see what differs"),
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        # labelled as on Outfits, Unlocks and Ship slots
        ttk.Label(bar, text="Save:").pack(side="left", padx=(0, 6))
        self.box = ttk.Combobox(bar, textvariable=self.save, state="readonly", width=40)
        self.box.pack(side="left")
        self.box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        # two versions picked are compared at once: no Compare button; on
        # only with a thing picked that can come back
        self.back_btn = ttk.Button(bar, text="Get it back into the save now",
                                   command=self.get_back)
        self.back_btn.pack(side="left", padx=8)
        # thinning the vault, as NMS Save Vault does it
        self.thin_btn = ttk.Button(bar, text="Thin the vault...", command=self._thin)
        self.thin_btn.pack(side="right")
        # its save list's platforms and order, its own ("Each
        # page should have its own stored state")
        self.filter = savelist.SaveFilter(self.app, "history", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        self._vids: dict[str, str] = {}             # row -> the version's sha256, to pin
        # (the older version, row -> change, the save compared): what Get it back works on
        self._compared: tuple = (None, {}, None)
        # the panels' divider drags; the differences take what the window gains
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        # Kept: when the vault kept that copy (one kept before a write shows the
        # game's own save time, long before)
        columns = [("saved", "Saved", 130), ("kept", "Kept", 130), ("hours", "Hours", 55),
                   ("name", "Name", 170), ("pin", "Pin", 45), ("game", "Game", 190)]
        # a width of its own: the list stretches with the pane, and a list that asks for its
        # new width does not pull the divider back (as the Inventories page);
        # as wide as its columns at first (The history page defaults to
        # columns that are too narrow)
        self.left = left = ttk.Frame(body, width=px(self, sum(w for _c, _h, w in columns) + 24))
        left.pack_propagate(False)
        tf, self.tree = scrolled_tree(left, columns, height=24)
        self.tree.configure(selectmode="extended")
        tf.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_pick(), add="+")
        bind_context(self.tree, self._menu, add="+")      # Pin / Unpin
        # Compare to...: the version the next one clicked is compared with
        self._compare_from: str | None = None
        self.tree.bind("<Escape>", lambda e: self._stop_compare_to(), add="+")
        self._pair: tuple = ()          # the two versions the comparison shown is of
        self._comparing = False         # versions being read for a comparison
        self.what_pending: object | None = None  # What changed being read for the pair shown
        right = ttk.Frame(body, padding=(12, 0))
        body.add(left, weight=0)
        body.add(right, weight=1)
        self.note = ttk.Label(right, style="Muted.TLabel")
        self.note.pack(anchor="w")
        # what happened to each, in words (add a column of 'What changed'
        # for everything)
        # the differences above the items, a line between them to drag
        # (need 30: "other places that could use a drag line")
        self.lists = ttk.PanedWindow(right, orient="vertical")
        self.lists.pack(fill="both", expand=True, pady=(4, 0))
        cf, self.changes = scrolled_tree(self.lists, [("change", "Change", 80),
                                                      ("kind", "Kind", 100),
                                                      ("name", "Name", 190), ("type", "Type", 120),
                                                      ("what", "What changed", 300)],
                                         height=12)
        self.lists.add(cf, weight=3)
        # cut off by its column, it shows whole while the pointer stays on it
        # (need 27: "a tooltip (no timeout, stays on hover) showing the full text")
        cell_tips(self.changes, "what", self.what_tip)
        itf, self.items = scrolled_tree(self.lists, [("item", "Item", 240),
                                                     ("before", "Before", 90),
                                                     ("after", "After", 90)], height=10)
        self.lists.add(itf, weight=2)
        self.changes.bind("<<TreeviewSelect>>", lambda e: self._buttons(), add="+")
        # its button, on the differences; the items that differ have nothing to do
        listmenus.on_right(self.changes, self.change_menu)
        self.on_read_only()

    def on_read_only(self) -> None:
        self._buttons()

    def what_tip(self, iid: str) -> str:
        """The What changed of the difference ``iid`` in full, when its column cuts it off."""
        return str(self.changes.set(iid, "what")) if cropped(self.changes, iid, "what") else ""

    def _on_pick(self) -> None:
        """The comparison shown is of the two versions picked: once they change it goes, and
        Get it back with it; two picked are compared at once
        (When 2 versions are selected - compare automatically). Other versions
        picked are a step Back returns from (need 29)."""
        before, now = getattr(self, "_last_view", None), self.view()
        if before is not None and before != now and before[0] == now[0]:
            self.app.step(("history", before))
        self._last_view = now
        start = self._compare_from
        if start is not None:
            # Compare to...: the next version clicked is compared with it
            chosen = self.tree.selection()
            if len(chosen) == 1 and chosen[0] != start and start in self.tree.get_children():
                self._compare_from = None
                self.tree.selection_set((start, chosen[0]))     # the pair: compared at once
                return
            if len(chosen) != 1 or chosen[0] != start:          # Ctrl+click, or it went
                self._compare_from = None
        picked = tuple(i for i in self.tree.get_children() if i in self.tree.selection())
        if self._pair and picked != self._pair:
            self._pair = ()
            self.what_pending = None        # its words, still being read, are dropped
            self.changes.delete(*self.changes.get_children())
            self.items.delete(*self.items.get_children())
            self._compared = (None, {}, None)
            self.note.configure(text=key_words(self, "Select two versions to see what differs "
                                                     "(Ctrl+click the second)."))
        if len(picked) == 2 and picked != self._pair and not self._comparing:
            self.compare()              # one reading now looks again when it ends
        self._buttons()

    def _can_get_back(self) -> tuple[bool, str]:
        """Whether Get it back can bring back the one thing picked from a comparison with a
        vault version (it went or changed, of a kind that is copied), else why not ("" when
        there is nothing to tell)."""
        older, rows, compared = self._compared
        sel = self.changes.selection()
        if len(sel) > 1:
            return False, "one at a time"
        change = rows.get(sel[0]) if sel else None
        live_save = self.places.get(self.save.get())
        if change is None or not isinstance(older, history.Version) or live_save is None \
                or live_save.place != compared:
            return False, ""
        if change.before is None:
            return False, "it is not in the older version"
        if change.before.kind not in copies.COPIES:
            kind = present.SINGULAR.get(change.before.kind, change.before.kind).lower()
            return False, f"a {kind} is not brought back"
        return True, ""

    def _buttons(self) -> None:
        """Get it back: a thing picked from a comparison with a vault version, that went or
        changed and can be brought back, the game closed."""
        ready = self._can_get_back()[0]
        self.back_btn.state(["!disabled"] if ready and not self.app.read_only else ["disabled"])

    def change_menu(self, iid: str) -> tk.Menu | None:
        """The menu of the difference ``iid``: Get it back into the save now, greyed as its
        button (one at a time), saying why when that one cannot come back."""
        if iid not in self._compared[1]:
            return None
        listmenus.pick(self.changes, iid)
        self._buttons()
        can, why = self._can_get_back()
        menu = listmenus.menu_of(self.changes)
        listmenus.entry(menu, "Get it back into the save now", lambda: self.get_back(),
                        ok=can and not self.app.read_only, why=why)
        return menu

    def on_snapshot(self, snap) -> None:
        """A new read: listed at once when the page is in view, else when it is next shown
        (the vault is read for it)."""
        self.snap = snap
        self._stale = True
        if self.app.current == "history":
            self._refresh()

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._refresh()
        # the save picked last on another page, when the vault holds it
        label = self._picked_label()
        if label is not None and label != self.save.get():
            self.save.set(label)
            self._fill()

    def _picked_label(self) -> str | None:
        """The label of the save picked last, when listed. None picked yet (none kept at the
        last close either): the save shown is the one picked, so the pages shown after it show
        it too. Called while the page is in view."""
        want = self.app.picked_save()
        if want is None:
            shown = self.places.get(self.save.get())
            self.app.pick_save(None if shown is None else shown.place)
        return next((k for k, s in self.places.items() if want is not None and s.place == want),
                    None)

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        chosen = self.places.get(self.save.get())
        if getattr(chosen, "place", None) != getattr(self, "_filled", None):
            self.app.step()             # another save: a step Back returns from (need 29)
        if chosen is not None:
            self.app.pick_save(chosen.place)
        self._fill()

    def view(self) -> tuple:
        """What Back returns to (need 29): the save shown and the versions
        picked (the comparison follows them)."""
        picked = []
        for iid in self.tree.selection():
            v = self.versions.get(iid)
            picked.append(("vid", v.vid) if isinstance(v, history.Version) else ("row", iid))
        return (getattr(self, "_filled", None), tuple(picked))

    def restore(self, view: tuple) -> None:
        place, picked = view
        self.filter.reveal(place)           # a save of a platform unticked here
        label = next((k for k, s in self.places.items() if s.place == place), None)
        if label is None:
            return
        if label != self.save.get() or getattr(self, "_filled", None) != place:
            self.save.set(label)
            self.app.pick_save(place)
            self._fill()
        by_vid = {v.vid: iid for iid, v in self.versions.items()
                  if isinstance(v, history.Version)}
        iids = [by_vid.get(key) if how == "vid" else key for how, key in picked]
        iids = [i for i in iids if i is not None and self.tree.exists(i)]
        if set(iids) != set(self.tree.selection()):
            if iids:
                self.tree.selection_set(iids)
            else:
                self.tree.selection_remove(*self.tree.selection())
        # the selection's event comes after Back is done: it is no new step
        self._last_view = (place, tuple(picked))

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
            self._refresh()

    def _refresh(self) -> None:
        self._stale = False
        snap = self.snap
        live = [s for s in self.filter.shown(snap.live.saves)
                if api.playthrough_of(s.member)]
        self.places = {snap.picker_label_of(s): s for s in live}   # its game release
        self.box.configure(values=list(self.places))
        if self.save.get() not in self.places:
            self.save.set(next(iter(self.places), ""))
        # the save picked last: at start, the one kept at the last close
        label = self._picked_label()
        if label is not None:
            self.save.set(label)
        self._fill()

    @waits                               # the save hashed, the vault's versions listed
    def _fill(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.changes.delete(*self.changes.get_children())     # a comparison of another save
        self.items.delete(*self.items.get_children())
        self._compared = (None, {}, None)
        self._pair = ()
        self._compare_from = None       # Compare to...: its version is listed no more
        self.what_pending = None
        self.versions = {}
        live_save = self.places.get(self.save.get())
        self._filled = live_save.place if live_save is not None else None
        if live_save is None:
            return
        self.versions["now"] = live_save.facts
        waiting = self.app.held.holds(live_save.place)      # shown with its changes held
        pid = api.playthrough_of(live_save.member)
        try:                            # the vault's copy of the save as it is now: "now"
            now = hashlib.sha256(Path(live_save.member.data_path).read_bytes()).hexdigest()
        except OSError:
            now = ""
        from . import thinning
        pins = thinning.pinned(self.app)
        listed = history.versions(pid, vault_root=self.app.vault_root)
        # the vault's copy of the save as it is now, if it has one: its Kept time on the "now"
        # row (always empty, so the newest state looked never
        # backed up: "What EXACTLY isn't in the vault???")
        same = next((v for v in listed if now and v.vid == now), None)
        read = self.snap is not None and getattr(self.snap.index, "vault", "") == "read"
        kept_now = same.kept[:16].replace("T", " ") if same is not None and same.kept else \
            "kept" if same is not None else \
            NOT_KEPT_YET if now and read else ""    # not told: no claim
        self._vids = {"now": now} if now and not waiting else {}
        self.tree.insert("", "end", iid="now", values=(
            "now, with changes not applied" if waiting else "now (in the slot)",
            "" if waiting else kept_now,
            f"{(live_save.member.info.total_play_time if live_save.member.info else 0) / 3600:,.1f}",
            live_save.member.save_name, "pinned" if self._vids.get("now") in pins else "",
            game_version(live_save.member.info.base_version if live_save.member.info else 0,
                         self.snap.data if self.snap is not None else None)))
        if waiting:                     # the save as the game has it, without what is held
            # (compare just the changes held)
            self.versions["saved"] = AsSaved(live_save.place)
            if now:
                self._vids["saved"] = now
            self.tree.insert("", "end", iid="saved", values=(
                "now, as saved", kept_now,
                f"{(live_save.member.info.total_play_time if live_save.member.info else 0) / 3600:,.1f}",
                live_save.member.save_name, "pinned" if now in pins else "",
                game_version(live_save.member.info.base_version if live_save.member.info else 0,
                             self.snap.data if self.snap is not None else None)))
        for n, v in enumerate(listed):
            if v.vid == now:                    # the slot as it is: listed above, apart
                continue
            iid = f"v{n}"
            self.versions[iid] = v
            self._vids[iid] = v.vid
            self.tree.insert("", "end", iid=iid, values=(
                time.strftime("%Y-%m-%d %H:%M", time.localtime(v.saved_at)) if v.saved_at else "",
                v.kept[:16].replace("T", " "),
                f"{v.play_time / 3600:,.1f}", v.name, "pinned" if v.vid in pins else "",
                game_version(v.base_version, self.snap.data if self.snap is not None else None)))
        count = sum(isinstance(v, history.Version) for v in self.versions.values()) + \
            (1 if same is not None else 0)  # the one shown as "now" too
        self.note.configure(text=f"{count} version{'' if count == 1 else 's'} in the vault")
        self._last_view = self.view()       # nothing picked yet: no step to it
        self._buttons()

    def _thin(self) -> None:
        from . import thinning
        thinning.thin(self.app)
        self._fill()                    # a version may have gone, a pin may show

    def _menu(self, e) -> None:
        """The version right-clicked: compare it with another (a tester:
        "History compare by Ctrl-click of a second file is not intuitive - a right-click
        'Compare to'"), and Pin / Unpin it: thinning never deletes a pinned one."""
        iid = self.tree.identify_row(e.y)
        vid = self._vids.get(iid)
        if not iid:
            return
        before = self.tree.selection()
        if iid not in before:           # one of the pair compared: the pair stays
            self.tree.selection_set(iid)
        # one menu, filled again each time (a new one a click, never let go)
        menu = getattr(self, "_pin_menu", None)
        if menu is None:
            menu = self._pin_menu = tk.Menu(self, tearoff=False)
        menu.delete(0, "end")
        # the one version selected before this click, when it is another
        other = before[0] if len(before) == 1 and before[0] != iid \
            and before[0] in self.tree.get_children() else None
        if other is not None:
            menu.add_command(label=f"Compare with the one selected ({self._when(other)})",
                             command=lambda: self.tree.selection_set((other, iid)))
        if len(self.tree.get_children()) > 1:
            menu.add_command(label="Compare to...", command=lambda: self._compare_to(iid))
        if menu.index("end") is not None:
            menu.add_separator()
        if vid is None:
            menu.add_command(label="Pin: not in the vault yet", state="disabled")
        elif self.tree.set(iid, "pin"):
            menu.add_command(label="Unpin", command=lambda: self._pin(iid, vid, False))
        else:
            menu.add_command(label="Pin (thinning never deletes it)",
                             command=lambda: self._pin(iid, vid, True))
        try:
            popup(menu, e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _when(self, iid: str) -> str:
        """A version as its menu entry names it: when it was saved."""
        return str(self.tree.set(iid, "saved")) or "that version"

    def _compare_to(self, iid: str) -> None:
        """Compare to...: the version ``iid`` is compared with the next one clicked;
        Esc, or a Ctrl+click, stops it."""
        self._compare_from = iid
        self.tree.selection_set(iid)
        self.tree.focus_set()
        self.app.set_status(f"Compare to: click the version to compare with the one of "
                            f"{self._when(iid)} (Esc stops).")

    def _stop_compare_to(self) -> None:
        if self._compare_from is not None:
            self._compare_from = None
            self.app.set_status("Compare to: stopped.")

    def _pin(self, iid: str, vid: str, on: bool) -> None:
        from . import thinning
        if thinning.set_pin(self.app, vid, on):
            self.tree.set(iid, "pin", "pinned" if on else "")

    def _facts(self, iid):
        return self._facts_of(self.versions[iid])

    def _facts_of(self, held):
        if isinstance(held, AsSaved):
            member = writer.current_member(held.place)
            return history.facts_of(Path(member.data_path).read_bytes(),
                                    hint=member.info.size_decompressed if member.info else None,
                                    cache_dir=self.app.cache_dir)
        if not isinstance(held, history.Version):
            return held
        return history.read(held, vault_root=self.app.vault_root, cache_dir=self.app.cache_dir)

    @waits                               # the two versions compared and named
    def compare(self) -> None:
        sel = [i for i in self.tree.get_children() if i in self.tree.selection()]
        if len(sel) != 2:
            self.app.set_status("Select two versions to compare (Ctrl+click the second).")
            return
        newer_iid, older_iid = sel                  # the list is newest first
        listed, live_save = self.versions, self.places.get(self.save.get())
        held_newer, held_older = listed.get(newer_iid), listed.get(older_iid)
        if held_newer is None or held_older is None:
            self.app.set_status("Select two versions to compare (Ctrl+click the second).")
            return
        self._comparing = True
        try:                            # the versions as listed now, whatever comes meanwhile
            newer, older = actions.busy(self.app, "Reading the versions...", lambda: (
                self._facts_of(held_newer), self._facts_of(held_older)))
        except (OSError, ValueError, api.StoreError, api.SaveDecodeError) as exc:
            self.app.set_status(version_unread(exc))
            return
        finally:
            self._comparing = False
        if self.versions is not listed:  # filled again while it read (another save, a read)
            self.app.set_status("The list changed while the versions were read; pick them again.")
            return
        now = [i for i in self.tree.get_children() if i in self.tree.selection()]
        if now != sel:                  # others picked while it read: those are compared
            self._on_pick()
            return
        data = self.snap.data if self.snap else None
        self.changes.delete(*self.changes.get_children())
        rows = {}
        found = history.compare(older, newer)
        keys = savekeys.names_of(data).of
        later = []                      # (row, change): its words need both versions read
        for n, change in enumerate(found):
            a = change.asset
            rows[f"c{n}"] = change
            if change.kind == "changed":
                later.append((f"c{n}", change))
            # an unnamed one by the name the game makes up for it
            names = (older if change.kind == "removed" else newer).names
            self.changes.insert("", "end", iid=f"c{n}", values=(
                change.kind, present.SINGULAR.get(a.kind, a.kind),
                present.version_name(a, names, data), present.type_name(data, a),
                READING if change.kind == "changed" else history.what(change, names=keys)))
        self.items.delete(*self.items.get_children())
        for n, (item, kind, before, after) in enumerate(history.item_changes(older, newer)[:500]):
            found = data.item(item, kind) if data is not None else None
            self.items.insert("", "end", iid=f"i{n}", values=(
                found.name if found is not None else present.item_label(item),
                f"{before:,.0f}", f"{after:,.0f}"))
        self.note.configure(text=f"{len(self.changes.get_children())} assets and "
                                 f"{len(self.items.get_children())} items differ")
        self._compared = (self.versions.get(older_iid), rows,
                          live_save.place if live_save is not None else None)
        self._pair = (newer_iid, older_iid)
        self._what_later(later, held_older, held_newer, live_save, keys)
        self._buttons()

    def _what_later(self, later: list, held_older, held_newer, live_save, keys) -> None:
        """Say what changed in each of ``later``'s rows once both versions are read whole again
        (seconds for a large save), away from the window: the lists are shown already (Selecting 2
        version on the history page take very long to show the
        changes on the right-side panels). A row says nothing when a version cannot be read;
        words for a pair no longer compared are dropped."""
        self.what_pending = None
        if not later:
            return
        token = self.what_pending = object()
        vault_root = self.app.vault_root
        # the live save as the user sees it: its held changes are taken here, on this thread
        held_root = self.app.held.root(live_save.place) if live_save is not None else None
        found: queue.Queue = queue.Queue()

        def root_of(held):
            if isinstance(held, history.Version):
                return history.read_root(held, vault_root=vault_root)
            if isinstance(held, AsSaved):       # the save on disk, without what is held
                return api.read_member(writer.current_member(held.place)).root
            if live_save is None:
                raise ValueError("no live save")
            if held_root is not None:
                return held_root
            return api.read_member(writer.current_member(live_save.place)).root

        def work() -> None:
            try:
                old_root, new_root = root_of(held_older), root_of(held_newer)
                found.put([(iid, history.what(c, old_root, new_root, names=keys))
                           for iid, c in later])
            except Exception as exc:  # noqa: BLE001 - the words are extra
                log.info("what changed cannot be read: %s", type(exc).__name__)
                found.put([(iid, "") for iid, _c in later])
        threading.Thread(target=work, daemon=True, name="history-what").start()
        self.app.after(40, self._take_what, token, found)

    def reading(self) -> bool:
        """Whether What changed is being read now (the window shows it works: App.indicate)."""
        return self.what_pending is not None

    def _take_what(self, token, found: queue.Queue) -> None:
        if token is not self.what_pending or not self.winfo_exists():
            return                      # another pair, or none, is compared now
        try:
            said = found.get_nowait()
        except queue.Empty:
            self.app.after(40, self._take_what, token, found)
            return
        self.what_pending = None
        for iid, words in said:
            if self.changes.exists(iid):
                self.changes.set(iid, "what", words)

    def get_back(self) -> None:
        """Copy what went or changed, as the older version held it, into the save as it is now:
        a ship, a multi-tool, a squadron pilot or a companion into a free slot (the one there
        now stays); a frigate onto the end of the fleet; an exocraft in place of the one there
        now, after a question."""
        if actions._working(self.app):
            return
        older, rows, compared = self._compared
        sel = self.changes.selection()
        change = rows.get(sel[0]) if sel else None
        live_save = self.places.get(self.save.get())
        if live_save is not None and live_save.place != compared:
            live_save = None                # the box shows another save than the one compared
        if change is None or change.before is None or live_save is None:
            self.app.set_status("Compare two versions, then pick a ship, a multi-tool, a "
                                "squadron pilot, an exocraft or a frigate that went or changed.")
            return
        if change.before.kind not in copies.COPIES:
            self.app.set_status("Only ships, multi-tools, squadron pilots, companions, eggs, "
                                "exocraft and frigates can be brought back so far.")
            return
        if not isinstance(older, history.Version):
            self.app.set_status("Select an older version from the vault to bring it back from.")
            return
        reason = writer.version_readiness(older.base_version, self.app.settings.game_data_dir())
        if reason:
            messagebox.showinfo("Get it back", reason, parent=self)
            return
        try:
            vault_root = self.app.vault_root
            source = actions.busy(self.app, "Reading that version...",
                                  lambda: history.read_root(older, vault_root=vault_root))
        except (OSError, ValueError, api.StoreError, api.SaveDecodeError) as exc:
            self.app.set_status(version_unread(exc))
            return
        when = (f"back from the version of "
                f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(older.saved_at))}"
                if older.saved_at else "back from an earlier version")
        asset = change.before
        game = actions.back_into(self.app, live_save.place, [asset], parent=self)
        if game is None:
            return
        actions.run_edit(self.app, live_save.place,
                         lambda target: copies.copy_asset(source, asset, target,
                                                          game or asset.context, whence=when,
                                                          names=actions.tech_names(self.app)))
