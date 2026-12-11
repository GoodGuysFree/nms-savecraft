"""A ship's kind: a starship (normal), a living ship or a Sentinel ship (robot), and the full
conversion between them (a starship can become a Living or Sentinel ship
and back; nmsdata 1.28.0 ``rules.ship_kind_tech``). The game keeps a technology at load only when its category is in the
kind's mask, and the mask comes from the first kind marker in the general inventory's
``BaseStatValues``; so a conversion writes the new type's stat rows (markers included) and puts
every technology and upgrade module through the record's rule for the new kind: keep, swap,
swap_nearest, remove, remove_damaged.

Nothing the game packs is lost: what would be removed, or swapped for a module of another
quality, goes into the ship's general inventory as the archived package the game makes of it (a
module with its seed); what finds no room there is said before the change is made. A type change
installs the new type's starting technology the ship lacks: what the game gives a new ship of
that class (nmsdata 1.34.0 ``_starting``), so a Sentinel ship gets its Pilot Interface and a
Solar ship its Vesper Sail. A core swaps only to a core the new type starts with, and the Sail
core is removed outside the normal kind (the table does both from nmsdata 1.34.1; older tables
are held to the same rule), so a Pilot Interface never becomes a Pressurisation Capsule. No Tk
here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from nms_save_vault.core import api

from .gamedata import GameDataError

TABLE = "rules.ship_kind_tech"
#: A model's ship class to its kind.
KIND = {"Alien": "living", "Robot": "robot"}
KIND_WORDS = {"normal": "starship", "living": "living ship", "robot": "Sentinel ship"}
FIELDS = ("Inventory", "Inventory_Cargo", "Inventory_TechOnly")
BLOCKED = "BlockedByBrokenTech"
#: The rules that change something.
SWAPS = ("swap", "swap_nearest")
REMOVES = ("remove", "remove_damaged")
#: Savecraft's own rule: the slot goes into the general inventory as an archived package.
PACK = "pack"
#: The technology categories each kind installs, when the table's ``_kinds`` does not say.
CATEGORIES = {"normal": ("Ship", "AllShipsExceptAlien", "AllShips"),
              "living": ("AlienShip", "AllShips"),
              "robot": ("RobotShip", "AllShipsExceptAlien", "AllShips")}
GENERAL, TECH = "Inventory", "Inventory_TechOnly"


def kind_of(ship_class: str | None) -> str:
    return KIND.get(ship_class or "", "normal")


def table(data) -> dict:
    """The game data's ``rules.ship_kind_tech``; {} when it has none (an older nmsdata)."""
    return _table(data, TABLE)


def _table(data, name: str) -> dict:
    if data is None:
        return {}
    try:
        return data.table(name) or {}
    except GameDataError:
        return {}


def living_classes(data) -> tuple:
    """The class letters the game gives a living ship (``_kinds``: S only)."""
    kinds = (table(data).get("_kinds") or {}).get("kinds") or {}
    return tuple((kinds.get("living") or {}).get("classes") or ("S",))


def categories(data, kind: str) -> tuple:
    """The technology categories the kind ``kind`` installs (``_kinds``)."""
    found = ((table(data).get("_kinds") or {}).get("kinds") or {}).get(kind) or {}
    return tuple(found.get("categories") or CATEGORIES.get(kind, ()))


def _starting(data) -> dict:
    """The table's ``_starting`` record (nmsdata 1.34.0); {} in older data."""
    found = table(data).get("_starting")
    return found if isinstance(found, dict) else {}


def starting(data, ship_type: str | None) -> list[dict]:
    """The technology a new ship of the class ``ship_type`` ("Fighter", "Robot") starts with,
    in install order: ``_starting.classes`` records ``{id, max_amount, amount_acquired, ...}``.
    [] when the data has no ``_starting`` (before nmsdata 1.34.0): a type change then installs
    nothing, as nothing says which class is given what (the Vesper Sail is Solar only)."""
    cls = (_starting(data).get("classes") or {}).get(ship_type or "") or {}
    return [t for t in cls.get("tech") or () if isinstance(t, dict) and t.get("id")]


def built_in(data, ship_type: str | None) -> list[str]:
    """The ids of :func:`starting`."""
    return [t["id"] for t in starting(data, ship_type)]


