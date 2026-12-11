"""The ship editor (picture, changeable stats, seed, colours, Use old colours; opened by
double-click on Ship slots, right-click Edit ship, or a button): what a ship's slot holds that
the editor shows and changes, read from a save, and the one edit that holds what was chosen.
The game's own rules (7.16). No Tk here.

- **Seed**: ``ShipOwnership[i].Resource.Seed`` = ``[true, "0x<16 hex>"]``. The look of a ship
  built from its seed, the name an unnamed one shows and its handling follow it; its model,
  class, stats, slots and technology stay. Its name: a renamed ship keeps its stored name;
  otherwise it shows the name the new seed would carry. A name of its own stays; none is stored
  for one without, which shows the new seed's (:func:`seed_name`).
- **Use old colours**: ``ShipUsesLegacyColours[i]`` alone: the seed's other colour set.
  It does nothing once the ship's look entry holds colours, so it is greyed then.
- **Colours**: a ship built from its seed (no ``DescriptorGroups`` in its look entry) gets a
  look entry with colours only, which keeps it authenticated (never a
  ``DescriptorGroups`` id on one): the seed's own 330 colours, the ones chosen changed,
  ``PaletteID`` ``^NULL`` so they stay as chosen. A Fabricator-built ship keeps its parts; its
  Primary, Secondary and Accent are written into the slots the Fabricator writes them to, the
  rest of its colours kept. Corvettes take their colours from their parts.
- **Stats**: the base stats of its three inventories (``BaseStatValues``). The game never
  lowers or clamps one, but raises ``Inventory`` and ``Inventory_TechOnly`` to what the seed
  rolls for the class whenever the ship is spawned (its cargo
  inventory is left as it is). A value outside the class's range, or below the seed's roll, is
  warned about, never refused (any value, with a warning).
"""
from __future__ import annotations

import json
import math
import re as _re
from dataclasses import dataclass, field, replace

from nms_save_vault.core import api

from . import copies, shipcolours, upgrades
from .edits import NAME_LIMITS, Edit, EditError, _set, clean_name, find, psd_path
from .gamedata import GameDataError

#: The inventories a ship keeps its base stats in (the game rolls each from the seed).
STAT_FIELDS = upgrades.FIELDS["ship"]
#: Kept among the base stats, not a stat: the living ship's and the Sentinel ship's marks,
#: which decide what technology survives a load: never shown, never changed.
MARKERS = frozenset({"ALIEN_SHIP", "ROBOT_SHIP"})
#: A base stat as the Assets card names it.
STAT_WORDS = {"SHIP_DAMAGE": "Base damage", "SHIP_SHIELD": "Base shield",
              "SHIP_HYPERDRIVE": "Base hyperdrive", "SHIP_AGILE": "Base maneuverability"}
#: The colour slots of a palette a look reads (ColourAlt; the game reads Alternative4 as 3).
ALTS = ("Primary", "Alternative1", "Alternative2", "Alternative3", "Alternative4")
#: The Fabricator's colours of a ship it built, by the ship's type and its texture option
#: (the game's modularcustomisationdatatable, 7.16): Primary, Secondary and
#: Accent, each the (palette, ColourAlt) it is written to. A Shuttle has no texture option.
_FIGHT = ((("Undercoat", "Primary"), ("Paint", "Primary"), ("Paint", "Alternative3")))
_HAUL = ((("Paint", "Primary"), ("Undercoat", "Primary"), ("Paint", "Alternative3")))
_SAIL = ((("Undercoat", "Primary"), ("Paint", "Primary"), ("SailShip_Sails", "Primary")))
FABRICATOR = {
    ("Fighter", "PANELS"): _FIGHT,
    ("Fighter", "COATING"): (("Undercoat", "Alternative1"), ("Paint", "Primary"),
                             ("Paint", "Alternative3")),
    ("Fighter", "STEALTH"): _FIGHT, ("Fighter", "METALBOLT"): _FIGHT,
    ("Fighter", "SEVENTEEN"): _FIGHT,
    ("Dropship", "PANELS"): _HAUL,
    ("Dropship", "COATING"): (("Paint", "Primary"), ("Undercoat", "Alternative1"),
                              ("Paint", "Alternative3")),
    ("Dropship", "STEALTH"): _HAUL, ("Dropship", "METALBOLT"): _HAUL,
    ("Dropship", "SEVENTEEN"): (("Undercoat", "Primary"), ("Paint", "Primary"),
                                ("Paint", "Alternative3")),
    ("Scientific", "DEFAULT"): (("Undercoat", "Primary"), ("Paint", "Alternative1")),
    ("Scientific", "SHINY"): (("Metal", "Primary"), ("Paint", "Alternative1")),
    ("Shuttle", ""): (("Paint", "Primary"), ("Paint", "Alternative1"), ("Paint", "Alternative2")),
    ("Sail", "COATING"): (("Undercoat", "Alternative1"), ("Paint", "Primary"),
                          ("SailShip_Sails", "Primary")),
    ("Sail", "PANELS"): _SAIL, ("Sail", "STEALTH"): _SAIL, ("Sail", "METALBOLT"): _SAIL,
}
FABRICATOR_WORDS = ("Primary", "Secondary", "Accent")
#: Where the game data carries that table once the export has it (a game update could move
#: the slots unseen):
#: "<ship type>|<texture option>" -> {"slots": [[palette, ColourAlt], ...]} in the order of
#: :data:`FABRICATOR_WORDS`. Until then :data:`FABRICATOR` (7.16) stands.
FABRICATOR_TABLE = "rules.fabricator_colours"
#: How far off a range a value may be and still be in it (the save's float32 roll).
_SLACK = 1e-3

#: Why the editor is not for a corvette (its colours come from its parts, its stats do not
#: follow their table; its seed is the time it was made, which ties its design to it).
CORVETTE = "a corvette is built from its parts"


@dataclass(frozen=True)
class Stat:
    """One base stat of the ship: its id (``SHIP_DAMAGE``), the card's words for it, its value
    in ``Inventory``, and the range the game rolls it from for the ship's type and class
    (None, None when the game data does not say)."""

    sid: str
    words: str
    value: float
    low: float | None = None
    high: float | None = None

    def outside(self, value: float) -> bool:
        """Whether ``value`` is outside the range the game rolls this stat from."""
        if self.low is None or self.high is None:
            return False
        return value < self.low - _SLACK or value > self.high + _SLACK

    def range_words(self, cls: str | None) -> str:
        """"S class: 70 to 90", "" when not known."""
        if self.low is None or self.high is None:
            return ""
        span = (f"{_number(self.low)}" if self.low == self.high
                else f"{_number(self.low)} to {_number(self.high)}")
        return f"{cls} class: {span}" if cls else span


@dataclass(frozen=True)
class Ship:
    """A ship slot as the editor shows it, read from a save."""

    context: str
    slot: int
    where: tuple                # its ShipOwnership entry
    model: str
    name: str                   # its own name ("" when it has none)
    cls: str | None             # its Inventory's class
    kind_type: str | None       # Fighter, Dropship...: the game data's type of its model
    seed: int | None            # its Resource.Seed, when the save keeps a valid one
    seed_raw: object            # its Resource.Seed as the save keeps it
    legacy: bool                # ShipUsesLegacyColours[slot]
    look: int | None            # its look entry's place in CharacterCustomisationData
    groups: tuple = ()          # the look entry's DescriptorGroups: Fabricator-built when any
    palette_id: str = ""        # its PaletteID
    colours: tuple = ()         # its Colours: ((palette, ColourAlt, (r, g, b, a)), ...)
    texture: tuple = ()         # its TextureOptions: ((group, option), ...)
    stats: tuple = ()           # Stat, in the save's order
    corvette: bool = False
    current: bool = False       # the ship in use (PrimaryShip)
    aboard: bool = False        # the player is in a ship of that save as it was saved
    damaged: int = 0            # parts of its technology inventory to repair
    # each grid's open slots and the slots holding something, by its field; the supercharged
    # slots of its technology inventory (grid sizes, supercharged slots)
    valid: dict = field(default_factory=dict)
    held: dict = field(default_factory=dict)
    charged: tuple = ()

    @property
    def built(self) -> bool:
        """Fabricator-built: its look comes from the parts chosen, not from its seed."""
        return bool(self.groups)

    @property
    def coloured(self) -> bool:
        """Its look entry holds colours: they replace the seed's (and Use old colours)."""
        return bool(self.colours)

    @property
    def resettable(self) -> bool:
        """A ship built from its seed whose look entry holds colours or a texture option: it
        may go back to its seed's own colours (the entry emptied)."""
        return not self.built and not self.corvette and (self.coloured or bool(self.texture))


@dataclass(frozen=True)
class Wanted:
    """What the editor chose: the seed, Use old colours, colours by (palette, ColourAlt), back
    to the seed's own colours, each base stat changed (by its id), its name (None: as it is;
    "": none of its own, so it shows the one its seed carries) and its class (None: as it is)."""

    seed: int | None
    legacy: bool
    colours: dict = field(default_factory=dict)
    seed_colours: bool = False
    stats: dict = field(default_factory=dict)
    name: str | None = None
    cls: str | None = None
    current: bool = False       # make it the ship in use
    repair: bool = False        # repair its damaged technology
    sizes: dict = field(default_factory=dict)       # open slots wanted, by grid (its field)
    charged: tuple | None = None                    # the supercharged slots chosen, (x, y)
    parts: dict | None = None   # a built ship's parts chosen, slot -> item
    model: str | None = None    # another type's model (change its type)
    look: str | None = None     # the look picked (its key in rules.ship_model_looks), whose
    #                             seed is ``seed`` (pick an Exotic's parts)
    paint: str | None = None    # its paint, a texture option (special paints)


def _number(value: float) -> str:
    return f"{value:,.1f}".rstrip("0").rstrip(".") if value != int(value) else f"{int(value):,}"


def seed_text(seed: int | None) -> str:
    """A seed as the save keeps it: "0x" and 16 hex digits."""
    return "" if seed is None else f"0x{seed:016X}"


def parse_seed(text: str) -> int:
    """A seed typed in hex ("0x" optional); raises ``ValueError`` for anything else."""
    t = text.strip()
    if t[:2].lower() == "0x":
        t = t[2:]
    if not t or len(t) > 16 or any(c not in "0123456789abcdefABCDEF" for c in t):
        raise ValueError("A seed is up to 16 hex digits (0-9, A-F).")
    return int(t, 16)


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        if isinstance(step, str):
            node = api.get(node, step)
        else:
            node = node[step] if isinstance(node, list) and 0 <= step < len(node) else None
    return node


def _ship_type(data, model: str) -> str | None:
    """Its type, by the one lookup Set class... uses too (upgrades.ship_record)."""
    record = upgrades.ship_record(data, model)
    found = record.get("ship_class") if isinstance(record, dict) else None
    return found if isinstance(found, str) and found else None


#: The ship types (``ship_class`` in assets.ships) the game makes only in S class, for game
#: data without ``rules.fixed_classes`` (before nmsdata 1.35.0): it never makes a C-class
#: Exotic. A ship changed to one becomes S class.
S_ONLY_TYPES = frozenset({"Royal"})
#: The ship models (upper-cased) the game makes only in S class, whatever their type, for game
#: data without ``rules.fixed_classes``.
S_ONLY_MODELS: frozenset[str] = frozenset()


