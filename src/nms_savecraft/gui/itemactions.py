"""What can be done with an asset, made in one place for every page that shows it (Make them the same,
but if some operation doesn't make sense on a page, grey it
out): the Assets page's row menu and card, the Ship slots page's card menu, the Inventories
page's asset card. The same entries, in the same words and order, wherever the asset is; one
that cannot be done there, or now, is greyed and says why, never left out
("Yes"). A menu says why in the entry's own words ("Undo: the newest change first", as
the Changes and Unlocks menus do); a button, greyed, says it when the mouse is over it."""
from __future__ import annotations

import dataclasses
import time
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import ttk

from nms_save_vault.core import api

from .. import (authentication, clipboard, copies, edits, goto, multitools, present,
               saveindex, share, shipeditor, shipslots, storage, upgrades, writer)
from .. import inventory_edits as ie
from . import messagebox
from . import actions
from .widgets import centre_over, closes_on_escape, place_tip, px, scrolled_tree, show_mark

#: Kinds whose inventories the Inventories page shows, by the owner name it lists them under.
INVENTORY_OWNERS = {"ship": "ship", "corvette": "ship", "multitool": "multitool",
                    "exocraft": "exocraft", "freighter": "freighter"}
#: What the Ship slots page shows, and so what has its slot's actions too.
SHIPS = frozenset({"ship", "corvette"})

# Why an action is greyed: the words after its own ("Move to another save...: the ship in use
# stays").
OLDER = "an older version"
CHOOSE = "choose a slot"
CHOOSE_DESIGN = "choose a design"
#: The Starship Archive's buttons with no archived ship chosen.
CHOOSE_ARCHIVED = "choose an archived ship"
NO_ARCHIVE = "this save has no Starship Archive"
ARCHIVE_FULL = "the Starship Archive is full"
NO_FREIGHTER = "no freighter owned: obtain a freighter to use the archive"
#: Archive ship on the only ship of a save the game can fly (it keeps one out of the archive).
ONLY_FLYABLE = "it is the only ship here the game can fly"
EMPTY = "the slot is empty"
CORVETTES = "corvettes only"
UNLINKED = "its design is not linked"
IN_PLACE = "its design is in place"
NOT_FOUND = "its own design is not found"
ONLY_EMPTY = "only into an empty slot"
NO_EMPTY = "no empty slot"
NO_CORVETTE = "no corvette here"
CLIP_EMPTY = "the clipboard is empty"
ON_SHIP_SLOTS = "on the Ship slots page"
MAIN_GAME = "main game ships only"
LIVE_NOW = "this is the live version"
LIVE_SLOT = "for an older version, on the Ship slots page"
READING = "reading the saves again"
SHOWN_HERE = "it is shown here"
#: An egg's way to the slot holding its item (need 53).
JUMP_TO_EGG = "Jump to egg"
#: A save beacon's, a save point's or a Geobay's removal (need 52).
REMOVE_PLACED = "Remove..."
NO_EGG_ITEM = "no inventory holds its item"
IN_USE = "it is the one in use"
#: The Assets page's Import from a file..., on the pages that show one save too
#: ("on the ship slots page, multi-tools page, companions and eggs
#: page, let's also have a right-click and import and export").
IMPORT = "Import from a file..."
EXPORT = "Export to a file..."
NO_SAVE = "choose a save"
NOT_CORVETTE = "not for a corvette"
STEAM_ONLY = "Steam and GOG saves only"
#: Why a save of a platform Savecraft does not change is greyed (Steam, GOG and Xbox are).
NOT_CHANGED = "not a platform Savecraft changes"
#: An Xbox folder of the game's second copy only.
XGS_SHORT = writer.XGS_ONLY
NO_OTHER_STEAM = "no other save Savecraft changes"
#: A move writes two saves at once: the core writes them all Steam (GOG) or all Xbox.
NO_OTHER_SAME = "no other save on its platform (copy it instead)"
#: Why Park in storage is greyed for a kind storage does not keep.
NOT_PARKED = ("storage keeps ships, corvettes, multi-tools, pilots, companions, frigates, "
              "eggs, bases")
#: Why for a base of another kind.
NOT_PARKED_BASE = "only a planet or space base is parked (a freighter's goes with it)"
NO_EXPEDITION = "this save has no expedition"
NOT_CURRENT_FREIGHTER = "not your current freighter"
#: The ship editor ("opened by double-click on Ship slots,
#: right-click Edit ship, or a button"); greyed for a corvette, saying why (the game's data).
EDIT_SHIP = "Edit ship..."
#: A new Fabricator ship in an empty ship slot (right-click an empty slot and
#: select Fabricate a Ship); the Ship slots page's empty-slot menu only.
# "The button and right-click would say "Create ship"."
FABRICATE = "Create ship..."
#: A companion's editor: its name and Xeno Arena classes (an editor window, as Edit
#: ship...).
EDIT_COMPANION = "Edit companion..."
#: The kinds whose name and class Edit ship... sets: no Rename... or Set class... of their own
#: (of Edit ship: "This would also remove these two options from the
#: right-click menu").
IN_EDITOR = frozenset({"ship"})
#: The kinds whose name their editor sets: no Rename... of their own (the freighter's since
#: Edit freighter..., a companion's since Edit companion...; a frigate's
#: since Edit frigate...).
NAMED_IN_EDITOR = frozenset({"ship", "freighter", "companion", "frigate"})
#: The freighter's editor (a tester's first step): first on its menu, as
#: Edit ship... is on a ship's; greyed for one of the fleet list, which the game keeps empty.
EDIT_FREIGHTER = "Edit freighter..."
#: The frigate editor (an editor window,
#: as Edit ship...): its name and traits are set there, so a frigate has no Rename... or
#: Traits... of its own.
EDIT_FRIGATE = "Edit frigate..."
CORVETTE_BUILT = shipeditor.CORVETTE
#: A Voltaic Staff made see-through, and why it is greyed.
TRANSLUCENT = "Make translucent"
NOT_VOLTAIC = "only a Voltaic Staff has see-through parts"
TRANSLUCENT_ALREADY = "it is translucent already"
#: Every open slot of a technology inventory supercharged; its supercharged slots put back to
#: the game's own layout (by type and class).
SUPERCHARGE_ALL = "Supercharge all slots"
REVERT_SUPERCHARGED = "Revert supercharged"
#: The asset kinds whose technology inventory has supercharged slots.
CHARGED_KINDS = frozenset({"ship", "corvette", "multitool", "freighter", "exocraft"})
#: A ship whose look holds Fabricator parts left behind, authenticated again
#: ("Restore authentication" on its right-click menu).
RESTORE_AUTH = authentication.ACTION

