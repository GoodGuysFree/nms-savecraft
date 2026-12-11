"""A frigate's traits, stats, crew and repair (the game's own rules, re-checked for 7.16).

- ``Stats`` in the save already holds every trait's value: the game adds a trait's
  ``StatAlteration`` to ``Stats[its FrigateStatType]`` when the trait goes on and takes it off
  when it comes off, and loads ``Stats`` as saved. A trait change moves ``Stats`` by the
  difference. Any number is kept; only its effect is bounded (each stat -10 to 50, but the
  fuel capacity; an expedition's sum -10 to 150).
- ``InventoryClass`` is recomputed on load from the traits up to the first empty slot:
  clamp(beneficial - negative - 2, 0, 3), C B A S (kept as saved only for a fed living
  frigate, whose forced trait seed is set); Savecraft writes the same value.
- The game never gives one trait twice, keeps the list packed from the first slot, and the
  first is the class's own (its primary). Normandy, DeepSpace, GhostShip and Swarm frigates
  have fixed traits.
- The crew's race is cosmetic (the captain's name, title and look); the game ignores it for
  Normandy, DeepSpace, DeepSpaceCommon and GhostShip. ``DamageTaken`` is a mask of damaged
  hull points; 0 repairs the frigate.

The numbers come from the game data's ``rules.frigates`` (nmsdata 1.25.0); a set from before it
uses built-in values (:data:`FALLBACK`). No Tk here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from nms_save_vault.core import api

from .edits import Edit, EditError, find
from .gamedata import GameData, GameDataError

#: ``GcFrigateStatType``, the order of ``Stats`` (the game data gives it from 1.25.0).
STATS = ("Combat", "Exploration", "Mining", "Diplomatic", "FuelBurnRate", "FuelCapacity",
         "Speed", "ExtraLoot", "Repair", "Invulnerable", "Stealth")
#: ``GcFrigateTraitStrength``.
STRENGTHS = ("NegativeLarge", "NegativeMedium", "NegativeSmall", "TertiarySmall",
             "TertiaryMedium", "TertiaryLarge", "SecondarySmall", "SecondaryMedium",
             "SecondaryLarge", "Primary")
_EXPEDITION = (-6, -4, -2, 1, 2, 3, 2, 4, 6, 15)
_SPECIAL = (0, 0, 0, 1, 1, 1, 0, 0, 0, 0)
#: ``GcFleetGlobals.FrigateTraitStrengths[stat].StatAlteration[strength]`` (build 26540391).
VALUES = {"Combat": _EXPEDITION, "Exploration": _EXPEDITION, "Mining": _EXPEDITION,
          "Diplomatic": _EXPEDITION, "FuelBurnRate": (4, 2, 1, 0, 0, 0, 0, 0, 0, 0),
          "FuelCapacity": (0, 0, 0, 2, 4, 6, 3, 6, 9, 15),
          "Speed": (0, 0, 0, 1, 2, 3, 1, 2, 3, 10), "ExtraLoot": _SPECIAL, "Repair": _SPECIAL,
          "Invulnerable": _SPECIAL, "Stealth": _SPECIAL}
#: What each stat does, as a label shows it, and the sign it is shown with: the game shows
#: Speed and FuelCapacity as a cut (``StatDisplaysPositive`` false: expedition time, fuel
#: cost). Savecraft's own words: the game's texts are templates ("%AMOUNT%% ..."), and the
#: game data has none of some.
SHOWN = {"Combat": ("combat", 1), "Exploration": ("exploration", 1), "Mining": ("industry", 1),
         "Diplomatic": ("trade", 1), "FuelBurnRate": ("fuel used", 1),
         "FuelCapacity": ("fleet fuel cost", -1), "Speed": ("expedition time", -1),
         "ExtraLoot": ("loot", 1), "Repair": ("repairs", 1), "Invulnerable": ("damage taken", -1),
         "Stealth": ("stealth", 1)}
FIXED = ("Normandy", "DeepSpace", "GhostShip", "Swarm")
CLASSES = "CBAS"
SLOTS = 5
#: The races of ``GcAlienRace``, in its order (the save's ``Race``).
RACES = ("Traders", "Warriors", "Explorers", "Robots", "Atlas", "Diplomats", "Exotics", "None",
         "Builders")
#: A stat the save may hold: a 32-bit number.
INT32 = (-(1 << 31), (1 << 31) - 1)


@dataclass(frozen=True)
class Rules:
    """What the game does with a frigate's numbers, from the game data."""
    stats: tuple[str, ...]
    strengths: tuple[str, ...]
    values: dict                            # stat -> its value per strength
    bounds: tuple[int, int]                 # each stat's effect
    expedition: tuple[int, int]             # an expedition's summed stat
    unclamped: frozenset                    # stats used as they are (FuelCapacity)
    good_from: int                          # a strength from this one on counts +1 in the class
    formula: tuple[int, int, int]           # the class formula's offset, min, max
    max_traits: int
    name_bytes: int                         # the longest CustomName the game keeps
    name_ignored: frozenset                 # classes whose CustomName the game drops
    race_ignored: frozenset                 # classes whose Race the game takes as None
    races: tuple[str, ...]                  # GcAlienRace
    safe_races: tuple[str, ...]             # the races to offer
    displays_positive: dict = field(default_factory=dict)
    stat_text: dict = field(default_factory=dict)       # stat -> its label's text id
    race_terms: dict = field(default_factory=dict)      # race -> the captain term's text id
    damage_bits: int = 8
    fixed: frozenset = frozenset(FIXED)     # classes whose traits the game fixes