def s_only(data) -> tuple[frozenset[str], frozenset[str]]:
    """The ship types and models (upper-cased) the game makes only in S class: the ship
    records of ``rules.fixed_classes`` whose class is fixed at S; a procedural model
    (``_PROC.SCENE.MBIN``, a type's own) gives its type too. Only S counts: a corvette's
    fixed C is only where it starts, and its upgrades raise it. :data:`S_ONLY_TYPES` and
    :data:`S_ONLY_MODELS` without that table."""
    try:
        table = data.table("rules.fixed_classes") if data is not None else {}
    except (GameDataError, AttributeError):
        table = {}
    models = {m.upper() for m, r in table.items() if isinstance(m, str) and isinstance(r, dict)
              and r.get("kind") == "ship" and r.get("fixed") == "S"}
    if not models:
        return S_ONLY_TYPES, S_ONLY_MODELS
    types = {_ship_type(data, m) for m in models if m.endswith("_PROC.SCENE.MBIN")}
    return frozenset(t for t in types if t), frozenset(models)


def only_in_s(kind_type: str | None, model: str | None = None, data=None) -> bool:
    """Whether the game makes a ship of the type ``kind_type`` (or the model ``model``) only
    in S class (:func:`s_only`)."""
    types, models = s_only(data)
    return kind_type in types or (model or "").upper() in models


def s_only_note(data, model: str | None) -> str:
    """What the editor's Type note says when the type chosen (its model ``model``) exists only
    in S class, naming that ship as the app shows its type (Exotic; a special model by its
    reward's name); "" for any other."""
    from types import SimpleNamespace

    from . import present
    kind = _ship_type(data, model) if model else None
    if not model or not only_in_s(kind, model, data):
        return ""
    name = present.type_name(data, SimpleNamespace(kind="ship", model=model))
    if model.upper().endswith("_PROC.SCENE.MBIN"):
        said = f"{name} ships exist"
    elif name == _type_words(data, kind):        # no name of its own: its type's is all ships'
        said = f"This {name} model exists"
    else:
        said = f"{name if name.startswith('The ') else 'The ' + name} exists"
    return f"{said} only in S class: changed to one, it becomes S class, its stats rolled for S."


def s_only_wanted(ship: Ship, wanted: Wanted, data) -> Wanted:
    """``wanted`` with S class chosen when it changes ``ship``'s type to one that exists only in
    S class (:func:`only_in_s`): the class changes with the type, as Set class... changes it."""
    if wanted.model is None or wanted.model == ship.model:
        return wanted
    if not only_in_s(_ship_type(data, wanted.model), wanted.model, data) or wanted.cls == "S":
        return wanted
    return replace(wanted, cls="S")


def _float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _stat_value(value: object) -> float:
    """A stat typed, as the save takes it: a finite number the save writes plainly, never as
    "1e-05" or "1e+39", a form the game is not known to read (past float32's largest the
    game holds infinity: CWE-681). 0, or 0.0001 up to 16 digits."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise EditError("A stat must be a number.") from None
    if not math.isfinite(v) or "e" in repr(v):
        raise EditError("A stat must be 0, or a number from 0.0001 up to 16 digits.")
    return v


#: Why the editor does not open on a ship the list showed (the window reads the saves again).
MOVED = "This ship moved since the list was read; the list is read again."


def slot_of(root: dict, asset: api.Asset) -> int:
    """Where the ship ``asset`` (as a page listed it) is in ``root`` now, matched exactly as
    edits.find matches an asset (its game, kind and key: model and seed; its place). Never
    another ship of its model: procedural ships share their scene files.
    Raises ``EditError`` (:data:`MOVED`) when it is not there."""
    try:
        return find(root, asset).index
    except EditError:
        raise EditError(MOVED) from None


def read(root: dict, context: str, slot: int, data=None) -> Ship:
    """The ship in slot ``slot`` of ``context`` in ``root``, as the editor shows it. Raises
    ``EditError`` for an empty slot or one the save does not have."""
    psd = psd_path(root, context)
    where = psd + ("ShipOwnership", slot)
    node = _node(root, where)
    model = api.get(node, "Resource", "Filename") if isinstance(node, dict) else None
    if not isinstance(model, str) or not model:
        raise EditError("That ship slot is empty.")
    psd_node = _node(root, psd)
    seed_raw = api.get(node, "Resource", "Seed")
    flags = api.items(psd_node, "ShipUsesLegacyColours")
    looks = api.items(psd_node, "CharacterCustomisationData")
    at = copies.look_index(slot)
    look = at if at < len(looks) and isinstance(looks[at], dict) else None
    custom = api.get(looks[at], "CustomData") if look is not None else None
    groups, palette_id, colours, texture = (), "", (), ()
    if isinstance(custom, dict):
        groups = tuple(str(g) for g in api.items(custom, "DescriptorGroups"))
        pid = api.get(custom, "PaletteID")
        palette_id = pid if isinstance(pid, str) else ""
        colours = tuple(c for c in (_colour_of(e) for e in api.items(custom, "Colours"))
                        if c is not None)
        texture = tuple((str(api.get(t, "TextureOptionGroupName") or ""),
                         str(api.get(t, "TextureOptionName") or ""))
                        for t in api.items(custom, "TextureOptions"))
    cls = api.get(node, "Inventory", "Class", "InventoryClass")
    cls = cls if cls in upgrades.CLASSES else None
    corvette = "/BIGGS/" in model.upper()           # as the core tells a corvette
    kind_type = _ship_type(data, model)
    ranges = upgrades.stat_ranges(data, "corvette" if corvette else "ship", model, cls) \
        if data is not None else {}
    stats = []
    for row in api.items(api.get(node, "Inventory"), "BaseStatValues"):
        sid = str(api.get(row, "BaseStatID") or "").lstrip("^")
        value = _float(api.get(row, "Value"))
        if not sid or sid in MARKERS or value is None or any(s.sid == sid for s in stats):
            continue
        low, high = ranges.get(sid, (None, None))
        stats.append(Stat(sid, STAT_WORDS.get(sid) or "Base " + sid.split("_", 1)[-1].lower(),
                          value, low, high))
    name = api.get(node, "Name")
    spawn = _node(root, psd[:-1] + ("SpawnStateData",))
    from .shipslots import ABOARD
    return Ship(context, slot, where, model, name if isinstance(name, str) else "", cls,
                kind_type, upgrades.seed_of(node), seed_raw,
                slot < len(flags) and flags[slot] is True, look, groups, palette_id, colours,
                texture, tuple(stats), corvette,
                api.get(psd_node, "PrimaryShip") == slot,
                api.get(spawn, "LastKnownPlayerState") in ABOARD,
                _damaged(root, where), *_grids(node))


def _cells(items: list, *path: str) -> tuple:
    out = []
    for item in items:
        x, y = api.get(item, *path, "X"), api.get(item, *path, "Y")
        if isinstance(x, int) and isinstance(y, int) and (x, y) not in out:
            out.append((x, y))
    return tuple(out)


def _grids(node: object) -> tuple:
    """Each grid's open slots and the slots holding something, and its supercharged slots."""
    valid, held = {}, {}
    for f in GRIDS:
        inv = api.get(node, f)
        valid[f] = _cells(api.items(inv, "ValidSlotIndices"))
        held[f] = _cells(api.items(inv, "Slots"), "Index")
    special = api.items(api.get(node, TECH), "SpecialSlots")
    charged = _cells([s for s in special
                      if api.get(s, "Type", "InventorySpecialSlotType") == TECH_BONUS], "Index")
    return valid, held, charged


#: A ship's three grids and their words (general, tech and cargo).
GRIDS = {"Inventory": "General", "Inventory_TechOnly": "Technology", "Inventory_Cargo": "Cargo"}
#: The grids the window sizes: never cargo (it is never used).
SIZED = ("Inventory", "Inventory_TechOnly")
TECH_BONUS = "TechBonus"
#: Why a grid has no size to choose: the game data gives it none (cargo: 0 for every ship;
#: a 7.16 ship's cargo grid is never opened, bought or rewarded).
NO_CAP = "the game never gives a ship cargo slots"


def grid_caps(ship: Ship, cls: str | None, data) -> dict[str, dict]:
    """Each grid's largest size for the ship's type and the class ``cls`` (``max_width``,
    ``max_height``, ``max_slots``): rules.inventory_limits ``Ship.<type>.<class>.<field>``,
    as Open all slots reads it; a grid the data gives no size (or 0) is left out."""
    from . import inventory_edits as ie
    out = {}
    if data is None or not ship.kind_type or cls not in upgrades.CLASSES:
        return out
    for f in GRIDS:
        inv = type("Inv", (), {"owner": "ship", "inventory_class": cls, "field": f})()
        found = ie.limits(inv, data, ship.model)
        if found:
            out[f] = found
    return out


def resized(ship: Ship, f: str, n: int, cap: dict) -> tuple:
    """Grid ``f``'s open slots made ``n``: new ones row by row within ``cap``'s width and
    height (as Open all slots opens them), or the last ones closed. Raises ``EditError`` for
    more than its cap, or when a slot to close holds something or is supercharged: nothing is
    dropped (shrinking never drops an item)."""
    have = list(ship.valid.get(f, ()))
    if n > cap["max_slots"]:
        raise EditError(f"Its {GRIDS[f].lower()} inventory may have at most {cap['max_slots']} "
                        "slots.")
    if n >= len(have):
        room = [(x, y) for y in range(cap["max_height"]) for x in range(cap["max_width"])
                if (x, y) not in have]
        return tuple(have + room[:n - len(have)])
    order = sorted(have, key=lambda c: (c[1], c[0]))
    gone = order[n:]
    full = [c for c in gone if c in ship.held.get(f, ())]
    if full:
        k = len(full)
        raise EditError(f"Its {GRIDS[f].lower()} inventory cannot shrink to {n} slots: "
                        f"{k} slot{'s' if k != 1 else ''} to close hold{'s' if k == 1 else ''} "
                        "something. Move or remove it first.")
    if f == TECH and any(c in ship.charged for c in gone):
        raise EditError(f"Its technology inventory cannot shrink to {n} slots: a supercharged "
                        "slot would be closed. Choose other supercharged slots first.")
    return tuple(c for c in have if c not in gone)


def charge_count(ship: Ship, cls: str | None, data) -> int | None:
    """How many supercharged slots the game gives the ship in class ``cls`` (as its upgrade
    gives them: min(MaxNumSpecialTechSlots, class + 1)); None when the data does not say."""
    if data is None or cls not in upgrades.CLASSES:
        return None
    per = ((upgrades._game(data, "GenerationData").get("GenerationDataPerSizeType") or {})
           .get(upgrades.SIZE_TYPE["ship"]) or {})
    most = per.get("MaxNumSpecialTechSlots")
    if not isinstance(most, int) or most <= 0:
        return None
    return min(most, upgrades.CLASSES.index(cls) + 1)


#: The ship's technology inventory, where its damaged parts are repaired.
TECH = "Inventory_TechOnly"


def _damaged(root: dict, where: tuple) -> int:
    """How many parts of the ship's technology inventory Repair all would mend: technology
    broken (DamageFactor 1 or more) or not installed, and damaged slots (inventory_edits:
    the game's own rules for damaged slots and DamageFactor, both confirmed)."""
    from . import inventory_edits as ie
    try:
        inv = ie.inventory(root, tuple(where) + (TECH,))
    except EditError:
        return 0
    return (sum(1 for s in inv.slots if s.item and ie.needs_repair(s))
            + len(ie.damaged_cells(inv)))