#: The Ship slots page's own entries, by group, in their place among an asset's.
SLOT_READS = ("Copy to clipboard", "Copy design only")
SLOT_COPIES = ("Copy to another save...", "Copy to the live slot")
SLOT_CHANGES = ("Paste...", "Paste design only...", "Put it back", "Move to slot...",
                "Archive ship", "Remove design...", "Delete ship...")
#: The slot's entries that only a corvette has.
CORVETTE_ONLY = frozenset({"Copy design only", "Paste design only...", "Put it back",
                           "Remove design..."})


def _nothing() -> None:
    """What a greyed entry does."""


@dataclass(frozen=True)
class Action:
    """One thing a page offers: its words, what it does, and why it cannot be done ("" when it
    can). ``changes``: it changes a save, so it is greyed while the game runs (S11)."""

    text: str
    command: Callable[[], object] | None = None
    why: str = ""
    changes: bool = False

    @property
    def label(self) -> str:
        """Its words in a menu: with why when it is greyed for a reason."""
        return f"{self.text}: {self.why}" if self.why else self.text

    def on(self, read_only: bool) -> bool:
        return not self.why and self.command is not None and not (self.changes and read_only)


def add(menu: tk.Menu, action: Action, read_only: bool = False) -> None:
    on = action.on(read_only)
    menu.add_command(label=action.label, command=action.command if on else _nothing,
                     state="normal" if on else "disabled")


def fill_menu(menu: tk.Menu, groups: list[list[Action]], read_only: bool) -> None:
    """``groups`` into ``menu``, after what it holds, a line before each group."""
    for group in groups:
        if not group:
            continue
        if menu.index("end") is not None:
            menu.add_separator()
        for action in group:
            add(menu, action, read_only)


def tip(widget: tk.Misc, text: str, *, mark: bool = True) -> None:
    """``text`` beside ``widget`` while the mouse is over it ("" for none): why a greyed button
    is greyed. Called again, the words change. ``mark``: the "(?)" after its text while it
    has words (not on a "?" button, which is one)."""
    widget.tip_text = text
    if mark:
        show_mark(widget, bool(text))               # "(?)" while it has words to show
    if getattr(widget, "_tip_bound", False):
        return
    widget._tip_bound = True
    shown: dict = {"win": None}

    def hide(_e=None) -> None:
        win, shown["win"] = shown["win"], None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

    def show(e) -> None:
        hide()
        if not tip_of(widget):
            return
        win = tk.Toplevel(widget)
        win.wm_overrideredirect(True)
        win.wm_geometry(f"+{e.x_root + 14}+{e.y_root + 12}")
        ttk.Label(win, text=tip_of(widget), justify="left", padding=6, relief="solid",
                  wraplength=px(widget, 320)).pack()
        place_tip(win, e.x_root, e.y_root)              # wholly on screen
        shown["win"] = win
    widget.bind("<Enter>", show, add="+")
    widget.bind("<Leave>", hide, add="+")
    widget.bind("<ButtonPress>", hide, add="+")
    widget.bind("<Destroy>", hide, add="+")


def tip_of(widget: tk.Misc) -> str:
    return getattr(widget, "tip_text", "")


# --- the set ---------------------------------------------------------------------------------

