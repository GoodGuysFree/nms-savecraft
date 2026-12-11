"""The look of an Exotic, Living or Sentinel ship, picked part by part, with Savecraft
searching for a seed that has that look.

A save cannot name a part of these models: the look comes from the
seed alone. The game data's ``rules.ship_model_looks`` (nmsdata 1.30.0) holds
each model's descriptor tree, its slots with labels, and a seed for every look (the Exotic's 133
and the Living ship's 1,620); for the Sentinel, whose looks are far too many, the 36 top-level
combinations with up to 16 seeds each, the other parts coming with the seed. Picking a look
writes its seed: the ship stays authenticated, and the seed also brings its colours (unless
its own were chosen), its handling bonuses and the name it shows when it has none. No Tk
here.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .gamedata import GameDataError

TABLE = "rules.ship_model_looks"
NONE = ""                               # a slot whose part shows nothing (a NULL option)
#: What a look's seed brings besides its parts (nmsdata globals.follows_seed).
FOLLOWS = ("The seed also gives it its colours (unless its own were chosen) and its "
           "handling bonuses, and the name it shows when it has none of its own.")
#: The Sentinel's table covers its top-level parts only.
TOP_ONLY = ("The table covers a Sentinel ship's main parts only: its other parts come with "
            "the seed. Another seed with this look gives other ones.")


@dataclass(frozen=True)
class Option:
    value: str                          # the id the seed turns on (normalised), NONE for none
    words: str
    rotating: bool = False


@dataclass(frozen=True)
class Slot:
    slot: str                           # its path in the tree
    parent: str | None
    words: str
    options: tuple                      # Option, in the table's order
    names: dict = field(default_factory=dict, compare=False)    # value -> its node names


@dataclass(frozen=True)
class Look:
    key: str
    seeds: tuple                        # int; one for the Exotic and Living, up to 16 Sentinel
    picks: dict                         # slot -> value, the slots its parts reach


@dataclass(frozen=True)
class Model:
    model: str
    kind: str                           # Royal, Alien, Robot
    slots: tuple                        # Slot, depth first
    looks: tuple                        # Look
    top_only: bool                      # the Sentinel: top-level parts only
    tables: dict = field(default_factory=dict, compare=False)   # the resolver's trees


def _readable(text: str) -> str:
    """A short readable form of a node id or name that has no label yet:
    ``_axWingss_11`` -> ``axwingss 11``."""
    return " ".join(w for w in str(text).replace("_", " ").split()).lower() or "?"


def _norm(desc_id: str) -> str:
    from .pictures import descriptor
    return descriptor.normalise(str(desc_id)).upper()


_CACHE: dict = {}


def model_of(data, model: str | None) -> Model | None:
    """The look table of ``model`` (an Exotic, Living or Sentinel model, matched as the game
    data looks a model up: by its spelling or upper-cased); None when the data has none."""
    if data is None or not model:
        return None
    key = (str(getattr(data, "root", "")), getattr(data, "build", ""), model.upper())
    if key in _CACHE:
        return _CACHE[key]
    try:
        table = data.table(TABLE)
    except (GameDataError, AttributeError, OSError, ValueError):
        table = {}
    rec = next((v for k, v in (table or {}).items()
                if isinstance(k, str) and k.upper() == model.upper()), None)
    found = _build(model, rec) if isinstance(rec, dict) else None
    _CACHE[key] = found
    return found


def _build(model: str, rec: dict) -> Model | None:
    slots = []
    for s in rec.get("slots") or ():
        if not isinstance(s, dict) or not s.get("slot"):
            continue
        options, names = [], {}
        for o in s.get("options") or ():
            if not isinstance(o, dict) or o.get("weight") == "never":
                continue
            value = _norm(o.get("id") or "")
            names.setdefault(value, []).append(str(o.get("name") or ""))
            if any(x.value == value for x in options):
                continue
            words = o.get("label") or _readable(o.get("name") or o.get("id") or "")
            same = sum(1 for x in options if x.words == words or x.words.startswith(words + " ("))
            if same:                    # two parts of one name (two "no top accessory")
                words = f"{words} ({same + 1})"
            options.append(Option(value, words, bool(o.get("rotating"))))
        last = str(s["slot"]).rsplit("/", 1)[-1]
        words = s.get("label") or ("part of " + _readable(last.split("#")[0].split(">")[0]))
        slots.append(Slot(str(s["slot"]), s.get("parent"), words, tuple(options), names))
    top_only = "top_looks" in rec and not rec.get("looks")
    pairs = rec.get("top_looks") if top_only else {k: [v] for k, v in
                                                    (rec.get("looks") or {}).items()}
    looks = []
    for key, seeds in (pairs or {}).items():
        try:
            seeds = tuple(int(str(x), 16) for x in (seeds or ()))
        except ValueError:
            continue
        if seeds:
            looks.append(Look(key, seeds, picks_of(slots, set(key.split(",")), top_only)))
    if not looks:
        return None
    tables = {model.upper(): rec.get("tree") or []}
    tables.update({str(k).upper(): v for k, v in (rec.get("refs") or {}).items()})
    return Model(model, str(rec.get("ship_class") or ""), tuple(slots), tuple(looks), top_only,
                 tables)


def _children(slots: list, slot: Slot, value: str) -> list:
    """The slots under ``slot``'s option(s) with ``value``."""
    heads = [f"{slot.slot}/{n}" for n in slot.names.get(value, ())]
    return [s for s in slots if s.parent == slot.slot
            and any(s.slot.startswith(h) and s.slot[len(h):len(h) + 1] in ("#", ">")
                    for h in heads)]


