"""A ship's or a multi-tool's class, set as the game's own upgrade sets it.

What the game does (``confirmed``):

- ``Class`` becomes the new class on every inventory of the item (a ship's three, a
  multi-tool's ``Store``);
- ``BaseStatValues`` is rolled again from scratch for the new class, from the item's own
  resource seed (:func:`roll`), from ``<Ship|Weapon>BaseStatsData[type]`` of the game data;
- supercharged slots (``SpecialSlots`` of type ``TechBonus``) are added to the technology
  inventory up to ``min(MaxNumSpecialTechSlots, class + 1)``; none is ever taken away;
- nothing else: no layout, size or slot count changes.

The roll reproduces the saved stats of real saves wherever the game left them as
it rolled them (33 of 39 ships' cargo inventories, 2026-11-10). A multi-tool's save does not
say its type: it is the one whose roll gives the stats it has now. No Tk here.
"""
from __future__ import annotations

import json
import struct

from nms_save_vault.core import api

from .edits import Edit, EditError, find
from .gamedata import GameData, GameDataError

CLASSES = ("C", "B", "A", "S")
#: The inventories of an item of a kind, by field (a multi-tool keeps one).
FIELDS = {"ship": ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"),
          "corvette": ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"),
          "multitool": ("Store",)}
#: The inventory that takes supercharged slots, by kind.
TECH = {"ship": "Inventory_TechOnly", "corvette": "Inventory_TechOnly", "multitool": "Store"}
#: The game's size type for every ship inventory and for a multi-tool (the game's fixed table:
#: 4, 25 in GcInventoryLayoutSizeType).
SIZE_TYPE = {"ship": "FgtMedium", "corvette": "FgtMedium", "multitool": "WeaponMedium"}
TECH_BONUS = "TechBonus"


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


class Rng:
    """The game's generator for an item, seeded from its resource seed."""

    def __init__(self, seed: int | None) -> None:
        if seed is None:
            self.s0, self.s1 = 1, 0
        else:
            lo, hi = seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF
            self.s0 = (lo + (1 if lo == 0 else 0)) & 0xFFFFFFFF
            self.s1 = (((lo << 16) | (lo >> 16)) & 0xFFFFFFFF) ^ hi ^ lo

    def next(self) -> float:
        x = (self.s0 * 0x5A76F899 + self.s1) & 0xFFFFFFFFFFFFFFFF
        self.s0, self.s1 = x & 0xFFFFFFFF, x >> 32
        return _f32(self.s0 * 2.0 ** -32)


def roll(rng: Rng, stats: list) -> list[tuple[str, float]]:
    """One value per stat row, in the table's order: ``Min + r * (Max - Min)`` in float32."""
    out = []
    for row in stats:
        low, high = _f32(float(row["Min"])), _f32(float(row["Max"]))
        out.append((str(row["BaseStatID"]), _f32(low + _f32(rng.next() * _f32(high - low)))))
    return out


def seed_of(entry: object) -> int | None:
    """An item's resource seed; None when it has no valid one."""
    seed = api.get(entry, "Resource", "Seed")
    if isinstance(seed, list) and len(seed) == 2 and seed[0] is True and isinstance(seed[1], str):
        try:
            return int(seed[1], 16)
        except ValueError:
            return None
    return None


def _game(data: GameData, name: str) -> dict:
    try:
        record = data.table("rules.inventory").get(name) or {}
    except GameDataError:
        record = {}
    return record.get("game", record) if isinstance(record, dict) else {}


def _stats(data: GameData, table: str, kind: str, cls: str) -> list | None:
    per = ((_game(data, table).get(kind) or {}).get("BaseStatsPerClass") or {}).get(cls) or {}
    stats = per.get("BaseStats")
    return stats if isinstance(stats, list) else None


def _table_of(kind: str) -> str:
    return "WeaponBaseStatsData" if kind == "multitool" else "ShipBaseStatsData"


#: Why no item of a kind gets another class, whatever it is (a menu's words).
NO_DATA = "no game data"
NO_STATS = "the game data has no base stats for it"


def class_why(data: GameData | None, kind: str) -> str:
    """Why no ``kind`` (a ship, a corvette, a multi-tool) gets another class with the game data
    ``data``, whichever it is ("" when one may): no game data, or none of the base stats its
    class change rolls from (:func:`set_class` refuses each so)."""
    if data is None:
        return NO_DATA
    return "" if _game(data, _table_of(kind)) else NO_STATS