def of_asset(app, copy, *, here: str, kind: str | None = None, missing: str = "",
             slot: dict[str, Action] | None = None,
             jump: Callable[[], object] | None = None) -> list[list[Action]]:
    """What can be done with the asset ``copy`` on the page ``here`` ("assets", "shipslots" or
    "inventories"), in groups: what only reads (also while the game runs), what changes a save,
    what changes its ship slot. ``copy`` None (Ship slots: an older version, or a ship not read
    yet): the entries of a ``kind``, those of the asset itself greyed with ``missing``.
    ``slot``: the Ship slots page's own entries (its bar's and its card's), by their words, in
    place of the ones made here. ``jump``: what Jump to asset page does, when given."""
    slot = slot or {}
    if copy is not None and copy.load == "other":    # S47: never acted on as the save that loads
        if copy.asset.kind in copies.COPIES and not _copy_why(copy.asset):
            return [[Action("Copy into the save that loads",
                            lambda: actions.copy_from_other(app, copy), changes=True)]]
        return []
    a = copy.asset if copy is not None else None
    kind = a.kind if a is not None else kind
    ships = kind in SHIPS

    def act(text: str, command=None, why: str = "", changes: bool = False) -> Action:
        if copy is None:
            return Action(text, None, missing, changes)
        return Action(text, command, why, changes)

    def own(text: str, made: Callable[[], Action]) -> Action:
        return slot[text] if text in slot else made()

    reads = []
    if jump is not None or here != "assets":
        reads.append(act("Jump to asset page", jump or (lambda: jump_to_asset(app, copy))))
    if ships and here != "shipslots":
        reads.append(act("Show on the Ship slots page", lambda: show_on_ship_slots(app, copy),
                         MAIN_GAME if a is not None and a.context != "base" else ""))
    reads.append(act("Show every copy", lambda: every_copy(app, copy, here=here)))
    if kind in PLACES:
        reads.append(copy_location(app, copy) if copy is not None
                     else act(COPY_LOCATION))
    if kind in INVENTORY_OWNERS:
        reads.append(act("Open its inventory", lambda: open_inventory(app, copy),
                         SHOWN_HERE if here == "inventories" else ""))
    if kind == "egg":
        reads.append(act(JUMP_TO_EGG, lambda: jump_to_egg(app, copy),
                         "" if copy is None or egg_stack(app, copy) is not None else NO_EGG_ITEM))
    if kind in share.SHAREABLE:         # only reads its save: also while the game runs
        reads.append(act(EXPORT, lambda: actions.export_to(app, copy),
                         _export_why(a) if a is not None else ""))
    if ships:
        # a ship of any game version goes onto the clipboard, and is fitted where it is
        # pasted (which replaced an earlier refusal); a design keeps the rule of the versions
        # Savecraft changes, as nothing of a save's stands for it
        old = _too_old_to_copy(app, copy)
        reads.append(own("Copy to clipboard", lambda: act(
            "Copy to clipboard", lambda: copy_to_clipboard(app, copy))))
        reads.append(own("Copy design only", lambda: act(
            "Copy design only", lambda: copy_design_to_clipboard(app, copy),
            old or ("" if kind == "corvette" else CORVETTES))))

    changes = []
    # a ship's name and class are in Edit ship... (The Edit Ship dialog should
    # include the ability to rename it and set its class. This would also remove these two
    # options from the right-click menu.); a corvette, which it does not edit, keeps both
    if (kind in edits.NAME_FIELD or kind == "freighter") and kind not in NAMED_IN_EDITOR:
        changes.append(act("Rename...", lambda: actions.rename_asset(app, copy),
                           _steam_why(copy) or (NOT_CURRENT_FREIGHTER if a is not None
                           and kind == "freighter" and a.index is not None else ""), True))
    if kind in copies.COPIES:
        changes.append(own("Copy to another save...", lambda: act(
            "Copy to another save...", lambda: actions.copy_to(app, copy),
            _copy_to_why(app, copy), True)))
    if ships:
        changes.append(own("Copy to the live slot", lambda: act(
            "Copy to the live slot", None, LIVE_SLOT, True)))
    if kind in copies.MOVABLE:
        changes.append(act("Move to another save...", lambda: actions.move_to(app, copy),
                           _move_why(app, copy), True))
        changes.append(_park(app, copy, act))
        other = _other_game(app, copy, act)
        if other is not None:
            changes.append(other)
    if kind == "base":                  # a base parked too
        changes.append(_park(app, copy, act))
    if ships:
        changes.append(act("Take the look of another ship...", lambda: actions.take_look(app, copy),
                           _steam_why(copy) or ("" if kind == "ship" else NOT_CORVETTE), True))
        # Fabricator parts left in its look emptied; the Ship slots page
        # gives its own, of the slot and game it shows
        changes.append(own(RESTORE_AUTH, lambda: act(
            RESTORE_AUTH, lambda: actions.restore_authentication(app, copy),
            _steam_why(copy) or auth_why(app, copy), True)))
    if kind in upgrades.FIELDS and kind not in IN_EDITOR:
        changes.append(set_class_action(app, copy) if copy is not None
                       else act(SET_CLASS, None, "", True))
    if kind in CHARGED_KINDS:           # beside the class, which sets the supercharged count
        changes += _charge_actions(app, copy, act)
    if kind == "multitool":             #  (untested in game)
        changes.append(act(TRANSLUCENT, lambda: actions.make_translucent(app, copy),
                           _steam_why(copy) or _translucent_why(a), True))
    if kind == "companion":
        changes.append(act("Traits...", lambda: actions.set_traits(app, copy),
                           _steam_why(copy), True))
    if kind == "pilot":                 # editing squadron pilot traits
        changes.append(act("Traits...", lambda: _pilot_traits(app, copy),
                           _steam_why(copy), True))
    if kind in PLACES and copy is not None:
        changes.append(go_there(app, copy))
    if kind in ("beacon", "geobay"):
        changes.append(act(REMOVE_PLACED, lambda: actions.remove_placed(app, copy),
                           _steam_why(copy), True))
    if kind == "location":              # a station's or another's base (U30)
        changes.append(own("Copy to another save...", lambda: act(
            "Copy to another save...", lambda: actions.copy_to(app, copy),
            _location_copy_why(a) or copy_to_why(app, copy), True)))
        changes.append(act("Take off the teleporter's list",
                           lambda: actions.forget_location(app, copy), changes=True))
    if kind in edits.CURRENT_KINDS and (a is None or a.current is not None):
        what = {"exocraft": "exocraft", "multitool": "multi-tool"}.get(kind, "ship")
        changes.append(act(f"Make it my current {what}", lambda: actions.make_current(app, copy),
                           _steam_why(copy) or (IN_USE if a is not None and a.current
                                                else ""), True))

    its_slot = []
    if ships:
        for text in SLOT_CHANGES:
            if text == "Delete ship...":
                # the Ship slots page's delete, here too
                its_slot.append(own(text, lambda: act(
                    "Delete ship...", lambda: actions.delete_ship(app, copy),
                    MAIN_GAME if a is not None and a.context != "base" else _steam_why(copy)
                    or (IN_USE if a is not None and a.current else ""), True)))
                continue
            its_slot.append(own(text, lambda t=text: act(t, None, _slot_why(kind, a, t), True)))
    # a ship's editor first, a group of its own ("edit ship should be the
    # first item on the menu"): its picture, seed, colours, Use old colours and stats; the
    # Ship slots page gives its own, of the slot and game it shows
    first = []
    if kind == "frigate":               # its editor first, as a ship's
        first.append(act(EDIT_FRIGATE, lambda: _edit_frigate(app, copy), _steam_why(copy),
                         True))
    if ships:
        first.append(own(EDIT_SHIP, lambda: act(
            EDIT_SHIP, lambda: _edit_ship(app, copy),
            _steam_why(copy) or (CORVETTE_BUILT if kind == "corvette" else ""), True)))
    if kind == "companion":             # its name and Xeno Arena classes
        first.append(act(EDIT_COMPANION, lambda: _edit_companion(app, copy), _steam_why(copy),
                         True))
    if kind == "freighter":
        first.append(act(EDIT_FREIGHTER, lambda: _edit_freighter(app, copy),
                         _steam_why(copy) or (NOT_CURRENT_FREIGHTER if a is not None
                                              and a.index is not None else ""), True))
    return [g for g in (first, reads, changes, its_slot) if g]


