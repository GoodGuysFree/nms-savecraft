"""What the windows show of an asset: its type and galaxy in the game's words, and its copies
badge (UI decision U3). No Tk here, so it is tested without a window.

Names come from the game's data (:class:`gamedata.GameData`); without it, or for something it
does not know, a readable form of the save's own id is shown instead.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace

from nms_save_vault.core import api

from . import namegen
from .assets import AssetIndex, Copy
from .gamedata import GameData, GameDataError, plain

#: (kind, the list's name, one of them), in api.ASSET_KINDS order.
KINDS = (
    ("ship", "Ships", "Ship"), ("corvette", "Corvettes", "Corvette"),
    ("multitool", "Multi-tools", "Multi-tool"), ("freighter", "Freighters", "Freighter"),
    ("frigate", "Frigates", "Frigate"), ("pilot", "Squadron pilots", "Squadron pilot"),
    ("exocraft", "Exocraft", "Exocraft"), ("companion", "Companions", "Companion"),
    ("egg", "Eggs", "Egg"), ("base", "Bases", "Base"), ("location", "Saved locations", "Saved location"),
    # Savecraft's own rows, not the core's assets (settlements in Assets, even if with minimal
    # features)
    ("settlement", "Settlements", "Settlement"),
    # save beacons and save points placed outside a base (for Go there)
    ("beacon", "Save beacons", "Save beacon"),
    # Geobays built outside the save's own bases
    ("geobay", "Geobays", "Geobay"),
    # every system the player was in, over every save and vault version
    ("system", "Systems visited", "System"),
)
#: Where a visited system's row was named (visited.SOURCES), as the card says it.
SYSTEM_SOURCES = {"visited": "the save's list of visits", "teleport": "a teleporter",
                  "base": "a base", "trade": "a market", "address": "where the player was"}
#: A save beacon's or save point's type, by its object id.
BEACON_TYPES = {"^BUILDBEACON": "Save beacon", "^BUILDSAVE": "Save point"}
PLURAL = {k: p for k, p, _s in KINDS}
SINGULAR = {k: s for k, _p, s in KINDS}
assert tuple(PLURAL)[:len(api.ASSET_KINDS)] == api.ASSET_KINDS, "a kind the windows do not name"

BASE_TYPES = {"HomePlanetBase": "Planet base", "FreighterBase": "Freighter base",
              "PlayerSpaceBase": "Space base", "PlayerSpaceStationBase": "Space station base"}
TELEPORTERS = {"Base": "Base", "ExternalBase": "Another player's base", "Spacestation": "Space station",
               "Freighter": "Freighter", "Settlement": "Settlement"}
#: The groups of saved locations on the Assets page, by the save's TeleporterType, in the order
#: they are listed under Saved locations (a save can hold almost 2,000 locations: grouped like
#: space stations, other people's bases); any other type is in "Other". Your own bases'
#: teleport entries are "Base teleporters" (a tester took "Your bases" for the Bases list; and
#: "Base teleporters" is as wide as "Other Players' Bases").
LOCATION_GROUPS = (("Base", "Base teleporters"), ("ExternalBase", "Other players' bases"),
                   ("Spacestation", "Space stations"), ("Freighter", "Freighters"))
#: The types of saved locations in no group, nor in "Other": a settlement's, as Settlements, a
#: kind of its own, lists the settlement (no need to show
#: settlements twice).
LOCATIONS_LISTED_APART = ("Settlement",)
_WORDS = re.compile(r"(?<=[a-z])(?=[A-Z])")


def readable(game_id: str | None) -> str:
    """``DeepSpaceCommon`` -> ``Deep space common``, ``BONECAT`` -> ``Bonecat``."""
    if not game_id:
        return ""
    words = _WORDS.sub(" ", game_id.replace("_", " ")).strip()
    return words[:1].upper() + words[1:].lower()


def game_text(data: GameData | None, *ids: object) -> str:
    """The first of ``ids`` the game has text for, markup removed; "" when none has. Text the
    game writes in capitals (``EXPLORER``) is shown in title case."""
    if data is None:
        return ""
    for text_id in ids:
        if not isinstance(text_id, str) or not text_id:
            continue
        try:
            text = plain(data.text(text_id)).strip()
        except GameDataError:
            return ""
        if text and text != text_id:
            return text.title() if text.isupper() else text
    return ""


def _record(data: GameData | None, table: str, record_key: object) -> dict:
    if data is None or not isinstance(record_key, str):
        return {}
    try:
        found = data.table(table).get(record_key)
    except GameDataError:
        return {}
    return found if isinstance(found, dict) else {}


#: A ship class shown otherwise than the game's text for it (the Sentinel ship, "Salvaged" in
#: the game's stats, is "Salvaged/Interceptor").
SHIP_CLASS_SHOWN = {"Robot": "Salvaged/Interceptor"}


def _class_name(data: GameData | None, table: str, enum: object) -> str:
    if table == "assets.ship_classes" and data is not None and enum in SHIP_CLASS_SHOWN:
        return SHIP_CLASS_SHOWN[enum]
    rec = _record(data, table, enum)
    return game_text(data, rec.get("name_lower_id"), rec.get("name_id")) or readable(
        enum if isinstance(enum, str) else "")


def own_or_generated(asset: api.Asset, data: GameData | None) -> str:
    """``asset``'s own name, else the one the game makes up for it; "" when neither is known
    (never its type, as :func:`version_name` falls back to: a name a save keeps)."""
    if asset.name:
        return asset.name
    try:
        return generated_name(SimpleNamespace(asset=asset, gen=None), data)
    except Exception:  # noqa: BLE001 - a name is words only
        return ""


def ship_class_name(data: GameData | None, ship_class: object) -> str:
    """A ship class (``Royal``, as the save names it) as the game calls it (Exotic)."""
    return _class_name(data, "assets.ship_classes", ship_class)


def _reward_name(data: GameData | None, record: dict) -> str:
    """A model only ever given as one reward (Golden Vector) is named by it; a model shared
    with ordinary ships is not."""
    rewards = record.get("rewards") or []
    names = {r.get("name_id") for r in rewards if isinstance(r, dict)}
    if len(names) == 1 and None not in names:
        return game_text(data, next(iter(names)))
    return ""


def type_name(data: GameData | None, asset: api.Asset) -> str:
    """What kind of thing ``asset`` is, as the game calls it: Fighter, Roamer, Planet base."""
    kind, model = asset.kind, asset.model
    if kind in ("ship", "corvette"):
        rec = _record(data, "assets.ships", (model or "").upper())
        return _reward_name(data, rec) or (_class_name(data, "assets.ship_classes", rec.get(
            "ship_class")) if rec.get("ship_class") else "") or SINGULAR[kind]
    if kind == "multitool":
        return _reward_name(data, _record(data, "assets.multitools", (model or "").upper())) \
            or SINGULAR[kind]
    if kind == "freighter":
        ids = _record(data, "assets.freighters", (model or "").upper()).get("ai_model_ids") or []
        return "Capital freighter" if any("CAP" in str(i) for i in ids) else "Freighter"
    if kind == "frigate":
        return readable(model) or SINGULAR[kind]
    if kind == "pilot":
        rec = _record(data, "assets.ships", (model or "").upper())
        ship = _class_name(data, "assets.ship_classes", rec.get("ship_class")) if rec else ""
        return f"Pilot ({ship})" if ship else SINGULAR[kind]
    if kind == "exocraft":
        return vehicle_name(data, asset.index) or SINGULAR[kind]
    if kind in ("companion", "egg"):
        return readable(model) or SINGULAR[kind]
    if kind == "base":
        return BASE_TYPES.get(model or "", readable(model) or SINGULAR[kind])
    if kind == "location":
        return TELEPORTERS.get(model or "", readable(model) or SINGULAR[kind])
    if kind == "beacon":
        return BEACON_TYPES.get(model or "", SINGULAR[kind])
    if kind == "geobay":
        from .goto import GEOBAY_EXOCRAFT
        exo = vehicle_name(data, GEOBAY_EXOCRAFT.get(model or ""))
        return f"{exo} Geobay" if exo else SINGULAR[kind]
    return SINGULAR.get(kind, readable(kind))


def vehicle_name(data: GameData | None, index: int | None) -> str:
    """The exocraft in slot ``index`` of ``VehicleOwnership``: Roamer, Nomad, ...; "" unknown,
    and for the cut Hovercraft (never named: exocraft.never_owned)."""
    from . import exocraft
    if data is None or index is None or exocraft.never_owned("exocraft", index, data):
        return ""
    try:
        vehicles = data.table("assets.vehicles")
    except GameDataError:
        return ""
    for rec in vehicles.values():
        if isinstance(rec, dict) and rec.get("index") == index:
            return game_text(data, rec.get("name_lower_id"), rec.get("name_id"))
    return ""


def galaxy_name(data: GameData | None, galaxy: int | None) -> str:
    """Euclid, Hilbert, ...: the game's text names the first ten; the rest have the names the
    game makes up (namegen.galaxies, "Rerasmutul"); numbered only
    when the game data has neither (an older set)."""
    if galaxy is None:
        return ""
    short = _record(data, "assets.galaxies", str(galaxy)).get("short_name")
    if isinstance(short, str) and short:
        return short
    gen = namegen.of(data)
    words = gen.galaxies if gen is not None and gen.galaxies else []
    word = words[galaxy] if 0 <= galaxy < len(words) else None
    return word if isinstance(word, str) and word else f"Galaxy {galaxy + 1}"


#: The letter of a platform in a save's short code, as NMS Save Vault writes it ("S9", "X4").
PLATFORM_LETTERS = {"steam": "S", "xbox": "X", "gog": "G"}


#: The folder GOG keeps its saves in, laid out as Steam's (the Vault's GOG_ACCOUNT_DIR).
GOG_FOLDER = "DefaultUser"


def platform_key(place) -> str:
    """"gog" for GOG's Steam-format folder, else the save's platform ("steam", "xbox")."""
    if place.platform == "steam" and Path(place.folder).name == GOG_FOLDER:
        return "gog"
    return place.platform


#: A platform as NMS Save Vault names it, by platform_key.
PLATFORM_NAMES = {"steam": "Steam", "gog": "GOG", "xbox": "Xbox"}


def platform_name(place) -> str:
    """"Steam", "GOG" or "Xbox": the save's platform as NMS Save Vault names it."""
    key = platform_key(place)
    return PLATFORM_NAMES.get(key, key.title())


