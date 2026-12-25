"""Copy an asset into another save (roadmap phase 8, live to live): a multi-tool, a ship, a
squadron pilot.
Only the destination is written, as one edit through the core (a move, which also writes the
source, needs the core's two-save transaction). No Tk here.

What travels is the asset's whole entry as the source holds it, every field kept (its
inventories too), into a free slot of the destination. What else a save keeps per entry is
copied with it (docs/research/R3-move-dependencies.md, checked on every real save): a ship's
``ShipUsesLegacyColours`` entry and its customised look (``CharacterCustomisationData``, at
:func:`look_index`); a multi-tool (its look is in its entry) and a squadron pilot have none. A pilot goes only
into an empty slot the squadron has unlocked (``SquadronUnlockedPilotSlots``). An exocraft
is copied, never moved: a save keeps one of each type in a fixed slot (``VehicleOwnership``,
seven on every real save, 2026-11-09), so the copy takes the place of the target's exocraft of
that type. A frigate joins the end of the target's fleet, copied or moved: the expeditions
name frigates by their place in ``FleetFrigates``, so a move renumbers the source's indices
past it, and one on an expedition stays. A companion goes into an empty slot the save has unlocked
(``UnlockedPetSlots``), with its accessories (``PetAccessoryCustomisation`` at the same place);
one in the pet battle team is not moved (the team names it by its place). An egg goes as
the game sends one to another player: its entry and one item
``^EGG<i+1>`` for it, re-indexed in the target; the item is only a handle naming ``Eggs[n-1]``
of its own save and game. A corvette goes into a free ship slot with its interior: a
base record (``PlayerShipBase``) that names the corvette's ship slot in ``UserData``
(as the game data shows), made to name the slot the corvette takes and owned by the
target's player (the core's ``api.rehomed``; the ids never reach Savecraft). The other kinds
are not copied yet (phase 11).
"""
from __future__ import annotations

from collections.abc import Iterator

import contextlib
import contextvars
import copy as _copy
import dataclasses
import json
import re

from nms_save_vault.core import api

from . import freighter
from .edits import Edit, EditError, find, psd_path, warning

#: What can be copied now, and the list it lives in.
COPYABLE = {"multitool": "Multitools", "ship": "ShipOwnership", "pilot": "SquadronPilots",
            "corvette": "ShipOwnership"}
#: The kinds kept in the ship list: a slot's colour flag and look go with what it holds.
SHIPS = ("ship", "corvette")
#: What moves between saves, and what is copied to another save (an exocraft takes the place
#: of the target's own; a frigate joins the end of the fleet; an egg goes with its item).
MOVABLE = frozenset(COPYABLE) | {"companion", "frigate", "egg"}
COPIES = MOVABLE | {"exocraft", "freighter", "base"}

#: The model file an entry of a kind names; empty in an empty slot.
_MODEL = {"pilot": ("NPCResource", "Filename")}

#: How a kind is called when the entry has no name.
A = {"multitool": "a multi-tool", "ship": "a ship", "pilot": "a squadron pilot",
     "companion": "a companion", "corvette": "a corvette", "frigate": "a frigate"}
#: The platform of the save an edit is built for ("steam", "xbox"): what a copy is made the
#: target player's by, the owner block of that platform first (a cross-save player keeps
#: bases of both). Set by the writer around each build (:func:`target_platform`).
TARGET_PLATFORM: contextvars.ContextVar[str] = contextvars.ContextVar(
    "savecraft_target_platform", default="steam")


@contextlib.contextmanager
def target_platform(platform: str | None):
    """Build edits for a save of ``platform`` meanwhile."""
    token = TARGET_PLATFORM.set(platform or "steam")
    try:
        yield
    finally:
        TARGET_PLATFORM.reset(token)


def a_kind(kind: str) -> str:
    """ "a ship", "an egg": one of ``kind`` in words."""
    return A.get(kind) or (f"an {kind}" if kind[:1] in "aeiou" else f"a {kind}")


_SLOT = {"multitool": "multi-tool slot", "ship": "ship slot", "corvette": "ship slot",
         "pilot": "squadron pilot slot (an unlocked, empty one)"}


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        node = api.get(node, step) if isinstance(step, str) else (
            node[step] if isinstance(node, list) and 0 <= step < len(node) else None)
    return node


def is_empty(entry: object, kind: str = "ship") -> bool:
    """Whether ``entry`` is an empty slot of ``kind`` (it names no model; a companion's, no
    creature)."""
    if kind == "companion":
        return _no_creature(entry)
    if kind == "frigate":               # a fleet holds no empty entries: it grows as it is filled
        return not isinstance(entry, dict) or not entry
    model = api.get(entry, *_MODEL.get(kind, ("Resource", "Filename")))
    return not (isinstance(model, str) and model.strip())


def free_slot(root: dict, context: str, kind: str) -> int | None:
    """The first empty entry of the destination's list for ``kind``; None when it is full. A
    squadron slot counts only when the squadron has unlocked it."""
    psd = _node(root, psd_path(root, context))
    entries = api.items(psd, COPYABLE[kind])
    unlocked = api.items(psd, "SquadronUnlockedPilotSlots") if kind == "pilot" else None
    return next((i for i, e in enumerate(entries) if is_empty(e, kind) and (
        unlocked is None or (i < len(unlocked) and unlocked[i] is True))), None)


#: The list that says which slots are unlocked, by kind (the game sells the others).
UNLOCKED = {"pilot": "SquadronUnlockedPilotSlots", "companion": "UnlockedPetSlots"}
#: The kinds :func:`room_count` counts the places of (saveindex.ROOM_KINDS; a corvette's are
#: a ship's).
COUNTED = ("multitool", "ship", "pilot", "companion")


def room_count(root: dict, context: str, kind: str) -> int:
    """How many more of ``kind`` (one of :data:`COUNTED`, or a corvette) fit in ``context``
    of ``root``, as :func:`slot_for` finds them one at a time: its empty slots, and a squadron
    pilot's or a companion's empty ones it unlocks first (a save that cannot take every one of
    several refuses them all at once). Raises
    ``EditError`` for a game the save has not."""
    kind = "ship" if kind == "corvette" else kind
    psd = _node(root, psd_path(root, context))
    if kind == "companion":
        flags = api.items(psd, UNLOCKED[kind])
        return sum(1 for i, pet in enumerate(api.items(psd, "Pets"))
                   if _no_creature(pet) and i < len(flags) and isinstance(flags[i], bool))
    entries = api.items(psd, COPYABLE[kind])
    if kind != "pilot":
        return sum(1 for e in entries if is_empty(e, kind))
    flags = api.items(psd, UNLOCKED[kind])     # unlocked, or locked and unlocked for it
    return sum(1 for i, e in enumerate(entries)
               if is_empty(e, kind) and i < len(flags) and isinstance(flags[i], bool))


def locked_slot(psd: object, kind: str, empty) -> int | None:
    """The first slot of ``kind`` that is empty (``empty(entry)``) but not unlocked yet; None
    when there is none. S24: rather than refuse, offer to unlock it."""
    flags = api.items(psd, UNLOCKED[kind])
    entries = api.items(psd, "Pets" if kind == "companion" else COPYABLE[kind])
    return next((i for i, e in enumerate(entries) if empty(e) and i < len(flags)
                 and flags[i] is False), None)


def unlock_pilot_slot(root: dict, context: str = "base") -> Edit:
    """The next locked squadron pilot slot unlocked on its own, as the game sells them in
    order, no pilot put in it (need 42: "open the locked slots without moving or copying a
    pilot into them")."""
    where = psd_path(root, context)
    flags = api.items(_node(root, where), UNLOCKED["pilot"])
    slot = next((i for i, f in enumerate(flags) if f is False), None)
    if slot is None:
        raise EditError("Every squadron pilot slot of this save is unlocked already.")
    return Edit(f"unlock squadron pilot slot {slot + 1}",
                (api.Replace(where + (UNLOCKED["pilot"], slot), api.dumps(True)),))


def _unlock(psd_path_: tuple, kind: str, slot: int) -> tuple[api.Replace, str]:
    """The change that unlocks ``slot``, and the question asked before it is made."""
    what = "companion slot" if kind == "companion" else "squadron pilot slot"
    return (api.Replace(psd_path_ + (UNLOCKED[kind], slot), api.dumps(True)),
            f"That save has no free {what}. Unlock one there ({what} {slot + 1}), as the "
            f"game would sell it, and put it in?")


def holds_egg(node: object) -> bool:
    """Whether ``node`` (an entry) holds an egg's item, ``^EGG<n>``: it names the egg of
    ``Eggs[n-1]`` of its own save, so it never travels to another one."""
    if isinstance(node, dict):
        item = api.get(node, "Id")
        if isinstance(item, str) and item.startswith("^EGG") and item[4:].isascii() and item[4:].isdigit():
            return True
        return any(holds_egg(v) for v in node.values())
    if isinstance(node, list):
        return any(holds_egg(v) for v in node)
    return False


def _no_egg(entry: object, kind: str) -> None:
    if holds_egg(entry):
        what = A[kind][2:] if kind in A else kind
        raise EditError(f"This {what} holds an egg's item, which names its egg in this save, so "
                        f"the {what} cannot leave the save. Move the egg to the exosuit or the "
                        f"freighter first, then try again.")


def entry_of(source: dict, now: api.Asset) -> tuple[api.Asset, dict, object]:
    """``now`` (as :func:`find` gives it), its whole entry in the decoded save ``source``, and
    for a ship its ``ShipUsesLegacyColours`` flag (else None)."""
    if now.kind not in COPYABLE:
        raise EditError("Only multi-tools, ships, corvettes and squadron pilots can be copied to "
                        "another save so far.")
    if now.index is None:
        raise EditError("This one is not in a list a copy can go to.")
    entry = _node(source, now.where)
    if not isinstance(entry, dict) or is_empty(entry, now.kind):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    _no_egg(entry, now.kind)
    colour = None
    if now.kind in SHIPS:
        colours = api.items(_node(source, now.where[:-2]), "ShipUsesLegacyColours")
        colour = colours[now.index] if now.index < len(colours) else None
    return now, entry, colour


def look_index(slot: int) -> int:
    """Where the look of the ship in ``ShipOwnership[slot]`` is kept in
    ``CharacterCustomisationData``: ships 0-5 at 3-8, ships 6-11 at 17-22 (NomNom's rule; on
    the real saves every customised ship's look sits there, 2026-11-09)."""
    return slot + 3 if slot < 6 else slot + 11


def look_of(source: dict, now: api.Asset) -> dict | None:
    """The customised look of the ship ``now`` in ``source`` (an entry with nothing chosen
    for a ship never customised); None for another kind or when the save keeps none."""
    if now.kind not in SHIPS or now.index is None:
        return None
    looks = api.items(_node(source, now.where[:-2]), "CharacterCustomisationData")
    at = look_index(now.index)
    return looks[at] if at < len(looks) and isinstance(looks[at], dict) else None


#: The lists of a look that are empty when nothing was chosen.
_CHOSEN = ("DescriptorGroups", "Colours", "TextureOptions", "BoneScales")


def blank_look(psd: object) -> dict | None:
    """A look with nothing chosen, as the save ``psd`` (a PlayerStateData) keeps one for a
    ship never customised: from a ship's place only (the other places hold other kinds'
    looks, with their own presets: an exocraft's, the fishing rod's, on every real save
    2026-11-09); None when it keeps none."""
    looks = api.items(psd, "CharacterCustomisationData")
    ships = sorted({look_index(i) for i in range(12)} & set(range(len(looks))))
    presets = {api.get(looks[at], "SelectedPreset") for at in ships if isinstance(looks[at], dict)}
    for at in ships + [i for i in range(len(looks)) if i not in ships]:
        look = looks[at]
        if isinstance(look, dict) and api.get(look, "SelectedPreset") in presets \
                and all(api.get(look, "CustomData", f) == [] for f in _CHOSEN):
            return look         # every ship's place in use: another place with a ship's preset
    return None


