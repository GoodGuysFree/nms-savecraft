"""The Storage page: what is parked in the vault's storage, kept aside without another save
("The Storage page will be very similar to the Assets page,
only it will show just the things that are in that storage area"). A list (Filter, Group by,
columns that sort), and the card of the one selected: where it came from (the save, its
platform and game version), when it was parked, its notes; Fetch back..., Notes..., Export to
a file... and Delete from storage...

What a held change parks is listed too, waiting (written when the changes are applied), and
what a held change fetches back struck through, as the Assets page strikes what a change takes
out."""
from __future__ import annotations

import base64
import logging
import time
import tkinter as tk
from tkinter import ttk

from .. import parkedpics, present, storage
from . import actions, itemactions, listmenus
from .scrolling import Scrolled
from .waiting import waits
from .widgets import (Card, Selectable, follows_sorting, make_sortable, px, scrolled_tree,
                      wrap_to)

log = logging.getLogger(__name__)

#: The widest a picture is shown on the card, and an item's icon, at 96 dpi.
PICTURE_ROOM, ICON_ROOM = 250, 96
#: The list's columns (id, heading, width at 96 dpi).
COLUMNS = [("name", "Name", 180), ("kind", "Kind", 100), ("type", "Type", 120),
           ("cls", "Class", 46), ("save", "From save", 190), ("platform", "Platform", 70),
           ("version", "Game version", 90), ("parked", "Parked", 120), ("notes", "Notes", 200)]
HEADINGS = {cid: heading for cid, heading, _w in COLUMNS}
#: A kind's word where it is no asset's (a stack of an inventory:).
KIND_WORDS = {"stack": "Items"}
#: Group by: the column a group is made of.
GROUPS = {"Nothing": None, "Kind": "kind", "Save": "save", "Platform": "platform",
          "Game version": "version"}
#: The card's and the menu's actions, in their order.
FETCH, NOTES, EXPORT, DELETE = ("Fetch back...", "Notes...", itemactions.EXPORT,
                                "Delete from storage...")
RESTORE = "Put back an older storage..."
#: Why it is greyed: no older copy yet.
NO_OLDER = ("The vault keeps no older copy of the storage yet: each full backup (Settings, "
            "Make full backup now) makes one.")
WAITING = "waiting"                     # a held change parks it: muted until it is applied
GONE = "gone"                           # a held change fetches it back: struck through
#: Its Parked column while a held change parks it.
WAITS = "waits for Apply"
NOT_YET = ("A pending change parks it: its file is written when you apply the changes; Undo "
           "or Discard all pending changes keeps it in its save.")
#: Fetched back into a save that was put back to before it: in no save now,
#: kept only in Savecraft's own folder.
PUT_BACK = "Put back into storage"
#: What the page says with nothing parked ("0 in storage").
EMPTY = ("Nothing parked yet. On the Assets page, right-click an asset and choose Park in "
         "storage.")
LEFT_OUT = "left out of storage"
STRANDED = ("It was fetched back into a save, and that save was put back to before it (an undo "
            "or a restore), so it is in no save now. Put back into storage keeps it here.")
#: A parked one whose park was put back since (an undo or a restore elsewhere): in its save
#: again too.
BACK = "back in its save too"
BACK_WORDS = ("The change that parked it was put back since (an undo or a restore), so it is in "
              "its save again too. Fetching it back makes a second one.")
LEAVING = ("A pending change fetches it back into a save: it leaves storage when you apply the "
           "changes; Undo or Discard all pending changes keeps it here.")


def _words(text: str) -> str:
    """The first line of ``text``, for a column."""
    return (text or "").strip().splitlines()[0] if (text or "").strip() else ""


class Row:
    """One row of the list: a file in storage (``stored``), what a held change parks
    (``details`` and its file's bytes, ``data``), or a file left out of storage in Savecraft's
    own folder (``kept``)."""

    def __init__(self, details: dict, stored=None, base: int | None = None, kept=None,
                 data: bytes | None = None):
        self.details, self.stored, self.base, self.kept = details, stored, base, kept
        self.data = data

    def shared(self):
        """What its file holds, for its picture; None when that cannot be read."""
        if self.stored is not None:
            return self.stored.shared
        try:
            data = self.data if self.kept is None else self.kept.read_bytes()
        except OSError:
            return None
        return storage.shared_in(data) if data else None

    def text(self, key: str) -> str:
        value = self.details.get(key)
        return value if isinstance(value, str) else ""

    @property
    def kind(self) -> str:
        return self.stored.kind if self.stored is not None else self.text("kind")

    @property
    def shown(self) -> str:
        if self.stored is not None:
            return self.stored.shown
        return self.text("shown") or self.text("name") or present.SINGULAR.get(self.kind, "")