#: Built-in values, for a game-data set from before ``rules.frigates``.
FALLBACK = Rules(STATS, STRENGTHS, VALUES, (-10, 50), (-10, 150), frozenset({"FuelCapacity"}),
                 3, (2, 0, 3), SLOTS, 31, frozenset({"Normandy"}),
                 frozenset({"Normandy", "DeepSpace", "DeepSpaceCommon", "GhostShip"}), RACES,
                 ("Traders", "Warriors", "Explorers"),
                 {"FuelCapacity": False, "Speed": False})


def _pair(value: object, fallback: tuple[int, int]) -> tuple[int, int]:
    if isinstance(value, list) and len(value) == 2 and all(
            isinstance(v, int) and not isinstance(v, bool) for v in value):
        return value[0], value[1]
    return fallback


def rules(data: GameData | None) -> Rules:
    """The frigate rules of the game data ``data`` (``rules.frigates``, nmsdata 1.25.0), else
    :data:`FALLBACK`."""
    if data is None:
        return FALLBACK
    try:
        table = data.table("rules.frigates")
    except GameDataError:
        return FALLBACK
    g = table.get("globals") if isinstance(table, dict) else None
    if not isinstance(g, dict):
        return FALLBACK
    try:
        stats = tuple(str(s) for s in g["stat_types"])
        strengths = tuple(str(s) for s in g["strengths"])
        values = {s: tuple(int(v) for v in g["stat_alteration"][s]) for s in stats}
        bounds = g.get("stat_bounds") or {}
        formula = g.get("class_formula") or {}
        classes = {k.split(".", 1)[1]: v for k, v in table.items()
                   if k.startswith("class.") and isinstance(v, dict)}
        races = {k.split(".", 1)[1]: v for k, v in table.items()
                 if k.startswith("race.") and isinstance(v, dict)}
        fixed = frozenset(c for c, v in classes.items()
                          if v.get("fixed_traits") or not v.get("primary_traits"))
        return Rules(
            stats, strengths, values, _pair(bounds.get("frigate"), FALLBACK.bounds),
            _pair(bounds.get("expedition"), FALLBACK.expedition),
            frozenset(bounds.get("unclamped") or FALLBACK.unclamped),
            strengths.index(g["beneficial_min_strength"]),
            (int(formula.get("offset", 2)), int(formula.get("min", 0)),
             int(formula.get("max", 3))),
            int(g.get("max_traits") or SLOTS), int(g.get("name_max_bytes") or 31),
            frozenset(g.get("name_ignored_classes") or ()),
            frozenset(g.get("race_ignored_classes") or ()),
            tuple(str(r) for r in g.get("races") or RACES),
            tuple(str(r) for r in g.get("safe_races") or ()),
            dict(g.get("stat_displays_positive") or {}), dict(g.get("stat_text_ids") or {}),
            {r: str(v.get("captain_term_id") or "") for r, v in races.items()},
            int(g.get("damage_mask_bits") or 8), fixed or frozenset(FIXED))
    except (KeyError, TypeError, ValueError, IndexError):
        return FALLBACK


