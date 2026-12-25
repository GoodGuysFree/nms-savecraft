"""Eggs whose record and item do not match (from the game's own rules).

An egg is two things in a save: its record, ``Eggs[n-1]`` (the creature it hatches), and its
item, ``^EGG<n>``, in one of the player's inventories (what the game shows, hatches, sends or
discards). Only the game's record writers change a record; every
other item path ignores it, so the two can part:

- **no item**: a filled record with no ``^EGG<n>`` in the player's inventories. The game shows
  no egg, and nothing in it can hatch, send or discard it (CONFIRMED). The game makes these
  itself (an item lost with a scrapped ship, CONFIRMED). Adding one item puts it right.
- **duplicate**: two or more items for one record. Never from normal play (a glitch such as
  the portable refiner's, PLAUSIBLE). Removing all but one puts it right.
- **no record**: an item whose record is empty: left when one copy of a duplicate was hatched,
  sent or discarded (CONFIRMED). A new egg would fill that record and latch onto it.
- **stray**: a copy outside the player's inventories: the grave's inventory while the game has
  no grave (``SpawnGrave`` false, CONFIRMED), or a machine's buffer (a refiner's, a
  maintenance one). Said, not counted.
- **unknown creature**: a record with no item whose creature the game data doesn't know (a
  mod's, on a modded save; :func:`judged`). Left as it is (DESIGN.md S7): the game counts its
  slot as free, so an item given back there would name the next egg laid in it too.

Only the player's inventories count (the core's, the grave's only while the game has one).
"""
from __future__ import annotations

import dataclasses
import logging
from collections import defaultdict
from dataclasses import dataclass

from nms_save_vault.core import api

from .copies import EGG_SLOTS, _key, _no_creature, egg_number

NO_ITEM, DUPLICATE, NO_RECORD, STRAY = "no item", "duplicate", "no record", "stray"
#: Not found by :func:`issues` (it needs the game data): :func:`judged` makes it of NO_ITEM.
UNKNOWN = "unknown creature"
UNKNOWN_WORDS = "an egg of a creature the game data doesn't know (a mod's?): left as it is"

#: Where a copy outside the player's inventories was found, by the save's field.
_MACHINES = ("MaintenanceInteractions", "PersonalMaintenanceInteractions", "RefinerBufferData")

#: Each kind's mark (the (!) column, short) and its words (the hover, the card).
MARKS = {
    # Not visible in game: an egg record with no item in any inventory pointing to it.
    NO_ITEM: ("NO ITEM", "Not visible in game. This is an egg record with no item in any "
                         "inventory pointing to it. Right-click: Add its missing egg item."),
    # shorter, no "copy" beside the Copies badge
    DUPLICATE: ("2 ITEMS", "One egg, two egg items (a glitch). Right-click to remove one."),
    UNKNOWN: ("UNKNOWN", UNKNOWN_WORDS[0].upper() + UNKNOWN_WORDS[1:] + "."),
    NO_RECORD: ("NO RECORD", "Not a real egg: its egg record is empty. Right-click to remove "
                             "it, or rebuild its record from the vault."),
    # a STRAY issue, by where its other item is ("IN MACHINE (was STRAY COPY)"); grey rows
    "machine": ("IN MACHINE", "Another item of this egg is in a refiner or other machine."),
    "grave": ("IN GRAVE", "Another item of this egg is in the grave's inventory, though the "
                          "game shows no grave."),
}
#: The words of each count of items of one egg ("two", then digits).
_COUNTS = {2: "two", 3: "three", 4: "four"}


def mark_of(issue: "Issue") -> tuple[str, str]:
    """(the (!) column's mark, the hover's words) of ``issue``: a duplicate with its count, a
    stray by where its other item is."""
    if issue.kind == DUPLICATE:
        n = len(issue.items)
        return f"{n} ITEMS", f"One egg, {_COUNTS.get(n, str(n))} egg items (a glitch). " \
                             f"Right-click to remove one."
    if issue.kind == STRAY:
        marks = [MARKS[where] for where in issue.elsewhere if where in MARKS]
        return " ".join(m for m, _w in marks), " ".join(w for _m, w in marks)
    return MARKS[issue.kind]


@dataclass(frozen=True)
class Holder:
    """An inventory slot holding an egg's item."""
    owner: str                          # exosuit, ship, freighter, storage, ...
    index: int | None                   # the ship's, multi-tool's or exocraft's place
    field: str                          # the inventory: Inventory, Chest3Inventory, ...
    number: int                         # the slot's place in that inventory


@dataclass(frozen=True)
class Issue:
    context: str                        # "base" or "expedition"
    kind: str                           # NO_ITEM, DUPLICATE, NO_RECORD, STRAY or UNKNOWN
    egg: int                            # n: the item ^EGG<n>, the record Eggs[n-1]
    items: tuple[Holder, ...]           # its items in the player's inventories
    elsewhere: tuple[str, ...] = ()     # "grave", "machine": copies said apart
    creature: str = ""                  # its record's CreatureID ("" when the record is empty)


