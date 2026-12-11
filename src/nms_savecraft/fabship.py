"""A new Fabricator ship in an empty ship slot (right-click an empty slot and select Fabricate a
Ship: it picks parts at random, ready to be changed).

The record is the game's own (the game data's ``rules.fabricator_ship_template``, nmsdata
1.29.0): the template per type and class with every value the seed decides made here by the
game's rules: the size type from the parts, the slot counts, grids
and cells, the stat roll on all three inventories, the supercharged slots, the Always
technology at the first free cells, the cargo's small bounds, and the look entry as the
Fabricator writes it (the parts' groups, the palette, the group colours at their defaults, one
texture option, Scale 1). Left out on purpose: the seed-weighted technology extras (their picks
are not known, and the game never adds them later) and ``PrimaryShip`` (only "likely" in the
game data; Make it the current ship does that). No Tk here.
"""
from __future__ import annotations

import json
import random

from nms_save_vault.core import api

from . import copies, fabparts, shipcolours
from .edits import Edit, EditError
from .gamedata import GameDataError

TABLE = "rules.fabricator_ship_template"
COLOURS = "rules.fabricator_colours"
#: The Fabricator's types in the order the menu offers them.
ORDER = ("Fighter", "Dropship", "Scientific", "Sail")
#: The ships the game gives in the world, after them (a totally new ship may be of any type;
#: nmsdata 1.31.0): Shuttle, Exotic, Living, Sentinel. Built from their seed: the empty look
#: entry, the seed's look.
ACQUIRED = ("Shuttle", "Royal", "Alien", "Robot")
#: Sentinel ships: where the game puts their supercharged slots is not known.
#: The palette an empty ``PaletteID`` reads (the ship place's).
SHIP_PALETTE = "SHIP"
NO_TEMPLATE = ("this game data has no template for a new Fabricator ship (it comes with "
               "nmsdata 1.29.0)")


class Gen:
    """The game's generator (the stat roll's too), drawing whole
    32-bit numbers: a fresh one for each step, from the ship's seed."""

    def __init__(self, seed: int) -> None:
        lo, hi = seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF
        self.s0 = (lo + (1 if lo == 0 else 0)) & 0xFFFFFFFF
        self.s1 = (((lo << 16) | (lo >> 16)) & 0xFFFFFFFF) ^ hi ^ lo

    def draw(self) -> int:
        x = (self.s0 * 0x5A76F899 + self.s1) & 0xFFFFFFFFFFFFFFFF
        self.s0, self.s1 = x & 0xFFFFFFFF, x >> 32
        return self.s0

    def pick(self, n: int) -> int:
        """0 .. n-1."""
        return (n * self.draw()) >> 32


# --- the game data ------------------------------------------------------------------------------

def _table(data, name: str) -> dict:
    if data is None:
        return {}
    try:
        table = data.table(name)
    except (GameDataError, OSError, ValueError, AttributeError):
        return {}
    return table if isinstance(table, dict) else {}


def template(data, kind_type: str, cls: str) -> dict | None:
    rec = _table(data, TABLE).get(f"{kind_type}|{cls}")
    return rec if isinstance(rec, dict) and rec.get("enabled", True) \
        and isinstance(rec.get("save"), dict) else None


def types(data) -> list[str]:
    """The types a new ship can be: the Fabricator's (a template and its parts), then the
    ships the game gives (a template from nmsdata 1.31.0)."""
    table = _table(data, TABLE)
    have = {k.split("|", 1)[0] for k, v in table.items()
            if "|" in k and isinstance(v, dict) and v.get("enabled", True)}
    return [t for t in ORDER if t in have and fabparts.slots_of(data, t)] + [
        t for t in ACQUIRED if t in have and acquired(data, t)]


def acquired(data, kind_type: str) -> bool:
    """Whether ``kind_type``'s template is a ship the game gives (not the Fabricator's)."""
    return any(isinstance(v, dict) and v.get("source") == "acquired"
               for k, v in _table(data, TABLE).items() if k.startswith(f"{kind_type}|"))


