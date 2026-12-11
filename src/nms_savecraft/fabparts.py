"""A Fabricator-built ship's parts (swap the parts of a built ship in
Edit ship...). The game data's ``rules.fabricator_parts`` (nmsdata 1.27.0)
lists each Fabricator type's slots and the parts each takes: the groups a part holds, the groups
the Fabricator writes (``written``: a part with rule Any writes only its first), the class it
sets, heavy hover, and whether the game sells it at all. A built ship's parts are its look
entry's ``DescriptorGroups``; the game gives it the highest class among its parts (the core's).
Changing them changes neither its seed, nor its stats, nor its slots. No Tk here.
"""
from __future__ import annotations

from dataclasses import dataclass

from .gamedata import GameDataError

TABLE = "rules.fabricator_parts"
#: The ship editor's words for each slot (the game's labels are not in its text tables).
SLOT_WORDS = {"COCKPIT": "Cockpit", "COCKPI": "Cockpit", "COCK": "Cockpit", "BODY": "Cockpit",
              "CORE": "Reactor core", "ENGINES": "Engines", "ENGINE": "Engines",
              "WINGS": "Wings", "L_WING": "Left wing", "R_WING": "Right wing", "SAIL": "Sail",
              "HULL": "Hull", "WING": "Wings"}
CLASSES = ("C", "B", "A", "S")
#: Why a part is marked: the game never sells it (DROPS_WINGCDD), it flies heavy-hover.
NEVER_OFFERED = "the game never offers this part"
HEAVY_HOVER = "heavy hover"


@dataclass(frozen=True)
class Part:
    item: str
    groups: tuple               # what it holds (what the scrap reads back)
    written: tuple              # what the Fabricator writes into DescriptorGroups
    rule: str                   # All / Any
    sets_class: str | None
    heavy_hover: bool
    product: bool


@dataclass(frozen=True)
class Slot:
    slot: str
    words: str
    core: bool
    parts: tuple


def _words(slot: str) -> str:
    tail = slot.split("_", 1)[1] if "_" in slot else slot
    for key in (tail, tail.split("_")[-1]):
        if key in SLOT_WORDS:
            return SLOT_WORDS[key]
    return tail.replace("_", " ").title()


#: Types whose parts are offered although the game's own Fabricator does not build them: the
#: Shuttle has a full parts config (cockpit, reactor core, hull, wings) that the game keeps
#: switched off; its groups are applied to a Shuttle like any other type's.
ALSO_OFFERED = ("Shuttle",)


def slots_of(data, kind_type: str | None) -> list[Slot]:
    """The Fabricator slots of the ship type ``kind_type`` (Fighter, Dropship...), in the
    game's order; [] when the game data has none or the type's config is off (the Shuttle's
    is, but it is offered all the same: ``ALSO_OFFERED``)."""
    if data is None or not kind_type:
        return []
    try:
        table = data.table(TABLE)
    except GameDataError:
        return []
    out = []
    for key, rec in table.items():
        if not isinstance(rec, dict) or rec.get("type") != kind_type or not (
                rec.get("enabled") or kind_type in ALSO_OFFERED):
            continue
        parts = tuple(Part(str(p.get("item")), tuple(p.get("groups") or ()),
                           tuple(p.get("written") or ()), str(p.get("salvage_rule") or "All"),
                           p.get("sets_class") if p.get("sets_class") in CLASSES else None,
                           bool(p.get("heavy_hover")), p.get("product") is not False)
                      for p in rec.get("parts") or () if isinstance(p, dict) and p.get("item"))
        if parts:
            slot = str(rec.get("slot") or key.split("|", 1)[-1])
            out.append((rec.get("index", 0), Slot(slot, _words(slot), bool(rec.get("core")),
                                                  parts)))
    return [s for _i, s in sorted(out, key=lambda x: x[0] if isinstance(x[0], int) else 0)]


def _plain(group: str) -> str:
    return str(group).lstrip("^").upper()


def chosen_from(slots: list[Slot], groups, cls: str | None) -> dict[str, str]:
    """Each slot's part as the ship holds it: the part whose groups it holds (rule All: all of
    them, Any: one), as the game's scrap reads them back; the core the one of
    its class. A slot none fits is left out."""
    held = {_plain(g) for g in groups}
    out = {}
    for s in slots:
        for p in s.parts:
            if s.core:
                fits = p.sets_class == cls
            elif not p.groups:
                fits = False
            elif p.rule == "Any":
                fits = any(_plain(g) in held for g in p.groups)
            else:
                fits = all(_plain(g) in held for g in p.groups)
            if fits:
                out[s.slot] = p.item
                break
    return out