#: Why a ship is not made the one in use while the player is in a ship: what the game does
#: then at load is not known (the button is greyed with a reason, rather than guessed).
ABOARD_WHY = ("you are in a ship in that save, and what the game does then is not known: "
              "leave it in the game and save first")


def current_why(ship: Ship) -> str:
    """Why Make it the current ship is greyed ("" when it is not)."""
    if ship.current:
        return "it is the one in use"
    if ship.corvette:
        return CORVETTE
    if ship.aboard:
        return ABOARD_WHY
    return ""


def repair_why(ship: Ship) -> str:
    """Why Repair is greyed ("" when it is not)."""
    return "" if ship.damaged else "nothing in its technology inventory is damaged"


#: A seed as it is pasted: "0x" and up to 16 hex digits, else a whole number (tolerant of
#: the words around it: a Reddit or Discord line).
_HEX = _re.compile(r"0[xX]([0-9a-fA-F]{1,16})(?![0-9a-fA-F])")
_DEC = _re.compile(r"(?<![0-9A-Za-z])([0-9]{1,20})(?![0-9A-Za-z])")


def seed_in_text(text: str) -> int | None:
    """The seed in pasted ``text`` (a community seed pasted): its first
    "0x" hex number, else its longest whole number that fits 64 bits; None when there is none."""
    if not isinstance(text, str):
        return None
    found = _HEX.search(text)
    if found:
        return int(found.group(1), 16)
    numbers = [int(m.group(1)) for m in _DEC.finditer(text)]
    numbers = [n for n in numbers if 0 < n < 2 ** 64]
    return max(numbers, key=lambda n: len(str(n))) if numbers else None


def best_stats(base: Ship) -> dict[str, float]:
    """Each base stat at the top of its class's range (Best stats for its
    class); a stat with no range known is left out."""
    return {s.sid: s.high for s in base.stats if s.high is not None}


def _colour_of(entry: object) -> tuple | None:
    """A ``Colours`` entry as (palette, ColourAlt, (r, g, b, a)); None for one it cannot read."""
    palette, alt = api.get(entry, "Palette", "Palette"), api.get(entry, "Palette", "ColourAlt")
    rgba = api.get(entry, "Colour")
    if not isinstance(palette, str) or not isinstance(alt, str) or not isinstance(rgba, list) \
            or len(rgba) != 4 or any(_float(v) is None for v in rgba):
        return None
    return palette, alt, tuple(float(v) for v in rgba)


# --- colours -------------------------------------------------------------------------------

def why_no_colours(ship: Ship, data) -> str:
    """Why the editor offers no colours for ``ship`` ("" when it does)."""
    if ship.corvette:
        return CORVETTE
    if ship.look is None:
        return "this save keeps no look for this slot"
    if _pictures(data) is None:
        return "the game data has no ship pictures to tell its colours from"
    if ship.built and snap_palette(ship, data) is None:
        return "the game data does not hold the palette the game snaps its colours to"
    return ""


#: The palette an empty ``PaletteID`` of a ship's look entry takes: the ship place's own,
#: ``SHIP`` (``likely``; the picture port's place table says the same).
SHIP_PALETTE = "SHIP"


def snap_palette(ship: Ship, data) -> dict | None:
    """The customisation palette a Fabricator-built ship's colours are snapped to by the game:
    its ``PaletteID``'s, an empty one the ship place's (:data:`SHIP_PALETTE`); None when the
    game data's pictures do not hold it (its colours are then not offered: the editor never
    shows a colour the game would not)."""
    pics = _pictures(data)
    if pics is None:
        return None
    pid = ship.palette_id.lstrip("^") or SHIP_PALETTE
    found = (pics.custom_data().get("palettes") or {}).get(pid)
    return found if isinstance(found, dict) and found.get("c") else None


def snapped(ship: Ship, rgba, data) -> tuple:
    """``rgba`` as the game shows it on ``ship``: a Fabricator-built ship's snapped to the
    nearest colour of its palette (:func:`snap_palette`), opaque; a seed-built ship's as it is
    (its entry's ``PaletteID`` is ``^NULL``)."""
    rgba = _opaque(rgba)
    if not ship.built:
        return rgba
    from .pictures import colour
    palette = snap_palette(ship, data)
    return tuple(float(v) for v in colour.snap_colour(list(rgba), palette)) if palette else rgba


def why_no_legacy(ship: Ship, wanted: Wanted | None = None) -> str:
    """Why Use old colours does nothing for ``ship`` as chosen ("" when it does)."""
    if ship.corvette:
        return CORVETTE
    if ship.built:
        return "a Fabricator-built ship has its own colours"
    chosen = "its colours were chosen, so they replace the seed's"
    if wanted is not None and wanted.colours:
        return chosen
    if ship.coloured and not (wanted is not None and wanted.seed_colours):
        return chosen
    return ""


def _pictures(data):
    from . import pictures
    held = pictures._set(data)
    return held[0] if held is not None else None


def seed_colours(data, seed: int | None, legacy: bool) -> list | None:
    """The 66 x 5 colours the seed gives a ship (the old set when ``legacy``), as the game fills
    them; None without the game data's pictures."""
    from .pictures import colour
    pics = _pictures(data)
    if pics is None:
        return None
    table = colour.palette_table(pics.palettes["legacy" if legacy else "base"], seed, legacy)
    return [[tuple(float(v) for v in c) for c in cols] for cols, _idx in table]


def _fabricator_table(data) -> dict | None:
    """The game data's Fabricator colour table (:data:`FABRICATOR_TABLE`) as
    :data:`FABRICATOR` keeps it; None when the export has none (or it cannot be read)."""
    try:
        table = data.table(FABRICATOR_TABLE) if data is not None else None
    except (AttributeError, OSError, ValueError):     # GameDataError: as if not there
        return None
    if not isinstance(table, dict) or not table:
        return None
    out = {}
    for key, record in table.items():
        slots = record.get("slots") if isinstance(record, dict) else None
        if not isinstance(key, str) or not isinstance(slots, list) or not all(
                isinstance(s, list) and len(s) == 2 and all(isinstance(v, str) for v in s)
                for s in slots):
            return None                 # not the form asked for: the table below stands
        kind, _sep, option = key.partition("|")
        out[(kind, option)] = tuple(tuple(s) for s in slots)
    return out


def fabricator_slots(ship: Ship, data=None) -> list[tuple[str, str, str]]:
    """A Fabricator-built ship's colours as the Fabricator offers them: (its words, palette,
    ColourAlt) for Primary, Secondary and Accent, from the game data ``data``: its model's
    ``fabricator`` record in rules.ship_colour_slots (nmsdata 1.34.1; a Shuttle, which the game
    never fabricates, the slots its model reads), else :data:`FABRICATOR_TABLE`, else
    :data:`FABRICATOR`; [] when its type and texture option are in none of them."""
    option = next((o.lstrip("^") for _g, o in ship.texture), "")
    found = shipcolours.fabricator_writes(data, ship.kind_type, option)
    if found is None:
        table = _fabricator_table(data)
        found = (table if table is not None else FABRICATOR).get((ship.kind_type or "", option))
    if found is None:
        return []
    return [(w, p, a) for w, (p, a) in zip(FABRICATOR_WORDS, found)]


def custom_of(ship: Ship, wanted: Wanted, data) -> dict | None:
    """The look entry's ``CustomData`` as ``wanted`` makes it, by field names (what the picture
    draws, and what :func:`edit` writes); None for a ship that keeps its seed's own colours."""
    ship = painted(ship, wanted, data)
    texture = [{"TextureOptionGroupName": g, "TextureOptionName": o} for g, o in ship.texture]
    if fabricating(ship, wanted):       # its parts drawn, with the colours it will get
        made, _words = fabricate_colours(ship, wanted, data)
        texture = texture or [{"TextureOptionGroupName": g, "TextureOptionName": o}
                              for g, o in fabricate_texture(ship, data)]
        return {"DescriptorGroups": parts_groups(ship, wanted, data),
                "PaletteID": ship.palette_id,
                "Colours": _entries(made if made is not None else list(ship.colours)),
                "TextureOptions": texture}
    if ship.built:                      # each colour chosen as the game snaps it
        chosen = {slot: snapped(ship, rgba, data) for slot, rgba in wanted.colours.items()}
        return {"DescriptorGroups": parts_groups(ship, wanted, data),
                "PaletteID": ship.palette_id,
                "Colours": _entries(_laid_over(list(ship.colours), chosen)),
                "TextureOptions": texture}
    # the seed's own colours to start from: never chosen, or back to them (the entry emptied,
    # its texture option too)
    fresh = wanted.seed_colours or not ship.coloured
    if wanted.seed_colours:
        texture = []
    if fresh and not wanted.colours:
        return None if not texture else {"DescriptorGroups": [], "PaletteID": ship.palette_id,
                                         "Colours": [], "TextureOptions": texture}
    if fresh:
        table = seed_colours(data, wanted.seed, wanted.legacy)
        if table is None:
            raise EditError("A ship's colours start from its seed's, which come with the game "
                            "data's ship pictures; this game data has none.")
        # each opaque: a colour of the entry with less is one it does not set (custom_table)
        base = [(_palette_name(i), ALTS[k], (*rgba[:3], 1.0)) for i, cols in enumerate(table)
                for k, rgba in enumerate(cols)]
    else:
        base = list(ship.colours)
    return {"DescriptorGroups": [], "PaletteID": "^NULL" if wanted.colours else ship.palette_id,
            "Colours": _entries(_laid_over(base, wanted.colours)), "TextureOptions": texture}


def _palette_name(i: int) -> str:
    from .pictures import colour
    return colour.PALETTE_NAMES[i]


def _laid_over(colours: list, chosen: dict) -> list:
    """``colours`` ((palette, ColourAlt, rgba), ...) with the ``chosen`` ones changed, a colour
    chosen for a slot they lack added at the end; each chosen one opaque."""
    out, seen = [], set()
    for palette, alt, rgba in colours:
        if (palette, alt) in chosen:
            rgba = _opaque(chosen[(palette, alt)])
        seen.add((palette, alt))
        out.append((palette, alt, tuple(rgba)))
    for (palette, alt), rgba in chosen.items():
        if (palette, alt) not in seen:
            out.append((palette, alt, _opaque(rgba)))
    return out


def _opaque(rgba) -> tuple:
    r, g, b = (min(1.0, max(0.0, float(v))) for v in tuple(rgba)[:3])
    return (r, g, b, 1.0)


def _entries(colours: list) -> list[dict]:
    return [{"Palette": {"Palette": p, "ColourAlt": a}, "Colour": list(rgba)}
            for p, a, rgba in colours]


def colour_slots(ship: Ship, wanted: Wanted, data) -> list[tuple[str, str, str, tuple]]:
    """The colours the editor offers for ``ship`` as ``wanted`` makes it: (words, palette,
    ColourAlt, the colour it shows now). A Fabricator-built ship's Primary, Secondary and
    Accent; else the palette slots its look reads, as the game's colour task picks them
    from its seed (named by palette: "Paint 1"). Only the slots its model reads, when the game
    data says (:mod:`shipcolours`), and not one its seed's look covers whole
    (:func:`_covered`): a slot not shown keeps what the save holds. [] when the game data
    cannot tell."""
    reach = shipcolours.reach_of(data, wanted.model or ship.model)
    covered = _covered(ship, wanted, data)
    return [s for s in _offered(ship, wanted, data)
            if shipcolours.shows(reach, s[1], s[2]) and (s[1], s[2]) not in covered]