def place_code(place, account: int | None = None) -> str:
    """A live save's platform and slot, short, as NMS Save Vault writes it:
    "S9", "X4", "G9"; "S2.9" for slot 9 of the second of several accounts of one platform."""
    letter = PLATFORM_LETTERS.get(platform_key(place), place.platform[:1].upper())
    return f"{letter}{account}.{place.slot}" if account else f"{letter}{place.slot}"


def galaxy_text(data: GameData | None, galaxy: int | None) -> str:
    """How a galaxy is shown: its number and its name, "1-Euclid"; the
    number alone when the game data names none; "" for none."""
    if galaxy is None:
        return ""
    name = galaxy_name(data, galaxy)
    return f"{galaxy + 1}-{name}" if name and name != f"Galaxy {galaxy + 1}" else str(galaxy + 1)


def race_name(data: GameData | None, race: object) -> str:
    return _class_name(data, "assets.races", race) if race else ""


def shown_name(copy: Copy, data: GameData | None) -> str:
    """The player's name for it, else the name the game makes up for it
    (:func:`generated_name`), else its type (an unnamed ship is "Fighter"). An egg as the game
    shows it, its own name inside."""
    if copy.asset.kind == "egg":
        return generated_name(copy, data) or copy.asset.name or type_name(data, copy.asset)
    return copy.asset.name or generated_name(copy, data) or type_name(data, copy.asset)


