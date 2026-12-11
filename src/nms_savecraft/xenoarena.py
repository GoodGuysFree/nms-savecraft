"""A companion's Xeno Arena classes (from a beta tester: "Companions, Xeno Classes"; the
first step of the companion editor, in an editor window).

The game data's ``rules.pet_battle`` (nmsdata 1.25.0, section 10.19): a companion has three
classes, C, B, A or S, for Health, Agility and Combat, and a main letter from their sum. The
save holds them only when they are set (``PetBattlerUseCoreStatClassOverrides`` true, the three in
``PetBattlerCoreStatClassOverrides``); otherwise the game rolls them from the companion's
``SpeciesSeed`` and ``GenusSeed`` each time, the same for every companion of its species.
Every value of the roll (weights, thresholds, salts, the hash) comes from the game data;
nothing the data gives is written here. Setting them is untested in game.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from nms_save_vault.core import api

from . import edits
from .edits import Edit, EditError, find
from .gamedata import GameDataError, plain
from .xxh3 import xxh3_64

TABLE = "rules.pet_battle"
FLAG = "PetBattlerUseCoreStatClassOverrides"
OVERRIDES = "PetBattlerCoreStatClassOverrides"
LEVELS = "PetBattlerTreatsEaten"
M32 = 0xFFFFFFFF
M64 = (1 << 64) - 1
#: Asked before classes of its own are held (untested in game, so it says so), once a
#: session.
SET_ASK = edits.warning(            # the action first
    "Set its Xeno Arena classes?\n\nUntested in game: the game's code keeps a companion's set "
    "Xeno Arena classes as they are written, and uses them in its panels and in battle, but "
    "nobody has seen it in play yet. Undo on the Changes page takes it back before Apply All "
    "Changes.")


@dataclass(frozen=True)
class Rules:
    """The game data's Xeno Arena rules (``rules.pet_battle`` ``globals``)."""

    slots: tuple[str, ...]                  # "MaxHealth", "Speed", "CombatPotential"
    words: tuple[str, ...]                  # as the game names them: "Health", "Agility", ...
    classes: tuple[str, ...]                # "C", "B", "A", "S"
    weights: tuple[tuple[int, ...], ...]    # per slot, per class
    ranges: tuple[tuple[tuple[float, float], ...], ...]     # per slot, per class: base values
    per_level: tuple[tuple[float, ...], ...]                # per slot, per class
    max_level: int
    multiplier: int                         # the seed mix's
    step: int
    roll: bytes                             # the class roll's string
    salts: tuple[bytes, ...]                # per slot
    window: tuple[int, int]                 # the companion's roll: the classes it may get
    thresholds: tuple[int, ...]             # the main letter's, per class

    def main(self, classes: tuple[int, ...]) -> int:
        """The main letter's class number for ``classes``: the highest whose threshold the
        sum reaches."""
        total = sum(classes)
        return max((k for k, t in enumerate(self.thresholds) if total >= t), default=0)


def rules_of(data) -> Rules | None:
    """The Xeno Arena rules of the game data ``data``; None without it, or when its table
    lacks them (game data from before nmsdata 1.25.0) or holds them in another shape."""
    if data is None:
        return None
    try:
        g = data.table(TABLE).get("globals")
        exe = g["exe"]
        slots = tuple(str(s) for s in g["slots"])
        classes = tuple(str(c) for c in g["classes"])
        words = []
        for slot, text_id in zip(slots, g.get("slot_text_ids") or [None] * len(slots)):
            said = plain(data.text(text_id)).strip() if text_id else ""
            words.append(said.capitalize() if said and said != text_id else slot)
        rules = Rules(
            slots, tuple(words), classes,
            tuple(tuple(int(w) for w in g["class_weights"][s]) for s in slots),
            tuple(tuple((float(lo), float(hi)) for lo, hi in g["class_ranges"][s])
                  for s in slots),
            tuple(tuple(float(v) for v in g["class_per_level"][s]) for s in slots),
            int(g["max_level"]),
            int(str(exe["seed_mix"]["multiplier"]), 0),
            int(exe["step_multiplier"]),
            str(exe["class_roll_string"]).encode("ascii"),
            tuple(bytes.fromhex(s) for s in exe["slot_salts"]),
            (int(exe["companion_roll_window"][0]), int(exe["companion_roll_window"][1])),
            tuple(int(t) for t in exe["main_class_thresholds"]))
    except (GameDataError, AttributeError, KeyError, IndexError, TypeError, ValueError):
        return None
    n = len(classes)
    if not slots or len(rules.salts) != len(slots) or len(rules.thresholds) != n or any(
            len(per) != n for per in (*rules.weights, *rules.ranges, *rules.per_level)) \
            or not 0 <= rules.window[0] <= rules.window[1] < n:
        return None
    return rules