#: The copies' words that are not the other game's ("Copy to the expedition").
_COPY_WORDS = frozenset({"Copy to clipboard", "Copy to another save...", "Copy to the live slot"})


def action_key(text: str) -> str:
    """What an action is, whatever its words now: Copy to the expedition is Copy to the main
    game from the expedition; Make it my current ship / multi-tool (a button keeps its place as
    its words change)."""
    if text.startswith("Copy to ") and text not in _COPY_WORDS:
        return "Copy to the other game"
    if text.startswith("Make it my current "):
        return "Make it my current"
    return text


def beside_export(groups: list[list[Action]], entry: Action) -> list[list[Action]]:
    """``groups`` with ``entry`` (Import from a file...) right after Export to a file...
    (beta 0.0.2: "Import and export should be together."); a group of its own at the
    end when none has Export."""
    for i, group in enumerate(groups):
        texts = [a.text for a in group]
        if EXPORT in texts:
            at = texts.index(EXPORT) + 1
            return [*groups[:i], [*group[:at], entry, *group[at:]], *groups[i + 1:]]
    return [*groups, [entry]]


def import_here(app, place, *, live: bool = True, slot: int | None = None,
                game: str = "base") -> Action:
    """Import from a file... into the ``game`` (its main game, unless a page shows its
    expedition) of ``place``, the save a page shows, without asking which save; ``slot``: the
    empty ship slot a ship or corvette of the file goes into. Greyed for an older version,
    which never changes."""
    why = NO_SAVE if place is None else OLDER if not live else actions.target_why(app, place)
    return Action(IMPORT, lambda: actions.import_from(app, into=(place, game), slot=slot),
                  why, True)


def of_slot(slot: dict[str, Action]) -> list[list[Action]]:
    """An empty ship slot's entries: the Ship slots page's own, in their order (Fabricate a
    ship... first, when the page gives it)."""
    made = [[slot[FABRICATE]]] if FABRICATE in slot else []
    return made + [[slot[t] for t in group] for group in (SLOT_READS, SLOT_COPIES, SLOT_CHANGES)]


def _stays(a) -> str:
    return f"the {present.SINGULAR[a.kind].lower()} in use stays"


def _base_why(a) -> str:
    return "it goes with its freighter" if a.model == "FreighterBase" else "not this kind of base"


def _translucent_why(a) -> str:
    """Why Make translucent is greyed for the multi-tool ``a`` by what it is ("" for a carried
    Voltaic Staff; the Multi-tools page also greys one that is translucent already)."""
    if a is None:
        return ""
    return "" if a.index is not None and multitools.voltaic(a.model) else NOT_VOLTAIC


def _export_why(a) -> str:
    """Why ``a`` is not saved to a file: a base only alone (planet or space), no station yet."""
    if a.kind == "base" and a.model not in copies.BASE_LIMITS:
        return "no file for a space station yet" if a.model == copies.STATION else _base_why(a)
    return ""


def _copy_why(a) -> str:
    """Why ``a`` is not copied to another save, by what it is."""
    if a.kind == "freighter" and a.index is not None:
        return NOT_CURRENT_FREIGHTER
    if a.kind == "base" and a.model not in copies.COPIED_BASES:
        return _base_why(a)
    return ""


#: Why a saved location is not copied to another save (U30).
BASE_PORT = "a base's teleporter goes with its base: copy the base"
NOT_COPIED_LOCATION = "only a space station or another player's base is copied"
NO_SYSTEM_ADDRESS = "its address names no system"
NO_PLACE_SET = "it has no place set: the game would drop it"


def _location_copy_why(a) -> str:
    """Why the saved location ``a`` is not copied to any save (as copies.copy_location refuses
    it)."""
    if a is None:
        return ""
    if a.model == "Base":
        return BASE_PORT
    if a.model not in copies.LOCATIONS_COPIED:
        return NOT_COPIED_LOCATION
    packed = copies.number(a.address)
    if packed is None or not (packed >> 40) & 0xFFF:
        return NO_SYSTEM_ADDRESS
    if a.model != "Spacestation" and copies.key_place(a.key) == (0, 0, 0):
        return NO_PLACE_SET
    return ""


def _other_steam(app, copy) -> bool:
    return bool(actions.copy_targets(app.snapshot, copy))


def copy_to_why(app, copy) -> str:
    """Why Copy to another save is greyed for ``copy`` ("" when it is not)."""
    if copy is None:
        return ""
    return _copy_why(copy.asset) or ("" if _other_steam(app, copy) else NO_OTHER_STEAM)