def tool_type(data: GameData | None, model: object, seed: int | None) -> str | None:
    """A multi-tool's stat type as the game tells it (game 7.15.1): from the
    parts of its model ``model`` built with its ``Seed``: rules.multitool_stat_types lists each
    model's parts with the ids that turn each on; a Rifle part makes it a Rifle (over a Pistol
    only), a Pristine, Alien, Royal, Robot, Atlas or Staff part makes it that, none leaves a
    Pistol. A model of one type for every seed says so. None when the game data or the picture
    set cannot tell (an older game data set, no pictures)."""
    if data is None or not isinstance(model, str):
        return None
    try:
        record = data.table("rules.multitool_stat_types").get(model.upper())
    except GameDataError:
        return None
    if not isinstance(record, dict):
        return None
    fixed = record.get("stat_type")
    if isinstance(fixed, str) and fixed:
        return fixed
    if not isinstance(seed, int):
        return None
    from . import pictures
    from .pictures import descriptor
    held = pictures._set(data)
    if held is None:
        return None
    on = {str(i).upper() for i in descriptor.resolve(held[0].tables, model.upper(), seed)}

    def lit(gate: object) -> bool:
        g = str(gate).upper()
        return g in on or g[:31] in on or g[:15] in on
    found = "Pistol"
    for part in record.get("parts") or ():
        if not isinstance(part, dict) or not all(lit(g) for g in part.get("gate") or ()):
            continue
        kind = part.get("stat_type")
        if kind == "Rifle":
            found = "Rifle" if found in ("Pistol", "Rifle") else found
        elif isinstance(kind, str) and kind:
            found = kind
    return found


def stat_types(data: GameData | None, kind: str, model: object, cls: str | None,
               saved: list | None = None, seeds=()) -> tuple[str, ...]:
    """The game-data types whose stats tables a ship's or a multi-tool's base stats are rolled
    from: a ship's one, by its model; a multi-tool's (its save does not say) every type whose
    roll from one of its ``seeds`` gives its ``saved`` stats, as Set class tells it, and only
    when they roll alike in class ``cls``. () when not known."""
    if data is None or cls not in CLASSES:
        return ()
    if kind == "multitool":
        seed = next((s for s in seeds if isinstance(s, int)), None)     # its own Seed first
        # a reward tool is rolled from the Rifle row whatever its model (as the game does)
        rifle = _stats(data, "WeaponBaseStatsData", "Rifle", cls)
        if saved and seed is not None and rifle and _alike(roll(Rng(seed), rifle), saved):
            return ("Rifle",)
        found = tool_type(data, model, seed)
        if found:
            return (found,)
        # no type table (older game data): the types whose roll gives its stats
        rolled, _seed = _types_rolled(data, cls, saved or [], seeds)
        return tuple(rolled) if rolled and _alike_for(data, rolled, (cls,)) else ()
    if kind not in ("ship", "corvette") or not isinstance(model, str):
        return ()
    record = ship_record(data, model) or {}
    ship_type = record.get("ship_class") if isinstance(record, dict) else None
    return (ship_type,) if isinstance(ship_type, str) and ship_type else ()


