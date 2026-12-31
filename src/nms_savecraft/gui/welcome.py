"""The first-start welcome: what keeps a save safe, in four lines, and an offer to back the
saves up before anything is touched. Shown at a start with the user's own settings until
"Don't show this again" is ticked."""
from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from tkinter import font as tkfont
from tkinter import ttk

from . import messagebox
from .widgets import centre_over, enter_answers, px

#: Whether a window opened with the user's own settings shows it: off in the tests (conftest).
AT_START = True
TITLE = "Welcome to NMS Savecraft"
#: The lines; ``**words**`` are bold.
POINTS = (
    "Nothing changes until you press **Apply All Changes**. Every change waits on the Changes "
    "page, where you can drop it.",
    "Before a save is changed, Savecraft keeps a copy of it in its vault, and **Undo** on the "
    "Changes page puts it back.",
    "Close No Man's Sky (and the Xbox app) before you apply.",
)
#: The fourth, with its button, when Savecraft can make that backup.
BACKUP_POINT = ("**Before we touch anything:** make your own backup of your save folders, a zip "
                "outside the vault?")
BACK_UP = "Back up my saves..."
NOT_NOW = "Not now"
HIDE = "Don't show this again"


def _spans(text: str) -> list[tuple[str, bool]]:
    """``text`` cut at its ``**`` marks: (words, bold)."""
    parts = text.split("**")
    return [(p, i % 2 == 1) for i, p in enumerate(parts) if p]


def _rows(lead: str, line: str, plain, bold, width: int, indent: int) -> int:
    """How many rows ``line`` takes after its ``lead`` ("1. ", a bullet, or none) in a text
    ``width`` pixels wide, wrapped at spaces as Tk wraps words, its rows after the first
    ``indent`` pixels in."""
    words: list[list[int]] = []             # each word: [pixels, pixels with its spaces]
    ended = True
    for piece, is_bold in [(lead, False), *_spans(line)]:
        font = bold if is_bold else plain
        for chunk in re.split(r"( +)", piece):
            if not chunk:
                continue
            wide = font.measure(chunk)
            if chunk.startswith(" "):
                if words:
                    words[-1][1] += wide
                ended = True
            elif ended:                     # a new word
                words.append([wide, wide])
                ended = False
            else:                           # a word going on in another font ("Changes.")
                words[-1][0] += wide
                words[-1][1] += wide
    rows, x, start = 1, 0, 0
    for word, with_spaces in words:
        if x > start and x + word > width:
            rows, x, start = rows + 1, indent, indent
        x += with_spaces
    return rows