def label(data, kind_type: str) -> str:
    """The word a ship the game gives goes by (its template's label: Shuttle, Exotic, Living,
    Sentinel); "" for the Fabricator's types (the game's own words name them)."""
    return next((str(v.get("label")) for k, v in _table(data, TABLE).items()
                 if k.startswith(f"{kind_type}|") and isinstance(v, dict)
                 and v.get("source") == "acquired" and v.get("label")), "")


def classes_of(data, kind_type: str) -> list[str]:
    """The classes the game gives ``kind_type`` (Exotic and Living S only)."""
    have = {k.split("|", 1)[1] for k, v in _table(data, TABLE).items()
            if k.startswith(f"{kind_type}|") and isinstance(v, dict) and v.get("enabled", True)}
    return [c for c in "CBAS" if c in have]


def why_not(data) -> str:
    """Why no new Fabricator ship is made with ``data`` ("" when one may be)."""
    return "" if types(data) else NO_TEMPLATE


# --- what the seed decides --------------------------------------------------------------------

def size_type(tpl: dict, chosen: dict, shown: set | None = None) -> str:
    """The ``GenerationDataPerSizeType`` row: of the base entries, the chosen parts' and the
    options whose every gate node the look ``shown`` shows (a ship the game gives:
    likely), the highest ``order`` wins; none -> the default."""
    rule = tpl.get("size_type") or {}
    found = [(int(e.get("order", 0)), str(e["size_type"])) for e in rule.get("base") or ()
             if isinstance(e, dict) and e.get("size_type")]
    options = [e for e in rule.get("options") or () if isinstance(e, dict) and e.get("size_type")]
    for e in options:
        gate = {str(g).upper() for g in (e.get("gate") or ())}
        if gate and shown is not None and gate <= shown:
            found.append((int(e.get("order", 0)), str(e["size_type"])))
    if options and shown is None:       # its look not known (no tree): the first option's
        first = min(options, key=lambda e: int(e.get("order", 0)))
        found.append((int(first.get("order", 0)), str(first["size_type"])))
    for slot, item in chosen.items():
        e = ((rule.get("parts") or {}).get(slot) or {}).get(item)
        if isinstance(e, dict) and e.get("size_type"):
            found.append((int(e.get("order", 0)), str(e["size_type"])))
    if not found:
        return str(rule.get("default") or "SciSmall")
    best = max(o for o, _s in found)
    return next(s for o, s in found if o == best)


def count(seed: int, low: int, high: int) -> int:
    """``Min + pick(Max - Min + 1)`` on the first draw of a fresh generator."""
    return low + (((high - low + 1) * Gen(seed).draw()) >> 32)


def grid(n: int, bounds: dict) -> tuple[int, int]:
    """The smallest of the small, standard and large bounds that holds ``n`` cells."""
    for name in ("small", "standard"):
        w, h = bounds[name]
        if n <= w * h:
            return int(w), int(h)
    w, h = bounds["large"]
    return int(w), int(h)


def _filled(rows: list, w: int) -> int:
    return sum(min(len(r), w) for r in rows)


def cells_general(seed: int, n: int, w: int, h: int) -> list[tuple[int, int]]:
    """The general inventory's cells, row by row, left to right."""
    g, rows, r = Gen(seed), [set() for _ in range(h + 1)], 0
    while _filled(rows[:h], w) < n:
        x = g.pick(w - 1)
        rows[r].add(x)
        if _filled(rows[:h], w) < n:
            rows[r].add(x + 1)
        r = r + 1 if r + 1 <= h else 0
    return [(x, y) for y in range(h) for x in sorted(rows[y]) if x < w]


