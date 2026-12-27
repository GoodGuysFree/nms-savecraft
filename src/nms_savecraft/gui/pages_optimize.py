"""The Optimize page: what fills a save, and what can go. A save's size as a bar of blocks
(point at one for its name and size), then a table of what can be looked at or freed: base
parts against the game's limit (with the claimed space stations, and how the game frees a
station's parts), duplicate base parts, an ended expedition part, and the corvette workshop's
drafts and unused designs (on the Ship slots page). Every change is held as any other: nothing
is written until Apply All Changes, and each can be undone on the Changes page."""
from __future__ import annotations

import logging
import os
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import construction, edits, optimize, writer
from . import actions, itemactions, messagebox, savelist
from .scrolling import Scrolled
from .widgets import follow_save, place_tip, px, scrolled_tree, wrap_to

log = logging.getLogger(__name__)

#: The blocks' colours, by group, darkest first (fixed: they read on light and dark alike).
COLOURS = {optimize.MAIN: ("#1f5fa8", "#3f7fc8", "#5f9fe0", "#7fb5ea", "#9fc5ee", "#bcd6f2"),
           optimize.EXPEDITION: ("#a35200", "#c88a4a", "#ddb07f"),
           optimize.DISCOVERIES: ("#7b3fb5",),
           optimize.REST: ("#8a8a8a",)}
#: Block words drawn dark (on a light block).
DARK_TEXT = frozenset({"#9fc5ee", "#bcd6f2", "#ddb07f"})
#: The bar's height and the meter's size, at 96 dpi.
BAR_HEIGHT, METER_WIDTH, METER_HEIGHT = 30, 180, 14
GAME_RUNS = "Close No Man's Sky to change anything."
NO_SAVE = "No save is here."
#: The table's rows, by key: (Item, What to know when there is nothing to say).
ITEMS = (("parts", "Base parts"), ("stations", "Claimed space stations"),
         ("duplicates", "Duplicate base parts"), ("expedition", "Expedition part (ended)"),
         ("workshop", "Workshop drafts and unused designs"))
REMOVE_DUPLICATES = "Remove duplicates"
REMOVE_EXPEDITION = "Remove expedition part..."
GO_THERE = "Open Ship slots"
#: Each item's tooltip, in words for a player who does not know how the game keeps a save.
ITEM_TIPS = {
    "parts": "Every part you build counts toward a limit the game sets for each save: walls, "
             "floors, machines and decorations, in your bases, on your freighter, in your "
             "corvettes and in the space stations you claimed. At 21,000 you can't build any "
             "more.",
    "stations": "Space stations you claimed for your alliance. Their parts count toward the "
                "same limit as your bases.",
    "duplicates": "A part placed twice in exactly the same spot, so you see only one. The "
                  "copy you can't see still counts toward the parts limit.",
    "expedition": "A save that played an expedition keeps that expedition's whole world "
                  "after it ends: its ships, bases and the other players' bases you visited "
                  "there. You can no longer play it, but it still takes room in the save.",
    "workshop": "A corvette you started at the corvette workshop but did not finish (a "
                "draft), and corvette designs no ship uses any more. A draft's parts count "
                "toward the parts limit.",
}
NOTHING = "none found"


class Result:
    """What the page shows of one save, worked out away from the window."""

    def __init__(self, root: dict, file_size: int | None):
        self.total, self.blocks = optimize.sizes(root)
        self.file_size = file_size
        self.context = optimize.loaded(root)
        self.parts = construction.totals(root).get(self.context, 0)
        self.stations = optimize.stations(root, self.context)
        self.duplicates = optimize.duplicates(root, self.context)
        self.expedition = optimize.expedition(root)
        self.drafts, self.unused = optimize.workshop(root, self.context)

    @property
    def duplicate_count(self) -> int:
        return sum(len(d.objects) for d in self.duplicates)


def _file_size(s) -> int | None:
    path = getattr(getattr(s, "member", None), "data_path", None)
    try:
        return os.path.getsize(path) if path else None
    except OSError:
        return None