def seed_value(value: object) -> int | None:
    """A ``SpeciesSeed`` or ``GenusSeed`` as a number: the save's ``"0x..."`` text, or a
    number (both are found); None for anything else."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value & M64
    if isinstance(value, str):
        try:
            return int(value, 0) & M64
        except ValueError:
            return None
    return None


def _le32(x: int) -> bytes:
    return (x & M32).to_bytes(4, "little")


def _state(h: int) -> tuple[int, int]:
    lo, hi = h & M32, (h >> 32) & M32
    return (lo or 1), (((lo >> 16) | (lo << 16)) & M32) ^ hi ^ lo


def _step(rules: Rules, h: int) -> int:
    a, b = _state(h)
    return (b + a * rules.step) & M32


def mixed(rules: Rules, species: int, genus: int) -> int:
    """The one 64-bit seed the game makes of the two (the seed mix of the rules)."""
    m = rules.multiplier
    t = ((species ^ genus) * m) & M64
    t ^= t >> 47
    u = ((species ^ t) * m) & M64
    u ^= u >> 47
    return (u * m) & M64


def rolled(rules: Rules, species: int, genus: int) -> tuple[int, ...]:
    """The classes the game rolls for a companion of the seeds ``species`` and ``genus``, as
    class numbers in the order of the rules' slots (Health, Agility, Combat)."""
    v0, v1 = _state(mixed(rules, species, genus))
    c, d = _state(xxh3_64(_le32(v0) + _le32(v1) + rules.roll))
    low, high = rules.window
    out = []
    for slot, salt in enumerate(rules.salts):
        x = _step(rules, xxh3_64(_le32(c) + _le32(d) + salt))
        weights = rules.weights[slot]
        r = ((x * sum(weights[low:high + 1])) >> 32) + 1
        total, picked = 0, high
        for k in range(low, high + 1):
            total += weights[k]
            if total >= r:
                picked = k
                break
        out.append(picked)
    return tuple(out)


@dataclass(frozen=True)
class Pet:
    """A companion as the editor shows it."""

    asset: api.Asset
    where: tuple
    name: str                               # its own name ("" for none)
    species: int | None
    genus: int | None
    set_here: bool                          # the save holds classes of its own
    held: tuple[int, ...] | None            # those classes (class numbers)
    own: tuple[int, ...] | None             # its species' (None: not known)
    levels: tuple[int, ...]

    @property
    def classes(self) -> tuple[int, ...] | None:
        """The classes the game uses for it."""
        return self.held if self.set_here else self.own


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    return node


def read(root: dict, asset: api.Asset, rules: Rules | None) -> Pet:
    """The companion ``asset`` of the decoded save ``root``. Raises ``EditError`` when it is
    not there as the list showed it."""
    now = find(root, asset)
    if now.kind != "companion" or now.index is None:
        raise EditError("Only a companion has Xeno Arena classes here.")
    entry = _node(root, tuple(now.where))
    if not isinstance(entry, dict):
        raise EditError("Savecraft could not find this companion where it expected it.")
    species = seed_value(api.get(entry, "SpeciesSeed"))
    genus = seed_value(api.get(entry, "GenusSeed"))
    held = None
    if rules is not None:
        letters = [api.get(o, "InventoryClass") for o in api.items(entry, OVERRIDES)]
        if len(letters) == len(rules.slots) and all(x in rules.classes for x in letters):
            held = tuple(rules.classes.index(x) for x in letters)
    own = rolled(rules, species, genus) if rules is not None and None not in (species, genus) \
        else None
    levels = tuple(v if isinstance(v, int) and not isinstance(v, bool) else 0
                   for v in api.items(entry, LEVELS))
    name = api.get(entry, edits.NAME_FIELD["companion"])
    return Pet(now, tuple(now.where), name if isinstance(name, str) else "", species, genus,
               api.get(entry, FLAG) is True and held is not None, held, own, levels)