def cells_tech(seed: int, n: int, w: int, h: int) -> list[tuple[int, int]]:
    """The technology inventory's cells, row by row, left to right."""
    g, rows, r = Gen(seed), [set() for _ in range(h + 1)], 0
    while _filled(rows[:h], w) < n:
        k = 1 + g.pick(min(n - _filled(rows[:h], w), w))
        start = g.pick(w - k + 1)
        rows[r].update(range(start, start + k))
        r = r + 1 if r + 1 <= h else 0
    return [(x, y) for y in range(h) for x in sorted(rows[y]) if x < w]


def supercharged(seed: int, n: int, max_index=(9, 2)) -> list[tuple[int, int]]:
    """``n`` TechBonus slots: x = pick(10), y = pick(3), drawn again when taken."""
    g, out = Gen(seed), []
    while len(out) < n:
        at = (g.pick(int(max_index[0]) + 1), g.pick(int(max_index[1]) + 1))
        if at not in out:
            out.append(at)
    return out


def stats(tpl: dict, seed: int) -> list[tuple[str, float]]:
    """The stat roll of the template's rows, in their order."""
    from . import upgrades
    rows = [{"BaseStatID": r["id"], "Min": r["min"], "Max": r["max"]}
            for r in tpl.get("stats") or () if isinstance(r, dict)]
    return [(sid.lstrip("^"), float(v)) for sid, v in upgrades.roll(upgrades.Rng(seed), rows)]


# --- the record ---------------------------------------------------------------------------------

def _rows(rolled: list) -> list[dict]:
    return [{"BaseStatID": f"^{sid}", "Value": v} for sid, v in rolled]


def _xy(cells) -> list[dict]:
    return [{"X": x, "Y": y} for x, y in cells]


def record(tpl: dict, chosen: dict, seed: int, shown: set | None = None,
           charged_too: bool = True) -> dict:
    """The ``ShipOwnership`` entry, by readable names: the template with every generated value
    made from ``seed`` and the parts ``chosen`` (slot -> item; a ship the game gives: none, its
    look ``shown`` instead). ``charged_too``: its supercharged slots written (not for a
    Sentinel ship)."""
    entry = json.loads(json.dumps(tpl["save"]))
    st = size_type(tpl, chosen, shown)
    rule = (tpl.get("size_types") or {}).get(st)
    if not isinstance(rule, dict) and tpl.get("size_types"):   # its look shows no sized part
        rule = next(iter(tpl["size_types"].values()))
    if not isinstance(rule, dict):
        raise EditError(f"The game data has no slot rules for the size {st}.")
    rolled = _rows(stats(tpl, seed))
    n_gen = count(seed, *rule["general"])
    n_tech = count(seed, *rule["technology"])
    gw, gh = grid(n_gen, rule["bounds"])
    tw, th = grid(n_tech, rule["tech_bounds"])
    tech_cells = cells_tech(seed, n_tech, tw, th)
    sc = tpl.get("supercharged") or {}
    charged = supercharged(seed, int(sc.get("count", 0)), sc.get("max_index") or (9, 2)) \
        if charged_too else []
    tech = []
    for at, t in zip(tech_cells, (tpl.get("tech") or {}).get("always") or ()):
        tech.append({"Type": {"InventoryType": "Technology"}, "Id": f"^{t['id']}",
                     "Amount": int(t["amount"]), "MaxAmount": int(t["max_amount"]),
                     "DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False,
                     "Index": {"X": at[0], "Y": at[1]}})
    sw, sh = rule["bounds"]["small"]
    entry["Resource"]["Seed"] = [True, f"0x{seed:016X}"]
    entry["Name"] = ""
    inv, techonly, cargo = entry["Inventory"], entry["Inventory_TechOnly"], entry["Inventory_Cargo"]
    inv.update(BaseStatValues=rolled, ValidSlotIndices=_xy(cells_general(seed, n_gen, gw, gh)),
               Width=gw, Height=gh)
    techonly.update(BaseStatValues=json.loads(json.dumps(rolled)), Slots=tech,
                    ValidSlotIndices=_xy(tech_cells), Width=tw, Height=th,
                    SpecialSlots=[{"Type": {"InventorySpecialSlotType": "TechBonus"},
                                   "Index": {"X": x, "Y": y}} for x, y in charged])
    cargo.update(BaseStatValues=json.loads(json.dumps(rolled)), Width=int(sw), Height=int(sh))
    return entry