def _look_change(psd_path_: tuple, psd: object, slot: int, look: dict | None) -> list:
    """The change that gives ship slot ``slot`` the look ``look`` (None: nothing chosen, so a
    look left there by a ship the slot held before is not taken over)."""
    looks = api.items(psd, "CharacterCustomisationData")
    at = look_index(slot)
    wanted = look if isinstance(look, dict) else blank_look(psd)
    if wanted is None or at >= len(looks) or looks[at] == wanted:
        return []
    return [api.Replace(psd_path_ + ("CharacterCustomisationData", at), api.dumps(wanted))]


def slot_for(target: dict, context: str, kind: str,
             chosen: int | None = None) -> tuple[int, list, str]:
    """The slot of ``kind`` in ``context`` of the decoded save ``target`` that an entry goes
    into: a free one, else (a squadron pilot, a companion) an empty one unlocked for it, with
    the change that unlocks it and the question to ask first. ``chosen``: that slot (a ship's,
    the Ship slots page's paste), which must be empty. Raises ``EditError``."""
    psd = psd_path(target, context)
    if chosen is not None:
        entries = api.items(_node(target, psd), COPYABLE[kind])
        if kind not in SHIPS or not (isinstance(chosen, int) and 0 <= chosen < len(entries)):
            raise EditError("That save has no such slot.")
        if not is_empty(entries[chosen], kind):
            raise EditError("That slot holds a ship now: choose an empty slot.")
        return chosen, [], ""
    if kind == "companion":
        return _pet_target(_node(target, psd), psd)
    slot = free_slot(target, context, kind)
    if slot is not None:
        return slot, [], ""
    if kind == "pilot":
        slot = locked_slot(_node(target, psd), kind, lambda e: is_empty(e, kind))
        if slot is not None:
            unlock, ask = _unlock(psd, kind, slot)
            return slot, [unlock], ask
    raise EditError(f"That save has no free {_SLOT[kind]}.")


def place_entry(target: dict, kind: str, entry: dict, colour: object, what: str,
                context: str = "base", look: dict | None = None,
                chosen: int | None = None) -> Edit:
    """The edit (worded ``what``) that puts ``entry``, a whole entry of ``kind``, into the
    first free slot of ``context`` in the decoded save ``target``; a ship's colour flag and
    its look go with it (the look also when nothing was chosen: one left there by a ship the
    slot held before is not taken over)."""
    if kind in SHIPS and seedless(entry):        # it would come back empty (:data:`SEEDLESS`)
        raise EditError(SEEDLESS)
    psd = psd_path(target, context)
    slot, changes, ask = slot_for(target, context, kind, chosen)
    changes = list(changes)
    changes.append(api.Replace(psd + (COPYABLE[kind], slot), api.dumps(entry)))
    if kind in SHIPS:
        held = api.items(_node(target, psd), "ShipUsesLegacyColours")
        if isinstance(colour, bool) and slot < len(held) and held[slot] != colour:
            changes.append(api.Replace(psd + ("ShipUsesLegacyColours", slot), api.dumps(colour)))
        changes += _look_change(psd, _node(target, psd), slot, look)
    return Edit(what, tuple(changes), ask)


def _key(name: str) -> str:
    """The save's key for the readable field ``name``."""
    return next(iter(json.loads(api.dumps_named({name: 0}))))


#: The type of the base record that holds a corvette's interior.
INTERIOR = "PlayerShipBase"


def _interiors(psd: object, slot: int) -> list[int]:
    """Where in ``PersistentPlayerBases`` of ``psd`` the interiors naming ship slot ``slot``
    are (the game finds a corvette's by its slot, in ``UserData``)."""
    return [i for i, b in enumerate(api.items(psd, "PersistentPlayerBases"))
            if api.get(b, "BaseType", "PersistentBaseTypes") == INTERIOR
            and api.get(b, "UserData") == slot]


def interior_of(psd: object, slot: int) -> int:
    """Where the interior of the corvette in ship slot ``slot`` is. Raises ``EditError`` when
    no base record names that slot, or two do."""
    found = _interiors(psd, slot)
    if not found:
        raise EditError("The game finds no interior for this corvette in its save (no base "
                        "record names its ship slot), so it is not copied.")
    if len(found) > 1:
        raise EditError("Two interiors in its save name this corvette's ship slot; Savecraft "
                        "cannot tell which is its own, so it is not copied.")
    return found[0]


def unknown_parts(record: object, data) -> list[str]:
    """The ids of the parts of the corvette interior ``record`` (its design's ``Objects``) the
    game data ``data`` does not know, as a stack's item is checked (a corvette from a newer
    save would otherwise have its parts unchecked against this game): a newer game's part,
    which an older game removes when it loads the save;
    [] without game data. A part is known as a base part (items.basepart: every one of game
    7.16's 866 corvette parts is one), as any base object where the export carries them all
    (assets.base_objects; the kit leaves it out), or as the workshop's own grid and Auto-Power
    part, which no item names (construction.WORKSHOP_OWN)."""
    if data is None:
        return []
    from .construction import WORKSHOP_OWN
    try:
        objects = data.table("assets.base_objects")
    except (AttributeError, OSError, ValueError):   # GameDataError: as if not there
        objects = {}
    out: list[str] = []
    for o in api.items(record, "Objects"):
        oid = api.get(o, "ObjectID") if isinstance(o, dict) else None
        if not isinstance(oid, str) or oid in WORKSHOP_OWN:
            continue
        bare = oid.lstrip("^")
        if bare and bare not in out and bare not in objects \
                and data.item(bare, "Product") is None:
            out.append(bare)
    return out


def parts_refused(record: object, data) -> None:
    """Refuse a corvette whose interior ``record`` holds a part the game data ``data`` does
    not know (:func:`unknown_parts`), naming them: refused, not dropped, as an unknown item
    is, since what a design is without one of its parts is not known."""
    unknown = unknown_parts(record, data)
    if unknown:
        shown = ", ".join(unknown[:5]) + (" ..." if len(unknown) > 5 else "")
        raise EditError(f"That corvette's design holds parts this game version does not know "
                        f"({shown}); nothing was changed.")


def _interior_change(source: dict, now: api.Asset, target: dict, context: str,
                     slot: int) -> list:
    """The change that gives the target the interior of the corvette ``now`` of ``source``,
    naming ship slot ``slot`` and owned by the target's player: over an interior left behind
    on that empty slot by a corvette it held before, else at the end of its bases."""
    node = _node(source, now.where[:-2])
    record = _copy.deepcopy(api.items(node, "PersistentPlayerBases")[interior_of(node, now.index)])
    record[_key("UserData")] = slot
    try:
        # the target's platform's owner first (a cross-save player has both)
        raw = api.rehomed(record, target, context, platform=TARGET_PLATFORM.get())
    except api.EditRefused:
        raise EditError("That save has no base of yours yet (not even a freighter), so the "
                        "corvette's interior cannot be made yours there.") from None
    return _interior_placed(target, context, slot, raw)


def interior_from_file(record: dict, target: dict, context: str, slot: int,
                       aside: bool = False) -> list:
    """The change that puts a corvette's interior from a file (``record``: a base record
    with no ownership data) into the target, naming ship slot ``slot`` and made the target's
    player's own now (in the core: ``api.owned``), as :func:`_interior_change` puts one."""
    import time
    record = _copy.deepcopy(record)
    record[_key("UserData")] = slot
    try:
        raw = api.owned(record, target, context, made=int(time.time()),
                        platform=TARGET_PLATFORM.get())
    except api.EditRefused as exc:
        if "no base" in str(exc):
            raise EditError("That save has no base of yours yet (not even a freighter), so the "
                            "corvette's interior cannot be made yours there.") from None
        raise EditError("That file's corvette interior is not one Savecraft can put in.") from None
    return _interior_placed(target, context, slot, raw, aside)


#: A design kept aside names a slot number from here on (shipslots.ASIDE_FROM).
ASIDE_FROM = 1000


def spare_numbers(psd: object) -> Iterator[int]:
    """Slot numbers no design names, from :data:`ASIDE_FROM` on: where a design is kept aside
    (no ship has them, so the game ignores it)."""
    used = {api.get(b, "UserData") for b in api.items(psd, "PersistentPlayerBases")}
    n = ASIDE_FROM
    while True:
        if n not in used:
            yield n
        n += 1


def _interior_placed(target: dict, context: str, slot: int, raw: bytes,
                     aside: bool = False) -> list:
    """The change that puts the interior ``raw`` (as the core wrote it) into the target for
    ship slot ``slot``: over one left behind on that empty slot, else at the end. ``aside``:
    the ones left behind are kept aside (:func:`spare_numbers`) and it goes at the end (the
    Ship slots page: nothing the player made is lost)."""
    psd = psd_path(target, context)
    there = _node(target, psd)
    if not isinstance(api.get(there, "PersistentPlayerBases"), list):
        raise EditError("That save keeps no bases, so it has no place for a corvette's "
                        "interior.")
    left = _interiors(there, slot)
    if aside and left:
        spare = spare_numbers(there)
        return [api.Replace(psd + ("PersistentPlayerBases", i, "UserData"), api.dumps(next(spare)))
                for i in left] + [api.Insert(psd + ("PersistentPlayerBases",),
                                             len(api.items(there, "PersistentPlayerBases")), raw)]
    if len(left) > 1:
        raise EditError("Two interiors in that save name its free ship slot; Savecraft cannot "
                        "tell which to replace.")
    if left:
        return [api.Replace(psd + ("PersistentPlayerBases", left[0]), raw)]
    return [api.Insert(psd + ("PersistentPlayerBases",),
                       len(api.items(there, "PersistentPlayerBases")), raw)]


#: Where a save left its exocraft: the target keeps its own (the copy is summoned from there).
_EXOCRAFT_PLACE = ("Location", "Position", "Direction")
#: Where an exocraft's look is in CharacterCustomisationData, by its place in VehicleOwnership
#: (from the game data: Bike 9, Truck 10, WheeledBike 11, Hovercraft 12, Submarine 13,
#: Mech 14; the Buggy's at 1, Vehicle; both "likely").
EXOCRAFT_LOOK = {0: 1, 1: 9, 2: 10, 3: 11, 4: 12, 5: 13, 6: 14}


def copy_exocraft(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
                  whence: str = "in from another save", names=None) -> Edit:
    """The edit that puts the exocraft ``asset`` of ``source`` (its name, model, inventories
    and cargo) into the slot of its type in ``target``, in place of the exocraft there; where
    the target left its own stays. ``names``: a technology's id -> the name the game shows
    (None when not known), for the question; else ids."""
    context = asset.context if context is None else context
    now = find(source, asset)
    entry = _node(source, now.where)
    if not isinstance(entry, dict) or now.index is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    _no_egg(entry, "exocraft")
    psd = psd_path(target, context)
    held = api.items(_node(target, psd), "VehicleOwnership")
    there = held[now.index] if now.index < len(held) else None
    if not isinstance(there, dict):
        raise EditError("That save keeps no slot for this exocraft.")
    if set(there) != set(entry):
        raise EditError("That save keeps its exocraft with other fields; it was written by "
                        "another game version.")
    used = next((a for a in api.assets_of(target) if (a.context, a.kind, a.index) == (
        context, "exocraft", now.index)), None)
    if used is None:                    # S21: only over the target's own of its type
        raise EditError("That save has none of this type yet: summon one there in the game "
                        "first. Savecraft copies an exocraft only over that save's own of the "
                        "same type.")
    wanted = _copy.deepcopy(entry)
    for name in _EXOCRAFT_PLACE:        # it is summoned from where the target left its own
        key = _key(name)
        if key in there:
            wanted[key] = there[key]
    if wanted == there:
        raise EditError("That save holds this exocraft already, as it is here.")
    label = f"'{now.name}'" if now.name else "an exocraft"
    own = f"its own '{used.name}'" if used.name else "its own"
    instead = f", in place of '{used.name}'" if used.name else ", in place of that save's own"
    says = [f"That save keeps one exocraft of each type: this copy takes the place of {own} "
            f"(its name, inventories, technology and cargo)."]
    missing = _unlearned(source, now, _node(target, psd))
    if missing and names is not None:
        missing = list(dict.fromkeys(names(t) or t for t in missing))     # one name once
    if missing:
        says.append(f"That save has no recipe for {', '.join(missing)}: the copy brings "
                    f"{'them' if len(missing) > 1 else 'it'} installed, but that save cannot "
                    f"build {'them' if len(missing) > 1 else 'it'} again.")
    changes = [api.Replace(psd + ("VehicleOwnership", now.index), api.dumps(wanted))]
    at = EXOCRAFT_LOOK.get(now.index)
    if at is not None:                  # its look goes with it, in place of the target's
        mine = api.items(_node(source, now.where[:-2]), "CharacterCustomisationData")
        theirs = api.items(_node(target, psd), "CharacterCustomisationData")
        if at < len(mine) and at < len(theirs) and isinstance(mine[at], dict) \
                and isinstance(theirs[at], dict) and set(mine[at]) == set(theirs[at]) \
                and mine[at] != theirs[at]:
            changes.append(api.Replace(psd + ("CharacterCustomisationData", at),
                                       api.dumps(mine[at])))
            says[0] = says[0].replace("(its name,", "(its name, look,")
    return Edit(f"copy exocraft {label} {whence}{instead}", tuple(changes),
                " ".join(says) + " Go ahead?")


