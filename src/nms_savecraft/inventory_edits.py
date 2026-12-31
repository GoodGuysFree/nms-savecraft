"""Inventory management (roadmap phase 7): change what an inventory holds - remove, move, swap,
duplicate, fill, set an amount, repair, recharge, add an item, move a stack to another
inventory. Each builds the core's patch list from the save as it is now, and refuses what the
game would not accept. Nothing here writes; :mod:`writer` does. No Tk here.

Stack limits are the game's: every slot records its own (``MaxAmount``). A new stack takes the
limit the save already shows for that item in an inventory of the same kind; else the game's
rule (:func:`rule_max`), which matched every substance and product slot of real 7.13
saves (from the game data).
"""
from __future__ import annotations

import copy
import dataclasses
import functools
import json
import random
import re
from dataclasses import dataclass
from types import SimpleNamespace

from nms_save_vault.core import api

from .edits import Edit, EditError, warning
from .gamedata import GameData, GameDataError, plain
from .present import container_colour, container_name, inventory_label

#: An inventory that holds only technology, by its field name.
TECH_ONLY = ("Inventory_TechOnly", "FreighterInventory_TechOnly")
SUBSTANCE_CAP = 9999


@dataclass(frozen=True)
class SlotRef:
    """A slot as the window showed it: its inventory (``api.Inventory.where``), its place in
    ``Slots``, the item it held and where it sat. It is found again by where it sat and what
    it held, never by its place in the list: that shifts when a stack goes or the game saves."""

    inventory: tuple
    number: int
    item: str
    x: int | None = None
    y: int | None = None


def _key(name: str) -> str:
    """The save's key for ``name``, as the core writes it."""
    return next(iter(json.loads(api.dumps_named({name: 0}))))


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        if isinstance(step, str):
            node = api.get(node, step)
        else:
            node = node[step] if isinstance(node, list) and 0 <= step < len(node) else None
    return node


#: The inventories of the save a :func:`walks_once` edit is being made from (root id, list).
_WALKED: list = []


def inventories(root: dict) -> list:
    """``api.inventories_of(root)``, walked once for a whole :func:`walks_once` edit (one of
    several slots: GGF 2026-12-24, checks once before the loop, never in it)."""
    for held_root, found in _WALKED:
        if held_root is root:
            return found
    return api.inventories_of(root)


def walks_once(fn):
    """An edit of several slots whose save is walked for its inventories once, not once per
    slot. The save is only read while the edit is made."""
    @functools.wraps(fn)
    def wrapped(root, *args, **kwargs):
        if any(held_root is root for held_root, _f in _WALKED):
            return fn(root, *args, **kwargs)
        _WALKED.append((root, api.inventories_of(root)))
        try:
            return fn(root, *args, **kwargs)
        finally:
            _WALKED.pop()
    return wrapped


def inventory(root: dict, where: tuple) -> api.Inventory:
    """The inventory at ``where`` as the save holds it now."""
    found = next((i for i in inventories(root) if i.where == tuple(where)), None)
    if found is None:
        raise EditError("This inventory is not in the save now; the list was read again.")
    return found


def _slot(root: dict, ref: SlotRef) -> tuple[api.Inventory, api.Slot]:
    inv = inventory(root, ref.inventory)
    if ref.x is not None and ref.y is not None:
        slot = next((s for s in inv.slots if (s.x, s.y) == (ref.x, ref.y)), None)
    else:
        slot = next((s for s in inv.slots if s.number == ref.number), None)
    if slot is None or slot.item != ref.item:
        raise EditError("That slot changed since it was shown; the list was read again.")
    return inv, slot


def mirrored(root: dict, edit: Edit) -> Edit:
    """``edit`` with every change to the active multi-tool's ``Store`` made to its copy in
    ``WeaponInventory`` too, while the copy matches it (as it does in every real save read):
    the save keeps the tool in use twice, and the two must not differ."""
    extra = []
    for change in edit.changes:
        where = tuple(change.where)
        hit = next((i for i in range(len(where) - 2) if where[i] == "Multitools"
                    and where[i + 2] == "Store" and isinstance(where[i + 1], int)), None)
        if hit is None:
            continue
        psd = where[:hit]
        if api.get(_node(root, psd), "ActiveMultioolIndex") != where[hit + 1]:
            continue
        store, mirror = _node(root, where[:hit + 3]), _node(root, psd + ("WeaponInventory",))
        if isinstance(store, dict) and store == mirror:
            extra.append(dataclasses.replace(change, where=psd + ("WeaponInventory",)
                                             + where[hit + 3:]))
    # every field kept: the question above all (a supercharge of the tool in use used to
    # ask nothing)
    return dataclasses.replace(edit, changes=tuple(edit.changes) + tuple(extra)) if extra \
        else edit


def _keeps_mirror(fn):
    """An edit of an inventory, made to the active multi-tool's copy too (:func:`mirrored`)."""
    @functools.wraps(fn)
    def wrapped(root, *args, **kwargs):
        return mirrored(root, fn(root, *args, **kwargs))
    return wrapped


def _occupied(inv: api.Inventory) -> dict[tuple, api.Slot]:
    return {(s.x, s.y): s for s in inv.slots if s.x is not None and s.y is not None}


#: A stack is never put in a slot with a Broken entry: the game drops it on load.
_MARKED = ("That slot is marked broken: the game drops what it holds when it loads the save. "
           "Repair the slot first.")


def _check_free(inv: api.Inventory, x: int, y: int) -> None:
    if (x, y) not in set(inv.valid):
        raise EditError("That slot is not open in this inventory.")
    if (x, y) in _occupied(inv):
        raise EditError("That slot is not empty.")
    if (x, y) in broken_slots(inv):
        raise EditError(_MARKED)


def _where_slot(inv: api.Inventory, slot: api.Slot) -> tuple:
    return tuple(inv.where) + ("Slots", slot.number)


def _set(root: dict, where: tuple, field: str, value: object):
    node = _node(root, where)
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    if api.get(node, field) is not None:
        return api.Replace(tuple(where) + (field,), api.dumps(value))
    return api.AddMember(tuple(where), field, api.dumps(value))


def _name(inv: api.Inventory, root: dict | None = None) -> str:
    """The inventory as people call it: "Container 2 - Ores", "Exosuit cargo"; ``root``: the
    save it is in, for a storage container's own name (the names are shown everywhere)."""
    chest = chest_name(root, inv) if root is not None else None
    return inventory_label(inv.owner, inv.field, chest_name=chest) + (
        " (expedition)" if inv.context == "expedition" else "")


def _named(root: dict, inv: api.Inventory) -> str:
    """:func:`_name`, with the ship's or the multi-tool's own name when it has one: "Ship
    'Gliding Heron - HomeSave'" (a save held two ships called Gliding Heron, and the change said
    only "Ship")."""
    base = _name(inv, root)
    where = tuple(inv.where)
    if inv.owner not in ("ship", "multitool") or len(where) < 2 or not isinstance(where[-2], int):
        return base
    node: object = root
    for step in where[:-1]:
        node = (node[step] if isinstance(node, list) and 0 <= step < len(node) else None) \
            if isinstance(step, int) else api.get(node, step)
    name = api.get(node, "Name")
    return f"{base} '{name}'" if isinstance(name, str) and name.strip() else base


def _item_words(root: dict, inv: api.Inventory, slot: api.Slot, data: GameData | None) -> str:
    """What a change calls the stack: an egg's item by its egg's own name, "the egg
    'Speckled'", else "an egg" (never its id, "EGG1"); anything else by
    the game's name for it."""
    if not _egg(slot):
        return _label(data, slot.item, slot.kind)
    from .edits import psd_path
    try:
        node: object = root
        for step in psd_path(root, inv.context):
            node = api.get(node, step)
    except EditError:
        return "an egg"
    eggs = api.items(node, "Eggs")
    n = int(slot.item[3:])
    name = api.get(eggs[n - 1], "CustomName") if 1 <= n <= len(eggs) else None
    return f"the egg '{name}'" if isinstance(name, str) and name.strip() else "an egg"


def _label(data: GameData | None, item: str, kind: str | None) -> str:
    found = data.item(item, kind) if data is not None else None
    return found.name if found is not None else item.encode("utf-8", "surrogateescape").hex() \
        if any("\udc80" <= ch <= "\udcff" for ch in item) else item


@_keeps_mirror
def delete(root: dict, ref: SlotRef, data: GameData | None = None) -> Edit:
    inv, slot = _slot(root, ref)
    if placeholder(slot):               # a damaged slot: Del repairs it
        return _repair_cells(root, inv, {(slot.x, slot.y)}, f"repair a slot of {_name(inv, root)}")
    return _delete(root, ref, data)


def _delete(root: dict, ref: SlotRef, data: GameData | None = None) -> Edit:
    """The edit that removes a stack. An egg's only item takes its egg with it: the slot of
    ``Eggs[n-1]`` is emptied as the game empties one, after asking (the game
    data: an item removed alone leaves its egg holding the slot for good)."""
    inv, slot = _slot(root, ref)
    what = f"remove {_label(data, slot.item, slot.kind)} from {_name(inv, root)}"
    changes = (api.Remove(_where_slot(inv, slot)),)
    return _with_its_egg(root, inv, slot, what, changes) or Edit(what, changes)


@_keeps_mirror
@walks_once
def delete_many(root: dict, refs: list, data: GameData | None = None) -> Edit:
    """The edit that removes several stacks of one inventory at once (Del with several
    picked). An egg's item goes only on its own (its egg goes with it)."""
    found = [_slot(root, ref) for ref in refs]
    if any(_egg(slot) for _inv, slot in found):
        raise EditError("An egg's item is removed on its own, with its egg: pick it alone.")
    inv = found[0][0]
    if any(i.where != inv.where for i, _s in found):
        raise EditError("Those stacks are not in one inventory.")
    changes = [api.Remove(_where_slot(inv, slot)) for _i, slot in found]
    blocked = {(s.x, s.y, BLOCKED_SLOT) for _i, s in found if placeholder(s)}
    if blocked:                         # a damaged slot's entry goes with its placeholder
        changes.append(_specials(root, inv, drop=blocked))
    return Edit(f"remove {len(found)} stacks from {_name(inv, root)}", tuple(changes))


def _with_its_egg(root: dict, inv: api.Inventory, slot: api.Slot, what: str,
                  changes: tuple) -> Edit | None:
    """``changes`` with the egg ``slot`` names emptied too, when ``slot`` holds that egg's only
    item and the egg holds a creature; None when no egg goes with it."""
    from . import copies
    from .edits import psd_path
    n = copies.egg_number(slot.item)
    if n is None:
        return None
    psd = psd_path(root, inv.context)
    game = _node(root, psd[:-1]) if len(psd) > 1 else root
    node = _node(root, psd)
    eggs = api.items(node, "Eggs")
    count = copies.egg_count(game, node, n)     # the tool in use's copy is the same item
    if not 1 <= n <= min(len(eggs), copies.EGG_SLOTS) or copies._no_creature(eggs[n - 1]) \
            or count != 1:
        return None                     # another item still names it, or it names no egg
    blank = copies._empty_egg(_node(root, psd))
    if blank is None or set(blank) != set(eggs[n - 1]):
        raise EditError("This item names an egg of this save, and Savecraft cannot empty that "
                        "egg's slot as the game does (the save keeps no empty one to copy). "
                        "Removing the item alone would leave the egg holding its slot.")
    name = api.get(eggs[n - 1], "CustomName")
    label = f"the egg '{name}'" if isinstance(name, str) and name else "its egg"
    return Edit(f"{what}, with {label}", changes + (
        api.Replace(psd + ("Eggs", n - 1), api.dumps(blank)),),
        f"Remove {label}?" if label != "its egg" else "Remove this egg?")


@_keeps_mirror
def set_amount(root: dict, ref: SlotRef, amount: int, data: GameData | None = None) -> Edit:
    inv, slot = _slot(root, ref)
    if slot.kind == "Technology":
        raise EditError("A technology has a charge, not an amount: recharge it instead.")
    most = slot.max_amount
    if not isinstance(amount, int) or isinstance(amount, bool) or not isinstance(most, int) \
            or not 1 <= amount <= most:
        raise EditError(f"The amount must be a whole number from 1 to {most:,}." if isinstance(
            most, int) else "This stack has no limit Savecraft can read.")
    return Edit(f"set {_label(data, slot.item, slot.kind)} to {amount:,}",
                (_set(root, _where_slot(inv, slot), "Amount", amount),))


def fillable(slot) -> bool:
    """Whether :func:`fill` has something to do for ``slot``: a limit, not reached, and no
    charge the game marks -1 (its button is greyed otherwise). A stack above its limit is
    full: filling it would lower it."""
    most, amount = slot.max_amount, slot.amount
    number = isinstance(amount, (int, float)) and not isinstance(amount, bool)
    return (not placeholder(slot) and isinstance(most, (int, float))
            and not isinstance(most, bool) and most > 0
            and amount != most and not (number and (amount < 0 or amount > most)))


@_keeps_mirror
def fill(root: dict, ref: SlotRef, data: GameData | None = None) -> Edit:
    """A stack to its limit; a technology recharged."""
    inv, slot = _slot(root, ref)
    if placeholder(slot):
        raise EditError(_PLACEHOLDER_WORDS)
    most = slot.max_amount
    if not isinstance(most, (int, float)) or isinstance(most, bool) or most <= 0:
        raise EditError("This slot has nothing to fill.")
    if slot.amount == most or (isinstance(slot.amount, (int, float)) and slot.amount > most):
        raise EditError("It is full already.")
    if isinstance(slot.amount, (int, float)) and slot.amount < 0:
        raise EditError("This one has no charge to fill.")   # the game marks it with -1
    verb = "recharge" if slot.kind == "Technology" else "fill"
    return Edit(f"{verb} {_label(data, slot.item, slot.kind)}",
                (_set(root, _where_slot(inv, slot), "Amount", most),))