class StoragePage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.rows: dict[str, Row] = {}
        self.bad: list[tuple[str, str]] = []
        self.filter_text = tk.StringVar()
        self.group = tk.StringVar(value="Nothing")
        self._build()
        self.filter_text.trace_add("write", lambda *_: self.refresh(again=False))

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Storage", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   what you parked, kept in the vault without another save",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Filter").pack(side="left")
        self.filter_box = ttk.Entry(bar, textvariable=self.filter_text, width=26)
        self.filter_box.pack(side="left", padx=(4, 14))
        ttk.Label(bar, text="Group by").pack(side="left")
        g = ttk.Combobox(bar, textvariable=self.group, values=list(GROUPS), state="readonly",
                         width=12)
        g.pack(side="left", padx=(4, 6))
        g.bind("<<ComboboxSelected>>", lambda e: self.refresh(again=False))
        self.group_box = g
        # an older copy put back: the vault keeps one with each full backup (core 0.6.9.1)
        self.restore_btn = ttk.Button(bar, text=RESTORE, command=self._restore)
        self.restore_btn.pack(side="right")
        clear_sort = ttk.Button(bar, text="Clear sort", command=self.app.clear_sort)
        clear_sort.pack(side="right", padx=(0, 8))
        # the list, and the card of the one selected beside it (the Assets page's way)
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        mid = ttk.Frame(body)
        tf, self.tree = scrolled_tree(mid, COLUMNS, show_tree=True, height=20)
        tf.pack(fill="both", expand=True)
        self.tree.column("#0", width=px(self, 24), stretch=False)
        self.sorter = make_sortable(self.tree)
        follows_sorting(clear_sort, self.tree)
        self.tree.tag_configure("group", font=self.app.f["bold"])
        self.app.paint_tag(self.tree, WAITING, foreground="muted")
        self.app.paint_tag(self.tree, GONE, foreground="muted")
        self.tree.tag_configure(GONE, font=self.app.f["strike"])
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_card())
        listmenus.on_right(self.tree, self.row_menu)
        self.count = ttk.Label(mid, style="Muted.TLabel", justify="left")
        self.count.pack(anchor="w", pady=(4, 0))
        wrap_to(self.count, mid, pad=px(self, 8))
        panel = Card(body, self.app)
        self.card_view = Scrolled(panel, self.app, back="card", inner_style="Card.TFrame",
                                  style="Card.TFrame")
        self.card_view.pack(fill="both", expand=True)
        self.card_view.canvas.configure(width=px(self, 262))
        self.card = self.card_view.inner
        body.add(mid, weight=1)
        body.add(panel, weight=0)
        self._show_card()

    # --- what is listed -----------------------------------------------------------------------

    def on_snapshot(self, snap) -> None:
        """A new read: listed at once when the page is in view, else when it is next shown
        (responsiveness)."""
        self.snap = snap
        if self.app.current == "storage":
            self.refresh()

    def on_show(self) -> None:
        self.refresh()                      # parked or fetched since

    def on_held(self) -> None:
        if self.app.current == "storage":
            self.refresh()                  # what waits to be parked or fetched back

    def on_theme(self) -> None:
        self._show_card()

    def on_read_only(self) -> None:
        self._show_card()

    def _release(self, base: int | None, said: str = "") -> str:
        """A game version in a few characters ("7.16"), as a list to pick a save shows it."""
        snap = self.snap if self.snap is not None else getattr(self.app, "snapshot", None)
        release = snap.game_release(base) if snap is not None and base else ""
        return release or said or (f"save version {base}" if base else "")

    def cells(self, row: Row) -> dict[str, str]:
        d = row.details
        kind = KIND_WORDS.get(row.kind) or present.SINGULAR.get(row.kind, row.kind)
        save = row.text("save_name") or "unnamed save"
        code = row.text("place_code")
        if code:
            save = f"{save}  [{code}]"
        if row.text("game") == "expedition":
            save += " (expedition)"
        when = storage.when(row.text("parked_at"))
        base = row.stored.base_version if row.stored is not None else d.get("base_version")
        return {"name": row.shown, "kind": kind, "type": row.text("type"),
                "cls": row.text("class"), "save": save,
                "platform": present.PLATFORM_NAMES.get(row.text("platform"),
                                                       row.text("platform")),
                "version": self._release(base if isinstance(base, int) else None,
                                         row.text("release")),
                "parked": LEFT_OUT if row.kept is not None else BACK if self._back(row)
                else time.strftime("%Y-%m-%d %H:%M", time.localtime(when)) if when
                else (WAITS if row.stored is None else ""),
                "notes": _words(row.text("notes"))}

    def _back(self, row: Row) -> bool:
        """Whether the change that parked ``row`` was put back since: in its save again too."""
        snap = self.snap if self.snap is not None else getattr(self.app, "snapshot", None)
        return row.stored is not None and storage.back_in_save(
            row.stored, getattr(snap, "change_states", None))

    def _wanted(self, cells: dict[str, str], row: Row) -> bool:
        words = self.filter_text.get().strip().casefold()
        if not words:
            return True
        hay = " ".join([*cells.values(), row.text("notes")]).casefold()
        return all(w in hay for w in words.split())

    @waits                               # every file of the storage folder read
    def refresh(self, again: bool = True) -> None:
        """The list made anew; ``again`` False (a word typed in Filter, Group by changed):
        from the files as last read, none read again on the window's thread."""
        sel = self.tree.selection()
        was = self.rows.get(sel[0]) if sel else None
        was_key = (was.stored.path.name if was is not None and was.stored is not None
                   else None)
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        states = getattr(self.snap if self.snap is not None else self.app.snapshot,
                         "change_states", None)
        if again or getattr(self, "_read", None) is None:
            self._read = actions.stored_items(self.app), storage.stranded(states)
            self._older_state()
        (found, self.bad, trouble), stranded = self._read
        held = getattr(self.app, "held", None)
        changes = list(held.changes) if held is not None else []
        leaving = {f.name for f in storage.fetches(changes)}
        rows = [Row(s.details, s) for s in found]
        rows += [Row(p.details, data=p.data) for p in storage.parks(changes)]
        # what is in no save and not in storage, kept only in Savecraft's own folder
        rows += [Row(doc.get("parked") if isinstance(doc.get("parked"), dict) else {},
                     kept=path) for path, doc in stranded]
        column = GROUPS.get(self.group.get())
        groups: dict[str, str] = {}
        n = 0
        for row in rows:
            cells = self.cells(row)
            if not self._wanted(cells, row):
                continue
            parent = ""
            if column is not None:
                key = cells[column] or "(none)"
                if key not in groups:
                    groups[key] = self.tree.insert("", "end", text="", open=True,
                                                   values=(key,) + ("",) * (len(COLUMNS) - 1),
                                                   tags=("group",))
                parent = groups[key]
            tags = (WAITING,) if row.stored is None else (
                (GONE,) if row.stored.path.name in leaving else ())
            iid = self.tree.insert(parent, "end", iid=f"r{n}",
                                   values=[cells[c] for c, _h, _w in COLUMNS], tags=tags)
            self.rows[iid] = row
            n += 1
        self.sorter.again()
        waiting = sum(1 for r in rows if r.stored is None and r.kept is None)
        lines = [f"{len(found):,} in storage" + (f", {waiting:,} waiting to be parked"
                                                 if waiting else "")]
        if not rows:                    # what to do, not "0 in storage"
            lines = [EMPTY]
        if trouble:
            lines = [trouble]
        if self.bad:
            lines.append(f"{len(self.bad)} file{'s' if len(self.bad) != 1 else ''} in the "
                         f"storage folder cannot be read: "
                         + "; ".join(f"{name} ({why})" for name, why in self.bad[:3])
                         + (" ..." if len(self.bad) > 3 else ""))
        self.count.configure(text="\n".join(lines))
        again = next((iid for iid, r in self.rows.items() if r.stored is not None
                      and r.stored.path.name == was_key), None) if was_key else None
        if again is not None:
            self.tree.selection_set(again)
            self.tree.see(again)
        self._show_card()

    def _older_state(self) -> None:
        """Put back an older storage... greyed, saying why, while the vault keeps no older copy
        of the storage (each full backup makes one; a put back keeps one too). Looked at as
        the list is read again: after a read of the saves, a backup, a park or a put back."""
        copies_of = getattr(actions.api, "storage_copies", None)
        try:
            n = len(copies_of(self.app.vault_root)) if copies_of is not None else None
        except Exception:  # noqa: BLE001 - not known: the button finds out and says so
            n = None
        why = NO_OLDER if n == 0 else ""
        self.restore_btn.state(["disabled"] if why else ["!disabled"])
        itemactions.tip(self.restore_btn, why)

    def selected(self) -> Row | None:
        sel = self.tree.selection()
        return self.rows.get(sel[0]) if sel else None

    # --- what can be done -----------------------------------------------------------------------

    def actions_of(self, row: Row) -> list[list[itemactions.Action]]:
        """What can be done with ``row`` here: the card's buttons and the row's menu are both
        made from it. Fetch back... puts it into a save (a held change, greyed while the game
        runs); the notes, a file and a delete change no save."""
        act = itemactions.Action
        stored = row.stored
        if row.kept is not None:        # left out of storage: put back, after a question
            return [[act(PUT_BACK, lambda: self._put_back(row))]]
        if stored is None:              # a held change parks it: Undo takes it back
            return [[act(FETCH, None, "it is not parked yet: apply the changes first", True)]]
        leaving = storage.waiting_fetch(self.app.held.changes, stored.path.name)
        why = "it waits to go into a save already" if leaving else ""
        return [[act(FETCH, lambda: self._fetch(stored), why, True)],
                [act(NOTES, lambda: self._notes(stored)),
                 act(EXPORT, lambda: actions.export_stored(self.app, stored),
                     storage.NOT_SHARED if stored.kind in storage.ENTRY_KINDS else "")],
                [act(DELETE, lambda: self._delete(stored),
                     "it waits to go into a save" if leaving else "")]]

    def _fetch(self, stored) -> None:
        if self.app.read_only:
            self.app.set_status("Close No Man's Sky to change anything.")
            return
        if actions.fetch_stored(self.app, stored) is not None:
            self.refresh()

    def _put_back(self, row: Row) -> None:
        if actions.put_back_kept(self.app, row.kept, row.shown):
            self.refresh()

    def _restore(self) -> None:
        if actions.restore_older_storage(self.app):
            self.refresh()

    def _notes(self, stored) -> None:
        if actions.edit_notes(self.app, stored) is not None:
            self.refresh()

    def _delete(self, stored) -> None:
        if actions.delete_stored(self.app, stored):
            self.refresh()

    def row_menu(self, iid: str) -> tk.Menu | None:
        """The menu of row ``iid``: what its card offers, then sorting by Name."""
        row = self.rows.get(iid)
        if row is None:
            return None
        listmenus.pick(self.tree, iid)
        menu = listmenus.menu_of(self.tree)
        itemactions.fill_menu(menu, self.actions_of(row), self.app.read_only)
        return menu

    # --- the card -------------------------------------------------------------------------------

    def _picture(self, row: Row, into: tk.Misc) -> None:
        """What is parked as the Assets page shows it, an egg or a stack by its icon; nothing,
        and no room kept, when the game data has no picture of it."""
        from .pages_assets import INACCURATE, INACCURATE_WHY, fitted
        snap = self.snap if self.snap is not None else getattr(self.app, "snapshot", None)
        data = getattr(snap, "data", None)
        try:
            shared = row.shared()
            png = parkedpics.picture(data, shared)
            if png:
                image = fitted(tk.PhotoImage(master=self, data=base64.b64encode(png).decode(
                    "ascii")), px(self, PICTURE_ROOM))
            else:
                item = parkedpics.item(data, shared)
                image = self.app.icon(item.icon, px(self, ICON_ROOM)) if item is not None \
                    else None
        except Exception:  # noqa: BLE001 - a picture is extra: the card is made whole all the same
            log.warning("a parked asset's picture failed", exc_info=True)
            return
        if image is None:
            return
        label = self.picture = tk.Label(into, image=image, borderwidth=0,
                                        background=self.app.p.get("card", self.app.p["bg"]))
        label.picture = image               # kept with the label, or Tk lets it go
        label.pack(anchor="center", pady=(0, 8))
        if png and row.kind in INACCURATE:
            note = ttk.Label(into, text="May be inaccurate", style="Card.TLabel",
                             foreground=self.app.p["danger"])
            note.pack(anchor="center", pady=(0, 8))
            itemactions.tip(note, INACCURATE_WHY)

    def _show_card(self) -> None:
        """The selected row's card. One asked for while it is built (its rows are measured
        after update_idletasks, which runs what was queued meanwhile) waits for it: built inside
        it, it destroyed the rows the first still measured ("bad window path name")."""
        if getattr(self, "_card_building", False):
            self._card_again = True
            return
        self._card_building, self._card_again = True, False
        try:
            self._show_card_now()
        finally:
            self._card_building = False
        if self._card_again:
            self._card_again = False
            self.after_idle(self._show_card)

    def _show_card_now(self) -> None:
        into = self.card
        for w in into.winfo_children():
            w.destroy()
        self.picture = None
        into.ruler = ttk.Frame(into, style="Card.TFrame", width=px(self, 260), height=1)
        into.ruler.pack(side="bottom", fill="x")
        row = self.selected()
        f = self.app.f
        if row is None:
            ttk.Label(into, text="Select something parked" if self.rows else EMPTY,
                      style="CardMuted.TLabel",
                      wraplength=px(self, 250), justify="left").pack(anchor="w")
            return
        cells = self.cells(row)
        gone = row.stored is not None and storage.waiting_fetch(
            self.app.held.changes, row.stored.path.name)
        Selectable(into, self.app, row.shown, px(self, 250),
                   font=f["strike"] if gone else f["h2"]).pack(anchor="w", fill="x")
        sub = cells["type"] + (f"  -  {cells['cls']} class" if cells["cls"] else "")
        if sub.strip():
            Selectable(into, self.app, sub, px(self, 250), muted=True).pack(
                anchor="w", fill="x", pady=(0, 8))
        self._picture(row, into)
        facts = [("Kind", cells["kind"]), ("From save", cells["save"]),
                 *([("Inventory", row.text("inventory"))] if row.text("inventory") else []),
                 ("Platform", cells["platform"]), ("Game version", cells["version"]),
                 ("Parked", cells["parked"]), ("Notes", row.text("notes") or "(none)")]
        rows = []
        for k, v in facts:
            line = ttk.Frame(into, style="Card.TFrame")
            line.pack(fill="x")
            ttk.Label(line, text=k, style="CardMuted.TLabel").grid(row=0, column=0, sticky="nw")
            rows.append((line, v))
        into.update_idletasks()
        side = max((max(w.winfo_reqwidth() for w in r.winfo_children()) for r, _v in rows),
                   default=0) + px(self, 10)
        for line, v in rows:
            line.columnconfigure(0, minsize=side)
            line.columnconfigure(1, weight=1)
            Selectable(line, self.app, v, max(px(self, 120), px(self, 250) - side)).grid(
                row=0, column=1, sticky="new")
        if row.stored is None or gone or self._back(row):
            ttk.Label(into, text=STRANDED if row.kept is not None else NOT_YET
                      if row.stored is None else LEAVING if gone else BACK_WORDS,
                      style="CardMuted.TLabel", wraplength=px(self, 250),
                      justify="left").pack(anchor="w", pady=(8, 0))
        read_only = self.app.read_only
        groups = self.actions_of(row)
        self.buttons = {}
        for n, group in enumerate(groups):
            if n:
                ttk.Separator(into).pack(fill="x", pady=8)
            for a in group:
                b = ttk.Button(into, text=a.text, command=a.command or (lambda: None))
                b.pack(fill="x", pady=2)
                self.buttons[a.text] = b
                if not a.on(read_only):
                    b.state(["disabled"])
                if a.why:
                    itemactions.tip(b, a.why)
        if read_only and row.stored is not None:
            ttk.Label(into, text="Close No Man's Sky to fetch it back.",
                      style="CardMuted.TLabel", wraplength=px(self, 250)).pack(anchor="w")