def species_name(copy: Copy, data: GameData | None) -> str:
    """A companion's species: the name its save keeps, else as the game makes it up from
    its SpeciesSeed and GenusSeed; "" when it cannot be told."""
    held = copy.gen
    if held and held[0] == "pet":       # its own name's time first
        held = held[2:]
    if held and held[0] == "species":   # the name the save keeps: a game text id, or a name
        name = held[1] if isinstance(held[1], str) else ""
        return plain(data.text(name)) if data is not None and name else name
    gen = namegen.of(data) if held and held[0] == "creature" else None
    if gen is None:
        return ""
    try:
        return gen.creature(int(held[1], 16), int(held[2], 16))
    except (KeyError, ValueError, IndexError, TypeError):
        return ""


def version_name(asset: api.Asset, names: dict | None, data: GameData | None) -> str:
    """``asset``'s name as one save version holds it (the History page's comparison): its own,
    else the one the game makes up from what ``names`` (the version's
    ``saveindex.Facts.names``) keeps for it, else its type."""
    from . import saveindex
    gen = (names or {}).get(saveindex.name_key(asset))
    made = generated_name(SimpleNamespace(asset=asset, gen=gen), data)
    if asset.kind == "egg":                 # as the game shows it, its own name inside
        return made or asset.name or type_name(data, asset)
    return asset.name or made or type_name(data, asset)


def generated_name(copy: Copy, data: GameData | None) -> str:
    """The name the game shows for ``copy``'s asset when the player did not name it: a ship's
    or a corvette's (by its seed and class), a multi-tool's, the freighter's, a frigate's;
    a companion's own, an egg's title and subtitle (both), a pilot's "Pilot: <name>" (as the
    game shows it). "" for another kind, or when the game data has no name tables."""
    gen = namegen.of(data)
    a = copy.asset
    if gen is None:
        return ""
    if a.kind == "system":              # the game's name for the system
        from . import visited
        system = a.facts.get("system") if isinstance(a.facts, dict) else None
        return gen.system(visited.address(copy.galaxy, tuple(system))) \
            if copy.galaxy is not None and system else ""
    try:
        if a.kind in ("ship", "corvette"):
            seed = a.facts.get("seed") if isinstance(a.facts, dict) else None
            if not seed:
                return ""
            cls = _record(data, "assets.ships", a.model or "").get("ship_class")
            index = namegen.SHIP_CLASSES.index(cls) if cls in namegen.SHIP_CLASSES else 2
            return gen.ship(int(seed, 16), index)
        held = copy.gen
        if not held:
            return ""
        if held[0] == "multitool":
            return gen.multitool(int(held[1], 16), (a.model or "").upper() in namegen.STAFF_MODELS)
        if held[0] == "freighter":
            return gen.freighter(int(held[1], 16) if held[1] else None)
        if held[0] == "frigate":
            cls = a.model if a.model in namegen.FRIGATE_CLASSES else "Combat"
            return gen.frigate(int(held[1], 16), namegen.FRIGATE_CLASSES.index(cls))
        if held[0] == "pet" and a.model and held[1]:
            return gen.pet(a.model, int(held[1]))
        if held[0] == "egg" and a.model and (held[1] or a.name):
            title = plain(gen.egg_title(a.model)).strip()
            title = title.title() if title.isupper() else title     # as game_text shows capitals
            # its own name, when it has one, in the subtitle (the game shows
            # "Companion Egg - <renamed-name>'s Genetic Material")
            sub = gen.egg_subtitle(a.model, int(held[1] or 0), own=a.name or "")
            return f"{title} - {plain(sub)}"
        if held[0] == "pilot":
            race = namegen.npc_race(str(a.facts.get("npc") or "")) if isinstance(a.facts, dict) \
                else None
            return plain(gen.pilot_label(int(held[1], 16), race)) if race is not None else ""
    except (KeyError, ValueError, IndexError, TypeError):
        return ""
    return ""


