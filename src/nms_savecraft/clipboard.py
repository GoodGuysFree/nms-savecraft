"""The clipboard: one clip at a time, for the session (docs/ship-slots-design.md §5 and §8).

The beginning of copy-paste, designed as a general facility flexible enough to take the rest of
the copy-paste functionality later; the indication below says what is in the clipboard: a
regular ship, a full corvette, or just a corvette's design.

A clip is what its share file holds (share.py), so a file and the clipboard are one format; a
kind is added by a copy function here and a page that takes it (``paste_kinds``). The clipboard
itself knows nothing of ships: it holds a clip and tells its listeners when that changes.
"""
from __future__ import annotations

import copy as _copy
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from nms_save_vault.core import api

from . import copies, share, shipslots, writer
from .edits import Edit, EditError

#: What each kind is called in the status bar.
KIND_WORDS = {"ship": "a regular ship", "corvette": "a full corvette",
              "corvette-design": "a corvette's design only",
              "items": "items",                 # itemclip: stacks of an inventory (need 26)
              "assets": "assets"}               # several of the Assets page's rows
#: A clip of several assets (Ctrl+C/V of several assets):
#: the Assets page's rows themselves, read from their saves as held when they are pasted, as
#: Copy to another save... reads each.
ASSETS = "assets"
#: How many of a clip's assets its words name before "and N more".
NAMED = 3


@dataclass(frozen=True)
class Clip:
    kind: str                           # "ship", "corvette", "corvette-design"; later more
    payload: object                     # a share file's bytes; a design's record (no owner)
    label: str                          # what it is: "Hall (7 parts, its ship, colours ...)"
    source: str                         # where from: "Hatchery Run, live"
    picture: bytes | None = field(default=None, compare=False)
    name: str = ""                      # a ship's name as the page shows it
    made: float = field(default_factory=time.time, compare=False)
    base_version: int | None = None     # the game save version it was copied out of
    place: object = field(default=None, compare=False)  # the save it came from (Place), if one
    # where it was copied, for Show me (need 28): ("shipslots", place, vid or None, slot,
    # design), ("asset", place, context, kind, index, key) or ("inventories", place, context,
    # owner, index, field, cells); None: nowhere to go back to
    origin: tuple | None = field(default=None, compare=False)


def readiness(clip: Clip, data_root) -> str | None:
    """Why ``clip`` may not be pasted into a save (None when it may): it must come from a game
    version Savecraft changes saves of, as an asset taken out of a save or a vault version must
    (a ship of a version older than 7.10 used to be pasted with no question)."""
    if not clip.base_version:
        return "Savecraft cannot tell which game version that came from, so it is not pasted."
    return writer.version_readiness(clip.base_version, data_root, what="What the clipboard holds")


def paste_fit(clip: Clip, data_root,
              target_base: int | None) -> tuple[str | None, bool, bool | None]:
    """How ``clip`` may be pasted into a save of game save version ``target_base`` (a quick
    comparison of the fields decides on the spot whether it may be pasted): (why not, None when it may; whether its entry is first fitted
    to the save's shape, as Import from a file fits a file of another version - fields the save
    has filled from the empty slot, ones it keeps nowhere dropped, after a question; whether
    the clip's version is the newer, None when the save's is not known: writer.file_fit). A
    ship or a corvette of any version is fitted so; a design, which nothing of the save's
    stands for, keeps the rule of a version Savecraft changes (:func:`readiness`), and of
    another version than the save's only has its parts checked."""
    if not clip.base_version:
        return ("Savecraft cannot tell which game version that came from, so it is not pasted.",
                False, False)
    if clip.kind == "corvette-design":
        why = readiness(clip, data_root)
        if why:
            return why, False, False
        fit, newer = writer.file_fit(clip.base_version, target_base, False)
        return None, fit, newer
    if clip.kind not in ("ship", "corvette", "items"):
        return readiness(clip, data_root), False, False
    why, older = writer.file_readiness(clip.base_version, data_root)
    if why:
        return why, False, False
    fit, newer = writer.file_fit(clip.base_version, target_base, older)
    return None, fit, newer


def describe(clip: Clip) -> str:
    """What the clip holds, as the status bar says it."""
    return f"{KIND_WORDS.get(clip.kind, clip.kind)}: {clip.label}, from {clip.source}"


def assets_clip(copies: Iterable, names: list[str], sources: list[str]) -> Clip:
    """The clip of the Assets page's rows ``copies`` (assets.Copy), named ``names`` as the page
    shows them, from the saves ``sources`` (their labels). Its saves are read when it is pasted,
    so it tells no game version."""
    held = tuple(copies)
    shown = ", ".join(f"'{n}'" for n in names[:NAMED])
    if len(names) > NAMED:
        shown += f" and {len(names) - NAMED} more"
    places = {c.place for c in held}
    return Clip(ASSETS, held, shown, ", ".join(dict.fromkeys(sources)),
                place=next(iter(places)) if len(places) == 1 else None)