_copy_to_why = copy_to_why


def _steam_why(copy) -> str:
    """Why ``copy``'s save is not changed by its platform ("" when it is: Steam, GOG, Xbox)."""
    if copy is None:
        return ""
    return XGS_SHORT if writer.saveindex.xgs_only(copy.place) else (
        "" if writer.changed_place(copy.place) else NOT_CHANGED)


def _other_same(app, copy) -> bool:
    """Another save on ``copy``'s platform: one a move can go to."""
    snap = app.snapshot
    return snap is not None and any(s.place != copy.place
                                    and s.place.platform == copy.place.platform
                                    for s in snap.live.saves)


#: The kinds with a place to go to (Go there).
PLACES = ("base", "location", "settlement", "beacon", "geobay")
#: A place's page on glyphs.had.sh, on the clipboard (Right-click on anything
#: that has a location - let's add 'copy location' as a glyphs.had.sh URL).
COPY_LOCATION = "Copy location"
NO_PLACE_KNOWN = "its place is not known"


def put_on_clipboard(app, text: str) -> None:
    """``text`` on the computer's clipboard, said in the status bar."""
    app.clipboard_clear()
    app.clipboard_append(text)
    app.set_status(f"Copied {text}")


def copy_location(app, copy) -> Action:
    """Copy location: ``copy``'s place as its page on glyphs.had.sh (present.glyphs_url);
    greyed when its galaxy or its place is not known. Only reads: also while the game runs."""
    url = present.glyphs_url(copy)
    why = "" if url else (NO_GALAXY_SAID if getattr(copy, "galaxy", None) is None
                          else NO_PLACE_KNOWN)
    return Action(COPY_LOCATION, lambda: put_on_clipboard(app, url), why)


def copy_locations(app, chosen: list) -> str:
    """The places of ``chosen`` on the computer's clipboard, one glyphs.had.sh link a line, in
    their order, as Copy location puts one there; the text."""
    text = "\n".join(present.glyphs_url(c) for c in chosen)
    app.clipboard_clear()
    app.clipboard_append(text)
    app.set_status(f"Copied {len(chosen)} locations, one link a line")
    return text


NOT_A_PLACE = "Savecraft cannot take you to this kind of place"


def go_there(app, copy) -> Action:
    """Go there: the player of the save loads at ``copy``'s place (goto.py:
    "click a button and appear at that location"), a place of either game: the player of the
    game the save loads goes. Greyed for what is no place to go to."""
    a = copy.asset
    why = _steam_why(copy)
    if not why and (a.kind == "base" and a.model not in goto.PLANET_BASES | goto.SPACE_BASES
                    or a.kind == "location" and a.model not in (
                        goto.PLANET_LOCAL | goto.SYSTEM_FRAME | goto.STATION)):
        why = NOT_A_PLACE
    if not why and list(a.where) in [p for p, _w in _player(app, copy).get("there", ())]:
        why = THERE_ALREADY             # "the go there button should become grayed out"
    return Action("Go there", lambda: actions.go_there(app, copy), why, True)


THERE_ALREADY = "you are there already"
NO_GALAXY_SAID = "the saves do not say its galaxy"


def go_to_system(app, copy) -> Action:
    """Go there on a visited system: the player of the save wakes in its station, as
    Get unstuck's trip to another system (need 38). Greyed when its galaxy is not known, saying
    why."""
    why = _steam_why(copy) or ("" if copy.galaxy is not None else NO_GALAXY_SAID)
    return Action("Go there", lambda: actions.go_to_system(app, copy), why, True)


def _player(app, copy) -> dict:
    """Where the player of ``copy``'s save is, as the window shows that save (goto.where_now)."""
    live = getattr(getattr(app, "snapshot", None), "live", None)
    saves = (live.others if copy.load == "other" else live.saves) if live is not None else ()
    facts = next((s.facts for s in saves if s.place == copy.place), None)
    return getattr(facts, "player", None) or {}


def _move_why(app, copy) -> str:
    """Why ``copy`` does not move to another save: a move changes two Steam saves; what is in
    use stays."""
    if copy is None:
        return ""
    if not writer.changed_place(copy.place):
        return NOT_CHANGED
    if copy.asset.current:
        return _stays(copy.asset)
    return "" if _other_same(app, copy) else NO_OTHER_SAME


def park_why(copy) -> str:
    """Why ``copy`` can't be parked in storage now ("" when it can)."""
    a = copy.asset
    return (NOT_CHANGED if not writer.changed_place(copy.place)
            else NOT_PARKED_BASE if a.kind == "base" and not storage.parkable(a)
            else NOT_PARKED if not storage.parkable(a)
            else _stays(a) if a.current else "")


def _park(app, copy, act) -> Action:
    """Park in storage: into the vault's storage, out of its save."""
    if copy is None:
        return act("Park in storage", None, "", True)
    return act("Park in storage", lambda: actions.park(app, copy), park_why(copy), True)


def games_of(app, copy) -> set:
    """The games ``copy``'s save has: "base", and "expedition" when it has one."""
    snap = app.snapshot
    live = next((s for s in snap.live.saves if s.place == copy.place), None) if snap else None
    return set(live.facts.galaxy) if live is not None else set()


def _other_game(app, copy, act) -> Action | None:
    """Copy to the expedition, or to the main game (S26): a copy, not a move
    (Copy makes sense to/from expedition. Move, not so much); the one in use may go too.
    None for a save with only an expedition: it has no main game to copy to."""
    if copy is None:
        return act(f"Copy to {copies.GAMES['expedition']}", None, "", True)
    a = copy.asset
    other = "expedition" if a.context == "base" else "base"
    games = games_of(app, copy)
    if other == "base" and games and "base" not in games:
        return None
    why = (NOT_CHANGED if not writer.changed_place(copy.place)
           else NO_EXPEDITION if other not in games
           else actions.fleet_why(actions.live_facts(app))(copy.place, other)
           if a.kind == "frigate" else "")
    return act(f"Copy to {copies.GAMES[other]}", lambda: actions.copy_to_game(app, copy, other),
               why, True)


