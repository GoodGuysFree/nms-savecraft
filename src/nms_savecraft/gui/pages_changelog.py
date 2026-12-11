"""The Changelog page (a changelog page below the credits where we're going to
be ... showing actually the changelog as it is): every release, newest first, its highlights
in bold with their detail under them, one bullet each (beta 0.0.2: "The Courier
font is out of place. One big blob of text? We can do better than that please.")."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import changelog, planned
from . import messagebox
from .welcome import lines_box
from .widgets import centre_over, px

#: What starts each detail line.
BULLET = "•"
PLANNED_TITLE = "Planned Features"
#: The text's width in characters: lines a reader's eye can follow, however wide the window.
WIDTH = 96


class ChangelogPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        ttk.Label(self, text="Changelog", font=app.f["title"]).pack(anchor="w")
        # what is planned next, in a window of its own; packed first at the bottom so the
        # text above it never squeezes it out
        self.planned_btn = ttk.Button(self, text=PLANNED_TITLE,
                                      command=lambda: planned_window(app))
        self.planned_btn.pack(side="bottom", anchor="w", pady=(6, 0))
        ttk.Label(self, text="What changed in each release, the newest first.",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 6))
        box = ttk.Frame(self)
        box.pack(anchor="w", fill="y", expand=True)
        bar = ttk.Scrollbar(box, orient="vertical")
        bar.pack(side="right", fill="y")
        # the app's own font: a Text not given one writes in Courier
        self.text = tk.Text(box, wrap="word", width=WIDTH, relief="flat", borderwidth=0,
                            cursor="arrow", font="TkDefaultFont", padx=px(self, 4),
                            pady=px(self, 2), yscrollcommand=bar.set, highlightthickness=0)
        paint = getattr(app, "paint", None)
        if paint is not None:                           # its colours follow the look
            paint(self.text, background="bg", foreground="fg")
        self.text.pack(side="left", fill="y")
        bar.configure(command=self.text.yview)
        self.fill()

    def fill(self) -> None:
        """Every release: its heading, each highlight in bold, and under it each detail a
        bullet of its own, its lines indented after the bullet."""
        text, f = self.text, self.app.f
        text.configure(state="normal")
        text.delete("1.0", "end")
        indent, hang = px(self, 14), px(self, 30)
        text.tag_configure("h", font=f["h2"], spacing1=px(self, 18), spacing3=px(self, 2))
        text.tag_configure("first", spacing1=px(self, 4))
        text.tag_configure("b", font=f["bold"], spacing1=px(self, 10), spacing3=px(self, 2))
        text.tag_configure("d", lmargin1=indent, lmargin2=hang, tabs=(hang,),
                           spacing1=px(self, 3))
        for n, release in enumerate(changelog.releases()):
            text.insert("end", changelog.heading(release) + "\n", ("h", "first") if n == 0
                        else ("h",))
            for item in release.highlights:
                text.insert("end", item.text.replace("`", "") + "\n", "b")
                for paragraph in item.detail:
                    text.insert("end", f"{BULLET}\t{paragraph.replace('`', '')}\n", "d")
        text.configure(state="disabled")

    def on_snapshot(self, snap) -> None:
        """A read changes nothing here."""


def planned_window(app) -> tk.Toplevel:
    """Planned Features: a bold heading, then one short bullet each (selectable, to copy), and
    Close; Enter and Escape close it too. The window, shown over the main one."""
    win = tk.Toplevel(app)
    win.title(messagebox.window_title(PLANNED_TITLE))
    win.resizable(False, False)
    p = getattr(app, "p", {})
    if p.get("bg"):
        win.configure(background=p["bg"])
    if app.winfo_viewable():
        win.transient(app)
    frm = ttk.Frame(win, padding=(18, 14, 18, 12))
    frm.pack(fill="both", expand=True)
    win.heading = messagebox.heading(frm, app, PLANNED_TITLE)
    win.words = lines_box(frm, app, [(f"{BULLET}  ", line) for line in planned.PLANNED],
                          px(win, 16), width=48)
    win.close = ttk.Button(frm, text="Close", style="Accent.TButton", command=win.destroy)
    win.close.pack(anchor="e", pady=(12, 0))
    for key in ("<Return>", "<KP_Enter>", "<Escape>"):
        win.bind(key, lambda e: win.destroy())
    centre_over(win, app)
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.close.focus_set()
    return win