def colour_note(ship: Ship, wanted: Wanted, data) -> str:
    """The parts of the ship's model (the type chosen's) that keep their colour whatever is set,
    in plain words; "" when the game data does not say."""
    return shipcolours.note(shipcolours.reach_of(data, wanted.model or ship.model))


def keeps_colours(ship: Ship, wanted: Wanted, data) -> bool:
    """The game data says no colour changes how the ship's model looks: it reads none of its
    colour slots, or none of those the editor would offer."""
    reach = shipcolours.reach_of(data, wanted.model or ship.model)
    if reach is None:
        return False
    return not reach.shown or (bool(_offered(ship, wanted, data))
                               and not colour_slots(ship, wanted, data))


def _offered(ship: Ship, wanted: Wanted, data) -> list[tuple[str, str, str, tuple]]:
    """:func:`colour_slots` before the model's own slots are applied."""
    ship = painted(ship, wanted, data)
    if why_no_colours(ship, data):
        return []
    try:
        custom = shown_custom(ship, custom_of(ship, wanted, data))
    except EditError:
        return []
    table = _table(data, wanted, custom)
    if table is None:
        return []
    named = fabricator_slots(ship, data) if ship.built else []
    if not named:
        count: dict[str, int] = {}
        for palette, alt in _used(data, wanted.model or ship.model, wanted, custom):
            count[palette] = count.get(palette, 0) + 1
            named.append((f"{palette.replace('_', ' ')} {count[palette]}", palette, alt))
    out = []
    for words, palette, alt in named:
        try:
            rgba = table[_palette_index(palette)][ALTS.index(alt)]
        except (ValueError, IndexError):
            continue
        out.append((words, palette, alt, tuple(rgba)))
    return out


def _palette_index(name: str) -> int:
    from .pictures import colour
    return colour.PALETTE_NAMES.index(name)


def _table(data, wanted: Wanted, custom: dict | None) -> list | None:
    """The 66 x 5 colours the ship shows as ``wanted`` makes it: its look entry's, else its
    seed's."""
    from .pictures import colour
    pics = _pictures(data)
    if pics is None:
        return None
    if custom and custom.get("Colours"):
        made = colour.custom_table(custom, pics.custom_data().get("palettes", {}))
        return [[tuple(c) for c in cols] for cols, _idx in made]
    return seed_colours(data, wanted.seed, wanted.legacy)


def textured(ship: Ship, wanted: Wanted, data) -> bool:
    """Whether the seed's look colours some of its layers from their own textures, which no
    palette colour changes (ColourAlt None in the look's picks: a Sentinel ship's body
    shows orange in the picture while its swatch is yellow)."""
    from .pictures import colour
    pics = _pictures(data)
    scene = (wanted.model or ship.model or "").upper()
    if pics is None or scene not in pics.index.get("models", {}) or ship.built:
        return False
    try:
        picks = pics.colours(scene, wanted.seed, wanted.legacy, None)["picks"]
    except Exception:  # noqa: BLE001 - a note only
        return False
    return any(e.get("on") and e.get("alt") == colour.ALT_NONE for e in picks)


#: Per picture set and texture: whether its alpha is full everywhere.
_OPAQUE: dict[tuple, bool] = {}


def _opaque_texture(pics, tid: str) -> bool:
    key = (str(pics.folder), tid)
    if key not in _OPAQUE:
        try:
            _w, _h, px = pics.texture(tid)
            _OPAQUE[key] = bool(px) and min(px[3::4]) == 255
        except (KeyError, OSError, ValueError):
            _OPAQUE[key] = False
    return _OPAQUE[key]


def _covered(ship: Ship, wanted: Wanted, data) -> set[tuple[str, str]]:
    """The (palette, ColourAlt) slots a seed-built ship's look picks but shows nowhere: in every
    shown material that reads one, a layer above it is a texture opaque everywhere, which the
    combine draws over it whole (a Sentinel whose seed picks OVERLAY option 1 shows no paint:
    its BASE, Paint/Primary, lies under it). Empty when the picture set cannot tell."""
    from .pictures import colour
    shown = painted(ship, wanted, data)
    pics = _pictures(data)
    scene = (wanted.model or ship.model or "").upper()
    if pics is None or shown.built or scene not in pics.index.get("models", {}):
        return set()
    try:
        custom = shown_custom(shown, custom_of(shown, wanted, data))
        picks = pics.colours(scene, wanted.seed, wanted.legacy, custom)["picks"]
        ids = set(pics.ids(scene, wanted.seed, custom))
        recipes = [pics.recipes.get(r) if r else None
                   for r in pics.parts(scene).shown_materials(ids)]
    except Exception:  # noqa: BLE001 - every slot stays offered; the picture says why
        return set()
    read, seen = set(), set()
    for rec in recipes:
        if not rec:
            continue
        stack = colour.layer_stack(rec, picks)          # bottom first
        for j, (_slot, tex, _rgba) in enumerate(stack):
            alt, palette = tex.get("a", 0), tex.get("q", 0)
            if not isinstance(alt, int) or alt > 5 \
                    or not 0 <= palette < len(colour.PALETTE_NAMES):
                continue
            slot = (colour.PALETTE_NAMES[palette], ALTS[min(alt, 3)])
            read.add(slot)
            if not any(_opaque_texture(pics, above.get("f")) for _s, above, _c in stack[j + 1:]):
                seen.add(slot)
    return read - seen


def _used(data, model: str, wanted: Wanted, custom: dict | None) -> list[tuple[str, str]]:
    """The (palette, ColourAlt) slots the ship's look reads, in the order its colour task picks
    them (the picture's own port of it); [] when the picture set does not draw the model."""
    from .pictures import colour
    pics = _pictures(data)
    scene = (model or "").upper()
    if pics is None or scene not in pics.index.get("models", {}):
        return []
    try:
        picks = pics.colours(scene, wanted.seed, wanted.legacy, custom)["picks"]
    except Exception:  # noqa: BLE001 - the colours offered are extra; the picture says why
        return []
    out: list[tuple[str, str]] = []
    for e in picks:
        alt, palette = e.get("alt"), e.get("palette")
        if not e.get("on") or not isinstance(alt, int) or not isinstance(palette, int) \
                or alt > 5 or not 0 <= palette < len(colour.PALETTE_NAMES):
            continue
        slot = (colour.PALETTE_NAMES[palette], ALTS[min(alt, 3)])    # 4, 5 read colour 3
        if slot not in out:
            out.append(slot)
    return out


def picture(ship: Ship, wanted: Wanted, data) -> bytes | None:
    """The ship's picture as ``wanted`` makes it; None when the game data draws none.
    A Fabricator-built ship that stays one is drawn from its parts with the seed it has: the
    game builds its look from its look entry with no seed, so a new seed (its name seed) never
    moves it."""
    from . import fabparts, pictures
    model = wanted.model or ship.model          # the type chosen draws
    drawn = ship
    if model != ship.model:
        kind = _ship_type(data, model)
        # another Fabricator type keeps it one, with that type's parts; any other type empties
        # its look entry: its seed's look
        stays = ship.built and wanted.parts is not None and bool(kind) and bool(
            fabparts.slots_of(data, kind))
        drawn = replace(ship, model=model, kind_type=kind) if stays else None
    try:
        custom = shown_custom(drawn, custom_of(drawn, wanted, data)) if drawn else None
    except EditError:
        custom = None
    seed = ship.seed if drawn is not None and drawn.built else wanted.seed
    return pictures.picture(data, model, seed, legacy=wanted.legacy, custom=custom)


def shown_custom(ship: Ship, custom: dict | None) -> dict | None:
    """``custom`` as the game shows it: a Fabricator-built ship's empty ``PaletteID`` read as the
    ship place's palette (:data:`SHIP_PALETTE`), so its colours are drawn snapped as the game
    snaps them (the picture's port snaps to a named palette only). What is written keeps the
    save's own ``PaletteID``."""
    if ship.built and isinstance(custom, dict) and not str(custom.get("PaletteID", "")).lstrip("^"):
        return dict(custom, PaletteID="^" + SHIP_PALETTE)
    return custom


# --- stats ---------------------------------------------------------------------------------

def outside(ship: Ship, stats: dict) -> list[str]:
    """Each base stat changed in ``stats`` (by id) to a value outside the range the game rolls
    it from, in words. One left as the save holds it is never said, inside or not (a Royal's
    999 from another editor)."""
    out = []
    for s in ship.stats:
        if s.sid not in stats or float(stats[s.sid]) == s.value:
            continue
        value = float(stats[s.sid])
        if s.outside(value):
            how = "is not" if s.low == s.high else "is outside"
            out.append(f"{s.words} {_number(value)} {how} {s.range_words(None)}")
    return out


def type_words(ship: Ship, data=None) -> str:
    """The ship's type and class as the game names them: "S-class Fighter" ("Exotic" for
    Royal); "ship" when not known."""
    from . import present
    kind = present.ship_class_name(data, ship.kind_type) if ship.kind_type else ""
    kind = kind or ship.kind_type or "ship"
    return f"{ship.cls}-class {kind}" if ship.cls else kind


def floors(ship: Ship, wanted: Wanted, data) -> dict[str, float]:
    """What the seed chosen rolls for each base stat in the class chosen (by id): the game
    raises ``Inventory`` and ``Inventory_TechOnly`` to it when it spawns the ship; {}
    when the game data cannot tell."""
    cls = wanted.cls or ship.cls
    if cls not in upgrades.CLASSES or data is None or not ship.kind_type:
        return {}
    seed = wanted.seed if wanted.seed is not None else ship.seed
    return {s.sid: s.value for s in rolled(ship, cls, seed, data)}


def below_roll(ship: Ship, stats: dict, floor: dict) -> list[str]:
    """Each base stat changed in ``stats`` to a value below what its seed rolls (``floor``),
    in words: it does not stay so in the game."""
    out = []
    for s in ship.stats:
        if s.sid not in stats or float(stats[s.sid]) == s.value or s.sid not in floor:
            continue
        value = float(stats[s.sid])
        if value < floor[s.sid] - _SLACK:
            out.append(f"{s.words} {_number(value)} is below {_number(floor[s.sid])}, what its "
                       f"seed rolls")
    return out


def warning(ship: Ship, stats: dict, data=None, floor: dict | None = None) -> str:
    """The question before a change with a base stat outside the range the game rolls it from
    (any value, with a warning); "" when there is none. A value below its
    seed's roll is never asked about: it is raised (:func:`floored`)."""
    wide = outside(ship, stats)
    if not wide:
        return ""
    ranges = "ranges" if len(wide) > 1 else "range"
    return (f"{'; '.join(wide)}: the {ranges} the game rolls for "
            f"{_a(type_words(ship, data))}. The game keeps a value above it.")


def floored(ship: Ship, wanted: Wanted, data) -> Wanted:
    """``wanted`` with each stat typed below what its seed rolls raised to the roll, never
    lowered (the game raises it when it spawns the ship, so Savecraft does too). The roll of the
    type and class chosen, from the seed chosen."""
    if not wanted.stats:
        return wanted
    if wanted.model is not None and wanted.model != ship.model:
        floor = {s.sid: s.value for s in as_chosen(ship, wanted, data).stats}
    else:
        floor = floors(ship, wanted, data)
    own = {s.sid: s.value for s in ship.stats}
    out = {}
    for sid, value in wanted.stats.items():
        try:
            v = float(value)
        except (TypeError, ValueError):
            out[sid] = value
            continue
        if own.get(sid) == v:           # not changed: left as it is
            out[sid] = value
            continue
        out[sid] = floor[sid] if sid in floor and v < floor[sid] - _SLACK else value
    return replace(wanted, stats=out)


