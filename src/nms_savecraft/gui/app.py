"""The main window: navigation, the global search, the status bar, and reading everything on a
worker thread (the window never waits on a save or the vault).

Changes are held (:mod:`..held`) until the user applies them all; the window shows the saves
as held. While No Man's Sky runs it changes nothing and says so (DESIGN S11); it rereads when
a live save or the vault changes (another app, or the game saving), polled every few seconds
and on focus. Closing with changes held asks first.
"""
from __future__ import annotations

import logging
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from collections import deque
from dataclasses import replace
from pathlib import Path
from tkinter import ttk

from nms_save_vault.core import api

from .. import (__version__, clipboard, config, held, present, share, storage, updates, whatsnew,
                writer)
from . import messagebox
from . import loader, maingc, theme, timing, widgets
from .waiting import Quiet, SaveGate, wait_cursor, waits
from .widgets import px, selectable_labels

log = logging.getLogger(__name__)

POLL_MS = 100                           # how often the worker's results are looked for
#: Ctrl+Z away from the page a change was made on
UNDO_ELSEWHERE = "You need to go to the Changes page and select the change you want to Undo."
WATCH_MS = 4000                         # how often the saves, the vault and the game are checked
#: How often the game is looked for while the window is behind another one or minimized
#: (every WATCH_MS while it is in front; at once as it comes back and as a change starts)
GAME_IDLE_S = 20.0
#: The longest the vault's history waits for the saves to be shown first (a window that never
#: shows them still gets it)
PARTIAL_WAIT_S = 60
# The workers decode saves in pure Python. Every Tk call lets go of the GIL and waits to take
# it back; at Python's 5 ms switch interval that wait is a whole timer tick on Windows (about
# 12 ms measured), so a list of a few thousand rows took seconds while the vault was read.
# Under a millisecond the wait is next to nothing (28 ms for 2,000 rows), and a worker loses
# no speed while the window is idle.
SWITCH_S = 0.0005
SEARCH_HINT = "Search actions (help), items, assets, ..."
#: While Savecraft works the window takes no click or key, on every page; once the work has
#: gone on this long a box in its middle says what it does, with a moving bar (GGF
#: 2026-12-29: "start a timer, and if it takes more than a second or two, open that box";
#: quicker work shows no box, which would only flash)
BOX_AFTER_S = 1.5
#: Why a page's platform tick is greyed.
NO_PLATFORM = "No {} save is on this machine."
_GEOMETRY = re.compile(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)")


def _assets_sorts(page) -> str:
    """The Assets page's sorts as the setting keeps them."""
    from .pages_assets import sorts_text
    return sorts_text(page)


def _desktop(widget) -> tuple[int, int, int, int]:
    """The desktop every screen together makes, (left, top, width, height); off Windows, the
    screen Tk knows."""
    if sys.platform == "win32":
        try:
            import ctypes
            metric = ctypes.windll.user32.GetSystemMetrics
            return metric(76), metric(77), metric(78), metric(79)    # SM_*VIRTUALSCREEN
        except (AttributeError, OSError):
            pass
    return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


def fits(kept: str, widget) -> str:
    """A window size and place kept from the last start, as Tk takes it: the size alone when
    the place is on no screen now (one unplugged since), "" when it is not one."""
    m = _GEOMETRY.fullmatch(kept or "")
    if m is None:
        return ""
    w, h = int(m.group(1)), int(m.group(2))
    x, y = int(m.group(3).replace("+", "", 1)), int(m.group(4).replace("+", "", 1))
    left, top, width, height = _desktop(widget)
    seen = (left - w + 100 <= x <= left + width - 100) and (top <= y <= top + height - 100)
    return kept if seen else f"{w}x{h}"


#: How far one notch of the sideways wheel moves a list, in pixels (Tk's own step is one).
SIDEWAYS_STEP = 60


def sideways(e) -> str:
    """One notch of a mouse's sideways wheel (Tk makes it Shift-wheel; right is a negative
    delta) scrolls the list under it sideways; a list that fits stays where it is.
    """
    try:
        if not fits_across(e.widget):
            e.widget.xview_scroll(wheel_steps(e.delta) * SIDEWAYS_STEP, "units")
    except (AttributeError, tk.TclError):
        pass
    return "break"