@dataclass(frozen=True)
class Wanted:
    """What the editor chose: the name, and the classes (None: as they are), or its species'
    own again (``own``)."""

    name: str
    classes: tuple[int, ...] | None = None
    own: bool = False


def changes_classes(pet: Pet, wanted: Wanted) -> bool:
    if wanted.own:
        return pet.set_here
    return wanted.classes is not None and (not pet.set_here or wanted.classes != pet.held)


def changed(pet: Pet, wanted: Wanted) -> bool:
    """Whether ``wanted`` changes anything of ``pet``."""
    return wanted.name.strip() != pet.name.strip() or changes_classes(pet, wanted)


def letters(rules: Rules, classes: tuple[int, ...]) -> str:
    """"A/S/A": the classes in the rules' slot order."""
    return "/".join(rules.classes[k] for k in classes)


def _changes(root: dict, where: tuple, fields: dict) -> tuple:
    """``fields`` (readable names and values) given to the record at ``where``: each replaced
    in place, or, when the record lacks one (a companion of a save from before the Xeno
    Arena), the record written again with them all (two members added to one object
    would touch the same bytes)."""
    node = _node(root, where)
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this companion where it expected it.")
    if all(api.get(node, f) is not None for f in fields):
        return tuple(api.Replace(tuple(where) + (f,), api.dumps_named(v))
                     for f, v in fields.items())
    whole = dict(node)
    whole.update(json.loads(api.dumps_named(fields)))   # the save's own names for them
    return (api.Replace(tuple(where), api.dumps(whole)),)


def edit(root: dict, pet: Pet, wanted: Wanted, rules: Rules | None, *, shown: str = "") -> Edit:
    """The edit that gives the companion ``pet`` what ``wanted`` chose, made from the decoded
    save ``root`` as it is now: its name (as Rename... names one; empty: the game's own, its
    species' name), and its classes: the three set and kept, or its
    species' own again (the flag false, the three C, as the game writes them)."""
    now = find(root, pet.asset)
    where = tuple(now.where)
    label = f"'{pet.name or shown}'" if (pet.name or shown) else "a companion"
    fields, said = {}, []
    name = wanted.name.strip()
    if name != pet.name.strip():
        if name:
            name = edits.clean_name(name, edits.NAME_LIMITS["companion"])
        fields[edits.NAME_FIELD["companion"]] = name
        said.append(f"rename companion {label} to '{name}'" if name
                    else f"give companion {label} its species' name again")
        label = f"'{name}'" if name else label
    ask = ""
    if changes_classes(pet, wanted):
        if rules is None:
            raise EditError("The game data has no Xeno Arena rules, so no class is set here.")
        if wanted.own:
            fields[FLAG] = False
            fields[OVERRIDES] = [{"InventoryClass": rules.classes[0]}] * len(rules.slots)
            said.append(f"give companion {label} its species' Xeno Arena classes again")
        else:
            if len(wanted.classes) != len(rules.slots) or not all(
                    0 <= k < len(rules.classes) for k in wanted.classes):
                raise EditError("A companion has one class, C, B, A or S, for each stat.")
            fields[OVERRIDES] = [{"InventoryClass": rules.classes[k]} for k in wanted.classes]
            fields[FLAG] = True
            said.append(f"set companion {label}'s Xeno Arena classes to "
                        f"{letters(rules, wanted.classes)}")
            ask = SET_ASK
    if not fields:
        raise EditError("That changes nothing.")
    changes = _changes(root, where, fields)
    return Edit("; ".join(said), tuple(changes), ask)