# --- the edit ------------------------------------------------------------------------------

def edit(root: dict, ship: Ship, wanted: Wanted, *, name: str = "", data=None) -> Edit:
    """The edit that gives the ship the editor was opened on (``ship``, found in its slot of
    ``root`` as it was read) what ``wanted`` chose. ``name``: the name the window shows for it
    (the change says which ship it was). An unnamed ship stays unnamed: it shows the name its
    new seed carries, said in the change. Raises ``EditError``: the ship is not there as it
    was, a corvette, or nothing to change."""
    now = read(root, ship.context, ship.slot, data)
    if (now.model, now.seed_raw) != (ship.model, ship.seed_raw):
        raise EditError("This save no longer holds that ship as it was shown; the list was read "
                        "again.")
    if now.corvette:
        raise EditError(f"Not for a corvette: {CORVETTE}.")
    wanted = s_only_wanted(now, wanted, data)
    if fabricating(now, wanted) and (wanted.colours or wanted.seed_colours):
        raise EditError("Make it a Fabricator ship first, then change its colours: both "
                        "rewrite its look.")
    wanted = floored(now, wanted, data)
    psd = psd_path(root, now.context)
    changes, said = [], []
    named = now.name                    # the name of its own it ends with
    if wanted.name is not None and wanted.name.strip() != now.name.strip():
        # as Rename... names a ship (its rules and limits); none: the seed's name shows
        named = clean_name(wanted.name, NAME_LIMITS["ship"]) if wanted.name.strip() else ""
        changes.append(_set(root, now.where, "Name", named))
        said.append(f"the name '{named}'" if named else "no name of its own")
    seed_changed = wanted.seed is not None and wanted.seed != now.seed
    if seed_changed:
        changes.append(api.Replace(tuple(now.where) + ("Resource", "Seed"),
                                   api.dumps([True, seed_text(wanted.seed)])))
        made = "" if named else seed_name(now, wanted.seed, data)
        said.append(f"a new seed (named '{made}')" if made else "a new seed")
    flags = api.items(_node(root, psd), "ShipUsesLegacyColours")
    if wanted.legacy != now.legacy and now.slot < len(flags):
        changes.append(api.Replace(psd + ("ShipUsesLegacyColours", now.slot),
                                   api.dumps(bool(wanted.legacy))))
        said.append("its old colours" if wanted.legacy else "its newer colours")
    retype = wanted.model is not None and wanted.model != now.model
    asked = []
    if retype:                          # its type, before what follows it
        if wanted.cls is not None and wanted.cls != now.cls:
            # a class and a type at once: the class as Set class gives it, then the new
            # type's full roll at that class (S then Living was once refused)
            made: list = []
            _class_change(root, now, replace(wanted, stats={}), data, made, said)
            changes += [c for c in made if not (isinstance(c, api.Replace)
                                                and c.where[-1] == "BaseStatValues")]
            now = replace(now, cls=wanted.cls)
        now, asked = _type_change(root, now, wanted, data, changes, said, named)
    if wanted.look and seed_changed:    # what else the seed brings
        from . import shiplooks
        asked = [*asked, shiplooks.FOLLOWS]
    if wanted.paint and not retype:     # its paint, then its colours on it (one Colours write)
        changes += _paint_changes(root, psd, now, wanted, data, said)
        now_painted = painted(now, wanted, data)
        if now_painted is not now and now.built:
            wanted = replace(wanted, colours={**paint_defaults(now_painted, data, now.colours),
                                              **wanted.colours})
            now = now_painted
    changes += _colour_changes(root, psd, now, wanted, data, said)
    base = now
    if retype:
        pass                            # its stats were written with its type
    elif wanted.cls is not None and wanted.cls != now.cls:
        base = _class_change(root, now, wanted, data, changes, said)
    else:
        changes += _stat_changes(root, now, wanted, said)
    if wanted.current and not now.current:
        why = current_why(now)
        if why:
            raise EditError(f"It is not made the current ship: {why}.")
        # only PrimaryShip names the ship in use (as Make it my
        # current ship does)
        changes.append(_set(root, psd, "PrimaryShip", now.slot))
        said.append("the current ship")
    if wanted.repair:
        changes += _repairs(root, now, changes, said)
    if wanted.sizes:
        changes += _grid_changes(root, now, wanted, data, said)
    if wanted.charged is not None:
        changes += _charge_changes(root, now, wanted, data, changes, said, asked)
    if wanted.cls is not None and wanted.cls != ship.cls and \
            (wanted.charged is None or set(wanted.charged) == set(now.charged)):
        # a class change keeps its supercharged slots (the game takes those above the new
        # class's count away in play): said, never changed
        kept = _charge_words(wanted.cls, charge_count(now, wanted.cls, data),
                             len(now.charged), True)
        if kept:
            asked = [*asked, kept]
    if wanted.parts is not None and not retype:     # with a type: written with its type
        changes += _part_changes(root, psd, now, wanted, data, changes, said)
        if fabricating(now, wanted):
            asked = [*asked, FABRICATE_COST, fabricate_colours(now, wanted, data)[1]]
    if not changes:
        raise EditError("Nothing was changed.")
    label = f"'{now.name or name}'" if (now.name or name) else f"in slot {now.slot + 1}"
    told = " ".join([*asked, warning(base, wanted.stats, data, floors(now, wanted, data))])
    # the action first, then what follows ("Put it in?" alone was confusing)
    ask = f"{question(ship, wanted, data)} {told.strip()}" if told.strip() else ""
    return Edit(f"edit ship {label}: " + ", ".join(said), tuple(changes), ask)


def _type_words(data, kind: str | None) -> str:
    from . import present
    return (present.ship_class_name(data, kind) if kind else "") or kind or "ship"


def question(ship: Ship, wanted: Wanted, data) -> str:
    """The question's first line: the action asked (it leads with the action)."""
    if wanted.model is not None and wanted.model != ship.model:
        new = _type_words(data, _ship_type(data, wanted.model))
        return f"Change this {_type_words(data, ship.kind_type)} into {_a(new)}?"
    if fabricating(ship, wanted):
        return f"Make this {_type_words(data, ship.kind_type)} a Fabricator ship?"
    if wanted.look and wanted.seed != ship.seed:
        return f"Give this {_type_words(data, ship.kind_type)} the look chosen?"
    if wanted.paint and wanted.paint != paint_of(ship) and not wanted.colours:
        words = dict(paints(ship.kind_type, data)).get(wanted.paint, wanted.paint)
        return f"Give it the {words} paint?"
    if wanted.cls is not None and wanted.cls != ship.cls:
        return f"Make it {wanted.cls} class?"
    return "Set these base stats?" if wanted.stats else "Change this ship?"


def action(ship: Ship, wanted: Wanted, data) -> str:
    """The question's yes button: the action (not "Edit ship")."""
    if wanted.model is not None and wanted.model != ship.model:
        return f"Change to {_type_words(data, _ship_type(data, wanted.model))}"
    if fabricating(ship, wanted):
        return "Make it a Fabricator ship"
    if wanted.look and wanted.seed != ship.seed:
        return "Change its look"
    if wanted.paint and wanted.paint != paint_of(ship) and not wanted.colours:
        return "Change its paint"
    if wanted.cls is not None and wanted.cls != ship.cls:
        return f"Make it {wanted.cls} class"
    return "Set these stats" if wanted.stats else "Change the ship"


def class_why(ship: Ship, data) -> str:
    """Why the editor offers no other class for ``ship`` ("" when it does): as Set class...
    refuses one (upgrades.class_why), or a model the game data gives no type."""
    if ship.corvette:
        return CORVETTE
    why = upgrades.class_why(data, "ship")
    if why:
        return why
    return "" if ship.kind_type else "the game data does not say what type of ship this is"


def rolled(ship: Ship, cls: str, seed: int | None, data) -> tuple:
    """The base stats the game rolls for ``ship`` in class ``cls`` from ``seed`` (as Set
    class... rolls them: upgrades.roll), each with that class's range; () when the game data
    has none for its type and class."""
    rows = None
    if data is not None and ship.kind_type:
        rows = upgrades._stats(data, "ShipBaseStatsData", ship.kind_type, cls)
    out = []
    for (sid, value), row in zip(upgrades.roll(upgrades.Rng(seed), rows or []), rows or []):
        sid = sid.lstrip("^")
        if sid in MARKERS or any(s.sid == sid for s in out):
            continue
        try:
            low, high = float(row["Min"]), float(row["Max"])
        except (KeyError, TypeError, ValueError):
            low = high = None
        out.append(Stat(sid, STAT_WORDS.get(sid) or "Base " + sid.split("_", 1)[-1].lower(),
                        float(value), low, high))
    return tuple(out)


def as_chosen(ship: Ship, wanted: Wanted, data) -> Ship:
    """``ship`` as the class ``wanted`` chose makes it before a stat is typed: its stats rolled
    for that class from the seed chosen, with that class's ranges; ``ship`` itself when its
    class stays."""
    if wanted.model is not None and wanted.model != ship.model:
        wanted = s_only_wanted(ship, wanted, data)
        ship = retyped(ship, wanted.model, wanted.seed if wanted.seed is not None
                       else ship.seed, data)
    if wanted.cls is None or wanted.cls == ship.cls:
        return ship
    seed = wanted.seed if wanted.seed is not None else ship.seed
    return replace(ship, cls=wanted.cls, stats=rolled(ship, wanted.cls, seed, data))


def _class_change(root: dict, now: Ship, wanted: Wanted, data, changes: list,
                  said: list) -> Ship:
    """The class ``wanted`` chose, as Set class... gives it (upgrades.set_class: the class on
    its three inventories, its stats rolled again, supercharged slots added), rolled from the
    seed it ends with; each stat typed over the roll laid into the rolled lists. The ship as
    the class makes it (its ranges warn)."""
    why = class_why(now, data)
    if why:
        raise EditError(f"Its class cannot be changed: {why}.")
    asset = next((a for a in api.assets_of(root) if a.context == now.context
                  and a.kind == "ship" and a.index == now.slot), None)
    if asset is None:
        raise EditError(MOVED)
    seed = wanted.seed if wanted.seed is not None else now.seed
    made = upgrades.set_class(root, asset, wanted.cls, data, seed=seed)
    base = replace(now, cls=wanted.cls, stats=rolled(now, wanted.cls, seed, data))
    typed = {s.sid: _stat_value(wanted.stats[s.sid]) for s in base.stats
             if s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value}
    for change in made.changes:
        if typed and isinstance(change, api.Replace) and change.where[-1] == "BaseStatValues":
            rows = json.loads(change.raw)
            for row in rows:
                sid = str(api.get(row, "BaseStatID") or "").lstrip("^")
                if sid in typed and isinstance(row, dict):
                    row[_key(row, "Value")] = typed[sid]
            change = api.Replace(change.where, api.dumps(rows))
        changes.append(change)
    said.append(f"class {wanted.cls}")
    said += [f"{s.words.lower()} {_number(typed[s.sid])}" for s in base.stats if s.sid in typed]
    return base


def _a(words: str) -> str:
    """``words`` with "a" or "an" before it, as said: "an S-class Fighter", "a B-class..."."""
    if words[1:2] == "-":               # a class letter, said by its name ("ess")
        return ("an " if words[:1] in "AEFHILMNORSX" else "a ") + words
    return ("an " if words[:1].lower() in "aeiou" else "a ") + words