@dataclass(frozen=True)
class Trait:
    id: str
    name_id: str
    stat: str
    strength: str
    beneficial: bool
    offered: dict
    value: int = 0                      # what it adds to Stats[stat]


@dataclass(frozen=True)
class Now:
    """A frigate's traits as its save holds them, and the ones it may be given."""
    cls: str
    traits: tuple[Trait, ...]
    choices: tuple[Trait, ...]


def known(data: GameData) -> dict[str, Trait]:
    """Every frigate trait the game data names, by id: the ``trait.*`` records of
    ``rules.frigates``, else ``assets.frigate_traits`` with the built-in values."""
    r = rules(data)
    try:
        table = data.table("rules.frigates")
    except GameDataError:
        table = {}
    out = {}
    for key, rec in (table.items() if isinstance(table, dict) else ()):
        if not key.startswith("trait.") or not isinstance(rec, dict):
            continue
        try:
            tid = key.split(".", 1)[1]
            out[tid] = Trait(tid, str(rec.get("name_id") or ""), str(rec["stat"]),
                             str(rec["strength"]), bool(rec["beneficial"]),
                             dict(rec.get("weights") or {}), int(rec["value"]))
        except (KeyError, TypeError, ValueError):
            continue
    if out:
        return out
    try:
        records = data.table("assets.frigate_traits")
    except GameDataError:
        records = {}
    for tid, rec in records.items():
        game = rec.get("game") if isinstance(rec, dict) else None
        if not isinstance(game, dict) or game.get("FrigateStatType") not in r.values \
                or game.get("Strength") not in r.strengths:
            continue
        offered = game.get("ChanceOfBeingOffered")
        at = r.strengths.index(game["Strength"])
        out[tid] = Trait(tid, str(game.get("DisplayName") or ""), game["FrigateStatType"],
                         game["Strength"], at >= r.good_from,
                         offered if isinstance(offered, dict) else {},
                         r.values[game["FrigateStatType"]][at])
    return out


def _entry(root: dict, asset: api.Asset) -> tuple[api.Asset, dict]:
    now = find(root, asset)
    node: object = root
    for step in now.where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    ids, stats = api.get(node, "TraitIDs"), api.get(node, "Stats")
    if not (isinstance(ids, list) and all(isinstance(t, str) for t in ids)
            and isinstance(stats, list) and len(stats) == len(STATS)
            and all(isinstance(v, int) and not isinstance(v, bool) for v in stats)):
        raise EditError("This frigate keeps its traits in another shape; they are not changed.")
    return now, node


def _ids(node: dict) -> list[str]:
    """The trait ids of every slot the game loads (also after an empty one: its loader fills
    each of the first five slots), in slot order."""
    return [raw.lstrip("^") for raw in api.get(node, "TraitIDs")[:SLOTS] if raw.lstrip("^")]


def traits_now(root: dict, asset: api.Asset, data: GameData) -> Now:
    """The frigate ``asset``'s traits and what it may be given instead: the traits the game
    offers its class (``ChanceOfBeingOffered`` above 0), the ones it has, never a primary."""
    _now, node = _entry(root, asset)
    cls = str(api.get(node, "FrigateClass", "FrigateClass") or "")
    table = known(data)
    have = []
    for tid in _ids(node):
        if tid not in table:
            raise EditError(f"This frigate has a trait Savecraft does not know ({tid}); its "
                            f"traits are not changed.")
        have.append(table[tid])
    primary = have[0].id if have else ""
    choices = [t for t in table.values() if t.id != primary and t.strength != "Primary"
               and ((t.offered.get(cls) or 0) > 0 or t in have[1:])]
    order = rules(data)
    choices.sort(key=lambda t: (not t.beneficial, _at(order.stats, t.stat),
                                -_at(order.strengths, t.strength), t.id))
    return Now(cls, tuple(have), tuple(choices))


def _at(seq: tuple, value: str) -> int:
    return seq.index(value) if value in seq else len(seq)


def label(trait: Trait, data: GameData) -> str:
    """A trait's name and what it does: "Fierce (+4 combat)", "Swift (-3 expedition time)"."""
    name = data.text(trait.name_id) if trait.name_id else ""
    if not name or name == trait.name_id:
        name = trait.id
    what, sign = SHOWN.get(trait.stat, (trait.stat.lower(), 1))
    shown = trait.value * sign
    return f"{name} ({'+' if shown >= 0 else '-'}{abs(shown)} {what})"


