"""How to use a page, the first time it is shown (a beta tester
found the pages unclear until he chose a save: "the first time a user opens a page, they get a
dialog with the explanation how to use that page"). What the page is for and the few things done
there, in the words of docs/using.md; OK, and "Don't show page tips again" for every page. Each
page shows its tip once (``Settings.page_tips_seen``); its "?" in the title row shows it again.
"""
from __future__ import annotations

import logging
import tkinter as tk
from dataclasses import replace
from tkinter import ttk

from . import messagebox
from .finder import PAGE_NAMES, flashing
from .welcome import lines_box
from .widgets import centre_over, grab_holder, key_words, native_open, px

log = logging.getLogger(__name__)

#: Whether a window opened with the user's own settings shows a page's tip on its first visit:
#: off in the tests (conftest), as the first-start welcome.
ON_FIRST_VISIT = True
#: How long a page shows before its tip comes, and how often a tip waiting looks again while
#: something else is open over the window (ms).
PAUSE_MS, RETRY_MS = 400, 1000
HIDE = "Don't show page tips again"
#: The "?" in a page's title row: its hover text.
HOW = "How to use this page"
BULLET = "•  "

#: Each page's tip: what it is for, then what you do there (``**words**`` are bold). Credits
#: and Changelog have none.
TIPS: dict[str, tuple[str, tuple[str, ...]]] = {
    "assets": (
        "Everything you own, in every save: ships, multi-tools, companions, bases, frigates and "
        "more.",
        ("Select something to see its card and what you can do with it.",
         "Right-click it to copy or move it to another save, export it to a file, and more.",
         "Select several (Ctrl or Shift) to copy, move, export or park them all at once.",
         "The **(!)** column marks something to look at. Point at it to see why.")),
    "items": (
        "Where an item is, across every inventory of every save.",
        ("Type an item's name and click **Search**, or press Enter.",
         "Double-click a row, or click **Show in its inventory**, to open the inventory that "
         "holds it.")),
    "inventories": (
        "One inventory, laid out as in the game.",
        ("Select a save at the top, then an inventory in the list under it.",
         "Drag a stack to move it. Ctrl+click to select several.",
         "Right-click a slot for everything else: remove, recharge, fill, repair and more.",
         "**Add item...** adds a substance, a product or a technology.")),
    "storage": (
        "What you parked, kept in the vault without another save.",
        ("On the Assets or Inventories page, right-click an asset or a stack and choose **Park "
         "in storage**.",
         "Select something to see where it came from: its save, its game version, when it was "
         "parked.",
         "**Fetch back...** puts it into a save you choose, when that save can take it.",
         "Right-click it for **Notes...**, **Export to a file...** and **Delete from "
         "storage...**.")),
    "outfits": (
        "Your player's outfits: what they wear, and the six outfits kept at the appearance "
        "modifier.",
        ("Select a save at the top.",
         "**Copy to another save...** puts an outfit on that save's player, or into one of its "
         "outfit slots.",
         "Right-click an outfit to export it to a file, or to import one.")),
    "shipslots": (
        "A save's ships, its corvettes' designs and its Starship Archive.",
        ("Select a save at the top.",
         "Drag a ship onto another slot to move it there (or swap). Ctrl+drag copies it.",
         "Double-click a ship to edit it. Right-click a ship for everything you can do with it.",
         "**Archive ship** puts a ship in the **Starship Archive**, below the slots.")),
    "multitools": (
        "The multi-tools a save carries (up to six), and the ones in its multi-tool rack (up "
        "to 18).",
        ("Select a save at the top.",
         "**Store in the rack** and **Take out** move one between them. Dragging works too.",
         "Ctrl+C copies the multi-tool selected; Ctrl+V pastes it into the empty slot or the "
         "rack selected, in any save.",
         "Right-click a multi-tool for what you can do with it.")),
    "companions": (
        "A save's companions, its battle team and its eggs.",
        ("Select a save at the top.",
         "Drag a companion onto another slot to move it there (or swap).",
         "Right-click a companion or an egg for what you can do: **Release...**, **Make ready "
         "to hatch** and more.")),
    "rewards": (
        "Rewards, recipes, words, glyphs and titles to unlock or learn.",
        ("Select a save at the top, then a kind on the left.",
         "**Unlock selected** (or **Learn selected**) does the rows you selected. **Unlock all** "
         "(or **Learn all**) does the whole kind.",
         "Account rewards (expedition rewards, Twitch drops, Quicksilver items): unlock them "
         "here, then claim them in the game.")),
    "terrain": (
        "How full a save's store of ground changes is, and what Savecraft can free in it.",
        ("Choose a save at the top, and the main game or its expedition part: each has its own "
         "limits.",
         "Tick the changes you want, or **Tick recommended**: the line under them counts "
         "their effect.",
         "**Add ticked to Changes** holds them as one change until **Apply All Changes**.",
         "Other players' bases go only together with the terrain copied from them.")),
    "optimize": (
        "What fills a save, and what can go: its size, base parts, duplicates, an ended "
        "expedition.",
        ("Select a save at the top. Point at a block of the size bar for its name and size.",
         "**Remove duplicates** and **Remove expedition part...** wait in Changes until you "
         "apply them.",
         "**Open Ship slots** shows the corvette workshop's drafts (Clear draft...) and the "
         "designs no ship uses.")),
    "saves": (
        "Each save: rename it, set currencies, travel, fix missions and more.",
        ("Select a save in the list, then click a button above it. Right-click a save for the "
         "same.",
         "**Copy title and banner**, then select saves and press Ctrl+V to paste them.",
         "**Duplicate as a new playthrough...** is written at once, with no undo.")),
    "history": (
        "Earlier versions of a save, as the vault keeps them.",
        ("Select a save at the top.",
         "Select two versions (Ctrl+click the second) to see what changed. Or right-click "
         "one for **Compare to...**, then click the other.",
         "**Get it back into the save now** brings back something that went.",
         "Right-click a version to **Pin** it, so **Thin the vault...** never deletes it.")),
    "problems": (
        "Problems Savecraft finds in your saves, with a fix where it has one.",
        ("**(!)** is a problem. **(i)** is a warning, just something to know.",
         "Sort by a column's heading. The boxes above the table filter it by save, asset, "
         "game and problems or warnings.",
         "Select a row to see it whole. **Fix it** fixes a problem; like any change, it waits "
         "for **Apply All Changes**.",
         "**Go there** (or a double-click) opens the page that shows the problem.")),
    "changes": (
        "Changes waiting to be applied, and the ones applied before.",
        ("Changes wait here until **Apply All Changes** writes them into your saves.",
         "**Undo** (or Ctrl+Z) takes back the newest change waiting.",
         "**Past changes** stay listed after Savecraft closes; the newest change to a save can be "
         "undone there.")),
    "settings": (
        "The look, the vault folder, updates and bug reports.",
        ("**Look**: Light, Dark, or As System.",
         "**Vault**: where Savecraft keeps a copy of each save before it changes it, and what "
         "you park in storage.",
         "**Bug reports**: **Open the folder**, and attach errors.log to your report.")),
    "howto": (
        "Short videos that show how to do each thing in Savecraft. Watch opens the video at "
        "that answer.",
        ("Type a few words in **Search** to find a question, or pick a page in **Page**.",
         "Select a question and click **Watch**, or double-click it.",
         "Every page with videos has **How To...** at the top: it lists that page's videos.")),
}