@walks_once
def _each(root: dict, refs: list, one, data: GameData | None, verb: str, what: str) -> Edit:
    """``one`` (an edit of one stack) made to every stack ``refs`` names, in one change
    (an action works on all selected slots): "``verb`` 3 ``what`` in
    <inventory>"; one stack: ``one``'s own."""
    made = [one(root, ref, data) for ref in refs]
    if not made:
        raise EditError("None of the slots picked has that to do.")
    if len(made) == 1:
        return made[0]
    inv, _slot_ = _slot(root, refs[0])
    return Edit(f"{verb} {len(made)} {what} in {_name(inv, root)}",
                tuple(c for edit in made for c in edit.changes))


@walks_once
def fill_many(root: dict, refs: list, data: GameData | None = None) -> Edit:
    """Every stack ``refs`` names to its limit, a technology recharged (:func:`fill`)."""
    tech = all(_slot(root, ref)[1].kind == "Technology" for ref in refs)
    return _each(root, refs, fill, data, "recharge" if tech else "fill",
                 "technologies" if tech else "stacks")


def repair_many(root: dict, refs: list, data: GameData | None = None) -> Edit:
    """Every technology ``refs`` names mended (:func:`repair`)."""
    return _each(root, refs, repair, data, "repair", "technologies")


def damage_many(root: dict, refs: list, data: GameData | None = None) -> Edit:
    """Every technology ``refs`` names broken (:func:`damage`)."""
    return _each(root, refs, damage, data, "damage", "technologies")


def broken(slot) -> bool:
    """Whether the game draws ``slot`` as damaged (confirmed from the game data): a technology at
    DamageFactor 1.0 or more. A substance's or a product's DamageFactor is never drawn, and a
    technology's below 1.0 neither."""
    d = slot.damage
    return (slot.kind == "Technology" and isinstance(d, (int, float))
            and not isinstance(d, bool) and d >= 1.0)


def needs_repair(slot) -> bool:
    """What Repair mends: a broken technology, or one not installed yet; never a damaged
    slot's placeholder (Repair the slot mends that)."""
    return slot.kind == "Technology" and not placeholder(slot) and (
        broken(slot) or slot.installed is False)


#: A special slot the game itself never writes for damage: the game drops what such a slot
#: holds when it loads the save. Savecraft's "Damage the slot" wrote them before 0.0.1 (nothing
#: special showed for these slots in the game); Repair the slot takes them away.
BROKEN_SLOT = "Broken"
#: The special slot the game puts with a damaged slot's placeholder technology.
BLOCKED_SLOT = "BlockedByBrokenTech"
#: The placeholder technologies the game puts in a damaged slot, by inventory (owner, field):
#: the id's stem and how many there are, one picked at random as the game picks.
#: The game damages no other inventory's slots (the exosuit's, the freighter's, an exocraft's,
#: a ship's cargo, a chest).
DAMAGE_FAMILIES = {("ship", "Inventory"): ("SHIPSLOT_DMG", 12),
                   ("ship", "Inventory_TechOnly"): ("SHIPSLOT_DMG", 12),
                   ("multitool", "Store"): ("WEAPSLOT_DMG", 12)}
#: A Sentinel (Robot) multi-tool's placeholders.
SENTINEL_DAMAGE = ("WEAPSENT_DMG", 4)
#: The game's placeholder ids, its expedition rewards' (SHIPEASY, WEAPEASY) too.
_PLACEHOLDER = re.compile(r"(?:SHIPSLOT|SHIPEASY|WEAPSLOT|WEAPSENT|WEAPEASY)_DMG\d+")
#: A placeholder slot's MaxAmount (120 of 120 slots in the test saves).
_PLACEHOLDER_MAX = 100
_PLACEHOLDER_WORDS = "This is a damaged slot, not a technology: Repair the slot instead."
_RANDOM = random.Random()


def placeholder(slot) -> bool:
    """Whether ``slot`` holds a damaged slot's placeholder technology: a damaged slot as the
    game makes one."""
    item = getattr(slot, "item", None) or ""
    return getattr(slot, "kind", None) == "Technology" \
        and _PLACEHOLDER.fullmatch(item.split("#", 1)[0]) is not None


def broken_slots(inv: api.Inventory) -> set[tuple[int, int]]:
    """The slots with a Broken entry (:data:`BROKEN_SLOT`): what they hold is dropped on load."""
    return {(s.x, s.y) for s in inv.special if s.kind == BROKEN_SLOT}


def damaged_cells(inv: api.Inventory) -> set[tuple[int, int]]:
    """The slots Repair the slot mends: a placeholder's, and a Broken entry's."""
    return {(s.x, s.y) for s in inv.slots if placeholder(s)} | broken_slots(inv)


def dropped_on_load(inv: api.Inventory) -> set[tuple[int, int]]:
    """The slots whose stack the game drops when it loads the save: a Broken entry's, holding
    one."""
    return broken_slots(inv) & {(s.x, s.y) for s in inv.slots if s.item}


def slot_damage_refused(inv: api.Inventory, x: int, y: int) -> str:
    """Why the slot (x, y) of ``inv`` is not damaged as the game damages one ("" when it
    may be): only an empty, open slot of a ship's or a multi-tool's inventory."""
    if (inv.owner, inv.field) not in DAMAGE_FAMILIES:
        return "the game damages slots only in a ship's or a multi-tool's inventories"
    if (x, y) not in set(inv.valid):
        return "that slot is not open"
    if (x, y) in _occupied(inv):
        return "the game damages only an empty slot"
    return ""


def _damage_family(root: dict, inv: api.Inventory, data: GameData | None) -> tuple[str, int]:
    """The placeholders for ``inv``: a Sentinel multi-tool's own, when the game data tells."""
    family = DAMAGE_FAMILIES[(inv.owner, inv.field)]
    if inv.owner == "multitool" and data is not None:
        from . import upgrades
        seeds = upgrades.tool_seeds(_node(root, tuple(inv.where[:-1])))
        if upgrades.tool_type(data, model_of(root, inv), seeds[0] if seeds else None) == "Robot":
            family = SENTINEL_DAMAGE
    return family


def _specials(root: dict, inv: api.Inventory, drop=frozenset(), add=()):
    """The inventory's SpecialSlots without the entries ``drop`` names ((x, y, kind)) and with
    one for each of ``add`` ((x, y, kind))."""
    held = api.items(_node(root, tuple(inv.where)), "SpecialSlots") or []
    kept = [api.dumps(raw) for raw, s in zip(held, inv.special) if (s.x, s.y, s.kind) not in drop]
    new = [api.dumps_named({"Type": {"InventorySpecialSlotType": kind},
                            "Index": {"X": x, "Y": y}}) for x, y, kind in add]
    return _special_slots(root, inv, b"[" + b",".join(kept + new) + b"]")


def _repair_cells(root: dict, inv: api.Inventory, cells: set, what: str) -> Edit:
    """The damaged slots ``cells`` mended as the game mends one: its placeholder and its
    BlockedByBrokenTech entry go, and a Broken entry; an ordinary empty slot is left (what a
    Broken one holds stays)."""
    changes = [api.Remove(_where_slot(inv, s)) for s in inv.slots
               if placeholder(s) and (s.x, s.y) in cells]
    drop = {(x, y, kind) for x, y in cells for kind in (BLOCKED_SLOT, BROKEN_SLOT)}
    if any((s.x, s.y, s.kind) in drop for s in inv.special):
        changes.append(_specials(root, inv, drop=drop))
    return Edit(what, tuple(changes))


@_keeps_mirror
def damage(root: dict, ref: SlotRef, data: GameData | None = None) -> Edit:
    """Break a technology as the game does (DamageFactor 1.0, installed)."""
    inv, slot = _slot(root, ref)
    if slot.kind != "Technology":
        raise EditError("Only technology is damaged as an item (the game never shows a "
                        "substance or product damaged); damage the slot instead.")
    if broken(slot):
        raise EditError("It is damaged already.")
    where = _where_slot(inv, slot)
    return Edit(f"damage {_label(data, slot.item, slot.kind)}",
                (_set(root, where, "DamageFactor", 1.0), _set(root, where, "FullyInstalled", True)))


def _special_slots(root: dict, inv: api.Inventory, raw: bytes):
    """The inventory's SpecialSlots set to ``raw``; added where the save has no such field."""
    node = _node(root, tuple(inv.where))
    if isinstance(node, dict) and api.get(node, "SpecialSlots") is None:
        return api.AddMember(tuple(inv.where), "SpecialSlots", raw)
    return api.Replace(tuple(inv.where) + ("SpecialSlots",), raw)


def _special_without(root: dict, inv: api.Inventory, drop: set) -> bytes:
    """The inventory's SpecialSlots, raw, without the entries ``drop`` names ((x, y, kind))."""
    held = api.items(_node(root, tuple(inv.where)), "SpecialSlots")
    kept = [api.dumps(raw) for raw, s in zip(held, inv.special) if (s.x, s.y, s.kind) not in drop]
    return b"[" + b",".join(kept) + b"]"


def _special_added(root: dict, inv: api.Inventory, cells: list, kind: str):
    """The inventory's SpecialSlots with an entry of ``kind`` for each of ``cells`` added."""
    held = api.items(_node(root, tuple(inv.where)), "SpecialSlots")
    new = [api.dumps_named({"Type": {"InventorySpecialSlotType": kind},
                            "Index": {"X": x, "Y": y}}) for x, y in cells]
    return _special_slots(root, inv, b"[" + b",".join([api.dumps(s) for s in held] + new) + b"]")


def _slots_words(n: int, inv: api.Inventory) -> str:
    return f"a slot of {_name(inv)}" if n == 1 else f"{n} slots of {_name(inv)}"


@_keeps_mirror
def damage_slot(root: dict, where: tuple, x: int, y: int, data: GameData | None = None) -> Edit:
    """Damage the empty slot (x, y) as the game damages one:
    a placeholder technology in it (SHIPSLOT_DMG<n>, WEAPSLOT_DMG<n>, one at random) and a
    BlockedByBrokenTech entry at its index, in a ship's or a multi-tool's inventory only
    (:func:`slot_damage_refused`)."""
    return _damage_slots(root, where, [(x, y)], data)


@_keeps_mirror
def damage_slots(root: dict, where: tuple, cells: list, data: GameData | None = None) -> Edit:
    """Damage the empty slots ``cells``, in one change (several picked)."""
    return _damage_slots(root, where, cells, data)


def _damage_slots(root: dict, where: tuple, cells: list, data: GameData | None = None) -> Edit:
    inv = inventory(root, where)
    cells = list(dict.fromkeys(cells))
    if not cells:
        raise EditError("None of the slots picked can be damaged.")
    for x, y in cells:
        why = slot_damage_refused(inv, x, y)
        if why:
            raise EditError(f"{why[0].upper()}{why[1:]}.")
    stem, many = _damage_family(root, inv, data)
    held = api.items(_node(root, tuple(inv.where)), "Slots") or []
    new = [api.dumps_named({"Type": {"InventoryType": "Technology"},
                            "Id": f"^{stem}{_RANDOM.randint(1, many)}", "Amount": 1,
                            "MaxAmount": _PLACEHOLDER_MAX, "DamageFactor": 1.0,
                            "FullyInstalled": True, "AddedAutomatically": False,
                            "Index": {"X": x, "Y": y}}) for x, y in cells]
    # the slots list set whole (the core puts no two elements in at one point of one list in
    # one change), and the entries: a Broken one there before goes
    slots = api.Replace(tuple(inv.where) + ("Slots",),
                        b"[" + b",".join([api.dumps(s) for s in held] + new) + b"]")
    special = _specials(root, inv, drop={(x, y, BROKEN_SLOT) for x, y in cells},
                        add=[(x, y, BLOCKED_SLOT) for x, y in cells])
    return Edit(f"damage {_slots_words(len(cells), inv)}", (slots, special))


@_keeps_mirror
def repair_slot(root: dict, where: tuple, x: int, y: int) -> Edit:
    """Mend the damaged slot (x, y) as the game does (:func:`_repair_cells`)."""
    inv = inventory(root, where)
    if (x, y) not in damaged_cells(inv):
        raise EditError("That slot is not damaged.")
    return _repair_cells(root, inv, {(x, y)}, f"repair a slot of {_name(inv, root)}")


@_keeps_mirror
def repair_slots(root: dict, where: tuple, cells: list | None = None) -> Edit:
    """Mend every broken slot ("Repair all slots"), or those of ``cells`` (several
    picked); what they hold stays."""
    inv = inventory(root, where)
    damaged = damaged_cells(inv)
    if cells is not None:
        damaged &= set(cells)
    if not damaged:
        raise EditError("No slot here is damaged." if cells is None
                        else "None of the slots picked is damaged.")
    n = len(damaged)
    return _repair_cells(root, inv, damaged,
                         f"repair {n} damaged slot{'s' if n != 1 else ''} of {_name(inv, root)}")


@_keeps_mirror
def repair(root: dict, ref: SlotRef, data: GameData | None = None) -> Edit:
    inv, slot = _slot(root, ref)
    if placeholder(slot):
        raise EditError(_PLACEHOLDER_WORDS)
    if not needs_repair(slot):
        raise EditError("It is not damaged.")
    where = _where_slot(inv, slot)
    return Edit(f"repair {_label(data, slot.item, slot.kind)}",
                (_set(root, where, "DamageFactor", 0.0), _set(root, where, "FullyInstalled", True)))


