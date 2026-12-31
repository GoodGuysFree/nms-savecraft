"""The How To page (GGF 2026-12-31): every "How to ... in NMS Savecraft" question, each with
Watch, which opens the How-To video at its answer in the default browser. A Search box filters
as it is typed (every word, in any order, in the question or its keywords) and a Page list
keeps the questions of one page; Clear Filter puts both back. Each page's How To... button
opens it with Page set to that page, and the search box at the top lands on a row.
"""
from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import ttk

from .. import howto
from .itemactions import tip
from .widgets import bind_context, popup, px, scrolled_tree, wrap_to

TITLE = "How To"
ALL_PAGES = "All pages"
NO_VIDEOS = "No videos yet."
NONE_MATCH = "No question matches: change the words, or Clear Filter."
SELECT_ONE = "select a question first"
WATCH = "Watch"
WATCH_TIP = "Opens the video at this answer, in your web browser."


def open_link(link: str) -> bool:
    """``link`` in the default browser; whether it could be asked. Savecraft fetches nothing
    itself: the browser opens the page."""
    try:
        return bool(webbrowser.open(link))
    except webbrowser.Error:
        return False


class HowToPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.data = howto.videos()
        self.shown: dict[str, howto.Video] = {}         # row id -> its question
        ttk.Label(self, text=TITLE, font=app.f["title"]).pack(anchor="w")
        intro = ttk.Label(self, style="Muted.TLabel", justify="left", text=(
            "Short videos that show how to do each thing in Savecraft. Watch opens the video at "
            "that answer, in your web browser."))
        intro.pack(anchor="w", fill="x", pady=(4, 8))
        wrap_to(intro, self, pad=px(self, 20), floor=px(self, 300))
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, text="Search:").pack(side="left", padx=(0, 4))
        self.search_var = tk.StringVar()
        self.search_box = ttk.Entry(bar, textvariable=self.search_var, width=36)
        self.search_box.pack(side="left")
        ttk.Label(bar, text="Page:").pack(side="left", padx=(12, 4))
        self.page_box = ttk.Combobox(bar, state="readonly", width=20,
                                     values=[ALL_PAGES, *self.data.pages()])
        self.page_box.set(ALL_PAGES)
        self.page_box.pack(side="left")
        self.clear_filter_btn = ttk.Button(bar, text="Clear Filter", command=self.clear_filter)
        self.clear_filter_btn.pack(side="right")
        self.note = ttk.Label(self, style="Muted.TLabel")
        self.note.pack(anchor="w")
        buttons = ttk.Frame(self)
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.watch_btn = ttk.Button(buttons, text=WATCH, style="Accent.TButton",
                                    command=self.watch)
        self.watch_btn.pack(side="left")
        frame, self.tree = scrolled_tree(self, [("question", "Question", 640)], height=16)
        frame.pack(fill="both", expand=True, pady=(4, 0))
        self.search_var.trace_add("write", lambda *_a: self.fill())
        self.page_box.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._buttons())
        self.tree.bind("<Double-1>", lambda e: self.watch())
        self.tree.bind("<Return>", lambda e: (self.watch(), "break")[1])
        bind_context(self.tree, self._menu)
        self.fill()

    # --- the list ---------------------------------------------------------------------------

    def listed(self) -> list[howto.Video]:
        """The questions the filters keep, in their order."""
        page = self.page_box.get()
        rows = self.data.rows if page in ("", ALL_PAGES) else self.data.on_page(page)
        return howto.matches(rows, self.search_var.get())

    def fill(self) -> None:
        chosen = self.chosen()
        self.tree.delete(*self.tree.get_children())
        self.shown = {}
        for v in self.listed():
            iid = v.id or f"q{len(self.shown)}"
            self.shown[iid] = v
            self.tree.insert("", "end", iid=iid, values=(v.question,))
        if chosen is not None and chosen.id in self.shown:
            self.tree.selection_set(chosen.id)
            self.tree.see(chosen.id)
        if not self.data.rows:
            self.note.configure(text=NO_VIDEOS)
        elif not self.shown:
            self.note.configure(text=NONE_MATCH)
        else:
            n = len(self.shown)
            self.note.configure(text=f"{n} question{'s' if n != 1 else ''}.")
        self.clear_filter_btn.state(["!disabled"] if self.filtering() else ["disabled"])
        self._buttons()

    def filtering(self) -> bool:
        return bool(self.search_var.get().strip()) or self.page_box.get() not in ("",
                                                                                  ALL_PAGES)

    def clear_filter(self) -> None:
        self.search_var.set("")
        self.page_box.set(ALL_PAGES)
        self.fill()

    def chosen(self) -> howto.Video | None:
        sel = self.tree.selection()
        return self.shown.get(sel[0]) if sel else None

    def why_not(self, video: howto.Video | None) -> str:
        """Why Watch is greyed for ``video`` ("" when it is not)."""
        if video is None:
            return SELECT_ONE
        return "" if self.data.link(video) else howto.COMING_SOON

    def _buttons(self) -> None:
        why = self.why_not(self.chosen())
        self.watch_btn.state(["disabled"] if why else ["!disabled"])
        tip(self.watch_btn, why or WATCH_TIP)

    def watch(self, video: howto.Video | None = None) -> str | None:
        """The video at ``video``'s answer (the one selected) in the browser; the link, or
        None when there is none yet."""
        video = video or self.chosen()
        link = self.data.link(video) if video is not None else None
        if link is None:
            if video is not None:
                self.app.set_status(howto.COMING_SOON)
            return None
        if not open_link(link):
            self.app.set_status(f"Savecraft could not open your web browser: the video is at "
                                f"{link}")
        return link

    def _menu(self, e) -> None:
        iid = self.tree.identify_row(e.y)
        if iid:
            self.tree.selection_set(iid)
        video = self.chosen()
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label=WATCH, command=self.watch,
                         state="normal" if video is not None and not self.why_not(video)
                         else "disabled")
        popup(menu, e.x_root, e.y_root)

    # --- reached from elsewhere -------------------------------------------------------------

    def for_page(self, name: str) -> None:
        """The questions of page ``name`` (a page's How To...): the words typed let go."""
        self.search_var.set("")
        self.page_box.set(name if name in self.page_box.cget("values") else ALL_PAGES)
        self.fill()

    def reveal(self, vid: str, words: str = "") -> None:
        """Question ``vid`` selected and in view, the Search box holding ``words`` (the search
        box at the top); every page listed."""
        self.page_box.set(ALL_PAGES)
        self.search_var.set(words)
        if vid not in self.shown:               # the words keep it out: the question alone
            self.search_var.set("")
        if vid in self.shown:
            self.tree.selection_set(vid)
            self.tree.focus(vid)
            self.tree.see(vid)
        self._buttons()