def _start_cores(data, ship_type: str | None) -> set | None:
    """The technology a new ship of ``ship_type`` starts with, for the core swap rule: the
    starting list, or without one its kind's ``Rarity`` Always technology (items.technology);
    None when the data says neither."""
    if not ship_type:
        return None
    if _starting(data):
        return set(built_in(data, ship_type))
    cats = set(categories(data, kind_of(ship_type)))
    found = {tid for tid, rec in _table(data, "items.technology").items()
             if isinstance(rec, dict) and (rec.get("game") or {}).get("Rarity") == "Always"
             and (rec.get("game") or {}).get("Category") in cats}
    return found or None


def stat_rows(data, ship_type: str | None, cls: str | None) -> list | None:
    """The rows the stat roll writes for ``ship_type`` in ``cls`` (``_stat_rows``), as
    upgrades.roll takes them (markers included, in order); None when the data does not say."""
    types = (table(data).get("_stat_rows") or {}).get("types") or {}
    rows = (types.get(ship_type or "") or {}).get(cls or "")
    if not isinstance(rows, list):
        return None
    return [{"BaseStatID": r.get("id"), "Min": r.get("min"), "Max": r.get("max")} for r in rows
            if isinstance(r, dict) and r.get("id")]


@dataclass(frozen=True)
class Step:
    field: str
    index: int                  # in the inventory's Slots
    item: str                   # the id as the slot holds it (without ^), a module's #n too
    rule: str
    to: str | None              # the new id (swaps), a module's #n kept
    max_amount: int | None
    cell: tuple | None          # its (x, y)


@dataclass(frozen=True)
class Conversion:
    """What a type change does to a ship's technology."""
    steps: tuple                # a Step per slot that changes
    packed: tuple = ()          # (Step, (x, y)): a packed slot, its package's general cell
    no_room: tuple = ()         # the Steps to pack the general inventory had no room for
    added: tuple = ()           # (id, (x, y)): the new type's own technology installed
    not_added: tuple = ()       # its own technology no technology slot was free for
    ship_type: str | None = None    # the new type, whose starting amounts ``added`` takes


def _split(raw: str) -> tuple[str, str]:
    base, _, number = raw.partition("#")
    return base, (f"#{number}" if number else "")


def _node(root: dict, where: tuple):
    node = root
    for step in where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    return node


def _packable(data, base: str, slot) -> bool:
    """Whether the game packs the technology ``base`` of ``slot`` (rules.tech_packages): not a
    core, nor one it added itself."""
    rec = _table(data, "rules.tech_packages").get(base)
    return isinstance(rec, dict) and rec.get("packable") is True \
        and api.get(slot, "AddedAutomatically") is not True


def plan(root: dict, where: tuple, to_kind: str, data, old_type: str | None = None,
         new_type: str | None = None) -> list[Step]:
    """What each technology of the ship at ``where`` becomes in the kind ``to_kind``: one step
    per slot that changes (keep is left out; an item the table does not list is not ship
    technology and is left as it is). Two items swapped to one id in one inventory: the second
    is removed (``_rules.duplicates``). A removal, and a swap to a module of another quality,
    is packed instead when the game packs it. ``old_type`` and ``new_type``, the ship classes:
    a core swaps only to a core ``new_type`` starts with, and the Sail core is removed outside
    the normal kind (nmsdata 1.34.1's rules, kept for older tables too)."""
    records = table(data)
    node = _node(root, where)
    old_own = set(built_in(data, old_type))
    new_cores = _start_cores(data, new_type)
    sail = _starting(data).get("sail_core")
    out = []
    for f in FIELDS:
        rows = []
        for i, slot in enumerate(api.items(api.get(node, f), "Slots")):
            if api.get(slot, "Type", "InventoryType") != "Technology":
                continue
            raw = str(api.get(slot, "Id") or "").lstrip("^")
            base, number = _split(raw)
            rec = records.get(base)
            if not isinstance(rec, dict) or base.startswith("_"):
                continue
            to = ((rec.get("to") or {}).get(to_kind) or {})
            rule, new = to.get("rule"), to.get("id")
            if rule in SWAPS and ((base == sail and to_kind != "normal") or (
                    new_cores is not None and rec.get("core") is True
                    and (records.get(new) or {}).get("core") is True and new not in new_cores)):
                # older tables swapped a Pilot Interface for a Pressurisation Capsule, which no
                # starship is given, and the sail for a second pulse engine
                rule, new = "remove", None
            rows.append((i, slot, raw, number, rule, new, base in old_own))
        # two items mapped to one id (its #number too: each module is an item of its own)
        # keep one, remove the other; an item kept as it is is never the
        # one removed
        seen = {f"{base}{number}" for _i, _s, raw, number, rule, _n, _o in rows
                for base in [_split(raw)[0]] if rule == "keep"}
        for i, slot, raw, number, rule, new, own in rows:
            x, y = api.get(slot, "Index", "X"), api.get(slot, "Index", "Y")
            cell = (x, y) if isinstance(x, int) and isinstance(y, int) else None
            # a type's own goes with its type: the game gives it to every ship of that type
            packs = not own and _packable(data, _split(raw)[0], slot)
            if rule == "swap_nearest" and packs:
                rule = PACK                     # kept as it is, not made another quality
            if rule in SWAPS:
                final = f"{new}{number}"
                if final in seen:
                    out.append(Step(f, i, raw, PACK if packs else "remove", None, None, cell))
                    continue
                seen.add(final)
            if rule == "remove" and packs:
                rule = PACK
            if rule == "keep" or rule not in (*SWAPS, *REMOVES, PACK):
                continue
            if rule in (*REMOVES, PACK):
                out.append(Step(f, i, raw, rule, None, None, cell))
                continue
            most = (records.get(new) or {}).get("max_amount") if new else None
            out.append(Step(f, i, raw, rule, f"{new}{number}" if new else None,
                            most if isinstance(most, int) else None, cell))
    return out


