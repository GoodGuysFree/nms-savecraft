"""The Problems page ("a 'Problems' page, listing everything that
is a problem, with a 'fix it' button where possible. A Corvette design that would appear on the
right-side panel in the ship slots page would have a 'go to ship-slots' button for fixing").

Every live save of the platforms ticked here (vault versions left out) is checked away from the
window (:mod:`..problems`), one at a time, and what each version holds is kept between runs (as
the Ship slots page keeps its "(!)"), so a save is decoded once until the game or Savecraft
writes it again; a save with changes held is checked as held. Its problems are rows of one table
(let's make the problems page sortable, and filterable - by the type of asset
that is causing the trouble, by which save-file, etc.): sorted by a click on a heading, filtered
by save, asset, game and problems or warnings, the selected row whole below the table with **Fix
it** where Savecraft has a fix (held as any change: nothing is written until Apply All Changes;
never a Fix all) and **Go there** where a page shows it; warnings are listed too, lighter, and
never fixed. Once every save is checked, the page list names how many problems there are:
"Problems (5)"."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from nms_save_vault.core import api

from .. import present, problems, slotflags, storage, writer
from . import actions, itemactions, listmenus, savelist
from .waiting import SaveGate
from .widgets import Selectable, follows_sorting, make_sortable, px, scrolled_tree, wrap_to

log = logging.getLogger(__name__)

#: What is kept between runs, in the cache folder: each save version's problems.
FILE = "problems-v1.json"
#: The most save versions kept (only live saves are checked: older ones are not needed again).
KEPT_MOST = 300
#: How often the window looks for what the check found, in ms.
COLLECT_MS = 150
#: The marks: a problem's, a suggestion's, and a warning's, lighter.
PROBLEM_MARK, SUGGESTION_MARK, WARNING_MARK = "(!)", "(+)", "(i)"
#: Why Fix it is greyed while the game runs.
GAME_RUNS = "Close No Man's Sky to change anything."
#: The table's columns: (id, heading, width at 96 dpi) (a table, its filters
#: above it, the selected row's details below it).
COLUMNS = [("mark", PROBLEM_MARK, 40), ("save", "Save", 230), ("game", "Game", 90),
           ("asset", "Asset", 130), ("what", "What is wrong", 560), ("fix", "Fix", 50)]
#: The Game column's words, by a problem's game; a whole save's ("") says none.
GAMES = {"base": "Main game", "expedition": "Expedition", "": ""}
#: Every filter's first choice: no filter.
ALL = "All"
#: The Show filter's choices (SHOW_BOTH: everything).
SHOW_BOTH, SHOW_PROBLEMS, SHOW_SUGGESTIONS, SHOW_WARNINGS, SHOW_FIXABLE = (
    "Everything", "Problems only", "Suggestions only", "Warnings only",
    "Problems and suggestions")
SHOWS = (SHOW_BOTH, SHOW_PROBLEMS, SHOW_SUGGESTIONS, SHOW_WARNINGS, SHOW_FIXABLE)
#: What the details say with no row selected, and why its buttons are greyed then.
NOTHING_SELECTED = "Select a row to see it whole, with what Fix it does."
SELECT_ONE = "select a row first"
#: Why Go there or Fix it is greyed for the row selected.
NO_PAGE = "no page shows this"
NO_FIX = "Savecraft has no fix for this"
A_WARNING = "a warning, something to know: nothing to fix"


def _tier(p) -> str:
    """"problem", "suggestion" or "warning"."""
    return "warning" if p.warning else "suggestion" if p.suggestion else "problem"


def _counted(p) -> bool:
    """Counted beside Problems in the page list: problems only, never suggestions or
    warnings."""
    return _tier(p) == "problem"


#: Each tier's mark, and the tiers each Show choice lists.
MARKS = {"problem": PROBLEM_MARK, "suggestion": SUGGESTION_MARK, "warning": WARNING_MARK}
SHOWN = {SHOW_BOTH: {"problem", "suggestion", "warning"}, SHOW_PROBLEMS: {"problem"},
         SHOW_SUGGESTIONS: {"suggestion"}, SHOW_WARNINGS: {"warning"},
         SHOW_FIXABLE: {"problem", "suggestion"}}


def first_line(words: str) -> str:
    """The What is wrong cell: the words' first line (the details show them whole)."""
    return words.split("\n", 1)[0]


def _kept_view(app) -> dict:
    """The page's table as it was left: its sort, its columns' widths and its filters
    (Each page should have its own stored state)."""
    words = getattr(getattr(app, "settings", None), "problems_view", "") or ""
    try:
        held = json.loads(words) if words else {}
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