def copy_ship(root: dict, slot: int, base_version: int, source: str, context: str = "base",
              picture: bytes | None = None, *, name_of=None, place=None) -> Clip:
    """The ship in ship slot ``slot`` of ``root`` (of game save version ``base_version``): a
    corvette whole, with its design, colours and look; refused for an empty slot and for a
    corvette whose design is not linked (there is no design to copy with it)."""
    s = shipslots.slots_of(root, context)
    card = s.cards[slot] if isinstance(slot, int) and 0 <= slot < len(s.cards) else None
    if card is None or card.asset is None:
        raise EditError("That slot is empty: there is nothing to copy.")
    if card.corvette and not card.designs:
        raise EditError("This corvette's design is not linked, so it cannot be copied whole; "
                        "link its design first (Put it back).")
    data = share.export_asset(root, card.asset, base_version)
    name = shipslots.shown_name(card, name_of)
    if card.corvette:
        parts = card.designs[0].parts
        return Clip("corvette", data, f"{name} ({parts} parts, its ship, colours and "
                    "inventories)", source, picture, name, base_version=base_version,
                    place=place)
    return Clip("ship", data, name, source, picture, name, base_version=base_version, place=place)


def copy_design(root: dict, at: int, source: str, context: str = "base",
                picture: bytes | None = None, *, base_version: int | None = None,
                place=None) -> Clip:
    """The corvette design at ``at`` (its place in PersistentPlayerBases), without its
    ownership data."""
    record = shipslots._design(root, at, context)
    s = shipslots.slots_of(root, context)
    slot = api.get(record, "UserData")
    card = s.cards[slot] if isinstance(slot, int) and 0 <= slot < len(s.cards) else None
    whose = (card.asset.name if card is not None and card.corvette and card.asset is not None
             and card.asset.name else "")
    parts = shipslots.s_parts(record)
    label = f"{parts} parts, of {whose}" if whose else f"{parts} parts"
    return Clip("corvette-design", share._public(_copy.deepcopy(record)), label, source, picture,
                base_version=base_version, place=place)


def paste(clip: Clip, root: dict, slot: int, context: str = "base", *, name_of=None,
          upgrade: bool = False, newer: bool | None = False, data=None) -> Edit:
    """The edit that pastes ``clip`` into ship slot ``slot`` of ``root``: a ship or a corvette
    into an empty slot (a design left there is kept aside); a design onto a corvette, whose
    ship keeps its technology and cargo until the workshop (as the game does). ``upgrade``
    (:func:`paste_fit`): a ship of another game version is fitted to the save's shape first,
    and refused when it holds an item or technology the game data ``data`` does not know (a
    corvette's design a part too)."""
    if clip.kind in ("ship", "corvette"):
        shared = share.read_shared(clip.payload)
        # its own checks, an egg's item first; an item or a part this game
        # version does not know refuses it there, as it refuses a file's
        edit = share.import_asset(shared, root, context, slot=slot, upgrade=upgrade,
                                  newer=newer, data=data)
        if upgrade and edit.ask:        # the question is of the clipboard, not of a file
            edit = Edit(edit.what, edit.changes,
                        edit.ask.replace("That file", "What the clipboard holds", 1))
        name = clip.name or shared.name or ("a corvette" if clip.kind == "corvette" else "a ship")
        # as the user did it (not "put 'X' in from the clipboard")
        return Edit(f"copy '{name}' into slot {slot + 1}, from {clip.source}", edit.changes,
                    edit.ask)
    if clip.kind != "corvette-design":
        raise EditError("That cannot be pasted here.")
    s = shipslots.slots_of(root, context)
    card = s.cards[slot] if isinstance(slot, int) and 0 <= slot < len(s.cards) else None
    if card is None or not card.corvette:
        raise EditError("A design goes only onto a corvette.")
    why = shipslots.refusal(root, slot, context)
    if why:
        raise EditError(why)
    name = shipslots.shown_name(card, name_of)
    objects = api.get(clip.payload, "Objects")
    if not isinstance(objects, list):
        raise EditError("That design holds no parts.")
    if upgrade:                         # of another game version: its parts checked
        copies.parts_refused(clip.payload, data)
    ask = (f"Give {name!r} this design ({len(objects)} parts)? The ship keeps its technology, "
           "cargo and slots until you next finish it at the workshop.")
    what = f"paste a {len(objects)}-part design onto {name!r}"
    if card.designs:
        at = shipslots._psd_at(root, context) + ("PersistentPlayerBases", card.designs[0].at,
                                                 "Objects")
        return Edit(what, (api.Replace(at, api.dumps(objects)),), ask)
    changes = copies.interior_from_file(_copy.deepcopy(clip.payload), root, context, slot)
    return Edit(what, tuple(changes), ask)


class Clipboard:
    """The app's clipboard: one clip, and who to tell when it changes."""

    def __init__(self) -> None:
        self.clip: Clip | None = None
        self._listeners: list[Callable[[], None]] = []

    def listen(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def _tell(self) -> None:
        for fn in list(self._listeners):
            fn()

    def copy(self, clip: Clip) -> None:
        self.clip = clip
        self._tell()

    def clear(self) -> None:
        self.clip = None
        self._tell()

    def holds(self, kinds: Iterable[str]) -> bool:
        """Whether the clip is one of ``kinds`` (what a page takes)."""
        return self.clip is not None and self.clip.kind in set(kinds)

    def describe(self) -> str:
        return "Clipboard: " + (describe(self.clip) if self.clip is not None else "empty")