def _bare(item: str) -> str:
    """A technology's id without ``^`` or a procedural seed (``#12345``)."""
    return item.lstrip("^").split("#", 1)[0]


def _unlearned(source: dict, now: api.Asset, target_psd: object) -> list[str]:
    """The technology installed in the exocraft ``now`` of ``source`` that the target's
    player has not learned (``KnownTech``), by id, in order. An upgrade module (procedural,
    ``^ID#seed``) is bought, never a learned recipe: it is not one."""
    known = {_bare(t) for t in api.items(target_psd, "KnownTech") if isinstance(t, str)}
    out: list[str] = []
    for inv in api.inventories_of(source):
        if tuple(inv.where[:len(now.where)]) != tuple(now.where):
            continue
        for slot in inv.slots:
            if slot.kind == "Technology" and slot.item and "#" not in slot.item \
                    and _bare(slot.item) not in known and _bare(slot.item) not in out:
                out.append(_bare(slot.item))
    return out


#: What "the freighter" is in a save: the game's own
#: freighter record (GcFreighterSaveData's 13 fields) and its captain, name and engine effect.
#: Its fleet and squadron are the player's, not the freighter's: they stay.
FREIGHTER_FIELDS = ("CurrentFreighter", "CurrentFreighterHomeSystemSeed", "FreighterLayout",
                    "FreighterCargoLayout", "FreighterInventory", "FreighterInventory_TechOnly",
                    "FreighterInventory_Cargo", "FreighterLastSpawnTime",
                    "FreighterUniverseAddress", "FreighterDismissed", "FreighterMatrixAt",
                    "FreighterMatrixUp", "FreighterMatrixPos", "CurrentFreighterNPC",
                    "PlayerFreighterName", "FreighterEngineEffect")
#: Its looks in CharacterCustomisationData: Freighter, PirateFreighter (both kept, 3.1).
FREIGHTER_LOOKS = (15, 23)
_NOT_A_FREIGHTER = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def packed_address(ua: object) -> int | None:
    """A UniverseAddress as a base's GalacticAddress holds it (3.1: checked on every
    settlement and freighter teleporter of the real saves); None when it is not one."""
    g = api.get(ua, "GalacticAddress")
    parts = [api.get(g, k) for k in ("PlanetIndex", "SolarSystemIndex", "VoxelY", "VoxelZ",
                                     "VoxelX")] + [api.get(ua, "RealityIndex")]
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in parts):
        return None
    planet, system, y, z, x, reality = parts
    return ((planet & 0xF) << 52) | ((system & 0xFFF) << 40) | ((reality & 0xFF) << 32) \
        | ((y & 0xFF) << 24) | ((z & 0xFFF) << 12) | (x & 0xFFF)


#: The bases copied alone, and how many of each the game lets a player claim (checked
#: only when a base is claimed, never at load).
BASE_LIMITS = {"HomePlanetBase": 400, "PlayerSpaceBase": 100}
#: A claimed space station: copied alone too, by its own
#: rules (:func:`place_station`).
STATION = "PlayerSpaceStationBase"
#: Every base copied alone.
COPIED_BASES = frozenset({*BASE_LIMITS, STATION})
#: How many stations the game lets a player claim (checked only when claiming).
STATION_LIMIT = 600
#: A copy sends nothing to the game's server (asked every time, ticked; not a
#: once-a-session warning)
STATION_WARNING = (
    "A copied station is yours in that save only: Savecraft does not claim it on the game's "
    "server (where another player may be its director), so it adds nothing to your "
    "alliance's stations. In that save, do not use Upload Base, Reset or Claim Station on "
    "it: each of those sends it to the server.")
#: Another player's station a save knows of (2.6, check 3).
_OTHERS_STATIONS = ("FriendsSpaceStationBase", "ExternalSpaceStationBase")
_PLANET_BITS = 0xF << 52
#: A base's computer (2.2.1: every real base has exactly one).
BASE_COMPUTERS = ("^BASE_FLAG", "^SB_BEACON")
_TOO_NEAR, _NEAR = 300.0, 1050.0        # 2.3: the game's claim radii
_FEATURED = 2000.0                      # 2.3: no one claims or builds this near a featured base


def _same_ground(kind: str, other: object) -> bool:
    """Whether a base of the type ``other`` counts in the claim test of a base of ``kind``: on
    a planet every planet base, the player's own, another player's, a friend's or one the
    game made (2.3: type 0 or mask 0xC14); in space the space bases."""
    if not isinstance(other, str):
        return False
    return "Planet" in other if kind == "HomePlanetBase" else "SpaceBase" in other


def unpacked_address(packed: int, template: object) -> dict:
    """A UniverseAddress for the packed address ``packed``, in the shape of ``template`` (one
    the save holds): the voxels as the signed numbers the game keeps."""
    def signed(value: int, bits: int) -> int:
        return value - (1 << bits) if value >= 1 << (bits - 1) else value
    out = _copy.deepcopy(template) if isinstance(template, dict) else {}
    out[_key("RealityIndex")] = (packed >> 32) & 0xFF
    g = out.get(_key("GalacticAddress"))
    g = dict(g) if isinstance(g, dict) else {}
    g[_key("VoxelX")] = signed(packed & 0xFFF, 12)
    g[_key("VoxelZ")] = signed((packed >> 12) & 0xFFF, 12)
    g[_key("VoxelY")] = signed((packed >> 24) & 0xFF, 8)
    g[_key("SolarSystemIndex")] = (packed >> 40) & 0xFFF
    g[_key("PlanetIndex")] = (packed >> 52) & 0xF
    out[_key("GalacticAddress")] = g
    return out


def number(value: object) -> int | None:
    """A packed address as a number: saves write a long one as "0x" hex text."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 16) if value.lower().startswith("0x") else int(value)
        except ValueError:
            return None
    return None


def _distance(a: object, b: object) -> float:
    if not (isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in (*a, *b))):
        return float("inf")
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def copy_base(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
              whence: str = "in from another save") -> Edit:
    """The edit that adds a copy of the planet or space base ``asset`` of ``source`` to
    ``target``: the record made the target
    player's in the core, its teleporter with it (:func:`place_base`)."""
    now = find(source, asset)
    if now.model not in COPIED_BASES:
        raise EditError("Only a planet base, a space base or a space station is copied alone: "
                        "a freighter's goes with its freighter, a corvette's with its corvette.")
    record = _node(source, now.where)
    if not isinstance(record, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    s_psd = _node(source, psd_path(source, now.context))
    if now.model == STATION:
        return place_station(target, now.context if context is None else context, record,
                             station_teleporter(s_psd, record),
                             lambda copied, ctx: api.rehomed(copied, target, ctx,
                                                             platform=TARGET_PLATFORM.get()),
                             f"copy station {_base_label(record)} {whence}")
    return place_base(target, now.context if context is None else context, record,
                      base_teleporter(s_psd, record), terrain_of(s_psd, record),
                      lambda copied, ctx: api.rehomed(copied, target, ctx,
                                                      platform=TARGET_PLATFORM.get()),
                      f"copy base {_base_label(record)} {whence}",
                      api.items(s_psd, "TeleportEndpoints"))


def _base_label(record: object) -> str:
    name = api.get(record, "Name")
    return f"'{name}'" if isinstance(name, str) and name else "a base"


def system_of(packed: int) -> int:
    """A packed address without its planet: a system's, which is its station's."""
    return packed & ~_PLANET_BITS


def station_teleporter(psd: object, record: object) -> dict | None:
    """The ``Spacestation`` teleporter of ``psd`` to the station base ``record``'s station."""
    where = number(api.get(record, "GalacticAddress"))
    if where is None:
        return None
    return next((e for e in api.items(psd, "TeleportEndpoints")
                 if api.get(e, "TeleporterType") == "Spacestation"
                 and system_of(packed_address(api.get(e, "UniverseAddress")) or 0)
                 == system_of(where)), None)


def place_station(target: dict, context: str, record: dict, port: object, make,
                  what: str) -> Edit:
    """The edit that adds the claimed space station ``record`` to ``target``'s ``context``
    : kept as it is, its address exactly (the station is the
    system: planet 0), its server id and last editor emptied, made the target player's in the
    core (``make(copied, context)``, as :func:`place_base`); ``port``, the source's
    Spacestation teleporter, goes in unchanged when the target has none for that station.
    Refused when the game would drop it (no place, no parts), for an address that is not a
    station's, and when the target has that station already (two load, one shows, the other
    stays hidden for good: 2.5.1). Asked first always (a copy is no claim on the game's
    server), when another player's station is there (2.6, 3), and at the claim limit."""
    where, at = number(api.get(record, "GalacticAddress")), api.get(record, "Position")
    if where is None or not 0 <= where < 1 << 64:
        raise EditError("The station's address is not one the game reads; it is not copied.")
    if where & _PLANET_BITS:
        raise EditError("That address is a planet's, not a station's (a station's is its "
                        "system's); it is not copied.")
    if not (isinstance(at, list) and len(at) == 3 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in at) and any(at)):
        raise EditError("The station has no place, so the game would drop it.")
    if not api.items(record, "Objects"):
        raise EditError("The station has no parts, so the game would drop it.")
    t_path = psd_path(target, context)
    t_psd = _node(target, t_path)
    bases = api.get(t_psd, "PersistentPlayerBases")
    if not isinstance(bases, list):
        raise EditError("That save keeps no bases.")
    here = system_of(where)

    def at_station(b: object, kinds) -> bool:
        return isinstance(b, dict) and api.get(b, "BaseType", "PersistentBaseTypes") in kinds \
            and system_of(number(api.get(b, "GalacticAddress")) or 0) == here
    if any(at_station(b, (STATION,)) for b in bases):
        raise EditError("That save has this station already: two would load, only one shows, "
                        "and the other stays hidden for good.")
    # A copy sends nothing to the game's server, so it adds no station to the alliance;
    # in that save, these three would each send it
    asks = [STATION_WARNING]
    if any(at_station(b, _OTHERS_STATIONS) for b in bases):
        # whose claim it knows is not told here (the owner ids stay in the core): on real
        # saves it is mostly the player's own, made in another save
        asks.append("That save already knows this station as claimed (by you in another save, "
                    "or by another player): there, the copy is the one it uses.")
    stations = sum(1 for b in bases if isinstance(b, dict)
                   and api.get(b, "BaseType", "PersistentBaseTypes") == STATION)
    if stations >= STATION_LIMIT:
        asks.append(f"That save has {stations} stations, the most the game lets you claim: "
                    f"the copy loads, but no new one can be claimed there.")
    copied = _copy.deepcopy(record)
    for name, value in (("UserData", 0), ("IsReported", False), ("IsFeatured", False),
                        ("RID", ""), ("LastEditedById", ""), ("LastEditedByUsername", ""),
                        ("PlatformToken", "")):
        if _key(name) in copied:
            copied[_key(name)] = value
    try:
        raw = make(copied, context)
    except api.EditRefused as exc:
        if "no base" in str(exc):
            raise EditError("That save has no base of yours yet, so the station cannot be made "
                            "yours there.") from None
        raise EditError("That station cannot be made yours there.") from None
    changes: list = [api.Insert(t_path + ("PersistentPlayerBases",), len(bases), raw)]
    ports = api.get(t_psd, "TeleportEndpoints")
    if isinstance(port, dict) and isinstance(ports, list) and not any(
            api.get(e, "TeleporterType") == "Spacestation"
            and system_of(packed_address(api.get(e, "UniverseAddress")) or 0) == here
            for e in ports):
        changes.append(api.Insert(t_path + ("TeleportEndpoints",), len(ports), api.dumps(port)))
    return Edit(what, tuple(changes), " ".join(asks) + " Put it in?")


