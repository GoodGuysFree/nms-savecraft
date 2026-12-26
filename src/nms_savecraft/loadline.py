"""The line the game's load screen shows under a save's name: ``PlayerStateData.SaveSummary``
The game makes it only when it saves, from where the player is, so a save Savecraft moved
(Go there, Get unstuck) still said the old place on the load screen. Savecraft
writes the new place's line as the game would: in the save's language, with the place's names
(a name the player gave it, else the one the game makes up), cut as the game cuts it.

The load screen reads the line from the save's meta, which the Vault core keeps equal to the
save's own when an edit changes it. No Tk here.
"""
from __future__ import annotations

import math
import re

from nms_save_vault.core import api

from . import namegen
from .edits import psd_path

#: The game's English lines, for a game-data set without them.
ENGLISH = {
    "UI_SAVE_SUMMARY_IN_SHIP": "In the %SYSTEM% system",
    "UI_SAVE_SUMMARY_IN_STATION": "Aboard %STATION%",
    "UI_SAVE_SUMMARY_IN_FREIGHTER": "On freighter (%FREIGHTER%)",
    "UI_SAVE_SUMMARY_IN_NEXUS": "Aboard the Space Anomaly",
    "UI_SAVE_SUMMARY_ABAND_FREIGHTER": "Aboard a derelict freighter",
    "UI_SAVE_SUMMARY_ATLAS": "In the presence of the Atlas",
    "UI_SAVE_SUMMARY_ON_BASE": "Within %BASE%",
    "UI_SAVE_SUMMARY_ON_SETTLEMENT": "Settlement of %SETTLEMENT%",
    "UI_SAVE_SUMMARY_PLANET_OUTPOST": "On Planet (%PLANET%)",
    "UI_SAVE_SUMMARY_ON_FOOT": "On Planet (%PLANET%)",
    "UI_SAVE_SUMMARY_IN_SEASON": "On the %SEASON% Expedition",
}
IN_SHIP, IN_STATION = "UI_SAVE_SUMMARY_IN_SHIP", "UI_SAVE_SUMMARY_IN_STATION"
ON_BASE, ON_SETTLEMENT = "UI_SAVE_SUMMARY_ON_BASE", "UI_SAVE_SUMMARY_ON_SETTLEMENT"
ON_FOOT = "UI_SAVE_SUMMARY_ON_FOOT"
#: The game keeps this many bytes of the line.
LIMIT = 127
#: An own planet base this near the player (metres) makes the line its ...
BASE_NEAR = 100.0
#: ... else a settlement of the planet this near.
SETTLEMENT_NEAR = 400.0
DISCOVERIES = ("DiscoveryManagerData", "DiscoveryData-v1", "Store", "Record")


def _pattern(template: str) -> re.Pattern:
    return re.compile("^" + ".*".join(re.escape(p) for p in re.split(r"%[A-Z]+%", template))
                      + "$", re.S)


def templates(data, old: str) -> dict | None:
    """The lines of the save's language: of the language its line ``old`` is in (the game
    data's own, then English); the game data's when it has none yet; None when ``old`` is in
    none of them (the line is left as it is)."""
    sets = []
    if data is not None:
        own = {k: data.text(k) for k in ENGLISH}
        if all(isinstance(v, str) and v and v != k for k, v in own.items()):
            sets.append(own)
    sets.append(ENGLISH)
    if not old:
        return sets[0]
    return next((s for s in sets if any(_pattern(t).match(old) for t in s.values())), None)


def cut(text: str) -> str:
    """``text`` within :data:`LIMIT` bytes of UTF-8, never half a letter."""
    return text.encode("utf-8")[:LIMIT].decode("utf-8", "ignore")


def _num(v: object) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v, 16) if v.lower().startswith("0x") else int(v)
        except ValueError:
            return None
    return None


def _ua(galaxy: int, system: tuple[int, int, int, int], planet: int = 0) -> int:
    from .travel import address_of     # travel writes the line too
    return address_of(galaxy, system, planet)


def _discovered(root: dict, kind: str, ua: int) -> dict | None:
    return next((r for r in api.items(root, *DISCOVERIES)
                 if api.get(r, "DD", "DT") == kind and _num(api.get(r, "DD", "UA")) == ua), None)


def _given(record: dict | None) -> str | None:
    name = api.get(record, "DM", "CN") if record is not None else None
    return name if isinstance(name, str) and name.strip() else None


def _gen(data):
    return namegen.of(data) if data is not None else None


def system_name(root: dict, data, galaxy: int, system: tuple) -> str | None:
    """The name the save gave the system, else the game's (None without the game data's)."""
    ua = _ua(galaxy, system)
    given = _given(_discovered(root, "SolarSystem", ua))
    if given:
        return given
    gen = _gen(data)
    return gen.system(ua) if gen is not None else None