def picks_of(slots: list, ids: set, top_only: bool = False) -> dict:
    """Each reached slot's part in a look whose ids are ``ids``: the option whose id it holds,
    else none; the slots under it followed (the Sentinel: its top-level slots only)."""
    ids = {i.upper() for i in ids}
    out = {}
    todo = [s for s in slots if s.parent is None]
    while todo:
        s = todo.pop(0)
        value = next((o.value for o in s.options if o.value in ids), NONE)
        out[s.slot] = value
        if not top_only and value:
            todo[:0] = _children(slots, s, value)
    return out


def narrow(m: Model, wanted: dict) -> tuple[list, list]:
    """The pickers as the picks ``wanted`` (slot -> value) allow, in the tree's order: each
    shown slot with the options some look still has after the picks above it, its pick (the
    one wanted when still possible, else the first), and the looks that remain. Only looks the
    table holds can be picked: a later slot never offers a part the earlier picks rule out."""
    left = list(m.looks)
    shown = []
    for s in m.slots:
        having = [lk for lk in left if s.slot in lk.picks]
        if not having:
            continue
        values = {lk.picks[s.slot] for lk in having}
        options = [o for o in s.options if o.value in values]
        if NONE in values and not any(o.value == NONE for o in options):
            options.insert(0, Option(NONE, "none"))
        pick = wanted.get(s.slot)
        if pick not in values:
            pick = options[0].value
        shown.append((s, options, pick))
        left = [lk for lk in left if s.slot not in lk.picks or lk.picks[s.slot] == pick]
    return shown, left


def resolve_ids(m: Model, seed: int | None) -> set:
    """The ids the game turns on for ``seed`` on the model (the resolver over the table's own
    tree, as the picture set draws it)."""
    from .pictures import descriptor
    if seed is None:
        return set()
    try:
        return {str(i).upper() for i in descriptor.resolve(m.tables, m.model.upper(), seed)}
    except (KeyError, TypeError, ValueError, IndexError):
        return set()


def picks_of_seed(m: Model, seed: int | None) -> dict:
    """The picks the ship's own seed shows."""
    return picks_of(list(m.slots), resolve_ids(m, seed), m.top_only)


def found(m: Model, picks: dict) -> Look | None:
    """The look the picks name (narrowed: always one of the table's)."""
    _shown, left = narrow(m, picks)
    return left[0] if left else None