def base_teleporter(psd: object, record: object) -> dict | None:
    """The ``Base`` teleporter of ``psd`` at the base ``record``'s address and place."""
    where, at = number(api.get(record, "GalacticAddress")), api.get(record, "Position")
    return next((e for e in api.items(psd, "TeleportEndpoints")
                 if api.get(e, "TeleporterType") == "Base"
                 and packed_address(api.get(e, "UniverseAddress")) == where
                 and _distance(api.get(e, "Position"), at) < 1.0), None)


def terrain_of(psd: object, record: object) -> list | bool:
    """The terrain buffers of the planet base ``record``'s planet in ``psd`` (every buffer of
    its address: a buffer is the planet's, not the base's)."""
    from . import terrain
    where = number(api.get(record, "GalacticAddress"))
    if api.get(record, "BaseType", "PersistentBaseTypes") != "HomePlanetBase" or where is None:
        return []
    found = terrain.buffers_at(api.get(psd, "TerrainEditData"), where)
    return True if found is None else found         # True: its edits cannot come


#: What every copied base says: a copy is a new base, never uploaded, and the game keeps no
#: mark of an upload on the player's own base, so it cannot be told whose original was.
UPLOADED_COPY_WARNING = warning("If you uploaded the original base, don't upload this copy too.")


def place_base(target: dict, context: str, record: dict, port: object, terrain: object,
               make, what: str, more_ports: list = ()) -> Edit:
    """The edit that adds the base ``record`` to ``target``'s ``context``: refused without a
    place (the game drops it), without exactly one base computer, within 300 u of a base the
    game weighs on a claim there (2000 u of a featured one); asked first between 300 and
    1050 u, at the claim limit, when older terrain edits of the target make room for its own,
    and when they stay behind (``terrain``). ``make``
    gives the record the target player's owner in the core (``make(copied, context)``:
    ``api.rehomed``, or ``api.owned`` for a file's); ``port`` is its teleporter, else one is
    built as the game builds it (in the shape of the target's, or of ``more_ports``).
    ``terrain``: its planet's terrain buffers, which go with it (terrain.added) unless they
    cannot (then it asks); True for edits that cannot come at all."""
    kind = api.get(record, "BaseType", "PersistentBaseTypes")
    if kind not in BASE_LIMITS:
        raise EditError("Only a planet base or a space base is copied alone: a freighter's goes "
                        "with its freighter, a corvette's with its corvette.")
    where, at = number(api.get(record, "GalacticAddress")), api.get(record, "Position")
    if where is None or not 0 <= where < 1 << 64:          # a value the game reads
        raise EditError("The base's address is not one the game reads; it is not copied.")
    if not (isinstance(at, list) and len(at) == 3 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in at)
            and any(at)):
        raise EditError("The base has no place on its planet, so the game would drop it.")
    objects = api.items(record, "Objects")
    computers = sum(1 for o in objects if api.get(o, "ObjectID") in BASE_COMPUTERS)
    if computers != 1:
        raise EditError("The base has " + ("no base computer" if not computers else
                        "two base computers") + ", which the game finds it by; it is not "
                        "copied.")
    t_path = psd_path(target, context)
    t_psd = _node(target, t_path)
    bases = api.get(t_psd, "PersistentPlayerBases")
    if not isinstance(bases, list):
        raise EditError("That save keeps no bases.")
    # every copied base: the game never marks the player's own base as uploaded, so
    # whether the original was cannot be told; asked once a session
    asks = [UPLOADED_COPY_WARNING]
    mine = [b for b in bases if isinstance(b, dict)
            and api.get(b, "BaseType", "PersistentBaseTypes") in BASE_LIMITS]
    # every base the game weighs on a claim there: also other players'
    there = [b for b in bases if isinstance(b, dict)
             and _same_ground(kind, api.get(b, "BaseType", "PersistentBaseTypes"))
             and number(api.get(b, "GalacticAddress")) == where]
    featured = [_distance(api.get(b, "Position"), at) for b in there
                if api.get(b, "IsFeatured") is True]
    if featured and min(featured) < _FEATURED:
        raise EditError(f"That save holds a featured base within {int(_FEATURED)} u of where "
                        f"this one stands; the game lets no one build that close.")
    near = sorted((_distance(api.get(b, "Position"), at), b in mine) for b in there)
    if near and near[0][0] < _TOO_NEAR:
        whose = "of its own" if near[0][1] else "(another player's)"
        raise EditError(f"That save has a base {whose} on that planet within "
                        f"{int(_TOO_NEAR)} u of where this one stands; the game refuses a base "
                        f"that close.")
    if near and near[0][0] < _NEAR:
        whose = "of its own" if near[0][1] else "(another player's)"
        asks.append(f"That save has a base {whose} {int(near[0][0])} u from where this one "
                    f"stands; the two overlap.")
    same_kind = sum(1 for b in mine if api.get(b, "BaseType", "PersistentBaseTypes") == kind)
    if same_kind >= BASE_LIMITS[kind]:
        asks.append(f"That save has {same_kind} bases of this kind, the most the game lets you "
                    f"claim: the copy loads, but no new one can be claimed there.")
    ground: list = []
    if kind != "HomePlanetBase":
        terrain = None                  # a space base has no ground
    if isinstance(terrain, list) and terrain and where is not None:
        from . import terrain as terrain_
        put = terrain_.added(api.get(t_psd, "TerrainEditData"), t_path + ("TerrainEditData",),
                             terrain, where)
        ground = put.changes
        if put.why:
            asks.append(f"Its terrain edits (the ground dug or flattened under it) stay behind: "
                        f"{put.why}. Some parts may float or sink into the ground.")
        if put.dropped:
            asks.append(f"That save's store of terrain edits is full: to make room for this "
                        f"base's, {put.dropped} older terrain edits of that save go: the least "
                        f"recently made ones that are not protected, which the game itself "
                        f"drops first when its store is full.")
        if put.bare:
            asks.append(f"That save has {put.protected} protected terrain buffers, and the "
                        f"game protects {terrain_.CAP} at most: {put.bare} of this base's are "
                        f"not protected, so the game may drop them first when its store of "
                        f"terrain edits is full.")
    elif terrain is True:
        asks.append("Its terrain edits (the ground dug or flattened under it) stay in its own "
                    "save, so some parts may float or sink into the ground.")
    copied = _copy.deepcopy(record)
    for name, value in (("UserData", 0), ("IsReported", False), ("IsFeatured", False)):
        if _key(name) in copied:
            copied[_key(name)] = value
    try:
        raw = make(copied, context)
    except api.EditRefused as exc:
        if "no base" in str(exc):
            raise EditError("That save has no base of yours yet, so the base cannot be made "
                            "yours there.") from None
        raise EditError("That base cannot be made yours there.") from None
    changes: list = [api.Insert(t_path + ("PersistentPlayerBases",), len(bases), raw),
                     *ground]
    ports = api.get(t_psd, "TeleportEndpoints")
    if port is None and isinstance(ports, list) and where is not None:
        port = _built_teleporter(record, where, list(ports), list(more_ports))
    if port is not None and isinstance(ports, list) and not any(
            api.get(e, "TeleporterType") == "Base"
            and packed_address(api.get(e, "UniverseAddress")) == where
            and _distance(api.get(e, "Position"), at) < 1.0 for e in ports):
        changes.append(api.Insert(t_path + ("TeleportEndpoints",), len(ports), api.dumps(port)))
    ask = " ".join(asks) + " Put it in?" if asks else ""
    return Edit(what, tuple(changes), ask)


def _built_teleporter(record: dict, where: int, ports: list, more: list = ()) -> dict | None:
    """A base's teleporter built as the game builds one: Base, the base's address, its place,
    facing its forward, its name, the warp offset on, not featured or a favourite, in the shape
    of one of ``ports`` (the target's first, then the source's: its alliance as there; every
    real save holds some), else with those fields alone."""
    def first(found: list, base: bool):
        return next((e for e in found if isinstance(e, dict)
                     and (not base or api.get(e, "TeleporterType") == "Base")), None)
    # the target's own first, a Base one before any (its alliance), then the source's
    template = first(ports, True) or first(ports, False) or first(list(more), True) or \
        first(list(more), False)
    port = _copy.deepcopy(template) if template is not None else {
        _key(n): None for n in ("Position", "Facing", "TeleporterType", "Name",
                                "CalcWarpOffset", "IsFeatured", "IsFavourite")}
    port[_key("UniverseAddress")] = unpacked_address(
        where, template.get(_key("UniverseAddress")) if template is not None else None)
    for name, value in (("Position", api.get(record, "Position")),
                        ("Facing", api.get(record, "Forward")), ("TeleporterType", "Base"),
                        ("Name", api.get(record, "Name")), ("CalcWarpOffset", True),
                        ("IsFeatured", False), ("IsFavourite", False)):
        if _key(name) in port and value is not None:
            port[_key(name)] = _copy.deepcopy(value)
    return {k: v for k, v in port.items() if v is not None}


def address_value(packed: int) -> int | str:
    """A packed address as the game writes one: a number up to 53 bits, else "0x" and
    capital hex digits (real saves, 252 bases, 2026-11-10: JSON's safe range)."""
    return packed if packed < 1 << 53 else f"0x{packed:X}"


def _freighter_bases(psd: object) -> list[int]:
    return [i for i, b in enumerate(api.items(psd, "PersistentPlayerBases"))
            if api.get(b, "BaseType", "PersistentBaseTypes") == "FreighterBase"]


def _freighter_ports(psd: object) -> list[int]:
    return [i for i, e in enumerate(api.items(psd, "TeleportEndpoints"))
            if api.get(e, "TeleporterType") == "Freighter"]


def _has_freighter(psd: object) -> bool:
    model = api.get(psd, "CurrentFreighter", "Filename")
    return isinstance(model, str) and bool(model.strip()) and model.upper() != _NOT_A_FREIGHTER