def load(cache_dir, signature: str) -> dict[str, list]:
    """The problems kept of each save version, {data sha256: [Problem, ...]}, when they were
    found as ``signature`` says (problems.signature); else none."""
    path = Path(cache_dir) / FILE if cache_dir else None
    try:
        held = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
    except (OSError, ValueError):
        return {}
    if not isinstance(held, dict) or held.get("signature") != signature:
        return {}
    out: dict[str, list] = {}
    for key, rows in (held.get("saves") or {}).items():
        if isinstance(rows, list):
            found = [problems.from_row(r) for r in rows]
            if all(p is not None for p in found):
                out[str(key)] = found
    return out


def keep(cache_dir, signature: str, kept: dict[str, list], first: list[str]) -> None:
    """Keep ``kept``, the versions of ``first`` (the live saves now) before any other, at most
    :data:`KEPT_MOST`. Never raises: an answer not kept is only found again."""
    if not cache_dir:
        return
    order = list(dict.fromkeys([k for k in first if k in kept] + list(kept)))[:KEPT_MOST]
    try:
        path = Path(cache_dir) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"signature": signature, "saves": {
            k: [problems.to_row(p) for p in kept[k]] for k in order}}), encoding="utf-8")
    except OSError:
        log.info("the problems found were not kept")


#: Each live save file's sha256 by how it stood (path, size, time, file id): a file that did
#: not change is not read again for it, only looked at (as saveindex does for its facts). A
#: file changed less than :data:`SETTLE_NS` ago is read every time.
_SHAS: dict[tuple, str] = {}
_SHAS_MOST = 256
SETTLE_NS = 2_000_000_000
#: Held while ``_SHAS`` is looked in or changed: a check replaced by a new one may still be
#: finishing beside it (the oldest let go while the other added one).
_SHAS_LOCK = threading.Lock()


def _sha_of_file(path: Path) -> tuple[str, bytes | None]:
    """(the file's sha256, its bytes when they were read for it)."""
    st = path.stat()
    stood = (os.path.normcase(str(path)), st.st_size, st.st_mtime_ns, st.st_ino)
    settled = time.time_ns() - st.st_mtime_ns > SETTLE_NS
    with _SHAS_LOCK:
        known = _SHAS.get(stood) if settled else None
    if known is not None:
        return known, None
    raw = path.read_bytes()
    key = slotflags.sha_of(raw)
    if settled:
        with _SHAS_LOCK:
            while len(_SHAS) >= _SHAS_MOST:
                _SHAS.pop(next(iter(_SHAS)))
            _SHAS[stood] = key
    return key, raw


def check_one(place, member, text: bytes | None, data, newest, kept: dict,
              held_kept: dict, doing: dict | None = None) -> tuple[str | None, list, bool]:
    """(its key, its problems, whether it was checked now) of the live save at ``place``
    (``member``): as held when ``text`` (its held changes made) is given, else as on disk. A
    version checked before is not read again: ``kept`` and ``held_kept`` are shared by every
    check, and one another check reads right now (``doing``: key -> its Event) is waited for,
    never read twice (a check replaced by a new read decoded it again). No Tk
    here: it runs away from the window."""
    info = getattr(member, "info", None)
    base = getattr(info, "base_version", None)
    try:
        known = api.known_game_version(member, platform=place.platform)
    except ValueError:
        known = True
    raw = None
    if text is not None:
        key, store = "held:" + hashlib.sha256(text).hexdigest(), held_kept
    else:
        key, raw = _sha_of_file(Path(member.data_path))
        store = kept
        if key not in store and raw is None:    # known by how it stands, not checked: read now
            raw = Path(member.data_path).read_bytes()
            key = slotflags.sha_of(raw)
    doing = {} if doing is None else doing
    while True:
        if key in store:
            return key, store[key], False
        mine = threading.Event()
        other = doing.setdefault(key, mine)
        if other is mine:
            break
        other.wait()                    # another check reads it now: its answer
    try:
        if text is not None:
            root = api.parse_text(text)
        else:
            hint = getattr(info, "size_decompressed", None)
            root = api.decode_save(raw, bare_size_hint=hint or None).root
        found = problems.check(problems.Look(root, data, base, newest, known))
        store[key] = found
    finally:
        doing.pop(key, None)
        mine.set()
    return key, found, True


def _busy(app) -> bool:
    """Whether a change is planned or written now, or the window looks for a write that
    stopped part-way: the check reads no save meanwhile (on Windows a save open
    for reading cannot be replaced)."""
    return bool(getattr(app, "working", False) or getattr(app, "checking", False))


class ProblemsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []           # the live saves listed (the platforms ticked)
        self.unreadable: list = []      # the saves that could not be read (their places)
        self.found: dict = {}           # place -> its problems, as last checked
        self.count: int | None = None   # problems (not warnings) once every save was checked
        self.checking = False
        self._left = 0                  # saves not checked yet in this pass
        self._signature = ""
        self.kept: dict[str, list] = {}         # data sha256 -> problems (kept between runs)
        self._held_kept: dict[str, list] = {}   # a held save's text -> problems (this run)
        self._doing: dict[str, threading.Event] = {}    # what a check reads now, by key
        self._keys: list[str] = []      # the versions checked in this pass
        self._added = False             # a version not kept before was checked
        self._results: queue.Queue = queue.Queue()
        self._gen = 0
        self._cancel: threading.Event | None = None
        self._hold = threading.Event()  # the check waits while it is set (a change written)
        self._job: str | None = None
        self._shown: tuple | None = None
        self.entries: dict[str, tuple] = {}     # each row of the table: (place, problem)
        self._save_places: dict[str, object] = {}   # the Save filter's words -> the save
        self._view: dict = _kept_view(app)      # the sort, widths and filters as kept
        self._build()
        self.bind("<Destroy>", lambda e: self._stop() if e.widget is self else None, add="+")

    def _stop(self) -> None:
        self._gen += 1
        if self._cancel is not None:
            self._cancel.set()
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
        ttk.Label(head, text="Problems", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   the problems Savecraft finds in your saves, and what it can fix",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        # its own platforms and order (Each page should have its own stored
        # state)
        self.filter = savelist.SaveFilter(self.app, "problems", self._refill)
        self.filter.bar(self).pack(fill="x", pady=(8, 4))
        self.state_line = ttk.Label(self, style="Muted.TLabel")
        self.state_line.pack(anchor="w")
        legend = ttk.Label(self, style="Muted.TLabel", justify="left", text=(
            f"{PROBLEM_MARK} a problem; {SUGGESTION_MARK} a suggestion, something you may want "
            f"to change; {WARNING_MARK} a warning, something to know. Fix it makes a change that "
            "waits for Apply All Changes; Go there shows it on its page."))
        legend.pack(anchor="w", fill="x", pady=(2, 6))
        wrap_to(legend, self, pad=px(self, 20), floor=px(self, 300))
        # the filters (filterable - by the type of asset that is causing the
        # trouble, by which save-file, etc.): only what occurs is offered
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))
        kept = self._view.get("filters") if isinstance(self._view.get("filters"), dict) else {}
        self.boxes: dict[str, ttk.Combobox] = {}
        for key, words, width in (("save", "Save:", 36), ("asset", "Asset:", 18),
                                  ("game", "Game:", 12), ("show", "Show:", 22)):
            ttk.Label(bar, text=words).pack(side="left", padx=(0 if key == "save" else 12, 4))
            box = ttk.Combobox(bar, state="readonly", width=width)
            box.pack(side="left")
            first = SHOW_BOTH if key == "show" else ALL
            box.configure(values=[first] if key != "show" else list(SHOWS))
            value = kept.get(key)
            if key == "show" and value not in SHOWS:    # a choice of an older version
                value = first
            box.set(value if isinstance(value, str) and value and key != "save" else first)
            box.bind("<<ComboboxSelected>>", lambda e: self._filtered())
            self.boxes[key] = box
        # the save chosen, by its place, until the saves are read (its words hold its release)
        self._kept_save = kept.get("save") if isinstance(kept.get("save"), str) else ""
        self.save_box, self.asset_box = self.boxes["save"], self.boxes["asset"]
        self.game_box, self.show_box = self.boxes["game"], self.boxes["show"]
        clear = ttk.Button(bar, text="Clear sort", command=self.app.clear_sort)
        clear.pack(side="right")
        # every filter back to All, in the app's words for it; greyed while none is set
        # (kept filters hid rows quietly, with no way back but one box at a time)
        self.clear_filter_btn = ttk.Button(bar, text="Clear Filter", command=self.clear_filter)
        self.clear_filter_btn.pack(side="right", padx=(0, 8))
        self.clear_filter_btn.state(["!disabled"] if self.filtering() else ["disabled"])
        # a filter that hides every row says so; one that hides some, how many
        self.filter_note = ttk.Label(self, style="Warn.TLabel")
        self.filter_note.pack(anchor="w")
        # the selected row's details under the table, as tall as its words (packed first: the
        # table takes what is left, never the details' room)
        self.details = ttk.Frame(self, style="Card.TFrame", padding=10)
        self.details.pack(side="bottom", fill="x", pady=(6, 0))
        frame, self.tree = scrolled_tree(self, COLUMNS, height=12)
        frame.pack(fill="both", expand=True, pady=(4, 0))
        self.details.lift()                 # Tab: the table, then Go there and Fix it below it
        self.sorter = make_sortable(self.tree)
        follows_sorting(clear, self.tree)
        self.app.paint_tag(self.tree, "warning", foreground="muted")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._details(), add="+")
        # a double-click goes there, as a double-click opens what it is clicked on elsewhere
        self.tree.bind("<Double-1>", self._double, add="+")
        listmenus.on_right(self.tree, self._menu)
        # its columns as the user leaves them (a drag, a fit), kept
        self.tree.bind("<ButtonRelease-1>",
                       lambda e: self.after(60, self._keep_view), add="+")
        self._restore_view()
        self.sorter.watchers.append(self._keep_view)
        self.detail_head = ttk.Label(self.details, style="Card.TLabel", font=self.app.f["bold"])
        self.detail_head.pack(anchor="w", fill="x")
        self.detail_text = Selectable(self.details, self.app, NOTHING_SELECTED, px(self, 700),
                                      muted=True)
        self.detail_text.pack(anchor="w", fill="x", pady=(4, 6))
        buttons = ttk.Frame(self.details, style="Card.TFrame")
        buttons.pack(anchor="w")
        self.go_btn = ttk.Button(buttons, text="Go there", command=self.go_selected)
        self.go_btn.pack(side="left")
        self.fix_btn = ttk.Button(buttons, text="Fix it", command=self.fix_selected)
        self.fix_btn.pack(side="left", padx=(6, 0))
        # the How-To video of the row's kind, in the browser (GGF 2026-12-31)
        self.watch_btn = ttk.Button(buttons, text="Watch how", command=self.watch_selected)
        self.watch_btn.pack(side="left", padx=(6, 0))
        self._details()

    @property
    def first_fix(self):
        """Fix it, under the table (the search box flashes it)."""
        return self.fix_btn

    @property
    def first_go(self):
        """Go there, under the table."""
        return self.go_btn

    # --- what is kept of the table ---------------------------------------------------------

    def _restore_view(self) -> None:
        """The sort and the columns' widths as the page was left."""
        tree, view = self.tree, self._view
        sort = view.get("sort")
        if (isinstance(sort, list) and len(sort) == 3 and sort[0] in tree["columns"]
                and isinstance(sort[1], bool) and isinstance(sort[2], int)):
            self.sorter.restore(tuple(sort))
        weights = view.get("weights")
        if isinstance(weights, dict):
            for cid, w in weights.items():
                if cid in tree.col_weights and isinstance(w, int) and w > 0:
                    tree.col_weights[cid] = w
        fitted = view.get("fitted")
        if isinstance(fitted, dict):
            for cid, w in fitted.items():
                if cid in tree.col_weights and isinstance(w, int) and w > 0:
                    tree.fitted[cid] = w
                    tree.column(cid, width=w, stretch=False)

    def view_state(self) -> dict:
        """The sort, the columns' widths and the filters, as they are kept."""
        return {"sort": list(self.sorter.state()),
                "weights": {c: int(w) for c, w in self.tree.col_weights.items()},
                "fitted": {c: int(w) for c, w in getattr(self.tree, "fitted", {}).items()},
                "filters": {"save": self._kept_save, "asset": self.asset_box.get(),
                            "game": self.game_box.get(), "show": self.show_box.get()}}

    def _keep_view(self) -> None:
        """Keep the table's sort, widths and filters for the next start, when they changed."""
        try:
            state = self.view_state()
        except tk.TclError:                     # the window is going
            return
        if state == self._view:
            return
        self._view = state
        settings = getattr(self.app, "settings", None)
        keep = getattr(self.app, "keep_settings", None)
        if settings is not None and keep is not None and hasattr(settings, "problems_view"):
            keep(dataclasses.replace(settings, problems_view=json.dumps(state, sort_keys=True)))

    # --- the saves -------------------------------------------------------------------------

    def _refill(self) -> None:
        """Other platforms ticked, or Sort by name: the table from its top
        ("When selecting/de-selecting platforms, need to reset the scrollbar")."""
        self.tree.yview_moveto(0.0)
        if self.snap is not None:
            self.on_snapshot(self.snap)
            self.fill()                         # what is known of the saves listed, at once

    def on_snapshot(self, snap) -> None:
        """A new read (after Apply, or the game saved): every save listed is checked again; a
        version checked before is not read again."""
        self.snap = snap
        self.saves = self.filter.shown(list(snap.live.saves))
        self.unreadable = [p for p in snap.live.unreadable
                           if present.platform_key(p) not in self.filter.hidden()]
        for place in self.unreadable:           # listed, never checked
            self.found[place] = [problems.unreadable()]
        signature = problems.signature(snap.data)
        if signature != self._signature:            # other game data: found again
            self._signature = signature
            self.kept = load(getattr(self.app, "cache_dir", None), signature)
            self._held_kept = {}
        self.check()

    def on_held(self) -> None:
        """A change held or taken back: the saves with changes held are checked as held."""
        if self.snap is not None:
            self.check()

    def on_show(self) -> None:
        self.fill()

    def on_read_only(self) -> None:
        self._details()

    def on_theme(self) -> None:
        """The details' words in the new look (a Selectable is coloured as it is made)."""
        p = self.app.p
        self.detail_text.configure(background=p["card"], selectbackground=p["sel_bg"],
                                   selectforeground=p["sel_fg"],
                                   inactiveselectbackground=p["sel_bg"])
        self._details()

    def reading(self) -> bool:
        """The arrow with the hourglass while it checks, when it is in view."""
        return self.checking and getattr(self.app, "current", "") == "problems"

    # --- the check, away from the window ---------------------------------------------------

    def check(self) -> None:
        """Check every save listed, one at a time, on a thread of its own; a check going on is
        stopped (its answers so far are kept)."""
        self._stop()
        gen = self._gen
        held = getattr(self.app, "held", None)
        jobs = [(s.place, s.member, held.text(s.place) if held is not None and held.holds(
            s.place) else None) for s in self.saves]
        snap = self.snap
        data = snap.data if snap is not None else None
        settings = getattr(self.app, "settings", None)
        newest = writer.newest_set(settings.game_data_dir()) if settings is not None else None
        kept, held_kept, doing = self.kept, self._held_kept, self._doing     # shared
        results, hold, quiet = self._results, self._hold, getattr(self.app, "quiet", None)
        # the thread never touches the window (one freed off the window's thread breaks Tcl
        # for the whole process): whether a change is made it learns from the window's gate,
        # which it reads through, so no change begins between the look and the read
        gate = getattr(self.app, "save_gate", None) or SaveGate()
        self._cancel = cancel = threading.Event()
        self._keys, self._left, self.checking = [], len(jobs), True
        self._hold_now()
        self._say()

        def work() -> None:
            try:
                for place, member, text in jobs:
                    got = None
                    while got is None and not cancel.is_set():
                        while (hold.is_set() or gate.closed) and not cancel.is_set():
                            time.sleep(0.1)
                        if quiet is not None:
                            quiet.wait()        # the window's own drawing first
                        with gate.reading() as may:
                            if not may or hold.is_set() or cancel.is_set():
                                continue        # a change began meanwhile: wait for it
                            try:
                                got = check_one(place, member, text, data, newest, kept,
                                                held_kept, doing)
                            except Exception as exc:  # noqa: BLE001 - one save never stops
                                log.info("a save could not be checked for problems: %s",
                                         type(exc).__name__)          # the others
                                got = (None, [problems.unreadable()], False)
                    if cancel.is_set():
                        return
                    key, found, fresh = got
                    results.put((gen, place, key, found, fresh))
            finally:
                results.put((gen, None, None, None, False))
        threading.Thread(target=work, name="savecraft-problems", daemon=True).start()
        self._job = self.app.after(COLLECT_MS, self._collect)

    def check_now(self) -> None:
        """Check every save listed here and now, and show it (the tests)."""
        self.check()
        while self.checking:
            self._results_in(block=True)
        self.fill()

    def _hold_now(self) -> None:
        """The check waits while a change is planned or written (a save being replaced is
        never read), and while the window looks for a write that stopped part-way."""
        if _busy(self.app):
            self._hold.set()
        else:
            self._hold.clear()

    def _collect(self) -> None:
        self._job = None
        self._hold_now()
        if self._results_in():
            self.fill()
            self._mark_nav()
        if self.checking and self.winfo_exists():
            self._job = self.app.after(COLLECT_MS, self._collect)

    def _results_in(self, block: bool = False) -> bool:
        """Take what the check found so far; True when anything came."""
        got = False
        while True:
            try:
                gen, place, key, found, fresh = self._results.get(timeout=0.05) if block \
                    else self._results.get_nowait()
            except queue.Empty:
                return got
            # a version a replaced check found is kept all the same (in the shared answers
            # already): only written down
            self._added = self._added or fresh
            if gen != self._gen:
                continue
            got = True
            if place is None:
                self._done()
                return got
            self.found[place] = found
            self._left = max(0, self._left - 1)
            if key is not None and not key.startswith("held:"):
                self._keys.append(key)          # the live saves' versions, kept first

    def _done(self) -> None:
        self.checking = False
        self._left = 0
        self.count = sum(1 for p in self.listed_problems() if _counted(p[1]))
        if self._added:                         # only what is new is written
            keep(getattr(self.app, "cache_dir", None), self._signature, self.kept, self._keys)
            self._added = False
        # only the newest held states are wanted; the keys taken in one go (a check replaced
        # by this one may still add one beside it)
        for old in list(self._held_kept)[:-50]:
            self._held_kept.pop(old, None)
        self._say()
        self._mark_nav()

    def _mark_nav(self) -> None:
        """The page list names how many problems there are once every save is checked
        (Problems (5)); just "Problems" when there are none or before."""
        button = getattr(self.app, "nav_buttons", {}).get("problems")
        if button is None:
            return
        text = "   Problems" + (f" ({self.count})" if self.count else "")
        if button.cget("text") != text:
            button.configure(text=text)
            fit = getattr(self.app, "_fit_nav", None)
            if fit is not None:
                fit()

    # --- what is listed --------------------------------------------------------------------

    def listed_problems(self) -> list[tuple]:
        """(place, problem) of every save listed, in its order: problems, then suggestions, then
        warnings."""
        out = []
        for place in [s.place for s in self.saves] + self.unreadable:
            found = self.shown_of(place)
            out += [(place, p) for p in found if _counted(p)]
            out += [(place, p) for p in found if p.suggestion and not p.warning]
            out += [(place, p) for p in found if p.warning]
        return out

    def shown_of(self, place) -> list:
        """What is listed of the save at ``place``: none of it when its one entry is the warning
        that it is too old for Savecraft (problems.shown)."""
        return problems.shown(self.found.get(place, ()))

    def _label(self, place) -> str:
        snap = self.snap
        s = next((s for s in self.saves if s.place == place), None)
        if snap is None:
            return ""
        if s is not None:
            return snap.picker_label_of(s)
        row = next((r for r in snap.saves if r.place == place), None)    # one not read
        return snap.save_label(place, getattr(row, "name", "") or "")

    def _say(self) -> None:
        """How far the check is, and what it found: the saves checked (never one that could not
        be read), their problems and warnings."""
        checked = [s.place for s in self.saves]
        found = [p for place in checked for p in self.shown_of(place)]
        n = len(checked)
        bad = sum(1 for p in found if _counted(p))
        offered = sum(1 for p in found if p.suggestion and not p.warning)
        warned = len(found) - bad - offered
        if self.checking:
            text = f"Checking the saves... {n - self._left} of {n}"
        elif not n:
            text = "No save to check."
        elif not found:
            text = f"No problems found in {n} save{'s' if n != 1 else ''}."
        else:
            text = (f"{n} save{'s' if n != 1 else ''} checked: {bad} problem"
                    f"{'s' if bad != 1 else ''}, "
                    + (f"{offered} suggestion{'s' if offered != 1 else ''}, " if offered else "")
                    + f"{warned} warning{'s' if warned != 1 else ''}.")
        if self.unreadable:
            k = len(self.unreadable)
            text += f" {k} save{'s' if k != 1 else ''} can't be read."
        self.state_line.configure(text=text)

    # --- the table -------------------------------------------------------------------------

    def _offer(self, listed: list[tuple]) -> None:
        """Each filter offers what occurs in the rows listed, and the choice
        made; a choice that no longer occurs is let go once every save is checked (the save
        whose problems were all fixed: every row again, never an empty table for it)."""
        labels: dict[str, object] = {}
        for place, _p in listed:
            labels.setdefault(self._label(place), place)
        self._save_places = labels
        if self._kept_save and self.save_box.get() == ALL:     # as it was left, once read
            word = next((w for w, pl in labels.items()
                         if storage.key_of(pl) == self._kept_save), None)
            if word is not None:
                self.save_box.set(word)
            elif not self.checking:
                # its save has no row once every save is checked: what the box shows (All)
                # is what filters, and what is kept; never a jump to that save later, hiding
                # every other save's rows
                self._kept_save = ""
                self.after_idle(self._keep_view)
        assets = sorted({problems.asset_of(p) for _pl, p in listed}, key=str.casefold)
        games = [GAMES[g] for g in ("base", "expedition")
                 if any(p.context == g for _pl, p in listed)]
        for box, values in ((self.save_box, list(labels)), (self.asset_box, assets),
                            (self.game_box, games)):
            chosen = box.get()
            if chosen != ALL and chosen not in values and not self.checking:
                chosen = ALL
                box.set(ALL)
                if box is self.save_box:
                    self._kept_save = ""
            box.configure(values=[ALL] + values + ([chosen] if chosen not in (ALL, *values)
                                                   else []))

    def _passes(self, place, p: problems.Problem) -> bool:
        """Whether the row of ``p`` (of the save at ``place``) passes the filters."""
        save = self._save_places.get(self.save_box.get())
        if self.save_box.get() != ALL and save != place:
            return False
        if self.asset_box.get() != ALL and problems.asset_of(p) != self.asset_box.get():
            return False
        if self.game_box.get() != ALL and GAMES.get(p.context, "") != self.game_box.get():
            return False
        return _tier(p) in SHOWN[self.show_box.get()] if self.show_box.get() in SHOWN else True

    def _filtered(self) -> None:
        """A filter changed: the table again, from its top; kept for the next start."""
        save = self._save_places.get(self.save_box.get())
        self._kept_save = storage.key_of(save) if save is not None else ""
        self._shown = None
        self.tree.yview_moveto(0.0)
        self.fill()
        self._keep_view()

    def fill(self) -> None:
        """The rows of every save listed that pass the filters, sorted as chosen; the row
        selected stays selected. Nothing is made again while the rows stay the same."""
        self._say()
        if getattr(self.app, "current", "") != "problems":
            return                              # made when the page is shown
        listed = self.listed_problems()
        self._offer(listed)
        rows = [(place, p) for place, p in listed if self._passes(place, p)]
        shown = (tuple(rows), tuple(self._label(pl) for pl, _p in rows))
        if shown != self._shown:
            self._shown = shown
            chosen = self.chosen()
            tree = self.tree
            tree.delete(*tree.get_children())
            self.entries = {}
            for n, (place, p) in enumerate(rows):
                iid = f"p{n}"
                self.entries[iid] = (place, p)
                tree.insert("", "end", iid=iid, tags=("warning",) if p.warning else (), values=(
                    MARKS[_tier(p)], self._label(place),
                    GAMES.get(p.context, ""), problems.asset_of(p), first_line(p.words),
                    "Yes" if p.fix and not p.warning else ""))
            self.sorter.again()
            again = next((iid for iid, e in self.entries.items() if e == chosen), None)
            if again is not None:
                tree.selection_set(again)
                tree.see(again)
        hidden = len(listed) - len(rows)
        self.filter_note.configure(text="" if not hidden else (
            f"Showing {len(rows):,} of {len(listed):,} rows: the filters hide the rest."
            if rows else
            f"Nothing matches these filters: {hidden} row{'s are' if hidden != 1 else ' is'} "
            f"hidden. Set a filter to {ALL} to see {'them' if hidden != 1 else 'it'}."))
        self.clear_filter_btn.state(["!disabled"] if self.filtering() else ["disabled"])
        self._details()

    def filtering(self) -> bool:
        """Whether a filter is set (a box not at its first choice)."""
        return any(box.get() != (SHOW_BOTH if key == "show" else ALL)
                   for key, box in self.boxes.items())

    def clear_filter(self) -> None:
        """Clear Filter: every filter back to its first choice, the table again."""
        for key, box in self.boxes.items():
            box.set(SHOW_BOTH if key == "show" else ALL)
        self._filtered()

    def chosen(self) -> tuple | None:
        """(place, problem) of the row selected; None with none."""
        sel = self.tree.selection()
        return self.entries.get(sel[0]) if len(sel) == 1 else None

    # --- the row selected ------------------------------------------------------------------

    def _why_not(self, entry: tuple | None) -> tuple[str, str]:
        """Why Go there and Fix it are greyed for ``entry`` ("" when they are not)."""
        if entry is None:
            return SELECT_ONE, SELECT_ONE
        place, p = entry
        go = "" if p.where else NO_PAGE
        if p.warning:
            fix = A_WARNING
        elif not p.fix:
            fix = NO_FIX
        elif getattr(self.app, "read_only", False):
            fix = GAME_RUNS
        else:
            fix = writer.place_why(place)
        return go, fix

    def _details(self) -> None:
        """The row selected, whole, below the table: its save and asset, its words and what Fix
        it does; Go there and Fix it, greyed saying why (the game running, a save Savecraft
        does not change)."""
        entry = self.chosen()
        if entry is None:
            head, words = "", NOTHING_SELECTED
        else:
            place, p = entry
            game = GAMES.get(p.context, "")
            head = " - ".join(w for w in (self._label(place), game, problems.asset_of(p)) if w)
            words = p.words + (f"\n\nFix it: {p.fix}" if p.fix and not p.warning else "")
        # written only when they change: a check's results come every moment after an Apply or
        # a game save, and words selected there stay selected
        if str(self.detail_head.cget("text")) != head:
            self.detail_head.configure(text=head)
        text = self.detail_text
        colour = self.app.p["muted"] if entry is None or entry[1].warning else self.app.p["fg"]
        if str(text.cget("foreground")) != colour:
            text.configure(foreground=colour)
        if text.cget("text") != words:
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", words)
            text.configure(state="disabled")
            if text.winfo_width() > px(self, 100):  # laid out: as many lines as the words take
                text.fit()                          # (else at its first width, on its own)
        go, fix = self._why_not(entry)
        watch = self._watch_why(entry)
        for button, why in ((self.go_btn, go), (self.fix_btn, fix), (self.watch_btn, watch)):
            button.state(["disabled"] if why else ["!disabled"])
            itemactions.tip(button, why)

    def _video_of(self, entry: tuple | None):
        """The How-To video of ``entry``'s kind (howto.PROBLEM_VIDEOS), or None."""
        from .. import howto
        if entry is None:
            return None
        vid = howto.PROBLEM_VIDEOS.get(entry[1].kind)
        return howto.videos().by_id(vid) if vid else None

    def _watch_why(self, entry: tuple | None) -> str:
        """Why Watch how is greyed for ``entry`` ("" when it is not)."""
        from .. import howto
        if entry is None:
            return SELECT_ONE
        video = self._video_of(entry)
        if video is None:
            return "no video shows this yet"
        return "" if howto.videos().link(video) else howto.COMING_SOON

    def watch_selected(self) -> str | None:
        """Watch how: the How-To video of the row selected, in the browser; its link."""
        from .. import howto
        from .pages_howto import open_link
        video = self._video_of(self.chosen())
        link = howto.videos().link(video) if video is not None else None
        if link is not None and not open_link(link):
            self.app.set_status(f"Savecraft could not open your web browser: the video is at "
                                f"{link}")
        return link

    def _menu(self, iid: str):
        """A row's right-click menu: Go there and Fix it, greyed saying why."""
        listmenus.pick(self.tree, iid)
        self._details()
        menu = listmenus.menu_of(self.tree)
        go, fix = self._why_not(self.entries.get(iid))
        listmenus.entry(menu, "Go there", self.go_selected, not go, go)
        listmenus.entry(menu, "Fix it", self.fix_selected, not fix, fix)
        return menu

    def _double(self, event) -> str | None:
        """A double-click on a row: Go there (never on a heading: that fits a column)."""
        if self.tree.identify_region(event.x, event.y) not in ("cell", "tree"):
            return None
        iid = self.tree.identify_row(event.y)
        if iid in self.entries:
            self.tree.selection_set(iid)
            self.go_selected()
            return "break"
        return None

    def go_selected(self) -> None:
        entry = self.chosen()
        if entry is not None and entry[1].where:
            self.go_there(*entry)

    def fix_selected(self):
        entry = self.chosen()
        if entry is None or self._why_not(entry)[1]:
            return None
        return self.fix(*entry)

    # --- doing -----------------------------------------------------------------------------

    def fix(self, place, p: problems.Problem):
        """Fix it: the problem's fix, held as any change (one problem at a
        time, never a Fix all). Nothing held (the save changed since it was checked, said by
        the fix; or refused): the saves are checked again."""
        made = actions.fix_problem(self.app, place, p)
        if made is None:
            self.check()
        return made

    def go_there(self, place, p: problems.Problem) -> None:
        """Go there: the page that shows the problem, with its save (and what it is about)
        chosen; a step Back returns from."""
        app = self.app
        page, *what = p.where
        if page == "shipslots":
            slot, design = (list(what) + [None, None])[:2]
            why = app.page("shipslots").origin_why(place, None)
            if why:
                app.set_status(why)
                return
            app.step()
            app.pick_save(place)
            app.show("shipslots", record=False).show_origin(place, None, slot, design, None,
                                                            p.context or None)
        elif page == "inventories":
            owner, index, field = what
            app.open_inventory(place, p.context, owner, index, field)
        elif page in ("companions", "multitools"):
            app.step()
            app.pick_save(place)
            target = app.show(page, record=False)
            target.filter.reveal(place)
            game = p.context or None        # the game of the problem
            if page == "companions":
                target.restore((place, ("egg", what[0]) if what else None, game))
            else:
                target.restore((place, None, None, game))
        elif page == "optimize":           # its save chosen: Remove duplicates is there
            app.step()
            app.pick_save(place)
            app.show("optimize", record=False)
        elif page == "saves":
            app.step()
            app.pick_save(place)
            target = app.show("saves", record=False)
            target.filter.reveal(place)
            iid = next((i for i, r in target.rows.items() if r.place == place), None)
            if iid is not None:
                target.tree.selection_set(iid)
                target.tree.see(iid)
                target.update_idletasks()
            button = getattr(target, what[0], None) if what else None
            if button is not None:
                from . import finder
                finder.flash(app, button)
