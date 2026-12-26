"""The clipboard: one clip at a time, for the session (docs/ship-slots-design.md §5 and §8).

The beginning of copy-paste, designed as a general facility flexible enough to take the rest of
the copy-paste functionality later; the indication below says what is in the clipboard: a
regular ship, a full corvette, or just a corvette's design.

A clip is what its share file holds (share.py), so a file and the clipboard are one format; a
kind is added by a copy function here and a page that takes it (``paste_kinds``). The clipboard
itself knows nothing of ships: it holds a clip and tells its listeners when that changes.

The status line shows in green when what is selected now can take the clip, in red (saying
why) when it cannot (:func:`light`). A page that takes pastes answers it with
``paste_check(clip)``: None when nothing selected there is a place to paste, "" when every
target selected takes the clip, else why not; it uses only what the page holds, never a read.
"""
from __future__ import annotations

import copy as _copy
import dataclasses
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from nms_save_vault.core import api

from . import copies, share, shipslots, toolrack, writer
from .edits import Edit, EditError

#: What each kind is called in the status bar.
KIND_WORDS = {"ship": "a regular ship", "corvette": "a full corvette",
              "corvette-design": "a corvette's design only",
              "multitool": "a multi-tool",      # the Multi-tools page's, carried or stored
              "items": "items",                 # itemclip: stacks of an inventory (need 26)
              "assets": "assets",               # several of the Assets page's rows
              "save": "something for whole saves"}  # saveclip: pasted into one or more saves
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
    note: str = field(default="", compare=False)    # what was left out of it, said on copy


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
    if clip.kind not in ("ship", "corvette", "items", MULTITOOL):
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
        edit = _imported(shared, root, context, slot=slot, upgrade=upgrade, newer=newer,
                         data=data)
        name = clip.name or shared.name or ("a corvette" if clip.kind == "corvette" else "a ship")
        # as the user did it (not "put 'X' in from the clipboard")
        return dataclasses.replace(edit, what=f"copy '{name}' into slot {slot + 1}, from "
                                              f"{clip.source}")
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


#: A multi-tool's clip: its share file, as Export to a file... writes one.
MULTITOOL = "multitool"
#: The page each kind is pasted on, for a page that takes it not to say so.
PAGES = {"ship": "the Ship slots page", "corvette": "the Ship slots page",
         "corvette-design": "the Ship slots page", "items": "the Inventories page",
         ASSETS: "the Assets page", MULTITOOL: "the Multi-tools page",
         "save": "the Saves page"}


def copy_multitool(root: dict, slot: int, base_version: int, source: str, context: str = "base",
                   *, name: str = "", place=None) -> Clip:
    """The multi-tool carried in slot ``slot`` of ``context`` in ``root`` (of game save version
    ``base_version``), whole: its Store, look and name; refused for an empty slot."""
    a = next((a for a in api.assets_of(root) if a.kind == MULTITOOL and a.context == context
              and a.index == slot), None)
    if a is None:
        raise EditError("That slot is empty: there is nothing to copy.")
    shown = name or a.name
    return Clip(MULTITOOL, share.export_asset(root, a, base_version), shown or "a multi-tool",
                source, name=shown,
                base_version=base_version, place=place)


def copy_stored_multitool(tool: dict, base_version: int, source: str, *, name: str = "",
                          place=None) -> Clip:
    """The multi-tool of a rack record (its ``MultitoolData``, a carried tool's whole entry:
    toolrack.py), as :func:`copy_multitool` copies a carried one."""
    alone = share._alone(_copy.deepcopy(tool), MULTITOOL)
    a = next((a for a in api.assets_of(alone) if a.kind == MULTITOOL), None)
    if a is None:
        raise EditError("Savecraft could not read this stored multi-tool, so it is not copied.")
    shown = name or a.name
    return Clip(MULTITOOL, share.export_asset(alone, a, base_version), shown or "a multi-tool",
                source, name=shown,
                base_version=base_version, place=place)


def paste_multitool(clip: Clip, root: dict, context: str = "base", *, upgrade: bool = False,
                    newer: bool | None = False, data=None) -> Edit:
    """The edit that pastes the multi-tool ``clip`` into the first empty multi-tool slot of
    ``context`` in ``root`` (the carried tools stay together: multitools.py), with the checks
    and the questions of Import from a file (share.import_asset; ``upgrade``, ``newer`` and
    ``data`` as :func:`paste` takes them)."""
    if clip.kind != MULTITOOL:
        raise EditError("That cannot be pasted here.")
    shared = share.read_shared(clip.payload)
    edit = _imported(shared, root, context, upgrade=upgrade, newer=newer, data=data)
    name = clip.name or shared.name
    said = f"'{name}'" if name else "a multi-tool"
    return dataclasses.replace(edit, what=f"copy {said} into the multi-tools, from {clip.source}")