def copy_freighter(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
                   whence: str = "in from another save", shown: tuple = ("", ""),
                   came: str = "") -> Edit:
    """The edit that gives ``target`` (in ``context``) the freighter of ``source`` in place of
    its own: its record, captain, name and engine
    effect, its two looks, its interior (the one FreighterBase, made the target player's in
    the core, at the freighter's packed address) and its teleporter. The target's fleet and
    squadron stay. Asks first when the target has a freighter (it is replaced). ``shown``:
    the names shown for the source's freighter and the target's when their saves keep none;
    ``came``: where it comes from, when not another save by its name."""
    if asset.index is not None:
        raise EditError("Only the freighter you fly can be copied.")
    find(source, asset)                 # the one listed, or it says so
    context = asset.context if context is None else context
    s_path, t_path = psd_path(source, asset.context), psd_path(target, context)
    spsd, tpsd = _node(source, s_path), _node(target, t_path)
    if not _has_freighter(spsd):
        raise EditError("That save has no freighter to copy.")
    for axis in ("FreighterMatrixAt", "FreighterMatrixUp"):
        v = api.get(spsd, axis)
        if not (isinstance(v, list) and any(isinstance(n, (int, float)) and n for n in v)):
            raise EditError("The save does not say where its freighter faces, so it is not "
                            "copied.")
    for field in FREIGHTER_FIELDS:
        if api.get(spsd, field) is None or api.get(tpsd, field) is None:
            raise EditError("That save keeps its freighter with other fields; it was written "
                            "by another game version.")
    s_bases, t_bases = _freighter_bases(spsd), _freighter_bases(tpsd)
    if len(s_bases) != 1:
        raise EditError("Its save holds " + ("no interior for its freighter" if not s_bases
                        else "two freighter interiors") + ", so it is not copied.")
    if len(t_bases) > 1 or len(_freighter_ports(tpsd)) > 1:
        raise EditError("That save holds two freighter interiors or teleporters; Savecraft "
                        "cannot tell which is its own.")
    if any(holds_egg(api.get(spsd, f)) for f in FREIGHTER_FIELDS):
        raise EditError("The freighter holds an egg's item, which names an egg of the save it "
                        "comes from; take the egg out of it first.")
    if any(holds_egg(api.get(tpsd, f)) for f in FREIGHTER_FIELDS):
        # its inventories are replaced: the egg would lose its item
        raise EditError("That save's freighter holds an egg's item, and the copy replaces its "
                        "inventories; take the egg out of it first.")
    changes: list = [api.Replace(t_path + (f,), api.dumps(api.get(spsd, f)))
                     for f in FREIGHTER_FIELDS]
    s_looks, t_looks = (api.items(p, "CharacterCustomisationData") for p in (spsd, tpsd))
    for i in FREIGHTER_LOOKS:
        if i < len(s_looks) and i < len(t_looks):
            changes.append(api.Replace(t_path + ("CharacterCustomisationData", i),
                                       api.dumps(s_looks[i])))
    ua = api.get(spsd, "FreighterUniverseAddress")
    record = _copy.deepcopy(api.items(spsd, "PersistentPlayerBases")[s_bases[0]])
    where = packed_address(ua)
    if where is not None:
        record[_key("GalacticAddress")] = address_value(where)
    try:
        raw = api.rehomed(record, target, context, platform=TARGET_PLATFORM.get())
    except api.EditRefused:
        raise EditError("That save has no base of yours yet, so the freighter's interior "
                        "cannot be made yours there.") from None
    bases = api.items(tpsd, "PersistentPlayerBases")
    if not isinstance(api.get(tpsd, "PersistentPlayerBases"), list):
        raise EditError("That save keeps no bases, so it has no place for a freighter's "
                        "interior.")
    changes.append(api.Replace(t_path + ("PersistentPlayerBases", t_bases[0]), raw) if t_bases
                   else api.Insert(t_path + ("PersistentPlayerBases",), len(bases), raw))
    if where is not None:               # its hired workers name the new interior
        for i, worker in enumerate(api.items(tpsd, "NPCWorkers")):
            if api.get(worker, "FreighterBase") is True and api.get(worker, "HiredWorker") is True \
                    and api.get(worker, "BaseUA") is not None:
                changes.append(api.Replace(t_path + ("NPCWorkers", i, "BaseUA"),
                                           api.dumps(address_value(where))))
    s_ports, t_ports = _freighter_ports(spsd), _freighter_ports(tpsd)
    if s_ports and isinstance(api.get(tpsd, "TeleportEndpoints"), list):
        port = _copy.deepcopy(api.items(spsd, "TeleportEndpoints")[s_ports[0]])
        port[_key("UniverseAddress")] = _copy.deepcopy(ua)
        raw_port = api.dumps(port)
        changes.append(api.Replace(t_path + ("TeleportEndpoints", t_ports[0]), raw_port)
                       if t_ports else api.Insert(t_path + ("TeleportEndpoints",),
                                                  len(api.items(tpsd, "TeleportEndpoints")),
                                                  raw_port))
    name = api.get(spsd, "PlayerFreighterName")
    label = f"'{name}'" if isinstance(name, str) and name else ""   # unnamed: "the freighter"
    ask = _replacing(source, target, spsd, tpsd, shown, came) if _has_freighter(tpsd) else ""
    return Edit(f"copy the freighter {label + ' ' if label else ''}{whence}", tuple(changes), ask)


def _save_called(root: dict) -> str:
    name = api.get(root, "CommonStateData", "SaveName")
    return name.strip() if isinstance(name, str) else ""


def _freighter_called(psd: dict, shown: str) -> str:
    """'Name': the one the player gave, else ``shown`` (the one the game makes up); "" for
    neither."""
    name = api.get(psd, "PlayerFreighterName")
    name = name if isinstance(name, str) and name else shown
    return f"'{name}'" if name else ""


def _replacing(source: dict, target: dict, spsd: dict, tpsd: dict, shown: tuple,
               came: str = "") -> str:
    """The question before the freighter of ``source`` replaces the one of ``target``, naming
    both saves and both freighters: "Hatchery Run's freighter
    'Northern Ark' is replaced by 'Ember Hope' from Builders Yard, ...". ``came``: where
    it comes from when not from another save by its name ("the slot's other save")."""
    there, here = _save_called(target), _save_called(source)
    theirs, mine = _freighter_called(spsd, shown[0]), _freighter_called(tpsd, shown[1])
    whose = f"{there}'s" if there else "That save's"
    whence = f" from {came}" if came else f" from {here}" if here and here != there else ""
    return (f"{whose} freighter{' ' + mine if mine else ''} is replaced by "
            f"{theirs or 'the freighter'}{whence}, with its interior and its inventories; "
            f"{whose if there else 'its'} frigates and squadron stay. The vault keeps the save "
            f"as it was. Copy it?")


#: The most frigates a fleet holds (the game's; the largest fleet on the real saves).
FLEET_LIMIT = 30


