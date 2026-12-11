"""The freighter editor (asked for by a tester; the first editor window): what the save
keeps of the current freighter that the editor shows and changes, and the one edit that
holds what was chosen, from the game data (7.16) and the game's own stat roll. No Tk here.

- **Name**: ``PlayerFreighterName``, with Rename...'s rules; empty, the freighter has no name of
  its own and shows the one the game gives it.
- **Class**: ``Class`` on ``FreighterInventory``, ``FreighterInventory_TechOnly`` and
  ``FreighterInventory_Cargo``. Its base stats, ``^FREI_HYPERDRIVE`` and ``^FREI_FLEET``
  on all three, become what its ``CurrentFreighter.Seed`` rolls for the new class (the
  ``ShipBaseStatsData.Freighter`` rows), an old value kept only where it is inside the new
  class's range and above the roll (the game raises a value to the roll at every load).
  Its open and supercharged slots stay as they are: more supercharged slots than the class's
  count (C 1, B 2, A 3, S 4) are kept, and said; a higher class gets its new ones from the game
  at the next load. A class also caps how many slots the
  game sells (rules.inventory_limits ``Freighter.<class>.<inventory>``): more than that is
  kept, and said.
- **Stats**: any value, with a warning outside the class's range or below the roll.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace

from nms_save_vault.core import api

from . import upgrades
from .edits import NAME_LIMITS, Edit, EditError, _set, clean_name, psd_path
from .gamedata import GameDataError
from .shipeditor import Stat, _a, _number

#: The freighter's three inventories, its general one first: the one shown.
FIELDS = ("FreighterInventory", "FreighterInventory_TechOnly", "FreighterInventory_Cargo")
#: The inventories whose slots a class caps, with their words.
CAPPED = {"FreighterInventory": "general", "FreighterInventory_TechOnly": "technology"}
#: A freighter's base stats as the game names them.
STAT_WORDS = {"FREI_HYPERDRIVE": "Hyperdrive", "FREI_FLEET": "Fleet coordination"}
#: The game's stat table for every freighter model.
TYPE = "Freighter"
TECH_BONUS = "TechBonus"
#: Why the editor is not for a freighter of the fleet list (the game keeps none there).
NOT_CURRENT = "not your current freighter"
#: Why a freighter changed since the window was opened is not changed.
MOVED = "This save's freighter changed since the list was read; the list is read again."
#: Said before a change of class or stats: no one has tried it in the game yet.
UNTESTED = "A freighter's class and stats are changed the way the game data says the game keeps them; "\
           "this has not been tried in the game yet."


@dataclass(frozen=True)
class Freighter:
    """The current freighter as the editor shows it, read from a save."""

    context: str
    psd: tuple                  # its PlayerStateData
    model: str
    seed: int | None            # CurrentFreighter.Seed, when the save keeps a valid one
    seed_raw: object
    name: str                   # PlayerFreighterName ("" when it has none of its own)
    cls: str | None             # FreighterInventory's class
    stats: tuple = ()           # Stat, of FreighterInventory, in the table's order
    slots: dict = field(default_factory=dict)       # valid slots, by capped inventory
    supercharged: int = 0       # TechBonus slots of FreighterInventory_TechOnly


@dataclass(frozen=True)
class Wanted:
    """What the editor chose: the name (None: as it is; "": none of its own), the class (None:
    as it is) and each base stat typed (by its id)."""

    name: str | None = None
    cls: str | None = None
    stats: dict = field(default_factory=dict)


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        node = api.get(node, step) if isinstance(step, str) else (
            node[step] if isinstance(node, list) and 0 <= step < len(node) else None)
    return node


def _float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _rows(data, cls: str | None) -> list:
    """The game's stat rows of a freighter of class ``cls`` (``ShipBaseStatsData.Freighter``)."""
    if data is None or cls not in upgrades.CLASSES:
        return []
    return upgrades._stats(data, "ShipBaseStatsData", TYPE, cls) or []