def texture_options(data, kind_type: str) -> list[str]:
    """The texture options the Fabricator offers ``kind_type`` (rules.fabricator_colours)."""
    return sorted(k.split("|", 1)[1] for k, v in _table(data, COLOURS).items()
                  if k.startswith(f"{kind_type}|") and isinstance(v, dict)
                  and v.get("enabled", True) and k.split("|", 1)[1])


def palette_colour(data, palette: str, index: int) -> list | None:
    """Colour ``index`` of the customisation palette ``palette`` (the picture set's)."""
    from . import pictures
    held = pictures._set(data)
    if held is None:
        return None
    found = (held[0].custom_data().get("palettes") or {}).get(palette or SHIP_PALETTE)
    cols = found.get("c") if isinstance(found, dict) else None
    if not isinstance(cols, list) or not 0 <= index < len(cols):
        return None
    return [float(v) for v in cols[index][:3]] + [1.0]


def look(data, tpl: dict, kind_type: str, groups: list, option: str) -> dict:
    """The look entry as the Fabricator writes it: the parts' groups, the
    texture option's palette, the group colours at their default indices (left out when the
    game data's pictures do not hold the palette), one TextureOptions entry, Scale 1."""
    entry = json.loads(json.dumps((tpl.get("look") or {}).get("save") or {
        "SelectedPreset": "^", "CustomData": {"BoneScales": [], "Scale": 1.0}}))
    rec = _table(data, COLOURS).get(f"{kind_type}|{option}") or {}
    palette = str(rec.get("palette_id") or "")
    colours = []
    # the slots each group goes to: rules.ship_colour_slots (nmsdata 1.34.1; a Shuttle's, the
    # ones its model reads), else this table's
    slots = shipcolours.fabricator_writes(data, kind_type, option) or rec.get("slots") or ()
    for (pal, alt), index in zip(slots, rec.get("defaults") or ()):
        rgba = palette_colour(data, palette or SHIP_PALETTE, int(index))
        if rgba is not None:
            colours.append({"Palette": {"Palette": pal, "ColourAlt": alt, "Index": -1},
                            "Colour": rgba})
    group = str((tpl.get("look") or {}).get("texture_group") or rec.get("texture_group") or "")
    custom = entry.setdefault("CustomData", {})
    custom.update(DescriptorGroups=list(groups), PaletteID=f"^{palette}", Colours=colours,
                  TextureOptions=[{"TextureOptionGroupName": f"^{group}",
                                   "TextureOptionName": f"^{option}"}] if option else [],
                  Scale=1.0)
    custom.setdefault("BoneScales", [])
    entry.setdefault("SelectedPreset", "^")
    return entry


def new_seed(root: dict, psd_at: tuple, rng=None) -> int:
    """A valid 64-bit seed no other ship of the save has (the game mixes the Fabricator's place
    into it; any seed is a seed)."""
    from . import upgrades
    rng = rng or random.SystemRandom()
    used = {upgrades.seed_of(e) for e in api.items(copies._node(root, psd_at), "ShipOwnership")}
    while True:
        seed = rng.getrandbits(64)
        if seed and seed not in used:
            return seed