def copies_text(index: AssetIndex, copy: Copy) -> str:
    """The copies badge: "also in 2 other saves - 5 earlier in vault"; ""
    when neither."""
    parts = []
    n = index.elsewhere(copy)
    if n:
        parts.append(f"also in {n} other save{'s' if n != 1 else ''}")
    m = index.earlier_states(copy)
    if m:
        parts.append(f"{m} earlier in vault")
    return "  -  ".join(parts)


#: Kinds a save has one of in use: never said to be in use (the freighter).
ONE_IN_USE = frozenset({"freighter"})


def in_use(asset: api.Asset) -> bool | None:
    """Whether ``asset`` is the one of its kind in use, where that tells something; None
    where it does not (no such thing, or a kind a save has one of)."""
    return None if asset.kind in ONE_IN_USE else asset.current


#: Where a thing the player carries or commands is, on its card (multi-tools, companions:
#: "with you").
CARRIED = {"ship": "With you", "corvette": "With you", "multitool": "With you",
           "companion": "With you", "exocraft": "With you", "freighter": "With you",
           "pilot": "In your squadron", "frigate": "In your fleet"}


def _address_parts(address: object) -> tuple[int, int, int, int, int] | None:
    """(planet, system, Y, Z, X) of a base's address as the core gives it (hex: planet,
    system, galaxy, Y, Z, X from the top); None when it is none."""
    try:
        value = int(str(address), 16)
    except (TypeError, ValueError):
        return None
    return ((value >> 52) & 0xF, (value >> 40) & 0xFFF, (value >> 24) & 0xFF,
            (value >> 12) & 0xFFF, value & 0xFFF)


def coordinates(address: object) -> str:
    """The galactic coordinates a signal booster shows, "0A1F:0080:0D6B:0079" (X, Y, Z,
    system); "" for no address."""
    parts = _address_parts(address)
    if parts is None:
        return ""
    _planet, system, y, z, x = parts

    def signed(v: int, bits: int) -> int:
        return v - (1 << bits) if v >= 1 << (bits - 1) else v
    return (f"{signed(x, 12) + 0x7FF:04X}:{signed(y, 8) + 0x7F:04X}:"
            f"{signed(z, 12) + 0x7FF:04X}:{system:04X}")


def portal_glyphs(address: object) -> str:
    """The portal's twelve glyphs as hex digits, "10790156C220" (planet, system, Y, Z, X);
    "" for no address. Never a 0 for the planet: the game shows 1 for a system too, and a 0
    gives an Atlas transport error."""
    parts = _address_parts(address)
    if parts is None:
        return ""
    planet, system, y, z, x = parts
    return f"{planet or 1:X}{system:03X}{y:02X}{z:03X}{x:03X}"


def glyphs_url(copy: Copy) -> str:
    """The page of ``copy``'s place on glyphs.had.sh, "https://glyphs.had.sh/1-10790156C220"
    (its galaxy counted from 1, as the site counts, and its twelve glyphs); "" for a thing with
    no place of its own."""
    glyphs = portal_glyphs(copy.asset.address) if copy.asset.address else ""
    if not glyphs or copy.galaxy is None:
        return ""
    return f"https://glyphs.had.sh/{copy.galaxy + 1}-{glyphs}"


def location_text(copy: Copy, data: GameData | None, location: str = "") -> str:
    """Where ``copy`` is, for its card: a base's or a saved location's galaxy and
    coordinates, "With you" for what the player carries, ``location`` for an egg (the
    inventory holding it); "" when not known."""
    a = copy.asset
    if a.kind in CARRIED:
        return CARRIED[a.kind]
    if a.kind == "egg":
        return location
    galaxy = galaxy_text(data, copy.galaxy)
    at = coordinates(a.address)
    return ", ".join(p for p in (galaxy, f"coordinates {at}" if at else "") if p)


def egg_places(stacks, owners: dict, chests: dict | None = None) -> dict:
    """(place, context, egg number) -> where that egg's item (^EGG<n>) is, named as the
    Inventories page names it ("Exosuit", "Ship: Swift - cargo", "Container 3 - Eggs");
    ``owners``: (place, context, owner, index) -> the owner's shown name; ``chests``: (place,
    context, field) -> a storage container's own name. The first found of each."""
    out: dict = {}
    chests = chests or {}
    for s in stacks:
        held = _EGG_ITEM.fullmatch(str(s.item).lstrip("^"))
        if held is None:
            continue
        key = (s.place, s.context, int(held.group(1)))
        if key not in out:
            out[key] = inventory_label(s.owner, s.field,
                                       owners.get((s.place, s.context, s.owner, s.index), ""),
                                       chest_name=chests.get((s.place, s.context, s.field)))
    return out