def _index_raw(x: int, y: int) -> bytes:
    return api.dumps_named({"X": x, "Y": y})


@_keeps_mirror
def move(root: dict, ref: SlotRef, x: int, y: int, data: GameData | None = None) -> Edit:
    """A stack to another slot of its inventory; one there trades places with it."""
    inv, slot = _slot(root, ref)
    if (x, y) == (slot.x, slot.y):
        raise EditError("It is there already.")
    if (x, y) not in set(inv.valid):
        raise EditError("That slot is not open in this inventory.")
    other = _occupied(inv).get((x, y))
    if placeholder(slot) or (other is not None and placeholder(other)):
        # its entry stays at its index: moved, the game would drop it
        raise EditError(_STAYS)
    if (x, y) in broken_slots(inv) or (other is not None and (slot.x, slot.y) in broken_slots(inv)):
        raise EditError(_MARKED)
    joined = _join(inv, slot, other, data, root=root)
    if joined is not None:
        return joined
    changes = [api.Replace(_where_slot(inv, slot) + ("Index",), _index_raw(x, y))]
    if other is not None:
        changes.append(api.Replace(_where_slot(inv, other) + ("Index",), _index_raw(slot.x, slot.y)))
    what = "swap" if other is not None else "move"
    return Edit(f"{what} {_label(data, slot.item, slot.kind)} in {_name(inv, root)}",
                tuple(changes))


_STAYS = "A damaged slot stays where it is: repair it to use the slot."


@_keeps_mirror
def move_many(root: dict, refs: list, dx: int, dy: int, data: GameData | None = None) -> Edit:
    """Several stacks of one inventory moved together by (dx, dy), keeping their arrangement
    (several picked, one dragged, as in cargo). Each
    lands on an open, empty slot, or one another of them leaves; none on a slot marked broken.
    Otherwise none moves, and the refusal says why."""
    found = [_slot(root, ref) for ref in refs]
    if not found:
        raise EditError("Pick a stack first.")
    inv = found[0][0]
    if any(i.where != inv.where for i, _s in found):
        raise EditError("Those stacks are not in one inventory.")
    if (dx, dy) == (0, 0):
        raise EditError("They are there already.")
    moving = {(s.x, s.y) for _i, s in found}
    taken, marked, valid = _occupied(inv), broken_slots(inv), set(inv.valid)
    changes = []
    for _i, s in found:
        if placeholder(s):
            raise EditError(_STAYS)
        x, y = s.x + dx, s.y + dy
        why = ("is not open" if (x, y) not in valid
               else "holds a stack" if (x, y) in taken and (x, y) not in moving
               else "is marked broken (repair the slot first)" if (x, y) in marked else "")
        if why:
            raise EditError(f"{_label(data, s.item, s.kind)} would go to column {x + 1}, row "
                            f"{y + 1}, which {why}. Nothing was moved.")
        changes.append(api.Replace(_where_slot(inv, s) + ("Index",), _index_raw(x, y)))
    return Edit(f"move {len(found)} stacks in {_name(inv, root)}", tuple(changes))


def _join(inv: api.Inventory, slot: api.Slot, other: api.Slot | None,
          data: GameData | None, *, root: dict | None = None) -> Edit | None:
    """``slot`` dropped on ``other`` of the same substance or product joins it, as the game
    does: up to ``other``'s limit, what does not fit stays where it was.
    None when they do not join (another item, technology, an egg, a seeded id, a full stack):
    then they trade places."""
    if other is None or other.item != slot.item or other.kind != slot.kind \
            or slot.kind not in ("Substance", "Product") or _egg(slot) or "#" in (slot.item or ""):
        return None
    counts = (slot.amount, other.amount, other.max_amount)
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in counts):
        return None
    mine, theirs, most = counts
    if theirs >= most or mine <= 0:
        return None
    moved = min(mine, most - theirs)
    changes = [api.Replace(_where_slot(inv, other) + ("Amount",), api.dumps(theirs + moved))]
    if moved == mine:
        changes.append(api.Remove(_where_slot(inv, slot)))
    else:
        changes.append(api.Replace(_where_slot(inv, slot) + ("Amount",), api.dumps(mine - moved)))
    return Edit(f"merge {_label(data, slot.item, slot.kind)} in {_name(inv, root)}", tuple(changes))


def _copy_raw(root: dict, inv: api.Inventory, slot: api.Slot, x: int, y: int,
              max_amount: object = None, amount: object = None) -> bytes:
    """The slot's whole object as the save holds it (every field kept), at (x, y), with a new
    limit and amount when given."""
    node = copy.deepcopy(_node(root, _where_slot(inv, slot)))
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    node[_key("Index")] = json.loads(_index_raw(x, y))
    if max_amount is not None:
        node[_key("MaxAmount")] = max_amount
    if amount is not None:
        node[_key("Amount")] = amount
    return api.dumps(node)


def _egg(slot: api.Slot) -> bool:
    """Whether ``slot`` holds an egg: ``^EGG<n>`` is the egg of ``Eggs[n-1]`` of its own
    save and context (copies.copy_egg), so it never leaves them nor is made twice. Within
    them it may sit in any inventory: the game finds the egg by the number alone (from the
    game data)."""
    item = slot.item or ""
    return item.startswith("EGG") and item[3:].isascii() and item[3:].isdigit()


_EGG = ("An egg's item names its egg in this save and its game (main or expedition); it "
        "goes to another save or game only with its egg: Copy or Move, on the egg's card.")
_EGG_TWICE = "Eggs cannot be duplicated."


_ONE_OF_A_KIND = warning("This is a story or quest item: the game expects only one. It "
                         "tolerates two, but a quest may not go as planned. Make it anyway?")
_SEEDED = warning("This item is made from its own seed: the copy is the same item twice. "
                  "Make it anyway?")


def _twice_refused(slot: api.Slot, data: GameData | None) -> str:
    """Refuse a copy of ``slot`` in its own save where the item must not appear twice
    (from the game data): technology; an egg; an id that is not text or holds a seed
    (``#``); one the game data does not know; a procedural item; a story or quest item
    (``StackMultiplier`` 0, or not to be sent to another player). Of those, only an egg, a
    technology and what Savecraft cannot tell are refused; a seeded or a story item is the
    question returned (the game tolerates two), "" for none."""
    if _egg(slot):
        raise EditError(_EGG_TWICE)
    if slot.kind == "Technology":
        raise EditError("A technology is installed once; it is not duplicated.")
    item = slot.item or ""
    if item and ord(item[0]) >= 0x80 and data is not None and data.item(item, slot.kind):
        # an archived technology package: any number is safe, and the game keeps its limits
        # when one is installed (from the game data)
        return ""
    if not item or ord(item[0]) >= 0x80:
        raise EditError("Savecraft cannot tell what this item is (its id is not text): it is "
                        "not duplicated.")
    if "#" in item:
        return _SEEDED
    found = data.item(item, slot.kind) if data is not None else None
    if data is None:
        raise EditError("Savecraft needs the game data to tell whether this may be duplicated.")
    if found is None:
        raise EditError("The game data does not know this item: it is not duplicated.")
    if found.table == "items.procproduct":
        return _SEEDED
    try:
        game = (data.table(found.table).get(found.id) or {}).get("game") or {}
    except GameDataError:
        game = {}
    if game.get("Type") == "CreatureEgg":
        raise EditError(_EGG_TWICE)
    if game.get("StackMultiplier") == 0 or game.get("CanSendToOtherPlayers") is False:
        return _ONE_OF_A_KIND
    return ""


@_keeps_mirror
def duplicate(root: dict, ref: SlotRef, x: int, y: int, data: GameData | None = None) -> Edit:
    """A copy of a stack in a free slot of its own inventory, refused where the item must
    not appear twice (:func:`_twice_refused`); no more of it than a stack there may hold."""
    inv, slot = _slot(root, ref)
    ask = _twice_refused(slot, data)
    _check_free(inv, x, y)
    most = rule_max(root, inv, slot.item, slot.kind, data)
    amount = slot.amount
    if most is not None and isinstance(amount, (int, float)) and amount > most:
        amount = most                   # the game lowers MaxAmount on load, not Amount
    return Edit(f"duplicate {_label(data, slot.item, slot.kind)} in {_name(inv, root)}",
                (api.Insert(tuple(inv.where) + ("Slots",), len(inv.slots),
                            _copy_raw(root, inv, slot, x, y, most, amount)),), ask)


def even_split(amount: int) -> int:
    """What stays in the slot split by default (an even split): the
    larger half."""
    return amount - amount // 2


def split_refused(slot: api.Slot, inv: api.Inventory) -> str:
    """Why ``slot`` of ``inv`` cannot be split ("" when it can): a technology, an egg (its item
    names one egg), a stack of one, no free slot, a cargo inventory (:func:`retired`)."""
    if retired(inv):
        return RETIRED
    if slot.kind == "Technology":
        return "a technology is not split"
    if _egg(slot):
        return "an egg is not split"
    if not _int(slot.amount) or slot.amount < 2:
        return "a stack of one"
    if not free_slots(inv):
        return "no free slot in this inventory"
    return ""


@_keeps_mirror
def split(root: dict, ref: SlotRef, keep: int, x: int, y: int,
          data: GameData | None = None) -> Edit:
    """A stack split in two: ``keep`` stays in its slot, the rest goes
    into the free slot (x, y) of the same inventory, the same item with every field kept (its
    limit too: the same inventory)."""
    inv, slot = _slot(root, ref)
    why = split_refused(slot, inv)
    if why:
        raise EditError(f"This stack cannot be split: {why}.")
    amount = slot.amount
    if not _int(keep) or not 1 <= keep <= amount - 1:
        raise EditError(f"What stays must be a whole number from 1 to {amount - 1:,}.")
    _check_free(inv, x, y)
    moved = amount - keep
    return Edit(f"split {_label(data, slot.item, slot.kind)} in {_name(inv, root)}: {keep:,} stay, "
                f"{moved:,} to a new stack",
                (_set(root, _where_slot(inv, slot), "Amount", keep),
                 api.Insert(tuple(inv.where) + ("Slots",), len(inv.slots),
                            _copy_raw(root, inv, slot, x, y, None, moved))))


def known_max(root: dict, inv: api.Inventory, item: str, kind: str | None,
              data: GameData | None) -> int | None:
    """How many of ``item`` fit in a stack of ``inv``: what a stack of it in an inventory of
    the same kind (context and stack group) shows, else the game's rule (:func:`rule_max`);
    None when neither tells."""
    return most_seen(api.inventories_of(root), stack_option(root, inv), inv, item, kind, data)


def most_seen(inventories, option: object, inv: api.Inventory, item: str, kind: str | None,
              data: GameData | None) -> int | None:
    """:func:`known_max` from a save's inventories and its stack-limit setting (``option``,
    :func:`stack_option`) already read: what the Add item window starts at (Add item
    into cargo defaults to the most)."""
    for other in inventories:
        if (other.context, other.stack_group) != (inv.context, inv.stack_group):
            continue
        for s in other.slots:
            if s.item == item and isinstance(s.max_amount, int) and s.max_amount > 0:
                return s.max_amount
    return _rule(option, inv, item, kind, data)


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def rule_max(root: dict, inv: api.Inventory, item: str, kind: str | None,
             data: GameData | None) -> int | None:
    """The game's stack limit for a substance or a product in ``inv`` (from the game
    data, ``likely``; it matched every such slot of real 7.13 saves): 1 when the
    item's ``StackMultiplier`` is 0, else ``Max<Kind>StackSizes[option][group]`` times it,
    capped at ``<Kind>StackLimit``; the option is the save's stack-limit setting. None when
    the game data does not say."""
    return _rule(stack_option(root, inv), inv, item, kind, data)


def _rule(option: object, inv: api.Inventory, item: str, kind: str | None,
          data: GameData | None) -> int | None:
    if data is None or kind not in ("Substance", "Product"):
        return None
    found = data.item(item, kind)
    if found is None:
        return None
    if kind == "Product" and found.table in ("items.technology", "items.proctech"):
        return 1                        # an archived package: 1 of 1
    try:
        limits = data.table("rules.stack_limits")
        record = data.table(found.table).get(found.id, {})
    except GameDataError:
        return None
    game = (limits.get(option) or {}).get("game") or {}
    sizes = game.get(f"Max{kind}StackSizes") or {}
    group = inv.stack_group or "Default"
    base = sizes.get(group)
    cap = game.get(f"{kind}StackLimit", SUBSTANCE_CAP)
    multiplier = (record.get("game") or {}).get("StackMultiplier")
    if not (_int(base) and _int(cap) and _int(multiplier)) or multiplier < 0:
        return None
    return 1 if multiplier == 0 else min(base * multiplier, cap)


def stack_option(root: dict, inv: api.Inventory) -> object:
    """The save's stack-limit setting (its difficulty) for ``inv``'s context."""
    psd = ("PlayerStateData",) if inv.where[0] == "PlayerStateData" else tuple(inv.where[:2])
    return api.get(_node(root, psd), "DifficultyState", "Settings", "InventoryStackLimits",
                   "InventoryStackLimitsDifficulty")


def chest_name(root: dict, inv: api.Inventory) -> str | None:
    """A storage container's own name, as the Inventories page shows it ("" while it has none);
    None for any other inventory."""
    if inv.owner != "storage" or not _CHEST.fullmatch(inv.field):
        return None
    return container_name(api.get(_node(root, inv.where), "Name"))