def part(slots: list[Slot], slot: str, item: str) -> Part | None:
    s = next((s for s in slots if s.slot == slot), None)
    return next((p for p in s.parts if p.item == item), None) if s is not None else None


def missing(slots: list[Slot], chosen: dict) -> list[str]:
    """The slots with no part chosen (the game assembles only with every slot filled)."""
    return [s.words for s in slots if part(slots, s.slot, chosen.get(s.slot, "")) is None]


def written(slots: list[Slot], chosen: dict) -> list[str]:
    """The DescriptorGroups the Fabricator writes for ``chosen`` (slot -> item), in slot order,
    with their ``^``."""
    out = []
    for s in slots:
        p = part(slots, s.slot, chosen.get(s.slot, ""))
        if p is not None:
            out += [f"^{g}" for g in p.written]
    return out


def implied_class(slots: list[Slot], chosen: dict) -> str | None:
    """The class the game gives these parts: the highest a part sets."""
    found = [p.sets_class for s in slots
             for p in [part(slots, s.slot, chosen.get(s.slot, ""))] if p and p.sets_class]
    return max(found, key=CLASSES.index) if found else None


def marks(p: Part) -> list[str]:
    """What a part's entry says beside its name."""
    out = []
    if not p.product:
        out.append(NEVER_OFFERED)
    if p.heavy_hover:
        out.append(HEAVY_HOVER)
    return out


def _item(data, p: Part):
    """The part's record in items.customisation (where the Fabricator's parts are)."""
    if data is None:
        return None
    try:
        return data._record("items.customisation", p.item, None)
    except (GameDataError, ValueError, KeyError, TypeError, AttributeError):
        return None


def name_of(data, p: Part) -> str:
    """A part's name as the game shows it (items.customisation), else its id."""
    name = getattr(_item(data, p), "name", "")
    if not name or name == p.item:
        return p.item
    return name.title() if name.isupper() else name


def icon_of(data, p: Part):
    """A part's icon (items.customisation), None when the data has none."""
    return getattr(_item(data, p), "icon", None)


# --- a seed-built ship made a Fabricator ship, a new one fabricated (a ship in
# a slot turned into a Fabricator ship, or a new one with random parts to start from) ---------

def random_parts(slots: list[Slot], cls: str | None = None, rng=None,
                 keep: dict | None = None) -> dict[str, str]:
    """A part in every slot, each picked at random among those the game offers; the core the
    one of ``cls`` when given (its class stays), and the slots in ``keep`` as they are."""
    import random
    rng = rng or random.Random()
    keep = keep or {}
    out = {}
    for s in slots:
        if s.slot in keep and part(slots, s.slot, keep[s.slot]) is not None:
            out[s.slot] = keep[s.slot]
            continue
        offered = [p for p in s.parts if p.product] or list(s.parts)
        if s.core and cls in CLASSES:
            offered = [p for p in offered if p.sets_class == cls] or offered
        out[s.slot] = rng.choice(offered).item
    return out


def look_parts(data, slots: list[Slot], model: str, seed: int | None) -> dict[str, str]:
    """The parts that look like what the seed shows on ``model``: for each slot the part whose
    groups (as the game's customisation table expands them) are all among the parts the seed
    turns on, the one covering most of them (a part the game offers first). Cheap: the picture
    set's own tables, no drawing. A slot none fits is left out; {} without the pictures."""
    from . import pictures
    from .pictures import descriptor
    held = pictures._set(data)
    if held is None or seed is None:
        return {}
    pics = held[0]
    try:
        table = pics.custom_data().get("groups", {}) or {}
        shown = {descriptor.normalise(i).upper() for i in pics.ids((model or "").upper(), seed)}
    except Exception:  # noqa: BLE001 - a start only; random parts take over
        return {}
    out = {}
    for s in slots:
        if s.core:
            continue
        best = None
        for p in s.parts:
            ids = [descriptor.normalise(x).upper() for g in p.written
                   for x in table.get(str(g).lstrip("^"), [])]
            if ids and all(x in shown for x in ids):
                key = (p.product, len(ids))
                if best is None or key > best[0]:
                    best = (key, p.item)
        if best is not None:
            out[s.slot] = best[1]
    return out


def start_parts(data, slots: list[Slot], model: str, seed: int | None, cls: str | None,
                rng=None) -> tuple[dict[str, str], list[str]]:
    """The parts a seed-built ship starts from when it is made a Fabricator ship: those its
    look shows (:func:`look_parts`), the rest random, the core of its own class. Also the words
    of the slots that took a random part."""
    matched = look_parts(data, slots, model, seed)
    chosen = random_parts(slots, cls, rng, keep=matched)
    return chosen, [s.words for s in slots if not s.core and s.slot not in matched]