_EGG_ITEM = re.compile(r"EGG(\d+)")


def facts(copy: Copy, data: GameData | None, lives_in: str = "",
          location: str = "") -> list[tuple[str, str]]:
    """The detail card's rows for ``copy``, in the order shown; ``lives_in`` names its save
    (the window's label for it); ``location`` where an egg is (:func:`egg_places`)."""
    a = copy.asset
    rows = [("Type", type_name(data, a))]
    if a.cls:
        rows.append(("Class", a.cls))
    species = species_name(copy, data)
    if species:
        rows.append(("Species", species))
    if in_use(a) is not None:
        rows.append(("In use", "yes" if a.current else "no"))
    rows.append(("Lives in", lives_in or f"{copy.save_name or 'unnamed save'}  "
                                         f"[{place_code(copy.place)}]"))
    if a.context == "expedition":
        rows.append(("Context", "Expedition"))
    where = location_text(copy, data, location)
    if where:
        rows.append(("Location", where))
    f = a.facts
    if a.kind == "frigate":
        if f.get("race"):
            rows.append(("Crew", race_name(data, f["race"])))
        if f.get("expeditions") is not None:
            rows.append(("Expeditions", f"{f['expeditions']:,}"))
    if a.kind == "pilot" and f.get("rank") is not None:
        rows.append(("Rank", str(f["rank"])))
    if a.kind in ("companion", "egg"):
        if f.get("biome"):
            rows.append(("Biome", game_text(data, f"BIO_{f['biome'].upper()}") or readable(f["biome"])))
        if f.get("type"):
            rows.append(("Temperament", readable(f["type"])))
    if a.kind == "base" and f.get("parts") is not None:
        rows.append(("Parts", f"{f['parts']:,}"))
    if a.kind == "corvette" and f.get("layout_parts") is not None:
        rows.append(("Parts", f"{f['layout_parts']:,}"))
    if a.kind == "location" and f.get("favourite"):
        rows.append(("Favourite", "yes"))
    if a.kind == "settlement" and f.get("population") is not None:
        rows.append(("Population", f"{f['population']:,}"))
    if a.kind == "system":
        planets = f.get("planets") or []
        rows.append(("Planets visited", ", ".join(map(str, planets)) if planets else "none known"))
        if f.get("inferred"):
            rows.append(("Galaxy", "the one of the visit after it (the save does not say)"))
        if f.get("first_seen"):
            rows.append(("First seen", time.strftime("%Y-%m-%d", time.localtime(
                f["first_seen"]))))
        rows.append(("Named by", ", ".join(SYSTEM_SOURCES.get(s, s)
                                          for s in f.get("sources") or [])))
    if a.kind in ("beacon", "geobay") and f.get("placed"):
        rows.append(("Placed", time.strftime("%Y-%m-%d %H:%M", time.localtime(f["placed"]))))
    glyphs = portal_glyphs(a.address) if a.address else ""
    if glyphs:
        rows.append(("Portal glyphs", glyphs))
    return rows


#: A ship's and a multi-tool's base stats, as the game names them and in its order (the game
#: data's own text names SHIP_AGILE "Hyperdrive" too: rules.inventory BaseStats).
STAT_WORDS = {"ship": (("SHIP_DAMAGE", "damage"), ("SHIP_SHIELD", "shield"),
                       ("SHIP_HYPERDRIVE", "hyperdrive"), ("SHIP_AGILE", "maneuverability")),
              "multitool": (("WEAPON_DAMAGE", "damage"), ("WEAPON_MINING", "mining"),
                            ("WEAPON_SCAN", "scanning"))}
STAT_WORDS["corvette"] = STAT_WORDS["ship"]
#: Kept among the stats, not a stat: the living ship's and the Sentinel ship's marks.
NOT_STATS = frozenset({"ALIEN_SHIP", "ROBOT_SHIP"})


def _stats_shown(kind: str, stats: list | None) -> list[tuple[str, str, float]]:
    """(the card's words, the stat's id, its value) of a ship's or a multi-tool's base stats,
    the game's order first, one the game adds later by its id; none for another kind."""
    words = STAT_WORDS.get(kind)
    if not words or not stats:
        return []
    order = {sid: n for n, (sid, _w) in enumerate(words)}
    named = dict(words)
    shown = sorted((r for r in stats if r[0] not in NOT_STATS),
                   key=lambda r: order.get(r[0], len(order)))
    return [(f"Base {named.get(sid) or sid.split('_', 1)[-1].lower()}", sid, value)
            for sid, value in shown]


