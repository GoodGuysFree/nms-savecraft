"""The Outfits page: "Each save has room for the current outfit and
up to 6 stored outfits ... a tab for all of the outfits, showing the current character from each
save and the 6 slots, allowing us to copy and paste outfits"; "I want to be able to see what they
look like, and say 'copy to another save'". Each outfit drawn as the game data draws the player,
one at a time so the window answers while they come."""
from __future__ import annotations

import base64
import logging
import tkinter as tk
from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, outfits, pictures, writer
from . import actions, itemactions, listmenus, savelist
from .scrolling import Scrolled
from .widgets import bind_context, follow_save, px, wrap_to

log = logging.getLogger(__name__)

#: How tall an outfit's picture is drawn, in pixels at 100%.
PICTURE_HEIGHT = 220
#: Tiles in a row.
ACROSS = 4


def _inside(widget: tk.Misc) -> list:
    """Every widget within ``widget``, however deep."""
    out = []
    for child in widget.winfo_children():
        out += [child, *_inside(child)]
    return out


class OutfitsPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.snap = None
        self.saves: list = []
        self.found: list[outfits.Outfit] = []
        self.shown = None                   # the save the tiles show (what Back returns to)
        self.tiles: list[ttk.Frame] = []
        self.rooms: list[ttk.Label] = []    # where each tile's picture goes
        self.buttons: list[ttk.Button] = []
        self.images: list[tk.PhotoImage | None] = []
        self._gen = 0
        self._job: str | None = None    # the next picture's turn, cancelled with the page
        self._build()
        self.bind("<Destroy>", lambda e: self._stop() if e.widget is self else None, add="+")

    def _stop(self) -> None:
        """No picture drawn after the page (or the window) is gone."""
        self._gen += 1
        if self._job is not None:
            try:
                self.app.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _build(self) -> None:
        head = ttk.Frame(self)
        head.pack(fill="x")
        ttk.Label(head, text="Outfits", font=self.app.f["title"]).pack(side="left")
        ttk.Label(head, text="   what a save's player wears and the six outfits it keeps",
                  style="Muted.TLabel").pack(side="left", pady=(6, 0))
        top = ttk.Frame(self, padding=(0, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Save:").pack(side="left")
        self.save_box = ttk.Combobox(top, state="readonly", width=48)
        self.save_box.pack(side="left", padx=(4, 12))
        self.save_box.bind("<<ComboboxSelected>>", lambda e: self._picked())
        self.where = ttk.Label(top, style="Muted.TLabel")
        self.where.pack(side="left")
        # its save list's platforms and order, its own ("Each
        # page should have its own stored state")
        self.filter = savelist.SaveFilter(self.app, "outfits", self._refill_saves)
        self.filter.bar(self).pack(fill="x", pady=(0, 4))
        # the outfits scroll: two rows of pictures are taller than a 768-px screen leaves
        self.scroller = Scrolled(self, self.app)
        self.scroller.pack(fill="both", expand=True, pady=(4, 0))
        self.grid_frame = self.scroller.inner
        self.note = ttk.Label(self, style="Muted.TLabel", justify="left")
        self.note.pack(anchor="w", pady=(4, 0))
        about = ttk.Label(self, text="Copy to another save puts an outfit on its player or into "
                                     "one of its outfit slots, in the game it plays (the "
                                     "expedition, while on one). Parts that save has not "
                                     "unlocked: Savecraft asks first. Right-click an outfit to "
                                     "export it to a file, or to import one into its slot.",
                          style="Muted.TLabel", justify="left")
        about.pack(anchor="w")
        # wrapped at the page's width, never cut off at a narrow window (Why
        # does the text fill only the left-side???)
        for words in (self.note, about):
            wrap_to(words, self, pad=px(self, 16))

    # --- the save ---------------------------------------------------------------------------

    def _refill_saves(self) -> None:
        if getattr(self, "snap", None) is not None:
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
        # the save picked last: at start, the one kept at the last close
        follow_save(self.app, self.saves, self.save_box, self.chosen(),
                    in_view=self.app.current == "outfits")
        if self.winfo_ismapped():
            self.read()

    def on_show(self) -> None:
        follow_save(self.app, self.saves, self.save_box, self.chosen())
        self.read()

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
        if at is None:                      # that save is gone
            return
        self.save_box.current(at)
        self.app.pick_save(place)           # Back to a save picks it again
        self.read()

    def on_held(self) -> None:
        """A change held for the save shown (a copy into it) shows at once."""
        if self.winfo_ismapped() and self.found:
            self.read()

    def on_read_only(self) -> None:
        """Copy to another save...: off for an empty slot, and while the game runs (check if there are
        other buttons that need to be greyed out depending on
        the situation)."""
        for button, outfit in zip(self.buttons, self.found):
            button.state(["disabled"] if outfit.empty or self.app.read_only else ["!disabled"])

    def chosen(self):
        i = self.save_box.current() if self.saves else -1
        return self.saves[i].place if 0 <= i < len(self.saves) else None

    def read(self) -> None:
        """The chosen save's outfits, as held (with its changes not applied yet)."""
        place, store = self.chosen(), self.app.held
        self.shown = place
        if place is None:
            self.found = []
            self.fill("No save is here.")
            return
        try:
            root = actions.busy(self.app, "Reading the save...",
                                lambda: writer.root_seen(store, place))   # only shown
            self.found = outfits.outfits_of(root)
            context = outfits.context_of(root)
        except (OSError, ValueError, api.SaveDecodeError, edits.EditError) as exc:
            log.warning("outfits: the save could not be read: %s", type(exc).__name__)
            self.found = []
            self.fill(f"That save cannot be read now: {actions.why(exc)}")
            return
        self.where.configure(text="the expedition it plays" if context == "expedition" else "")
        self.fill()

    # --- the tiles --------------------------------------------------------------------------

    def fill(self, note: str = "") -> None:
        self._gen += 1
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.tiles, self.rooms, self.buttons = [], [], []
        self.images = [None] * len(self.found)
        data = self.snap.data if self.snap is not None else None
        worn = self.found[0] if self.found else None
        for n, outfit in enumerate(self.found):
            tile = ttk.Frame(self.grid_frame, padding=8, relief="groove")
            tile.grid(row=n // ACROSS, column=n % ACROSS, padx=6, pady=6, sticky="n")
            ttk.Label(tile, text=outfit.title, font=self.app.f["bold"]).pack(anchor="w")
            # every slot as big as one with an outfit in it, an empty one saying so where
            # the outfit would be
            box = ttk.Frame(tile, width=px(self, PICTURE_HEIGHT), height=px(self, PICTURE_HEIGHT))
            box.pack_propagate(False)
            box.pack(pady=4)
            room = ttk.Label(box, text="Empty" if outfit.empty else "", anchor="center")
            room.pack(fill="both", expand=True)
            self.rooms.append(room)
            about = self._about(outfit, worn, data)
            if about:
                ttk.Label(tile, text=about, style="Muted.TLabel",
                          wraplength=px(self, 180), justify="left").pack(anchor="w")
            button = ttk.Button(tile, text="Copy to another save...",
                                command=lambda o=outfit: self.copy(o))
            button.pack(anchor="w", pady=(6, 0))
            # a right-click anywhere on the tile: its button
            for w in (tile, *_inside(tile)):
                bind_context(w, lambda e, k=n: listmenus.show(self.tile_menu(k),
                                                            e.x_root, e.y_root))
            self.tiles.append(tile)
            self.buttons.append(button)
        self.on_read_only()
        self.note.configure(text=note)
        self._left = len(self.found)
        if self.found:
            self._job = self.app.after(1, self._draw_next, self._gen, 0)

    def _about(self, outfit: outfits.Outfit, worn: outfits.Outfit | None, data) -> str:
        name = outfits.shown_name(outfit.name, data)
        if outfit.slot is None:
            if outfit.worn_slot is not None:
                return f"Outfit {outfit.worn_slot + 1}" + ("" if outfit.look else " (empty)")
            if outfit.preset:
                return f"A look built into the game ({outfit.preset})"
            return "Its own look" if outfit.look else "The game's default look"
        if outfit.empty:
            return ""                   # said where its picture would be
        worn_now = worn is not None and worn.worn_slot == outfit.slot
        return (name or "Saved outfit") + ("  - worn now" if worn_now else "")

    def reading(self) -> bool:
        """While this page is shown: outfit pictures left to draw (App.indicate: the arrow
        with the hourglass)."""
        return getattr(self.app, "current", "") == "outfits" and getattr(self, "_left", 0) > 0

    def _draw_next(self, gen: int, n: int) -> None:
        """Draw tile ``n``'s picture, then the next one's after the window had its turn."""
        if gen != self._gen or not self.winfo_exists():
            return
        if n >= len(self.found):
            self._left = 0
            return
        self._left = len(self.found) - n
        data = self.snap.data if self.snap is not None else None
        try:
            png = pictures.outfit_picture(data, self.found[n])
        except Exception:  # noqa: BLE001 - a picture is extra: the tile stands without it
            log.warning("an outfit's picture failed", exc_info=True)
            png = None
        room = self.rooms[n]
        if png:
            try:
                image = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                tall = px(self, PICTURE_HEIGHT)
                if image.height() > tall:
                    step = -(-image.height() // tall)
                    image = image.subsample(step, step)
                self.images[n] = image
                room.configure(image=image, text="")
            except tk.TclError:
                pass
        elif not self.found[n].empty:
            room.configure(text="(no picture)")
        self._job = self.app.after(1, self._draw_next, gen, n + 1)

    def tile_menu(self, n: int) -> tk.Menu | None:
        """The menu of tile ``n``: Copy to another save..., greyed as its button (an empty
        slot says so); Export to a file... and Import from a file... together
        ("Import and export of outfits"; Import into this tile: its outfit slot,
        or worn); Clear outfit... for a stored outfit."""
        if not 0 <= n < len(self.found):
            return None
        outfit = self.found[n]
        empty = itemactions.EMPTY if outfit.empty else ""
        groups = [[itemactions.Action("Copy to another save...", lambda: self.copy(outfit),
                                      empty, True),
                   itemactions.Action(itemactions.EXPORT, lambda: self.export(n), empty)]]
        if outfit.slot is not None:     # a stored outfit ("clear an outfit")
            groups.append([itemactions.Action("Clear outfit...", lambda: self.clear(n), empty,
                                              True)])
        place = self.chosen()
        groups = itemactions.beside_export(groups, itemactions.Action(
            itemactions.IMPORT, lambda: self.import_into(n),
            itemactions.NO_SAVE if place is None else actions.target_why(self.app, place), True))
        menu = listmenus.menu_of(self)
        itemactions.fill_menu(menu, groups, self.app.read_only)
        return menu

    def export(self, n: int) -> None:
        """Save the outfit of tile ``n`` to a file (actions.export_outfit)."""
        place = self.chosen()
        if place is not None and 0 <= n < len(self.found):
            actions.export_outfit(self.app, place, self.found[n])

    def import_into(self, n: int) -> None:
        """Put an outfit from a file into tile ``n``'s outfit slot, or wear it (Wearing now)."""
        place = self.chosen()
        if place is not None and 0 <= n < len(self.found):
            actions.import_outfit(self.app, place, self.found[n].slot)

    def clear(self, n: int) -> None:
        """Empty the stored outfit of tile ``n``, after asking (outfits.clear_outfit)."""
        place = self.chosen()
        if place is None or not 0 <= n < len(self.found) or self.found[n].slot is None:
            return
        slot = self.found[n].slot
        actions.run_edit(self.app, place, lambda root: outfits.clear_outfit(root, slot))

    def copy(self, outfit: outfits.Outfit) -> None:
        place = self.chosen()
        if place is not None:
            actions.copy_outfit(self.app, place, outfit)