def seed_name(ship: Ship, seed: int | None, data) -> str:
    """The name the game gives the ship with ``seed`` when it has none of its own (by its seed
    and type, as the Assets page names one); "" when the game data has no name tables."""
    from types import SimpleNamespace

    from . import present
    if seed is None:
        return ""
    asset = SimpleNamespace(kind="ship", model=ship.model, name="",
                            facts={"seed": seed_text(seed)})
    return present.generated_name(SimpleNamespace(asset=asset, gen=None), data)


def _repairs(root: dict, now: Ship, changes: list, said: list) -> list:
    """Its technology inventory repaired as Repair all repairs one; refused with a new class in
    the same change when both would rewrite its supercharged slots."""
    from . import inventory_edits as ie
    if not now.damaged:
        raise EditError(f"Nothing is repaired: {repair_why(now)}.")
    made = ie.repair_all(root, tuple(now.where) + (TECH,)).changes
    taken = {tuple(c.where) for c in changes}
    if any(tuple(c.where)[:len(w)] == w or w[:len(tuple(c.where))] == tuple(c.where)
           for c in made for w in taken):
        raise EditError("Repair its damaged parts and change its class or type one at a time: "
                        "both rewrite its technology slots.")
    said.append(f"{now.damaged} damaged part{'s' if now.damaged != 1 else ''} repaired")
    return list(made)


def changed(ship: Ship, wanted: Wanted) -> bool:
    """Whether ``wanted`` changes anything of ``ship`` (the window holds nothing otherwise)."""
    return ((wanted.seed is not None and wanted.seed != ship.seed)
            or (wanted.current and not ship.current) or (wanted.repair and ship.damaged > 0)
            or any(n != len(ship.valid.get(f, ())) for f, n in wanted.sizes.items())
            or (wanted.charged is not None and set(wanted.charged) != set(ship.charged))
            or wanted.parts is not None     # the window gives parts only when they differ
            or (wanted.paint is not None and wanted.paint != paint_of(ship))
            or (wanted.model is not None and wanted.model != ship.model)
            or (wanted.name is not None and wanted.name.strip() != ship.name.strip())
            or (wanted.cls is not None and wanted.cls != ship.cls)
            or wanted.legacy != ship.legacy or bool(wanted.colours)
            or (wanted.seed_colours and ship.resettable)
            or any(s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value
                   for s in ship.stats))


def _colour_changes(root: dict, psd: tuple, now: Ship, wanted: Wanted, data,
                    said: list) -> list:
    """The look entry's changes for the colours ``wanted`` chose: never its parts."""
    reset = wanted.seed_colours and now.resettable
    if not wanted.colours and not reset:
        return []
    reason = why_no_colours(now, data) if not reset else ""
    if reason or now.look is None:
        raise EditError(f"Its colours cannot be changed: {reason or 'no look entry'}.")
    entry = psd + ("CharacterCustomisationData", now.look)
    at = entry + ("CustomData",)
    if reset and not wanted.colours:    # back to the seed's own: the empty entry
        said.append("its seed's own colours")
        blank = copies._look_change(psd, _node(root, psd), now.slot, None)
        if blank:
            return blank
        return [api.Replace(at + ("Colours",), b"[]"),
                api.Replace(at + ("TextureOptions",), b"[]"),
                _set(root, at, "PaletteID", "^")]
    custom = custom_of(now, wanted, data)
    said.append("new colours")
    fresh = not now.built and (wanted.seed_colours or not now.coloured)
    changes = [api.Replace(at + ("Colours",), _colours_raw(root, at, custom["Colours"],
                                                           set(wanted.colours), fresh))]
    if not now.built:                   # a Colours-only entry keeps the seed's look
        if custom["PaletteID"] != now.palette_id:
            changes.append(_set(root, at, "PaletteID", custom["PaletteID"]))
        if not custom["TextureOptions"] and now.texture:        # back to the seed's, then chosen
            changes.append(api.Replace(at + ("TextureOptions",), b"[]"))
        if api.get(_node(root, entry), "SelectedPreset") not in (None, "^"):
            changes.append(_set(root, entry, "SelectedPreset", "^"))
    return changes


def _colours_raw(root: dict, at: tuple, colours: list[dict], chosen=(),
                 fresh: bool = False) -> bytes:
    """``colours`` (by field names) as the save writes its ``Colours``: the entries it holds,
    in their order, as they are, but the colour of each slot ``chosen`` (each slot's, when
    ``fresh``: the seed's own laid over them); then the new ones, in the shape of one it holds
    (else the game's own, with ``Index`` -1). One it cannot read is kept as it is."""
    held = api.items(_node(root, at), "Colours")
    wanted = {}
    for c in colours:
        wanted.setdefault((c["Palette"]["Palette"], c["Palette"]["ColourAlt"]),
                          [float(v) for v in c["Colour"]])
    parts, done = [], set()
    for e in held:
        c = _colour_of(e)
        slot = (c[0], c[1]) if c is not None else None
        if slot in wanted and (fresh or slot in chosen):
            parts.append(api.dumps(_with(e, "Colour", wanted[slot])))
        else:
            parts.append(api.dumps(e))
        if slot is not None:
            done.add(slot)
    template = held[0] if held else _any_colour(root)
    for (palette, alt), rgba in wanted.items():
        if (palette, alt) in done:
            continue
        if isinstance(template, dict):
            inner = _with(api.get(template, "Palette"), "Palette", palette)
            parts.append(api.dumps(_with(_with(template, "Palette", _with(inner, "ColourAlt",
                                                                          alt)), "Colour", rgba)))
        else:
            parts.append(api.dumps_named({"Palette": {"Palette": palette, "ColourAlt": alt,
                                                      "Index": -1}, "Colour": rgba}))
    return b"[" + b",".join(parts) + b"]"


def _key(obj: dict, name: str) -> str:
    """The key ``obj`` holds the field ``name`` by: its readable name, else the save's hash."""
    if name in obj:
        return name
    hashed = next(iter(json.loads(api.dumps_named({name: 0}))))
    return hashed


def _with(obj: object, name: str, value: object) -> dict:
    out = dict(obj) if isinstance(obj, dict) else {}
    out[_key(out, name)] = value
    return out


def _any_colour(root: dict) -> dict | None:
    """A ``Colours`` entry the save holds anywhere in its looks: the shape a new one takes."""
    for ctx in ("base", "expedition"):
        try:
            psd = _node(root, psd_path(root, ctx))
        except EditError:
            continue
        for look in api.items(psd, "CharacterCustomisationData"):
            for e in api.items(api.get(look, "CustomData"), "Colours"):
                if isinstance(e, dict) and _colour_of(e) is not None:
                    return e
    return None


def _stat_changes(root: dict, now: Ship, wanted: Wanted, said: list) -> list:
    """Each base stat changed, in all three inventories that keep it (the game rolls the same
    into each); the rows and their order kept."""
    changed = {s.sid: _stat_value(wanted.stats[s.sid]) for s in now.stats
               if s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value}
    if not changed:
        return []
    out = []
    for name in STAT_FIELDS:
        rows = api.items(api.get(_node(root, now.where), name), "BaseStatValues")
        for i, row in enumerate(rows):
            sid = str(api.get(row, "BaseStatID") or "").lstrip("^")
            if sid in changed and _float(api.get(row, "Value")) != changed[sid]:
                out.append(api.Replace(tuple(now.where) + (name, "BaseStatValues", i, "Value"),
                                       api.dumps(changed[sid])))
    words = {s.sid: s.words for s in now.stats}
    said += [f"{words[sid].lower()} {_number(v)}" for sid, v in changed.items()]
    return out



def _grid_changes(root: dict, now: Ship, wanted: Wanted, data, said: list) -> list:
    """Each grid's open slots as ``wanted`` sizes it, within its cap for the class chosen."""
    caps = grid_caps(now, wanted.cls or now.cls, data)
    out = []
    for f, n in wanted.sizes.items():
        have = now.valid.get(f, ())
        if n == len(have):
            continue
        if f not in caps:
            raise EditError(f"Its {GRIDS[f].lower()} inventory keeps its size: {NO_CAP}.")
        cells = resized(now, f, n, caps[f])
        at = tuple(now.where) + (f,)
        out.append(api.Replace(at + ("ValidSlotIndices",), api.dumps_named(
            [{"X": x, "Y": y} for x, y in cells])))
        inv = _node(root, at)
        width = max([api.get(inv, "Width") or 0] + [x + 1 for x, _y in cells])
        height = max([api.get(inv, "Height") or 0] + [y + 1 for _x, y in cells])
        if width != api.get(inv, "Width"):
            out.append(_set(root, at, "Width", width))
        if height != api.get(inv, "Height"):
            out.append(_set(root, at, "Height", height))
        said.append(f"{GRIDS[f].lower()} inventory {len(have)} to {n} slots")
    return out


def _charge_words(cls: str | None, most: int | None, n: int, kept: bool) -> str:
    """What is said of ``n`` supercharged slots past the ``most`` the game gives class
    ``cls`` ("" when within it): the game's count is only a warning."""
    if most is None:
        return ("The game data does not say how many supercharged slots the game gives it."
                if not kept else "")
    if n <= most:
        return ""
    gives = (f"The game itself gives {_a(cls + '-class ship')} {most} supercharged "
             f"slot{'s' if most != 1 else ''}")
    return f"{gives}; it keeps its {n}." if kept else f"{gives}; this gives it {n}."


def _charge_changes(root: dict, now: Ship, wanted: Wanted, data, changes: list,
                    said: list, asked: list) -> list:
    """Its technology inventory's supercharged slots as chosen: open slots only; past the
    count the game gives its class (or with no count known) said in ``asked``, never
    refused; other special slots kept. Refused with a change that rewrites them too (a new
    class, a repair), as the repair check refuses one."""
    chosen = list(dict.fromkeys(tuple(c) for c in wanted.charged))
    if set(chosen) == set(now.charged):
        return []
    open_now = set(now.valid.get(TECH, ()))
    if TECH in wanted.sizes:
        caps = grid_caps(now, wanted.cls or now.cls, data)
        if TECH in caps:
            open_now = set(resized(now, TECH, wanted.sizes[TECH], caps[TECH]))
    if any(c not in open_now for c in chosen):
        raise EditError("A supercharged slot chosen is not an open slot of its technology "
                        "inventory.")
    cls = wanted.cls or now.cls
    words = _charge_words(cls, charge_count(now, cls, data), len(chosen), False)
    at = tuple(now.where) + (TECH, "SpecialSlots")
    if any(tuple(c.where)[:len(at)] == at or at[:len(tuple(c.where))] == tuple(c.where)
           for c in changes):
        raise EditError("Choose its supercharged slots and change its class or type, or "
                        "repair it, one at a time: each rewrites its supercharged slots.")
    held = api.items(_node(root, tuple(now.where) + (TECH,)), "SpecialSlots")
    kept = [api.dumps(s) for s in held
            if api.get(s, "Type", "InventorySpecialSlotType") != TECH_BONUS]
    new = [api.dumps_named({"Type": {"InventorySpecialSlotType": TECH_BONUS},
                            "Index": {"X": x, "Y": y}}) for x, y in chosen]
    n = len(chosen)
    said.append(f"{n} supercharged slot{'s' if n != 1 else ''} chosen")
    if words:
        asked.append(words)
    return [api.Replace(at, b"[" + b",".join(kept + new) + b"]")]



# --- a built ship's parts -----------------------------------------------------------------------