def make(root: dict, slot: int, kind_type: str, chosen: dict, data, context: str = "base",
         seed: int | None = None, option: str | None = None, rng=None) -> Edit:
    """The edit that puts a new Fabricator ship of ``kind_type`` with the parts ``chosen``
    (slot -> item) into the empty ship slot ``slot`` (the one right-clicked, not the first
    free one); its class the highest its parts set (the core's). Raises
    ``EditError`` when the slot holds a ship or the data cannot make one."""
    from .shipslots import _psd_at
    slots = fabparts.slots_of(data, kind_type)
    if not slots or fabparts.missing(slots, chosen):
        raise EditError("Every slot needs a part (the game builds a ship only so).")
    cls = fabparts.implied_class(slots, chosen) or "C"
    tpl = template(data, kind_type, cls)
    if tpl is None:
        raise EditError(f"No new Fabricator ship: {NO_TEMPLATE}.")
    psd_at = _psd_at(root, context)
    psd = copies._node(root, psd_at)
    entries = api.items(psd, "ShipOwnership")
    if not isinstance(slot, int) or not 0 <= slot < len(entries):
        raise EditError("That save has no such ship slot.")
    if not copies.is_empty(entries[slot]):
        raise EditError("That slot holds a ship: a new one goes into an empty slot.")
    rng = rng or random.SystemRandom()
    seed = seed if seed is not None else new_seed(root, psd_at, rng)
    named = json.loads(api.dumps_named(record(tpl, chosen, seed)))
    held = next((e for e in entries if isinstance(e, dict) and not copies.is_empty(e)), None)
    if held is not None and set(held) - set(named):
        raise EditError("This save's ships keep fields the game data's Fabricator template "
                        "does not have; it was made by another game version.")
    if held is not None:                # fields this save's ships leave out stay out
        named = {k: v for k, v in named.items() if k in set(held)}
    changes = [api.Replace(psd_at + ("ShipOwnership", slot), json.dumps(named).encode("utf-8"))]
    flags = api.items(psd, "ShipUsesLegacyColours")
    if slot < len(flags) and flags[slot] is not False:
        changes.append(api.Replace(psd_at + ("ShipUsesLegacyColours", slot), api.dumps(False)))
    options = texture_options(data, kind_type)
    if option is None:
        option = rng.choice(options) if options else ""
    entry = look(data, tpl, kind_type, fabparts.written(slots, chosen), option)
    looks = api.items(psd, "CharacterCustomisationData")
    place = copies.look_index(slot)
    if place >= len(looks):
        raise EditError("This save keeps no look for that slot.")
    changes.append(api.Replace(psd_at + ("CharacterCustomisationData", place),
                               api.dumps_named(entry)))
    from . import present               # the game's words: Hauler, Explorer, Solar
    words = present.ship_class_name(data, kind_type) or kind_type
    return Edit(f"create a new Fabricator {words} ({cls} class) in slot {slot + 1}",
                tuple(changes))


# --- a ship the game gives, made new (any type; nmsdata 1.31.0) --------------------------------

def shown_names(data, model: str, seed: int) -> set | None:
    """Every node the seed's look shows on ``model``, by id and name (upper case): what a size
    type's gate names. The tree from rules.ship_model_looks, else the picture set's; None when
    neither holds it."""
    from . import pictures, shiplooks
    from .pictures import descriptor
    m = shiplooks.model_of(data, model)
    tables = m.tables if m is not None else None
    if tables is None:
        held = pictures._set(data)
        tables = held[0].tables if held is not None else None
    scene = model.upper()
    if not tables or scene not in tables:
        return None
    try:
        ids = {str(i).upper() for i in descriptor.resolve(tables, scene, seed)}
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    names = set(ids)

    def walk(groups):
        for g in groups or ():
            for d in g.get("d") or ():
                if descriptor.normalise(str(d.get("i"))).upper() in ids:
                    names.add(str(d.get("n")).upper())
                for child in d.get("c") or ():
                    walk(child)
    for groups in tables.values():
        walk(groups)
    return names