def paste_multitool_rack(clip: Clip, root: dict, context: str = "base", *,
                         upgrade: bool = False, newer: bool | None = False, data=None,
                         name_of: Callable[[api.Asset], str] | None = None,
                         type_of=None) -> Edit:
    """The edit that pastes the multi-tool ``clip`` into the first free place of the rack
    storage of ``context`` in ``root``, as Store in the rack writes one (toolrack.put), with
    :func:`paste_multitool`'s checks and question (``upgrade``, ``newer``, ``data`` as it takes
    them); a tool of another game version takes its missing fields from the rack's own empty
    record. ``name_of(asset)``: the name the rack keeps for it (its own or the game's), else
    its own; ``type_of`` as toolrack.store takes it."""
    if clip.kind != MULTITOOL:
        raise EditError("That cannot be pasted here.")
    template = toolrack.empty_tool(root, context)       # the rack's refusals first
    shared = share.read_shared(clip.payload)
    try:
        entry, ask = share.checked_entry(shared, root, context, template, upgrade=upgrade,
                                         newer=newer, data=data)
    except EditError as exc:
        raise EditError(_clip_words(str(exc))) from None
    a = next((a for a in api.assets_of(share._alone(entry, MULTITOOL)) if a.kind == MULTITOOL),
             None)
    name = (name_of(a) if name_of is not None and a is not None else "") or shared.name
    said = f"'{clip.name or name}'" if clip.name or name else "a multi-tool"
    edit = toolrack.put(root, entry, context, shown_name=name, type_of=type_of,
                        what=f"copy {said} into the multi-tool rack, from {clip.source}")
    return copies._asking(copies._asking(edit, _clip_words(ask)),
                          copies._expedition_warning(root, context))


def _clip_words(text: str) -> str:
    """Import from a file's words of a file, said of what the clipboard holds."""
    return (text.replace("That file's ", "The copied ").replace("That file", "What the clipboard holds")
            if text else text)


def _imported(shared, root: dict, context: str, **how) -> Edit:
    """share.import_asset for a paste: its questions and refusals speak of the clipboard, not of
    a file; everything else it says the edit does is kept."""
    try:
        edit = share.import_asset(shared, root, context, **how)
    except EditError as exc:
        raise EditError(_clip_words(str(exc))) from None
    return dataclasses.replace(edit, ask=_clip_words(edit.ask))


#: The status line's colour: what the clipboard holds and what is selected now.
NEUTRAL, FITS, REFUSED = "", "ok", "bad"


def light(clip: Clip | None, target_why: str | None,
          fit_why: Callable[[], str | None] = lambda: None,
          read_only: bool = False) -> tuple[str, str]:
    """(the clipboard line's state, why it is refused): NEUTRAL with no clip or nothing
    selected that a paste goes into (``target_why`` None, as a page's ``paste_check`` answers);
    REFUSED with the page's reason, else the clip's own (``fit_why``, the same of every save,
    asked only then) or the game running; else FITS."""
    if clip is None or target_why is None:
        return NEUTRAL, ""
    why = target_why or fit_why() or (
        "Close No Man's Sky to change anything." if read_only else "")
    return (REFUSED, why) if why else (FITS, "")


class Clipboard:
    """The app's clipboard: one clip, and who to tell when it changes."""

    def __init__(self) -> None:
        self.clip: Clip | None = None
        self._listeners: list[Callable[[], None]] = []
        self._fit: tuple | None = None          # (clip, its fit_why), worked out once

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

    def fit_why(self, data_root: Callable[[], object]) -> str | None:
        """Why the clip held goes into no save at all (:func:`paste_fit`'s refusal, which does
        not depend on the save), None when it may; worked out once per clip, as it looks at
        the game data on disk (``data_root()``, asked only then). A clip of several assets
        has its saves read when it is pasted: None."""
        clip = self.clip
        if clip is None or clip.kind == ASSETS:
            return None
        if self._fit is None or self._fit[0] is not clip:
            self._fit = (clip, paste_fit(clip, data_root(), None)[0])
        return self._fit[1]
