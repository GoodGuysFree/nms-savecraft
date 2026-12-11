"""The window Learn from another save asks in: which kinds of what the other save knows are
learned (It is too coarse. Too 'everything at once'. Maybe split into
categories?). Each kind says how many are new; nothing is ticked until the user ticks it,
and the Learn button is the question: no other follows."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import knowledge
from . import messagebox
from .widgets import centre_over, closes_on_escape, px

TITLE = "NMS Savecraft"
#: What the window gives back, beside the kinds, when "Story items too" is ticked.
STORY = "story"
#: Its words: what a story mission looks for or
#: hands out (an Atlas seed, the hyperdrive upgrade Artemis gives) is left out unless ticked,
#: and then comes only once the missions that look for it are finished in that save.
STORY_WORDS = ("Story items too, once the missions that look for them are finished in the "
               "save that learns")


def _line(name: str, counts: list[dict[str, int]], kind: str, total: int) -> tuple[str, bool]:
    """A kind's line and whether anything of it is new."""
    if total == 1:
        n = sum(c.get(kind, 0) for c in counts)
        return (f"{name}: {n:,} new" if n else f"{name}: nothing new"), bool(n)
    saves = sum(1 for c in counts if c.get(kind))
    return (f"{name}: new to {saves} of the {total} saves" if saves
            else f"{name}: nothing new"), bool(saves)


class LearnWindow(tk.Toplevel):
    """``counts``: for each save that learns, how many of each kind it would
    (``knowledge.news``); ``total``: how many saves were chosen to learn; ``split``: base
    parts apart from products (the game data tells them apart); ``expedition``: the warning's
    first line when a save that learns plays an expedition. ``result``: the kinds ticked, or
    None."""

    def __init__(self, parent, app, counts: list[dict[str, int]], *, total: int, question: str,
                 note: str = "", split: bool = True,
                 story_counts: list[dict[str, int]] | None = None, expedition: str = "") -> None:
        super().__init__(parent)
        self.result: set[str] | None = None
        self.counts, self.story_counts, self.total, self.split = counts, story_counts, total, split
        self.expedition = expedition
        self.title(TITLE)
        bg = getattr(app, "p", {}).get("bg")
        if bg:
            self.configure(background=bg)
        self.transient(parent.winfo_toplevel())
        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)
        self.heading = messagebox.heading(frm, app, "Learn from another save")
        ttk.Label(frm, text=question, wraplength=px(self, 440), justify="left").pack(anchor="w")
        ttk.Label(frm, text="Tick what it learns:", style="Muted.TLabel").pack(anchor="w",
                                                                               pady=(6, 4))
        self.vars: dict[str, tk.BooleanVar] = {}
        self.boxes: dict[str, ttk.Checkbutton] = {}
        for kind, name in knowledge.kinds(split).items():
            text, new = _line(name, counts, kind, total)
            var = tk.BooleanVar(self, value=False)
            box = ttk.Checkbutton(frm, text=text, variable=var, command=self.changed)
            if not new:
                box.state(["disabled"])
            box.pack(anchor="w", padx=(8, 0), pady=1)
            self.vars[kind], self.boxes[kind] = var, box
        # story items: off unless ticked, and offered only when they would teach more
        self.story = tk.BooleanVar(self, value=False)
        self.story_box = None
        if story_counts is not None and story_counts != counts:
            self.story_box = ttk.Checkbutton(frm, text=STORY_WORDS, variable=self.story,
                                             command=self._recount)
            self.story_box.pack(anchor="w", padx=(8, 0), pady=(6, 1))
        self.note = ttk.Label(frm, text=note, wraplength=px(self, 440), justify="left",
                              style="Muted.TLabel")
        if note:
            self.note.pack(anchor="w", pady=(8, 0))
        # into an expedition: warned, never refused, a line for each kind ticked
        self.warning = ttk.Label(frm, wraplength=px(self, 440), justify="left",
                                 style="Danger.TLabel")
        if expedition:
            self.warning.pack(anchor="w", pady=(8, 0))
        bar = ttk.Frame(frm)
        bar.pack(fill="x", pady=(12, 0))
        self.go = ttk.Button(bar, text="Learn", style="Accent.TButton", command=self._learn)
        self.go.pack(side="right")
        self.go.state(["disabled"])
        self.cancel = ttk.Button(bar, text="Cancel", command=self.destroy)
        self.cancel.pack(side="right", padx=6)
        closes_on_escape(self)          # as Cancel (the app's rule)
        centre_over(self, parent)

    def chosen(self) -> set[str]:
        return {k for k, var in self.vars.items() if var.get()
                and not self.boxes[k].instate(["disabled"])}

    def _recount(self) -> None:
        """Story items ticked or not: each kind's count, and what may be ticked, as it is."""
        counts = self.story_counts if self.story.get() and self.story_counts else self.counts
        for kind, name in knowledge.kinds(self.split).items():
            text, new = _line(name, counts, kind, self.total)
            self.boxes[kind].configure(text=text)
            self.boxes[kind].state(["!disabled"] if new else ["disabled"])
        self.changed()

    def changed(self) -> None:
        """A tick changed: Learn is offered once something is ticked; into an expedition, the
        warning says what the kinds ticked change there."""
        chosen = self.chosen()
        self.go.state(["!disabled"] if chosen else ["disabled"])
        if self.expedition:
            self.warning.configure(text=knowledge.expedition_warning(chosen, self.expedition))

    def _learn(self) -> None:
        chosen = self.chosen()
        self.result = (chosen | ({STORY} if self.story.get() else set())) if chosen else None
        self.destroy()


def choose_kinds(app, counts: list[dict[str, int]], *, total: int, question: str,
                 note: str = "", split: bool = True,
                 story_counts: list[dict[str, int]] | None = None,
                 expedition: str = "") -> set[str] | None:
    """Ask which kinds are learned (:class:`LearnWindow`); None when closed or cancelled.
    ``story_counts``: the counts with story items too, offered as a tick of its own
    (:data:`STORY` among what it gives back). ``expedition``: the first line of the warning
    shown when a save that learns plays an expedition ("" for none)."""
    win = LearnWindow(app, app, counts, total=total, question=question, note=note, split=split,
                      story_counts=story_counts, expedition=expedition)
    win.grab_set()
    app.wait_window(win)
    return win.result