def chest_colour(root: dict, inv: api.Inventory, data=None) -> str | None:
    """The colour a storage container's name gives it, "#RRGGBB"
    (:func:`present.container_colour`); None for a name with no colour and for any other
    inventory (a swatch by its name)."""
    if inv.owner != "storage" or not _CHEST.fullmatch(inv.field):
        return None
    return container_colour(api.get(_node(root, inv.where), "Name"), data)


#: The longest name the game's naming box takes, its colour's marks counted.
CHEST_NAME_MOST = 42
#: The name a container has until the player names one (the game shows its number).
CHEST_UNNAMED = "BLD_STORAGE_NAME"
_COLOUR_OPEN = re.compile(r"^<([A-Za-z0-9_]+)>")
_CHEST_NUMBER = re.compile(r"Chest(\d+)Inventory")


def rename_chest(root: dict, inv: api.Inventory, name: str) -> Edit:
    """The edit that names the storage container ``inv`` ``name``, as the game's naming
    box does: in the context it is in, at most
    :data:`CHEST_NAME_MOST` characters with its colour's marks, no tab, line break or other
    control character. A container with a colour keeps it ("Keep its colour"), closed with
    ``<>`` as the game closes its own; < and > are left to colours, which come later. An empty
    name gives the container back its number."""
    chest = _CHEST_NUMBER.fullmatch(inv.field)
    if inv.owner != "storage" or not chest:
        raise EditError("Only a storage container can be renamed here.")
    node = _node(root, inv.where)
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this container where it expected it in the "
                        "save, so nothing was changed.")
    name = name.strip()
    if "\t" in name:
        raise EditError("A container's name holds no tab.")
    if "\n" in name or "\r" in name:
        raise EditError("A container's name holds no line break.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise EditError("A container's name holds no control character.")
    if "<" in name or ">" in name:
        raise EditError("A container's name holds no < or >: the game takes them for a colour.")
    number = int(chest.group(1)) - 1                # the game numbers them from 0
    if not name:
        raw = CHEST_UNNAMED
    else:
        old = api.get(node, "Name")
        colour = _COLOUR_OPEN.match(old) if isinstance(old, str) else None
        raw = f"<{colour.group(1)}>{name}<>" if colour else name
        if len(raw) > CHEST_NAME_MOST:
            room = CHEST_NAME_MOST - (len(raw) - len(name))
            raise EditError(f"A container's name is at most {room} characters"
                            + (" with its colour." if colour else "."))
    what = (f"give container {number} its number back" if not name else
            f"rename container {number} to '{name}'")
    return Edit(what, (api.Replace(tuple(inv.where) + ("Name",), api.dumps(raw)),))


#: A name's colour marks as the game reads them: "<RED>" opens a colour, "<>" or the "</>"
#: players type closes it.
_NAME_MARKS = re.compile(r"<[A-Za-z0-9_]*>|</>")
_NOT_TEXT = re.compile("[\ud800-\udfff]")


def chest_name_refused(raw: str) -> str:
    """Why the game's naming box would not take ``raw``, a container's name with its colour
    marks, by :func:`rename_chest`'s rules ("" when it would): at most
    :data:`CHEST_NAME_MOST` characters, no control character, no < or > but a colour's."""
    if len(raw) > CHEST_NAME_MOST:
        return f"longer than {CHEST_NAME_MOST} characters"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return "it holds a control character"
    if _NOT_TEXT.search(raw):
        return "it holds bytes that are not text"
    bare = _NAME_MARKS.sub("", raw)
    if "<" in bare or ">" in bare:
        return "it holds < or > that is not a colour"
    return ""


def chests_of(root: dict, context: str) -> dict[int, tuple[api.Inventory, object]]:
    """The storage containers of ``root``'s game ``context`` by the game's number (0-9): each
    one's inventory and its Name as the save holds it."""
    out = {}
    for inv in api.inventories_of(root):
        chest = _CHEST_NUMBER.fullmatch(inv.field)
        if inv.owner == "storage" and chest and inv.context == context:
            out[int(chest.group(1)) - 1] = (inv, api.get(_node(root, inv.where), "Name"))
    return out


def _same_name(a: object, b: object) -> bool:
    """Two names the game shows alike: a colour closed with "</>" or "<>" is one colour."""
    return isinstance(a, str) and isinstance(b, str) and \
        a.replace("</>", "<>").strip() == b.replace("</>", "<>").strip()


@dataclass(frozen=True)
class NameCopy:
    """What Copy container names would do, container by the
    game's number: ``fill`` (number, name) of those here with no name of their own;
    ``change`` (number, name here, name there) of those named otherwise here; ``refused``
    (number, why) of names there the game's naming box would not take (left out)."""

    fill: tuple = ()
    change: tuple = ()
    refused: tuple = ()


def chest_names_to_copy(source: dict, source_context: str, target: dict,
                        context: str) -> NameCopy:
    """What copying the container names of ``source``'s game ``source_context`` into
    ``target``'s game ``context`` would do (:class:`NameCopy`). A container with no name there
    gives none; one that is not here takes none."""
    there, here = chests_of(source, source_context), chests_of(target, context)
    fill, change, refused = [], [], []
    for number in sorted(there):
        _inv, raw = there[number]
        if number not in here or not container_name(raw):
            continue
        old = here[number][1]
        if _same_name(old, raw):
            continue
        why = chest_name_refused(raw)
        if why:
            refused.append((number, why))
        elif container_name(old):
            change.append((number, old, raw))
        else:
            fill.append((number, raw))
    return NameCopy(tuple(fill), tuple(change), tuple(refused))


def copy_chest_names(source: dict, source_context: str, target: dict, context: str, *,
                     overwrite: bool, name: str = "") -> Edit:
    """The edit that gives the containers of ``target``'s game ``context`` with no name the
    names of ``source``'s game ``source_context``, container by number, colours and all; with
    ``overwrite`` those named otherwise too (asked, listing them). ``name``: the other save,
    for the change's words. One change, whatever the number of names."""
    plan = chest_names_to_copy(source, source_context, target, context)
    here = chests_of(target, context)
    pairs = sorted(list(plan.fill) + ([(n, raw) for n, _old, raw in plan.change]
                                      if overwrite else []))
    if not pairs:
        raise EditError("There is no container name to copy: every container named in that "
                        "save has that name here, or a name of its own.")
    changes = tuple(_set(target, here[number][0].where, "Name", raw) for number, raw in pairs)
    n = len(pairs)
    what = (f"copy {n} container name{'s' if n != 1 else ''}"
            + (f" from '{name}'" if name else " from another save")
            + (" into the expedition" if context == "expedition" else ""))
    return Edit(what, changes)


def tech_only(inv: api.Inventory) -> bool:
    """An inventory that holds technology only: a technology inventory, or a multi-tool's."""
    return inv.field in TECH_ONLY or inv.owner == "multitool"


#: Why nothing goes into a cargo inventory: the game no longer uses them (ships, corvettes,
#: the exosuit, exocraft and the freighter); an old save's may still hold things to take out.
RETIRED = "the game no longer uses this inventory"


def retired(inv: api.Inventory) -> bool:
    """A cargo inventory (``Inventory_Cargo``, ``FreighterInventory_Cargo``): the game no
    longer uses it. What it holds may be taken out; nothing goes in."""
    return inv.field.endswith("_Cargo")


def _accepts(inv: api.Inventory, kind: str | None) -> None:
    if retired(inv):
        raise EditError(f"Nothing goes into a cargo inventory: {RETIRED}.")
    if kind == "Technology":
        raise EditError("Technology is installed where it is; it does not move between inventories.")
    if tech_only(inv):
        raise EditError("A technology inventory holds technology only.")


#: The main product table's kinds that are unlocks, learned and never held in a slot, and its
#: one template (from the game data).
_UNLOCKS = frozenset({"Emote", "CustomisationPart", "ExhibitBone"})


def _cooking(item: str, game: dict) -> bool:
    return game.get("CookingIngredient") is True


#: The bait table's ids (the game's filter's bait case reads this table).
BAIT = frozenset({"FISHBAIT_1", "FISHBAIT_2", "FISHBAIT_3", "FISHBAIT_DAY", "FISHBAIT_NIGHT",
                  "FISHBAIT_STORM"})
#: In the fish table but typed Curiosity (in the game data).
ODD_FISH = frozenset({"F_BOSS_JELLY", "F_JELLYCHILD"})


def _bait(item: str, game: dict) -> bool:
    return item in BAIT


def _corvette_part(item: str, game: dict) -> bool:
    """A corvette part has a CorvettePartCategory (in the game data, 122 B_* ids are planet
    base parts such as B_WALL)."""
    return game.get("CorvettePartCategory") not in (None, "", "None")


#: What the game itself puts in each special container (likely, from 38
#: saves; corrected since); also every move or copy into one (:func:`_fits`):
#: (what it holds, as said, and the test of an item). Any other inventory takes every item.
CONTAINERS = {
    "CookingIngredientsInventory": ("cooking ingredients", _cooking),
    "FishBaitBoxInventory": ("bait or cooking ingredients", lambda i, g: _bait(i, g) or _cooking(i, g)),
    "FishPlatformInventory": ("fish and bait", lambda i, g: g.get("Type") == "Fish" or i in ODD_FISH
                              or _bait(i, g)),
    "FoodUnitInventory": ("food that gives a bonus",
                          lambda i, g: g.get("FoodBonusStat") not in (None, "", "Unspecified")),
    "CorvetteStorageInventory": ("corvette parts", _corvette_part),
}
#: The product tables Add item offers from: the base parts (corvette parts) only where they go.
ADD_TABLES = (("items.substance", "Substance"), ("items.product", "Product"))
_CORVETTE_PARTS = ("items.basepart", "Product")


def _fits(dst: api.Inventory, slot: api.Slot, data: GameData | None) -> None:
    """Refuse a stack moved or copied into a special container the game would not put it in
    (it is kept and ignored there, a lost slot); every other inventory takes it."""
    rule = CONTAINERS.get(dst.field)
    if rule is None:
        return
    found = data.item(slot.item, slot.kind) if data is not None and slot.item else None
    if found is None:
        raise EditError(f"Savecraft cannot tell whether {_name(dst)} takes this.")
    try:
        game = (data.table(found.table).get(found.id) or {}).get("game") or {}
    except GameDataError:
        game = {}
    if not rule[1](found.id, game):
        raise EditError(f"The game puts only {rule[0]} in {_name(dst)}.")


def add_tables(inv: api.Inventory | None) -> tuple[tuple[str, str], ...]:
    """The game data tables (table, kind) Add item offers from for ``inv``."""
    if inv is not None and inv.field == "CorvetteStorageInventory":
        return (_CORVETTE_PARTS,)
    return ADD_TABLES


def add_refused(inv: api.Inventory | None, item: str, kind: str,
                data: GameData | None, tolerated: bool = False) -> str | None:
    """Why the game's ``item`` is not added to ``inv`` (None: it may be): only a substance or a
    product the game data knows, not retired (the game renames it on load), not an unlock;
    in a special container, only what the game puts there (:data:`CONTAINERS`).
    ``tolerated``: Add item's "Show non-item items":
    what the game builds or unlocks but never holds is not refused (adding it asks first,
    :func:`add_item`); what it cannot keep, and what it only shows, is."""
    if kind not in ("Substance", "Product"):
        return "Only substances and products can be added."
    if inv is not None and tech_only(inv):
        return "A technology inventory holds technology only."
    found = data.item(item, kind) if data is not None else None
    if found is None:
        return "The game data has no such item for this game version."
    if found.retired:
        return "The game renames this item when it loads a save: it is not added."
    try:
        game = (data.table(found.table).get(found.id) or {}).get("game") or {}
    except GameDataError:
        game = {}
    if not tolerated and re.search(r"%[A-Z_]+%", found.name or ""):
        return "The game names this after what it carries; a bare one carries nothing."
    if not tolerated and found.table == "items.product" and game.get("Type") in _UNLOCKS:
        return "The game unlocks this; it is never held in an inventory."
    # From the game data: a part the game only builds, never holds,
    # and a vendor token (claiming it runs its reward; the token is never added)
    try:
        source = data.table("rules.slot_sources").get(found.id)
    except GameDataError:
        source = None
    if not tolerated and isinstance(source, dict) and source.get("held") is False:
        return "The game builds this, never holds it in an inventory."
    # from the game data (nmsdata 1.18.0): tokens the game only shows (a popup's or a
    # message's icon, a currency), and cut content with no name
    try:
        shown_only = data.table("rules.never_held").get(found.id)
    except GameDataError:
        shown_only = None
    if shown_only:                      # never offered, Show non-item items or not
        return "The game only shows this; it is never held in an inventory."
    # an egg's item names its egg record (copies.copy_egg makes both); a box named after the
    # technology it carries ("%NAME% Implant") carries none bare
    if found.table == "items.product" and re.fullmatch(r"EGG\d+", found.id):
        return "An egg's item comes with its egg: copy an egg from its card instead."
    if not tolerated and found.table == "items.product" \
            and game.get("GiveRewardOnSpecialPurchase"):
        return "The game gives this as a reward when it is bought; it is never held itself."
    rule = CONTAINERS.get(inv.field) if inv is not None else None
    if rule is not None and not rule[1](found.id, game):
        return f"The game puts only {rule[0]} in {_name(inv)}."
    if inv is not None and inv.field == "CorvetteStorageInventory" and found.table != "items.basepart":
        return f"The game puts only corvette parts in {_name(inv)}."
    return None


@_keeps_mirror
def add_item(root: dict, where: tuple, item: str, kind: str, amount: int, x: int, y: int,
             data: GameData | None, tolerated: bool = False) -> Edit:
    """A new stack of the game's ``item`` (a Substance or a Product id, without ``^``), one
    the game keeps and puts there (:func:`add_refused`). ``tolerated``: one the game never
    holds may be added too, after a question."""
    inv = inventory(root, where)
    why = add_refused(inv, item, kind, data, tolerated)
    if why:
        raise EditError(why)
    never = add_refused(inv, item, kind, data) if tolerated else None
    ask = (f"{never} Add it anyway? The game may drop it, or show it oddly, when it loads the "
           "save; Undo takes it back.") if never else ""
    _accepts(inv, kind)
    _check_free(inv, x, y)
    most = known_max(root, inv, item, kind, data)
    if most is None:
        raise EditError("The game data does not say how many of this fit in a stack here.")
    if not isinstance(amount, int) or isinstance(amount, bool) or not 1 <= amount <= most:
        raise EditError(f"The amount must be a whole number from 1 to {most:,}.")
    raw = api.dumps_named({"Type": {"InventoryType": kind}, "Id": "^" + item, "Amount": amount,
                           "MaxAmount": most, "DamageFactor": 0.0, "FullyInstalled": True,
                           "AddedAutomatically": False, "Index": {"X": x, "Y": y}})
    return Edit(f"add {amount:,} {_label(data, item, kind)} to {_name(inv, root)}",
                (api.Insert(tuple(inv.where) + ("Slots",), len(inv.slots), raw),), ask)


@_keeps_mirror
def move_to(root: dict, ref: SlotRef, where: tuple, x: int, y: int,
            data: GameData | None = None) -> Edit:
    """A stack to a free slot of another inventory of the same save. Its limit becomes the
    destination's; a stack larger than that is refused."""
    src, slot = _slot(root, ref)
    if tuple(where) == tuple(src.where):
        return move(root, ref, x, y, data)
    dst = inventory(root, where)
    if _egg(slot) and dst.context != src.context:
        raise EditError(_EGG)
    _accepts(dst, slot.kind)
    _fits(dst, slot, data)
    _check_free(dst, x, y)
    most = slot.max_amount
    if (dst.context, dst.stack_group) != (src.context, src.stack_group) and not _egg(slot):
        most = known_max(root, dst, slot.item, slot.kind, data)
        if most is None:
            raise EditError("Savecraft does not know how many of this fit in a stack there.")
        if isinstance(slot.amount, (int, float)) and slot.amount > most:
            raise EditError(f"Only {most:,} fit in a stack there; split it first.")
    return Edit(f"move {_item_words(root, src, slot, data)} from {_named(root, src)} to "
                f"{_named(root, dst)}",
                (api.Remove(_where_slot(src, slot)),
                 api.Insert(tuple(dst.where) + ("Slots",), len(dst.slots),
                            _copy_raw(root, src, slot, x, y, most))))


def copy_to(root: dict, ref: SlotRef, where: tuple, x: int, y: int,
            data: GameData | None = None) -> Edit:
    """A copy of a stack into a free slot of another inventory of the same save (the stack
    stays). Its limit becomes the destination's; a stack larger than that is refused."""
    src, slot = _slot(root, ref)
    ask = _twice_refused(slot, data)        # two in one save, as a duplicate
    if tuple(where) == tuple(src.where):
        return duplicate(root, ref, x, y, data)
    moved = move_to(root, ref, where, x, y, data)
    return Edit(moved.what.replace("move", "copy", 1), tuple(c for c in moved.changes
                                                        if not isinstance(c, api.Remove)), ask)


def copy_to_save(source: dict, ref: SlotRef, target: dict, where: tuple,
                 data: GameData | None = None) -> Edit:
    """A copy of a stack of the decoded save ``source`` into the first free slot of the
    inventory at ``where`` in the decoded save ``target`` (only the target changes)."""
    _leave, arrive = move_to_save(source, ref, target, where, data)
    return Edit(arrive.what.replace("move", "copy", 1), arrive.changes)


def stack_identity(root: dict, ref: SlotRef) -> tuple:
    """What a stack's move carries, told apart from another stack (held write order): its
    item, kind, amount and damage, and the game it is in; not where
    it sits nor its limit, which the move gives it anew. Two stacks alike in those are one as
    far as a write's safety goes."""
    inv, slot = _slot(root, ref)
    return ("stack", inv.context, slot.item, slot.kind, slot.amount, slot.damage)


def move_to_save(source: dict, ref: SlotRef, target: dict, where: tuple,
                 data: GameData | None = None) -> tuple[Edit, Edit]:
    """A stack leaves the decoded save ``source`` and lands in the first free slot of the
    inventory at ``where`` in the decoded save ``target`` (both edits, for one write). Its
    limit becomes the destination's; a stack larger than that is refused."""
    src, slot = _slot(source, ref)
    if _egg(slot):
        raise EditError(_EGG)
    dst = inventory(target, where)
    _accepts(dst, slot.kind)
    _fits(dst, slot, data)
    free = free_slots(dst)
    if not free:
        raise EditError("That inventory has no free slot.")
    most = known_max(target, dst, slot.item, slot.kind, data)
    if most is None and (dst.context, dst.stack_group) == (src.context, src.stack_group) \
            and stack_option(target, dst) == stack_option(source, src) \
            and isinstance(slot.max_amount, int) and slot.max_amount > 0:
        most = slot.max_amount          # the same kind of inventory under the same stack rules
    if most is None:
        raise EditError("Savecraft does not know how many of this fit in a stack there.")
    if isinstance(slot.amount, (int, float)) and slot.amount > most:
        raise EditError(f"Only {most:,} fit in a stack there; split it first.")
    label = _label(data, slot.item, slot.kind)
    leave = Edit(f"move {label} out of {_name(src, source)} to another save",
                 (api.Remove(_where_slot(src, slot)),))
    arrive = Edit(f"move {label} in from another save, to {_name(dst, target)}",
                  (api.Insert(tuple(dst.where) + ("Slots",), len(dst.slots),
                              _copy_raw(source, src, slot, *free[0], most)),))
    return mirrored(source, leave), mirrored(target, arrive)


def repairs(inv: api.Inventory) -> bool:
    """Whether :func:`repair_all` has something to mend in ``inv``."""
    return any(slot.item and needs_repair(slot) for slot in inv.slots) or bool(damaged_cells(inv))


def fills(inv: api.Inventory) -> bool:
    """Whether :func:`fill_all` has something to fill in ``inv``."""
    return any(slot.item and fillable(slot) for slot in inv.slots)


@_keeps_mirror
def repair_all(root: dict, where: tuple) -> Edit:
    inv = inventory(root, where)
    changes = []
    for slot in inv.slots:
        if slot.item and needs_repair(slot):
            at = _where_slot(inv, slot)
            changes += [_set(root, at, "DamageFactor", 0.0), _set(root, at, "FullyInstalled", True)]
    damaged = damaged_cells(inv)
    if damaged:                                 # the damaged slots mended too
        changes += _repair_cells(root, inv, damaged, "").changes
    if not changes:
        raise EditError("Nothing here is damaged.")
    return Edit(f"repair everything in {_name(inv, root)}", tuple(changes))


@_keeps_mirror
def fill_all(root: dict, where: tuple) -> Edit:
    """Every stack to its limit and every technology recharged."""
    inv = inventory(root, where)
    changes = [_set(root, _where_slot(inv, s), "Amount", s.max_amount) for s in inv.slots
               if s.item and fillable(s)]
    if not changes:
        raise EditError("Everything here is full.")
    return Edit(f"fill everything in {_name(inv, root)}", tuple(changes))


def free_slots(inv: api.Inventory) -> list[tuple[int, int]]:
    """The open, empty slots of ``inv``, row by row; never one marked broken (the game drops
    what such a slot holds on load)."""
    taken, marked = _occupied(inv), broken_slots(inv)
    return sorted((p for p in set(inv.valid) if p not in taken and p not in marked),
                  key=lambda p: (p[1], p[0]))


#: Sort's ways, (key, words) in the order offered: by name, by kind, by amount, by value.
SORTS = (("kind", "Substances, then products, by name"), ("name", "By name"),
         ("amount", "By amount, the largest first"),
         ("value", "By value, the most valuable stack first"))


def stack_value(slot, data: GameData | None) -> float:
    """What a stack is worth: the game's ``BaseValue`` of its item times its amount; 0 when
    the game data gives none."""
    found = data.item(slot.item, slot.kind) if data is not None and slot.item else None
    if found is None:
        return 0
    try:
        game = (data.table(found.table).get(found.id) or {}).get("game") or {}
    except GameDataError:
        game = {}
    unit = game.get("BaseValue")
    amount = slot.amount if isinstance(slot.amount, (int, float)) else 0
    return unit * amount if isinstance(unit, (int, float)) and not isinstance(unit, bool) else 0


def _sorted(inv: api.Inventory, data: GameData | None,
            by: str = "kind") -> tuple[list, list, list]:
    """(the stacks :func:`sort` moves, the open slots they may go to row by row, each stack
    with the slot it goes to, in the order ``by`` (:data:`SORTS`))."""
    fixed = {(s.x, s.y) for s in inv.slots if s.kind not in ("Substance", "Product")}
    movable = [s for s in inv.slots if s.kind in ("Substance", "Product")]
    # never a slot marked broken: the game drops what it holds on load
    marked = broken_slots(inv)
    places = [p for p in sorted(set(inv.valid), key=lambda p: (p[1], p[0]))
              if p not in fixed and p not in marked]

    def order(s: api.Slot) -> tuple:
        name = _label(data, s.item, s.kind).casefold()
        amount = s.amount if isinstance(s.amount, (int, float)) else 0
        if by == "name":
            return (name, -amount, s.number)
        if by == "amount":
            return (-amount, name, s.number)
        if by == "value":
            return (-stack_value(s, data), name, -amount, s.number)
        return (s.kind != "Substance", name, -amount, s.number)
    return movable, places, list(zip(sorted(movable, key=order), places))


def sorts(inv: api.Inventory, data: GameData | None = None, by: str = "kind") -> bool:
    """Whether :func:`sort` ``by`` has something to do in ``inv``: stacks not all in the order
    it puts them (one whose slots are not as the game lays them out is refused with why)."""
    movable, places, pairs = _sorted(inv, data, by)
    if not movable:
        return False
    return len(places) < len(movable) or any((s.x, s.y) != place for s, place in pairs)


@_keeps_mirror
def sort(root: dict, where: tuple, data: GameData | None = None, by: str = "kind") -> Edit:
    """The stacks in the order ``by`` (:data:`SORTS`; by default substances first, then
    products, each by the game's name, the larger stack first), row by row into the open
    slots; technology stays where it is installed."""
    if by not in dict(SORTS):
        raise EditError("Savecraft cannot sort that way.")
    if by == "value" and data is None:
        from .config import NO_GAME_DATA
        raise EditError("Sorting by value needs the game data. " + NO_GAME_DATA)
    inv = inventory(root, where)
    movable, places, pairs = _sorted(inv, data, by)
    if not movable:
        raise EditError("Nothing here can be sorted.")
    if len(places) < len(movable):
        raise EditError("This inventory's slots are not as the game lays them out; it is not sorted.")
    changes = [api.Replace(_where_slot(inv, s) + ("Index",), _index_raw(*place))
               for s, place in pairs if (s.x, s.y) != place]
    if not changes:
        raise EditError("It is sorted already.")
    return Edit(f"sort {_name(inv, root)}" + ("" if by == "kind" else f" by {by}"), tuple(changes))


#: Inventories whose largest size the game data gives (rules.inventory_limits), by owner.
_CHEST = re.compile(r"Chest\d+Inventory")


def limits(inv: api.Inventory, data: GameData | None, model: str | None = None) -> dict | None:
    """The largest this inventory may be (``max_width``, ``max_height``, ``max_slots``), from
    the game data; None when it does not say. A ship's follow its type (from its ``model``,
    ``Resource.Filename``) and its class, a multi-tool's and a freighter's their class alone
    (the data has no limit per multi-tool kind or freighter model; the freighter's as the
    freighter editor reads them). The exosuit's are not tied to its class (the data has one
    record for it)."""
    if data is None:
        return None
    if inv.owner == "freighter":
        from .freightereditor import class_limits
        return class_limits(data, inv.inventory_class, inv.field)
    if inv.owner == "ship":
        try:
            record = data.table("assets.ships").get(model) if isinstance(model, str) else None
        except GameDataError:
            record = None
        kind = (record or {}).get("ship_class") if isinstance(record, dict) else None
        if not kind or not inv.inventory_class:
            return None
        name = f"Ship.{kind}.{inv.inventory_class}.{inv.field}"
    elif inv.owner == "multitool":
        if inv.field != "Store" or not inv.inventory_class:
            return None
        name = f"Multitool.{inv.inventory_class}.Store"
    elif inv.owner == "exosuit":
        name = inv.field
    elif inv.owner == "storage":
        name = "Chest1Inventory" if _CHEST.fullmatch(inv.field) else inv.field
    elif inv.owner == "exocraft":
        kind = _vehicle(inv.index, data)
        if kind is None:
            return None
        name = f"Vehicle.{kind}.{inv.field}"
    else:
        return None
    try:
        record = data.table("rules.inventory_limits").get(name)
    except GameDataError:
        return None
    if not isinstance(record, dict) or record.get("confidence") not in ("confirmed", "likely"):
        return None
    sizes = {k: record.get(k) for k in ("max_width", "max_height", "max_slots")}
    if not all(isinstance(v, int) and v > 0 for v in sizes.values()):
        return None
    return sizes


#: A ship's and a multi-tool's size type (the game's fixed table); the
#: exosuit's, the freighter's and an exocraft's come with their limits (rules.inventory_limits).
_FIXED_SIZE = {("ship", "Inventory_TechOnly"): "FgtMedium", ("multitool", "Store"): "WeaponMedium"}
TECH_BONUS = "TechBonus"


def _limit_name(inv: api.Inventory, data: GameData) -> str | None:
    if not inv.field.endswith("_TechOnly"):
        return None                     # supercharged slots are a technology inventory's
    if inv.owner in ("exosuit", "freighter"):
        return inv.field
    if inv.owner == "exocraft":
        kind = _vehicle(inv.index, data)
        return f"Vehicle.{kind}.{inv.field}" if kind else None
    return None


def supercharge_room(inv: api.Inventory, data: GameData | None
                     ) -> tuple[int, int | None, int | None] | None:
    """How many slots of ``inv`` may be supercharged, and the corner they must be within
    (most, x, y), from the game data (GenerationDataPerSizeType of its size type); the
    exosuit's and an exocraft's: its template's count, with no corner (None). None when it
    may have none or that is not known."""
    if data is None:
        return None
    size = _FIXED_SIZE.get((inv.owner, inv.field))
    if size is None:
        name = _limit_name(inv, data)
        try:
            record = data.table("rules.inventory_limits").get(name) if name else None
        except GameDataError:
            record = None
        size = record.get("size_type") if isinstance(record, dict) else None
    if not isinstance(size, str):
        return None
    try:
        game = (data.table("rules.inventory").get("GenerationData") or {}).get("game") or {}
    except GameDataError:
        return None
    per = (game.get("GenerationDataPerSizeType") or {}).get(size) or {}
    most, corner = per.get("MaxNumSpecialTechSlots"), per.get("SpecialTechSlotMaxIndex") or {}
    x, y = corner.get("X"), corner.get("Y")
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (most, x, y)) \
            or most <= 0 or x < 0 or y < 0:
        return None
    if inv.owner in ("exosuit", "exocraft"):
        # the game never draws these: its new-game template writes them once (rules.
        # supercharged_layout "fixed"), so the count is the template's and no corner is the game's
        record = _layout_record(inv.owner, _vehicle(inv.index, data)
                                if inv.owner == "exocraft" else None, data)
        cells = _cells(record.get("positions")) if record and record.get("method") == "fixed" \
            else None
        if cells:
            return len(cells), None, None
    # a ship or a multi-tool: no more than its class gives, as the game's upgrade does (S27:
    # class + 1); a freighter as its class gives (C 1, B 2, A 3, S 4). The exosuit's and an
    # exocraft's are not tied to their class: the game's own new exosuit is class C with 3.
    classes = ("C", "B", "A", "S")
    if inv.owner in ("ship", "multitool") and inv.inventory_class in classes:
        most = min(most, classes.index(inv.inventory_class) + 1)
    elif inv.owner == "freighter" and inv.inventory_class in classes:
        from .freightereditor import supercharge_count
        most = min(most, supercharge_count(inv.inventory_class))
    return most, x, y