def heading(key: str) -> str:
    """The tip's bold title line."""
    return f"How to use {PAGE_NAMES.get(key, key)}"


def seen(settings) -> set[str]:
    """The pages whose tip was shown."""
    return {k for k in getattr(settings, "page_tips_seen", "").split(",") if k}


#: The pages that had a tip before 0.1.6, when "Don't show page tips again" was kept as "1":
#: a page added since shows its tip once all the same (GGF 2026-12-26).
TIPS_BEFORE_016 = frozenset({"assets", "items", "inventories", "storage", "outfits", "shipslots",
                             "multitools", "companions", "rewards", "saves", "history",
                             "problems", "changes", "settings"})


def hidden(settings) -> frozenset[str]:
    """The pages whose tips "Don't show page tips again" hid: the pages there were when it
    was ticked (kept as their keys; "1" from before 0.1.6)."""
    kept = getattr(settings, "page_tips_hidden", "") or ""
    if not kept:
        return frozenset()
    if kept == "1":
        return TIPS_BEFORE_016
    return frozenset(k for k in kept.split(",") if k)


def hide_value() -> str:
    """What "Don't show page tips again" keeps: every page with a tip now, so that a page
    added later still shows its tip once."""
    return ",".join(sorted(TIPS))


def due(app, key: str) -> bool:
    """Whether showing page ``key`` now brings its tip: the user's own settings, not shown
    before, and tips on (or the page came after they were turned off)."""
    settings = getattr(app, "settings", None)
    return bool(ON_FIRST_VISIT and getattr(app, "_remember", False) and settings is not None
                and key in TIPS and key not in hidden(settings)
                and key not in seen(settings))


def _keep(app, **changes: str) -> None:
    settings = getattr(app, "settings", None)
    keep = getattr(app, "keep_settings", None)
    if settings is None or keep is None:
        return
    kept = replace(settings, **changes)
    if kept != settings:
        keep(kept)