def lines_box(master, app, lines: list[tuple[str, str]], indent: int,
              width: int = 62) -> tk.Text:
    """``lines``, each (its lead, its words), in a text ``width`` characters wide, packed:
    ``**words**`` bold, a line with a lead wrapped ``indent`` pixels in, read only (and
    copyable), as tall as its lines (the welcome's, the page tips')."""
    p = getattr(app, "p", {})
    plain = tkfont.nametofont("TkDefaultFont")
    bold = getattr(app, "f", {}).get("bold")
    if bold is None:
        bold = plain.copy()
        bold.configure(weight="bold")
    text = tk.Text(master, wrap="word", width=width, height=1, borderwidth=0,
                   highlightthickness=0, padx=0, pady=0, cursor="arrow", font=plain)
    if p:
        text.configure(background=p.get("bg"), foreground=p.get("fg"),
                       selectbackground=p.get("sel_bg"), selectforeground=p.get("sel_fg"))
    gap = px(master, 6)
    text.tag_configure("bold", font=bold)
    text.tag_configure("line", lmargin1=0, lmargin2=indent, spacing3=gap)
    text.tag_configure("para", lmargin1=0, lmargin2=0, spacing3=gap)
    for n, (lead, line) in enumerate(lines, 1):
        kind = "line" if lead else "para"
        if lead:
            text.insert("end", lead, (kind,))
        for words, is_bold in _spans(line):
            text.insert("end", words, (kind, "bold") if is_bold else (kind,))
        if n < len(lines):
            text.insert("end", "\n", (kind,))
    text.configure(state="disabled")
    text.pack(anchor="w", fill="x")
    # measured, not counted: the text has no width of its own until the window shows
    # (beta 0.0.2: counted at 1 pixel wide, 313 lines, the buttons off the screen)
    rows = sum(_rows(lead, line, plain, bold, text.winfo_reqwidth(), indent if lead else 0)
               for lead, line in lines)
    gaps = gap * len(lines)                         # each line's spacing below it
    linespace = max(plain.metrics("linespace"), bold.metrics("linespace"))
    tall = rows * linespace + gaps
    text.configure(height=-(-tall // plain.metrics("linespace")))
    return text


class WelcomeWindow(tk.Toplevel):
    """``back_up``: what Back up my saves... does (None: the offer is left out). ``hidden``:
    whether Don't show this again was ticked, once closed."""

    def __init__(self, app, back_up: Callable[[tk.Misc], object] | None = None) -> None:
        super().__init__(app)
        self.app, self.back_up = app, back_up
        self.title(messagebox.APP_NAME)
        self.resizable(False, False)
        p = getattr(app, "p", {})
        if p.get("bg"):
            self.configure(background=p["bg"])
        if app.winfo_viewable():
            self.transient(app)
        frm = ttk.Frame(self, padding=(18, 14, 18, 12))
        frm.pack(fill="both", expand=True)
        self.heading = messagebox.heading(frm, app, TITLE)
        points = list(POINTS) + ([BACKUP_POINT] if back_up is not None else [])
        self.words = self._points(frm, points)
        # two How-To videos to start with, in the browser (GGF 2026-12-31)
        from .. import howto
        from .itemactions import tip
        from .pages_howto import open_link
        videos = howto.videos()
        watch = ttk.Frame(frm)
        watch.pack(anchor="w", pady=(10, 0))
        self.watch_btns = []
        for vid, words in howto.WELCOME_VIDEOS:
            video = videos.by_id(vid)
            link = videos.link(video) if video is not None else None
            b = ttk.Button(watch, text=words,
                           command=(lambda u=link: open_link(u)) if link else None)
            b.pack(side="left", padx=(0, 6))
            if not link:
                b.state(["disabled"])
                tip(b, howto.COMING_SOON)
            self.watch_btns.append(b)
        self.hide = tk.BooleanVar(self, value=False)
        bar = ttk.Frame(frm)
        bar.pack(fill="x", pady=(14, 0))
        ttk.Checkbutton(bar, text=HIDE, variable=self.hide).pack(side="left")
        # the buttons made left to right, so Tab goes as they read
        row = ttk.Frame(bar)
        row.pack(side="right")
        self.backup_btn = None
        if back_up is not None:
            self.backup_btn = ttk.Button(row, text=BACK_UP, style="Accent.TButton",
                                         command=self._back_up)
            self.backup_btn.pack(side="left", padx=(0, 6))
        self.not_now = ttk.Button(row, text=NOT_NOW, command=self.close,
                                  style="TButton" if back_up is not None else "Accent.TButton")
        self.not_now.pack(side="left")
        # Enter answers with the button that has the keyboard, else the default (Accent) one
        self.default = self.backup_btn or self.not_now
        enter_answers(self, self.default)
        self.hidden: bool | None = None
        self.working = False                # its backup runs: it waits, and cannot close
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        centre_over(self, app)

    def _points(self, master, points: list[str]) -> tk.Text:
        """The numbered lines, their bold words bold, read only (and copyable)."""
        return lines_box(master, self.app, [(f"{n}. ", line) for n, line in enumerate(points, 1)],
                         px(self, 18))

    def text(self) -> str:
        """The lines as shown, without their bold marks."""
        return self.words.get("1.0", "end-1c")

    def _back_up(self) -> None:
        """Back up my saves...: done (or cancelled) while the welcome stays open behind it,
        its buttons waiting (a second click started a second zip); done, the
        welcome closes."""
        if self.working or self.back_up is None:
            return
        self.working = True
        buttons = [b for b in (self.backup_btn, self.not_now) if b is not None]
        for b in buttons:
            b.state(["disabled"])
        try:
            made = self.back_up(self)
        finally:
            self.working = False
            for b in buttons:
                if b.winfo_exists():
                    b.state(["!disabled"])
        if made:
            self.close()

    def close(self) -> None:
        if self.working:                    # its backup still runs
            return
        self.hidden = bool(self.hide.get())
        if self.hidden:
            settings = getattr(self.app, "settings", None)
            keep = getattr(self.app, "keep_settings", None)
            if settings is not None and keep is not None:
                keep(replace(settings, welcome_hidden="1"))
        self.destroy()


def due(app) -> bool:
    """Whether this start shows the welcome: the user's own settings, not hidden."""
    settings = getattr(app, "settings", None)
    return bool(AT_START and getattr(app, "_remember", False) and settings is not None
                and not getattr(settings, "welcome_hidden", ""))


def show(app, back_up: Callable[[tk.Misc], object] | None = None) -> WelcomeWindow:
    """The welcome, waited for (its own window over the main one)."""
    win = WelcomeWindow(app, back_up)
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.focus_force()
    win.default.focus_set()             # the keyboard on the default button, as a box's
    app.wait_window(win)
    return win