def _supercharged(inv: api.Inventory) -> set[tuple[int, int]]:
    return {(s.x, s.y) for s in inv.special if s.kind == TECH_BONUS}


def _chargeable(inv: api.Inventory, data: GameData | None) -> bool:
    """A technology inventory (a ship's, the exosuit's, the freighter's, a multi-tool's) or an
    exocraft's: the inventories whose slots the game supercharges."""
    return tech_only(inv) or inv.owner == "exocraft" or (
        inv.field.endswith("_TechOnly") and supercharge_room(inv, data) is not None)


def can_supercharge(inv: api.Inventory, data: GameData | None, x: int, y: int) -> bool:
    """Whether the open slot (x, y) of ``inv`` may be supercharged: any open slot of a
    technology inventory not supercharged yet (users may supercharge everything if they
    want); past the game's own count or corner :func:`supercharge` asks."""
    return (x, y) in chargeable_cells(inv, data)


def chargeable_cells(inv: api.Inventory, data: GameData | None) -> set:
    """Every slot of ``inv`` :func:`can_supercharge` says yes to, worked out once for a whole
    pick of slots (GGF 2026-12-24: checks before the loop, never in it)."""
    if not _chargeable(inv, data):
        return set()
    return set(inv.valid) - set(_supercharged(inv))