def wheel_steps(delta: int) -> int:
    """How many steps a wheel event scrolls, down or right positive: a notch (120) one, a
    touchpad's smaller move one too, the same either way."""
    if not delta:
        return 0
    return -(abs(delta) // 120 or 1) * (1 if delta > 0 else -1)


def title_text(data_root=None) -> str:
    """The window's title: the name, and the newest game version Savecraft changes saves of,
as its code knows it (writer.SUPPORTED: "Our code
    supports 7.14, so the title should say that!"), never the game data or saves around it.
    ``data_root`` is not read."""
    return f"NMS Savecraft {__version__} — supports No Man's Sky up to {writer.SUPPORTED}"


def fits_across(widget) -> bool:
    """Whether all of ``widget``'s content is in view across: nothing to scroll sideways."""
    try:
        first, last = (float(v) for v in widget.xview())
    except (AttributeError, tk.TclError, TypeError, ValueError):
        return False
    return first <= 0.0 and last >= 1.0


def _scale(full: int, size: int, grow: bool = False) -> tuple[int, int]:
    """(zoom, subsample) that bring ``full`` px to the most that is at most ``size`` px: the
    zoom at most 4 to shrink; enlarged (zoom at most 10) only when ``grow``, else (1, 1) when
    it fits already."""
    if full <= size and not grow:
        return 1, 1
    best = (1, max(1, -(-full // size)))
    for zoom in range(2, 11 if grow else 5):
        step = -(-zoom * full // size)
        if zoom * best[1] > best[0] * step:      # zoom/step bigger than the best so far
            best = (zoom, step)
    return best


def clip_tip(state: str, why: str) -> str:
    """The clipboard line's words on the mouse: why what is selected takes it not (a sentence
    as said, a reason after "Not pasted here:"), that it does, or none."""
    if state == clipboard.REFUSED:
        return why if why[:1].isupper() and why.endswith(".") else f"Not pasted here: {why}."
    if state == clipboard.FITS:     # a quick check: the paste itself checks the save again
        return "What is selected takes it, as far as Savecraft can tell before the paste."
    return ""


class App(tk.Tk):
    # A change being made, and a look for a write that stopped part-way: each sets the gate the
    # saves are read through off the window's thread (waiting.SaveGate) as it is set, so such a
    # read never begins once either has (the thread never looks at the window itself).
    @property
    def working(self) -> bool:
        return self.__dict__.get("_working_now", False)

    @working.setter
    def working(self, on: bool) -> None:
        self.__dict__["_working_now"] = on
        self._gate_now()

    @property
    def checking(self) -> bool:
        return self.__dict__.get("_checking_now", False)

    @checking.setter
    def checking(self, on: bool) -> None:
        self.__dict__["_checking_now"] = on
        self._gate_now()

    def _gate_now(self) -> None:
        gate = self.__dict__.get("save_gate")
        if gate is not None:
            gate.close(bool(self.working or self.checking))

    def __init__(self, *, settings: config.Settings | None = None, folders: list[Path] | None = None,
                 vault_root: Path | None = None, cache_dir: Path | None = None,
                 history: bool = True, watch: bool = True) -> None:
        super().__init__()
        maingc.start(self)          # garbage collected on this thread only (Tcl)
        sys.setswitchinterval(SWITCH_S)
        api.set_app("nms-savecraft", __version__)
        # the window's page, size and place are kept for the next start only when the
        # settings are the user's own (read here), never a test's or a caller's
        self._remember = settings is None
        self.settings = settings or config.load()
        # a test's vault (main) is said in the title; else the one chosen in Settings, or
        # (None) NMS Save Vault's
        self._test_vault = vault_root
        self.folders, self.history = folders, history
        self.vault_root = vault_root if vault_root is not None else self.settings.vault_dir()
        self.cache_dir = cache_dir if cache_dir is not None else config.cache_dir()
        self.title(with_vault(title_text(self.settings.game_data_dir()), self._test_vault,
                              self._test_saves()))
        # Savecraft's own icon (a helmet on an anvil), not Tk's feather: every
        # size, for the title bar, the taskbar and Alt+Tab; kept, or Tk drops the images
        self.window_icons: list[tk.PhotoImage] = []
        for n in (256, 128, 64, 48, 32, 16):
            try:
                self.window_icons.append(tk.PhotoImage(
                    master=self, file=str(Path(__file__).with_name("icons") / f"app_{n}.png")))
            except tk.TclError as exc:
                log.warning("an icon size could not be read: %s", exc)
        if self.window_icons:
            self.iconphoto(True, *self.window_icons)
        w = min(px(self, 1500), int(self.winfo_screenwidth() * 0.9))
        h = min(px(self, 900), int(self.winfo_screenheight() * 0.85))
        self.geometry(fits(self.settings.window, self) or f"{w}x{h}")
        self.minsize(min(px(self, 1000), w), min(px(self, 640), h))
        if self.settings.zoomed == "1":
            try:
                self.state("zoomed")
            except tk.TclError:             # no such state off Windows
                pass
        self.p = theme.apply(self, theme.resolve(self.settings.theme))
        self.f = theme.fonts(self)
        self._sizes = theme.sizes(self, self.f)      # every font at 100%: Ctrl and +/- scale them
        widgets.text_boxes_any_layout(self)   # their Ctrl+C, Ctrl+V... with any layout
        selectable_labels(self)         # every label's words selected and copied (2026-12-07)
        self.zoom_percent = 100
        self.snapshot: loader.Snapshot | None = None
        self.status_text = tk.StringVar()
        self.right_text = tk.StringVar()
        # one clip for the session, any page's (docs/ship-slots-design.md section 5)
        self.clipboard = clipboard.Clipboard()
        self.clip_text = tk.StringVar(value=self.clipboard.describe())
        self.clipboard.listen(lambda: self.clip_text.set(self.clipboard.describe()))
        self._clip_job: str | None = None       # the clipboard line's colour, asked for
        self.clip_light: tuple[str, str] = (clipboard.NEUTRAL, "")
        self._picked_save = None        # the save picked last, followed by the save boxes
        self.pages: dict[str, ttk.Frame] = {}
        self.current = ""
        self._results: queue.Queue = queue.Queue()
        # reads that landed while a change was written, shown when it ends, in their order
        self._kept_reads: deque = deque()
        # the background read steps aside while a page draws (Ship slots' pictures)
        self.quiet = Quiet()
        self.save_gate = SaveGate()     # reads off the window's thread step aside for a change
        self._loading = False
        self._again = False
        # a light read beside the history's background read: one at a time;
        # each whole read shown moves the generation, so an older one beside it is dropped
        self._overlaying = self._overlay_again = False
        self._generation = 0
        self._basis = None              # a read not shown, the next light read starts from it
        self.working = False            # a change is being made (actions.change, busy)
        # the start's look for a write that stopped part-way: the window answers, a change
        # waits (actions._looking)
        self.checking = False
        # only the vault's history is still read (after the saves were shown): said in the
        # status bar, not by the pointer (stays in this waiting mode)
        self._background = False
        self._wanted = False            # a read asked meanwhile
        self.stale = False              # a change was written and not read back yet
        self._when_shown: list = []     # what waits for the read that shows the changes
        self._retries, self._retry_at = 0, 0.0
        self._stamp: tuple | None = None
        self._running: object = App.UNKNOWN      # not asked yet: the first answer shows
        # the game check off the window's thread (_game_check): one ask at a time, the newest
        # answer kept
        self._game_asking = False
        self._game_asked = float("-inf")
        self._game_seq = 0
        self._game_applied = 0
        self._offered = False           # a write that stopped part-way: offered once, at start
        self._icons: dict = {}
        self.held = held.Held()         # changes made, not written until Apply All Changes
        # Ctrl+Z: the changes held when this page was shown, or when Ctrl+Z
        # last took one back here: it takes back only the last made here since
        self._held_before: list = []
        self.older_ok: set = set()      # older saves the user said may be changed (S10)
        self._untold: list[str] = []    # changes taken back while the game ran: said after
        # where the window was, for Back and Forward: (page, its view)
        self.backward: list[tuple[str, object]] = []
        self.ahead: list[tuple[str, object]] = []
        self._restoring = False
        # widgets and list tags coloured by palette key: a change of look recolours them
        self._painted: list[tuple[object, str | None, dict[str, str]]] = []
        # the start's own windows (the welcome, What's new) are to come: a page's tip waits
        # for them (pagehelp)
        self.starting = False
        self._build()
        for key, step in (("<Control-plus>", +1), ("<Control-equal>", +1), ("<Control-KP_Add>", +1),
                          ("<Control-minus>", -1), ("<Control-KP_Subtract>", -1),
                          ("<Control-Key-0>", 0), ("<Control-KP_0>", 0)):
            for seq in widgets.with_command(self, key):
                self.bind_all(seq, lambda e, s=step: self.zoom(s))
        kept = self.settings.zoom
        if kept.isascii() and kept.isdigit() and int(kept) != 100:
            self.zoom_percent = max(theme.ZOOM_MIN, min(theme.ZOOM_MAX, int(kept)))
            theme.zoom(self, self.f, self._sizes, self.zoom_percent)
            self._fit_nav()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._check_running()
        self.reload()
        self.after(POLL_MS, self._poll)
        # a newer Savecraft: only with the user's own settings,
        # never a test's or a caller's
        from . import updating
        self.update_started = self._remember and updating.AT_START
        # What's new, the first time a version starts, before the update
        # question: only with the user's own settings, as that
        self.whats_new_started = self._remember and whatsnew.AT_START
        # the first-start welcome, first of all, until it is hidden
        from . import welcome
        self.welcome_started = welcome.due(self)
        if self._remember:                  # a thinning another window left part-way
            from . import thinning
            if thinning.AT_START:
                self.after(1500, lambda: thinning.finish_at_start(self))
        if self.update_started or self.whats_new_started or self.welcome_started:
            self.starting = True
            self.after(300, self._at_start)
        if self.update_started:
            # off the window's thread: it deletes the last update's thousands of files
            self.after(30_000, lambda: threading.Thread(
                target=updates.clean_temp, name="savecraft-clean", daemon=True).start())
        if watch:
            self.after(WATCH_MS, self._watch)
            self.bind("<FocusIn>", lambda e: self._back_in_front() if e.widget is self else None)

    # --- layout -------------------------------------------------------------------------

    def _build(self) -> None:
        top = ttk.Frame(self, style="Top.TFrame", padding=(14, 8))
        top.pack(side="top", fill="x")
        # back and forward, as in a web browser; Alt+Left/Right, the mouse's
        # side buttons too
        self.back_btn = ttk.Button(top, text="◀", width=3, command=self.go_back)
        self.back_btn.pack(side="left")
        self.fwd_btn = ttk.Button(top, text="▶", width=3, command=self.go_forward)
        self.fwd_btn.pack(side="left", padx=(4, 14))
        self._arrows()
        self.bind_all("<Alt-Left>", self.go_back)
        self.bind_all("<Alt-Right>", self.go_forward)
        # the change just made taken back
        widgets.bind_letters(self, self.bind_all, {"<Control-z>": self.undo_key,
                                                   "<Control-Z>": self.undo_key},  # Caps Lock
                             add=None)
        if widgets.windowing_system(self) == "win32":   # Tk 8.6 names them 4 and 5 there
            self.bind_all("<Button-4>", self.go_back)
            self.bind_all("<Button-5>", self.go_forward)
        # the sideways wheel scrolls a list sideways a column's width at a time, not a pixel
        # (Tk's own step: "My mouse's horizontal scroller still moves up/down")
        self.bind_class("Treeview", "<Shift-MouseWheel>", sideways)
        ttk.Label(top, text="NMS Savecraft", style="Top.TLabel", font=self.f["title"]).pack(side="left")
        self.paint(ttk.Label(top, text="   everything you own, in every save (always free, GPLv3)", style="Top.TLabel"),
                   foreground="muted").pack(side="left")
        self.search = ttk.Entry(top, width=54)
        self.search.pack(side="right")
        # the How-To videos of the page shown (GGF 2026-12-31): left of the search box, on
        # every page that has some (packed in show())
        self.howto_btn = ttk.Button(top, text="How To...", command=self.open_howto)
        from .itemactions import tip as _tip
        _tip(self.howto_btn, "Videos that show what this page does", mark=False)
        # on every page, off until a change waits
        self.apply_top = ttk.Button(top, text="Apply All Changes", style="Accent.TButton",
                                    command=self._apply_all)
        self.apply_top.pack(side="right", padx=(0, 14))
        self.apply_top.state(["disabled"])
        # every key the app knows, in a window of its own (a button that
        # opens a dialog showing all keyboard shortcuts)
        from . import shortcuts
        self.keys_btn = ttk.Button(top, text="Keyboard shortcuts",
                                   command=lambda: shortcuts.show(self))
        self.keys_btn.pack(side="right", padx=(0, 14))
        self.search.insert(0, SEARCH_HINT)
        self.search.bind("<FocusIn>", lambda e: self.search.select_range(0, "end"))
        self.search.bind("<Return>", self._global_search)
        # where to do something, offered as it is typed ("Search box to
        # find where to do things"); Return in the box still finds things in the saves
        from . import finder
        self.offer = finder.Offer(self, self.search, SEARCH_HINT)

        status = ttk.Frame(self, style="Top.TFrame")
        status.pack(side="bottom", fill="x")
        self.status_label = ttk.Label(status, textvariable=self.status_text, style="Status.TLabel")
        self.status_label.pack(side="left")
        # while Savecraft works: the window held, and after BOX_AFTER_S a box (indicate())
        self._shown_busy: str | None = None
        self._work_box: ttk.Frame | None = None
        self._work_box_bar: ttk.Progressbar | None = None
        self._work_box_since: float | None = None
        self._grabber: tk.Frame | None = None       # takes every click while held (_grab_on)
        self._platform_boxes: list[tuple[ttk.Checkbutton, str]] = []     # follow_platform
        widgets.not_allowed_over_greyed(self)
        self.side_jobs = 0              # work on a thread of its own the user waits on
        self.vault_jobs = 0             # of those, ones that write the vault: no change starts
        self.after(120, self._indicate_tick)
        self.right = ttk.Label(status, textvariable=self.right_text, style="Status.TLabel")
        self.right.pack(side="right")
        # what the clipboard holds (a regular ship, a full corvette, or just a
        # corvette's design), with Clear
        self.clip_clear = ttk.Button(status, text="Clear", command=self.clipboard.clear)
        self.clip_clear.pack(side="right", padx=(0, 12))
        # back to where it was copied, chosen again (need 28: "a 'Show Me'
        # button that will jump the user to the page where the clipboard was captured")
        self.clip_show = ttk.Button(status, text="Show me", command=self.show_clip_origin)
        self.clip_show.pack(side="right", padx=(0, 6))
        # greyed while there is nothing to clear
        self.clipboard.listen(self._clip_clear_state)
        self._clip_clear_state()
        self.clip_label = ttk.Label(status, textvariable=self.clip_text, style="Status.TLabel")
        self.clip_label.pack(side="right")
        # green when what is selected takes the clip, red (why on the mouse) when not
        self.clipboard.listen(self.clip_check_soon)

        self.banner = ttk.Label(self, style="Later.TLabel", anchor="w",
                                text="Read-only mode: No Man's Sky is running (or Savecraft cannot "
                                     "tell). Savecraft only shows your saves until you close the "
                                     "game.")          # "read-only mode" named
        # how Savecraft works with the game closed, a How-To video (GGF 2026-12-31)
        from .. import howto
        link = howto.message_link("read only")
        if link:
            from .pages_howto import open_link
            self.banner_watch = ttk.Button(self.banner, text="Watch how",
                                           command=lambda: open_link(link))
            self.banner_watch.place(relx=1.0, rely=0.5, anchor="e", x=-6)
        from . import updating
        updating.build_bar(self)            # a newer version is out: shown when there is one
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.body = body
        self.nav = self.paint(tk.Frame(body, width=px(self, 170)), background="nav_bg")
        self.nav.pack(side="left", fill="y")
        self.nav.pack_propagate(False)
        self.content = ttk.Frame(body, padding=(14, 10))
        self.content.pack(side="left", fill="both", expand=True)
        status.lift()                       # Tab: the page first, the status line's buttons after

        from .pages_assets import AssetsPage
        from .pages_changelog import ChangelogPage
        from .pages_companions import CompanionsPage
        from .pages_credits import CreditsPage
        from .pages_howto import HowToPage
        from .pages_inventory import InventoriesPage
        from .pages_items import ItemsPage
        from .pages_multitools import MultitoolsPage
        from .pages_optimize import OptimizePage
        from .pages_other import ChangesPage, HistoryPage, SavesPage, SettingsPage
        from .pages_outfits import OutfitsPage
        from .pages_problems import ProblemsPage
        from .pages_rewards import RewardsPage
        from .pages_shipslots import ShipSlotsPage
        from .pages_storage import StoragePage
        from .pages_terrain import TerrainPage
        self.page_defs = [("assets", "Assets", AssetsPage), ("items", "Find items", ItemsPage),
                          ("inventories", "Inventories", InventoriesPage),
                          ("storage", "Storage", StoragePage),
                          ("outfits", "Outfits", OutfitsPage),
                          ("shipslots", "Ship slots", ShipSlotsPage),
                          # for the official release
                          ("multitools", "Multi-tools", MultitoolsPage),
                          # "Eggs/Companions"
                          ("companions", "Eggs/Companions", CompanionsPage),
                          ("rewards", "Unlocks", RewardsPage),
                          ("terrain", "Terrain", TerrainPage),
                          ("optimize", "Optimize", OptimizePage),
                          ("saves", "Saves", SavesPage), ("history", "History", HistoryPage),
                          ("problems", "Problems", ProblemsPage),
                          ("changes", "Changes", ChangesPage),
                          ("settings", "Settings", SettingsPage),
                          ("howto", "How To", HowToPage),
                          ("credits", "Credits", CreditsPage),
                          ("changelog", "Changelog", ChangelogPage)]
        self.nav_buttons: dict[str, tk.Label] = {}
        self.paint(tk.Frame(self.nav, height=10), background="nav_bg").pack()
        # Settings, Credits and Changelog at the bottom, right above the status line;
        # packed first, so a short window cuts the others
        bottom = self.paint(tk.Frame(self.nav), background="nav_bg")
        bottom.pack(side="bottom", fill="x", pady=(0, 6))
        for key, label, _cls in self.page_defs:
            where = bottom if key in self.NAV_BOTTOM else self.nav
            # the keyboard reaches it too: Tab, Up and Down between the pages, Enter or Space
            # shows one, a ring round the one it is on (mouse only)
            b = self.paint(tk.Label(where, text="   " + label, anchor="w", font=self.f["nav"],
                                    padx=5, pady=6, cursor="hand2", takefocus=1,
                                    highlightthickness=1),
                           background="nav_bg", foreground="fg", highlightbackground="nav_bg",
                           highlightcolor="fg")
            b.pack(fill="x")
            b.bind("<Button-1>", lambda e, k=key: None if self.writing_now() else self.show(k))
            for seq in ("<Return>", "<KP_Enter>", "<space>"):
                b.bind(seq, lambda e, k=key: (None if self.writing_now() else self.show(k),
                                              "break")[1])
            b.bind("<Up>", lambda e, k=key: self._nav_step(k, -1))
            b.bind("<Down>", lambda e, k=key: self._nav_step(k, +1))
            self.nav_buttons[key] = b
        self._fit_nav()
        # made at once, not when first shown: it checks every save after each read, and the
        # page list counts the problems found (Problems (5))
        self.page("problems")
        pages = {k for k, _l, _c in self.page_defs}
        self.show(self.settings.page if self.settings.page in pages else "assets")

    UNKNOWN = object()                  # whether the game runs, before it was first asked
    #: The pages listed at the bottom of the side bar.
    NAV_BOTTOM = ("settings", "howto", "credits", "changelog")

    def _fit_nav(self) -> None:
        """The side bar as wide as its longest page name, at the text size now ("The
        word Eggs is clipped ... make the column wide
        enough"); never narrower than it was made."""
        font = self.f["nav"]
        widest = max(font.measure(b.cget("text")) + 2 * (int(str(b.cget("padx")))
                     + int(str(b.cget("borderwidth"))) + int(str(b.cget("highlightthickness"))))
                     for b in self.nav_buttons.values())
        self.nav.configure(width=max(px(self, 170), widest + px(self, 6)))

    def page(self, key: str) -> ttk.Frame:
        """The page ``key``, made (not shown) when it was not yet."""
        if key not in self.pages:
            cls = next(c for k, _l, c in self.page_defs if k == key)
            self.pages[key] = cls(self.content, self)
            # its "?" in the title row: how to use it
            from . import pagehelp
            pagehelp.attach(self, key, self.pages[key])
            if self.snapshot is not None:
                self._deliver(self.pages[key], self.snapshot)
        return self.pages[key]

    @waits
    def show(self, key: str, record: bool = True) -> ttk.Frame:
        """Show the page ``key``; going to another page is a step Back returns from."""
        if record and key != self.current:
            self.step()
        if key != self.current:         # Ctrl+Z takes back only what is made on this page
            self._held_before = list(self.held.changes)
        self.page(key)
        for k, page in self.pages.items():
            if k != key:
                page.pack_forget()
        page = self.pages[key]
        page.pack(fill="both", expand=True)
        self.current = key
        self._mark_nav()
        self._howto_button(key)
        if hasattr(page, "on_show"):
            page.on_show()
        self.clip_check_soon()
        # how to use it, the first time
        from . import pagehelp
        pagehelp.after_show(self, key)
        return page

    def page_label(self, key: str) -> str:
        """Page ``key``'s name in the page list."""
        return next((label for k, label, _c in self.page_defs if k == key), key)

    def _howto_button(self, key: str) -> None:
        """How To... shown on a page some How-To video is about, never on How To itself."""
        from .. import howto
        btn = getattr(self, "howto_btn", None)
        if btn is None:
            return
        wanted = key != "howto" and bool(howto.videos().on_page(self.page_label(key)))
        try:
            if wanted and not btn.winfo_manager():
                btn.pack(side="right", padx=(0, 14), before=self.apply_top)
            elif not wanted and btn.winfo_manager():
                btn.pack_forget()
        except tk.TclError:
            pass

    def open_howto(self, video: str = "", words: str = "") -> object:
        """The How To page: with Page set to the page shown (its How To...), or with question
        ``video`` selected and ``words`` in its Search box (the search box at the top)."""
        if self.writing_now():
            return None
        source = self.current
        page = self.show("howto")
        if video:
            page.reveal(video, words)
        else:
            page.for_page(self.page_label(source))
        return page

    @property
    def help_btn(self):
        """The "?" of the page shown (pagehelp); None on a page without one."""
        return getattr(self.pages.get(self.current), "help_btn", None)

    def undo_key(self, event=None) -> str | None:
        """Ctrl+Z: on the Changes page, its Undo, again and again (the newest
        change waiting; with none waiting, the past change selected); elsewhere the last change
        made on this page, once, if it is the newest waiting; else where to undo it. A text box
        and another window keep their own."""
        if event is not None:
            widget = getattr(event, "widget", None)
            # Tk's own widgets come as names (a list's popdown); Ctrl+Shift+Z is
            # no undo
            if not hasattr(widget, "winfo_toplevel") or widget.winfo_toplevel() is not self \
                    or getattr(event, "state", 0) & 0x1:
                return None
        box = self.focus_get()
        if isinstance(box, (tk.Entry, tk.Text, tk.Spinbox)) and \
                str(box.cget("state")) not in ("readonly", "disabled"):
            return None                 # ttk's boxes are tk.Entry too; one typed in keeps it
        from . import actions
        if actions._working(self):      # keys still come while a change is written
            return "break"
        if self.current == "changes":
            if self.held.changes:
                actions.undo_held(self)
            else:
                page = self.pages.get("changes")
                if page is not None:
                    page._undo()
            return "break"
        newest = self.held.changes[-1] if self.held.changes else None
        made_here = newest is not None and not any(newest is c for c in self._held_before)
        if made_here:
            # once: the older ones are no longer "the last change"; one made after is;
            # refused while a change is written, nothing is used up
            if actions.undo_held(self) is not None:
                self._held_before = list(self.held.changes)
        else:
            messagebox.showinfo("Undo", UNDO_ELSEWHERE, parent=self)
        return "break"

    def _mark_nav(self) -> None:
        for k, b in self.nav_buttons.items():
            back = self.p["nav_sel"] if k == self.current else self.p["nav_bg"]
            b.configure(background=back, highlightbackground=back)  # no ring without the keys
        self._mark_pending()

    def mark_pending(self, key: str, what: str) -> None:
        """Page ``key`` has choices ticked that are no change yet (``what`` says them; "" for
        none): its name in the page list bold and coloured, and closing asks first (GGF
        2026-12-26: "make sure people don't forget to press it")."""
        pending = self.__dict__.setdefault("pending_pages", {})
        if what:
            pending[key] = what
        else:
            pending.pop(key, None)
        self._mark_pending()

    def _mark_pending(self) -> None:
        pending = getattr(self, "pending_pages", {})
        for k, b in getattr(self, "nav_buttons", {}).items():
            on = k in pending
            try:
                b.configure(font=self.f["nav_pending" if on else "nav"],
                            foreground=self.p["warn" if on else "fg"])
            except (KeyError, tk.TclError):
                pass

    def _nav_step(self, key: str, step: int) -> str:
        """Up or Down in the page list: the keyboard to the page above or below (not shown
        until Enter or Space)."""
        keys = list(self.nav_buttons)
        at = keys.index(key) + step
        if 0 <= at < len(keys):
            self.nav_buttons[keys[at]].focus_set()
        return "break"

    # --- the look, light or dark, changed at once ----------------------------

    def paint(self, widget, **keys: str):
        """Colour ``widget`` from the palette (option=palette key), now and whenever the look
        changes; ``widget`` back."""
        widget.configure(**{option: self.p[key] for option, key in keys.items()})
        self._painted.append((widget, None, keys))
        return widget

    def paint_tag(self, tree, tag: str, **keys: str) -> None:
        """Colour a list's rows of ``tag`` from the palette, now and whenever the look changes."""
        tree.tag_configure(tag, **{option: self.p[key] for option, key in keys.items()})
        self._painted.append((tree, tag, keys))

    @waits
    def retheme(self) -> None:
        """Recolour the open window in the look the settings choose ("Try to make switching
        light/dark themes affect immediately please")."""
        from . import widgets
        self.p = theme.apply(self, theme.resolve(self.settings.theme))
        kept = []
        for widget, tag, keys in self._painted:
            colours = {option: self.p[key] for option, key in keys.items()}
            try:
                if tag is None:
                    widget.configure(**colours)
                else:
                    widget.tag_configure(tag, **colours)
            except tk.TclError:                     # gone with its page
                continue
            kept.append((widget, tag, keys))
        self._painted = kept
        self._mark_nav()
        style = ttk.Style(self)
        todo = list(self.winfo_children())
        while todo:                                 # what every list and drop-down made itself
            w = todo.pop()
            todo.extend(w.winfo_children())
            kind = w.winfo_class()
            if kind == "Treeview":
                hover = style.lookup(str(w.cget("style")) or "Treeview", "hoverbackground")
                if hover:
                    w.tag_configure(widgets.HOVER, background=hover)
            elif kind == "Listbox":
                w.configure(background=self.p["field"], foreground=self.p["fg"],
                            selectbackground=self.p["sel_bg"], selectforeground=self.p["sel_fg"],
                            highlightbackground=self.p["border"])
            elif kind == "Toplevel":                # a dialog open now
                w.configure(background=self.p["bg"])
        for page in self.pages.values():
            if hasattr(page, "on_theme"):
                page.on_theme()

    # --- back and forward (like the back/fwd buttons on a web-browser) ---

    HISTORY = 100                       # steps kept each way

    def where_now(self) -> tuple[str, object]:
        """The page shown and what it shows (its ``view()``: kind, row, inventory, search)."""
        page = self.pages.get(self.current)
        return self.current, page.view() if hasattr(page, "view") else None

    def _test_saves(self) -> Path | None:
        """The folder of the copies of the saves read with a test vault (main), for the
        title; None otherwise."""
        if self._test_vault is None or not self.folders:
            return None
        return self.folders[0].parent

    def step(self, here: tuple | None = None) -> None:
        """Remember where the window is before it goes somewhere else: Back returns there,
        and what was ahead is gone, as in a browser. ``here``: where it was, when the page
        changed already (History's versions picked)."""
        if self._restoring or not self.current:
            return
        here = self.where_now() if here is None else here
        if not self.backward or self.backward[-1] != here:
            self.backward.append(here)
            del self.backward[:-self.HISTORY]
        self.ahead.clear()
        self._arrows()

    def go_back(self, e=None) -> str | None:
        if self._elsewhere(e):
            return None
        if not self.writing_now():
            self._travel(self.backward, self.ahead)
        return "break"

    def go_forward(self, e=None) -> str | None:
        if self._elsewhere(e):
            return None
        if not self.writing_now():
            self._travel(self.ahead, self.backward)
        return "break"

    def writing_now(self) -> bool:
        """Whether a change is being written (or its questions asked) now: another page waits
        for it, said in the status bar (a page shown by its key or by Back
        meanwhile read a live save beside the write; busy() promises no read starts then)."""
        if not getattr(self, "working", False):
            return False
        from . import actions
        return actions._working(self)

    def _elsewhere(self, event) -> bool:
        """A key or mouse button of another window (a question, a dialog): the page behind it
        stays (a mouse's back button changed the page behind a question)."""
        if event is None:
            return False
        widget = getattr(event, "widget", None)
        try:
            return not hasattr(widget, "winfo_toplevel") or widget.winfo_toplevel() is not self
        except (tk.TclError, KeyError):
            return True

    def _travel(self, source: list, other: list) -> None:
        here = self.where_now()
        while source and source[-1] == here:        # a step to where it is already
            source.pop()
        if not source:
            self._arrows()
            return
        there = source.pop()
        other.append(here)
        self._restoring = True
        try:
            key, view = there
            page = self.show(key, record=False)
            if view is not None and hasattr(page, "restore"):
                page.restore(view)
        finally:
            self._restoring = False
        self._arrows()

    def _arrows(self) -> None:
        if hasattr(self, "back_btn"):
            self.back_btn.state(["!disabled"] if self.backward else ["disabled"])
            self.fwd_btn.state(["!disabled"] if self.ahead else ["disabled"])

    def _busy_window(self) -> str:
        """The path of the window Tk's busy hold lays over this one."""
        return "._Busy" if self._w == "." else f"{self._w}_Busy"

    def _keys_aside(self) -> None:
        """While a change is written the busy hold stops the mouse over the window, but not the
        keyboard, and the busy window still carries the window's own bindings and bind_all's
        (its bindtags end with "." and "all"): a key, the mouse wheel or a mouse's back button
        ran a handler in the middle of the change, and a box it opened there kept the change
        from ending until it was closed. So the busy window carries no binding, and the
        keyboard goes to a small frame of no binding in the window (the same on every system:
        Tk on a Mac never maps its busy window, so the keyboard could not go there, a tester's
        K1), back to where it was when the change ends."""
        busy = self._busy_window()
        self._focus_before = ""
        try:
            self.tk.call("bindtags", busy, (busy, "Busy"))
            # the window with the keyboard, or the one that gets it back when the main window
            # has none now (Tk remembers it: the user may be in another program)
            now = str(self.tk.call("focus")) or str(self.tk.call("focus", "-lastfor", self._w))
            if now and str(self.tk.call("winfo", "toplevel", now)) == self._w:
                self._focus_before = now        # only the main window's own: a question keeps it
                sink = self._key_sink()
                sink.place(x=0, y=0, width=1, height=1)
                sink.update_idletasks()         # mapped, or the keyboard does not go to it
                self.tk.call("focus", sink._w)
        except tk.TclError:
            pass

    def _key_sink(self) -> tk.Frame:
        """The frame the keyboard goes to while a change is written: no class, window or "all"
        binding, so no key runs anything."""
        sink = getattr(self, "_keysink", None)
        if sink is None or not int(self.tk.call("winfo", "exists", sink._w)):
            sink = tk.Frame(self, width=1, height=1, takefocus=0, highlightthickness=0,
                            borderwidth=0)
            self.tk.call("bindtags", sink._w, (sink._w,))
            self._keysink = sink
        return sink

    def _keys_back(self) -> None:
        before, self._focus_before = getattr(self, "_focus_before", ""), ""
        sink = getattr(self, "_keysink", None)
        held = {self._busy_window(), sink._w if sink is not None else ""} - {""}
        try:
            now = str(self.tk.call("focus"))
            ours = not now or str(self.tk.call("winfo", "toplevel", now)) == self._w
            if before and ours and held & {now, str(self.tk.call("focus", "-lastfor", self._w))} \
                    and int(self.tk.call("winfo", "exists", before)):
                self.tk.call("focus", before)   # never taken from another window of Savecraft
            if sink is not None and sink.winfo_manager():
                sink.place_forget()
        except tk.TclError:
            pass

    def indicate(self) -> None:
        """Show that Savecraft is working (We need to start adding an hourglass
        or some symbol that things are working in various situations. Applying all changes takes
        a good few seconds, and there's no indication that anything is happening). While a
        change is planned and written, or the saves are read, the window is held: the hourglass
        (the arrow with it while reading, on Windows), and no click or key reaches it (it keeps
        painting); after :data:`BOX_AFTER_S` a box in its middle says what goes on, with a moving
        bar. A page's own work away from the window (Ship slots' pictures, History's What
        changed, the Problems check) leaves it answering, so the user can go elsewhere
        meanwhile: only the pointer shows it. Called as each starts and ends, and every
        moment besides (_indicate_tick): the grab is put right then whatever happened between,
        so it never outlives the work."""
        if not hasattr(self, "status_label"):   # the window is still being made
            return
        if getattr(self, "working", False):
            state = "write"
        elif ((getattr(self, "_loading", False) and not getattr(self, "_background", False))
              or getattr(self, "checking", False) or getattr(self, "side_jobs", 0) > 0):
            state = "read"
        elif self._pages_reading():
            state = "page"                      # the window still answers
        else:
            state = None
        hold = state in ("write", "read")
        try:
            self._grab_follow(hold)
            self._work_box_follow(hold)
        except tk.TclError:                     # the window is going
            return
        if state == self._shown_busy:
            return
        self._shown_busy = state
        try:
            self.configure(cursor=_READ_CURSOR if state == "page" else "")
        except tk.TclError:
            pass
        if not hold:
            state = None                        # nothing held for a page's own work
        cursor = "watch" if state == "write" else _READ_CURSOR
        try:
            held = bool(int(self.tk.call("tk", "busy", "status", self._w)))
            if state and not held:
                self.tk.call("tk", "busy", "hold", self._w, "-cursor", cursor)
                self._holds_busy = True
                self._keys_aside()
            elif state and held and getattr(self, "_holds_busy", False):
                self.tk.call("tk", "busy", "configure", self._w, "-cursor", cursor)
            elif not state and held and getattr(self, "_holds_busy", False):
                self._keys_back()               # while the busy window has it still
                self.tk.call("tk", "busy", "forget", self._w)     # its own, never a waiting one
                self._holds_busy = False
        except tk.TclError:                     # the window is going
            pass

    def _grab_follow(self, on: bool) -> None:
        """The grab as the work wants it: on while held, off otherwise. Looked at every turn of
        :meth:`indicate`, so a grab a dialog took and gave back is taken again, and one left by
        any path (an error, a window gone, a nested wait) is let go within a tick."""
        if on and not self._other_window_open():
            self._grab_on()
        else:
            self._grab_off()

    def _other_window_open(self) -> bool:
        """Whether another window of Savecraft shows (a question, a dialog): the grab would keep
        its clicks from it, so it is not taken, or is let go, while one does."""
        for w in self.winfo_children():
            if isinstance(w, tk.Toplevel):
                try:
                    if w.winfo_viewable() and not w.overrideredirect():   # not a tooltip
                        return True
                except tk.TclError:
                    pass
        return False

    def _grab_on(self) -> None:
        """Every click of the window to one small frame of no binding while it is held: Tk's
        busy window alone let a Mac tester (Tk 8.6) still pick other slots behind it. Mouse
        only: the keyboard focus never moves here (the keys are held by _keys_aside). Not
        when another grab holds already (a dialog's), nor in a window that does not show (Tk,
        grabbing in a hidden window, drops its clicks after the release)."""
        g = self._grabber
        current = widgets.grab_holder(self)     # text: a drop-down's open list is Tk's own
        if g is not None and current == str(g):
            return
        if current or not self.winfo_viewable():
            return
        if g is None:
            g = tk.Frame(self, width=1, height=1, takefocus=0, highlightthickness=0,
                         borderwidth=0)
            self.tk.call("bindtags", g._w, (g._w,))     # no class, window or "all" binding
            self._grabber = g
        g.place(x=0, y=0, width=1, height=1)
        try:
            g.update_idletasks()                # viewable, or the grab fails
            g.grab_set()
        except tk.TclError:                     # another grab came first
            g.place_forget()

    def _grab_path(self) -> str:
        """The path of the window holding Tk's grab, "" when none (widgets.grab_holder)."""
        return widgets.grab_holder(self)

    def _grab_off(self) -> None:
        g = self._grabber
        if g is None:
            return
        try:
            if widgets.grab_holder(self) == str(g):
                g.grab_release()
            if g.winfo_manager():
                g.place_forget()
        except tk.TclError:
            pass

    def _work_box_follow(self, on: bool) -> None:
        """The box over the window while Savecraft works: what it does, and a moving bar.
        Shown once the work has gone on :data:`BOX_AFTER_S`; above Tk's busy window."""
        shown = self.work_box_shown()
        if not on:
            self._work_box_since = None
            if shown:
                self._work_box_bar.stop()
                self._work_box.place_forget()
            return
        now = time.monotonic()
        if self._work_box_since is None:
            self._work_box_since = now
        if shown:
            self.tk.call("raise", self._work_box._w)     # over a busy window made since
            return
        if now - self._work_box_since < BOX_AFTER_S:
            return
        if self._work_box is None:
            box = ttk.Frame(self, style="Card.TFrame", padding=px(self, 18), cursor="watch",
                            relief="solid", borderwidth=1)
            ttk.Label(box, textvariable=self.status_text, style="Card.TLabel",
                      font=self.f["h2"], wraplength=px(self, 380)).pack(anchor="w")
            self._work_box_bar = ttk.Progressbar(box, mode="indeterminate", length=px(self, 380))
            self._work_box_bar.pack(fill="x", pady=(px(self, 12), 0))
            self._work_box = box
        self._work_box.place(relx=0.5, rely=0.5, anchor="center")
        self.tk.call("raise", self._work_box._w)     # over the busy window
        self._work_box_bar.start(15)

    def follow_platform(self, box: ttk.Checkbutton, platform: str) -> None:
        """A page's Steam, Xbox or GOG tick (``platform`` as present.platform_key gives it):
        greyed while no save of that platform is on this machine, with why; looked at again
        with every read of the saves (:meth:`platforms_changed`)."""
        self._platform_boxes.append((box, platform))
        self._platform_state(box, platform, self._platforms_here())

    def _platforms_here(self) -> set[str] | None:
        """The platforms of the saves read (None before the first read: nothing greyed)."""
        snap = getattr(self, "snapshot", None)
        if snap is None:
            return None
        return {present.platform_key(s.place) for s in snap.saves}

    def _platform_state(self, box, platform: str, here: set[str] | None) -> None:
        from . import itemactions
        none = here is not None and platform not in here
        try:
            box.state(["disabled"] if none else ["!disabled"])
            itemactions.tip(box, NO_PLATFORM.format(present.PLATFORM_NAMES[platform])
                            if none else "")
        except tk.TclError:                     # the page is going
            pass

    def platforms_changed(self) -> None:
        here = self._platforms_here()
        for box, platform in self._platform_boxes:
            self._platform_state(box, platform, here)

    def work_box_shown(self) -> bool:
        """Whether the box over the window shows now."""
        return self._work_box is not None and bool(self._work_box.winfo_manager())

    def _pages_reading(self) -> bool:
        """Whether a page reads something away from the window now (its ``reading()``: the
        History page's What changed)."""
        for page in getattr(self, "pages", {}).values():
            reading = getattr(page, "reading", None)
            if reading is not None and reading():
                return True
        return False

    def _indicate_tick(self) -> None:
        """:meth:`indicate` every moment: due again whatever one turn of it raised, or the grab
        would no longer be put right for the rest of the session. A failure is reported once:
        the same one again, every 120 ms, would fill errors.log; once a turn goes well, a
        failure is new again."""
        try:
            self.indicate()
            self._tick_failed = ""
        except Exception as exc:        # noqa: BLE001 - every failure, as Tk's own report
            said = f"{type(exc).__name__}: {exc}"
            if said != getattr(self, "_tick_failed", ""):
                self._tick_failed = said
                self.report_callback_exception(type(exc), exc, exc.__traceback__)
        try:
            self.after(120, self._indicate_tick)
        except tk.TclError:
            pass

    def set_status(self, text: str = "") -> None:
        if text:
            self.status_text.set(widgets.key_words(self, text))
            return
        snap = self.snapshot
        if snap is None:
            self.status_text.set("reading your saves...")
            return
        saves = len(snap.saves)
        platforms = sorted({present.platform_name(r.place) for r in snap.saves})
        vault = {"read": "vault history read", "off": "vault history off",
                 "none": "no vault yet"}.get(
            snap.index.vault, f"vault: {snap.index.vault}")
        if self._loading and snap.index.vault == "off" and self.history:
            vault = "reading the vault's history"
        bad = f"  -  {len(snap.live.unreadable)} could not be read" if snap.live.unreadable else ""
        self.status_text.set(f"{saves} saves on {' and '.join(platforms) or 'no platform'}{bad}  -  "
                             f"{vault}  -  {snap.data_note}")

    # --- reading ------------------------------------------------------------------------

    def reload(self, light: bool = False) -> None:
        """Read everything again on a worker thread; a second ask while reading reads once
        more when this read ends; one asked while a change is being made runs after it.
        ``light``: only changes held moved since the last read: the vault's history and the
        past changes are kept from it (seconds after every drag). Nor while the start's look
        for a write that stopped part-way runs: a read holding a save open would make its
        replace of that save fail (Windows)."""
        if self.working or self.checking:
            self._wanted = "light" if light and self._wanted in (False, "light") else "full"
            return
        if self._loading:
            if light and self._background and self.snapshot is not None:
                self._overlay()         # a change held shows now, not after the history
            else:
                self._again = True
            return
        if self.held:                   # the game saved a save with changes held
            with wait_cursor(self):     # each save with changes held looked at again
                changed = self.held.changed_on_disk()
            if changed:
                self.drop_saved_since(changed)
        self._loading, self._background = True, False
        self.indicate()                     # the arrow with the hourglass at once
        stamp, earlier_stamp = self._safe_stamp(), self._stamp
        if light and self.snapshot is not None and stamp is not None and earlier_stamp:
            # the vault's history is kept from the last read, not read: its stamp is that
            # read's, so a vault change just before is still read at the next check
            stamp = (stamp[0], earlier_stamp[1])
        self._stamp = stamp
        # The worker holds no reference to the window: were it the last to let go of it, Tk
        # objects would be freed off the main thread, which breaks Tcl for the whole process.
        settings, cache, folders = self.settings, self.cache_dir, self.folders
        vault_root, history, results = self.vault_root, self.history, self._results
        shown = self.held.overlay()     # the saves with changes held, as they are held
        held_stamp = self.held.stamp()  # ... and which state of each that is
        quiet = self.quiet

        first = self.snapshot is None
        # the last read, or one not shown because a change was held while it ran
        basis, self._basis = (self._basis or self.snapshot), None
        earlier = basis if light and not first else None
        # a full read starts from the last one's history: only new vault versions are read
        # (after Apply, every version was read again)
        since = None if first else basis.index
        self._partial_shown = shown_first = threading.Event()

        def work() -> None:
            say = lambda text: results.put(("progress", text))  # noqa: E731

            def in_background(text: str) -> None:
                # a full read (every save, the vault's history: a minute on a first start after
                # an update) steps aside between its steps while a page draws
                # (4 or 5 seconds per ship); a light read is what the user waits for, never
                quiet.wait()
                say(text)

            try:
                if history and first:
                    # the saves first, in seconds; the vault's history (a minute the first
                    # time) follows, while the window is already in use
                    results.put(("partial", replace(loader.load(
                        settings, cache, folders=folders, vault_root=vault_root, history=False,
                        progress=say, held=shown), held_stamp=held_stamp)))
                    # ... once the saves are shown: read meanwhile, the two shared one Python
                    # and the Inventories page's read of the save took three times as long
                    # (Find out why reading the save takes 3 seconds)
                    shown_first.wait(PARTIAL_WAIT_S)
                began = time.perf_counter()
                snap = replace(loader.load(
                    settings, cache, folders=folders, vault_root=vault_root, history=history,
                    held=shown, earlier=earlier, since=since,
                    progress=say if earlier is not None else in_background),
                    held_stamp=held_stamp)
                timing.log.info("saves read (%s) in %.2fs", "light" if earlier else "full",
                                time.perf_counter() - began)
                results.put(("done", snap))
            except Exception as exc:  # noqa: BLE001 - shown, never a dead window
                log.exception("reading the saves failed")
                results.put(("failed", exc))

        threading.Thread(target=work, name="savecraft-read", daemon=True).start()
        if self.snapshot is None:
            self.set_status()

    def _overlay(self) -> None:
        """While the vault's history is read in the background (a first start: minutes after
        an update, when every version is read anew), a change held shows at once: the saves
        are read again lightly beside it, with the history as the last read had it (the red dot didn't
        appear until after all 514 versions were read, some
        30+ seconds later)."""
        if self._overlaying:
            self._overlay_again = True
            return
        self._overlaying = True
        settings, cache, folders = self.settings, self.cache_dir, self.folders
        vault_root, results, earlier = self.vault_root, self._results, self.snapshot
        shown, held_stamp, generation = self.held.overlay(), self.held.stamp(), self._generation

        def work() -> None:
            snap = None
            try:
                snap = replace(loader.load(
                    settings, cache, folders=folders, vault_root=vault_root, history=False,
                    held=shown, earlier=earlier), held_stamp=held_stamp)
            except Exception:  # noqa: BLE001 - the whole read still comes
                log.exception("reading the saves beside the history failed")
            results.put(("overlay", (generation, snap)))
        threading.Thread(target=work, name="savecraft-overlay", daemon=True).start()

    def _poll(self) -> None:
        try:
            self.show_kept_reads()
            while True:
                what, value = self._results.get_nowait()
                if (self.working or self.checking) and what != "progress":
                    # not shown while a change is written: a page filling would read a save
                    # and wait inside the write's own wait (busy); shown when it ends
                    self._kept_reads.append((what, value))
                    continue
                self._take(what, value)
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001 - the window must keep taking reads
            log.exception("a read could not be shown")
        finally:
            if self.winfo_exists():
                self.after(POLL_MS, self._poll)

    def show_kept_reads(self) -> None:
        """The reads that landed while a change was written, in their order, once it ended:
        before a read asked meanwhile starts (as when they were taken mid-write)."""
        while self._kept_reads and not (self.working or self.checking):
            try:
                self._take(*self._kept_reads.popleft())
            except Exception:  # noqa: BLE001 - the window must keep taking reads
                log.exception("a read could not be shown")

    def _take(self, what: str, value) -> None:
        """One result of a read's worker."""
        if what == "progress":
            self.status_text.set(value[:1].upper() + value[1:] + "...")
        elif what == "overlay":
            self._overlaying = False
            generation, snap = value
            if snap is not None and generation == self._generation and self._loading:
                self._show_read("overlay", snap)
            if self._overlay_again:
                self._overlay_again = False
                self.reload(light=True)
        elif what == "done" and self.snapshot is not None \
                and value.held_stamp != self.held.stamp():
            # a change was held while this read ran: it is not shown as it is, but
            # read again lightly from it, keeping its history
            self._loading = self._background = False
            self._generation += 1           # a light read beside it is older
            self._basis = value
            self.reload(light=True)
        elif what in ("done", "partial"):
            try:
                self._show_read(what, value)
            finally:
                if what == "partial":       # the history's read may begin now
                    self._partial_shown.set()
        elif what == "failed":
            self._loading = False
            self.indicate()
            self.set_status("Savecraft hit an error while reading your saves; "
                            "nothing was changed. The details are in errors.log "
                            "(Settings > Bug reports).")
        if not self._loading and self._again:
            self._again = False
            self.reload()

    def _show_read(self, what: str, value) -> None:
        """Hand a read ("done", or "partial": the saves without the vault's history; or
        "overlay": the saves read again beside the history's read) to every page."""
        if what != "overlay":                 # an overlay leaves the history's read going
            self._loading = what == "partial"     # a partial read goes on
            self._background = what == "partial"  # its rest, the history, in the background
        if what == "done":
            self._generation += 1
        self.indicate()
        # every page fills from the new read: seconds on a slow PC. The busy pointer comes
        # first: putting it up runs the jobs queued meanwhile (a card's fill, a zoom), and they
        # ran against the new read while each page still had the one before
        with wait_cursor(self):
            earlier, self.snapshot = self.snapshot, value
            data = getattr(value, "data", None)
            if data is not getattr(earlier, "data", None) or share.FIELD_NAMES is None:
                # a refusal names a field as the Raw view does
                from ..rawview import names_of as _names_of
                share.FIELD_NAMES = _names_of(data).of if data is not None else None
            self.title(with_vault(title_text(self.settings.game_data_dir()),  # the data may be new
                                  self._test_vault, self._test_saves()))
            self.stale = self._again             # another read is due still
            if what == "done":
                self._retries, self._retry_at = 0, 0.0
            failed = [key for key, page in self.pages.items()
                      if not self._deliver(page, value)]
            self.platforms_changed()            # a platform's saves come or go
        self.set_status()
        self.clip_check_soon()                  # what a paste goes into may have changed
        if not self._offered:
            self.after_idle(self._offer_stopped)
        self._note_other_load(earlier, value)
        if what == "done" and self.settings.storage and self.settings.storage_offered != "1":
            self.after_idle(self._offer_storage_move)
        if what == "done" and not getattr(self, "_left_loaded", False):
            # what a write's storage part had not finished when the window last closed
            self._left_loaded = True
            from . import actions
            self.after_idle(lambda: actions.finish_left_at_start(self))
        if failed:
            self.set_status(f"The {', '.join(failed)} page could not show the new "
                            f"read; the rest is up to date.")
        if what == "done" and not self.stale and self._when_shown:
            waiting, self._when_shown = self._when_shown, []
            for fn in waiting:
                try:
                    fn(value)
                except Exception:  # noqa: BLE001 - a cue is extra: the window goes on
                    log.exception("a cue after a read failed")

    def when_shown(self, fn) -> None:
        """Call ``fn(snapshot)`` once, after the read that shows every change held so far
        (an import shown where it went)."""
        self._when_shown.append(fn)

    def _close_again(self) -> None:
        """The one wait of a close asked during a write or a side job, over: try again."""
        self._close_due = False
        self._close()

    def _close(self) -> None:
        """Close the window, but not while a change is being written or work the user waits on
        runs on its own thread (thinning the vault, an update's download); with changes held,
        ask first: apply them, close without them, or keep working (Cancel, or ESC). Clicked
        again meanwhile: still one wait."""
        if self.working or self.checking or getattr(self, "side_jobs", 0) > 0:
            self.set_status("A change is being written; Savecraft closes when it is done."
                            if self.working or self.checking else
                            "Work is under way; Savecraft closes when it is done.")
            if not getattr(self, "_close_due", False):
                self._close_due = True
                self.after(500, self._close_again)
            return
        pending = getattr(self, "pending_pages", {})
        if pending:
            lines = "\n".join(f"\N{BULLET} {what}" for what in pending.values())
            if not messagebox.askyesno(
                    "Close Savecraft",
                    f"Some choices are ticked but were never made into changes:\n\n{lines}"
                    f"\n\nClose anyway? Those ticks are lost.", parent=self,
                    yes="Close anyway", no="Keep working"):
                return
        if self.held:
            n = len(self.held)
            answer = messagebox.askyesnocancel(
                "Close Savecraft",
                f"{n} change{'s are' if n != 1 else ' is'} not applied yet: no save has it.\n\n"
                f"Apply {'them' if n != 1 else 'it'} now, then close?", parent=self,
                yes="Apply and close", no=f"Close without {'them' if n != 1 else 'it'}",
                cancel="Keep working")
            if answer is None:
                return
            if answer:
                from . import actions
                result = actions.apply_all(self)
                if result is None or result.status != "done" or self.held:
                    return              # not all applied (an unlock still waits): said,
                    #                     and the window stays
        from . import actions
        actions.storage_on_close(self)  # a write's storage part not finished yet: kept, said
        self._keep_place()
        self.destroy()

    def zoom(self, step: int) -> str:
        """Every text one step larger (+1), smaller (-1) or as Windows sets it (0), the table
        rows with it; kept for the next start. Says the size in the status
        bar."""
        from . import actions
        if actions._working(self):      # asked before the busy pointer runs what is queued
            return "break"
        with wait_cursor(self):
            return self._zoom(step)

    def _zoom(self, step: int) -> str:
        percent = 100 if step == 0 else self.zoom_percent + step * theme.ZOOM_STEP
        self.zoom_percent = max(theme.ZOOM_MIN, min(theme.ZOOM_MAX, percent))
        from .widgets import refit_texts
        refit_texts()                   # a cut cell's "…" at the new size
        theme.zoom(self, self.f, self._sizes, self.zoom_percent)
        self._fit_nav()
        for page in self.pages.values():        # pages that size their columns to the text
            hook = getattr(page, "on_zoom", None)
            if hook is not None:
                self.after_idle(hook)
        self.set_status(f"Text size {self.zoom_percent}% (Ctrl and + or -; Ctrl and 0 as it was)")
        return "break"

    def clear_sort(self) -> None:
        """Put every list of the shown page back in the order it came in."""
        page = self.pages.get(self.current)
        found, cleared = [page] if page is not None else [], False
        while found:
            w = found.pop()
            found.extend(w.winfo_children())
            sorter = getattr(w, "sorter", None)
            if isinstance(w, ttk.Treeview) and sorter is not None:
                cleared = sorter.clear() or cleared
        self.set_status("Sorted as the rows came in." if cleared else
                        "Nothing is sorted on this page.")

    def _keep_place(self) -> None:
        """Keep the page and the window's size and place for the next start;
        a maximized window keeps the size it had before."""
        if not self._remember:
            return
        try:
            zoomed = self.state() == "zoomed"
        except tk.TclError:
            zoomed = False
        window = self.settings.window if zoomed else self.geometry()
        assets = self.pages.get("assets")
        view = {} if assets is None else {
            "one_row": "1" if assets.one_per_asset.get() else "",
            "hidden": ",".join(p for p, v in assets.platforms.items() if not v.get()),
            "assets_group": "" if assets.group.get() == "Nothing" else assets.group.get(),
            "exo_all": "" if assets.hide_exo.get() else "1",
            "assets_sorts": _assets_sorts(assets)}
        # the save picked last, else the one Inventories showed (2026-11-18)
        shown = getattr(self, "_picked_save", None) or \
            getattr(self.pages.get("inventories"), "shown", None)
        if shown is not None:
            view["inventory_save"] = storage.key_of(shown)
        kept = replace(self.settings, page=self.current, window=window,
                       zoomed="1" if zoomed else "",
                       zoom="" if self.zoom_percent == 100 else str(self.zoom_percent), **view)
        try:
            config.save(kept)
            self.settings = kept
        except OSError as exc:                  # the next start opens as it always did
            log.warning("the window's place could not be kept: %s", type(exc).__name__)

    def drop_saved_since(self, places) -> list:
        """Take back the held changes of saves that were saved since (the game, another app)
        and tell the user: now, or once the game is closed (no dialog over the game)."""
        dropped = self.held.drop(places)
        if dropped:
            from . import actions
            text = actions.saved_since_text(self, places, dropped)
            if self.read_only:
                self._untold.append(text)
                self.set_status("The game saved a save after you made changes to it, so "
                                "Savecraft dropped those changes: they were never written. "
                                "It says which when the game is closed.")
            else:
                messagebox.showinfo("Changes taken back", text, parent=self)
        self.on_held()
        return dropped

    def on_held(self) -> None:
        """The held changes changed: the Changes button counts them, and the pages that show
        them follow."""
        n = len(self.held)
        button = self.nav_buttons.get("changes")
        if button is not None:
            button.configure(text="   Changes" + (f" ({n})" if n else ""))
        self._apply_state()
        for page in self.pages.values():
            if hasattr(page, "on_held"):
                try:
                    page.on_held()
                except Exception:  # noqa: BLE001 - one page must not stop the window
                    log.exception("a page could not show the held changes")

    def _apply_state(self) -> None:
        """The main window's Apply All Changes: on while changes wait and the game is closed."""
        apply = getattr(self, "apply_top", None)
        if apply is None:
            return
        n = len(self.held)
        apply.configure(text="Apply All Changes" + (f" ({n})" if n else ""))
        apply.state(["!disabled"] if n and not self.read_only else ["disabled"])

    def _apply_all(self) -> None:
        from . import actions
        actions.apply_all(self)

    def _note_other_load(self, earlier, now) -> None:
        """Say once ever (Settings) that what left the save a slot loads is still listed from
        the slot's other save ("the first time this happens, maybe pop up a
        dialog")."""
        if earlier is None or getattr(self.settings, "told_other_load", "") == "1":
            return
        from .. import assets as assets_
        try:
            found = assets_.newly_other(earlier.index, now.index)
        except Exception:  # noqa: BLE001 - a note only
            log.info("the other save's copies could not be compared", exc_info=True)
            return
        if not found:
            return
        still = found[0]
        name = present.shown_name(still, now.data) or present.SINGULAR[still.asset.kind]
        self.keep_settings(replace(self.settings, told_other_load="1"))
        text = other_load_note(f"'{name}'", now.save_label(still.place, still.save_name),
                               still)
        self.when_free(lambda: messagebox.showinfo("The slot's other save", text, parent=self))

    #: How often a box waiting for a write to end looks again (ms).
    FREE_MS = 300

    def when_free(self, show) -> None:
        """``show()`` (a box) once no change is being written or checked: opened inside that
        wait, the write's end would wait until the box is closed."""
        def look() -> None:
            try:
                if self.working or self.checking:
                    self.after(self.FREE_MS, look)
                    return
            except tk.TclError:             # the window is closing
                return
            show()
        self.after_idle(look)

    def _offer_stopped(self) -> None:
        """A write that stopped part-way (the app or the machine went down) is offered when
        Savecraft starts, before the game can save over one of the saves it was writing; one
        the core can finish alone is finished. Nothing is done while the game runs (S11)."""
        if self._offered or self.working or api.game_running() is not False:
            return                      # asked now, not at the last look; tried with the next read
        self._offered = True
        from .. import writer
        from . import actions
        vault_root, folders = self.vault_root, self.folders
        if not writer.look_needed(vault_root):
            return                      # the journal says nothing stopped part-way
        try:
            # off the window's thread: it reads every version's list of files, seconds on a
            # big vault (unresponsive for about 2-3 seconds); the window
            # answers meanwhile, only a change waits
            session = actions.busy(self, "Looking for a write that stopped part-way...",
                                   lambda: writer.open_session(vault_root, folders), hold=False)
            self._tell_waiting(session, writer.found_open(session))
        except writer.Interrupted as stopped:
            with actions.change(self):
                settled = actions.settle(self, stopped)
            self._tell_waiting(stopped.session)     # those settled only elsewhere too
            if settled:
                self.reload()
        except (writer.NoVault, writer.Unreachable) as exc:
            log.info("no stopped write could be looked for: %s", type(exc).__name__)
        except (api.StoreError, api.LiveOpError, OSError, ValueError) as exc:
            # the vault busy or locked now: looked for again at the next read
            log.info("no stopped write could be looked for now: %s", type(exc).__name__)
            self._offered = False

    def _tell_waiting(self, session, found: list | None = None) -> None:
        """Say once which stopped writes can be settled only elsewhere (another vault, another
        computer, a folder switched off): nothing is asked."""
        if getattr(self, "_told_waiting", False):
            return
        from . import actions
        try:                            # it reads the vault again: off the window's thread
            if found is None:
                found = actions.busy(self, "Looking for a write that stopped part-way...",
                                     session.interrupted, hold=False)
            waiting = [i for i in found if not i.choices or i.recommended == "none"]
        except Exception:  # noqa: BLE001 - only a note: the next start tells it
            log.info("the stopped writes could not be listed", exc_info=True)
            return
        if waiting:
            self._told_waiting = True
            messagebox.showinfo("A stopped change waits", "\n\n".join(
                actions.scrub(i.text) for i in waiting[:3]), parent=self)

    @staticmethod
    def _deliver(page, snap) -> bool:
        """Hand a read to one page; False when the page failed on it (logged)."""
        try:
            page.on_snapshot(snap)
            return True
        except Exception:  # noqa: BLE001 - one page must not stop the others or the window
            log.exception("a page could not show a read")
            return False

    def _safe_stamp(self) -> tuple | None:
        try:
            return loader.stamp(self.folders, self.vault_root)
        except OSError:
            return None

    @property
    def read_only(self) -> bool:
        """Nothing is changed while the game runs or Savecraft cannot tell (S11)."""
        return self._running is not False

    def _check_running(self) -> None:
        """Whether the game runs, asked now and applied: the start's first look (and tests).
        The window's regular look is :meth:`_game_check`, off its thread."""
        self._game_seq += 1
        self._game_asked = time.monotonic()
        self._apply_running(api.game_running(), self._game_seq)

    def _in_front(self) -> bool:
        """Whether the window is the one in use: shown, not minimized, with the keyboard."""
        try:
            return self.state() == "normal" and self.focus_displayof() is not None
        except (tk.TclError, KeyError):
            return False

    def _game_check(self, now: bool = False) -> None:
        """Ask whether the game runs on a worker, never on the window's thread: on a Mac the
        core starts ``ps`` and waits for it (0.2 s each, once 1.2 s, every 4 s: a tester's
        D3). One ask at a time; its answer comes back through after() and is applied as
        :meth:`_check_running` applies it. Every WATCH_MS while the window is in front, every
        :data:`GAME_IDLE_S` while it is behind or minimized, and at once (``now``) as it comes
        back and as a change starts. Nothing is less safe for it: the core refuses a write
        while the game runs, looked at the moment it writes."""
        if self._game_asking:
            return
        since = time.monotonic() - self._game_asked
        due = WATCH_MS / 1000 - 0.25 if self._in_front() else GAME_IDLE_S
        if not now and since < due:
            return
        self._game_seq += 1
        seq, box = self._game_seq, {}
        self._game_asking, self._game_asked = True, time.monotonic()

        def ask() -> None:
            try:
                box["running"] = api.game_running()
            except Exception:  # noqa: BLE001 - cannot tell: read-only, as for None
                log.exception("whether the game runs could not be told")
                box["running"] = None
        worker = threading.Thread(target=ask, name="savecraft-game-check", daemon=True)
        worker.start()

        def landed() -> None:
            if worker.is_alive():
                try:
                    self.after(50, landed)
                except tk.TclError:             # the window is gone
                    pass
                return
            self._game_asking = False
            try:
                self._apply_running(box.get("running"), seq)
            except tk.TclError:                 # the window is going
                pass
        try:
            self.after(50, landed)
        except tk.TclError:
            self._game_asking = False

    def _back_in_front(self) -> None:
        """The window has the keyboard again: the game looked for at once, and the saves."""
        self._game_check(now=True)
        self._check_changes()

    def _apply_running(self, running: object, seq: int) -> None:
        if seq < self._game_applied:
            return                              # an older answer than one applied already
        self._game_applied = seq
        if running != self._running:
            self._running = running
            if running is not False:
                self.banner.pack(side="top", fill="x", before=self.body)
            else:
                self.banner.pack_forget()
            self.right_text.set("game running: read-only" if running is not False else "")
            self._apply_state()
            if running is False and self._untold:
                told, self._untold = self._untold, []
                self.when_free(lambda: messagebox.showinfo("Changes taken back", "\n\n".join(told),
                                                           parent=self))
            self.clip_check_soon()                  # nothing is pasted while it runs
            for page in self.pages.values():       # every change switches off, or back on
                if hasattr(page, "on_read_only"):
                    try:
                        page.on_read_only()
                    except Exception:  # noqa: BLE001 - one page must not stop the window
                        log.exception("a page could not follow the game's state")

    def _check_changes(self) -> None:
        self._game_check()
        if self.working or self.checking:
            return                      # the next check reads what changed meanwhile
        if self.stale and not self._loading and time.monotonic() >= self._retry_at:
            # a change is not read back yet (a read failed): again, less often each time
            self._retries += 1
            self._retry_at = time.monotonic() + min(60.0, 4.0 * 2 ** self._retries)
            self.reload()
            return
        now = self._safe_stamp()
        if now is not None and now != self._stamp and not self._loading:
            self.reload()

    def _watch(self) -> None:
        try:
            self._check_changes()
        finally:
            if self.winfo_exists():
                self.after(WATCH_MS, self._watch)

    # --- shared -------------------------------------------------------------------------

    def icon(self, path: Path | None, size: int, grow: bool = False) -> tk.PhotoImage | None:
        """The PNG at ``path`` shrunk to at most ``size`` px, as near it as a zoom and a
        subsample of at most 4 get (whole steps alone halved a 128 px icon in an 86 px room:
        too small), cached. ``grow``: enlarged too, to fill a slot."""
        if path is None:
            return None
        full = self._icons.setdefault("full", {})
        if path not in full:
            try:
                full[path] = tk.PhotoImage(master=self, file=str(path))
            except tk.TclError:
                full[path] = None
        img = full[path]
        if img is None:
            return None
        zoom, step = _scale(max(img.width(), img.height()), max(size, 16), grow)
        small = self._icons.setdefault("small", {})
        if (path, zoom, step) not in small:
            # zoom, then subsample: never in one Tk copy, which subsamples first (a 128 px
            # icon became 8 px blown up to 40, pixelated)
            sized = img.zoom(zoom) if zoom > 1 else img
            sized = sized.subsample(step) if step > 1 else sized
            small[(path, zoom, step)] = sized
        return small[(path, zoom, step)]

    def icon_ready(self, path: Path | None, size: int, grow: bool = False) -> bool:
        """Whether :meth:`icon` would answer at once: the PNG already read and scaled to this
        size (or known to be unreadable). Reading and scaling one takes milliseconds: a grid
        draws its icons that are not ready a few at a time, after itself."""
        if path is None:
            return True
        full = self._icons.get("full", {})
        if path not in full:
            return False
        img = full[path]
        if img is None:
            return True
        zoom, step = _scale(max(img.width(), img.height()), max(size, 16), grow)
        return (path, zoom, step) in self._icons.get("small", {})

    def _offer_storage_move(self) -> None:
        """Once ever, with the user's own settings: what the storage save of before holds,
        offered to be parked in the vault's storage. Not
        while the start's own windows show, nor while a change is made."""
        if not self._remember or self.starting or not self.settings.storage \
                or self.settings.storage_offered == "1" or self.stale:
            return
        from . import actions
        try:
            actions.offer_storage_move(self)
        except Exception:  # noqa: BLE001 - an offer only: the window goes on
            log.exception("the storage save's things could not be offered")

    @waits
    def open_inventory(self, place, context: str, owner: str, index: int | None,
                       field: str | None = None, x: int | None = None, y: int | None = None) -> None:
        """Show one inventory of one live save, with the slot at (x, y) selected (U4)."""
        self.step()                     # from another inventory too
        self.pick_save(place)           # a jump that names a save picks it
        page = self.show("inventories", record=False)
        page.show_inventory(place, context, owner, index, field, x, y)

    def pick_save(self, place) -> None:
        """``place`` is the save picked last: on a page with a save box, the Saves page, or by
        a jump that names a save. The other pages with a save box show it when next shown
        (one save followed, not one remembered per page); kept for the next start."""
        if place is not None:
            self._picked_save = place

    def picked_save(self):
        """The save picked last; at start, the one picked when the window was last closed (as
        Inventories kept it); None when it is not among the saves read."""
        if getattr(self, "_picked_save", None) is None and self.snapshot is not None:
            kept = getattr(self.settings, "inventory_save", "")
            return next((s.place for s in self.snapshot.live.saves
                         if kept and storage.key_of(s.place) == kept), None)
        return getattr(self, "_picked_save", None)

    def clip_check_soon(self) -> None:
        """The clipboard line coloured again once the window is idle (one check for many
        asks: a selection, a page shown, a read, the clipboard changed)."""
        if self._clip_job is None:
            try:
                self._clip_job = self.after_idle(self._clip_check)
            except tk.TclError:                 # the window is going
                pass

    def _clip_check(self) -> None:
        """The clipboard line in green when what is selected on the page shown takes the clip,
        in red when not, why on the mouse (clipboard.light); as it was with nothing to say."""
        self._clip_job = None
        clip = self.clipboard.clip
        page = self.pages.get(self.current)
        check = getattr(page, "paste_check", None)
        target = check(clip) if clip is not None and check is not None else None
        state, why = clipboard.light(
            clip, target, lambda: self.clipboard.fit_why(self.settings.game_data_dir),
            bool(getattr(self, "read_only", False)))
        self.clip_light = (state, why)
        label = getattr(self, "clip_label", None)
        if label is None:
            return
        label.configure(style={clipboard.FITS: "ClipOk.Status.TLabel",
                               clipboard.REFUSED: "ClipBad.Status.TLabel"}.get(
                                   state, "Status.TLabel"))
        from . import itemactions
        itemactions.tip(label, clip_tip(state, why))

    def _clip_clear_state(self) -> None:
        clip = self.clipboard.clip
        self.clip_clear.state(["disabled"] if clip is None else ["!disabled"])
        show = getattr(self, "clip_show", None)
        if show is not None:
            show.state(["!disabled"] if clip is not None and clip.origin else ["disabled"])

    def show_clip_origin(self) -> None:
        """Show me (need 28): the page the clipboard's clip was copied on, with the same save,
        version and selection chosen again."""
        clip = self.clipboard.clip
        origin = clip.origin if clip is not None else None
        if not origin:
            return
        kind, place = origin[0], origin[1]
        if self.snapshot is None or not any(s.place == place for s in self.snapshot.live.saves):
            self.set_status("The save it was copied from is not on this machine now.")
            return
        # what it goes to is found first: when it is gone, nothing changes but the words
        # (a Back step and another save picked, for nothing)
        if kind == "inventories":
            page = self.page("inventories")
            why = page.origin_why(*origin[1:])      # checked first
            if why:
                self.set_status(why)
                return
            # Open the inventory is itself the step Back returns from (two)
            page.show_origin(*origin[1:])
            return
        if kind == "shipslots":
            page = self.page("shipslots")
            why = page.origin_why(*origin[1:3])
            if why:
                self.set_status(why)
                return
            self.step()                 # Back returns to where you were
            self.pick_save(place)
            self.show("shipslots", record=False).show_origin(*origin[1:])
        elif kind == "multitools":          # a carried or a stored multi-tool
            self.step()
            self.pick_save(place)
            self.show("multitools", record=False).show_origin(origin[2])
        elif kind == "asset":
            # the asset copied, by its key: never another that took its place since
            # (the ships of two slots swapped, Show me chose the other)
            _k, _p, context, what, _index, key = origin
            copy = next((c for c in self.snapshot.index.copies
                         if c.place == place and c.load != "other" and c.asset.context == context
                         and c.asset.kind == what and c.asset.key == key), None)
            if copy is None:
                self.set_status("It is not in that save now.")
                return
            self.step()
            self.pick_save(place)
            self.show("assets", record=False).show_copy(copy)

    def _global_search(self, _e=None) -> None:
        q = self.search.get().strip()
        if not q or q == SEARCH_HINT or self.snapshot is None:
            return
        from . import actions, pages_items
        if actions._working(self):      # keys still come while a change is written
            return
        with wait_cursor(self):     # every stack of every save looked through
            found = pages_items.matches(q, self.snapshot)
            # an unlock's name is listed in Find items too, so it counts as found
            # there ("covered" matched an asset and the Covered Crate was
            # not shown)
            unlocks = self.page("items").matching_unlocks(q)
            n = self.page("assets").would_list(q) if found or unlocks else 0
        where = "items" if found or unlocks else "assets"
        if found or unlocks:                    # in both: which ("Glass")
            if n:
                where = actions.which_list(self, q, n, len(found), len(unlocks))
                if where is None:               # cancelled: the word stays in the box
                    return
        self.step()                     # the search is a step, on the same page too
        if where == "items":
            self.show("items", record=False).search(q)
        else:
            page = self.show("assets", record=False)
            page.show_kind("")
            page.filter_text.set(q)
        # one-shot: the text now lives where it went, so the box empties and
        # is not taken for a live filter that clearing it would undo
        self.search.delete(0, "end")
        self.search.insert(0, SEARCH_HINT)
        self.focus_set()

    def report_callback_exception(self, kind, value, tb) -> None:
        """An action of the window that failed: into errors.log too, said on the status bar (a
        windowed start has no console: without it nothing showed that the action failed),
        then as Tk reports it."""
        from . import errorlog
        errorlog.window_error(kind, value, tb)
        try:
            self.set_status("Something went wrong in that action. The details are in "
                            "errors.log (Settings > Bug reports).")
        except Exception:  # noqa: BLE001 - the report itself must never fail
            pass
        tk.Tk.report_callback_exception(self, kind, value, tb)

    def _at_start(self) -> None:
        """What a start with the user's own settings shows: the welcome, What's new, then the
        newer-version check (each its own window, one after the other); then the tip of the
        page shown, the first time."""
        try:
            if self.welcome_started:
                from . import backups, welcome
                # with its backup offer, the zip's questions over the welcome
                welcome.show(self, lambda over: backups.zip_saves(self, over))
            if self.whats_new_started:
                self.show_whats_new()
            if self.update_started:
                from . import updating
                updating.startup(self)
        finally:
            self.starting = False
        from . import pagehelp
        pagehelp.after_show(self, self.current)
        self.after_idle(self._offer_storage_move)       # once ever

    def show_whats_new(self) -> bool:
        """This version's notes, once (whatsnew.py); whether they were shown."""
        notes = whatsnew.to_show(self.settings.whats_new_seen, __version__)
        if notes is None:
            return False
        self.keep_settings(replace(self.settings, whats_new_seen=__version__))
        messagebox.showinfo(f"What's new in NMS Savecraft {__version__}", notes, parent=self)
        return True

    def keep_settings(self, settings: config.Settings) -> None:
        """Keep settings that change nothing shown (the newer-version check), quietly: one
        that cannot be written applies until Savecraft closes."""
        self.settings = settings
        try:
            config.save(settings)
        except OSError as exc:
            log.warning("the settings could not be kept: %s", type(exc).__name__)

    def apply_settings(self, settings: config.Settings) -> None:
        """Keep and use new settings: the look at once; the game data takes effect on a
        reread (none for the look alone)."""
        old, self.settings = self.settings, settings
        if settings.theme != old.theme:
            self.retheme()
        try:
            config.save(settings)
        except OSError as exc:
            from . import messagebox
            messagebox.showerror("Settings", "The settings could not be kept "
                                 f"({type(exc).__name__}); they apply until Savecraft closes.",
                                 parent=self)
        from dataclasses import replace as _replace
        if _replace(old, theme=settings.theme) != settings:
            self.reload()


def dpi_aware() -> bool:
    """Make the process system-DPI-aware before the first window, as NMS Save Vault does, so
    text is sharp on a scaled screen and ``px`` scales. Windows only, best effort."""
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        return ctypes.windll.shcore.SetProcessDpiAwareness(1) == 0
    except (AttributeError, OSError):
        pass
    try:
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except (AttributeError, OSError):
        return False


def other_load_note(name: str, save: str, still) -> str:
    """The once-only note when ``name`` left ``save``'s loaded half and the slot's other half
    (``still``, the copy listed from it) still has it."""
    kept = "restore point" if still.place.member == "B" else "auto-save"
    left = "auto-save" if kept == "restore point" else "restore point"
    return (f"{name} is gone only from the {left} of {save}, the save the game loads. The "
            f"slot's {kept} still has it, so Savecraft lists it from there, marked as the "
            f"slot's other save.\n\nThe game keeps two saves in every slot, an auto-save and "
            f"a restore point; a change is made to the one it loads. This note shows once.")


#: For the safety tests only: the vault folder Savecraft uses instead of the one NMS Save Vault
#: chose (work with a side copy of the vault and not with the main vault).
#: The shared settings are never changed by it.
TEST_VAULT_ENV = "NMSSAVECRAFT_TEST_VAULT"


def test_vault() -> Path | None:
    """The test vault :data:`TEST_VAULT_ENV` names; None when it names none. A folder that is
    not there stops Savecraft: it never falls back to the shared vault."""
    value = os.environ.get(TEST_VAULT_ENV, "").strip()
    if not value:
        return None
    folder = Path(value)
    if not folder.is_dir():
        raise SystemExit(f"{TEST_VAULT_ENV} names {folder}, which is not a folder.")
    return folder


#: With the test vault, the folder holding copies of the save folders Savecraft reads and
#: writes instead of the live ones ("Write a test copy"): the
#: core keeps its lock and its journal of a write in the vault it is given, so a test vault on
#: the live saves would leave NMS Save Vault blind to Savecraft's writes, and each free to
#: write the same save at once.
TEST_SAVES_ENV = "NMSSAVECRAFT_TEST_SAVES"


def _within(path: Path, other: Path) -> bool:
    try:
        path.resolve().relative_to(other.resolve())
        return True
    except ValueError:
        return False


def test_saves(vault: Path | None) -> list[Path] | None:
    """The save folders to use with the test vault ``vault``: each folder in the one
    :data:`TEST_SAVES_ENV` names (copies of st_..., DefaultUser, ...); None without a test
    vault (the live folders). With a test vault and no copies, or copies that hold or sit in
    the live saves, Savecraft stops: the test vault never writes a live save."""
    if vault is None:
        return None
    value = os.environ.get(TEST_SAVES_ENV, "").strip()
    if not value:
        raise SystemExit(f"{TEST_VAULT_ENV} is set: set {TEST_SAVES_ENV} too, to a folder "
                         f"holding copies of the save folders (st_..., DefaultUser). The test "
                         f"vault never writes the live saves.")
    root = Path(value)
    if not root.is_dir():
        raise SystemExit(f"{TEST_SAVES_ENV} names {root}, which is not a folder.")
    for live in api.live_save_dirs():
        if _within(root, live) or _within(live, root) or _within(root, live.parent):
            raise SystemExit(f"{TEST_SAVES_ENV} names {root}, which holds or sits in the live "
                             f"saves. Copy the save folders somewhere else.")
    found = sorted((p for p in root.iterdir() if p.is_dir() and p.resolve() != vault.resolve()),
                   key=lambda p: p.name.casefold())
    if not found:
        raise SystemExit(f"{TEST_SAVES_ENV} names {root}, which has no save folder in it.")
    return found


def with_vault(title: str, vault: Path | None, saves: Path | None = None) -> str:
    """The window's title, saying the test vault, and the copies of the saves, when in use."""
    if vault is None:
        return title
    return f"{title}   [TEST VAULT: {vault}" + (f" | TEST SAVES: {saves}" if saves else "") + "]"


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    config.private_app_dir()            # this user's only
    timing.keep(config.app_dir())       # timings.log: how long a change takes
    from . import errorlog              # errors.log: every error, for a bug report
    errorlog.keep(config.app_dir())
    from . import waiting
    waiting.time_callbacks(logger=timing.log)   # and every handler that took a second or more
    from . import single
    if not single.first():              # one Savecraft at a time
        single.bring_forward()
        return
    dpi_aware()
    vault = test_vault()
    App(vault_root=vault, folders=test_saves(vault)).mainloop()


#: The pointer while the saves are read: Windows' "app starting" (the arrow with the
#: hourglass); Tk has none elsewhere, where the watch is shown.
_READ_CURSOR = "starting" if sys.platform == "win32" else "watch"