class PageTipWindow(tk.Toplevel):
    """Page ``key``'s tip, over the main window; shown, the page counts as seen."""

    def __init__(self, app, key: str) -> None:
        super().__init__(app)
        self.app, self.key = app, key
        self.title(messagebox.APP_NAME)
        self.resizable(False, False)
        p = getattr(app, "p", {})
        if p.get("bg"):
            self.configure(background=p["bg"])
        if app.winfo_viewable():
            self.transient(app)
        frm = ttk.Frame(self, padding=(18, 14, 18, 12))
        frm.pack(fill="both", expand=True)
        self.heading = messagebox.heading(frm, app, heading(key))
        what, todo = TIPS[key]
        self.words = lines_box(frm, app, [("", key_words(app, what))]
                               + [(BULLET, key_words(app, line)) for line in todo],
                               px(self, 16), width=56)
        settings = getattr(app, "settings", None)
        # as it is now: a tip seen again through its "?" can turn the tips back on
        self._was_hidden = getattr(settings, "page_tips_hidden", "") or ""
        self.hide = tk.BooleanVar(self, value=bool(self._was_hidden))
        bar = ttk.Frame(frm)
        bar.pack(fill="x", pady=(14, 0))
        self.tick = ttk.Checkbutton(bar, text=HIDE, variable=self.hide)
        self.tick.pack(side="left")
        self.ok = ttk.Button(bar, text="OK", style="Accent.TButton", command=self.close)
        self.ok.pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.close)
        for key_name in ("<Escape>", "<Return>", "<KP_Enter>"):
            self.bind(key_name, lambda e: self.close())
        if settings is not None:
            _keep(app, page_tips_seen=",".join(sorted(seen(settings) | {key})))
        centre_over(self, app)

    def text(self) -> str:
        """The words as shown, without their bold marks."""
        return self.words.get("1.0", "end-1c")

    def close(self) -> None:
        # left ticked, the pages it hid stay the ones it hid (a page added since still comes
        # once); ticked now, every page there is
        _keep(self.app, page_tips_hidden=(self._was_hidden or hide_value()) if self.hide.get()
              else "")
        self.destroy()


def show(app, key: str) -> PageTipWindow:
    """Page ``key``'s tip, waited for (its own window over the main one)."""
    win = PageTipWindow(app, key)
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.ok.focus_force()
    app.wait_window(win)
    return win


def after_show(app, key: str) -> None:
    """Page ``key`` was shown: its tip comes in a moment, the first time."""
    if due(app, key):
        app.after(PAUSE_MS, lambda: _offer(app, key))


def _offer(app, key: str) -> None:
    """The tip of page ``key``, if it is still due and still shown; it waits while the window
    is hidden or something else is open over it (a question; a file's Open or Save dialog,
    which holds no Tk grab), while a change is written or checked (opened
    inside that wait, the write's end would wait for the tip),
    while the search box flashes a control on it (the tip covered it),
    and while the start's own windows (the welcome, What's new) are to come, which offer it
    after them."""
    try:
        if not due(app, key) or app.current != key or getattr(app, "starting", False):
            return
        if grab_holder(app) or native_open() or not app.winfo_viewable() \
                or getattr(app, "working", False) or getattr(app, "checking", False) \
                or flashing(app):
            app.after(RETRY_MS, lambda: _offer(app, key))
            return
    except tk.TclError:                 # the window is closing
        return
    show(app, key)


def attach(app, key: str, page) -> None:
    """Page ``key``'s "?", at the right end of its title row (the title alone on its line:
    at the top right of what holds it), which shows the page's tip again."""
    if key not in TIPS:
        return
    title = _title(app, page, PAGE_NAMES.get(key, ""))
    if title is None:
        log.warning("the %s page has no title line for its tip button", key)
        return
    from .itemactions import tip
    button = ttk.Button(title.master, text="?", width=3, command=lambda: show(app, key))
    tip(button, HOW, mark=False)
    try:
        side = title.pack_info().get("side")
    except tk.TclError:
        side = None
    if side == "left":                  # a title row of its own
        # given its room first: in a narrow window the words beside the title give way, not
        # the "?" (packed last, it was the first to go)
        button.pack(side="right", before=title)
    else:
        button.place(relx=1.0, y=0, anchor="ne")
    page.help_btn = button


def _title(app, page, name: str):
    """The page's title: the label in the title font that says its name."""
    font = str(getattr(app, "f", {}).get("title", ""))
    todo = [page]
    while todo:
        w = todo.pop(0)
        try:
            if isinstance(w, ttk.Label) and str(w.cget("font")) == font \
                    and str(w.cget("text")) == name:
                return w
            todo.extend(w.winfo_children())
        except tk.TclError:
            pass
    return None