def read(root: dict, context: str, data=None) -> Freighter:
    """The current freighter of ``context`` in ``root``. Raises ``EditError`` when it has
    none."""
    psd = psd_path(root, context)
    node = _node(root, psd)
    model = api.get(node, "CurrentFreighter", "Filename")
    if not isinstance(model, str) or not model.strip():
        raise EditError("This save has no freighter.")
    seed_raw = api.get(node, "CurrentFreighter", "Seed")
    seed = _seed(seed_raw)
    cls = api.get(node, "FreighterInventory", "Class", "InventoryClass")
    cls = cls if cls in upgrades.CLASSES else None
    ranges = {str(r.get("BaseStatID", "")).lstrip("^"): (float(r["Min"]), float(r["Max"]))
              for r in _rows(data, cls) if _ok_row(r)}
    stats = []
    for row in api.items(api.get(node, "FreighterInventory"), "BaseStatValues"):
        sid = str(api.get(row, "BaseStatID") or "").lstrip("^")
        value = _float(api.get(row, "Value"))
        if not sid or value is None or any(s.sid == sid for s in stats):
            continue
        low, high = ranges.get(sid, (None, None))
        stats.append(Stat(sid, STAT_WORDS.get(sid, sid), value, low, high))
    slots = {f: len(api.items(api.get(node, f), "ValidSlotIndices")) for f in CAPPED}
    tech = api.items(api.get(node, "FreighterInventory_TechOnly"), "SpecialSlots")
    bonus = sum(1 for s in tech if api.get(s, "Type", "InventorySpecialSlotType") == TECH_BONUS)
    name = api.get(node, "PlayerFreighterName")
    return Freighter(context, psd, model, seed, seed_raw, name if isinstance(name, str) else "",
                     cls, tuple(stats), slots, bonus)


def _seed(raw: object) -> int | None:
    if isinstance(raw, list) and len(raw) == 2 and raw[0] is True and isinstance(raw[1], str):
        try:
            return int(raw[1], 16)
        except ValueError:
            return None
    return None


def _ok_row(row: object) -> bool:
    try:
        float(row["Min"]), float(row["Max"])
    except (KeyError, TypeError, ValueError):
        return False
    return True


def class_why(fr: Freighter, data) -> str:
    """Why the editor offers no other class ("" when it does): as Set class... refuses one."""
    why = upgrades.class_why(data, "ship")
    if why:
        return why
    return "" if any(_rows(data, c) for c in upgrades.CLASSES) else \
        "the game data has no freighter stats"


def rolled(fr: Freighter, cls: str, data) -> tuple:
    """What the freighter's seed rolls in class ``cls``, each with that class's range."""
    rows = _rows(data, cls)
    out = []
    for (sid, value), row in zip(upgrades.roll(upgrades.Rng(fr.seed), rows), rows):
        sid = sid.lstrip("^")
        low, high = (float(row["Min"]), float(row["Max"])) if _ok_row(row) else (None, None)
        out.append(Stat(sid, STAT_WORDS.get(sid, sid), float(value), low, high))
    return tuple(out)


def floors(fr: Freighter, cls: str | None, data) -> dict[str, float]:
    """The roll of ``cls`` (the freighter's own when None), by stat: the game raises a value
    below it to it at every load."""
    return {s.sid: s.value for s in rolled(fr, cls or fr.cls, data)} if (cls or fr.cls) else {}


def as_chosen(fr: Freighter, wanted: Wanted, data) -> Freighter:
    """The freighter as the class ``wanted`` chose makes it before a stat is typed:
    each stat the roll, or its old value where that is inside the new class's range and above
    the roll; itself when its class stays."""
    if wanted.cls is None or wanted.cls == fr.cls:
        return fr
    old = {s.sid: s.value for s in fr.stats}
    stats = []
    for s in rolled(fr, wanted.cls, data):
        kept = old.get(s.sid)
        value = s.value if kept is None or (s.high is not None and kept > s.high) \
            else max(kept, s.value)
        stats.append(replace(s, value=value))
    return replace(fr, cls=wanted.cls, stats=tuple(stats))


def class_limits(data, cls: str | None, field_name: str) -> dict | None:
    """The largest a freighter of class ``cls`` lets its inventory ``field_name`` be
    (``max_width``, ``max_height``, ``max_slots``): rules.inventory_limits
    ``Freighter.<class>.<inventory>``; None when the game data does not say. The editor's caps
    and the Inventories page's limits both read it."""
    if data is None or cls not in upgrades.CLASSES or field_name not in CAPPED:
        return None
    try:
        record = data.table("rules.inventory_limits").get(f"Freighter.{cls}.{field_name}")
    except GameDataError:
        return None
    if not isinstance(record, dict) or record.get("confidence") not in ("confirmed", "likely"):
        return None
    sizes = {k: record.get(k) for k in ("max_width", "max_height", "max_slots")}
    if not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in sizes.values()):
        return None
    return sizes