def parts_why(ship: Ship, data) -> str:
    """Why the editor offers no parts for ``ship`` ("" when it does)."""
    from . import fabparts
    if not ship.built:
        return "only a Fabricator-built ship has parts to swap"
    if ship.look is None:
        return "this save keeps no look for this slot"
    if not fabparts.slots_of(data, ship.kind_type):
        return "the game data has no Fabricator parts for this type of ship"
    return ""


#: Why only the Fabricator's own types are made Fabricator ships for now: only the 4 ship types
#: the game builds in the Fabricator (not exotics, living ships or Sentinel ships), until what
#: the parts do on the others is known.
FABRICATE_WAIT = ("not known yet for other types: for now only the types the Fabricator builds "
                  "(Fighter, Hauler, Explorer, Solar) are made Fabricator ships")
#: What a ship made a Fabricator ship gives up (groups make it seedless, not
#: authenticated; its trade-in value is halved).
FABRICATE_COST = ("It is then no longer authenticated: it trades in for half its value. Its "
                  "seed, stats, slots and technology stay.")


#: Why a special model (a Golden Vector, a Spooky ship...) is not made a Fabricator ship.
SPECIAL_WAIT = ("a special model is not built from the Fabricator's parts: what they do on it "
                "is not known")


def fabricate_why(ship: Ship, data) -> str:
    """Why ``ship`` cannot be made a Fabricator ship ("" when it can): a seed-built ship of a
    type the Fabricator builds."""
    from . import fabparts
    if ship.corvette:
        return CORVETTE
    if ship.built:
        return "it is a Fabricator ship already"
    if ship.look is None:
        return "this save keeps no look for this slot"
    if not fabparts.slots_of(data, ship.kind_type):
        return FABRICATE_WAIT
    own = type_models(data).get(ship.kind_type or "")
    if not own or own.upper() != ship.model.upper():
        # the parts are for the type's own model; what they do on a special model is not
        # known, and it would lose its authentication
        return SPECIAL_WAIT
    return ""


#: What a ship made a Fabricator ship shows for colours (groups with an
#: empty Colours list show a fixed no-seed palette, neither its seed's nor the Fabricator's).
OWN_COLOURS = "It keeps its own colours."
SEED_COLOURS = ("Its seed's colours are written into its look, so it keeps them (as near as "
                "the game's ship palette allows).")
FIXED_COLOURS = ("This game data has no ship pictures to write its colours from: it will show "
                 "the game's fixed colours for a ship without a seed.")


def fabricate_colours(ship: Ship, wanted: Wanted, data) -> tuple[list | None, str]:
    """The colours a ship made a Fabricator ship gets, by (palette, ColourAlt, rgba), and the
    words that say so: its entry's own when it has them (None: kept as they are), else its
    seed's whole table (the 66 x 5 form the game writes too), else none."""
    if ship.coloured:
        return None, OWN_COLOURS
    table = seed_colours(data, wanted.seed, wanted.legacy)
    if table is None:
        return None, FIXED_COLOURS
    return ([(_palette_name(i), ALTS[k], (*rgba[:3], 1.0)) for i, cols in enumerate(table)
             for k, rgba in enumerate(cols)], SEED_COLOURS)


def fabricating(ship: Ship, wanted: Wanted) -> bool:
    """``wanted`` makes the seed-built ``ship`` a Fabricator ship (parts chosen for it)."""
    return not ship.built and wanted.parts is not None


def ship_parts(ship: Ship, data) -> dict:
    """Each slot's part as the ship holds it (fabparts.chosen_from)."""
    from . import fabparts
    return fabparts.chosen_from(fabparts.slots_of(data, ship.kind_type), ship.groups, ship.cls)


def parts_groups(ship: Ship, wanted: Wanted, data) -> list:
    """The DescriptorGroups the ship shows as ``wanted`` makes it: the parts chosen's written
    groups, else its own."""
    from . import fabparts
    if wanted.parts is None:
        return list(ship.groups)
    made = fabparts.written(fabparts.slots_of(data, ship.kind_type), wanted.parts)
    return made or list(ship.groups)


def _part_changes(root: dict, psd: tuple, now: Ship, wanted: Wanted, data, changes: list,
                  said: list) -> list:
    """The look entry's DescriptorGroups as the parts chosen write them, every slot filled and
    never empty (an empty list makes it a seed-built ship of another look).
    The seed, stats and slots stay; the class is the class code's."""
    from . import fabparts
    made = fabricating(now, wanted)
    why = fabricate_why(now, data) if made else parts_why(now, data)
    if why:
        raise EditError(f"It is not made a Fabricator ship: {why}." if made
                        else f"Its parts cannot be changed: {why}.")
    slots = fabparts.slots_of(data, now.kind_type)
    gap = fabparts.missing(slots, wanted.parts)
    if gap:
        raise EditError("Every slot needs a part (the game builds a ship only so): choose its "
                        + ", ".join(w.lower() for w in gap) + ".")
    groups = fabparts.written(slots, wanted.parts)
    if not groups:
        raise EditError("These parts write no groups: the ship would lose its look.")
    if [g.lstrip("^").upper() for g in groups] == [g.lstrip("^").upper() for g in now.groups]:
        return []
    at = psd + ("CharacterCustomisationData", now.look, "CustomData", "DescriptorGroups")
    if any(tuple(c.where)[:len(at)] == at or at[:len(tuple(c.where))] == tuple(c.where)
           for c in changes):
        raise EditError("Swap its parts and change its colours one at a time: both rewrite "
                        "its look.")
    said.append("made a Fabricator ship" if made else "new parts")
    out = [api.Replace(at, api.dumps(groups))]
    colours = fabricate_colours(now, wanted, data)[0] if made else None
    custom = at[:-1]
    if colours is not None:             # never the empty list's no-seed palette
        out.append(api.Replace(custom + ("Colours",),
                               _colours_raw(root, custom, _entries(colours), (), True)))
    texture = fabricate_texture(now, data, wanted.paint) if made and (
        not now.texture or wanted.paint) else []
    if texture:                         # the one entry the Fabricator writes
        out.append(api.Replace(custom + ("TextureOptions",), api.dumps_named(
            [{"TextureOptionGroupName": f"^{g}", "TextureOptionName": f"^{o}"}
             for g, o in texture])))
        if wanted.paint:                # the paint's own palette
            out.append(_set(root, custom, "PaletteID", painted(now, wanted, data).palette_id))
    return out


# --- its paint (the special paints, such as brushed stealth, metal, rusted or camouflage, as
# options in the dialog): the texture option the Fabricator writes, each with its palette and
# its colour slots in the game data's rules.fabricator_colours -------------------------------

#: Readable words for each texture option (the game data holds no name for them; the unlock
#: items name three: Stealth Paint, Iron Panels, Titan Stripes).
#: Why a ship has no paint: its model has no texture group (Shuttle, Exotic,
#: Living and Sentinel ships).
PAINT_TYPE_WHY = "its model has no paints"
#: The flag a paint record may carry when it is the type's default (nmsdata 1.32.1 adds one;
#: any of these names is read, so the label follows the data as soon as it has it).
PAINT_DEFAULT_KEYS = ("default", "is_default", "fabricator_default", "start")


def _paint_table(data) -> dict:
    try:
        table = data.table(FABRICATOR_TABLE) if data is not None else {}
    except (GameDataError, AttributeError, OSError, ValueError):
        return {}
    return table if isinstance(table, dict) else {}


def paints(kind_type: str | None, data) -> list[tuple[str, str]]:
    """The paints of ``kind_type``: (texture option, its name), in the Fabricator's order. The
    names are the game's (nmsdata 1.32.0 ``label``: Matte, Metallic, Stealth Paint, Ironclad,
    Titan Stripes); the type's default, when the data flags one, "Default
    (Matte)". All are offered: an unlock gates only the Fabricator's list, never the look."""
    found = []
    for key, rec in _paint_table(data).items():
        kind, _sep, option = str(key).partition("|")
        usable = isinstance(rec, dict) and rec.get("enabled", True) and rec.get("texture_group")
        if kind != kind_type or not option or not usable:
            continue
        name = str(rec.get("label") or option.replace("_", " ").title())
        if any(rec.get(k) is True for k in PAINT_DEFAULT_KEYS):
            name = f"Default ({name})"
        at = rec.get("option_index")
        found.append((at if isinstance(at, int) else 99, len(found), option, name))
    return [(option, name) for _a, _n, option, name in sorted(found)]


def paint_of(ship: Ship) -> str:
    """The texture option the ship's look entry holds ("" when none)."""
    return next((o.lstrip("^") for _g, o in ship.texture), "")


def paint_why(ship: Ship, data, fabricate: bool = False) -> str:
    """Why the editor offers no paint for ``ship`` ("" when it does): a Fabricator-built ship
    (or one being made one) of a type with paints."""
    if ship.corvette:
        return CORVETTE
    if not paints(ship.kind_type, data):
        return PAINT_TYPE_WHY
    # a seed-built Fighter, Hauler, Explorer or Solar ship takes it and stays authenticated
    # (tested in game)
    return ""


def painted(ship: Ship, wanted: Wanted, data) -> Ship:
    """``ship`` with the paint ``wanted`` chose: its texture option and that paint's palette."""
    if not wanted.paint or wanted.paint == paint_of(ship):
        return ship
    rec = _paint_table(data).get(f"{ship.kind_type}|{wanted.paint}")
    if not isinstance(rec, dict) or not rec.get("texture_group"):
        return ship
    return replace(ship, texture=((str(rec["texture_group"]), wanted.paint),),
                   palette_id="^" + str(rec.get("palette_id") or ""))


def paint_defaults(ship: Ship, data, have=()) -> dict:
    """The Fabricator's own colours of the paint ``ship`` shows for each of its colour slots
    its look entry does not hold yet (the default indices of rules.fabricator_colours, from the
    paint's palette); {} without the game data's palettes."""
    from . import fabship
    rec = _paint_table(data).get(f"{ship.kind_type}|{paint_of(ship)}")
    if not isinstance(rec, dict):
        return {}
    held = {(p, a) for p, a, _c in have}
    palette = ship.palette_id.lstrip("^") or SHIP_PALETTE
    slots = shipcolours.fabricator_writes(data, ship.kind_type, paint_of(ship)) \
        or rec.get("slots") or ()
    out = {}
    for slot, index in zip(slots, rec.get("defaults") or ()):
        if tuple(slot) in held:
            continue
        rgba = fabship.palette_colour(data, palette, int(index))
        if rgba is not None:
            out[tuple(slot)] = tuple(rgba)
    return out


def _paint_changes(root: dict, psd: tuple, now: Ship, wanted: Wanted, data, said: list) -> list:
    """Its look entry's texture option and palette as the paint chosen has them."""
    why = paint_why(now, data, fabricate=fabricating(now, wanted))
    if why:
        raise EditError(f"Its paint cannot be changed: {why}.")
    new = painted(now, wanted, data)
    if new is now or now.look is None:
        return []
    at = psd + ("CharacterCustomisationData", now.look, "CustomData")
    said.append(f"the paint {dict(paints(now.kind_type, data)).get(wanted.paint, wanted.paint)}")
    if fabricating(now, wanted):        # written with its parts (fabricate_texture)
        return []
    out = [api.Replace(at + ("TextureOptions",), api.dumps_named(
        [{"TextureOptionGroupName": f"^{g}", "TextureOptionName": f"^{o}"}
         for g, o in new.texture]))]
    if now.built:                       # a seed ship's palette stays as its colours have it
        out.append(_set(root, at, "PaletteID", new.palette_id))
    return out