def copy_frigate(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
                 whence: str = "in from another save") -> Edit:
    """The edit that adds a copy of the frigate ``asset`` of ``source`` to the end of the
    fleet of ``target``, which needs a freighter for it to join."""
    context = asset.context if context is None else context
    now = find(source, asset)
    entry = _node(source, now.where)
    if not isinstance(entry, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    label = f"'{now.name}'" if now.name else "a frigate"
    return place_frigate(target, entry, f"copy frigate {label} {whence}", context)


def place_frigate(target: dict, entry: dict, what: str, context: str = "base") -> Edit:
    """The edit (worded ``what``) that adds the frigate ``entry`` to the end of the fleet of
    ``context`` in the decoded save ``target``, which needs a freighter for it to join."""
    psd = psd_path(target, context)
    node = _node(target, psd)
    if not freighter.owns(node):
        raise EditError("That save has no freighter for a frigate to join.")
    fleet = api.get(node, "FleetFrigates")
    if not isinstance(fleet, list):
        raise EditError("That save keeps no fleet a frigate can join.")
    if len(fleet) >= FLEET_LIMIT:
        raise EditError(f"That save's fleet is full ({FLEET_LIMIT} frigates).")
    if fleet and not any(isinstance(f, dict) and set(f) == set(entry) for f in fleet):
        raise EditError("That save keeps its frigates with other fields; it was written by "
                        "another game version.")
    return Edit(what, (api.Insert(psd + ("FleetFrigates",), len(fleet), api.dumps(entry)),))


#: The lists of frigate indices the game keeps per expedition and per expedition event
#: (the known set).
_FLEET_LISTS = ("ActiveFrigateIndices", "AllFrigateIndices", "DamagedFrigateIndices",
                "DestroyedFrigateIndices")
_EVENT_LISTS = ("AffectedFrigateIndices", "RepairingFrigateIndices")


def _frigate_refs(psd_path_: tuple, psd: object) -> list[tuple[tuple, object]]:
    """Every frigate index the expeditions keep: (its path, its value)."""
    out = []
    for e, trip in enumerate(api.items(psd, "FleetExpeditions")):
        here = psd_path_ + ("FleetExpeditions", e)
        for name in _FLEET_LISTS:
            out += [(here + (name, k), v) for k, v in enumerate(api.items(trip, name))]
        for v_, event in enumerate(api.items(trip, "Events")):
            there = here + ("Events", v_)
            for name in _EVENT_LISTS:
                out += [(there + (name, k), v) for k, v in enumerate(api.items(event, name))]
    return out


def move_frigate(source: dict, asset: api.Asset, target: dict,
                 context: str | None = None) -> tuple[Edit, Edit]:
    """The two edits that move a frigate onto the end of the target's fleet: (the source's,
    the target's). It leaves its fleet, and every index the source's expeditions keep past
    it moves down one, so each still names its own frigate; one on an expedition stays."""
    arrive = copy_frigate(source, asset, target, context)
    now = find(source, asset)
    psd_source = now.where[:-2]
    refs = _frigate_refs(psd_source, _node(source, psd_source))
    if any(v == now.index for _p, v in refs):
        raise EditError("This frigate is on an expedition in that save; it moves once it is "
                        "back.")
    leave = [api.Remove(now.where)]
    leave += [api.Replace(p, api.dumps(v - 1)) for p, v in refs
              if isinstance(v, int) and not isinstance(v, bool) and v > now.index]
    label = f"'{now.name}'" if now.name else "a frigate"
    return (Edit(f"move {label} out to another save", tuple(leave)),
            Edit(arrive.what.replace("copy", "move", 1), arrive.changes, arrive.ask))


def _pet_slot(psd: object) -> int | None:
    """The first companion slot of ``psd`` that is empty and unlocked; None when none is."""
    unlocked = api.items(psd, "UnlockedPetSlots")
    for i, pet in enumerate(api.items(psd, "Pets")):
        creature = api.get(pet, "CreatureID")
        if not (isinstance(creature, str) and creature.strip("^ ")) and i < len(unlocked) \
                and unlocked[i] is True:
            return i
    return None


def _pet_target(node: object, psd: tuple) -> tuple[int, list, str]:
    """The companion slot of the save at ``psd`` to put one into: an unlocked empty one, else
    an empty one unlocked for it (with the question to ask first). Raises ``EditError``."""
    slot = _pet_slot(node)
    if slot is not None:
        return slot, [], ""
    slot = locked_slot(node, "companion", _no_creature)
    if slot is None:
        raise EditError("That save has no free companion slot (an unlocked, empty one).")
    unlock, ask = _unlock(psd, "companion", slot)
    return slot, [unlock], ask


def companion_of(source: dict, asset: api.Asset) -> tuple[api.Asset, dict, object]:
    """The companion ``asset`` (as :func:`find` gives it), its entry in the decoded save
    ``source``, and its accessories (``PetAccessoryCustomisation`` at its place; else None)."""
    now = find(source, asset)
    entry = _node(source, now.where)
    if not isinstance(entry, dict) or now.index is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    held = api.items(_node(source, now.where[:-2]), "PetAccessoryCustomisation")
    return now, entry, held[now.index] if now.index < len(held) else None


def place_companion(target: dict, entry: dict, accessories: object, what: str,
                    context: str = "base") -> Edit:
    """The edit (worded ``what``) that puts the companion ``entry``, with its accessories,
    into the first empty unlocked companion slot of ``context`` in ``target`` (else one
    unlocked for it, after asking)."""
    psd = psd_path(target, context)
    node = _node(target, psd)
    slot, changes, ask = _pet_target(node, psd)
    there = api.items(node, "Pets")[slot]
    if not isinstance(there, dict) or set(there) != set(entry):
        raise EditError("That save keeps its companions with other fields; it was written by "
                        "another game version.")
    changes.append(api.Replace(psd + ("Pets", slot), api.dumps(entry)))
    held = api.items(node, "PetAccessoryCustomisation")
    if isinstance(accessories, dict) and slot < len(held) and isinstance(held[slot], dict) \
            and set(held[slot]) == set(accessories) and held[slot] != accessories:
        changes.append(api.Replace(psd + ("PetAccessoryCustomisation", slot), api.dumps(accessories)))
    return Edit(what, tuple(changes), ask)


def copy_companion(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
                   whence: str = "in from another save") -> Edit:
    """The edit that puts a copy of the companion ``asset`` of ``source``, with its
    accessories, into the first empty unlocked companion slot of ``target``."""
    context = asset.context if context is None else context
    now, entry, accessories = companion_of(source, asset)
    label = f"'{now.name}'" if now.name else "a companion"
    return place_companion(target, entry, accessories, f"copy companion {label} {whence}", context)


def move_companion(source: dict, asset: api.Asset, target: dict,
                   context: str | None = None) -> tuple[Edit, Edit]:
    """The two edits that move the companion ``asset``: (the source's, the target's). Its
    slot in the source is left as the target's empty one is, accessories too."""
    context = asset.context if context is None else context
    arrive = copy_companion(source, asset, target, context)
    now, _entry, _accessories = companion_of(source, asset)
    psd_source = now.where[:-2]
    team = api.items(_node(source, psd_source), "PetBattleTeam", "TeamMembers")
    if any(api.get(member, "PetIndex") == now.index for member in team):
        raise EditError("It is in the pet battle team in that save; take it out of the team "
                        "first, then move it.")
    node = _node(target, psd_path(target, context))
    slot = _pet_target(node, psd_path(target, context))[0]
    leave = [api.Replace(now.where, api.dumps(api.items(node, "Pets")[slot]))]
    blank = api.items(node, "PetAccessoryCustomisation")
    mine = api.items(_node(source, psd_source), "PetAccessoryCustomisation")
    if slot < len(blank) and now.index < len(mine) and mine[now.index] != blank[slot]:
        leave.append(api.Replace(psd_source + ("PetAccessoryCustomisation", now.index),
                                 api.dumps(blank[slot])))
    label = f"'{now.name}'" if now.name else "a companion"
    return (Edit(f"move {label} out to another save", tuple(leave)),
            Edit(arrive.what.replace("copy", "move", 1), arrive.changes, arrive.ask))


def _no_creature(entry: object) -> bool:
    creature = api.get(entry, "CreatureID")
    return not (isinstance(creature, str) and creature.strip("^ "))


#: How many eggs a save holds: the game's array is fixed at 18, and every egg path refuses an
#: index past it.
EGG_SLOTS = 18
#: The storage containers (the game's CONTAINER0-9); not the bait box, the cooking or the
#: fishing inventories.
_CONTAINER = re.compile(r"Chest\d+Inventory")
#: Where an egg's item goes in a save, in this order. Where it sits does not matter to the
#: game; a ship or an exocraft holding it could not leave the save.
_EGG_HOMES = ("exosuit", "freighter", "storage")
#: What the game's empty egg slot holds and a slot cleared by hand may not: the new-game
#: template, which the game writes whole into every empty slot.
_EMPTY_EGG = {"HasBeenSummoned": True, "AllowUnmodifiedReroll": True, "EggModified": False,
              "BirthTime": 0, "LastEggTime": 0, "SpeciesSeed": 0, "GenusSeed": 0,
              "CustomName": ""}


def egg_number(item: object) -> int | None:
    """``n`` of an egg's item ``^EGG<n>`` (a slot names it ``EGG<n>``), which is the egg of
    ``Eggs[n-1]`` of its own save and game; None for any other id."""
    if not isinstance(item, str):
        return None
    digits = item.removeprefix("^").removeprefix("EGG")
    if len(digits) == len(item.removeprefix("^")) or not (digits.isascii() and digits.isdigit()):
        return None
    return int(digits)


def _egg_items(node: object) -> list[int]:
    """``n`` of every egg's item anywhere in ``node``: also where the core lists no inventory
    (an egg sequencer's or a refiner's, where real saves hold them too)."""
    key, out, todo = _key("Id"), [], [node]
    while todo:
        here = todo.pop()
        if isinstance(here, dict):
            n = egg_number(here.get(key))
            if n is not None:
                out.append(n)
            todo.extend(v for v in here.values() if isinstance(v, (dict, list)))
        elif isinstance(here, list):
            todo.extend(v for v in here if isinstance(v, (dict, list)))
    return out


def _mirror_of_active(psd: object) -> dict | None:
    """The save's copy of the multi-tool in use (``WeaponInventory``) while it is that tool's
    ``Store`` (as the game keeps it); None otherwise."""
    active, tools = api.get(psd, "ActiveMultioolIndex"), api.items(psd, "Multitools")
    mirror = api.get(psd, "WeaponInventory")
    if isinstance(active, int) and not isinstance(active, bool) and 0 <= active < len(tools) \
            and isinstance(mirror, dict) and mirror == api.get(tools[active], "Store"):
        return mirror
    return None


def egg_count(game: object, psd: object, n: int) -> int:
    """How many items name the egg of ``Eggs[n-1]`` in ``game`` (a context's node), the tool
    in use's copy not counted again: it is the same item."""
    mirror = _mirror_of_active(psd)
    return _egg_items(game).count(n) - (_egg_items(mirror).count(n) if mirror is not None else 0)


def _egg_parts(source: dict, asset: api.Asset) -> tuple[api.Asset, dict, list]:
    """The egg ``asset`` as ``source`` holds it now, its entry, and its items in the
    inventories of its game ((inventory, slot) each)."""
    now = find(source, asset)
    entry = _node(source, now.where)
    if not isinstance(entry, dict) or now.index is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    held = [(inv, s) for inv in api.inventories_of(source) if inv.context == now.context
            for s in inv.slots if egg_number(s.item) == now.index + 1]
    if not held:
        raise EditError("This egg is in no inventory of its save, so there is no egg to copy.")
    return now, entry, held


def egg_homes(root: dict, context: str, room: int = 1) -> list[api.Inventory]:
    """Where an egg's item can go in ``context`` of the save ``root``: the first inventory
    with ``room`` free slots of the exosuit, of the freighter and of the storage containers,
    those that have one, in that order. Not the freighter's while the game owns none (its
    starting grids, which Savecraft does not list)."""
    from . import inventory_edits as ie
    out, none = {}, freighter.without(root)
    for inv in api.inventories_of(root):
        if inv.context == context and inv.owner in _EGG_HOMES and inv.owner not in out \
                and not freighter.hides_inventory(inv, none) \
                and not ie.tech_only(inv) and not ie.retired(inv) \
                and len(ie.free_slots(inv)) >= room \
                and (inv.owner != "storage" or _CONTAINER.fullmatch(inv.field)):
            out[inv.owner] = inv
    return [out[owner] for owner in _EGG_HOMES if owner in out]


def copy_egg(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
             whence: str = "in from another save") -> Edit:
    """The edit that puts a copy of the egg ``asset`` of ``source`` into ``target`` as the
    game puts an egg there: :func:`put_egg`, its record and its item as
    ``source`` holds them."""
    context = asset.context if context is None else context
    now, entry, held = _egg_parts(source, asset)
    item = _node(source, tuple(held[0][0].where) + ("Slots", held[0][1].number))
    label = f"'{now.name}'" if now.name else "an egg"
    return put_egg(target, entry, item, context, f"copy egg {label} {whence}")


def put_egg(target: dict, entry: dict, item: object, context: str, what: str) -> Edit:
    """The edit (worded ``what``, then where its item goes) that puts the egg whose record is
    ``entry`` into ``target`` as the game puts an egg there: its record
    into the lowest egg slot with no creature whose number no egg's item anywhere in
    ``target`` names (that item would hatch it too), and one item for it (``item``: its slot
    as an inventory held it, every field kept), ``^EGG<slot+1>``, 1 of 1, in the first free
    slot of the exosuit, the freighter or a storage container (:func:`egg_homes`). The same egg
    there already is no matter: the game has no egg-uniqueness id, so two copies are two eggs.
    Taking that save's last free egg slot asks first; no room for its item is refused,
    saying so."""
    from . import inventory_edits as ie
    psd = psd_path(target, context)
    eggs = api.items(_node(target, psd), "Eggs")[:EGG_SLOTS]
    free = [j for j, e in enumerate(eggs) if _no_creature(e)]
    named = set(_egg_items(target))
    slot = next((j for j in free if j + 1 not in named), None)
    if slot is None:
        raise EditError("That save has no free egg slot." if not free else
                        "Each free egg slot of that save is named by an egg's item there "
                        "already (its egg is gone), which would hatch a new egg there too.")
    if not isinstance(eggs[slot], dict) or set(eggs[slot]) != set(entry):
        raise EditError("That save keeps its eggs with other fields; it was written by another "
                        "game version.")
    homes = egg_homes(target, context)
    if not homes:
        raise EditError("No inventory of that save has a free slot for the egg (the exosuit, "
                        "the freighter or a storage container).")
    into = homes[0]
    raw = _copy.deepcopy(item) if isinstance(item, dict) else {}
    raw.update(json.loads(api.dumps_named({"Type": {"InventoryType": "Product"},
                                           "Id": f"^EGG{slot + 1}", "Amount": 1,
                                           "MaxAmount": 1})))
    raw[_key("Index")] = json.loads(ie._index_raw(*ie.free_slots(into)[0]))
    ask = "" if len(free) > 1 else (
        "This egg takes that save's last free egg slot. With every egg slot used, its "
        "companions cannot lay eggs, eggs other players send are refused, and egg rewards "
        "(expedition, Twitch or Quicksilver eggs) fail. Put it there anyway?")
    return Edit(f"{what}, to {ie._name(into, target)}", (
        api.Replace(psd + ("Eggs", slot), api.dumps(entry)),
        api.Insert(tuple(into.where) + ("Slots",), len(into.slots), api.dumps(raw))), ask)


def _empty_egg(*psds: object) -> dict | None:
    """An empty egg slot as the game writes one (:data:`_EMPTY_EGG`), from the first of the
    ``psds`` (PlayerStateData) that keeps one; None when none does."""
    for psd in psds:
        for entry in api.items(psd, "Eggs")[:EGG_SLOTS]:
            if isinstance(entry, dict) and _no_creature(entry) and all(
                    api.get(entry, k) == v and type(api.get(entry, k)) is type(v)
                    for k, v in _EMPTY_EGG.items()):
                return entry
    return None


def move_egg(source: dict, asset: api.Asset, target: dict,
             context: str | None = None) -> tuple[Edit, Edit]:
    """The two edits that move the egg ``asset`` (the source's, the target's), as the game
    sends an egg to another player: it arrives as :func:`copy_egg` puts it;
    in the source every item of it goes and its slot is emptied as the game empties one
    so no item is left naming nothing and no egg is left
    holding a slot with no item."""
    from . import inventory_edits as ie
    context = asset.context if context is None else context
    arrive = copy_egg(source, asset, target, context)
    now, entry, held = _egg_parts(source, asset)
    psd_source = now.where[:-2]
    game = _node(source, psd_source[:-1]) if len(psd_source) > 1 else source
    if egg_count(game, _node(source, psd_source), now.index + 1) != len(held):
        raise EditError("An item of this egg is also where Savecraft does not reach (an egg "
                        "sequencer or a refiner, perhaps): take it out there in the game "
                        "first, then move the egg.")
    blank = _empty_egg(_node(source, psd_source), _node(target, psd_path(target, context)))
    if blank is None or set(blank) != set(entry):
        raise EditError("Neither save keeps an empty egg slot as the game writes one, so "
                        "Savecraft cannot empty this egg's slot.")
    leave = [api.Remove(tuple(inv.where) + ("Slots", s.number)) for inv, s in held]
    leave.append(api.Replace(now.where, api.dumps(blank)))
    label = f"'{now.name}'" if now.name else "an egg"
    return (ie.mirrored(source, Edit(f"move egg {label} out to another save", tuple(leave))),
            Edit(arrive.what.replace("copy", "move", 1), arrive.changes, arrive.ask))


def eggs_held(root: dict, asset: api.Asset) -> list[tuple[api.Inventory, api.Slot]]:
    """The egg items in the inventories of ``asset`` (a ship, a multi-tool, an exocraft)."""
    now = find(root, asset)
    return [(inv, s) for inv in api.inventories_of(root) if inv.context == now.context
            and tuple(inv.where[:len(now.where)]) == tuple(now.where)
            for s in inv.slots if egg_number(s.item) is not None]


def egg_out(root: dict, asset: api.Asset, where: tuple) -> Edit:
    """The edit that moves an egg's item out of ``asset`` (a ship, a multi-tool, an
    exocraft) into the first free slot of the inventory at ``where`` of the same save and
    game: holding it, ``asset`` cannot leave its save (S25). One item per edit."""
    from . import inventory_edits as ie
    held = eggs_held(root, asset)
    if not held:
        raise EditError("It holds no egg's item any more.")
    inv, slot = held[0]
    into = ie.inventory(root, where)
    free = ie.free_slots(into)
    if not free:
        raise EditError(f"{ie._name(into, root)} has no free slot.")
    return ie.move_to(root, ie.SlotRef(inv.where, slot.number, slot.item, slot.x, slot.y),
                      where, *free[0])


EXPEDITION_WARNING = warning(
    "That save is not on its expedition now: the game loads its main game. What goes into "
    "that expedition may be erased when a new expedition starts; Savecraft cannot tell. Put "
    "it there anyway?")


def _expedition_warning(target: dict, context: str) -> str:
    """The question to ask before something goes into an expedition the game does not load
    now (ActiveContext is not "Season"); "" otherwise. S26: warn, the user decides."""
    if context == "expedition" and api.get(target, "ActiveContext") != "Season":
        return EXPEDITION_WARNING
    return ""


def _asking(edit: Edit, question: str) -> Edit:
    """``edit`` with ``question`` asked first, before what it asks already."""
    if not question:
        return edit
    return dataclasses.replace(edit, ask="\n\n".join(q for q in (question, edit.ask) if q))


def copy_asset(source: dict, asset: api.Asset, target: dict, context: str | None = None, *,
               whence: str = "in from another save", names=None,
               shown: tuple = ("", ""), came: str = "", data=None) -> Edit:
    """The edit that puts a copy of ``asset`` (read from the decoded save ``source`` as it is
    now) into a free slot of ``context`` (default: the asset's own, main game or expedition)
    in the decoded save ``target``; ``whence`` ends its wording ("copy 'Spark' <whence>").
    An exocraft goes into the slot of its type (:func:`copy_exocraft`; ``names`` as there).
    A freighter's question names the freighters by ``shown`` when their saves keep no name,
    and where it comes from by ``came`` (:func:`copy_freighter`). Into an expedition the
    target does not play now, the user is asked first (S26). ``data``: the game data a
    corvette's parts are checked against (:func:`parts_refused`), when the two saves are of
    different game versions; None: not checked."""
    context = asset.context if context is None else context
    return _asking(_copy_asset(source, asset, target, context, whence, names, shown, came,
                               data), _expedition_warning(target, context))


#: The saved locations copied to another save (U30): a
#: space station and another player's base. A base's own teleporter goes with its base.
LOCATIONS_COPIED = ("Spacestation", "ExternalBase")
#: How many of each type the game keeps: adding one past it lets the oldest of that type go.
LOCATION_CAPS = {"Base": 500, "Spacestation": 70, "ExternalBase": 60, "Settlement": 4,
                 "Freighter": 1}
#: A type's entries in words, for the question at the cap.
LOCATION_WORDS = {"Spacestation": "space stations", "ExternalBase": "other players' bases"}
#: Asked before the oldest of a type goes at the game's cap (else a station is gone with no
#: word: ask first, naming the one that goes).
AT_CAP = ("That save's teleporter keeps {cap} {kinds}; {name}, the oldest, goes to make room. "
          "Copy anyway?")
EXTERNAL_BASE_WARNING = warning(
    "Another player's base shows on the teleporter's list only while the game is online, and "
    "only while that base is still on the game's servers.")
_PLANET_BITS = 0xF << 52


def key_place(key: object) -> tuple[int, ...] | None:
    """A saved location's place as its key keeps it (to the unit), or None."""
    try:
        place = tuple(int(v) for v in str(key).rsplit("|", 1)[-1].split(","))
    except ValueError:
        return None
    return place if len(place) == 3 else None


def same_destination(a: api.Asset, b: api.Asset) -> bool:
    """Whether two saved locations are one destination, as the game tells them apart when it
    adds one: the same type, galaxy and system (the planet aside), and the same
    name or a place within 1 unit (as their keys keep it). The page greys a save by it and the
    copy refuses by it."""
    if a.kind != "location" or b.kind != "location" or a.model != b.model:
        return False
    pa, pb = number(a.address), number(b.address)
    if pa is None or pb is None or pa & ~_PLANET_BITS != pb & ~_PLANET_BITS:
        return False
    if a.name and a.name == b.name:
        return True
    here, there = key_place(a.key), key_place(b.key)
    return here is not None and there is not None and _distance(list(here), list(there)) <= 1.0


def _zero(v: object) -> bool:
    return not isinstance(v, list) or not any(x for x in v if not isinstance(x, bool))


def copy_location(source: dict, asset: api.Asset, target: dict, context: str, *,
                  whence: str = "in from another save") -> Edit:
    """The edit that adds the saved location ``asset`` (a space station's or another player's
    base's teleporter entry, read from the decoded save ``source`` as it is now) to the
    teleporter's list of ``context`` in the decoded save ``target`` (U30):
    as it is, at the end (the list shows the newest first), not featured nor a favourite,
    another player's base with no alliance; refused when the list has that destination already
    or the game would drop it; at the game's cap for its type, the oldest of that type goes.
    Another player's base asks first: it shows only while the game is online."""
    now = find(source, asset)
    entry = _copy.deepcopy(_node(source, now.where))
    kind = api.get(entry, "TeleporterType")
    if context != now.context:          # the same context only
        raise EditError(f"A saved location goes into the same game it is in: "
                        f"{GAMES.get(now.context, now.context)}.")
    if kind == "Base":
        raise EditError("A base's own teleporter goes with its base: copy the base instead.")
    if kind not in LOCATIONS_COPIED:
        raise EditError("Only a space station or another player's base is copied to another "
                        "save.")
    ssi = number(api.get(entry, "UniverseAddress", "GalacticAddress", "SolarSystemIndex"))
    if not ssi or ssi > 0xFFF:
        raise EditError("This saved location's address names no system.")
    if kind != "Spacestation" and (_zero(api.get(entry, "Position"))
                                   or _zero(api.get(entry, "Facing"))):
        raise EditError("This saved location has no place or facing: the game would drop it.")
    psd = psd_path(target, context)
    held = list(api.items(_node(target, psd), "TeleportEndpoints"))
    if any(same_destination(now, a) for a in api.assets_of(target)
           if a.kind == "location" and a.context == context):
        raise EditError("That save's teleporter lists this destination already.")
    for name in ("IsFeatured", "IsFavourite"):
        if _key(name) in entry:
            entry[_key(name)] = False
    alliance = entry.get(_key("AllianceId"))
    if kind != "Spacestation" and isinstance(alliance, dict):
        for k, v in alliance.items():   # a cache the game fills again (73A)
            if isinstance(v, list):
                alliance[k] = [0 if isinstance(x, int) and not isinstance(x, bool) else x
                               for x in v]
    same = [i for i, e in enumerate(held) if api.get(e, "TeleporterType") == kind]
    # the game's own way at its cap: the oldest of its type goes
    oldest = same[0] if len(same) >= LOCATION_CAPS[kind] else None
    ports = psd + ("TeleportEndpoints",)
    # the new entry put in alone, so that only it (and one that goes) is marked: not every
    # entry of the list (G74: else all the other space stations get a red dot)
    if api.get(_node(target, psd), "TeleportEndpoints") is None:
        changes: tuple = (api.AddMember(psd, "TeleportEndpoints", api.dumps([entry])),)
    elif oldest is not None and oldest == len(held) - 1:    # one edit, as the core needs it
        changes = (api.Replace(ports, api.dumps([*held[:-1], entry])),)
    else:
        changes = (*([api.Remove(ports + (oldest,))] if oldest is not None else []),
                   api.Insert(ports, len(held), api.dumps(entry)))
    name = api.get(entry, "Name")
    label = f"the saved location '{name}'" if isinstance(name, str) and name \
        else "a saved location"
    asks = [EXTERNAL_BASE_WARNING if kind == "ExternalBase" else ""]
    if oldest is not None:
        gone = api.get(held[oldest], "Name")
        asks.append(AT_CAP.format(cap=LOCATION_CAPS[kind], kinds=LOCATION_WORDS[kind],
                                  name=f"'{gone}'" if isinstance(gone, str) and gone.strip()
                                  else "an unnamed one"))
    return Edit(f"copy {label} {whence}", changes, "\n\n".join(a for a in asks if a))


def copy_system(asset: api.Asset, target: dict, context: str, *,
                whence: str = "in from another save") -> Edit:
    """The edit that adds the system visited ``asset`` (kind "system": its facts' system and
    planets; assets.system_copies) to the systems the player of ``context`` in the decoded save
    ``target`` was in (U30): one ``VisitedSystems``
    entry, packed as the game packs it, second to last, so the system the player is in stays
    last; the oldest goes when the list is full. The list has no galaxy: the galaxy map marks
    it visited in every galaxy. Nothing of the save it comes from is read."""
    from . import visited
    facts = asset.facts if isinstance(asset.facts, dict) else {}
    system = tuple(facts.get("system") or ())
    if len(system) != 4:
        raise EditError("This row says no system.")
    psd = psd_path(target, context)
    held = list(api.items(_node(target, psd), "VisitedSystems"))
    numbers = [number(v) for v in held]
    if any(n is not None and visited.decode(n)[0] == system for n in numbers):
        raise EditError("The player of that save was in this system already.")
    # as the game writes a value: a number up to 53 bits, else "0x" text
    entry_as = address_value(visited.encode(system, facts.get("planets") or ()))
    kept = held[1:] if len(held) >= visited.MAX else held
    after = [*kept[:-1], entry_as, *kept[-1:]]
    label = f"the system '{asset.name}'" if asset.name else "a visited system"
    raw = api.dumps(after)
    change = api.Replace(psd + ("VisitedSystems",), raw) \
        if api.get(_node(target, psd), "VisitedSystems") is not None \
        else api.AddMember(psd, "VisitedSystems", raw)
    return Edit(f"copy {label} {whence}", (change,))


def _copy_asset(source: dict, asset: api.Asset, target: dict, context: str,
                whence: str, names=None, shown: tuple = ("", ""), came: str = "",
                data=None) -> Edit:
    if asset.kind == "system":          # U30: the row says all it needs
        return copy_system(asset, target, context, whence=whence)
    if asset.kind == "location":        # U30
        return copy_location(source, asset, target, context, whence=whence)
    if asset.kind == "base":
        return copy_base(source, asset, target, context, whence=whence)
    if asset.kind == "freighter":
        return copy_freighter(source, asset, target, context, whence=whence, shown=shown,
                              came=came)
    if asset.kind == "exocraft":
        return copy_exocraft(source, asset, target, context, whence=whence, names=names)
    if asset.kind == "frigate":
        return copy_frigate(source, asset, target, context, whence=whence)
    if asset.kind == "companion":
        return copy_companion(source, asset, target, context, whence=whence)
    if asset.kind == "egg":
        return copy_egg(source, asset, target, context, whence=whence)
    if asset.kind not in COPYABLE:
        raise EditError("Only multi-tools, ships, corvettes and squadron pilots can be copied to "
                        "another save so far.")
    now, entry, colour = entry_of(source, find(source, asset))
    label = f"'{now.name}'" if now.name else A[asset.kind]
    edit = place_entry(target, asset.kind, entry, colour, f"copy {label} {whence}", context,
                       look_of(source, now))
    if asset.kind == "corvette":
        if data is not None:            # from a save of another game version
            psd = _node(source, now.where[:-2])
            parts_refused(api.items(psd, "PersistentPlayerBases")[interior_of(psd, now.index)],
                          data)
        slot = free_slot(target, context, asset.kind)
        edit = Edit(edit.what, edit.changes + tuple(
            _interior_change(source, now, target, context, slot)), edit.ask)
    return edit


def identity(root: dict, asset: api.Asset) -> tuple:
    """What a move carries, told apart from any other asset: its kind, key and the exact
    content of all it takes along (its entry; a ship's look and colour flag; a corvette's
    interior, its owner block aside since the move makes it the target player's; a
    companion's accessories). Two assets of one key, a reward ship's clones, differ in one of
    those; two alike in all are one as far as a write's safety goes."""
    import hashlib
    now = find(root, asset)
    parts: list = [_node(root, now.where)]
    if now.kind in SHIPS and now.index is not None:
        node = _node(root, now.where[:-2])
        colours = api.items(node, "ShipUsesLegacyColours")
        parts += [look_of(root, now), colours[now.index] if now.index < len(colours) else None]
        if now.kind == "corvette":
            bases = api.items(node, "PersistentPlayerBases")
            parts.append([api.items(bases[i], "Objects") for i in _interiors(node, now.index)])
    elif now.kind == "companion" and now.index is not None:
        held = api.items(_node(root, now.where[:-2]), "PetAccessoryCustomisation")
        parts.append(held[now.index] if now.index < len(held) else None)
    # the game it is in too: an expedition's clone is not the main game's
    return (now.kind, now.key, now.context, hashlib.sha256(api.dumps(parts)).hexdigest())


def same_entry(a: dict, asset_a: api.Asset, b: dict, asset_b: api.Asset) -> bool:
    """Whether two saves hold the two assets' entries alike, field for field (a copy's check)."""
    return _node(a, find(a, asset_a).where) == _node(b, find(b, asset_b).where)


#: The field naming which entry of a kind is the one in use (it is never moved away).
IN_USE = {"multitool": "ActiveMultioolIndex", "ship": "PrimaryShip", "corvette": "PrimaryShip"}


def move_asset(source: dict, asset: api.Asset, target: dict,
               context: str | None = None, *, data=None) -> tuple[Edit, Edit]:
    """The two edits that move ``asset`` from the save ``source`` into a free slot of the
    save ``target``: (the source's, the target's). They are written as one operation
    (in the core), so either both saves change or neither. A ship's or a corvette's slot is freed
    as the game frees one (as Delete ship... and Park in storage free it:
    every design naming the slot goes, its colour flag stays); another kind's slot is emptied
    with the target's own empty entry, which is how the game keeps an empty slot of that kind;
    the ship or multi-tool in use is never moved (make another one current first)."""
    context = asset.context if context is None else context
    if asset.kind in ("companion", "frigate", "egg"):
        mover = {"companion": move_companion, "frigate": move_frigate, "egg": move_egg}[asset.kind]
        leave, arrive = mover(source, asset, target, context)
        return leave, _asking(arrive, _expedition_warning(target, context))
    if asset.kind not in COPYABLE:
        raise EditError("Only multi-tools, ships, corvettes, squadron pilots, companions, "
                        "frigates and eggs move between saves; an exocraft is copied.")
    arrive = copy_asset(source, asset, target, context, data=data)    # its parts, as a copy's
    now = find(source, asset)
    psd_source = now.where[:-2]
    if asset.kind in IN_USE and api.get(_node(source, psd_source), IN_USE[asset.kind]) == now.index:
        what = "multi-tool" if asset.kind == "multitool" else asset.kind
        raise EditError(f"This is the {what} in use in that save; make another one current "
                        f"first, then move it.")
    psd_target = psd_path(target, context)
    slot = free_slot(target, context, asset.kind)
    if slot is None and asset.kind == "pilot":         # one copy_asset unlocks for it
        slot = locked_slot(_node(target, psd_target), "pilot", lambda e: is_empty(e, "pilot"))
    empty = _node(target, psd_target + (COPYABLE[asset.kind], slot))
    if asset.kind in SHIPS:
        # nothing taken from the target save, every design of the slot removed (the target's
        # empty entry would leave one design only)
        from . import shipslots         # it reads this module: imported here
        why = shipslots.refusal(source, now.index, now.context)
        if why:
            raise EditError(why)
        leave = shipslots.emptied(source, now.index, now.context)
    elif asset.kind == "multitool":
        # the game reads its multi-tools up to the first empty entry and drops the rest on its
        # next save (a gap left four tools showing as one): no gap is left. The later ones move
        # down a place, the one in use with them, and the emptied entry goes to the end.
        tools = list(api.items(_node(source, psd_source), "Multitools"))
        # the save's own empty entry where it has one (a tool parked and fetched back leaves
        # its save as it was), else the target's
        own = next((t for t in reversed(tools) if is_empty(t, "multitool")), empty)
        kept = tools[:now.index] + tools[now.index + 1:] + [own]
        leave = [api.Replace(psd_source + ("Multitools",), api.dumps(kept))]
        active = api.get(_node(source, psd_source), IN_USE["multitool"])
        if isinstance(active, int) and not isinstance(active, bool) and active > now.index:
            leave.append(api.Replace(psd_source + (IN_USE["multitool"],), api.dumps(active - 1)))
    else:
        leave = [api.Replace(now.where, api.dumps(empty))]
    label = f"'{now.name}'" if now.name else A[asset.kind]
    return (Edit(f"move {label} out to another save", tuple(leave)),
            Edit(arrive.what.replace("copy", "move", 1), arrive.changes, arrive.ask))


GAMES = {"base": "the main game", "expedition": "the expedition"}


def move_between_games(root: dict, asset: api.Asset, to: str) -> Edit:
    """The edit that moves ``asset`` from one game of the save ``root`` into the other ("base",
    the main game, or "expedition") - S26. It is a move within one save: one edit, one
    undo. Into an expedition the game does not load now, the user is asked first."""
    if to not in GAMES:
        raise EditError("A save has a main game and an expedition only.")
    if asset.context == to:
        raise EditError(f"It is in {GAMES[to]} already.")
    if to == "expedition" and not isinstance(api.get(root, "ExpeditionContext"), dict):
        raise EditError("That save has no expedition.")
    leave, arrive = move_asset(root, asset, root, to)
    label = f"'{asset.name}'" if asset.name else a_kind(asset.kind)
    return Edit(f"move {label} from {GAMES[asset.context]} to {GAMES[to]}",
                leave.changes + arrive.changes, arrive.ask)



def copy_between_games(root: dict, asset: api.Asset, to: str) -> Edit:
    """The edit that puts a copy of ``asset`` into the other game of the save ``root`` ("base",
    the main game, or "expedition"); the original stays (a copy to or from an expedition
    makes sense more often than a move). Into an expedition the game does not load now, the
    user is asked first."""
    if to not in GAMES:
        raise EditError("A save has a main game and an expedition only.")
    if asset.context == to:
        raise EditError(f"It is in {GAMES[to]} already.")
    if to == "expedition" and not isinstance(api.get(root, "ExpeditionContext"), dict):
        raise EditError("That save has no expedition.")
    return copy_asset(root, asset, root, to, whence=f"from {GAMES[asset.context]} to {GAMES[to]}")

def look_donors(root: dict, asset: api.Asset) -> list[api.Asset]:
    """The other ships of ``asset``'s save and game whose look it can take: of the same model
    (a look's parts belong to a model)."""
    now = find(root, asset)
    model = api.get(_node(root, now.where), "Resource", "Filename")
    out = []
    for other in api.assets_of(root):
        if other.kind != "ship" or other.context != now.context or other.index == now.index:
            continue
        if api.get(_node(root, other.where), "Resource", "Filename") == model:
            out.append(other)
    return out


def take_look(root: dict, asset: api.Asset, donor: api.Asset, *, source: dict | None = None,
              source_name: str = "", name: str = "") -> Edit:
    """The edit that gives the ship ``asset`` the look (parts, paint and colour flag) of the
    ship ``donor`` of the same model: of the same save and game, or of the decoded save
    ``source`` (only read; ``source_name`` names it in the wording; ``name``: the name an unnamed
    one shows, kept) (customize, roadmap
    phase 12)."""
    other = root if source is None else source
    now, there = find(root, asset), find(other, donor)
    if now.kind != "ship" or there.kind != "ship" or \
            (other is root and now.context != there.context) or \
            api.get(_node(root, now.where), "Resource", "Filename") != \
            api.get(_node(other, there.where), "Resource", "Filename"):
        raise EditError("A ship takes the look of another ship of the same model only.")
    psd = now.where[:-2]
    node, theirs_node = _node(root, psd), _node(other, there.where[:-2])
    looks = api.items(node, "CharacterCustomisationData")
    wanted = api.items(theirs_node, "CharacterCustomisationData")
    at, of = look_index(now.index), look_index(there.index)
    if at >= len(looks) or of >= len(wanted) or not isinstance(wanted[of], dict) or \
            not isinstance(looks[at], dict) or set(looks[at]) != set(wanted[of]):
        raise EditError("One of the saves keeps no look for one of them, or keeps it in "
                        "another shape.")
    changes = []
    if looks[at] != wanted[of]:
        changes.append(api.Replace(psd + ("CharacterCustomisationData", at), api.dumps(wanted[of])))
    # A ship never customised is shaped and painted by its
    # seed, so the shape comes with the donor's seed (its handling bonuses too; class, stats,
    # slots, technology and value stay). An unnamed one keeps the name it shows: the seed
    # would bring the donor's.
    seed, their_seed = (api.get(_node(root, now.where), "Resource", "Seed"),
                        api.get(_node(other, there.where), "Resource", "Seed"))
    if their_seed is not None and seed != their_seed:
        changes.append(api.Replace(tuple(now.where) + ("Resource", "Seed"),
                                   api.dumps(their_seed)))
        if not now.name and name:
            changes.append(api.Replace(tuple(now.where) + ("Name",), api.dumps(name)))
    flags, their_flags = (api.items(node, "ShipUsesLegacyColours"),
                          api.items(theirs_node, "ShipUsesLegacyColours"))
    if now.index < len(flags) and there.index < len(their_flags) and \
            isinstance(their_flags[there.index], bool) and flags[now.index] != their_flags[there.index]:
        changes.append(api.Replace(psd + ("ShipUsesLegacyColours", now.index),
                                   api.dumps(their_flags[there.index])))
    if not changes:
        raise EditError("It has that look already.")
    mine = f"'{now.name}'" if now.name else "this ship"
    theirs = f"'{there.name}'" if there.name else "the other ship"
    if source is not None:
        theirs += f" of '{source_name}'" if source_name else " of another save"
    return Edit(f"give ship {mine} the look of {theirs}", tuple(changes),
                LOOK_WARNING + " Put it in?")


#: What the donor's seed brings (asked once a session).
LOOK_WARNING = warning(
    "It takes that ship's shape, colours and handling (the small handling bonuses of its "
    "class). Its class, stats, slots, technology and value stay its own.")


# --- empty records as the game writes them (game 7.16, not tried in the game yet) ---------

def _blank(value: object) -> object:
    """An empty value of ``value``'s type: a field a newer game keeps that these records do
    not name is emptied, never carried over from what leaves."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return 0
    if isinstance(value, float):
        return 0.0
    if isinstance(value, str):
        return ""
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {k: _blank(v) for k, v in value.items()}
    return value


def shaped(empty: object, current: object) -> object:
    """``empty`` (a record as the game writes an empty one, in the save's spelling) in the
    shape of ``current``, the record it replaces: its fields, in its order (a field the save
    does not keep there is left out, as older saves lack some), each ``empty``'s value; a field
    ``empty`` does not name is emptied (:func:`_blank`). Lists are ``empty``'s whole
    (freeing a slot when all slots are full)."""
    if not (isinstance(empty, dict) and isinstance(current, dict)):
        return _copy.deepcopy(empty)
    return {k: shaped(empty[k], v) if k in empty else _blank(v) for k, v in current.items()}


#: Why a ship whose seed is marked not valid is not put into a slot (the
#: game does not seed it anew at its next load).
SEEDLESS = ("This ship's seed is marked not valid: the game empties its slot when it loads the "
            "save, so it is not put in.")


def seedless(entry: object) -> bool:
    """Whether ``entry`` is a ship with a model whose seed is marked not valid: the game's
    loader resets its whole resource, so the slot comes back empty
    (not tried in the game yet). Savecraft never writes one."""
    model = api.get(entry, "Resource", "Filename")
    seed = api.get(entry, "Resource", "Seed")
    return isinstance(model, str) and bool(model.strip()) and isinstance(seed, list) \
        and bool(seed) and seed[0] is False