def _slot_why(kind: str, a, text: str) -> str:
    """Why a ship slot's action is greyed on a page other than Ship slots."""
    if text == "Paste...":
        return ONLY_EMPTY               # the slot holds this ship
    if text in CORVETTE_ONLY and kind != "corvette":
        return CORVETTES
    if text == "Archive ship" and kind == "corvette":
        return NOT_CORVETTE             # the game never archives one (the game's data)
    return MAIN_GAME if a is not None and a.context != "base" else ON_SHIP_SLOTS


# --- what the actions do -----------------------------------------------------------------------

def _pilot_traits(app, copy) -> None:
    from . import pilottraits           # it uses actions, which this module's callers import
    pilottraits.set_pilot_traits(app, copy)


SET_CLASS = "Set class..."


def set_class_action(app, copy) -> Action:
    """Set class... of ``copy``: on the card of a multi-tool and a corvette; a ship's class is
    set in Edit ship..., and by the several-assets Set class."""
    return Action(SET_CLASS, lambda: actions.set_class(app, copy), _steam_why(copy), True)


def _charge_actions(app, copy, act) -> list[Action]:
    """Supercharge all slots and Revert supercharged of ``copy``'s technology inventory. Only
    what the asset list tells greys them (reading the save for a menu is too slow); the edit
    says what else stops one (every slot supercharged already)."""
    a = copy.asset if copy is not None else None
    why = _steam_why(copy) or (NOT_CURRENT_FREIGHTER if a is not None and a.kind == "freighter"
                               and a.index is not None else "")
    unknown = a is not None and not ie.asset_revert_known(a, _data(app))
    every = [] if a is not None and a.kind == "exocraft" else [   # not offered for an exocraft
        act(SUPERCHARGE_ALL, lambda: actions.supercharge_all(app, copy), why, True)]
    return every + [
            act(REVERT_SUPERCHARGED, lambda: actions.supercharge_all(app, copy, revert=True),
                why or (ie.DEFAULT_UNKNOWN if unknown else ""), True)]


def _edit_freighter(app, copy) -> None:
    from . import editfreighter         # it uses actions, which this module's callers import
    editfreighter.edit_freighter(app, copy)


def _edit_frigate(app, copy) -> None:
    from . import editfrigate           # it uses actions, which this module's callers import
    editfrigate.edit_frigate(app, copy)


def _edit_ship(app, copy) -> None:
    from . import editship              # it uses actions, which this module's callers import
    editship.edit_ship(app, copy)


def _edit_companion(app, copy) -> None:
    from . import editcompanion         # it uses actions, which this module's callers import
    editcompanion.edit_companion(app, copy)


def run_first(app, groups: list[list[Action]], text: str) -> bool:
    """Do the action ``text`` of ``groups`` (a menu's, as the card has them) as its entry does,
    a double-click's way to it; greyed, the status bar says why. Whether it ran."""
    action = next((a for group in groups for a in group if a.text == text), None)
    if action is None:
        return False
    if not action.on(bool(getattr(app, "read_only", False))):
        why = action.why or "close No Man's Sky to change anything"
        app.set_status(f"{text.rstrip('.')}: {why}.")
        return False
    action.command()
    return True


def jump_to_asset(app, copy) -> None:
    app.show("assets").show_copy(copy)


def show_on_ship_slots(app, copy) -> None:
    """The Ship slots page, showing ``copy``'s save, live, with its slot chosen."""
    app.pick_save(copy.place)
    app.show("shipslots").show_ship(copy.place, copy.asset.index)


def open_inventory(app, copy) -> None:
    if copy.load == "other":            # the Inventories page reads the save that loads (S47)
        app.set_status("That is in the slot's other save: its inventory shows once that save is "
                       "the one the slot loads, or copy it into the save that loads.")
        return
    if copy.asset.kind in INVENTORY_OWNERS:
        app.open_inventory(copy.place, copy.asset.context, INVENTORY_OWNERS[copy.asset.kind],
                           copy.asset.index)


def egg_stack(app, copy):
    """The stack holding the egg ``copy``'s item, as Egg check counts it: the slot
    its row names, for an item with no record; else the item Egg check found (the grave's only
    while the game shows a grave; none for an egg it finds no item of), or, with nothing to
    say, the ``^EGG<n>`` of its save and context (``^EGG01`` too: copies.egg_number). None
    when no inventory the game counts holds it."""
    from .. import eggcheck
    a = copy.asset
    if a.kind != "egg":
        return None
    snap = getattr(app, "snapshot", None)
    stacks = [s for s in getattr(getattr(snap, "found", None), "stacks", ())
              if s.place == copy.place and s.context == a.context]
    facts = a.facts if isinstance(a.facts, dict) else {}
    if facts.get("holder"):
        holder = tuple(facts["holder"])
    elif not isinstance(a.index, int):
        return None
    else:
        n = a.index + 1
        live = next((s for s in getattr(getattr(snap, "live", None), "saves", ())
                     if s.place == copy.place), None)
        issue = next((i for i in eggcheck.of_facts(getattr(live, "facts", None))
                      if i.context == a.context and i.egg == n), None)
        if issue is None:
            return next((s for s in stacks if copies.egg_number(s.item) == n), None)
        if not issue.items:                 # no item the game counts (Egg check: NO ITEM)
            return None
        h = issue.items[0]
        holder = (h.owner, h.index, h.field, h.number)
    return next((s for s in stacks if (s.owner, s.index, s.field, s.number) == holder), None)