def fabricate_texture(ship: Ship, data, paint: str | None = None) -> list[tuple[str, str]]:
    """The texture option a ship made a Fabricator ship gets when it has none (the
    Fabricator writes one entry; its own type's group): the first option the game data's
    rules.fabricator_colours lists for its type; [] when the data has none (without it its
    Primary, Secondary and Accent were once never offered)."""
    try:
        table = data.table(FABRICATOR_TABLE) if data is not None else {}
    except (GameDataError, AttributeError, OSError, ValueError):
        return []
    for key, rec in (table or {}).items():
        kind, _sep, option = str(key).partition("|")
        usable = isinstance(rec, dict) and rec.get("enabled", True) and rec.get("texture_group")
        if kind == ship.kind_type and option and usable and (not paint or option == paint):
            return [(str(rec["texture_group"]), option)]
    return []



# --- its type (from fighter to hauler, and so on: a reskin is safe within a kind) --------------

#: Each type's kind: within one kind a new model is safe; across kinds what is installed and
#: what survives a load part ways, so it is never offered.
KINDS = {"Alien": "living ship", "Robot": "Sentinel ship"}
KIND_WHY = ("a {to}'s technology is not a {own}'s, and this game data has no table to "
            "convert it with (nmsdata 1.28.0 rules.ship_kind_tech)")


def kind_of(kind_type: str | None) -> str:
    return KINDS.get(kind_type or "", "starship")


def type_models(data) -> dict[str, str]:
    """Each ship type's procedural model (the game data's ``assets.ships``, by class): what a
    type change writes into ``Resource.Filename``; corvettes and freighters left out."""
    try:
        table = data.table("assets.ships") if data is not None else {}
    except GameDataError:
        return {}
    out = {}
    for model, rec in sorted(table.items()):
        cls = rec.get("ship_class") if isinstance(rec, dict) else None
        if cls and cls not in ("Corvette",) and model.upper().endswith("_PROC.SCENE.MBIN") \
                and "/SPACECRAFT/" in model.upper() and cls not in out:
            out[cls] = model
    return out


def type_why(ship: Ship, kind_type: str, data) -> str:
    """Why the type ``kind_type`` is not offered for ``ship`` ("" when it is): a corvette, or
    another kind (a living or Sentinel ship needs a full conversion,
    not built). A Fabricator-built ship may become any type of its kind: its look entry is
    emptied."""
    from . import shipkind
    if ship.corvette:
        return CORVETTE
    if kind_type not in type_models(data):
        return "the game data has no model for it"
    if kind_of(kind_type) != kind_of(ship.kind_type):
        # the full conversion (nmsdata 1.28.0)
        if not shipkind.table(data):
            return KIND_WHY.format(to=kind_of(kind_type), own=kind_of(ship.kind_type))
        living = shipkind.kind_of(kind_type) == "living"
        # a type that exists only in S class sets S itself (s_only_wanted)
        if living and ship.cls not in shipkind.living_classes(data) \
                and not only_in_s(kind_type, data=data):
            return "a living ship is S class only: choose S in Class"
    return ""


def full_roll(ship: Ship, model: str, seed: int | None, data) -> list:
    """What the seed rolls for every row of the new type's table in its class, kind markers
    too, in the table's order: the game's own form."""
    from . import shipkind
    kind = _ship_type(data, model)
    rows = None
    if data is not None and kind and ship.cls:
        rows = shipkind.stat_rows(data, kind, ship.cls)
        rows = rows or upgrades._stats(data, "ShipBaseStatsData", kind, ship.cls)
    return [(sid.lstrip("^"), float(v)) for sid, v in upgrades.roll(upgrades.Rng(seed),
                                                                    rows or [])]


def retyped(ship: Ship, model: str, seed: int | None, data) -> Ship:
    """``ship`` as the model ``model`` makes it before a stat is typed: its type, and its base
    stats the new type's full roll for its class from the seed (never the old
    values; the game removes no row, so the new type's rows only)."""
    kind = _ship_type(data, model)
    new = replace(ship, model=model, kind_type=kind, groups=(), colours=(), texture=(),
                  palette_id="^")
    stats = rolled(new, ship.cls, seed, data) if ship.cls else ()
    return replace(new, stats=tuple(stats))


#: A ship slot's look entry with nothing chosen: the new model's seed look.
EMPTY_LOOK = {"SelectedPreset": "^", "CustomData": {
    "DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
    "BoneScales": [], "Scale": 1.0}}


def _type_change(root: dict, now: Ship, wanted: Wanted, data, changes: list, said: list,
                 named: str) -> tuple:
    """The model of the type chosen, its seed kept (valid); the EMPTY
    look entry, so it takes the new model's seed look and is authenticated (any group would
    make it seedless; leftover colours would recolour it); the new type's full stat roll on
    its three inventories, each stat typed laid in. Its class, slots, technology and name stay.
    The ship as the new type makes it, and what the question says."""
    from . import present
    kind = _ship_type(data, wanted.model)
    why = type_why(now, kind or "", data) if kind else "the game data does not know that model"
    if why:
        raise EditError(f"Its type is not changed: {why}.")
    from . import fabparts
    slots = fabparts.slots_of(data, kind) if kind else []
    # a Fabricator ship to another Fabricator type stays one, with the new type's parts
    # (a fighter switched to the hauler type once lost its parts' selection boxes)
    stays = wanted.parts is not None and bool(slots) and now.built
    if wanted.parts is not None and not stays:
        raise EditError("Swap its parts and change its type one at a time: a new type takes "
                        "the look its seed gives the new model.")
    if stays and fabparts.missing(slots, wanted.parts):
        raise EditError("Every slot needs a part (the game builds a ship only so): choose its "
                        + ", ".join(w.lower() for w in fabparts.missing(slots, wanted.parts))
                        + ".")
    if wanted.colours or wanted.seed_colours:
        raise EditError("Choose its colours and change its type one at a time: a new type "
                        "takes the colours its seed gives the new model.")
    seed = wanted.seed if wanted.seed is not None else now.seed
    new = retyped(now, wanted.model, seed, data)
    words = present.ship_class_name(data, kind) or kind
    changes.append(api.Replace(tuple(now.where) + ("Resource", "Filename"),
                               api.dumps(wanted.model)))
    asked = []
    if stays and now.look is not None:
        psd = psd_path(root, now.context)
        at = psd + ("CharacterCustomisationData", now.look, "CustomData")
        groups = fabparts.written(slots, wanted.parts)
        changes.append(api.Replace(at + ("DescriptorGroups",), api.dumps(groups)))
        texture = fabricate_texture(replace(now, kind_type=kind), data)
        if texture and texture[0][0] not in {g.lstrip("^") for g, _o in now.texture}:
            changes.append(api.Replace(at + ("TextureOptions",), api.dumps_named(
                [{"TextureOptionGroupName": f"^{g}", "TextureOptionName": f"^{o}"}
                 for g, o in texture])))
        new = replace(new, groups=tuple(groups), colours=now.colours, palette_id=now.palette_id,
                      texture=tuple(texture) or now.texture)
    elif now.look is not None and (now.groups or now.colours or now.texture):
        psd = psd_path(root, now.context)
        blank = copies._look_change(psd, _node(root, psd), now.slot, None)
        changes += blank or [api.Replace(psd + ("CharacterCustomisationData", now.look),
                                         api.dumps_named(EMPTY_LOOK))]
        lost = " and ".join(w for w, on in (("its Fabricator parts", now.built),
                                            ("its own colours", bool(now.colours or now.texture)))
                            if on)
        asked.append(f"{lost[:1].upper()}{lost[1:]} are dropped. It takes the look its seed "
                     f"gives {_a(words)}" + (" and is authenticated again (full trade-in "
                                              "value)." if now.built else "."))
    if not now.model.upper().endswith("_PROC.SCENE.MBIN"):
        asked.append("Its special model's own look is lost: it takes the look its seed gives "
                     "the new model, and the game does not give the special ship again.")
        if now.seed == 0:
            asked.append("Its seed is 0, as every such special's is: New seed gives it a look "
                         "of its own.")
    made = "" if named else seed_name(new, seed, data)
    said.append(f"type {words}" + (f" (named '{made}')" if made else ""))
    # the same number check as without a type change
    typed = {s.sid: _stat_value(wanted.stats[s.sid]) for s in new.stats
             if s.sid in wanted.stats and float(wanted.stats[s.sid]) != s.value}
    rows = [(sid, typed.get(sid, v)) for sid, v in full_roll(now, wanted.model, seed, data)]
    if not rows:                        # (a living ship below S has none: its marker would go)
        raise EditError(f"Its type is not changed: the game data has no stats for "
                        f"{_a(f'{now.cls}-class {words}')}.")
    for f in STAT_FIELDS:
        inv = api.get(_node(root, now.where), f)
        if not isinstance(inv, dict):
            continue
        changes.append(api.Replace(tuple(now.where) + (f, "BaseStatValues"), api.dumps_named(
            [{"BaseStatID": f"^{sid}", "Value": v} for sid, v in rows])))
    said += [f"{s.words.lower()} {_number(typed[s.sid])}" for s in new.stats if s.sid in typed]
    asked += _kind_change(root, now, kind, data, changes, said)
    for f, cap in grid_caps(new, new.cls, data).items():
        have = len(now.valid.get(f, ()))
        if have > cap["max_slots"]:
            asked.append(f"Its {GRIDS[f].lower()} inventory has {have} slots, more than "
                         f"{_a(words)} of its class may have ({cap['max_slots']}): the game "
                         "keeps them, but it cannot get more.")
    return new, asked


def _tech_name(data, item: str) -> str:
    try:
        found = data.item(item, "Technology") if data is not None else None
    except (GameDataError, ValueError):
        found = None
    got = getattr(found, "name", "") or item
    return got.title() if got.isupper() else got


def _kind_change(root: dict, now: Ship, kind: str, data, changes: list, said: list) -> list:
    """Its technology for the type ``kind``: across kinds (starship, living, Sentinel) every
    technology and upgrade module through rules.ship_kind_tech's rule for the new kind (the
    stat rows with their marker are the new type's roll, written by the caller), what the new
    kind cannot keep packed into its general inventory; and the new type's own technology it
    lacks installed. What the question says: what is swapped, packed, deleted and installed."""
    from . import shipkind
    to = shipkind.kind_of(kind)
    conv = shipkind.convert(root, tuple(now.where), to, data, now.kind_type, kind)
    # a class change at once wrote the special slots (its supercharged ones added): the
    # damaged slots' blockers are dropped from that list, in its one write
    at = tuple(now.where) + (shipkind.TECH, "SpecialSlots")
    earlier = next((c for c in changes if isinstance(c, api.Replace) and tuple(c.where) == at),
                   None)
    special = api.parse_text(b'{"s":' + earlier.raw + b"}")["s"] if earlier is not None \
        else None
    made = shipkind.changes(root, tuple(now.where), conv, data, special)
    if earlier is not None and any(tuple(c.where) == at for c in made):
        changes.remove(earlier)
    changes += made
    told = shipkind.words(conv, lambda item: _tech_name(data, item))
    if kind_of(kind) == kind_of(now.kind_type):
        if not told:
            return []
        said.append("its new type's own technology")
        text = "; ".join(told)
        return [f"{text[:1].upper()}{text[1:]}."]
    said.append(f"a {shipkind.KIND_WORDS[to]}'s technology")
    return [f"It becomes a {shipkind.KIND_WORDS[to]}: its kind marker is written and "
            + ("; ".join(told) if told else "all its technology fits its new kind") + "."]