def stat_rows(kind: str, stats: list | None) -> list[tuple[str, str]]:
    """The card's rows of a ship's or a multi-tool's base stats (need 35): "Base damage",
    "47.3"; each one's range is a tip on it (:func:`stat_tips`)."""
    return [(words, f"{value:,.1f}") for words, _sid, value in _stats_shown(kind, stats)]


def stat_tips(kind: str, stats: list | None, ranges: dict | None, cls: str | None,
              who: str = "", fixed=()) -> dict[str, str]:
    """Each base stat's range for its type and class ``cls`` (need 36), by the card's words:
    "S class: 50 to 75", shown only while the mouse is over the stat (a tip only). ``ranges``:
    each stat's (Min, Max). A stat rolled to one value is said for its type, ``who``
    (:func:`stat_type_words`): "0 for fighters" when it is that value in every class
    (``fixed``), else "0 for C class fighters" (never more than "0 for fighters")."""
    ranges = ranges or {}
    if not cls:
        return {}
    tips = {}
    for words, sid, _value in _stats_shown(kind, stats):
        if sid not in ranges:
            continue
        low, high = ranges[sid]
        if low != high:
            tips[words] = f"{cls} class: {low:g} to {high:g}"
        elif not who:
            tips[words] = f"{cls} class: {low:g}"
        else:
            tips[words] = f"{low:g} for {who}" if sid in fixed else \
                f"{low:g} for {cls} class {who}"
    return tips


#: The game-data stat types, as the hover names them (plural): a ship's by its type, a
#: multi-tool's by its kind of multi-tool.
STAT_TYPE_WORDS = {
    "ship": {"Fighter": "fighters", "Dropship": "haulers", "Scientific": "explorers",
             "Shuttle": "shuttles", "Royal": "exotics", "Alien": "living ships",
             "Sail": "solar ships", "Robot": "interceptors", "Corvette": "corvettes"},
    "multitool": {"Pistol": "pistols", "Rifle": "rifles", "Pristine": "pristine multi-tools",
                  "Royal": "exotic multi-tools", "Alien": "alien multi-tools",
                  "Robot": "sentinel multi-tools", "Staff": "staves", "Atlas": "atlas staves",
                  "AtlasBlue": "atlas staves", "AtlasYellow": "atlas staves"}}
STAT_TYPE_WORDS["corvette"] = STAT_TYPE_WORDS["ship"]


def stat_type_words(kind: str, types) -> str:
    """``types`` (upgrades.stat_types) in the hover's words: "fighters"; several types that
    roll alike (a multi-tool its stats fit more than one of): "multi-tools like this one"."""
    types = tuple(types or ())
    if not types:
        return ""
    if len(types) > 1:
        return f"{SINGULAR.get(kind, kind).lower()}s like this one"
    return STAT_TYPE_WORDS.get(kind, {}).get(types[0]) or f"{readable(types[0]).lower()}s"


OWNERS = {"exosuit": "Exosuit", "ship": "Ship", "multitool": "Multi-tool", "exocraft": "Exocraft",
          "freighter": "Freighter", "storage": "Storage", "grave": "Grave"}
#: The cargo inventories: the game no longer uses them (inventory_edits.retired).
_PART = {"Inventory": "", "Inventory_TechOnly": "technology", "Inventory_Cargo": "unused cargo",
         "FreighterInventory": "", "FreighterInventory_TechOnly": "technology",
         "FreighterInventory_Cargo": "unused cargo", "Store": "", "WeaponInventory": "",
         "GraveInventory": ""}
_STORAGE = {"CorvetteStorageInventory": "Corvette Workshop Cache", "RocketLockerInventory": "Trade Rocket",
            "FishPlatformInventory": "Cold Storage",
            # the game's own: "DISMANTLED BASE COMPONENTS" on a planet base and on
            # the freighter; the trade rocket launched sells what it holds
            "ChestMagicInventory": "Base Salvage Capsule (planet)",
            "ChestMagic2Inventory": "Base Salvage Capsule (freighter)", "FishBaitBoxInventory": "Bait box",
            "FoodUnitInventory": "Nutrient Ingestor", "CookingIngredientsInventory":
                "Nutrient Processor ingredients"}
_CHEST = re.compile(r"Chest(\d+)Inventory")
#: The game's colour markup in a name: "<RED>REDS</>".
_MARKUP = re.compile(r"</?[A-Za-z0-9_]*>")
#: The name a storage container has until the player names it.
_UNNAMED_CONTAINER = "BLD_STORAGE_NAME"
_SURROGATE = re.compile(r"[\ud800-\udfff]")


def container_name(raw: object) -> str:
    """A storage container's name as the player gave it, without the game's colour markup,
    invalid bytes as U+FFFD and at most 128 characters, as the core keeps a ship's name;
    "" while it has none of its own."""
    if not isinstance(raw, str) or raw.strip() == _UNNAMED_CONTAINER:
        return ""
    return _SURROGATE.sub(chr(0xFFFD), _MARKUP.sub("", raw)).strip()[:128]