def frigate_class(traits, r: Rules = FALLBACK) -> str:
    """The class the game gives a frigate of these traits (C, B, A, S): clamp(good - bad -
    offset, min, max)."""
    offset, low, high = r.formula
    n = sum(1 if t.beneficial else -1 for t in traits)
    return CLASSES[max(low, min(high, n - offset, len(CLASSES) - 1))]


def _checked_traits(current: Now, wanted: list[str], table: dict, cls: str,
                    fixed: frozenset) -> list[str]:
    """``wanted`` (ids; empty ones closed up) as the game would hold them; EditError for what
    it never holds."""
    if cls in fixed:
        raise EditError("This frigate's traits are fixed by the game (its kind always has "
                        "the same ones); they are not changed.")
    wanted = [t.lstrip("^") for t in wanted if t and t.lstrip("^")]
    if len(wanted) > SLOTS:
        raise EditError("A frigate has at most five traits.")
    if len(set(wanted)) != len(wanted):
        raise EditError("A frigate never has one trait twice.")
    for tid in wanted:
        if tid not in table:
            raise EditError(f"Savecraft does not know the trait {tid}.")
    if not current.traits or not wanted or wanted[0] != current.traits[0].id:
        raise EditError("The first trait is the frigate's own (its class's), and it stays "
                        "first.")
    allowed = {t.id for t in current.choices} | {current.traits[0].id}
    for tid in wanted:
        if tid not in allowed:
            raise EditError(f"The game never gives a {cls} frigate the trait {tid}.")
    return wanted


def _moved(stats: list[int], old, new) -> list[int]:
    """``stats`` with the traits ``old`` taken off and ``new`` put on, as the game does."""
    stats = list(stats)
    for t in old:
        if t.stat in STATS:
            stats[STATS.index(t.stat)] -= t.value
    for t in new:
        if t.stat in STATS:
            stats[STATS.index(t.stat)] += t.value
    return stats


def _label_of(node: dict) -> str:
    name = api.get(node, "CustomName")
    return f"'{name}'" if isinstance(name, str) and name else "the frigate"


def set_traits(root: dict, asset: api.Asset, wanted: list[str], data: GameData) -> Edit:
    """The edit that gives the frigate ``asset`` the traits ``wanted`` (ids; empty ones are
    closed up): ``Stats`` moved by the difference, the class the game gives it, one change."""
    now, node = _entry(root, asset)
    cls = str(api.get(node, "FrigateClass", "FrigateClass") or "")
    r = rules(data)
    if cls in r.fixed:
        raise EditError("This frigate's traits are fixed by the game (its kind always has "
                        "the same ones); they are not changed.")
    current = traits_now(root, asset, data)
    table = known(data)
    wanted = _checked_traits(current, wanted, table, cls, r.fixed)
    if wanted == [t.id for t in current.traits]:
        raise EditError("That frigate has those traits already.")
    new = [table[tid] for tid in wanted]
    stats = _moved(list(api.get(node, "Stats")), current.traits, new)
    ids = [f"^{t}" for t in wanted] + ["^"] * (max(SLOTS, len(api.get(node, "TraitIDs")))
                                               - len(wanted))
    where = tuple(now.where)
    return Edit(f"set the traits of frigate {_label_of(node)}", (
        api.Replace(where + ("TraitIDs",), api.dumps(ids)),
        api.Replace(where + ("Stats",), api.dumps(stats)),
        api.Replace(where + ("InventoryClass", "InventoryClass"),
                    api.dumps(frigate_class(new, r))),
    ))


# --- the frigate editor ------------------------------------------------------------------------

#: What Edit frigate... asks before its change is held (it says: untested in game).
EDIT_ASK = ("Untested in game: these changes follow what the game's code does, but nobody "
            "has tried an edited frigate in play yet.")