@_keeps_mirror
def supercharge(root: dict, where: tuple, x: int, y: int, data: GameData | None) -> Edit:
    """Supercharge the slot (x, y) of the inventory at ``where``, within the game's count and
    corner for that inventory (the game adds supercharged slots and never takes one away).
    The slot's technology, if any, stays."""
    return _supercharge_slots(root, where, [(x, y)], data)


@_keeps_mirror
def supercharge_slots(root: dict, where: tuple, cells: list, data: GameData | None) -> Edit:
    """Supercharge the slots ``cells``, in one change (several picked); past the
    game's count or corner it asks, as for one (:func:`supercharge`)."""
    return _supercharge_slots(root, where, cells, data)


def _supercharge_slots(root: dict, where: tuple, cells: list, data: GameData | None) -> Edit:
    inv = inventory(root, where)
    cells = list(dict.fromkeys(cells))
    n = len(cells)
    one = n == 1
    if not _chargeable(inv, data):
        raise EditError("Only a technology inventory's slots are supercharged.")
    if not cells:
        raise EditError("None of the slots picked can be supercharged.")
    if any(c in _supercharged(inv) for c in cells):
        raise EditError("That slot is supercharged already." if one
                        else "A slot picked is supercharged already.")
    if any(c not in set(inv.valid) for c in cells):
        raise EditError("That slot is not open." if one else "A slot picked is not open.")
    room = supercharge_room(inv, data)
    it = "this one" if one else "these"
    have = len(_supercharged(inv))
    ask = ""
    if room is None:
        ask = ("The game data does not say how many supercharged slots the game gives this "
               f"inventory. Supercharge {it} anyway?")
    else:
        most, mx, my = room
        slots = f"{most} supercharged slot{'s' if most != 1 else ''}"
        if mx is not None and any(x > mx or y > my for x, y in cells):
            ask = (f"The game itself supercharges slots only in the first {mx + 1} columns of "
                   f"the first {my + 1} rows. Supercharge {it} anyway?")
        elif one and have >= most:
            ask = (f"The game itself gives this inventory {slots}; it has them. Supercharge "
                   "another anyway?")
        elif not one and have + n > most:
            ask = (f"The game itself gives this inventory {slots}; it has {have}. "
                   f"Supercharge {n} more anyway?")
    return Edit(f"supercharge {_slots_words(n, inv)}",
                (_special_added(root, inv, cells, TECH_BONUS),), ask)


def charged_cells(inv: api.Inventory, data: GameData | None) -> set:
    """The supercharged slots of ``inv`` that Unsupercharge can take back (a technology
    inventory's only), worked out once for a whole pick of slots."""
    if not _chargeable(inv, data):
        return set()
    return set(_supercharged(inv))


@_keeps_mirror
def unsupercharge_slots(root: dict, where: tuple, cells: list, data: GameData | None) -> Edit:
    """Take the supercharge off the slots ``cells`` (GGF 2026-12-29: un-supercharge a single
    slot), in one change. The slot's technology, if any, stays; it loses the slot's bonus."""
    inv = inventory(root, where)
    cells = list(dict.fromkeys(tuple(c) for c in cells))
    one = len(cells) == 1
    if not _chargeable(inv, data):
        raise EditError("Only a technology inventory's slots are supercharged.")
    if not cells:
        raise EditError("None of the slots picked is supercharged.")
    have = _supercharged(inv)
    if any(c not in have for c in cells):
        raise EditError("That slot is not supercharged." if one
                        else "A slot picked is not supercharged.")
    drop = {(x, y, TECH_BONUS) for x, y in cells}
    return Edit(f"unsupercharge {_slots_words(len(cells), inv)}",
                (_specials(root, inv, drop),))


#: Why Supercharge all slots and Revert supercharged are greyed.
NOT_CHARGEABLE = "only a technology inventory's slots are supercharged"
ALL_SUPERCHARGED = "every open slot is supercharged"
NOT_FOR_EXOCRAFT = "an exocraft's slots are supercharged one at a time"
DEFAULT_UNKNOWN = "the game's default layout is not known yet"
NO_SEED = "its seed is not set, and the game's layout follows it"
AS_DEFAULT = "its supercharged slots are the game's own already"


def _uncharged(inv: api.Inventory) -> list[tuple[int, int]]:
    """The open slots of ``inv`` not supercharged, each once, in the save's order."""
    have = _supercharged(inv)
    return [c for c in dict.fromkeys(inv.valid) if c not in have]


def _refused(why: str) -> EditError:
    return EditError(f"{why[:1].upper()}{why[1:]}.")


def supercharge_all_offered(inv: api.Inventory) -> bool:
    """Whether Supercharge all slots is offered for ``inv`` at all: never for an exocraft,
    whose slots are supercharged one at a time."""
    return inv.owner != "exocraft"


def supercharge_all_refused(inv: api.Inventory, data: GameData | None) -> str:
    """Why Supercharge all slots is greyed for ``inv`` ("" when it is not)."""
    if not supercharge_all_offered(inv):
        return NOT_FOR_EXOCRAFT
    if not _chargeable(inv, data):
        return NOT_CHARGEABLE
    return "" if _uncharged(inv) else ALL_SUPERCHARGED


@_keeps_mirror
def supercharge_all(root: dict, where: tuple, data: GameData | None) -> Edit:
    """Supercharge every open slot of the technology inventory at ``where`` in one change.
    The game's own count is only asked about, once."""
    inv = inventory(root, where)
    why = supercharge_all_refused(inv, data)
    if why:
        raise _refused(why)
    cells = _uncharged(inv)
    total = len(_supercharged(inv)) + len(cells)
    room = supercharge_room(inv, data)
    ask = ""
    if room is None:
        ask = ("The game data does not say how many supercharged slots the game gives this "
               "inventory. Supercharge all anyway?")
    else:
        most, mx, my = room
        if total > most:
            ask = (f"The game itself gives this inventory {most} supercharged "
                   f"slot{'s' if most != 1 else ''}; this makes it {total}. Supercharge all "
                   "anyway?")
        elif mx is not None and any(x > mx or y > my for x, y in cells):
            ask = (f"The game itself supercharges slots only in the first {mx + 1} columns of "
                   f"the first {my + 1} rows. Supercharge all anyway?")
    return Edit(f"supercharge all slots of {_name(inv)}",
                (_special_added(root, inv, cells, TECH_BONUS),), ask)


#: The record of ``rules.supercharged_layout`` (nmsdata 1.35.0) for an owner's technology
#: inventory; an exocraft's is found by its ``vehicle_index``.
_LAYOUT_KEYS = {"ship": "Ship|Inventory_TechOnly", "multitool": "Multitool|Store",
                "freighter": "Freighter|FreighterInventory_TechOnly",
                "exosuit": "Exosuit|Inventory_TechOnly"}


def _layout_record(owner: str, model: str | None, data: GameData | None) -> dict | None:
    """The ``rules.supercharged_layout`` record of ``owner``'s technology inventory (an
    exocraft's by its vehicle type ``model``); None when the data has none it trusts."""
    if data is None:
        return None
    try:
        table = data.table("rules.supercharged_layout")
        if owner == "exocraft":
            index = (data.table("assets.vehicles").get(model or "") or {}).get("index")
            from . import exocraft
            record = next((r for k, r in table.items() if k.startswith("Exocraft.")
                           and isinstance(r, dict) and isinstance(index, int)
                           and not exocraft.never_owned("exocraft", index, data)
                           and r.get("unreleased") is not True and r.get("ownable") is not False
                           and r.get("vehicle_index") == index), None)
        else:
            record = table.get(_LAYOUT_KEYS.get(owner, ""))
    except (GameDataError, AttributeError):
        return None
    if not isinstance(record, dict) or record.get("confidence") not in ("confirmed", "likely"):
        return None
    return record


def _cells(value: object) -> list[tuple[int, int]] | None:
    """``[[x, y], ...]`` as cells; None when it is of another shape."""
    if not isinstance(value, list):
        return None
    out = []
    for cell in value:
        if not (isinstance(cell, list) and len(cell) == 2 and all(
                isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in cell)):
            return None
        out.append((cell[0], cell[1]))
    return out


def _seeded_count(record: dict, cls: str | None) -> int | None:
    """How many slots the game's generator gives ``cls``: the record's ``counts``, each at
    most its ``max_special``."""
    counts, most = record.get("counts"), record.get("max_special")
    n = counts.get(cls) if isinstance(counts, dict) else None
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (n, most)) or n < 0:
        return None
    return min(n, most)


def _generated(seed: int, count: int, corner: tuple[int, int]) -> list[tuple[int, int]]:
    """The positions the game's generator gives ``count`` supercharged slots from ``seed``,
    as ``rules.supercharged_layout`` says (its globals): one draw per x then per y, each
    ``(n * s0) >> 32`` of the item generator (:class:`upgrades.Rng`), x within column
    ``corner[0]``, y within row ``corner[1]``; a position drawn already is drawn again."""
    from .upgrades import Rng
    rng = Rng(seed)

    def pick(n: int) -> int:
        rng.next()
        return (n * rng.s0) >> 32
    out: list[tuple[int, int]] = []
    while len(out) < count:
        cell = (pick(corner[0] + 1), pick(corner[1] + 1))
        if cell not in out:
            out.append(cell)
    return out