#: The colour each of the game's text styles gives a name it opens ("<RED>REDS<>"), by its
#: tag: the 72 styles with a colour in metadata/ui/specialstylesdata.mbin, NMS 7.16 (an alpha
#: below 1 and an animation left out).
NAME_COLOURS = {
    "TRA": "#8BF567", "WAR": "#FF4826", "EXP": "#DDB7FF", "DIP": "#FFD787", "BUI": "#B4D2FF",
    "ATLAS": "#BE9BFF", "TRANS_TRA": "#8BF567", "TRANS_WAR": "#FF4826", "TRANS_EXP": "#DDB7FF",
    "TRANS_DIP": "#FFD787", "TRANS_BUI": "#B4D2FF", "TRANS_ATLAS": "#BE9BFF", "GREEN": "#00FF00",
    "RED": "#FF776F", "CONSOLE": "#FFFFFF", "AMT_MAX": "#FFFFFF", "AMT_LESS": "#FFFFFF",
    "STAT": "#FFC323", "POS_AVG": "#00FF3C", "NEU_AVG": "#E7E7E7", "NEG_AVG": "#FF003C",
    "COMMODITY": "#FFBC25", "TECHNOLOGY": "#ADCDF5", "FUEL": "#FF776F", "TRADE": "#8BF567",
    "TRADEABLE": "#8BF567", "SPECIAL": "#BE9BFF", "EXOTIC": "#BE9BFF", "TITLE": "#ACACAC",
    "RARE": "#DDB7FF", "CR_TITLE": "#FFD787", "CR_HEAD": "#FFD787", "DISC_STAT": "#E3AA28",
    "VAL_ON": "#FFFFFF", "WIKI_HIGH": "#FFFFFF", "VAL_NO": "#000000", "VAL_OFF": "#FFC35E",
    "HIGHLIGHT": "#FFBC25", "MISSIONPRIMARY": "#FFBC25", "MISSIONSECOND": "#D8D8D8",
    "EARTH": "#A9C3E5", "STELLAR": "#FFFFB7", "CATALYST": "#FFBA56", "METAL": "#DBD9CE",
    "FLORA": "#8AF567", "PLAYER_01": "#E1B83C", "PLAYER_02": "#6F82CC", "PLAYER_03": "#7AB85F",
    "PLAYER_04": "#CA5F5D", "TRADE_SPECIALS": "#FBBA36", "VISOR": "#46FFFF",
    "GAL_MODE_SELECT": "#FFFFFF", "GAL_MODE_OPTION": "#FFFFFF", "GAL_MODE_BLOCK": "#FFFFFF",
    "GAL_TITLE_YOU": "#F97F20", "GAL_TITLE_VISIT": "#BBBBBB", "PLAYER_00": "#C7C7C7",
    "TITLE_BRIGHT": "#C8C8C8", "PET0": "#8BF567", "PET1": "#FFBC25", "PET2": "#2E87FF",
    "PET3": "#D5161A", "PET4": "#6008A0", "PET5": "#FF7F30", "EXPED": "#D5B265",
    "DARK_TECH": "#82ADE3", "STORY_HIGH": "#FFFFE9", "GREY": "#7F7F7F", "ORANGE_DARK": "#E67223",
    "RED_DARK": "#C13028", "GREEN_DARK": "#4FA02D", "BLUE_DARK": "#3551BE",
}
_NAME_TAG = re.compile(r"<([A-Za-z0-9_]+)>")
#: Where the game data carries those once the export has them (the table above goes stale
#: on a game update):
#: "<TAG>" -> {"colour": "#RRGGBB"}. Until then the table above stands.
NAME_COLOURS_TABLE = "rules.name_colours"
_HEX_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")


def name_colours(data=None) -> dict:
    """The colour each text style gives a name, by its tag: the game data's
    (:data:`NAME_COLOURS_TABLE`) where the export has it, else :data:`NAME_COLOURS`."""
    try:
        table = data.table(NAME_COLOURS_TABLE) if data is not None else None
    except (AttributeError, OSError, ValueError):     # GameDataError: as if not there
        table = None
    if isinstance(table, dict):
        found = {str(tag).upper(): r["colour"] for tag, r in table.items()
                 if isinstance(r, dict) and isinstance(r.get("colour"), str)
                 and _HEX_COLOUR.fullmatch(r["colour"])}
        if found:
            return found
    return NAME_COLOURS


def container_colour(raw: object, data=None) -> str | None:
    """The colour a storage container's name shows in, "#RRGGBB": of its first mark that opens
    a colour ("<RED>REDS</>": "#FF776F"; the game's container list upper-cases a name, so
    "<red>" too); None for a name with none, or with marks the game gives no colour (a
    swatch by its name). ``data``: :func:`name_colours`."""
    if not isinstance(raw, str):
        return None
    colours = name_colours(data)
    return next((colours[tag.upper()] for tag in _NAME_TAG.findall(raw)
                 if tag.upper() in colours), None)