def planet_name(root: dict, data, galaxy: int, system: tuple, planet: int,
                elsewhere: dict | None = None) -> str | None:
    """The name the save gave the planet, else the one ``elsewhere`` holds for it (the names
    given in the player's other saves, saveindex.given_planet_names), else the game's from its
    discovery's seed; None when none of them can be told."""
    ua = _ua(galaxy, system, planet)
    record = _discovered(root, "Planet", ua)
    given = _given(record)
    if given:
        return given
    if elsewhere and elsewhere.get(ua):
        return elsewhere[ua]
    if record is None:
        return None
    seeds = api.get(record, "DD", "VP")
    seed = _num(seeds[0]) if isinstance(seeds, list) and seeds else None
    gen = _gen(data)
    return gen.planet(seed) if gen is not None and seed is not None else None


def station_name(root: dict, data, galaxy: int, system: tuple) -> str | None:
    gen = _gen(data)
    if gen is None:
        return None
    return gen.station(_ua(galaxy, system), system_name(root, data, galaxy, system))


def _near_base(psd: object, ua: int, position) -> str | None:
    """The name of the own planet base nearest ``position`` (planet-local) on the planet at
    ``ua``, within :data:`BASE_NEAR`, as the game picks it (its name as kept, also empty)."""
    best = None
    for base in api.items(psd, "PersistentPlayerBases"):
        if api.get(base, "BaseType", "PersistentBaseTypes") != "HomePlanetBase" or \
                _num(api.get(base, "GalacticAddress")) != ua:
            continue
        at = api.get(base, "Position")
        if not (isinstance(at, list) and len(at) >= 3):
            continue
        away = math.dist([float(c) for c in at[:3]], position[:3])
        if away <= BASE_NEAR and (best is None or away < best[0]):
            name = api.get(base, "Name")
            best = (away, name if isinstance(name, str) else "")
    return None if best is None else best[1]


def _near_settlement(psd: object, ua: int, position, centre) -> str | None:
    """The name of the settlement of the planet at ``ua`` nearest ``position`` (planet-local),
    within :data:`SETTLEMENT_NEAR`; settlements keep their place in the system's frame
    (``centre``: the planet's centre there)."""
    best = None
    for town in api.items(psd, "SettlementStatesV2"):
        if _num(api.get(town, "UniverseAddress")) != ua:
            continue
        at = api.get(town, "Position")
        if not (isinstance(at, list) and len(at) >= 3):
            continue
        away = math.dist([float(c) - float(o) for c, o in zip(at[:3], centre)], position[:3])
        if away <= SETTLEMENT_NEAR and (best is None or away < best[0]):
            name = api.get(town, "Name")
            best = (away, name if isinstance(name, str) else "")
    return None if best is None else best[1]


def written(root: dict, context: str, data, where: str, galaxy: int, system: tuple,
            planet: int = 0, *, name: str = "", position=None, centre=None) -> api.Replace | None:
    """The change that writes the line of the player of ``context`` once at ``where``:
    "station" (woken in the system's station), "settlement" (``name``'s) or "planet" (on foot
    at ``position``, planet-local; ``centre``: the planet's centre in the system's frame). As
    the game picks it: an own base near, else a settlement near (or the one gone to), else the
    planet. None when the line stays: on an expedition (the game says the expedition's), in a
    language Savecraft does not know, or when it says that already."""
    if context != "base":
        return None
    at = psd_path(root, context)
    old = api.get(root, *at, "SaveSummary")
    if not isinstance(old, str):
        return None
    lines = templates(data, old)
    if lines is None:
        return None

    def in_system() -> str:
        sysname = system_name(root, data, galaxy, system)
        return lines[IN_SHIP].replace("%SYSTEM%", sysname) if sysname else ""

    if where == "station":
        station = station_name(root, data, galaxy, system)
        text = lines[IN_STATION].replace("%STATION%", station) if station else in_system()
    elif where == "ship":               # in the ship, flying (go to a latitude and longitude)
        text = in_system()
        if not text:
            return None
    else:
        psd, ua = api.get(root, *at), _ua(galaxy, system, planet)
        base = _near_base(psd, ua, position) if position is not None else None
        town = name if where == "settlement" else _near_settlement(psd, ua, position, centre) \
            if position is not None and centre is not None else None
        if base is not None:
            text = lines[ON_BASE].replace("%BASE%", base)
        elif town is not None:
            text = lines[ON_SETTLEMENT].replace("%SETTLEMENT%", town)
        else:
            here = planet_name(root, data, galaxy, system, planet)
            text = lines[ON_FOOT].replace("%PLANET%", here) if here else in_system()
    text = cut(text)
    return None if text == old else api.Replace(at + ("SaveSummary",), api.dumps(text))