def _ids(node: object) -> list[int]:
    """``n`` of every egg item anywhere in ``node``."""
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


def issues(root: dict, inventories: list | None = None) -> list[Issue]:
    """Every egg of the decoded save ``root`` whose record and items do not match, context by
    context, by egg number. ``inventories``: all of its inventories when found already (the
    save is then not walked again for them)."""
    _save, contexts = api.contexts_of(root)
    inventories = api.inventories_of(root) if inventories is None else inventories
    out: list[Issue] = []
    for name, ctx in contexts.items():
        psd = ctx.psd
        records = {i + 1: api.get(e, "CreatureID")
                   for i, e in enumerate(api.items(psd, "Eggs")[:EGG_SLOTS])
                   if isinstance(e, dict) and not _no_creature(e)}
        grave_is_shown = api.get(psd, "SpawnGrave") is True
        held: dict[int, list[Holder]] = defaultdict(list)
        stray: dict[int, list[str]] = defaultdict(list)
        for inv in inventories:
            if inv.context != name:
                continue
            for s in inv.slots:
                n = egg_number(s.item)
                if n is None:
                    continue
                if inv.owner == "grave" and not grave_is_shown:
                    stray[n].append("grave")
                else:
                    held[n].append(Holder(inv.owner, inv.index, inv.field, s.number))
        for machine in _MACHINES:
            for n in _ids(api.get(psd, machine)):
                stray[n].append("machine")
        for n in sorted(set(records) | set(held) | set(stray)):
            items, apart = tuple(held.get(n, ())), tuple(dict.fromkeys(stray.get(n, ())))
            creature = records.get(n, "")
            if n in records and not items:
                out.append(Issue(name, NO_ITEM, n, items, apart, creature))
            elif n in records and len(items) > 1:
                out.append(Issue(name, DUPLICATE, n, items, apart, creature))
            elif n not in records and items:
                out.append(Issue(name, NO_RECORD, n, items, apart))
            elif apart:
                out.append(Issue(name, STRAY, n, items, apart, creature))
    return out


def creature_known(data, creature: object) -> bool | None:
    """Whether the game data ``data`` knows the creature ``creature`` (a record's CreatureID);
    None when it can't tell: no game data, or none with a creature table."""
    if data is None or not isinstance(creature, str):
        return None
    from .gamedata import GameDataError
    try:
        table = data.table("assets.creatures")
    except GameDataError as exc:        # data that cannot be read: can't tell, said
        logging.getLogger(__name__).warning("assets.creatures: %s", exc)
        return None
    return creature.strip("^ ") in table if table else None


def judged(found: list[Issue], data, base_version: int | None) -> list[Issue]:
    """``found`` with each record with no item whose creature the game data doesn't know made
    UNKNOWN: only when that data is of the save's game version (``base_version``) or newer, as
    a newer game's creature is missing from older data."""
    bases = ((getattr(data, "info", None) or {}).get("game") or {}).get("base_versions") or ()
    if base_version is None or not bases or base_version > max(bases):
        return list(found)
    return [dataclasses.replace(i, kind=UNKNOWN)
            if i.kind == NO_ITEM and creature_known(data, i.creature) is False else i
            for i in found]


def to_rows(found: list[Issue]) -> tuple:
    """``found`` as the cache keeps it (saveindex.Facts.eggs): plain lists."""
    return tuple([i.context, i.kind, i.egg, [[h.owner, h.index, h.field, h.number] for h in i.items],
                  list(i.elsewhere), i.creature] for i in found)


def rows_ok(rows: object) -> bool:
    """Whether ``rows`` has the shape :func:`to_rows` gives."""
    def holder_ok(h: object) -> bool:
        return isinstance(h, list) and len(h) == 4 and isinstance(h[0], str) \
            and (h[1] is None or type(h[1]) is int) and isinstance(h[2], str) and type(h[3]) is int
    return isinstance(rows, (list, tuple)) and all(
        isinstance(r, list) and len(r) == 6 and isinstance(r[0], str)
        and r[1] in (NO_ITEM, DUPLICATE, NO_RECORD, STRAY)
        and type(r[2]) is int and isinstance(r[3], list) and all(holder_ok(h) for h in r[3])
        and isinstance(r[4], list) and all(isinstance(e, str) for e in r[4])
        and isinstance(r[5], str) for r in rows)


def of_facts(facts) -> list[Issue]:
    """The issues a save's facts keep (none when it keeps none)."""
    rows = getattr(facts, "eggs", None) or ()
    return [Issue(r[0], r[1], r[2], tuple(Holder(*h) for h in r[3]), tuple(r[4]), r[5])
            for r in rows]