def jump_to_egg(app, copy) -> None:
    """The inventory holding the egg ``copy``'s item, with its slot selected (need 53)."""
    s = egg_stack(app, copy)
    if s is None:
        app.set_status(f"{JUMP_TO_EGG}: {NO_EGG_ITEM}.")
        return
    app.open_inventory(s.place, s.context, s.owner, s.index, s.field, s.x, s.y)


#: Every copy's button: the copy picked, shown in its own save.
SHOW_THERE = "Show it in that save"


def show_there(app, other, here: str) -> None:
    """``other`` (a copy) shown in its own save on the page ``here``: on Ship slots its save
    picked and its card selected; on Inventories its inventory; else its row on Assets. A step
    Back returns from (need 29)."""
    if here == "inventories":
        open_inventory(app, other)              # itself the step Back returns from
        return
    # the main game's live cards only: an expedition's copy is shown on Assets
    if here == "shipslots" and other.load != "other" and other.asset.context != "expedition":
        page = app.page("shipslots")
        why = page.origin_why(other.place, None)
        if why:
            app.set_status(why)
            return
        app.step()
        app.pick_save(other.place)
        app.show("shipslots", record=False).show_origin(other.place, None, other.asset.index,
                                                        None, other.asset.key)
        return
    app.step()
    app.pick_save(other.place)
    app.show("assets", record=False).show_copy(other)


def every_copy(app, copy, over: tk.Misc | None = None, here: str = "assets") -> None:
    """Every live copy of the asset, newest first, and whether each is like this one; the one
    picked shown in its own save (``here``: the page it was opened on) by Show it in that
    save or a double-click."""
    snap = app.snapshot
    over = over if over is not None else app
    win = tk.Toplevel(over)
    win.title(messagebox.window_title("Every copy"))
    win.configure(background=app.p["bg"])
    win.transient(over.winfo_toplevel())
    frm = ttk.Frame(win, padding=14)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=present.shown_name(copy, snap.data), font=app.f["h2"]).pack(anchor="w")
    tf, tree = scrolled_tree(frm, [("save", "Save", 220), ("platform", "Platform", 80),
                                   ("saved", "Saved", 140), ("same", "Same as selected", 130)],
                             height=8)
    tf.pack(fill="both", expand=True, pady=8)
    rows: dict = {}
    for other in snap.index.everywhere(copy):
        rows[tree.insert("", "end", values=(
            snap.save_label(other.place, other.save_name), present.platform_name(other.place),
            time.strftime("%Y-%m-%d %H:%M", time.localtime(other.saved_at)),
            "this one" if other == copy else ("yes" if other.state == copy.state else "no")))] \
            = other
    n = snap.index.earlier_states(copy)
    ttk.Label(frm, text=f"The vault holds {n} earlier state{'s' if n != 1 else ''} of it in this "
                        f"playthrough." if copy.playthrough else "", style="Muted.TLabel").pack(
        anchor="w")
    buttons = ttk.Frame(frm)
    buttons.pack(fill="x", pady=(8, 0))
    ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")

    def go(e=None) -> None:
        if e is not None:                   # a double-click on a row, not a heading or below
            row = tree.identify_row(e.y)    # the rows
            if row not in rows:
                return
            tree.selection_set(row)
        picked = [rows[i] for i in tree.selection() if i in rows]
        if picked:
            win.destroy()
            show_there(app, picked[0], here)
    there = ttk.Button(buttons, text=SHOW_THERE, command=go, state="disabled")
    there.pack(side="right", padx=(0, 8))
    tree.bind("<<TreeviewSelect>>", lambda e: there.state(
        ["!disabled"] if tree.selection() else ["disabled"]), add="+")
    tree.bind("<Double-1>", go, add="+")
    closes_on_escape(win)
    centre_over(win, over)


def _live_of(app, copy):
    """The live save ``copy`` is in, as the window read it (None: not on this machine now)."""
    snap = getattr(app, "snapshot", None)
    if snap is None or copy is None:
        return None
    return next((s for s in snap.live.saves if s.place == copy.place), None)


def look_facts(app, copy) -> dict | None:
    """What the window read of the look of ``copy``'s ship (saveindex.looks_of), as its save
    is shown (with the changes held); None when not known."""
    looks = getattr(getattr(_live_of(app, copy), "facts", None), "looks", None)
    return looks.get(saveindex.name_key(copy.asset)) if isinstance(looks, dict) else None


def lost_auth(app, copy) -> bool:
    """Whether ``copy``'s ship lost its authentication to Fabricator parts left in its look
    (authentication.py): the (!) of its row on the Assets page. Of the save that loads only."""
    if copy is None or copy.load == "other" or copy.asset.kind not in SHIPS:
        return False
    return authentication.lost_look(copy.asset, look_facts(app, copy) or {}, _data(app))


def _data(app):
    snap = getattr(app, "snapshot", None)
    return getattr(snap, "data", None)


def auth_why(app, copy) -> str:
    """Why Restore authentication is greyed for ``copy`` ("" when it is not), from what the
    window read of its save; the edit checks the save itself again."""
    if copy is None:
        return ""
    return authentication.why_not_look(copy.asset, look_facts(app, copy) or {}, _data(app))


def _too_old_to_copy(app, copy) -> str:
    """Why ``copy``'s save gives nothing to the clipboard ("" when it may)."""
    info = getattr(getattr(_live_of(app, copy), "member", None), "info", None)
    if info is None:                    # not read: its copy is refused or said elsewhere
        return ""
    base = int(getattr(info, "base_version", 0) or 0)
    return writer.too_old_to_copy(base, writer.newest_set(app.settings.game_data_dir()))


