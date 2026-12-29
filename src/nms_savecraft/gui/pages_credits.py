"""The Credits page: who Savecraft thanks, last in the page list. A link
opens the browser when clicked; Savecraft itself never goes online for it."""
from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import ttk

from .widgets import px, wrap_to

#: The pages linked (checked 2026-11-24): NomNom's and the NMS Save Editor's real download
#: pages (links to the real Nomnom download page, and the real Goatfungus download
#: page), and glyphs.had.sh.
LINKS = [("Download NomNom", "https://github.com/zencq/nomnom/releases"),
         ("Download the NMS Save Editor", "https://github.com/goatfungus/NMSSaveEditor"),
         ("glyphs.had.sh", "https://glyphs.had.sh")]
_URL = dict(LINKS)

#: The GoodGuysFree YouTube channel and Discord server, linked at the very end.
YOUTUBE_URL = "https://www.youtube.com/@goodguysfree"
DISCORD_URL = "https://discord.gg/goodguysfree"

#: Who gave ideas for the first version (the Discord thread of 2026-11-23; the beta
#: testers Dimbulb, Rubberduck traveler and FoFE-GrumpyOldSloth, Sapper82nd; CamC27, a Mac
#: tester, by the name he chose, GGF 2026-12-24).
IDEAS = ("Ninja13268", "B_McLargeHuge", "Dimbulb", "Rubberduck traveler", "FoFE-GrumpyOldSloth",
         "Sapper82nd", "CamC27")

#: Who gave code or tools, by the names they go by (GGF 2026-12-29: never a real name): the
#: tester whose pull requests brought the end-to-end tests and the Mac fixes, and the YouTube
#: viewer who shared his terrain tool.
CONTRIBUTORS = (("Rubberduck traveler", "end-to-end tests, Mac fixes and test reports"),
                ("GDubAZ", "his terrain tool and its ideas"))

#: (heading, text, link texts), in the order shown.
CREDITS = [
    ("Hello Games", "Thank you for No Man's Sky, and for every free update since.", ()),
    ("NomNom, by zencq", "The most complete save editor for No Man's Sky, and the work that "
                         "showed what a save holds.", ("Download NomNom",)),
    ("NMS Save Editor, by goatfungus", "The save editor so many of us started with.",
     ("Download the NMS Save Editor",)),
    ("Had", "For glyphs.had.sh: portal glyphs and maps of every galaxy.", ("glyphs.had.sh",)),
    # "Beta testers & ideas" (was "Ideas for this first version")
    ("Beta testers & ideas", ", ".join(IDEAS) + ", and everyone in the Discord "
                                                        "thread. Thank you!", ()),
    ("Contributors", "; ".join(f"{who}: {what}" for who, what in CONTRIBUTORS)
     + ". Thank you!", ()),
]


class CreditsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.links: list[tk.Label] = []
        ttk.Label(self, text="Credits", font=app.f["title"]).pack(anchor="w")
        ttk.Label(self, text="NMS Savecraft is always free (GPLv3). It stands on the work of "
                             "others:", style="Muted.TLabel").pack(anchor="w", pady=(4, 6))
        for heading, text, links in CREDITS:
            self._entry(heading, text, [(t, _URL[t]) for t in links])
        end = [(t, u) for t, u in (("YouTube", YOUTUBE_URL), ("Discord", DISCORD_URL)) if u]
        self._entry("And you", "Thank you to my YouTube viewers, and to my Discord staff and "
                               "volunteers. - GoodGuysFree", end)

    def on_snapshot(self, snap) -> None:
        """A read changes nothing here."""

    def _entry(self, heading: str, text: str, links: list[tuple[str, str]]) -> None:
        box = ttk.Frame(self)
        box.pack(fill="x", pady=(10, 0))
        ttk.Label(box, text=heading, font=self.app.f["h2"]).pack(anchor="w")
        note = ttk.Label(box, text=text, justify="left")
        note.pack(anchor="w", fill="x")
        wrap_to(note, self, pad=px(self, 16))
        for label, url in links:
            self.links.append(self._link(box, label, url))

    def _link(self, master, label: str, url: str) -> tk.Label:
        """A link: the accent colour, a hand, the browser on a click (and nothing before)."""
        link = tk.Label(master, text=label, cursor="hand2")
        paint = getattr(self.app, "paint", None)
        if paint is not None:                           # its colours follow the look
            paint(link, foreground="accent", background="bg")
        link.pack(anchor="w")
        link.open = lambda u=url: webbrowser.open(u)
        link.bind("<Button-1>", lambda e: link.open())
        link.url = url
        return link