@dataclass(frozen=True)
class Frigate:
    """One frigate as its save holds it, for the editor."""
    asset: api.Asset
    name: str
    cls: str                            # its FrigateClass
    race: str
    stats: tuple[int, ...]
    traits: tuple[Trait, ...] | None    # None: one Savecraft does not know (not changed here)
    choices: tuple[Trait, ...]
    damage: int                         # damaged hull points (DamageTaken's mask)
    on_expedition: bool
    forced: bool                        # a fed living frigate: the game keeps its class letter
    saved_class: str                    # InventoryClass as saved

    @property
    def where(self) -> tuple:
        return tuple(self.asset.where)


@dataclass(frozen=True)
class Wanted:
    """What the editor chose."""
    name: str
    traits: tuple[str, ...]             # ids, slot order
    stats: tuple[int, ...]
    race: str
    repair: bool = False


def _expedition_indices(psd: object) -> set:
    """The frigate indices every expedition of ``psd`` keeps (on one now)."""
    out = set()
    for trip in api.items(psd, "FleetExpeditions"):
        for name in ("ActiveFrigateIndices", "AllFrigateIndices", "DamagedFrigateIndices",
                     "DestroyedFrigateIndices"):
            out |= {v for v in api.items(trip, name)
                    if isinstance(v, int) and not isinstance(v, bool)}
    return out


def _forced(node: dict) -> bool:
    seed = api.get(node, "ForcedTraitsSeed")
    if not (isinstance(seed, list) and len(seed) == 2 and seed[0] is True):
        return False
    try:
        return int(str(seed[1]), 0) != 0
    except ValueError:
        return False


def read(root: dict, asset: api.Asset, data: GameData | None) -> Frigate:
    """The frigate ``asset`` as the save ``root`` holds it now."""
    now, node = _entry(root, asset)
    r = rules(data)
    cls = str(api.get(node, "FrigateClass", "FrigateClass") or "")
    try:
        traits = traits_now(root, asset, data) if data is not None else None
    except EditError:
        traits = None
    psd: object = root
    for step in now.where[:-2]:
        psd = api.get(psd, step) if isinstance(step, str) else psd[step]
    damage = api.get(node, "DamageTaken")
    damage = damage & ((1 << r.damage_bits) - 1) if isinstance(damage, int) \
        and not isinstance(damage, bool) else 0
    name = api.get(node, "CustomName")
    return Frigate(now, name if isinstance(name, str) else "", cls,
                   str(api.get(node, "Race", "AlienRace") or ""),
                   tuple(api.get(node, "Stats")),
                   traits.traits if traits is not None else None,
                   traits.choices if traits is not None else (), bin(damage).count("1"),
                   now.index in _expedition_indices(psd), _forced(node),
                   str(api.get(node, "InventoryClass", "InventoryClass") or ""))


def race_why(f: Frigate, r: Rules) -> str:
    """Why the crew's race is not changed here ("" when it is)."""
    if f.cls in r.race_ignored:
        return "the game takes no race for this kind of frigate"
    return "" if r.safe_races else "the game data does not say which races are safe"


def name_why(f: Frigate, r: Rules) -> str:
    return "the game always shows this frigate's own fixed name" if f.cls in r.name_ignored \
        else ""


def traits_why(f: Frigate, r: Rules) -> str:
    if f.cls in r.fixed:
        return "its kind always has the same traits"
    if f.traits is None:
        return "it has a trait Savecraft does not know, or the game data has none"
    return ""


def repair_why(f: Frigate) -> str:
    if f.on_expedition:
        return "it is on an expedition"
    return "" if f.damage else "it is not damaged"


def outside(stat: str, value: int, r: Rules) -> bool:
    """Whether the game uses less of ``value`` than it is (past its bounds; FuelCapacity has
    none above, and below 0 it adds cost)."""
    if stat in r.unclamped:
        return value < 0
    low, high = r.bounds
    return not low <= value <= high


def class_of(f: Frigate, traits, r: Rules) -> str:
    """The class letter the game gives it on load: by the formula, or kept for a fed living
    frigate."""
    return f.saved_class if f.forced and f.saved_class else frigate_class(traits, r)


def changed(f: Frigate, w: Wanted) -> bool:
    have = tuple(t.id for t in f.traits) if f.traits is not None else w.traits
    return (w.name.strip() != f.name.strip() or w.traits != have or tuple(w.stats) != f.stats
            or (w.race != f.race) or w.repair)