def _generator_known(record: dict) -> tuple[int, int] | None:
    """The corner a seeded record's generator draws within, once the record's own ``example``
    proves this app draws as the game does; None otherwise (the layout is then not known)."""
    corner, example = _cells([record.get("max_index")]), record.get("example")
    if record.get("method") != "seeded" or not corner or not isinstance(example, dict):
        return None
    want = _cells(example.get("positions"))
    try:
        seed = int(str(example.get("seed")), 16)
    except ValueError:
        return None
    count = _seeded_count(record, example.get("class"))
    if want is None or count is None or count != len(want) \
            or count > (corner[0][0] + 1) * (corner[0][1] + 1):
        return None
    return corner[0] if _generated(seed, count, corner[0]) == want else None


def revert_known(owner: str, model: str | None, data: GameData | None) -> bool:
    """Whether the game data gives the default supercharged layout of ``owner``'s technology
    inventory: the fixed positions of its template, or the game's generator from its seed
    and class (``rules.supercharged_layout``)."""
    record = _layout_record(owner, model, data)
    if record is None:
        return False
    if record.get("method") == "fixed":
        return _cells(record.get("positions")) is not None
    return _generator_known(record) is not None


def default_supercharged(owner: str, model: str | None, cls: str | None,
                         data: GameData | None,
                         seed: int | None = None) -> frozenset[tuple[int, int]] | None:
    """The supercharged slots (x, y) the game itself gives the technology inventory of
    ``owner`` ("ship", "multitool", "exosuit", "freighter" or "exocraft"), from
    ``rules.supercharged_layout``: the exosuit's and an exocraft's are its template's fixed
    positions; a ship's, a multi-tool's and the freighter's are what the game's generator
    gives ``seed`` (:func:`layout_seed`) and the class ``cls``, which the game itself adds when
    none is there. ``model`` is the exocraft's vehicle type (its ``assets.vehicles`` key).
    None when it is not known: no such record, another method, or no seed."""
    record = _layout_record(owner, model, data)
    if record is None:
        return None
    if record.get("method") == "fixed":
        cells = _cells(record.get("positions"))
        return frozenset(cells) if cells is not None else None
    corner = _generator_known(record)
    count = _seeded_count(record, cls)
    if corner is None or count is None or seed is None \
            or count > (corner[0] + 1) * (corner[1] + 1):
        return None
    return frozenset(_generated(seed, count, corner))


def layout_seed(root: dict, inv: api.Inventory) -> int | None:
    """The seed the game's generator lays out the supercharged slots of ``inv`` from
    (``rules.supercharged_layout``): a ship's ``Resource.Seed``, a multi-tool's own ``Seed``,
    the freighter's ``CurrentFreighter.Seed``; None for any other or when it is not set."""
    from . import upgrades
    node = _node(root, tuple(inv.where[:-1]))
    if inv.owner == "ship":
        return upgrades.seed_of(node)
    if inv.owner == "multitool":
        return upgrades._own_seed(node)
    if inv.owner == "freighter":
        return upgrades._own_seed(api.get(node, "CurrentFreighter"))
    return None


def _vehicle(index: int | None, data: GameData | None) -> str | None:
    """The vehicle type (its ``assets.vehicles`` key) of the exocraft at ``index``; None for the
    cut Hovercraft (exocraft.never_owned), whose records Savecraft never uses."""
    from . import exocraft
    if data is None or exocraft.never_owned("exocraft", index, data):
        return None
    try:
        vehicles = data.table("assets.vehicles")
    except GameDataError:
        return None
    return next((k for k, r in vehicles.items() if isinstance(r, dict)
                 and r.get("index") == index), None)


def asset_revert_known(asset: api.Asset, data: GameData | None) -> bool:
    """:func:`revert_known` of the technology inventory of ``asset`` (a ship, corvette,
    multi-tool, freighter or exocraft), from what the asset list holds."""
    owner = {"corvette": "ship"}.get(asset.kind, asset.kind)
    return revert_known(owner, _vehicle(asset.index, data) if owner == "exocraft" else None,
                        data)


def _default_of(inv: api.Inventory, data: GameData | None, seed: int | None):
    model = _vehicle(inv.index, data) if inv.owner == "exocraft" else None
    return default_supercharged(inv.owner, model, inv.inventory_class, data, seed)


def revert_supercharged_refused(inv: api.Inventory, data: GameData | None,
                                seed: int | None = None) -> str:
    """Why Revert supercharged is greyed for ``inv`` ("" when it is not); ``seed``: the one
    its layout is drawn from (:func:`layout_seed`)."""
    if not _chargeable(inv, data):
        return NOT_CHARGEABLE
    layout = _default_of(inv, data, seed)
    if layout is None:
        return NO_SEED if inv.owner in ("ship", "multitool", "freighter") and seed is None \
            and revert_known(inv.owner, None, data) else DEFAULT_UNKNOWN
    return AS_DEFAULT if _supercharged(inv) == set(layout) else ""


@_keeps_mirror
def revert_supercharged(root: dict, where: tuple, data: GameData | None) -> Edit:
    """The supercharged slots of the technology inventory at ``where`` put back to the game's
    own layout for it (:func:`default_supercharged`), in one change."""
    inv = inventory(root, where)
    seed = layout_seed(root, inv)
    why = revert_supercharged_refused(inv, data, seed)
    if why:
        raise _refused(why)
    layout, have = set(_default_of(inv, data, seed)), _supercharged(inv)
    drop = {(x, y, TECH_BONUS) for x, y in have - layout}
    add = [(x, y, TECH_BONUS) for x, y in sorted(layout - have, key=lambda c: (c[1], c[0]))]
    # a seeded layout may not be the one it first had (a ship claimed from its pilot got its
    # first from a seed the save does not keep): it is laid out as the game would, not "back"
    what = (f"put back the game's supercharged slots of {_name(inv)}" if seed is None
            else f"lay out the supercharged slots of {_name(inv)} as the game does from its "
                 "seed and class")
    return Edit(what, (_specials(root, inv, drop, add),))


def asset_tech_inventory(root: dict, asset: api.Asset,
                         data: GameData | None) -> api.Inventory | None:
    """The technology inventory of the ship, multi-tool, freighter or exocraft ``asset``: the
    one whose slots the game supercharges; None when it has none."""
    owner = {"corvette": "ship"}.get(asset.kind, asset.kind)
    found = [i for i in api.inventories_of(root) if i.context == asset.context
             and i.owner == owner and i.index == asset.index and _chargeable(i, data)]
    return next((i for i in found if tech_only(i)), found[0] if found else None)


#: The kinds of technology (``Category`` in items.technology) each technology inventory takes,
#: as the real saves hold them (2026-11-10). A ship takes the kinds its technology inventory
#: holds already (a living ship's differ from a starship's; they are not told apart here).
_TECH_KINDS = {("exosuit", "Inventory_TechOnly"): {"Suit"}, ("multitool", "Store"): {"Weapon"},
               ("freighter", "FreighterInventory_TechOnly"): {"Freighter"}}


#: The kinds of technology each exocraft keeps, by ``VehicleOwnership`` index: the game drops
#: any other on load (confirmed). ``AllVehicles`` is every one's.
_EXOCRAFT_KINDS = {0: {"Exocraft"}, 1: {"Exocraft"}, 2: {"Exocraft", "Colossus"},
                   3: {"Exocraft"}, 4: {"Exocraft"}, 5: {"Submarine"}, 6: {"Mech"}}


def exocraft_accepts(index: int | None) -> set[str]:
    """The technology kinds (``Category``) the exocraft at ``index`` keeps; none when the
    index is not one of the seven."""
    kinds = _EXOCRAFT_KINDS.get(index)
    return {"AllVehicles", *kinds} if kinds else set()


#: Placeholders the game puts where a technology it no longer has was.
_PLACEHOLDERS = frozenset({"OBSOLETE"})
#: A name the game's language does not translate: its text key ("UI_SPIDERBRAIN_NAME_L").
_TEXT_KEY = re.compile(r"[A-Z0-9]+(?:_[A-Z0-9]+)+")


#: Ids the game counts as one technology when it checks what an owner has installed.
_SAME_TECH = {"LAUNCHER_SPEC": "LAUNCHER", "SHIPJUMP_SPEC": "SHIPJUMP1",
              "HYPERDRIVE_SPEC": "HYPERDRIVE"}
#: An owner's inventories the game checks together for a technology installed already: its
#: general and its technology inventory.
_PAIRS = ({"Inventory", "Inventory_TechOnly"},
          {"FreighterInventory", "FreighterInventory_TechOnly"})
#: How many upgrade modules of one group the game lets an owner keep installed
#: (``MaxNumSameGroupTech``).
MAX_SAME_GROUP = 3


def owner_pair(inv: api.Inventory, inventories) -> tuple[api.Inventory, ...]:
    """The other inventory of ``inv``'s owner that the game checks with it, from ``inventories``
    (every inventory of the save): its general one for a technology inventory, and back."""
    pair = next((p for p in _PAIRS if inv.field in p), None)
    if pair is None:
        return ()
    return tuple(o for o in inventories if o is not inv and o.field in pair
                 and o.field != inv.field and (o.context, o.owner, o.index)
                 == (inv.context, inv.owner, inv.index))


def _tech_ids(invs, data: GameData | None) -> set[str]:
    """The technologies installed in ``invs``, by the game's id (a hashed id resolved)."""
    out = set()
    for inv in invs:
        for s in inv.slots:
            if s.kind != "Technology" or not s.item:
                continue
            tid = s.item.split("#", 1)[0]
            if ord(tid[0]) >= 0x80 and data is not None:
                found = data.item(s.item, "Technology")
                tid = found.id if found is not None else tid
            out.add(tid)
    return out


def _installed(invs, data: GameData | None) -> set[str]:
    """The technologies installed in ``invs``, by the game's id (a hashed id resolved), the
    variants the game counts as one under one id."""
    return {_SAME_TECH.get(tid, tid) for tid in _tech_ids(invs, data)}


#: An install of the key is refused while the value is installed, not the other way round
#: (the data's _rules.variants says the same).
_VARIANTS = {"HYPERDRIVE": "HYPERDRIVE_SPEC", "LAUNCHER": "LAUNCHER_SPEC",
             "SHIPJUMP1": "SHIPJUMP_SPEC"}


def over_group_limit(invs, data: GameData | None) -> list[tuple[str, int]]:
    """(group name, count) of each group of upgrade modules installed more than the game
    keeps (:data:`MAX_SAME_GROUP`) in ``invs`` (one owner's inventories)."""
    if data is None:
        return []
    counts: dict[str, int] = {}
    for inv in invs:
        for s in inv.slots:
            if s.kind != "Technology" or not s.item:
                continue
            found = data.item(s.item, "Technology")
            if found is None or found.table != "items.proctech":
                continue
            try:
                game = (data.table("items.proctech").get(found.id) or {}).get("game") or {}
            except GameDataError:
                continue
            group = game.get("Group")
            if isinstance(group, str) and group:
                counts[group] = counts.get(group, 0) + 1
    return sorted(((plain(data.text(g)), n) for g, n in counts.items() if n > MAX_SAME_GROUP),
                  key=lambda t: t[0].casefold())


def installable(inv: api.Inventory, data: GameData | None,
                pair=(), ship_class_: str | None = None) -> list[tuple[str, str]]:
    """The technologies that may be installed in ``inv``: (id, name), by name. Of the kinds
    it takes (a ship's by its class, ``ship_class_``, as the game's install check has them;
    without it, the kinds it holds), never a template, a damaged slot's placeholder (``BrokenSlotTech``: "Hull
    Fracture", "Blown Transistor"), one with no recipe (no ``Requirements``), the game's
    placeholder for a technology it no longer has, one with no charge or no name in the
    game's language, or one its owner has installed already, here or
    in ``pair`` (:func:`owner_pair`), a variant the game counts as the same too, unless it is
    procedural (from the game data)."""
    if data is None:
        return []
    try:
        tech = data.table("items.technology")
    except GameDataError:
        return []
    present = {s.item.split("#", 1)[0] for s in inv.slots if s.kind == "Technology" and s.item}
    installed = _installed((inv, *pair), data)
    kinds = set(_TECH_KINDS.get((inv.owner, inv.field), ()))
    if inv.owner == "exocraft" and inv.field == "Inventory_TechOnly":
        kinds |= exocraft_accepts(inv.index)
    elif inv.owner == "ship" and inv.field == "Inventory_TechOnly":
        classes = _tech_rules(data).get("ship_class_categories") or {}
        takes = classes.get(ship_class_) or classes.get("*") if ship_class_ else None
        if takes:
            kinds |= set(takes)
        else:
            # the ones it holds already (a Fabricator ship holds only its cores: its
            # upgrades were never offered)
            kinds |= {((tech.get(i) or {}).get("game") or {}).get("Category") for i in present}
    kinds -= {None, "Maintenance"}
    out = []
    for tid, record in tech.items():
        game = (record.get("game") if isinstance(record, dict) else None) or {}
        charge = game.get("ChargeAmount")
        once = game.get("Procedural") is not True
        if game.get("Category") not in kinds or game.get("IsTemplate") \
                or (once and _SAME_TECH.get(tid, tid) in installed) \
                or not isinstance(charge, (int, float)) or isinstance(charge, bool) or charge <= 0:
            continue
        if game.get("BrokenSlotTech") or not game.get("Requirements") or tid in _PLACEHOLDERS:
            continue
        found = data.item(tid, "Technology")
        if found is None or not found.name.strip() or found.name == tid or \
                _TEXT_KEY.fullmatch(found.name):
            continue                    # an internal one, with no name to show
        out.append((tid, found.name))
    return sorted(out, key=lambda t: (t[1].casefold(), t[0]))