def _free(root: dict, where: tuple, field: str, steps) -> list[tuple[int, int]]:
    """The cells of ``field`` free once ``steps`` are made, row by row."""
    from . import inventory_edits as ie
    inv = next((i for i in api.inventories_of(root) if i.where == tuple(where) + (field,)), None)
    if inv is None:
        return []
    valid, marked = set(inv.valid), ie.broken_slots(inv)
    freed = {s.cell for s in steps if s.field == field and s.rule in (*REMOVES, PACK)
             and s.cell in valid and s.cell not in marked}
    return sorted(set(ie.free_slots(inv)) | freed, key=lambda p: (p[1], p[0]))


def convert(root: dict, where: tuple, to_kind: str, data, old_type: str | None = None,
            new_type: str | None = None) -> Conversion:
    """The ship at ``where`` made the type ``new_type`` (of the kind ``to_kind``) from
    ``old_type``: :func:`plan`, each package's cell in its general inventory, and the new
    type's own technology it lacks (another kind's: all of it; within a kind, what the old type
    is not given) at the first free cells of its technology inventory."""
    from . import inventory_edits as ie
    steps = tuple(plan(root, where, to_kind, data, old_type, new_type))
    packs = [s for s in steps if s.rule == PACK]
    room = _free(root, where, GENERAL, steps)
    node = _node(root, where)
    have = set()
    for f in FIELDS:
        changed = {s.index: s for s in steps if s.field == f}
        for i, slot in enumerate(api.items(api.get(node, f), "Slots")):
            if api.get(slot, "Type", "InventoryType") != "Technology":
                continue
            s = changed.get(i)
            if s is None:
                have.add(_split(str(api.get(slot, "Id") or "").lstrip("^"))[0])
            elif s.rule in SWAPS and s.to:
                have.add(_split(s.to)[0])
    have |= {ie._SAME_TECH.get(t, t) for t in have}
    crossing = to_kind != kind_of(old_type)
    old_own = set(built_in(data, old_type))
    wanted = [t for t in built_in(data, new_type)
              if t not in have and (crossing or t not in old_own)]
    cells = _free(root, where, TECH, steps) if api.get(node, TECH) is not None else []
    return Conversion(steps, tuple(zip(packs, room)), tuple(packs[len(room):]),
                      tuple(zip(wanted, cells)), tuple(wanted[len(cells):]), new_type)


def _key(obj: dict, name: str) -> str:
    return name if name in obj else next(iter(json.loads(api.dumps_named({name: 0}))))