def edit(root: dict, f: Frigate, w: Wanted, data: GameData | None) -> Edit:
    """One change of everything ``w`` chose for the frigate ``f``: its name, its
    traits (the class letter the game gives them), its stats as typed, its crew's race, a
    repair. Asks first: untested in game, and what the game uses less of."""
    now, node = _entry(root, f.asset)
    r = rules(data)
    where = tuple(now.where)
    current = read(root, f.asset, data)
    changes, said = [], []
    name = w.name.strip()
    if name != current.name.strip():
        if name_why(current, r):
            raise EditError(f"This frigate's name is not changed: {name_why(current, r)}.")
        if len(name) > 42 or len(name.encode("utf-8", "surrogatepass")) > r.name_bytes:
            raise EditError(f"A frigate's name can be at most {r.name_bytes} characters long "
                            f"(fewer with accents or other letters beyond plain English).")
        if any(ord(ch) < 32 for ch in name):
            raise EditError("A name cannot hold control characters.")
        changes.append(api.Replace(where + ("CustomName",), api.dumps(name)))
    stats = [int(v) for v in w.stats]
    if len(stats) != len(STATS) or not all(INT32[0] <= v <= INT32[1] for v in stats):
        raise EditError("Each stat is a whole number the save can hold.")
    have = tuple(t.id for t in current.traits) if current.traits is not None else None
    traits = current.traits or ()
    if have is not None and tuple(w.traits) != have:
        table = known(data) if data is not None else {}
        wanted = _checked_traits(Now(current.cls, current.traits, current.choices),
                                 list(w.traits), table, current.cls, r.fixed)
        traits = tuple(table[t] for t in wanted)
        ids = [f"^{t}" for t in wanted] + ["^"] * (max(SLOTS, len(api.get(node, "TraitIDs")))
                                                   - len(wanted))
        changes.append(api.Replace(where + ("TraitIDs",), api.dumps(ids)))
        letter = class_of(current, traits, r)
        if letter != current.saved_class:
            changes.append(api.Replace(where + ("InventoryClass", "InventoryClass"),
                                       api.dumps(letter)))
    if tuple(stats) != current.stats:
        speed = STATS.index("Speed")
        if current.on_expedition and stats[speed] != current.stats[speed]:
            raise EditError("Its Speed is not changed while it is on an expedition: the "
                            "expedition keeps the speed it set out with.")
        changes.append(api.Replace(where + ("Stats",), api.dumps(stats)))
        past = [stat_words(s, r, data) for s, v, old in zip(STATS, stats, current.stats)
                if v != old and outside(s, v, r)]
        if past:
            low, high = r.bounds
            said.append(f"Outside what the game uses (each stat {low} to {high}; "
                        f"{', '.join(stat_words(s, r, data) for s in sorted(r.unclamped))} 0 "
                        f"or more): {', '.join(past)}. The save keeps the number, and the game "
                        f"counts it only up to that.")
    if w.race != current.race:
        why = race_why(current, r) or ("" if w.race in r.safe_races else
                                       "the game gives frigates' crews no such race")
        if why:
            raise EditError(f"The crew's race is not changed: {why}.")
        changes.append(api.Replace(where + ("Race", "AlienRace"), api.dumps(w.race)))
    if w.repair:
        why = repair_why(current)
        if why:
            raise EditError(f"It is not repaired: {why}.")
        changes.append(api.Replace(where + ("DamageTaken",), api.dumps(0)))
    if not changes:
        raise EditError("Nothing about the frigate was changed.")
    # the action first, then what follows
    ask = "\n\n".join(["Change the frigate?", EDIT_ASK, *said])
    return Edit(f"edit frigate {_label_of(node)}", tuple(changes), ask=ask)


_TOKEN = re.compile(r"%[A-Za-z0-9_]+%")


def stat_words(stat: str, r: Rules, data: GameData | None) -> str:
    """A stat's label: the game's where it names an amount ("%AMOUNT% Combat" is "Combat"),
    else Savecraft's own (the game's others say what a trait does: "Silent Running Capability
    Enabled")."""
    text_id = r.stat_text.get(stat)
    shown = data.text(text_id) if data is not None and text_id else ""
    if shown and shown != text_id and "%AMOUNT%" in shown:
        words = " ".join(_TOKEN.sub(" ", shown).split()).strip(" %:,")
        if words:
            return words
    words = SHOWN.get(stat, (stat, 1))[0]
    return words[:1].upper() + words[1:]
