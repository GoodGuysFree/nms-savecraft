"""A page's save list: its platforms and its order ("Add
checkboxes to show/hide steam / xbox / gog - i.e. filter"; "a checkbox to sort the save file
drop box by name"). Steam, Xbox and GOG ticks that show or hide a platform's saves, and Sort by
name; each page its own, kept for the next start ("Each page should have its own
stored state"; the settings' ``save_lists``, by page)."""
from __future__ import annotations

import dataclasses
import json
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .. import present
from .widgets import FlowBar

#: The platforms, in the order their ticks show.
PLATFORMS = ("steam", "xbox", "gog")


def name_of(s) -> str:
    """A save's name as a list sorts it: one with none as shown, "unnamed save"
    (6: it came before "All Parts Building")."""
    return s.member.save_name or "unnamed save"


def stored(app) -> dict:
    """Every page's kept state, {page: {"hidden": [platform, ...], "by_name": bool}}."""
    words = getattr(getattr(app, "settings", None), "save_lists", "") or ""
    try:
        held = json.loads(words) if words else {}
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


class SaveFilter:
    """One page's ticks: which platforms its save list shows, and whether by name."""

    def __init__(self, app, page: str, refill: Callable[[], None],
                 by_name_at_first: bool = False) -> None:
        """``page``: the key its state is kept under; ``refill``: lists its saves again.
        ``by_name_at_first``: Sort by name ticked when the page has no state kept yet, kept
        then as the page's own (else a "which save?" list's choice set it again
        at each start). A state kept in another shape counts as none (the window
        did not open)."""
        self.app, self.page, self.refill = app, page, refill
        state = stored(app).get(page)
        kept = isinstance(state, dict)
        state = state if kept else {}
        hidden = state.get("hidden")
        off = {p for p in hidden if p in PLATFORMS} if isinstance(hidden, list) else set()
        by_name = state.get("by_name")
        by_name = by_name if isinstance(by_name, bool) else bool(by_name_at_first)
        self.platforms = {p: tk.BooleanVar(app, value=p not in off) for p in PLATFORMS}
        self.by_name = tk.BooleanVar(app, value=by_name)
        self.by_name_box: ttk.Checkbutton | None = None
        if not kept and by_name_at_first:
            self._keep()

    def hidden(self) -> set[str]:
        return {p for p in PLATFORMS if not self.platforms[p].get()}

    def visible(self, items) -> list:
        """``items`` (each with a ``place``) without those of the platforms unticked."""
        off = self.hidden()
        return [s for s in items if present.platform_key(s.place) not in off]

    def shown(self, saves, name=name_of) -> list:
        """``saves`` without those of the platforms unticked, sorted by ``name`` when Sort by
        name is ticked, else in the order given."""
        out = self.visible(saves)
        if self.by_name.get():
            out.sort(key=lambda s: name(s).casefold())
        return out

    def changed(self) -> None:
        """A tick changed: kept for the next start, and the page's list again."""
        self._keep()
        self.refill()

    def _keep(self) -> None:
        """The ticks kept for the next start, the other pages' as they are."""
        settings = getattr(self.app, "settings", None)
        keep = getattr(self.app, "keep_settings", None)
        if settings is not None and keep is not None:
            held = stored(self.app)
            held[self.page] = {"hidden": sorted(self.hidden()), "by_name": self.by_name.get()}
            keep(dataclasses.replace(settings, save_lists=json.dumps(held, sort_keys=True)))

    def reveal(self, place) -> bool:
        """A jump to a save of a platform this page hides ticks it again, as Assets does
        ("That save is not on this machine now"). True when it
        did (the list was filled again)."""
        key = present.platform_key(place)
        if key not in self.hidden():
            return False
        self.platforms[key].set(True)
        self.changed()
        return True

    def bar(self, parent, sort: bool = True) -> FlowBar:
        """The ticks, in a bar for ``parent`` to place, laid out in rows as wide as it (none
        cut off in a narrow pane): Steam, Xbox, GOG and (``sort``) Sort by name."""
        frame = FlowBar(parent)
        follow = getattr(self.app, "follow_platform", None)
        for n, p in enumerate(PLATFORMS):
            box = ttk.Checkbutton(frame, text=present.PLATFORM_NAMES[p],
                                  variable=self.platforms[p], command=self.changed)
            frame.add(box, group=n == 0)
            if follow is not None:      # greyed while no save of that platform is here
                follow(box, p)
        if sort:
            self.by_name_box = ttk.Checkbutton(frame, text="Sort by name", variable=self.by_name,
                                               command=self.changed)
            frame.add(self.by_name_box, group=True)
        frame.by_name_box = self.by_name_box
        frame.after_idle(frame.lay_out)
        return frame