def _to_clipboard(app, copy, make, *, design: bool = False) -> clipboard.Clip | None:
    """``make(root, version, source, name_of)`` on the clipboard: made from ``copy``'s live save
    as held now, as the Ship slots page copies from its live version. A ``design`` never from
    a save older than every version Savecraft changes (a ship is fitted where it is
    pasted)."""
    if actions._shown_old(app):         # the list may name a slot the save no longer has
        return None
    snap = app.snapshot
    live = _live_of(app, copy)
    if live is None:
        app.set_status("That save is not on this machine now.")
        return None
    old = _too_old_to_copy(app, copy) if design else ""
    if old:
        app.set_status(f"Not copied: that save is {old.removeprefix('too old to copy: ')}.")
        return None
    version = int(getattr(live.member.info, "base_version", 0) or 0)
    source = f"{live.member.save_name}, live"
    data = snap.data

    def name_of(card) -> str:           # as the Ship slots page names it
        return present.version_name(card.asset, None, data) or f"Slot {card.slot + 1}"
    store = app.held
    try:
        root = actions.busy(app, "Reading the save...", lambda: writer.root_now(store, copy.place))
        clip = make(root, version, source, name_of)
    except edits.EditError as exc:
        messagebox.showinfo("Copy", str(exc), parent=app)
        return None
    except (OSError, ValueError, api.SaveDecodeError) as exc:
        messagebox.showinfo("Copy",
                            f"This save cannot be read now: {actions.why(exc)}",
                            parent=app)
        return None
    # where it came from, for Show me (need 28): the asset's card on the Assets page
    a = copy.asset
    clip = dataclasses.replace(clip, origin=("asset", copy.place, a.context, a.kind, a.index,
                                             a.key))
    app.clipboard.copy(clip)
    return clip


def copy_to_clipboard(app, copy) -> clipboard.Clip | None:
    """The ship or corvette ``copy`` on the clipboard, whole (the clipboard was reached
    only on the Ship slots page)."""
    a = copy.asset
    return _to_clipboard(app, copy, lambda root, version, source, name_of: clipboard.copy_ship(
        root, a.index, version, source, a.context, name_of=name_of, place=copy.place))


def paste_ship(app, clip: clipboard.Clip, into: tuple | None = None):
    """The ship or corvette on the clipboard into the first empty ship slot of ``into`` ((the
    save, its game); None: asked), fitted to that save's shape as Ship slots' paste fits one
    (clipboard.paste_fit): Ctrl+V on the Assets page. The change
    held, or None."""
    if actions._shown_old(app):
        return None
    blocked = ship_target_why(app)
    if into is None:
        into = actions.ask_save(app, "Paste it into which save?", games=True, title="Paste",
                                blocked=blocked, ok="Paste here")
        if into is None:
            return None
    elif blocked(*into):
        messagebox.showinfo("Paste", f"Nothing was pasted into {actions._label(app, *into)}: "
                                     f"{blocked(*into)}.", parent=app)
        return None
    place, game = into
    snap = app.snapshot
    live = next((s for s in snap.live.saves if s.place == place), None) if snap else None
    # read here: the build runs off the window's thread
    target = getattr(getattr(getattr(live, "member", None), "info", None), "base_version",
                     None) or None
    data, data_root = (snap.data if snap is not None else None), app.settings.game_data_dir()

    def build(root):
        # a save that has only an expedition: into it, as Ship slots pastes
        context = edits.game_of(root) if game == "base" else game
        free = next((c.slot for c in shipslots.slots_of(root, context).cards
                     if c.asset is None), None)
        if free is None:
            raise edits.EditError("That save has no empty ship slot.")
        why, fit, newer = clipboard.paste_fit(clip, data_root, target)
        if why:
            raise edits.EditError(why)
        return clipboard.paste(clip, root, free, context, upgrade=fit, newer=newer, data=data)
    return actions.run_edit(app, place, build, into=True, game=game,
                            reads=(clip.place,) if clip.place is not None else ())


#: Why a save is no place to paste a ship into: a game it has not (a save with only an
#: expedition has no main game).
NO_MAIN_GAME = "it has no main game"


def ship_target_why(app) -> Callable[[object, str], str]:
    """Why the save at a place, in a game, cannot take a ship pasted into it ("" when it
    can): a game it has not, or no empty ship slot (as each save's read keeps it:
    saveindex.room_of), as the list to pick a save from greys it."""
    snap = getattr(app, "snapshot", None)
    facts = {s.place: s.facts for s in snap.live.saves} if snap is not None else {}

    def why(place, game: str) -> str:
        held = facts.get(place)
        games = set(getattr(held, "galaxy", None) or ())
        if games and game not in games:
            return NO_MAIN_GAME if game == "base" else NO_EXPEDITION
        room = (getattr(held, "room", None) or {}).get(game) or {}
        return f"it has no free {actions.ROOM_WORDS['ship']}" if room.get("ship") is False \
            else ""
    return why


def copy_design_to_clipboard(app, copy) -> clipboard.Clip | None:
    """The design of the corvette ``copy`` on the clipboard."""
    a = copy.asset

    def make(root, version, source, _name_of):
        cards = shipslots.slots_of(root, a.context).cards
        card = cards[a.index] if isinstance(a.index, int) and 0 <= a.index < len(cards) else None
        if card is None or not card.designs:
            raise edits.EditError("This corvette's design is not linked, so there is no design "
                                  "to copy; link it first (Put it back, on the Ship slots page).")
        return clipboard.copy_design(root, card.designs[0].at, source, a.context,
                                     base_version=version, place=copy.place)
    return _to_clipboard(app, copy, make, design=True)