def _whole(value, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _own_slot(data, ship_type: str | None, tid: str, x: int, y: int) -> dict:
    """The slot the game writes for the starting technology ``tid`` of an acquired ship of
    ``ship_type`` (``_starting``): MaxAmount its ``max_amount``, Amount its ``amount_acquired``
    (full, -1 when it holds no charge)."""
    from . import inventory_edits as ie
    rec = next((t for t in starting(data, ship_type) if t["id"] == tid), {})
    most = _whole(rec.get("max_amount"), 100)
    amount = _whole(rec.get("amount_acquired"), most)
    return ie._new_slot({"Type": {"InventoryType": "Technology"}, "Id": "^" + tid,
                         "Amount": amount, "MaxAmount": most, "DamageFactor": 0.0,
                         "FullyInstalled": True, "AddedAutomatically": False,
                         "Index": {"X": x, "Y": y}})


def changes(root: dict, where: tuple, conv, data=None, special: list | None = None) -> list:
    """The changes ``conv`` (a :class:`Conversion`, or its steps alone) makes: each inventory's
    Slots written whole (a swap keeps its Index, its MaxAmount the new item's and its Amount
    full; a removal and a pack drop it; the packages added to the general inventory, the new
    type's own technology to the technology one), and a damaged slot's BlockedByBrokenTech entry
    dropped with its placeholder. ``special``: the technology inventory's SpecialSlots as an
    earlier change of the same edit writes them (a class change's supercharged slots), so the
    one write of that list holds both."""
    from . import inventory_edits as ie
    if not isinstance(conv, Conversion):
        conv = Conversion(tuple(conv))
    node = _node(root, where)
    out = []
    for f in FIELDS:
        mine = {s.index: s for s in conv.steps if s.field == f}
        extra = []
        if f == GENERAL:
            extra = [ie.package_node(ie.tech_of(s.item, "Technology", data), data, x, y)
                     for s, (x, y) in conv.packed]
        elif f == TECH:
            extra = [_own_slot(data, conv.ship_type, tid, x, y) for tid, (x, y) in conv.added]
        if not mine and not extra:
            continue
        inv = api.get(node, f)
        body = []
        for i, slot in enumerate(api.items(inv, "Slots")):
            s = mine.get(i)
            if s is None:
                body.append(api.dumps(slot))
            elif s.rule in SWAPS:
                new = dict(slot)
                new[_key(new, "Id")] = f"^{s.to}"
                most = s.max_amount if s.max_amount else api.get(slot, "MaxAmount")
                new[_key(new, "MaxAmount")] = most
                new[_key(new, "Amount")] = most
                # written repaired and installed
                new[_key(new, "DamageFactor")] = 0.0
                new[_key(new, "FullyInstalled")] = True
                body.append(api.dumps(new))
        body += [api.dumps(e) for e in extra]
        out.append(api.Replace(tuple(where) + (f, "Slots"), b"[" + b",".join(body) + b"]"))
        cells = {s.cell for s in mine.values() if s.rule == "remove_damaged" and s.cell}
        if cells:
            listed = api.items(inv, "SpecialSlots") if special is None or f != TECH else special
            kept = [api.dumps(x) for x in listed
                    if not (api.get(x, "Type", "InventorySpecialSlotType") == BLOCKED
                            and (api.get(x, "Index", "X"), api.get(x, "Index", "Y")) in cells)]
            out.append(api.Replace(tuple(where) + (f, "SpecialSlots"),
                                   b"[" + b",".join(kept) + b"]"))
    return out


def _names(items, name) -> str:
    return ", ".join(sorted({name(i) for i in items}))


def words(conv, name) -> list[str]:
    """What the question says: the swaps, the removals, what goes packed (and what finds no
    room), and the new type's own technology installed, with counts and names (``name(id)``:
    the game's name for an id, a module's with its seed). ``conv``: a :class:`Conversion`, or its steps alone."""
    if not isinstance(conv, Conversion):
        conv = Conversion(tuple(conv))
    swaps = [s for s in conv.steps if s.rule in SWAPS]
    gone = [s for s in conv.steps if s.rule in REMOVES]
    out = []
    if swaps:
        pairs = sorted({f"{name(s.item)} to {name(s.to)}" for s in swaps})
        out.append(f"{len(swaps)} technolog{'ies' if len(swaps) != 1 else 'y'} swapped for its "
                   f"new kind's: " + ", ".join(pairs))
    if gone:
        out.append(f"{len(gone)} removed (no equivalent, or a damaged slot): "
                   + _names([s.item for s in gone], name))
    if conv.packed:
        out.append(f"{len(conv.packed)} put in its general inventory as archived technology: "
                   + _names([s.item for s, _c in conv.packed], name))
    if conv.no_room:
        out.append(f"No room in its general inventory for {len(conv.no_room)}: these are "
                   f"deleted: " + _names([s.item for s in conv.no_room], name))
    if conv.added:
        out.append("its type's own technology installed: " + _names([t for t, _c in conv.added],
                                                                    name))
    if conv.not_added:
        out.append("no free technology slot for its type's own " + _names(conv.not_added, name)
                   + " (not installed)")
    return out