@_keeps_mirror
def install(root: dict, where: tuple, tech_id: str, x: int, y: int,
            data: GameData | None) -> Edit:
    """Install the technology ``tech_id`` in the free slot (x, y) of the technology inventory
    at ``where``, at its full charge (MaxAmount = ChargeAmount on every real technology slot)."""
    inv = inventory(root, where)
    offered = dict(installable(inv, data, owner_pair(inv, api.inventories_of(root)),
                               ship_class(data, model_of(root, inv))))
    if tech_id not in offered:
        raise EditError("That technology cannot be installed here (another kind of inventory, "
                        "one installed already, or one the game does not let you build).")
    _check_free(inv, x, y)
    charge = int(data.table("items.technology")[tech_id]["game"]["ChargeAmount"])
    raw = api.dumps_named({"Type": {"InventoryType": "Technology"}, "Id": "^" + tech_id,
                           "Amount": charge, "MaxAmount": charge, "DamageFactor": 0.0,
                           "FullyInstalled": True, "AddedAutomatically": False,
                           "Index": {"X": x, "Y": y}})
    return Edit(f"install {offered[tech_id]} in {_name(inv, root)}",
                (api.Insert(tuple(inv.where) + ("Slots",), len(inv.slots), raw),))


# --- technology copied, packed and installed (from the game data, nmsdata rules.tech_packages) --

#: Savecraft's inventories by the game's name for their kind (GcInventoryChoice).
_KINDS = {("exosuit", "Inventory"): "Personal", ("exosuit", "Inventory_TechOnly"): "Personal_TechOnly",
          ("exosuit", "Inventory_Cargo"): "Personal_Cargo",
          ("ship", "Inventory"): "Ship", ("ship", "Inventory_TechOnly"): "Ship_TechOnly",
          ("ship", "Inventory_Cargo"): "Ship_Cargo",
          ("exocraft", "Inventory"): "Vehicle", ("exocraft", "Inventory_TechOnly"): "Vehicle_TechOnly",
          ("freighter", "FreighterInventory"): "Freighter",
          ("freighter", "FreighterInventory_TechOnly"): "Freighter_TechOnly",
          ("freighter", "FreighterInventory_Cargo"): "Freighter_Cargo",
          ("multitool", "Store"): "Weapon"}
#: The kinds technology is installed in; anywhere else a technology goes packed.
INSTALL_KINDS = frozenset({"Personal_TechOnly", "Ship_TechOnly", "Freighter_TechOnly",
                           "Vehicle_TechOnly", "Weapon"})
_NO_RULES = ("Savecraft's game data does not say how the game packs and installs technology "
             "(it needs a newer game data set).")


@dataclass(frozen=True)
class Tech:
    """The technology a slot holds: installed, or packed in an archived package."""

    id: str                             # the game's technology id
    seed: int | None                    # an upgrade module's seed
    packaged: bool                      # an archived package (a product slot)

    @property
    def installed_id(self) -> str:
        """Its id as a technology slot holds it: "HYPERDRIVE", "UP_LASER4#27988"."""
        return self.id if self.seed is None else f"{self.id}#{self.seed:05d}"


def inventory_kind(inv) -> str | None:
    """``inv``'s kind as the game names it ("Ship_TechOnly"); None for a chest and the like."""
    return _KINDS.get((inv.owner, inv.field))


def installs_into(inv) -> bool:
    """Whether technology pasted into ``inv`` is installed there (else it goes packed)."""
    return inventory_kind(inv) in INSTALL_KINDS


def _tech_rule(data: GameData | None, tid: str) -> dict | None:
    if data is None:
        return None
    try:
        rec = data.table("rules.tech_packages").get(tid)
    except GameDataError:
        return None
    return rec if isinstance(rec, dict) else None


def _tech_rules(data: GameData | None) -> dict:
    return _tech_rule(data, "_rules") or {}


def tech_of(item: object, kind: object, data: GameData | None) -> Tech | None:
    """The technology a slot holds: an installed one (``kind`` Technology), or the one an
    archived package (a product slot whose hashed id names a technology) holds; None for
    anything else, and for a damaged slot's placeholder."""
    if not isinstance(item, str) or not item:
        return None
    if kind == "Technology":
        if _PLACEHOLDER.fullmatch(item.split("#", 1)[0]):
            return None
        base, _sep, seed = item.partition("#")
        if ord(base[0]) >= 0x80 and data is not None:
            found = data.item(item, "Technology")
            base = found.id if found is not None else base
        return Tech(base, int(seed) if seed.isascii() and seed.isdigit() else None, False)
    if kind == "Product" and ord(item[0]) >= 0x80 and data is not None:
        found = data.item(item, "Product")
        if found is not None and found.table in ("items.technology", "items.proctech"):
            seed = found.seed if found.table == "items.proctech" else None
            return Tech(found.id, seed, True)
    return None


def ship_class(data: GameData | None, model: object) -> str | None:
    """A ship's class by its model ("Fighter", "Alien", "Robot"), from the game data."""
    if data is None or not isinstance(model, str):
        return None
    try:
        record = data.table("assets.ships").get(model)
    except GameDataError:
        return None
    found = record.get("ship_class") if isinstance(record, dict) else None
    return found if isinstance(found, str) else None


def _base_stat(data: GameData, tid: str) -> object:
    rec = _tech_rule(data, tid) or {}
    game = (data.table("items.technology").get(str(rec.get("tech") or tid)) or {}).get("game") or {}
    return game.get("BaseStat")


def install_refused(dst, tech: Tech, data: GameData | None, pair=(), ship_class_: str | None = None,
                    adding=()) -> str:
    """Why ``tech`` is not installed in ``dst`` ("" when it may be), as the game checks an
    install: the inventory must be the kind its category installs into, a
    ship's class and an exocraft's type must take it, and an owner (``dst`` with ``pair``, its
    other inventory) has a technology once (an upgrade module: not the very same one twice;
    duplicates are refused too), nor two of one exclusive stat. ``adding``: the technologies
    the same paste installs before it."""
    rec = _tech_rule(data, tech.id)
    if rec is None:
        return _NO_RULES
    kind = inventory_kind(dst)
    if rec.get("install_kind") != kind:
        return "This inventory does not take that technology."
    category = rec.get("category")
    if kind == "Ship_TechOnly":
        classes = _tech_rules(data).get("ship_class_categories") or {}
        takes = classes.get(ship_class_) or classes.get("*") or []
        if category not in takes:
            return "This ship does not take that technology."
    if kind == "Vehicle_TechOnly" and category not in exocraft_accepts(dst.index):
        return "This exocraft does not take that technology."
    invs = (dst, *pair)
    if rec.get("once_per_owner", True):
        have = _tech_ids(invs, data) | {t.id for t in adding}
        variants = _tech_rules(data).get("variants") or _VARIANTS
        if tech.id in have or variants.get(tech.id) in have:      # one way only
            return "It is installed there already."
    else:
        have = {s.item for inv in invs for s in inv.slots if s.kind == "Technology" and s.item}
        if tech.installed_id in have | {t.installed_id for t in adding}:
            return "That very module is installed there already."
    if rec.get("exclusive_stat") and data is not None:
        stat = _base_stat(data, tech.id)
        held = [tech_of(s.item, s.kind, data) for inv in invs for s in inv.slots
                if s.kind == "Technology"]
        for other in [t for t in held if t is not None] + list(adding):   # the paste's
            if other.id != tech.id and stat is not None and _base_stat(data, other.id) == stat:
                return (f"Uninstall {_label(data, other.installed_id, 'Technology')} first: the "
                        "game installs one technology of its kind at a time.")
    return ""


def pack_refused(tech: Tech, node: object, data: GameData | None) -> str:
    """Why the game would not pack the technology ``tech`` of the slot ``node`` ("" when it
    would): core technology, or one the game added itself."""
    rec = _tech_rule(data, tech.id)
    if rec is None:
        return _NO_RULES
    if not rec.get("packable"):
        return "The game does not pack this technology: it stays installed."
    if isinstance(node, dict) and api.get(node, "AddedAutomatically") is True:
        return "The game added this technology itself; it does not pack it."
    return ""


def _new_slot(fields: dict) -> dict:
    """A new slot, with the save's own keys."""
    return json.loads(api.dumps_named(fields).decode("utf-8", "surrogateescape"))


def package_node(tech: Tech, data: GameData | None, x: int, y: int) -> dict:
    """The archived package the game makes of ``tech``: a product slot, the
    technology's hashed id and its seed as 5 digits ("#00000" for a technology), 1 of 1; its
    charge and damage are not kept."""
    hashed = bytes.fromhex(str((_tech_rule(data, tech.id) or {}).get("hashed")))
    seed = tech.seed if tech.seed is not None else 0
    return _new_slot({"Type": {"InventoryType": "Product"},
                   "Id": "^" + hashed.decode("utf-8", "surrogateescape") + f"#{seed:05d}",
                   "Amount": 1, "MaxAmount": 1, "DamageFactor": 0.0, "FullyInstalled": True,
                   "AddedAutomatically": False, "Index": {"X": x, "Y": y}})


def install_node(tech: Tech, data: GameData | None, x: int, y: int) -> dict:
    """The technology slot the game installs from a package: its id (an upgrade module's
    seed as 5 digits); a rechargeable one at charge 0, to be recharged, any other at -1;
    MaxAmount its ChargeAmount."""
    rec = _tech_rule(data, tech.id) or {}
    return _new_slot({"Type": {"InventoryType": "Technology"}, "Id": "^" + tech.installed_id,
                   "Amount": rec.get("install_amount", -1), "MaxAmount": rec.get("max_amount"),
                   "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
                   "Index": {"X": x, "Y": y}})


def tech_max(tech: Tech, data: GameData | None) -> object:
    """A technology slot's MaxAmount: its ChargeAmount."""
    return (_tech_rule(data, tech.id) or {}).get("max_amount")


def group_warning(invs, adding, data: GameData | None) -> str:
    """The question when the upgrade modules ``adding`` leave one group with more modules on
    one owner (``invs``) than the game keeps working (only a warning: the game accepts this,
    and marks all of them as 'overloaded', losing all benefits); "" for none."""
    if not adding:
        return ""
    extra = SimpleNamespace(slots=[SimpleNamespace(kind="Technology", item=t.installed_id)
                                   for t in adding])
    over = over_group_limit((*invs, extra), data)
    if not over:
        return ""
    said = "; ".join(f"{n} {group} modules" for group, n in over)
    return (f"{said} on one owner: the game keeps {MAX_SAME_GROUP} of a group working, and past "
            "that the whole group stops working. Paste anyway?")


def model_of(root: dict, inv: api.Inventory) -> str | None:
    """The model of the ship or multi-tool that holds ``inv`` (its ``Resource.Filename``)."""
    if inv.owner not in ("ship", "multitool"):
        return None
    model = api.get(_node(root, tuple(inv.where[:-1])), "Resource", "Filename")
    return model if isinstance(model, str) else None


#: Why an exocraft's slots are never opened: the game rebuilds its grid from its type each time
#: it loads, and moves what lies outside (confirmed), so it is not offered.
_EXOCRAFT_FIXED = ("The game sets an exocraft's slots by its type each time it loads: a slot "
                   "opened here would be closed again.")


def closed_slots(inv: api.Inventory, data: GameData | None,
                 model: str | None = None) -> list[tuple[int, int]]:
    """The slots that could still be opened, row by row; empty when none or not known, and
    always for an exocraft (:data:`_EXOCRAFT_FIXED`). ``model``: a ship's (:func:`model_of`),
    for its type's limits."""
    if inv.owner == "exocraft":
        return []
    most = limits(inv, data, model)
    if most is None or len(set(inv.valid)) >= most["max_slots"]:
        return []
    have = set(inv.valid)
    return [(x, y) for y in range(most["max_height"]) for x in range(most["max_width"])
            if (x, y) not in have]


@_keeps_mirror
def open_slots(root: dict, where: tuple, wanted: list[tuple[int, int]] | None,
               data: GameData | None, first: tuple[int, int] | None = None) -> Edit:
    """Open ``wanted`` slots (None: every slot the inventory may still have), within the
    game's limits for that inventory; its grid grows to hold them. Never an exocraft's.
    ``first``: the closed cell to open before the others, when not all may open (the one
    right-clicked)."""
    inv = inventory(root, where)
    if inv.owner == "exocraft":
        raise EditError(_EXOCRAFT_FIXED)
    model = model_of(root, inv)
    most = limits(inv, data, model)
    if most is None:
        raise EditError("Savecraft does not know how large this inventory may be yet.")
    room = closed_slots(inv, data, model)
    chosen = room if wanted is None else [p for p in wanted if p in room]
    if wanted is None and first in room:
        chosen = [first, *(p for p in room if p != first)]
    if wanted is not None and len(chosen) != len(set(wanted)):
        raise EditError("That slot cannot be opened here.")
    chosen = chosen[:most["max_slots"] - len(set(inv.valid))]
    if not chosen:
        raise EditError("Every slot this inventory may have is open.")
    valid = [{"X": x, "Y": y} for x, y in [*inv.valid, *chosen]]
    changes = [api.Replace(tuple(inv.where) + ("ValidSlotIndices",), api.dumps_named(valid))]
    width = max([inv.width or 0] + [x + 1 for x, _y in chosen])
    height = max([inv.height or 0] + [y + 1 for _x, y in chosen])
    if width != inv.width:
        changes.append(_set(root, tuple(inv.where), "Width", width))
    if height != inv.height:
        changes.append(_set(root, tuple(inv.where), "Height", height))
    n = len(chosen)
    return Edit(f"open {n} slot{'s' if n != 1 else ''} in {_name(inv, root)}", tuple(changes))
