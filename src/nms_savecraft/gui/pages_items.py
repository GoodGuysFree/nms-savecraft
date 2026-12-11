"""The Find items page: "where is my stack of Oxygen?" across every inventory of every save,
with the game's icons (U2) and amounts against their limit (U6). A button, a double-click and
a right-click jump to the inventory holding the stack (U4). Rewards and in-play unlocks whose
names match are listed under the stacks; opening one shows it on the Unlocks page, to unlock
it."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import items, present, rewards
from . import actions, listmenus
from .waiting import wait_cursor, waits
from .widgets import (MARK_RISK, MARK_WIDTH, OTHER_CONTEXT, cell_tips, follows_sorting,
                      make_sortable, px, scrolled_tree)

#: The asset kinds that own inventories, by the owner name the inventory reader gives them.
_OWNER_KINDS = {"ship": ("ship", "corvette"), "multitool": ("multitool",), "exocraft": ("exocraft",)}
LIMIT = 2000                            # rows shown at most; a narrower search finds the rest
#: The status bar's words while a search runs.
SEARCHING = "Searching every save..."
#: What a change asked for during a search is told (it said "A change is
#: being written").
STILL_SEARCHING = "Savecraft is searching your saves; try again when it is done."


def egg_shown(snap, stack, item=None):
    """The item ``stack`` holds as the game draws it: an egg's item (``EGG<n>``) with the icon
    of its egg's creature, as the Inventories page draws it (on Find items
    and Storage too); any other stack's ``item`` as given."""
    from .. import copies
    data = getattr(snap, "data", None)
    n = copies.egg_number(stack.item)
    if data is None or n is None:
        return item
    egg = next((c for c in snap.index.copies
                if c.place == stack.place and c.load != "other" and c.asset.kind == "egg"
                and c.asset.context == stack.context and c.asset.index == n - 1), None)
    return data.egg_item(stack.item, egg.asset.model if egg is not None else None) or item


def owner_names(snap) -> dict:
    """(place, context, owner, index) -> the owner's shown name, for the inventory column."""
    out = {}
    for c in snap.index.copies:
        for owner, kinds in _OWNER_KINDS.items():
            if c.asset.kind in kinds:
                out[(c.place, c.asset.context, owner, c.asset.index)] = present.shown_name(c, snap.data)
    return out


def chest_names(snap) -> dict:
    """(place, context, field) -> a storage container's own name, for the inventory column
    (show the names everywhere); only those named."""
    out = {}
    for s in getattr(getattr(snap, "live", None), "saves", ()):
        for key, name in (getattr(s.facts, "chests", None) or {}).items():
            context, _bar, field = key.partition("|")
            out[(s.place, context, field)] = name
    return out


def matches(query: str, snap) -> list[tuple[items.Stack, object]]:
    """items.find, or a match on the id alone when there is no game data."""
    if snap.data is not None:
        return items.find(query, snap.found, snap.data)
    wanted = query.strip().casefold()
    return [(s, None) for s in snap.found.stacks if wanted and wanted in s.item.casefold()]


def search(query: str, snap, known: list | None) -> tuple[list, list | None]:
    """What a search finds, off the window's thread (no Tk here): the stacks matching, and
    every reward and in-play unlock the game data names (``known``: as listed before; None:
    listed now)."""
    found = matches(query, snap)
    if known is None and query.strip() and snap.data is not None:
        known = rewards.rewards_of(snap.data, None, None)
    return found, known


def named(known: list | None, query: str) -> list:
    """The unlocks of ``known`` whose name holds ``query``."""
    wanted = query.strip().casefold()
    return [r for r in known or () if wanted and wanted in r.name.casefold()]


class ItemsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.query = tk.StringVar()
        self.ran = ""                               # the search the list shows
        self.rows: dict[str, items.Stack] = {}
        self.unlock_rows: dict[str, rewards.Reward] = {}   # the unlocks listed, by row
        self._unlocks: list[rewards.Reward] | None = None  # every one the game data names
        self._searching = self._again = False       # a search runs; another asked meanwhile
        self._build()

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Find items", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   every stack in every inventory of every save",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        bar = ttk.Frame(self, padding=(0, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Item").pack(side="left")
        entry = self.search_box = ttk.Entry(bar, textvariable=self.query, width=34)
        entry.pack(side="left", padx=(4, 8))
        entry.bind("<Return>", lambda e: self._enter())
        entry.bind("<KP_Enter>", lambda e: self._enter())
        entry.bind("<Escape>", lambda e: self.clear_search())
        # greyed while the box is empty; Enter in the box searches too (a tester found the box
        # unresponsive: "Add a 'Search' button, but also
        # accept 'Enter'. The search button on the right of the text box is greyed out when
        # the box is empty.")
        self.search_btn = ttk.Button(bar, text="Search", style="Accent.TButton",
                                     command=self._enter)
        self.search_btn.pack(side="left")
        # the box and the list emptied at once (a tester, 2026-12-05: "The find
        # items tab could use a clear search button"); greyed while there is nothing to clear
        self.clear_btn = ttk.Button(bar, text="Clear search", command=self.clear_search)
        self.clear_btn.pack(side="left", padx=(6, 0))
        self.query.trace_add("write", lambda *_a: self._box_buttons())
        self._box_buttons()
        self.go = ttk.Button(bar, text="Show in its inventory", command=self._open)
        self.go.pack(side="left", padx=(14, 0))
        # with the page's own buttons, not in the top bar
        clear_sort = ttk.Button(bar, text="Clear sort", command=self.app.clear_sort)
        clear_sort.pack(side="right")       # on the right, as on every page
        cols = [("name", "Item", 200), ("loads", "(!)", 70), ("amount", "Amount", 110),
                ("where", "Inventory", 230),
                ("save", "Save", 230), ("platform", "Platform", 70)]
        frame, self.tree = scrolled_tree(self, cols, show_tree=True, height=14, style="Icon.Treeview",
                                         floors={"loads": MARK_WIDTH})
        frame.pack(fill="both", expand=True)
        make_sortable(self.tree)
        follows_sorting(clear_sort, self.tree)
        self.app.paint_tag(self.tree, OTHER_CONTEXT, background="other_context")
        self.app.paint_tag(self.tree, MARK_RISK, foreground="mark_risk")
        cell_tips(self.tree, "loads", self._mark_tip)
        self.tree.bind("<Double-1>", lambda e: self._open())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._name_go(), add="+")
        listmenus.on_right(self.tree, self.row_menu)        # its button
        self.count = ttk.Label(self, style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(4, 0))
        self._name_go()

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        self._owners = owner_names(snap)
        self._chests = chest_names(snap)
        self._unlocks = None                # the game data may be new: listed again
        if self.query.get().strip():
            # found again at once when in view, else when next shown (responsiveness)
            if self.app.current == "items":
                self.run()
            else:
                self._stale = True

    def on_show(self) -> None:
        if getattr(self, "_stale", False):
            self._stale = False
            if self.query.get().strip():
                self.run()

    def search(self, query: str) -> None:
        self.query.set(query)
        self.run()

    def clear_search(self) -> None:
        """Clear search (and Escape in the box): the box and the list empty, the keyboard in
        the box for the next search; a step Back returns from."""
        if not self.query.get() and not self.ran:
            return
        if self.ran.strip():
            self.app.step()
        self.query.set("")
        self.run()

    def _box_buttons(self) -> None:
        """Search greyed while the box is empty, Clear search while there is nothing to clear."""
        self.search_btn.state(["!disabled"] if self.query.get().strip() else ["disabled"])
        self.clear_btn.state(["!disabled"] if self.query.get() or self.ran else ["disabled"])

    def _enter(self) -> None:
        """Find, as asked in the box: another search is a step Back returns from."""
        if self.query.get().strip() != self.ran.strip():
            self.app.step()
        self.run()

    def view(self) -> tuple:
        """What Back returns to: the search shown and its rows chosen."""
        return self.ran, tuple(self.tree.selection())

    def restore(self, view: tuple) -> None:
        query, chosen = view
        self.query.set(query)
        self.run()
        kept = [iid for iid in chosen if self.tree.exists(iid)]
        if kept:
            self.tree.selection_set(kept)
            self.tree.see(kept[0])

    @waits                               # every stack of every save looked through
    def run(self) -> None:
        if self._searching:             # Enter again, or a new read, while it searches: once
            self._again = True          # it is done
            return
        self._again = False
        self.ran = query = self.query.get()
        self._box_buttons()
        chosen = self.tree.selection()
        keep = self.rows.get(chosen[0]) if chosen else None
        keep = None if keep is None else (keep.place, keep.context, keep.owner, keep.index,
                                          keep.field, keep.number)
        self.tree.delete(*self.tree.get_children())
        self.rows, self.unlock_rows = {}, {}
        snap = self.snap
        if snap is None or not query.strip():
            self.count.configure(text="")
            self._name_go()
            return
        # looked for off the window's thread, the status bar saying so and its bar moving
        # meanwhile (a busy sign while it searches)
        known = self._unlocks
        self._searching = True
        try:
            found, known = actions.busy(self.app, SEARCHING, lambda: search(query, snap, known),
                                        why=STILL_SEARCHING)
        finally:
            self._searching = False
        if self.snap is snap:
            self._unlocks = known
        active = snap.active_contexts()
        for n, (stack, item) in enumerate(found[:LIMIT]):
            owner = self._owners.get((stack.place, stack.context, stack.owner, stack.index), "")
            where = present.inventory_label(
                stack.owner, stack.field, owner,
                chest_name=self._chests.get((stack.place, stack.context, stack.field)))
            if stack.context == "expedition":
                where += " (expedition)"
            item = egg_shown(snap, stack, item)         # an egg's item: its egg's icon
            image = self.app.icon(item.icon if item is not None else None, px(self, 40)) or ""
            other = active.get(stack.place) not in (None, stack.context)
            mark = snap.mark(stack.place, stack.context)
            tags = (OTHER_CONTEXT,) if other else ()
            if mark is not None and stack.context == "expedition":
                tags += (MARK_RISK,)
            iid = self.tree.insert("", "end", iid=f"s{n}", image=image, values=(
                item.name if item is not None else present.item_label(stack.item),
                mark.text if mark is not None else "",
                present.amount_text(stack.amount, stack.max_amount)
                if present.shows_amount(stack.kind, item) else "", where,
                snap.save_label(stack.place, stack.save_name),
                present.platform_name(stack.place)), tags=tags)
            self.rows[iid] = stack
            if keep == (stack.place, stack.context, stack.owner, stack.index, stack.field,
                        stack.number):
                self.tree.selection_set(iid)
        self.tree.sorter.again()                # sorted as it was, then
        kept = self.tree.selection()            # the kept row in view where it is now
        if kept:
            self.tree.see(kept[0])
        more = f" (the first {LIMIT:,} shown)" if len(found) > LIMIT else ""
        unlocks = named(known, query)
        for n, r in enumerate(unlocks):
            iid = self.tree.insert("", "end", iid=f"u{n}", values=(
                r.name, "", "", f"Unlock: {rewards.kind_title(r.kind)}", "", ""))
            self.unlock_rows[iid] = r
        also = (f", {len(unlocks):,} unlock{'s' if len(unlocks) != 1 else ''} (open one to "
                f"unlock it)" if unlocks else "")
        self.count.configure(text=f"{len(found):,} stacks found{more}{also}")
        self._name_go()
        if self._again:                 # asked while it searched: as the box and saves are now
            self.run()

    def _name_go(self) -> None:
        """The button says where it goes: an unlock's to the Unlocks page; greyed with no row
        chosen, where it went nowhere (check if there are other buttons that
        need to be greyed out depending on the situation)."""
        sel = self.tree.selection()
        unlock = bool(sel) and sel[0] in self.unlock_rows
        self.go.configure(text="Show on the Unlocks page" if unlock else "Show in its inventory")
        row = bool(sel) and (sel[0] in self.rows or unlock)
        self.go.state(["!disabled"] if row else ["disabled"])

    def matching_unlocks(self, query: str) -> list:
        """Every reward and in-play unlock whose name holds ``query``."""
        if not query.strip() or self.snap is None or self.snap.data is None:
            return []
        if self._unlocks is None:
            self._unlocks = rewards.rewards_of(self.snap.data, None, None)
        return named(self._unlocks, query)

    def _mark_tip(self, iid: str) -> str:
        stack = self.rows.get(iid)
        mark = self.snap.mark(stack.place, stack.context) if stack is not None else None
        return mark.tooltip() if mark is not None else ""

    def row_menu(self, iid: str) -> tk.Menu | None:
        """The menu of row ``iid``: where the button goes, for that row."""
        if iid not in self.rows and iid not in self.unlock_rows:
            return None
        listmenus.pick(self.tree, iid)
        menu = listmenus.menu_of(self.tree)
        menu.add_command(label="Show on the Unlocks page" if iid in self.unlock_rows
                         else "Show in its inventory", command=lambda: self._open_row(iid))
        return menu

    def _open(self) -> None:
        sel = self.tree.selection()
        if sel:
            self._open_row(sel[0])

    def _open_row(self, iid: str) -> None:
        unlock = self.unlock_rows.get(iid)
        if unlock is not None:              # to the Unlocks page, chosen there
            self.app.step()
            self.app.show("rewards").show_reward(unlock.kind, unlock.id)
            return
        stack = self.rows.get(iid)
        if stack is not None:
            self.app.open_inventory(stack.place, stack.context, stack.owner, stack.index,
                                    stack.field, stack.x, stack.y)