def inventory_label(owner: str, field_name: str, owner_name: str = "", *,
                    chest_name: str | None = None) -> str:
    """"Exosuit", "Exosuit technology", "Ship: Swift - cargo"; a storage container with its
    own name, ``chest_name``: "Container 3 - Ores", else "Container 3" (Chest4Inventory: the
    game numbers its containers from 0; the names are shown everywhere)."""
    if owner == "storage":
        chest = _CHEST.fullmatch(field_name)
        if chest:
            number = int(chest.group(1)) - 1                # the game's CONTAINER0-9
            return f"Container {number} - {chest_name}" if chest_name else f"Container {number}"
        return _STORAGE.get(field_name, readable(field_name.removesuffix("Inventory")))
    head = OWNERS.get(owner, readable(owner))
    if owner_name.casefold() == head.casefold():
        owner_name = ""                 # an unnamed multi-tool: not "Multi-tool: Multi-tool"
    if owner_name:
        head = f"{head}: {owner_name}"
    part = _PART.get(field_name, readable(field_name))
    return f"{head} - {part}" if part and owner_name else f"{head} {part}" if part else head


#: An inventory's part in its title ("Ship: Dimensional Fissure - Tech").
_TITLE_PART = {"technology": "Tech", "unused cargo": "Cargo (no longer used by the game)"}


def inventory_part(owner: str, field_name: str) -> str:
    """Which of its owner's inventories this is, in its title's word: "Tech", "Cargo (no
    longer used by the game)"; ""
    for the owner's general one (and a storage container's)."""
    if owner == "storage":
        return ""
    part = _PART.get(field_name, readable(field_name))
    return _TITLE_PART.get(part, part)


def inventory_title(owner: str, field_name: str, owner_name: str = "", *,
                    chest_name: str | None = None) -> str:
    """The Inventories page's title for an inventory: "Ship: Dimensional Fissure - Tech",
    "Exosuit - Tech", "Exosuit", "Container 3", "Container 3 - REDS"."""
    if owner == "storage":
        return inventory_label(owner, field_name, chest_name=chest_name)
    head = OWNERS.get(owner, readable(owner))
    if owner_name and owner_name.casefold() != head.casefold():
        head = f"{head}: {owner_name}"
    part = inventory_part(owner, field_name)
    return f"{head} - {part}" if part else head


def shows_amount(kind: str | None, item) -> bool:
    """Whether a slot's numbers are shown: not on a technology the game does not recharge,
    which the game shows without numbers whatever the save holds (not "-1/100",
    in Find items either)."""
    return not (kind == "Technology" and item is not None
                and not getattr(item, "chargeable", True))


def slot_text(x: int | None, y: int | None) -> str:
    """Where a slot is in its inventory, counted from 1 as people count: "column 9, row 1" for
    the save's X 8, Y 0; "" when it has no place."""
    if not isinstance(x, int) or not isinstance(y, int):
        return ""
    return f"column {x + 1}, row {y + 1}"


def amount_text(amount: object, most: object) -> str:
    """"1,674 / 9,999" (UI decision U6), or the amount alone when the limit is unknown."""
    if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount < 0:
        return ""                       # a technology the game marks as not charged has -1
    shown = f"{amount:,}" if isinstance(amount, int) else f"{amount:,.0f}"
    if isinstance(most, (int, float)) and not isinstance(most, bool) and most > 0:
        return f"{shown} / {most:,}" if isinstance(most, int) else f"{shown} / {most:,.0f}"
    return shown


def ago_text(seconds: float) -> str:
    """How long ago, as people say it: "just now", "5 minutes ago", "3 hours ago", "2 days ago",
    "4 months ago", "2 years ago" (one of each in the singular)."""
    days = seconds / 86400
    if seconds < 60:
        return "just now"
    n, unit = (int(seconds // 60), "minute") if seconds < 3600 else \
        (int(seconds // 3600), "hour") if days < 1 else \
        (int(days), "day") if days < 60 else \
        (int(days // 30), "month") if days < 365 else (int(days // 365), "year")
    return f"{n} {unit}{'' if n == 1 else 's'} ago"


def saved_text(saved_at: float | None, now: float | None = None) -> str:
    """When a save was last saved, and how long ago (a tester's note: "show each save's
    date (how old a save is)"): "2026-12-05 14:30 (2 days ago)"; "" for none. The
    date first, so the column sorts by it."""
    if not saved_at:
        return ""
    now = time.time() if now is None else now
    return (f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(saved_at))} "
            f"({ago_text(max(0.0, now - saved_at))})")


def copies_short(index: AssetIndex, copy: Copy) -> str:
    """The copies badge for a table cell: "2 elsewhere, 5 earlier in vault"."""
    parts = []
    n, m = index.elsewhere(copy), index.earlier_states(copy)
    if n:
        parts.append(f"{n} elsewhere")
    if m:
        parts.append(f"{m} earlier in vault")
    return ", ".join(parts)


def item_label(raw: str) -> str:
    """An item id for people: a hashed id (six bytes that are not text) as hex digits, its
    ``#seed`` kept; any other id as it is."""
    data = raw.encode("utf-8", "surrogateescape")
    try:
        data.decode("utf-8")
        return raw
    except UnicodeDecodeError:
        head, sep, tail = data.partition(b"#")
        return head.hex().upper() + (sep + tail).decode("utf-8", "replace")