def add_item(root: dict, context: str, n: int, data=None):
    """The edit that gives the egg record ``Eggs[n-1]`` of ``context`` its missing item: one
    ``^EGG<n>``, Product, 1 of 1, in the first free slot of the exosuit, the freighter or a
    storage container (copies.egg_homes), as the game writes one (a right-click
    adds the missing item; safe by the game's own rules).
    Refused when the record is empty, when its creature is one the game data ``data`` doesn't
    know (DESIGN.md S7; without game data that can't be told, and the app writes no save
    then), when a copy of the item is anywhere in that part of the save (a machine's, the
    grave's: it would make two), or when no inventory has room."""
    from . import copies
    from . import inventory_edits as ie
    from .edits import Edit, EditError, psd_path
    psd = psd_path(root, context)
    node = copies._node(root, psd)
    eggs = api.items(node, "Eggs")
    if not 1 <= n <= min(len(eggs), EGG_SLOTS) or _no_creature(eggs[n - 1]):
        raise EditError("That egg record is empty: there is no egg to give its item.")
    if creature_known(data, api.get(eggs[n - 1], "CreatureID")) is False:
        raise EditError("The game data doesn't know this egg's creature (a mod's?), so it is "
                        "left as it is.")
    if n in _ids(node):
        raise EditError("A copy of this egg's item is in this save already, in a machine or in "
                        "the grave's inventory: adding another would make two.")
    homes = copies.egg_homes(root, context)
    if not homes:
        raise EditError("No inventory has a free slot for the egg's item (the exosuit, the "
                        "freighter or a storage container).")
    into = homes[0]
    x, y = ie.free_slots(into)[0]
    item = {"Type": {"InventoryType": "Product"}, "Id": f"^EGG{n}", "Amount": 1, "MaxAmount": 1,
            "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
            "Index": {"X": x, "Y": y}}
    name = api.get(eggs[n - 1], "CustomName")
    label = f"the egg '{name}'" if isinstance(name, str) and name else "an egg"
    return Edit(f"add the missing item of {label} to {ie._name(into, root)}",
                (api.Insert(tuple(into.where) + ("Slots",), len(into.slots),
                            api.dumps_named(item)),))


def remove_item(root: dict, context: str, n: int, holder: Holder, data=None):
    """The edit that removes one item of the egg ``n`` of ``context`` (a duplicate's extra one,
    or one whose record is empty): the one ``holder`` names, as the Inventories page's Remove
    does (its record stays while another item names it)."""
    from . import inventory_edits as ie
    from .edits import EditError
    for inv in api.inventories_of(root):
        if (inv.context, inv.owner, inv.index, inv.field) != (
                context, holder.owner, holder.index, holder.field):
            continue
        for slot in inv.slots:
            if slot.number == holder.number and egg_number(slot.item) == n:
                return ie.delete(root, ie.SlotRef(inv.where, slot.number, slot.item,
                                                  slot.x, slot.y), data)
    raise EditError("That egg item is not where it was: read the saves again.")


#: The Assets page's tag of a row whose egg record and item do not match (red).
TAG = "egg_issue"
#: An egg item whose record is empty, listed as a row of its own (assets.egg_item_copies).
ITEM_ROW = "egg_item"


def record_in(roots, context: str, n: int):
    """(index, record) of the egg ``Eggs[n-1]`` of ``context`` in the first of ``roots``
    (decoded saves, newest first) where it is filled; None when none holds it."""
    from . import copies, edits
    for root in roots:
        try:
            node = copies._node(root, edits.psd_path(root, context))
        except edits.EditError:         # a version without that part (no expedition)
            continue
        eggs = api.items(node, "Eggs")
        if 1 <= n <= min(len(eggs), EGG_SLOTS) and isinstance(eggs[n - 1], dict) \
                and not _no_creature(eggs[n - 1]):
            return n - 1, eggs[n - 1]
    return None


def rebuild_record(root: dict, context: str, n: int, record: dict):
    """The edit that puts ``record`` (the egg record a vault version held) back into the empty
    ``Eggs[n-1]`` of ``context``, so the egg item ^EGG<n> names an egg again (both
    are offered). Refused when that record is filled now, or kept with other fields."""
    from . import copies
    from .edits import Edit, EditError, psd_path
    psd = psd_path(root, context)
    eggs = api.items(copies._node(root, psd), "Eggs")
    if not 1 <= n <= min(len(eggs), EGG_SLOTS):
        raise EditError("This save keeps no egg record for that item.")
    if not _no_creature(eggs[n - 1]):
        raise EditError("That egg record holds an egg now: the item names it again.")
    if not isinstance(eggs[n - 1], dict) or set(eggs[n - 1]) != set(record):
        raise EditError("That version keeps its eggs with other fields (another game version).")
    name = api.get(record, "CustomName")
    label = f"the egg '{name}'" if isinstance(name, str) and name else "its egg"
    return Edit(f"rebuild the record of an egg item from the vault: {label}",
                (api.Replace(psd + ("Eggs", n - 1), api.dumps(record)),))
#: The Assets page's tag of a row with another item of its egg in a machine or a grave (grey).
STRAY_TAG = "egg_stray"