class OptimizePage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.shown = None                   # the save shown (what Back returns to)
        self.result: Result | None = None
        self._read_key: tuple | None = None
        self._tip: tk.Toplevel | None = None
        self._block_at: dict[int, optimize.Block] = {}
        self.buttons: dict[str, ttk.Button] = {}
        self.now: dict[str, ttk.Label] = {}
        self.know: dict[str, ttk.Label] = {}
        self._build()

    # --- the layout -----------------------------------------------------------------------

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Optimize", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   what fills each save, and what can go",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=48)
        self.save_box.pack(side="left", padx=(4, 12))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        # its save list's platforms and order, its own (each page keeps its own state)
        self.filter = savelist.SaveFilter(self.app, "optimize", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        view = Scrolled(self, self.app)
        view.pack(fill="both", expand=True)
        body = view.inner
        self.body = body
        # the size: a bar of blocks, its legend under it
        line = ttk.Frame(body)
        line.pack(fill="x", pady=(4, 2))
        self.size_title = ttk.Label(line, font=self.app.f["bold"])
        self.size_title.pack(side="left")
        self.size_note = ttk.Label(line, style="Muted.TLabel")
        self.size_note.pack(side="left", padx=(10, 0))
        self.bar = self.app.paint(tk.Canvas(body, height=px(self, BAR_HEIGHT),
                                            highlightthickness=0), background="bg")
        self.bar.pack(fill="x", padx=(0, 12))
        self.bar.bind("<Configure>", lambda e: self._draw_bar())
        self.bar.bind("<Motion>", self._bar_motion)
        self.bar.bind("<Leave>", lambda e: self._hide_tip())
        self.legend = ttk.Frame(body)
        self.legend.pack(fill="x", pady=(4, 12))
        # the table: Item | Now | What to know | its button
        table = ttk.Frame(body)
        table.pack(fill="x", padx=(0, 12))
        table.columnconfigure(2, weight=1)
        for col, words in enumerate(("Item", "Now", "What to know")):
            ttk.Label(table, text=words, font=self.app.f["bold"]).grid(
                row=0, column=col, sticky="w", padx=(0, 16), pady=(0, 4))
        ttk.Separator(table).grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 4))
        for n, (key, item) in enumerate(ITEMS):
            row = 2 + 2 * n
            label = ttk.Label(table, text=item)
            label.grid(row=row, column=0, sticky="nw", padx=(0, 16), pady=4)
            itemactions.tip(label, ITEM_TIPS[key])
            cell = ttk.Frame(table)
            cell.grid(row=row, column=1, sticky="nw", padx=(0, 16), pady=4)
            if key == "parts":
                self.meter = self.app.paint(tk.Canvas(cell, width=px(self, METER_WIDTH),
                                                      height=px(self, METER_HEIGHT),
                                                      highlightthickness=0), background="bg")
                self.meter.pack(side="left", padx=(0, 8))
            self.now[key] = ttk.Label(cell)
            self.now[key].pack(side="left")
            self.know[key] = ttk.Label(table, style="Muted.TLabel", justify="left")
            self.know[key].grid(row=row, column=2, sticky="nw", padx=(0, 16), pady=4)
            wrap_to(self.know[key], table, pad=px(self, 560), floor=px(self, 220))
            words, command = {"duplicates": (REMOVE_DUPLICATES, self.remove_duplicates),
                              "expedition": (REMOVE_EXPEDITION, self.remove_expedition),
                              "workshop": (GO_THERE, self.go_to_workshop)}.get(key, ("", None))
            if command is not None:
                b = ttk.Button(table, text=words, command=command)
                b.grid(row=row, column=3, sticky="ne", pady=2)
                self.buttons[key] = b
            if key != ITEMS[-1][0]:
                ttk.Separator(table).grid(row=row + 1, column=0, columnspan=4, sticky="ew")
        # the claimed stations, each with its parts
        self.stations_head = ttk.Label(body, text="Claimed space stations",
                                       font=self.app.f["bold"])
        self.stations_head.pack(anchor="w", pady=(14, 2))
        self.station_hint = ttk.Label(body, text=optimize.STATION_HINT, style="Muted.TLabel",
                                      justify="left")
        self.station_hint.pack(anchor="w", fill="x")
        wrap_to(self.station_hint, body, pad=px(self, 30))
        frame, self.station_tree = scrolled_tree(
            body, [("name", "Station", 320), ("parts", "Parts", 90)], height=4)
        frame.pack(anchor="w", pady=(4, 0))
        self.station_tree.column("parts", anchor="e")
        self.note = ttk.Label(body, style="Muted.TLabel", justify="left")
        self.note.pack(anchor="w", pady=(10, 0))
        wrap_to(self.note, body, pad=px(self, 30))
        self._fill()

    # --- the save ---------------------------------------------------------------------------

    def _refill_saves(self) -> None:
        if self.snap is not None:
            self.on_snapshot(self.snap)

    def on_snapshot(self, snap) -> None:
        self.snap = snap
        keep = self.chosen()
        self.saves = self.filter.shown(snap.live.saves)
        self.save_box.configure(values=[snap.picker_label_of(s) for s in self.saves])
        at = next((i for i, s in enumerate(self.saves) if keep is not None and s.place == keep), 0)
        if self.saves:
            self.save_box.current(at)
        else:
            self.save_box.set("")
        follow_save(self.app, self.saves, self.save_box, self.chosen(),
                    in_view=self.app.current == "optimize")
        if self.winfo_ismapped():
            self.read()

    def on_show(self) -> None:
        follow_save(self.app, self.saves, self.save_box, self.chosen())
        self.read()

    def on_held(self) -> None:
        if self.winfo_ismapped():
            self.read()

    def on_read_only(self) -> None:
        self._states()

    def on_theme(self) -> None:
        self._draw_bar()
        self._draw_meter()

    def _picked(self) -> None:
        if actions.after_write(self.app, self._picked):
            return                      # read once the change being written ends
        if self.chosen() != self.shown and self.shown is not None:
            self.app.step()                 # another save is a step Back returns from
        self.app.pick_save(self.chosen())
        self.read()

    def view(self) -> tuple:
        """What Back returns to: the save shown."""
        return (self.shown,)

    def restore(self, view: tuple) -> None:
        (place,) = view
        at = next((i for i, s in enumerate(self.saves) if s.place == place), None)
        if at is None:
            return
        self.save_box.current(at)
        self.app.pick_save(place)
        self.read()

    def chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    def _chosen_save(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i] if 0 <= i < len(self.saves) else None

    def _key(self) -> tuple:
        held = getattr(self.app, "held", None)
        return (self.chosen(), id(self.snap), tuple(id(c) for c in getattr(held, "changes", ())
                                                     or ()))

    def read(self, again: bool = False) -> None:
        """The chosen save, as held (with its changes not applied yet), worked out once until
        it or its held changes change."""
        key = self._key()
        if not again and key == self._read_key:
            self._states()
            return
        place, store, s = self.chosen(), self.app.held, self._chosen_save()
        self.shown = place
        self._read_key = key
        if place is None:
            self.result = None
            self._fill(NO_SAVE)
            return
        size = _file_size(s)
        try:
            self.result = actions.busy(self.app, "Reading the save...",
                                       lambda: Result(writer.root_seen(store, place), size))
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            log.warning("optimize: the save could not be read: %s", type(exc).__name__)
            self.result = None
            self._fill(f"That save cannot be read now: {actions.why(exc)}")
            return
        self._fill()

    # --- what is shown ----------------------------------------------------------------------

    def _fill(self, note: str = "") -> None:
        r = self.result
        self.note.configure(text=note)
        if r is None:
            self.size_title.configure(text="Size")
            self.size_note.configure(text="")
            for key, _item in ITEMS:
                self.now[key].configure(text="")
                self.know[key].configure(text="")
            self.station_tree.delete(*self.station_tree.get_children())
            self._draw_bar()
            self._draw_meter()
            self._fill_legend()
            self._states()
            return
        self.size_title.configure(text=f"Size: {optimize.mb(r.total)}")
        on_disk = f" (the file on disk: {optimize.mb(r.file_size)})" if r.file_size else ""
        self.size_note.configure(text=f"what takes the room in this save{on_disk}")
        parts_now = f"{r.parts:,} / {construction.LIMIT:,}"
        self.now["parts"].configure(text=parts_now, style=(
            "Danger.TLabel" if r.parts >= construction.LIMIT else "TLabel"))
        left = construction.parts_left(r.parts)
        game = "the expedition" if r.context == "expedition" else "the main game"
        self.know["parts"].configure(text=(
            f"Full: the game won't let you build any more parts in {game}."
            if not left else f"You can build {left:,} more parts in {game}. Parts count in "
                             f"{construction.WHAT_COUNTS}."))
        station_parts = sum(s.parts for s in r.stations)
        self.now["stations"].configure(text=(
            f"{len(r.stations)} ({station_parts:,} parts)" if r.stations else "0"))
        self.know["stations"].configure(text=(
            optimize.STATION_HINT + " Savecraft never removes a station."
            if r.stations else NOTHING))
        dups = r.duplicate_count
        self.now["duplicates"].configure(text=f"{dups:,}")
        where = ", ".join(f"{d.name} {len(d.objects):,}" for d in r.duplicates)
        self.know["duplicates"].configure(text=(
            f"Parts placed twice in exactly the same spot, so you see only one ({where}). "
            f"Removing the hidden copies changes nothing you can see, and frees their room in "
            f"the parts limit."
            if dups else NOTHING))
        self.buttons["duplicates"].configure(
            text=f"Remove {dups:,} duplicate{'s' if dups != 1 else ''}" if dups
            else REMOVE_DUPLICATES)
        e = r.expedition
        self.now["expedition"].configure(text=optimize.mb(e.size) if e is not None else "none")
        if e is None:
            self.know["expedition"].configure(text="This save keeps no expedition.")
        else:
            held = optimize.assets_words(e.assets)
            self.know["expedition"].configure(text=(
                (f"It still holds {held}." if held else "It holds no ships, multi-tools, "
                                                        "companions, frigates, bases or "
                                                        "storage.")
                + ("" if e.removable else f" {e.why}")))
        self.now["workshop"].configure(text=f"{r.drafts} draft{'s' if r.drafts != 1 else ''}, "
                                            f"{r.unused} unused")
        self.know["workshop"].configure(text=(
            "To clear them, open the Ship slots page: Clear draft... is there, and the designs "
            "no ship uses are listed on its right. A draft's parts count toward the parts limit; "
            f"in the game, {construction.DRAFT_NOTE}."))
        tree = self.station_tree
        tree.delete(*tree.get_children())
        for s in r.stations:
            tree.insert("", "end", values=(s.name, f"{s.parts:,}"))
        self._draw_bar()
        self._draw_meter()
        self._fill_legend()
        self._states()

    def _whys(self) -> dict[str, str]:
        """Why each button is greyed ("" when it is not)."""
        r = self.result
        if r is None:
            return {key: NO_SAVE for key in self.buttons}
        out = {"workshop": ""}
        changing = GAME_RUNS if self.app.read_only else ""
        out["duplicates"] = changing or ("" if r.duplicate_count else
                                         "This save has no duplicate base parts.")
        e = r.expedition
        out["expedition"] = changing or ("This save keeps no expedition part." if e is None
                                         else e.why)
        return out

    def _states(self) -> None:
        for key, why in self._whys().items():
            b = self.buttons.get(key)
            if b is None:
                continue
            b.state(["disabled"] if why else ["!disabled"])
            itemactions.tip(b, why)

    def _colours(self) -> dict[str, str]:
        """Each block's colour, by its key."""
        out: dict[str, str] = {}
        seen: dict[str, int] = {}
        for b in self.result.blocks if self.result is not None else ():
            shades = COLOURS[b.group]
            n = seen.get(b.group, 0)
            seen[b.group] = n + 1
            out[b.key] = shades[min(n, len(shades) - 1)]
        return out

    def _draw_bar(self) -> None:
        c = self.bar
        c.delete("all")
        self._block_at = {}
        r = self.result
        width = max(1, c.winfo_width())
        height = px(self, BAR_HEIGHT)
        if r is None or not r.total:
            c.create_rectangle(0, 0, width - 1, height - 1, outline=self.app.p["border"])
            return
        colours = self._colours()
        x = 0.0
        for b in r.blocks:
            w = width * b.size / r.total
            colour = colours[b.key]
            item = c.create_rectangle(x, 0, x + w, height, fill=colour, outline=colour)
            self._block_at[item] = b
            words = f"{b.words} {optimize.mb(b.size).replace(' MB', '')}"
            short = optimize.mb(b.size).replace(" MB", "")
            fg = "#1a1a1a" if colour in DARK_TEXT else "#ffffff"
            font = self.app.f["small"]
            for text in (words, short):
                if font.measure(text) + px(self, 8) <= w:
                    label = c.create_text(x + w / 2, height / 2, text=text, fill=fg, font=font)
                    self._block_at[label] = b
                    break
            x += w

    def _fill_legend(self) -> None:
        for w in self.legend.winfo_children():
            w.destroy()
        r = self.result
        if r is None:
            return
        groups = optimize.group_sizes(r.blocks)
        for group, size in groups.items():
            swatch = tk.Frame(self.legend, width=px(self, 12), height=px(self, 12),
                              background=COLOURS[group][0])
            swatch.pack(side="left", padx=(0, 4))
            words = optimize.GROUP_WORDS[group]
            if group == optimize.EXPEDITION and r.expedition is not None \
                    and r.expedition.removable:
                words += " (ended)"
            ttk.Label(self.legend, text=f"{words} {optimize.mb(size)}",
                      style="Muted.TLabel").pack(side="left", padx=(0, 14))
        ttk.Label(self.legend, text="(point at a block to see what it is)",
                  style="Muted.TLabel").pack(side="left")

    def block_under(self, x: int, y: int) -> optimize.Block | None:
        """The block of the bar at ``x``, ``y`` (the bar's own pixels), None for none."""
        for item in reversed(self.bar.find_overlapping(x, y, x, y)):
            if item in self._block_at:
                return self._block_at[item]
        return None

    def block_tip(self, b: optimize.Block) -> str:
        share = 100 * b.size / self.result.total if self.result and self.result.total else 0
        return f"{b.words}: {optimize.mb(b.size)} ({share:.0f}% of the save)"

    def _bar_motion(self, event) -> None:
        b = self.block_under(event.x, event.y)
        if b is None:
            self._hide_tip()
            return
        text = self.block_tip(b)
        if self._tip is not None and getattr(self._tip, "text", "") == text:
            place_tip(self._tip, event.x_root, event.y_root)
            return
        self._hide_tip()
        win = tk.Toplevel(self.bar)
        win.wm_overrideredirect(True)
        ttk.Label(win, text=text, padding=6, relief="solid").pack()
        place_tip(win, event.x_root, event.y_root)
        win.text = text
        self._tip = win

    def _hide_tip(self) -> None:
        win, self._tip = self._tip, None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

    def _draw_meter(self) -> None:
        c = self.meter
        c.delete("all")
        w, h = px(self, METER_WIDTH), px(self, METER_HEIGHT)
        r = self.result
        c.create_rectangle(0, 0, w - 1, h - 1, outline=self.app.p["border"],
                           fill=self.app.p["field"])
        if r is None:
            return
        top = construction.LIMIT * 1.05          # room past the line to show a save over it
        fraction = r.parts / construction.LIMIT
        colour = self.app.p["danger"] if fraction >= 1 else (
            self.app.p["warn"] if fraction >= 0.9 else self.app.p["ok"])
        c.create_rectangle(1, 1, max(1, min(w - 2, (w - 2) * r.parts / top)), h - 2,
                           fill=colour, outline=colour)
        gate = (w - 2) * construction.LIMIT / top
        c.create_line(gate, 0, gate, h, fill=self.app.p["fg"], width=2)

    # --- the actions ------------------------------------------------------------------------

    def remove_duplicates(self) -> None:
        """Remove every later copy of a part sitting exactly on another, held as a change
        (asked first)."""
        r, place = self.result, self.chosen()
        if self._whys().get("duplicates") or r is None or place is None:
            return
        context = r.context
        actions.run_edit(self.app, place,
                         lambda root: _asked(optimize.remove_duplicates(root, context)),
                         title=REMOVE_DUPLICATES)

    def remove_expedition(self) -> None:
        """Remove the ended expedition part whole, held as a change, after listing what it
        holds and asking whether everything wanted was copied out first."""
        r, place = self.result, self.chosen()
        if self._whys().get("expedition") or r is None or place is None:
            return
        e = r.expedition
        held = optimize.assets_words(e.assets)
        lines = [f"This save still keeps the world of an expedition that has ended: "
                 f"{optimize.mb(e.size)}." + (f" It holds {held}." if held else "")]
        if e.unclaimed:
            were = "milestones were" if e.unclaimed != 1 else "milestone was"
            lines.append(f"{e.unclaimed} completed {were} never claimed: their rewards that are "
                         "not cosmetic go with it.")
        lines.append("The rewards your account earned in the expedition are kept. Anything "
                     "still inside the expedition is lost. To keep something, copy it to the "
                     "main game first: on the Assets page, right-click it and choose Copy to "
                     "the main game.")
        lines.append(optimize.FINISHED_QUESTION)
        answer = messagebox.askyesnocancel("Remove expedition part", "\n\n".join(lines),
                                           parent=self.app, yes="Yes, remove it",
                                           no="No, go to Assets", cancel="Cancel")
        if answer is None:
            return
        if answer is False:
            self.app.pick_save(place)
            self.app.show("assets")
            return
        actions.run_edit(self.app, place, optimize.remove_expedition,
                         title="Remove expedition part")

    def go_to_workshop(self) -> None:
        """The Ship slots page, showing this save: Clear draft... and the designs no ship
        uses are there."""
        place = self.chosen()
        if place is not None:
            self.app.pick_save(place)
        self.app.show("shipslots")


def _asked(edit: edits.Edit) -> edits.Edit:
    """``edit`` with the question asked before duplicate parts are removed."""
    n = len(edit.changes)
    return edits.Edit(edit.what, edit.changes, (
        f"Remove {n:,} hidden duplicate base part{'s' if n != 1 else ''}? Each one sits in "
        "exactly the same spot as another copy of the same part, so you see only one. The copy "
        "you see stays."))