def stat_ranges(data: GameData | None, kind: str, model: object, cls: str | None,
                saved: list | None = None, seeds=()) -> dict[str, tuple[float, float]]:
    """Each base stat's range, (Min, Max), for its type (:func:`stat_types`) in class
    ``cls``: what the game rolls it from (need 36: stat ranges to check them
    by, on hover on the card). {} when the type is not known: a ship's model
    not in the game data, a multi-tool whose stats no type rolls from its seeds."""
    types = stat_types(data, kind, model, cls, saved, seeds)
    if not types:
        return {}
    out = {}
    for row in _stats(data, _table_of(kind), types[0], cls) or []:
        try:
            out[str(row["BaseStatID"]).lstrip("^")] = (float(row["Min"]), float(row["Max"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def fixed_stats(data: GameData | None, kind: str, types) -> set[str]:
    """The stats ``types`` roll to one and the same value in every class (a fighter's
    hyperdrive, 0): said "0 for fighters", without a class."""
    if data is None or not types:
        return set()
    seen: dict[str, set] = {}
    for kind_type in types:
        for cls in CLASSES:
            rows = _stats(data, _table_of(kind), kind_type, cls)
            if not rows:
                return set()
            for row in rows:
                try:
                    sid = str(row["BaseStatID"]).lstrip("^")
                    low, high = float(row["Min"]), float(row["Max"])
                except (KeyError, TypeError, ValueError):
                    continue
                seen.setdefault(sid, set()).add((low, high))
    return {sid for sid, values in seen.items()
            if len(values) == 1 and next(iter(values))[0] == next(iter(values))[1]}


def _saved(inv: object) -> list[tuple[str, float]]:
    return [(str(api.get(v, "BaseStatID") or "").lstrip("^"), api.get(v, "Value"))
            for v in api.items(inv, "BaseStatValues")]


def _alike(rolled: list, saved: list) -> bool:
    return len(rolled) == len(saved) and all(
        a == b and isinstance(y, (int, float)) and abs(x - y) <= 1e-5 * max(1.0, abs(y))
        for (a, x), (b, y) in zip(rolled, saved))


def _own_seed(entry: object) -> int | None:
    """A multi-tool entry's own ``Seed`` (not its ``Resource.Seed``)."""
    seed = api.get(entry, "Seed")
    if isinstance(seed, list) and len(seed) == 2 and seed[0] is True and isinstance(seed[1], str):
        try:
            return int(seed[1], 16)
        except ValueError:
            return None
    return None


def ship_record(data: GameData | None, model: object) -> dict | None:
    """The game data's record (``assets.ships``) of the ship model ``model``: by its own
    spelling, else upper-cased. One rule for every lookup, so a class the ship editor offers is
    never refused when it is set."""
    if data is None or not isinstance(model, str) or not model:
        return None
    try:
        table = data.table("assets.ships")
        record = table.get(model) or table.get(model.upper())
    except (GameDataError, AttributeError):
        return None
    return record if isinstance(record, dict) else None


def item_type(data: GameData, root: dict, asset: api.Asset) -> str:
    """A ship's type from its model (``assets.ships``); a multi-tool's, the type whose roll
    gives the stats it has now. Raises ``EditError`` when it cannot be told."""
    return _type_and_seed(data, root, asset)[0]


def _type_and_seed(data: GameData, root: dict, asset: api.Asset) -> tuple[str, int | None]:
    """The item's type and the seed its stats roll from: a ship's resource seed; a
    multi-tool's own ``Seed`` first, else its resource seed (on the real saves its stats
    come from its own Seed: 8 of 22 match a type that way, 1 by the other, 2026-11-10)."""
    entry = _entry(root, asset)
    if asset.kind in ("ship", "corvette"):
        record = ship_record(data, api.get(entry, "Resource", "Filename"))
        kind = (record or {}).get("ship_class")
        if not kind:
            raise EditError("The game data does not say what type of ship this is.")
        return str(kind), seed_of(entry)
    found, seed = _tool_types(data, entry)
    if len(found) > 1 and not _alike_for(data, found, CLASSES):
        raise EditError(f"Savecraft cannot tell this multi-tool's type: its stats fit "
                        f"{len(found)} types ({', '.join(found)}) that the game rolls "
                        f"differently.")
    return found[0], seed


def _tool_types(data: GameData, entry: object) -> tuple[list[str], int | None]:
    """The multi-tool types whose roll gives ``entry``'s stats, and the seed they roll from
    (its own ``Seed`` first, else its resource seed). Several types share their tables in the
    real game data (the three Atlas ones; Pristine and Royal; Staff and Robot below S), so
    more than one may fit. Raises ``EditError`` when none does."""
    store = api.get(entry, "Store")
    found, seed = _types_rolled(data, api.get(store, "Class", "InventoryClass"), _saved(store),
                                tool_seeds(entry))
    if found:
        return found, seed
    raise EditError("Savecraft cannot tell this multi-tool's type: its stats are not the "
                    "ones the game rolled for it (another editor changed them?).")


def tool_seeds(entry: object) -> list[int]:
    """The seeds a multi-tool's stats may be rolled from, in the order tried: its own ``Seed``,
    then its resource seed."""
    return [s for s in dict.fromkeys((_own_seed(entry), seed_of(entry))) if s is not None]


def _types_rolled(data: GameData, cls: object, saved: list, seeds) -> tuple[list[str], int | None]:
    """The multi-tool types whose roll from the first of ``seeds`` that any fits gives
    ``saved`` in class ``cls``, and that seed; ([], None) when none does."""
    for seed in dict.fromkeys(seeds):
        if not isinstance(seed, int):
            continue
        found = [name for name in _game(data, "WeaponBaseStatsData")
                 if _alike(roll(Rng(seed), _stats(data, "WeaponBaseStatsData", name, cls) or []),
                           saved)]
        if found:
            return found, seed
    return [], None


def _alike_for(data: GameData, types: list[str], classes) -> bool:
    """Whether every type of ``types`` has the same stats table in each class of ``classes``."""
    return all(len({json.dumps(_stats(data, "WeaponBaseStatsData", t, c), sort_keys=True,
                               default=str) for t in types}) == 1 for c in classes)


def _entry(root: dict, asset: api.Asset) -> object:
    node = root
    for step in find(root, asset).where:
        node = api.get(node, step) if isinstance(step, str) else (
            node[step] if isinstance(node, list) and 0 <= step < len(node) else None)
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    return node


_OWN_SEED = object()


def set_class(root: dict, asset: api.Asset, cls: str, data: GameData | None, *,
              seed: object = _OWN_SEED) -> Edit:
    """The edit that gives ``asset`` (a ship or a multi-tool) the class ``cls``, as the game's
    upgrade does: the class on its inventories, its stats rolled again, supercharged slots
    added up to the new class's count. ``seed``: a ship's stats rolled from this seed, not
    its own (the ship editor's, when the same change gives it a new seed too)."""
    if asset.kind not in FIELDS:
        raise EditError("Only a ship or a multi-tool has a class to change.")
    if cls not in CLASSES:
        raise EditError("A class is C, B, A or S.")
    if data is None:
        from .config import NO_GAME_DATA
        raise EditError("The stats come from the game data. " + NO_GAME_DATA)
    now = find(root, asset)
    entry = _entry(root, asset)
    if asset.kind == "multitool":
        # several types may fit its stats: enough when they roll alike in the class asked
        found, seed = _tool_types(data, entry)
        if not _alike_for(data, found, (cls,)):
            raise EditError(f"Savecraft cannot tell this multi-tool's type: its stats fit "
                            f"{len(found)} types ({', '.join(found)}), and they roll "
                            f"differently in class {cls}.")
        kind = found[0]
    else:
        kind, own = _type_and_seed(data, root, asset)
        seed = own if seed is _OWN_SEED else seed
    table = "WeaponBaseStatsData" if asset.kind == "multitool" else "ShipBaseStatsData"
    stats = _stats(data, table, kind, cls)
    if not stats:
        raise EditError(f"The game data has no class {cls} stats for this {asset.kind}.")
    where = tuple(now.where)
    rng = Rng(seed)
    changes = []
    for field in FIELDS[asset.kind]:
        inv = api.get(entry, field)
        if not isinstance(inv, dict):
            continue
        rng = Rng(seed)                        # each inventory rolls from the seed afresh
        rolled = roll(rng, stats)
        changes.append(api.Replace(where + (field, "Class"),
                                   api.dumps_named({"InventoryClass": cls})))
        changes.append(api.Replace(where + (field, "BaseStatValues"), api.dumps_named(
            [{"BaseStatID": f"^{sid}", "Value": value} for sid, value in rolled])))
    if not changes:
        raise EditError("This one keeps no inventory to set a class on.")
    # the technology inventory is rolled last: its generator places the new slots
    changes += _supercharge(entry, asset.kind, where, cls, data, rng)
    label = f"'{now.name}'" if now.name else f"the {asset.kind}"
    changes += _mirror(root, asset, now, changes)
    kept = kept_charges(root, asset, cls, data)
    ask = f"{kept_words(asset.kind, cls, *kept)} {KEPT_ASK}" if kept else ""
    return Edit(f"set {label} to class {cls}", tuple(changes), ask)


#: What Set class asks when a lower class keeps more supercharged slots than it gives.
KEPT_ASK = "Set this class anyway?"


def charges_given(data: GameData | None, kind: str, cls: str) -> int | None:
    """How many supercharged slots the game gives a ``kind`` (a ship, a corvette, a
    multi-tool) of class ``cls``, as its upgrade gives them: min(MaxNumSpecialTechSlots,
    class + 1); None when the data does not say."""
    if data is None or cls not in CLASSES or kind not in SIZE_TYPE:
        return None
    per = ((_game(data, "GenerationData").get("GenerationDataPerSizeType") or {})
           .get(SIZE_TYPE[kind]) or {})
    most = per.get("MaxNumSpecialTechSlots")
    if not isinstance(most, int) or isinstance(most, bool) or most <= 0:
        return None
    return min(most, CLASSES.index(cls) + 1)


def kept_charges(root: dict, asset: api.Asset, cls: str,
                 data: GameData | None) -> tuple[int, int] | None:
    """(the game's count, the slots it has) when class ``cls`` leaves ``asset`` more
    supercharged slots than the game gives that class: it keeps every one (only said). None
    when within it, or when either count cannot be told."""
    given = charges_given(data, asset.kind, cls)
    if given is None:
        return None
    try:
        tech = api.get(_entry(root, asset), TECH[asset.kind])
    except EditError:
        return None
    if not isinstance(tech, dict):
        return None
    has = len({(api.get(s, "Index", "X"), api.get(s, "Index", "Y"))
               for s in api.items(tech, "SpecialSlots")
               if api.get(s, "Type", "InventorySpecialSlotType") == TECH_BONUS})
    return (given, has) if has > given else None


def kept_words(kind: str, cls: str, given: int, has: int, each: bool = False) -> str:
    """"The game itself gives a C-class ship 1 supercharged slot; it keeps its 4." (``each``:
    said of several alike, "each keeps its 4")."""
    word = {"multitool": "multi-tool"}.get(kind, kind)
    a = "an" if cls in ("A", "S") else "a"
    return (f"The game itself gives {a} {cls}-class {word} {given} supercharged "
            f"slot{'s' if given != 1 else ''}; {'each' if each else 'it'} keeps its {has}.")


def _supercharge(entry: dict, kind: str, where: tuple, cls: str, data: GameData,
                 rng: Rng) -> list:
    """Supercharged slots added to reach the new class's count; never one taken away."""
    tech = api.get(entry, TECH[kind])
    per = ((_game(data, "GenerationData").get("GenerationDataPerSizeType") or {})
           .get(SIZE_TYPE[kind]) or {})
    most, corner = per.get("MaxNumSpecialTechSlots"), per.get("SpecialTechSlotMaxIndex") or {}
    if not isinstance(tech, dict) or not isinstance(most, int):
        return []
    target = min(most, CLASSES.index(cls) + 1)
    special = api.items(tech, "SpecialSlots")
    taken = {(api.get(s, "Index", "X"), api.get(s, "Index", "Y")) for s in special
             if api.get(s, "Type", "InventorySpecialSlotType") == TECH_BONUS}
    max_x, max_y = corner.get("X"), corner.get("Y")
    if len(taken) >= target or not (isinstance(max_x, int) and isinstance(max_y, int)) \
            or max_x < 0 or max_y < 0:
        return []
    added, tries = [], 0
    while len(taken) < target and tries < 1000:
        tries += 1
        at = (min(max_x, int(rng.next() * (max_x + 1))), min(max_y, int(rng.next() * (max_y + 1))))
        if at in taken:
            continue
        taken.add(at)
        added.append(api.dumps_named({"Type": {"InventorySpecialSlotType": TECH_BONUS},
                                      "Index": {"X": at[0], "Y": at[1]}}))
    if not added:
        return []
    # the list as a whole: the slots it has, as the save has them, then the new ones
    raw = b"[" + b",".join([api.dumps(s) for s in special] + added) + b"]"
    return [api.Replace(where + (TECH[kind], "SpecialSlots"), raw)]


def _mirror(root: dict, asset: api.Asset, now: api.Asset, changes: list) -> list:
    """The multi-tool in use keeps a copy of its Store as the save's WeaponInventory: the
    same changes there while the two are alike (as the game keeps them, and as
    ``inventory_edits.mirrored`` does)."""
    if asset.kind != "multitool":
        return []
    psd = tuple(now.where[:-2])
    node = root
    for step in psd:
        node = api.get(node, step)
    if api.get(node, "ActiveMultioolIndex") != now.index or \
            not isinstance(api.get(node, "WeaponInventory"), dict) or \
            api.get(node, "WeaponInventory") != api.get(_entry(root, asset), "Store"):
        return []
    store = tuple(now.where) + ("Store",)
    out = []
    for change in changes:
        path = tuple(change.where)
        if path[:len(store)] == store:
            mirrored = psd + ("WeaponInventory",) + path[len(store):]
            if isinstance(change, api.Insert):
                out.append(api.Insert(mirrored, change.index, change.raw))
            else:
                out.append(api.Replace(mirrored, change.raw))
    return out