def caps(data, cls: str | None) -> dict[str, int]:
    """How many slots the game sells each capped inventory up to in class ``cls``:
    :func:`class_limits`, else the data's ``ShipInventoryMaxUpgradeSize.Freighter``; {} when
    the game data does not say."""
    if data is None or cls not in upgrades.CLASSES:
        return {}
    out = {}
    for f in CAPPED:
        sizes = class_limits(data, cls, f)
        if sizes is not None:
            out[f] = sizes["max_slots"]
    if len(out) == len(CAPPED):
        return out
    try:
        record = data.table("rules.inventory").get("ShipInventoryMaxUpgradeSize") or {}
    except GameDataError:
        return out
    sizes = (record.get("game", record) or {}).get(TYPE) or {}
    for f, key in (("FreighterInventory", "MaxInventoryCapacity"),
                   ("FreighterInventory_TechOnly", "MaxTechInventoryCapacity")):
        most = (sizes.get(key) or {}).get(cls)
        if f not in out and isinstance(most, int) and most > 0:
            out[f] = most
    return out


def supercharge_count(cls: str) -> int:
    """How many supercharged slots the game gives a freighter of class ``cls``."""
    return min(4, upgrades.CLASSES.index(cls) + 1)


def notes(fr: Freighter, wanted: Wanted, data) -> list[str]:
    """What a class change does besides its stats, in words: supercharged slots and slots
    above the class's count kept, and said."""
    if wanted.cls is None or wanted.cls == fr.cls:
        return []
    out = []
    keep = supercharge_count(wanted.cls)
    if fr.supercharged > keep:
        # the game takes them away when a class changes in play; the count is only a warning
        out.append(f"the game itself gives {_a(wanted.cls + '-class freighter')} {keep} "
                   f"supercharged slot{'s' if keep != 1 else ''}; it keeps its "
                   f"{fr.supercharged}")
    for f, most in caps(data, wanted.cls).items():
        have = fr.slots.get(f, 0)
        if have > most:
            out.append(f"its {CAPPED[f]} inventory has {have} slots, more than the {most} the "
                       f"game sells {_a(wanted.cls + '-class freighter')}: it keeps them, and "
                       f"sells no more")
    return out


def outside(fr: Freighter, stats: dict) -> list[str]:
    """Each stat changed in ``stats`` to a value outside its class's range, in words."""
    out = []
    for s in fr.stats:
        if s.sid not in stats or float(stats[s.sid]) == s.value:
            continue
        value = float(stats[s.sid])
        if s.outside(value):
            out.append(f"{s.words} {_number(value)} is outside {s.range_words(None)}")
    return out


def below_roll(fr: Freighter, stats: dict, floor: dict) -> list[str]:
    """Each stat changed in ``stats`` to a value below what the seed rolls, in words."""
    out = []
    for s in fr.stats:
        if s.sid not in stats or float(stats[s.sid]) == s.value or s.sid not in floor:
            continue
        value = float(stats[s.sid])
        if value < floor[s.sid] - 1e-3:
            out.append(f"{s.words} {_number(value)} is below {_number(floor[s.sid])}, what its "
                       f"seed rolls")
    return out


def changed(fr: Freighter, wanted: Wanted) -> bool:
    """Whether ``wanted`` changes anything of ``fr``."""
    return ((wanted.name is not None and wanted.name.strip() != fr.name.strip())
            or (wanted.cls is not None and wanted.cls != fr.cls)
            or any(s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value
                   for s in fr.stats))


def edit(root: dict, fr: Freighter, wanted: Wanted, *, shown: str = "", data=None) -> Edit:
    """The edit that gives the freighter the editor was opened on (``fr``) what ``wanted``
    chose; ``shown``: the name the window shows for it. Raises ``EditError``: it is not there as
    it was, or nothing to change."""
    now = read(root, fr.context, data)
    if (now.model, now.seed_raw) != (fr.model, fr.seed_raw):
        raise EditError(MOVED)
    changes, said = [], []
    psd = tuple(now.psd)
    if wanted.name is not None and wanted.name.strip() != now.name.strip():
        # as Rename... names it; none: the name the game gives it shows
        named = clean_name(wanted.name, NAME_LIMITS["freighter"]) if wanted.name.strip() else ""
        changes.append(_set(root, psd, "PlayerFreighterName", named))
        said.append(f"the name '{named}'" if named else "no name of its own")
    base = now
    asked = []
    if wanted.cls is not None and wanted.cls != now.cls:
        why = class_why(now, data)
        if why:
            raise EditError(f"Its class cannot be changed: {why}.")
        base = as_chosen(now, wanted, data)
        if not base.stats:
            raise EditError(f"The game data has no class {wanted.cls} stats for a freighter.")
        changes += _class_changes(root, now, base, wanted)
        said.append(f"class {wanted.cls}")
        asked += notes(now, wanted, data)
    typed = {s.sid: float(wanted.stats[s.sid]) for s in base.stats
             if s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value}
    if base is now:
        changes += _stat_changes(root, now, typed)
    else:                               # the class's lists, each stat typed laid in
        changes = _laid_in(changes, typed)
    said += [f"{s.words.lower()} {_number(typed[s.sid])}" for s in base.stats if s.sid in typed]
    if not changes:
        raise EditError("Nothing was changed.")
    wide = outside(base, wanted.stats)
    low = below_roll(base, wanted.stats, floors(now, base.cls, data))
    if wide:
        asked.append("; ".join(wide) + f": the range the game rolls for "
                                       f"{_a(base.cls + '-class freighter')} (a value above "
                                       "it is kept)")
    if low:
        asked.append("; ".join(low) + ": the game raises it to that when it loads the save")
    ask = ""
    if base is not now or typed:        # the action first (not "Put it in?")
        ask = (f"{question(now, wanted)} {UNTESTED}"
               + "".join(f" {a[:1].upper()}{a[1:]}." for a in asked))
    label = f"'{now.name or shown}'" if (now.name or shown) else "the freighter"
    return Edit(f"edit freighter {label}: " + ", ".join(said), tuple(changes), ask)