def look_seed(data, model: str, root: dict, psd_at: tuple, rng) -> int:
    """A seed for a new ship the game gives: a look of rules.ship_model_looks picked at random
    (an Exotic, Living or Sentinel), else any free seed (a Shuttle)."""
    from . import shiplooks, upgrades
    m = shiplooks.model_of(data, model)
    used = {upgrades.seed_of(e) for e in api.items(copies._node(root, psd_at), "ShipOwnership")}
    if m is not None:
        for _ in range(64):
            seed = rng.choice(rng.choice(m.looks).seeds)
            if seed not in used:
                return seed
    return new_seed(root, psd_at, rng)


def make_acquired(root: dict, slot: int, kind_type: str, cls: str, data,
                  context: str = "base", seed: int | None = None, rng=None) -> Edit:
    """The edit that puts a new ship the game gives (a Shuttle, Exotic, Living or Sentinel
    ship) of class ``cls`` into the empty ship slot ``slot``: the game's recipe, every
    value from its seed, the empty look entry (the seed's look, authenticated), legacy false,
    no name of its own; a Sentinel ship without supercharged slots. Its question says what is
    likely and what is left out."""
    from . import present
    from .shipslots import _psd_at
    tpl = template(data, kind_type, cls)
    if tpl is None:
        raise EditError("No new ship of this type and class: this game data has no template "
                        "for it (it comes with nmsdata 1.31.0).")
    seeded_fab = not acquired(data, kind_type)     # a Fighter, Hauler... built from its seed
    psd_at = _psd_at(root, context)
    psd = copies._node(root, psd_at)
    entries = api.items(psd, "ShipOwnership")
    if not isinstance(slot, int) or not 0 <= slot < len(entries):
        raise EditError("That save has no such ship slot.")
    if not copies.is_empty(entries[slot]):
        raise EditError("That slot holds a ship: a new one goes into an empty slot.")
    rng = rng or random.SystemRandom()
    model = str(tpl.get("model") or "")
    seed = seed if seed is not None else look_seed(data, model, root, psd_at, rng)
    # a Fabricator type built from its seed (Create ship... with Fabricate not ticked): its size
    # type from the parts its look shows (the Fabricator's table)
    chosen = (fabparts.look_parts(data, fabparts.slots_of(data, kind_type), model, seed)
              if seeded_fab else {})
    # every kind's supercharged slots from Resource.Seed, a Sentinel's too: what the game adds
    # at the first spawn, then keeps as written
    named = json.loads(api.dumps_named(record(tpl, chosen, seed, shown_names(data, model, seed))))
    held = next((e for e in entries if isinstance(e, dict) and not copies.is_empty(e)), None)
    if held is not None and set(held) - set(named):
        raise EditError("This save's ships keep fields the game data's template does not "
                        "have; it was made by another game version.")
    if held is not None:
        named = {k: v for k, v in named.items() if k in set(held)}
    changes = [api.Replace(psd_at + ("ShipOwnership", slot), json.dumps(named).encode("utf-8"))]
    flags = api.items(psd, "ShipUsesLegacyColours")
    if slot < len(flags) and flags[slot] is not False:
        changes.append(api.Replace(psd_at + ("ShipUsesLegacyColours", slot), api.dumps(False)))
    looks = api.items(psd, "CharacterCustomisationData")
    place = copies.look_index(slot)
    if place >= len(looks):
        raise EditError("This save keeps no look for that slot.")
    empty = ((tpl.get("look") or {}).get("save") if not seeded_fab else None) or {
        "SelectedPreset": "^", "CustomData": {"DescriptorGroups": [], "PaletteID": "^",
                                              "Colours": [], "TextureOptions": [],
                                              "BoneScales": [], "Scale": 1.0}}
    changes.append(api.Replace(psd_at + ("CharacterCustomisationData", place),
                               api.dumps_named(empty)))
    words = str((tpl.get("label") if not seeded_fab else "")
                or present.ship_class_name(data, kind_type) or kind_type)
    words += "" if words in ("Shuttle", "Fighter", "Hauler", "Explorer", "Solar") else " ship"
    # no question: Create ship's window is the choice
    return Edit(f"create a new {words} ({cls} class) in slot {slot + 1}", tuple(changes))