def question(fr: Freighter, wanted: Wanted) -> str:
    """The question's first line: the action asked (it leads with the action)."""
    if wanted.cls is not None and wanted.cls != fr.cls:
        return f"Make it {wanted.cls} class?"
    return "Set these stats?"


def action(fr: Freighter, wanted: Wanted) -> str:
    """The question's yes button: the action (not "Edit freighter")."""
    if wanted.cls is not None and wanted.cls != fr.cls:
        return f"Make it {wanted.cls} class"
    return "Set these stats" if wanted.stats else "Change the freighter"


def _class_changes(root: dict, now: Freighter, base: Freighter, wanted: Wanted) -> list:
    """The class on all three inventories, the same stats on all three (rows in the
    table's order); its slots and supercharged slots as they are."""
    psd = tuple(now.psd)
    node = _node(root, psd)
    rows = [{"BaseStatID": f"^{s.sid}", "Value": s.value} for s in base.stats]
    changes = []
    for f in FIELDS:
        if not isinstance(api.get(node, f), dict):
            continue
        changes.append(api.Replace(psd + (f, "Class"),
                                   api.dumps_named({"InventoryClass": wanted.cls})))
        changes.append(api.Replace(psd + (f, "BaseStatValues"), api.dumps_named(rows)))
    return changes


def _laid_in(changes: list, typed: dict) -> list:
    """``changes`` with each stat typed laid into the class's ``BaseStatValues`` lists."""
    if not typed:
        return changes
    out = []
    for change in changes:
        if isinstance(change, api.Replace) and change.where[-1] == "BaseStatValues":
            rows = json.loads(change.raw)
            for row in rows:
                sid = str(api.get(row, "BaseStatID") or "").lstrip("^")
                if sid in typed and isinstance(row, dict):
                    row[_key(row, "Value")] = typed[sid]
            change = api.Replace(change.where, api.dumps(rows))
        out.append(change)
    return out


def _key(obj: dict, name: str) -> str:
    return name if name in obj else next(iter(json.loads(api.dumps_named({name: 0}))))


def _stat_changes(root: dict, now: Freighter, typed: dict) -> list:
    """Each stat typed, in all three inventories: its row's value, or the row added at the end
    of a list that lacks it (the game appends a missing one too)."""
    if not typed:
        return []
    psd = tuple(now.psd)
    node = _node(root, psd)
    out = []
    for f in FIELDS:
        inv = api.get(node, f)
        if not isinstance(inv, dict):
            continue
        rows = api.items(inv, "BaseStatValues")
        ids = [str(api.get(row, "BaseStatID") or "").lstrip("^") for row in rows]
        missing = [sid for sid in typed if sid not in ids]
        if not missing:
            out += [api.Replace(psd + (f, "BaseStatValues", i, "Value"), api.dumps(typed[sid]))
                    for i, (sid, row) in enumerate(zip(ids, rows))
                    if sid in typed and _float(api.get(row, "Value")) != typed[sid]]
            continue
        whole = [api.dumps(dict(row, **{_key(row, "Value"): typed[sid]})
                           if sid in typed and isinstance(row, dict) else row)
                 for sid, row in zip(ids, rows)]
        whole += [api.dumps_named({"BaseStatID": f"^{sid}", "Value": typed[sid]})
                  for sid in missing]
        out.append(api.Replace(psd + (f, "BaseStatValues"), b"[" + b",".join(whole) + b"]"))
    return out
