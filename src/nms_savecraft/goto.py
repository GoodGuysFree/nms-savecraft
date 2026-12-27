"""Go there (click a button and appear at that location): the player
of a save loads at a place the save keeps, a planet base, a saved location (a teleporter entry),
a settlement or a save beacon. On a planet: on foot on the ground there, the ship beside them.
In space (a space station's entry, a station base): in that system's station, as Get unstuck.
No Tk here.

The rules follow the game's own behaviour. Go there to a base is confirmed in the game (GGF
2026-12-26); the latitude and longitude trip only partly (the ship's height over the ground,
G86); Go there to a dig a base keeps (:func:`to_dig`) is confirmed in the game (GGF
2026-12-26: on the ground about 2 u from it), to a deleted base's dig not yet:

- **Frames.** Planet bases, ``Base`` / ``ExternalBase`` teleporter entries and save beacons
  (``BaseBuildingObjects``) are kept relative to their planet's centre; settlements,
  ``Settlement`` entries and the player's own positions are in the star system's frame.
- **The planet's centre** comes from the address alone (:mod:`systemgen`, exact in
  all 14 systems of the test saves); in the save's own system it must equal the save's
  ``PlanetPositions``, or nothing is written.
- **On load** the game casts from 60 m above to 60 m below the written point and puts the
  player on the ground; the ship, not hovering, is snapped likewise. So the player is written
  1 m above the place, the ship 30 m beside it, both facing level.
"""
from __future__ import annotations

import dataclasses
import math
import re
from dataclasses import dataclass

from nms_save_vault.core import api

from . import exocraft, loadline, settlements, systemgen, travel
from .edits import Edit, EditError, psd_path

ON_FOOT = "OnFoot"
#: Within this of a place, on its planet and on foot, the player is there already (metres).
NEAR = 100.0
#: A place on a planet lies this near its ground's radius (bases sit 7 m to 1.7 km above it);
#: one farther is on another planet or nowhere, and nothing is written
#: (metres).
BELOW, ABOVE = 5_000.0, 20_000.0
#: Where the ship is put: this far ahead of the player, this far up.
SHIP_AHEAD, SHIP_UP = 30.0, 2.0
#: The teleporter entries Go there takes, by how their Position is kept.
PLANET_LOCAL = frozenset({"Base", "ExternalBase"})
SYSTEM_FRAME = frozenset({"Settlement"})
STATION = frozenset({"Spacestation"})
#: The bases Go there takes: on a planet, or a station in space.
PLANET_BASES = frozenset({"HomePlanetBase"})
SPACE_BASES = frozenset({"PlayerSpaceStationBase", "PlayerSpaceBase"})
BEACON_NAMES = {"^BUILDBEACON": "save beacon", "^BUILDSAVE": "save point"}
#: A Geobay built outside a base of the save's own, by its id: the exocraft it is for, as its
#: ``VehicleOwnership`` slot (geobays left in the
#: wild). SUMMON_GARAGE calls any exocraft owned: no exocraft's Geobay.
GEOBAY_EXOCRAFT = {oid: index for index, ids in exocraft.GEOBAYS.items() for oid in ids}


@dataclass(frozen=True)
class Spot:
    """A place to go to: its words, galaxy, system (VoxelX, VoxelY, VoxelZ, SolarSystemIndex),
    planet (from 1; 0 for a place in space, a station trip) and position, planet-local or in the
    system's frame; ``forward`` faces the player as the place does."""
    to: str
    galaxy: int
    system: tuple[int, int, int, int]
    planet: int
    position: tuple[float, float, float] | None
    local: bool = True
    forward: tuple[float, float, float] | None = None
    # the game whose records hold it: "base" (the main game) or "expedition" (either
    # game's place: the player of the game the save loads goes there)
    game: str = "base"
    # a settlement's name as kept: the load screen's line says it
    settlement: str | None = None
    # what kind of place it is, for what the other game lacks: "base",
    # "other base", "station", "settlement", or a placed beacon's name ("save beacon")
    what: str = ""


def _node(root: dict, where: tuple) -> object:
    """The node at ``where``: names walked as the core reads them, numbers as list places."""
    node: object = root
    for step in where:
        if isinstance(step, int):
            node = node[step] if isinstance(node, list) and 0 <= step < len(node) else None
        else:
            node = api.get(node, step)
    return node


def _vector(value: object) -> tuple[float, float, float] | None:
    if isinstance(value, list) and len(value) >= 3 and all(
            isinstance(c, (int, float)) and not isinstance(c, bool) for c in value[:3]):
        return float(value[0]), float(value[1]), float(value[2])
    return None


def _packed(value: object) -> tuple[int, tuple[int, int, int, int], int] | None:
    number = settlements.number(value)
    if number is None:
        return None
    galaxy, system = travel.from_address(number)
    return galaxy, system, (number >> 52) & 0xF


def _block(value: object) -> tuple[int, tuple[int, int, int, int], int] | None:
    galaxy, system = travel._system_of(value)
    if system is None:
        return None
    planet = api.get(value, "GalacticAddress", "PlanetIndex")
    return galaxy, system, planet if type(planet) is int else 0


def place_at(root: dict, where: tuple) -> Spot:
    """The place the record at ``where`` keeps: a base (``PersistentPlayerBases``), a teleporter
    entry (``TeleportEndpoints``), a settlement (``SettlementStatesV2``) or a save beacon
    (``BaseBuildingObjects``). ``EditError`` for anything else, or one Savecraft cannot take
    the player to."""
    where = tuple(where)
    spot = _place_at(root, where)
    game = "expedition" if where and where[0] == "ExpeditionContext" else "base"
    return dataclasses.replace(spot, game=game) if game != spot.game else spot


def _place_at(root: dict, where: tuple) -> Spot:
    record = _node(root, where)
    field = where[-2] if len(where) >= 2 else ""
    name = api.get(record, "Name")
    name = name if isinstance(name, str) and name.strip() else "unnamed"
    if field == "PersistentPlayerBases":
        kind = api.get(record, "BaseType", "PersistentBaseTypes")
        address = _packed(api.get(record, "GalacticAddress"))
        if address is None or kind not in PLANET_BASES | SPACE_BASES:
            raise EditError("Savecraft cannot take you to this base.")
        galaxy, system, planet = address
        if kind in SPACE_BASES:
            return Spot(f"the system of the base '{name}'", galaxy, system, 0, None,
                        what="base")
        return Spot(f"the base '{name}'", galaxy, system, planet,
                    _vector(api.get(record, "Position")), True,
                    _vector(api.get(record, "Forward")), what="base")
    if field == "TeleportEndpoints":
        kind = api.get(record, "TeleporterType")
        address = _block(api.get(record, "UniverseAddress"))
        if address is None or kind not in PLANET_LOCAL | SYSTEM_FRAME | STATION:
            raise EditError(f"Savecraft cannot take you to a place of the kind '{kind}'.")
        galaxy, system, planet = address
        what = PORT_WHAT.get(kind, "")
        if kind in STATION:
            return Spot(f"the system of the saved location '{name}'", galaxy, system, 0, None,
                        what=what)
        return Spot(f"the saved location '{name}'", galaxy, system, planet,
                    _vector(api.get(record, "Position")), kind in PLANET_LOCAL, what=what)
    if field == settlements.STATES:
        address = _packed(api.get(record, "UniverseAddress"))
        if address is None:
            raise EditError("This settlement does not say where it is.")
        kept = api.get(record, "Name")
        return Spot(f"the settlement '{name}'", *address, _vector(api.get(record, "Position")),
                    False, settlement=kept if isinstance(kept, str) else "", what="settlement")
    if field == "BaseBuildingObjects":
        address = _packed(api.get(record, "GalacticAddress"))
        oid = api.get(record, "ObjectID")
        what = BEACON_NAMES.get(oid) or ("Geobay" if oid in GEOBAY_EXOCRAFT else None)
        if address is None or what is None:
            raise EditError("Savecraft takes you to a save beacon, a save point or a Geobay "
                            "only.")
        return Spot(f"the {what}", *address, _vector(api.get(record, "Position")), True,
                    _vector(api.get(record, "At")), what=what)
    raise EditError("Savecraft cannot take you there.")


#: What a change that moves the player marks, by context: the Assets page's Where you are
#: shows its dot (the red dot).
PLAYER_MARK = {"base": ("BaseContext", "SpawnStateData"),
               "expedition": ("ExpeditionContext", "SpawnStateData")}
#: How the player is, in words, by LastKnownPlayerState: "Save 'X' is <these>".
STATE_WORDS = {"OnFoot": "on foot", "InShip": "in the ship, in space",
               "InShipLanded": "in the ship, landed", "InStation": "in a space station",
               "AboardFleet": "aboard the freighter", "InNexus": "on the Space Anomaly",
               "InVehicle": "in the exocraft", "OnFootInCorvette": "aboard the corvette",
               "OnFootInCorvetteLanded": "aboard the corvette, landed",
               "AbandonedFreighter": "in a derelict freighter"}
_SAVED_LOCATION = re.compile(r"^the saved location '(.*)'$")

#: Where the player's position is kept relative to a ship, the freighter or the Nexus: no
#: place on a planet is where they are.
_ABOARD = frozenset({"AboardFleet", "OnFootInCorvette", "OnFootInCorvetteLanded", "InNexus",
                     "AbandonedFreighter"})
_PLACES = ("PersistentPlayerBases", "TeleportEndpoints", settlements.STATES, "BaseBuildingObjects")


#: How the player is, in a few words: the Saves page's Current location (G86).
SHORT_WORDS = {"OnFoot": "On foot", "InShip": "In the ship",
               "InShipLanded": "In the ship, landed", "InStation": "In a space station",
               "AboardFleet": "Aboard the freighter", "InNexus": "On the Space Anomaly",
               "InVehicle": "In an exocraft", "OnFootInCorvette": "Aboard the corvette",
               "OnFootInCorvetteLanded": "Aboard the corvette, landed",
               "AbandonedFreighter": "In a derelict freighter"}


def short_where(player: dict | None) -> str:
    """How and where the player is (:func:`where_now`), in a few words: "On foot, planet 2",
    "In the ship, in space", "Aboard the freighter"; "" when the save does not say."""
    if not player or not isinstance(player.get("state"), str):
        return ""
    state, planet = player["state"], player.get("planet") or 0
    words = SHORT_WORDS.get(state, state)
    if state not in _ABOARD | {travel.STATION}:
        if planet:
            words += f", planet {planet}"
        elif state == IN_SHIP:
            words += ", in space"
    if player.get("context") == "expedition":
        words += " (expedition)"
    return words


def where_sentence(player: dict, label: str, galaxy_name: str) -> str:
    """Where the player of the save ``label`` ("Main  [S3]") is, in one sentence:
    "Save 'Main [S3]' is on 'Hub' station in Calypso: 3-104D04E9F939", "... is on
    foot at 'The Caspearium E11 R5' in Eissentam: 10-501EFB52C484", "... is on the Space
    Anomaly in Euclid: 1-...". A saved location is named alone ("At the saved location" not
    needed); the address as glyphs.had.sh writes it, the planet's on a planet,
    else the system's, planet 1 (the game never shows a 0)."""
    state, galaxy = player["state"], player["galaxy"]
    address = where_address(player)
    places, stations = [], []
    for _path, words in player.get("there") or ():
        found = _SAVED_LOCATION.match(words)
        places.append(f"'{found.group(1)}'" if found else words)
        if found:
            stations.append(f"'{found.group(1)}'")
    how = STATE_WORDS.get(state, state)
    if state == travel.STATION:
        # the station's saved location; a space base in its system is not where they are
        how = f"on {', '.join(stations)} station" if stations else how
    elif places:
        how = f"{how} at {', '.join(places)}"
    name = " ".join(label.split())
    comma = "," if "," in how else ""      # "in the ship, in space, in Euclid"
    return f"Save '{name}' is {how}{comma} in {galaxy_name}: {address}"


def where_address(player: dict | None) -> str:
    """Where the player is (:func:`where_now`), as glyphs.had.sh writes a place: the galaxy
    counted from 1, then the twelve glyphs, the planet's on a planet, else the system's (planet
    1: the game never shows a 0); "" when the save does not say."""
    if not player or not isinstance(player.get("galaxy"), int) or not player.get("system"):
        return ""
    state, planet = player.get("state"), player.get("planet") or 0
    on_planet = bool(planet) and state not in _ABOARD | {travel.STATION, "InShip"}
    x, y, z, s = player["system"]
    p = planet if on_planet else 0
    return (f"{player['galaxy'] + 1}-{(p & 0xF) or 1:X}{s & 0xFFF:03X}{y & 0xFF:02X}"
            f"{z & 0xFFF:03X}{x & 0xFFF:03X}")


def where_url(player: dict | None) -> str:
    """Where the player is, as its page on glyphs.had.sh (Copy location); ""
    when the save does not say."""
    address = where_address(player)
    return f"https://glyphs.had.sh/{address}" if address else ""


def where_now(root: dict) -> dict:
    """Where the player of the context the game loads is (the Assets page's
    Where you are): {"context", "galaxy", "system" [X, Y, Z, index], "planet" (0: in space),
    "state" (LastKnownPlayerState), "there": [[path, words], ...] the places Go there would
    take them to that they are at already}. {} when the save does not say."""
    context = travel.active_context(root)
    try:
        psd_at = psd_path(root, context)
    except EditError:
        return {}
    psd = _node(root, psd_at)
    spawn = _node(root, psd_at[:-1] + ("SpawnStateData",))
    here = travel.here(root, context)
    state = api.get(spawn, "LastKnownPlayerState")
    if here is None or not isinstance(state, str):
        return {}
    galaxy, system, planet = here[0], tuple(here[1]), here[2]
    player = _vector(api.get(spawn, "PlayerPositionInSystem"))
    centres = [_vector(v) for v in api.items(psd, "PlanetPositions")]
    there = []
    for field in _PLACES:
        for i, record in enumerate(api.items(psd, field)):
            path = psd_at + (field, i)
            try:
                spot = place_at(root, path)
            except EditError:
                continue
            if (spot.galaxy, spot.system) != (galaxy, system):
                continue
            if spot.planet == 0:
                if state == travel.STATION:     # "At the saved location 'X'", not its system
                    there.append([list(path), spot.to.replace("the system of ", "", 1)])
                continue
            if spot.planet != planet or state in _ABOARD or player is None \
                    or spot.position is None or not 1 <= planet <= len(centres) \
                    or centres[planet - 1] is None:
                continue
            point = _add(centres[planet - 1], spot.position) if spot.local else spot.position
            if _norm(_sub(player, point)) < NEAR:
                there.append([list(path), spot.to])
    return {"context": context, "galaxy": galaxy, "system": list(system), "planet": planet,
            "state": state, "there": there}


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b, k: float = 1.0):
    return tuple(x + k * y for x, y in zip(a, b))


def _norm(v) -> float:
    return math.sqrt(sum(c * c for c in v))


def _unit(v):
    n = _norm(v)
    return tuple(c / n for c in v) if n else None


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _level(forward, up):
    """A unit vector perpendicular to ``up``: ``forward`` with its up part taken away, else one
    across the planet."""
    if forward is not None:
        dot = sum(f * u for f, u in zip(forward, up))
        flat = _unit(_sub(forward, tuple(dot * u for u in up)))
        if flat is not None:
            return flat
    return _unit(_cross(up, (1.0, 0.0, 0.0) if abs(up[1]) > 0.99 else (0.0, 1.0, 0.0)))


def _four(v) -> str:
    return api.dumps([float(c) for c in v] + [1.0])


# --- a latitude and longitude on a planet (a galaxy, portal glyphs, then a longitude and
# latitude on that planet; follows the game's own rules; the ship's height tried in the game,
# G86) ----------------------------------------------------------------------------------------

IN_SHIP = "InShip"
#: How far above a typed spot's ground radius the ship is put (metres;
#: 2000 was way too high, G86). The game puts a player in the ship where the save
#: says, with no ground test. With no ground the save knows near the spot: above every hill of
#: the body's kind (a standard planet or moon; a prime planet or any body of a purple system) ...
HIGH_STANDARD, HIGH_PRIME = 1300.0, 2500.0
#: ... else over the highest ground the save knows near it: (within, over it) in metres
NEAR_GROUND = ((500.0, 250.0), (1000.0, 500.0))     # two points 1-2 km apart differed by 801 m
#: Never below the highest sea the body can have, plus 100 m: a water world's (1,500 m), a purple
#: system's high water on any other body but a moon (450 m), else a standard sea (120 m; it
#: covers moons and gas giants too)
FLOOR_WATER, FLOOR_PURPLE, FLOOR_STANDARD = 1600.0, 550.0, 220.0
#: A point counts as ground this far below or above the radius (metres).
GROUND_RANGE = (-50.0, 3000.0)


def floor_of(body: dict, purple: bool, water: bool = False) -> float:
    """The lowest the ship is put over ``body``: the highest sea it can have, plus 100 m
    (``water``: it is a water world, systemgen.water_worlds)."""
    if water:
        return FLOOR_WATER
    if purple and not body.get("is_moon"):
        return FLOOR_PURPLE
    return FLOOR_STANDARD


def _ground_points(root: dict, galaxy: int, system: tuple, planet: int,
                   centre: tuple) -> list[tuple[tuple[float, float, float], str]]:
    """Each place either game of the save keeps on that body, planet-local, with its words:
    bases, what was placed outside them, saved locations, settlements, and the player's own
    spot on foot there."""
    target = (galaxy, tuple(system), planet)
    out: list = []

    def add(v, local: bool, words: str) -> None:
        v = _vector(v)
        if v is not None:
            out.append((v if local else _sub(v, centre), words))

    def named(record, what: str) -> str:            # "the base 'Home'", "a base"
        name = api.get(record, "Name")
        return f"the {what} '{name}'" if isinstance(name, str) and name.strip() else f"a {what}"
    for context in ("base", "expedition"):
        try:
            psd_at = psd_path(root, context)
        except (EditError, KeyError, TypeError):
            continue
        psd = _node(root, psd_at)
        if not isinstance(psd, dict):
            continue
        for record in api.items(psd, "PersistentPlayerBases"):
            kind = api.get(record, "BaseType", "PersistentBaseTypes")
            if kind in ("HomePlanetBase", "ExternalPlanetBase") and \
                    _packed(api.get(record, "GalacticAddress")) == target:
                add(api.get(record, "Position"), True, named(record, "base"))
        for record in api.items(psd, "BaseBuildingObjects"):
            if _packed(api.get(record, "GalacticAddress")) == target:
                what = BEACON_NAMES.get(api.get(record, "ObjectID"), "something you placed")
                add(api.get(record, "Position"), True,
                    f"your {what}" if what in BEACON_NAMES.values() else what)
        for record in api.items(psd, "TeleportEndpoints"):
            kind = api.get(record, "TeleporterType")
            if kind in PLANET_LOCAL | SYSTEM_FRAME and \
                    _block(api.get(record, "UniverseAddress")) == target:
                add(api.get(record, "Position"), kind in PLANET_LOCAL,
                    named(record, "saved location"))
        for record in api.items(psd, settlements.STATES):
            if _packed(api.get(record, "UniverseAddress")) == target:
                add(api.get(record, "Position"), False, named(record, "settlement"))
        spawn = _node(root, psd_at[:-1] + ("SpawnStateData",))
        here = travel.here(root, context)
        if here is not None and (here[0], tuple(here[1]), here[2]) == target and \
                api.get(spawn, "LastKnownPlayerState") == ON_FOOT:
            add(api.get(spawn, "PlayerPositionInSystem"), False, "where you stand now")
    return out


def arrival_height(root: dict, galaxy: int, system: tuple, planet: int, centre: tuple,
                   body: dict, up: tuple, purple: bool) -> tuple[float, float | None, str]:
    """How far above ``body``'s ground radius the ship is put over the direction ``up``: (the
    height, how far over the known ground that is or None, the place that ground is known
    from or ""). Over the highest ground the save knows within 1 km of the spot (250 m over
    it within 500 m, else 500 m); else above every hill of the body's kind; never below its
    kind's sea plus 100 m."""
    radius = body["radius"]
    water = purple and systemgen.water_worlds(travel.address_of(galaxy, system))[planet - 1]
    floor = floor_of(body, purple, water)
    best: tuple[float, float, str] | None = None
    for v, words in _ground_points(root, galaxy, system, planet, centre):
        length = _norm(v)
        if not length or not GROUND_RANGE[0] <= length - radius <= GROUND_RANGE[1]:
            continue
        cos = sum(a * b / length for a, b in zip(v, up))
        away = radius * math.acos(max(-1.0, min(1.0, cos)))
        for within, over in NEAR_GROUND:
            if away <= within:
                high = length - radius + over
                if best is None or high > best[0]:
                    best = (high, over, words)
                break
    if best is None:
        high = HIGH_PRIME if body.get("prime") or purple else HIGH_STANDARD
        return max(high, floor), None, ""
    if best[0] >= floor:
        return best
    # raised to the floor: still over that ground, by more
    return floor, floor - (best[0] - best[1]), best[2]


def latlong(v) -> tuple[float, float]:
    """The latitude and longitude the game shows at the planet-local point ``v`` (degrees): +Y
    is the north pole, longitude 0 the +Z half-plane, +90 at +X."""
    x, y, z = v
    return math.degrees(math.atan2(y, math.hypot(x, z))), math.degrees(math.atan2(x, z))


def unit_at(lat: float, lon: float) -> tuple[float, float, float]:
    """The planet-local direction of a latitude and longitude (the inverse of :func:`latlong`)."""
    p, q = math.radians(lat), math.radians(lon)
    return math.cos(p) * math.sin(q), math.sin(p), math.cos(p) * math.cos(q)


def latlong_text(lat: float, lon: float) -> str:
    """As the game writes it: "+12.34, -56.78"."""
    return f"{lat:+.2f}, {lon:+.2f}"


_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def parse_latlong(text: str) -> tuple[float, float]:
    """The latitude and longitude ``text`` gives, as the game shows them ("+12.34, -56.78";
    a comma or spaces between them). ``ValueError`` in words for the user."""
    parts = [p for p in re.split(r"[,\s]+", text.strip()) if p]
    if len(parts) != 2 or not all(_NUMBER.fullmatch(p) for p in parts):
        raise ValueError("Enter the latitude and the longitude as the game shows them, as "
                         "+12.34, -56.78.")
    lat, lon = float(parts[0]), float(parts[1])
    if not -90 <= lat <= 90:
        raise ValueError("The latitude is from -90 to +90.")
    if not -180 <= lon <= 180:
        raise ValueError("The longitude is from -180 to +180.")
    return lat, lon


def player_latlong(root: dict, context: str | None = None) -> tuple[float, float] | None:
    """The latitude and longitude of the player of ``context`` (the game the save loads) on
    their planet, as the game shows them; None in space, aboard, or when the save does not say."""
    context = context or travel.active_context(root)
    try:
        psd_at = psd_path(root, context)
    except EditError:
        return None
    psd = _node(root, psd_at)
    spawn = _node(root, psd_at[:-1] + ("SpawnStateData",))
    here = travel.here(root, context)
    if here is None or not here[2] or api.get(spawn, "LastKnownPlayerState") in \
            _ABOARD | {travel.STATION}:
        return None
    player = _vector(api.get(spawn, "PlayerPositionInSystem"))
    centres = [_vector(v) for v in api.items(psd, "PlanetPositions")]
    if player is None or not 1 <= here[2] <= len(centres) or centres[here[2] - 1] is None:
        return None
    v = _sub(player, centres[here[2] - 1])
    return latlong(v) if _norm(v) > 0 else None


def body_words(body: dict) -> str:
    """A planet as the user knows it: "planet 2 (Large)", "planet 3 (a moon of planet 2)"."""
    if body.get("is_moon") and body.get("parent_slot") is not None:
        return f"planet {body['slot'] + 1} (a moon of planet {body['parent_slot'] + 1})"
    return f"planet {body['slot'] + 1} ({body.get('size_name', 'a planet')})"


def to_latlong(root: dict, galaxy: int, system: tuple[int, int, int, int], planet: int,
               lat: float, lon: float, context: str = "base", data=None) -> Edit:
    """The edit that has the player of ``context`` load in their ship (:func:`arrival_height`)
    above latitude ``lat``, longitude ``lon`` of ``planet`` (from
    1, moons counted) of ``system`` in ``galaxy``. The ground's height there is not known: on
    foot the player could fall or be in the rock, so they fly down. Asked first.
    ``EditError`` when it cannot be done safely."""
    try:
        travel._in_region(*system)
    except ValueError as exc:
        raise EditError(str(exc)) from None
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise EditError("That is no latitude and longitude.")
    psd_at = psd_path(root, context)
    psd = _node(root, psd_at)
    spawn_at = psd_at[:-1] + ("SpawnStateData",)
    spawn = _node(root, spawn_at)
    universe = api.get(psd, "UniverseAddress")
    here = travel.here(root, context)
    if here is None or not isinstance(api.get(spawn, "LastKnownPlayerState"), str):
        raise EditError("This save does not say where the player is in the way Savecraft knows.")
    address = travel.address_of(galaxy, system)
    computed = systemgen.planet_positions(address)
    bodies = computed["bodies"]
    if not 1 <= planet <= len(bodies):
        raise EditError(f"That system has {len(bodies)} planets and moons: the first glyph "
                        f"{planet:X} names none of them.")
    same_system = (here[0], tuple(here[1])) == (galaxy, tuple(system))
    if same_system:
        saved = [_vector(v) for v in api.items(psd, "PlanetPositions")]
        if saved != [tuple(float(c) for c in v) for v in computed["PlanetPositions"]]:
            raise EditError("The planets of this system are not where Savecraft computes them, "
                            "so it cannot place you on one.")
    body = bodies[planet - 1]
    centre = tuple(float(c) for c in computed["PlanetPositions"][planet - 1])
    purple = systemgen.system(address)["Type"]["value"] == 4
    up = unit_at(lat, lon)
    high, over, near = arrival_height(root, galaxy, system, planet, centre, body, up, purple)
    facing = _level(None, up)
    point = _add(centre, up, body["radius"] + high)
    lengths = {}
    for name in ("ShipTransformUp", "ShipTransformAt"):
        old = _vector(api.get(spawn, name))
        lengths[name] = _norm(old) if old is not None and _norm(old) > 0 else 1.0
    changes = []
    if not same_system:
        changes.append(api.Replace(psd_at + ("PreviousUniverseAddress",), api.dumps(universe)))
    changes.append(api.Replace(psd_at + ("UniverseAddress", "RealityIndex"), api.dumps(galaxy)))
    for name, value in zip(travel._PARTS, (*system, planet)):
        changes.append(api.Replace(psd_at + ("UniverseAddress", "GalacticAddress", name),
                                   api.dumps(value)))
    if not same_system:                 # the new system's, as a save made there keeps
        changes += travel.planet_centres(psd, psd_at, galaxy, system)
    # the ship keeps its size: the game keeps its scale in the lengths of its two directions
    for name, value in (("LastKnownPlayerState", api.dumps(IN_SHIP)),
                        ("PlayerPositionInSystem", _four(point)),
                        ("PlayerTransformAt", _four(facing)),
                        ("ShipPositionInSystem", _four(point)),
                        ("ShipTransformAt", _four(tuple(c * lengths["ShipTransformAt"]
                                                        for c in facing))),
                        ("ShipTransformUp", _four(tuple(c * lengths["ShipTransformUp"]
                                                        for c in up))),
                        ("ShipHovering", api.dumps(False)),
                        ("PlayerDeathRespawnPositionInSystem", _four(point)),
                        ("PlayerDeathRespawnTransformAt", _four(facing))):
        if api.get(spawn, name) is None:
            raise EditError("This save does not say where the player is in the way Savecraft "
                            "knows.")
        changes.append(api.Replace(spawn_at + (name,), value))
    if api.get(psd, "NextLoadSpawnsWithFreshStart") is True:
        changes.append(api.Replace(psd_at + ("NextLoadSpawnsWithFreshStart",), api.dumps(False)))
    line = loadline.written(root, context, data, "ship", galaxy, system, planet)
    if line is not None:                # the load screen's line
        changes.append(line)
    spot = latlong_text(lat, lon)
    glyphs = f"{planet:X}{system[3] & 0xFFF:03X}{system[1] & 0xFF:02X}{system[2] & 0xFFF:03X}" \
             f"{system[0] & 0xFFF:03X}"
    where = " (in the expedition)" if context == "expedition" else ""
    # the purple note for a trip into the system, not within it
    notes = ([] if same_system else [travel.doubt(system, root, context)]) + \
        travel.trip_notes(root, context, galaxy, system)
    if near:
        how = f"flying about {over:,.0f} m above the ground (known from {near}, within 1 km)"
    else:
        how = f"flying at most {high:,.0f} m above the ground (above any hill there)"
    notes.append(f"You arrive in your ship over {spot} on {body_words(body)}, {how}. Fly down: "
                 f"the ship's display and the Analysis Visor show the latitude and longitude.")
    return Edit(f"go to {spot} on {body_words(body)} at portal glyphs {glyphs} in galaxy "
                f"{galaxy + 1}{where}", tuple(changes),
                " ".join(n for n in notes if n) + " " + ASK_END)


def dig_words(dig) -> str:
    """A dig as the user knows it: "a dig 240 u south-east of the base 'Home'"."""
    if not dig.base:
        if dig.near and dig.distance is not None:
            way = f" {dig.direction}" if dig.direction else ""
            return (f"ground left by a deleted base, {dig.distance:,.0f} u{way} of the base "
                    f"'{dig.near}'")
        return "ground left by a deleted base"
    way = f" {dig.direction}" if dig.direction else ""
    return f"a dig {dig.distance:,.0f} u{way} of the base '{dig.base}'"


def to_dig(root: dict, dig, part: str, context: str = "base", data=None) -> Edit:
    """Go there to a dig (terrainstore.Dig) of the part ``part`` ("base" or "expedition"):
    the player of ``context`` (the game the save loads) on foot at the dig's middle, at the
    height of its base (the game puts the player on the ground within 60 m of it, as for a
    base); a deleted base's ground, with no base to tell its height, as the latitude and
    longitude trip: in the ship above it (:func:`to_latlong`). A base's dig is confirmed in
    the game (about 2 u from it); a deleted base's is not yet tried."""
    address = _packed(dig.address)
    if address is None:
        raise EditError("This dig does not say which planet it is on.")
    galaxy, system, planet = address
    if dig.radius is None:
        lat, lon = dig.latlong
        return to_latlong(root, galaxy, system, planet, lat, lon, context, data)
    spot = Spot(dig_words(dig), galaxy, system, planet,
                tuple(c * dig.radius for c in dig.middle), True, None, game=part, what="dig")
    return go_there(root, spot, context, data)


#: The other game's place, said so.
GAME_WORDS = {"base": "the main game's", "expedition": "the expedition's"}
GAME_NAMES = {"base": "the main game", "expedition": "the expedition"}
#: What the user is told before such a trip (the game loads the place as written and nothing
#: moves the player back; these are what differs) ...
#: ... by the kind of place (a base of the other game is not there); {there}: the game whose
#: place it is. A space station is in every game: nothing said.
OTHER_GAME = {
    "base": "The base is in {there} only: you arrive at its place, but it won't be there.",
    "other base": "Another player's base shows only while the game is online.",
    "settlement": "You arrive at the settlement, but it is yours in {there} only.",
    "station": "",
}
#: A placed beacon's (save beacon, save point, Geobay).
OTHER_GAME_PLACED = ("The {what} is in {there} only: you arrive at its place, but it won't be "
                     "there.")
#: A teleporter entry's kind of place, by its TeleporterType.
PORT_WHAT = {"Base": "base", "ExternalBase": "other base", "Spacestation": "station",
             "Settlement": "settlement"}
ASK_END = "Go there anyway?"


def other_game_note(spot: Spot) -> str:
    """What the other game's place ``spot`` lacks in the game the save loads ("" for nothing)."""
    there = GAME_NAMES[spot.game]
    if spot.what in OTHER_GAME:
        return OTHER_GAME[spot.what].format(there=there)
    if spot.what:
        return OTHER_GAME_PLACED.format(what=spot.what, there=there)
    return OTHER_GAME["base"].format(there=there).replace("The base", "It", 1)
#: A visited system whose galaxy is the next visit's, not said.
INFERRED_NOTE = ("The saves do not say this system's galaxy: it is the one of the visit after "
                 "it.")


def to_system(root: dict, destination: travel.Destination, context: str = "base", data=None,
              inferred: bool = False) -> Edit:
    """Go there on a visited system: the player of ``context`` wakes in its station;
    asked first when its galaxy is ``inferred``, and on an expedition as any
    trip there (travel.trip_notes)."""
    edit = travel.wake_in_station(root, destination, context, data)
    if inferred:
        edit = dataclasses.replace(edit, ask=f"{INFERRED_NOTE} {edit.ask or ASK_END}")
    return edit


def go_there(root: dict, spot: Spot, context: str = "base", data=None) -> Edit:
    """The edit that has the player of ``context`` (the game the save loads) load at ``spot``,
    a place of either game: on foot on its ground, the ship beside
    them, or in its system's station for a place in space; the load screen's line says the
    place (``data``: the game data, for the names the game makes up). ``EditError``
    when it cannot be done safely, or the player is there already."""
    if spot.game != context and spot.to.startswith("the "):
        spot = dataclasses.replace(spot, to=f"{GAME_WORDS[spot.game]} {spot.to[4:]}")
    edit = _go_there(root, spot, context, data)
    notes = []
    if spot.game != context and other_game_note(spot):
        notes.append(other_game_note(spot))
    if context != "base":
        if spot.planet:                 # a station trip says them itself (wake_in_station)
            notes += travel.trip_notes(root, context, spot.galaxy, spot.system)
        edit = dataclasses.replace(edit, what=edit.what if edit.what.endswith(
            "(in the expedition)") else f"{edit.what} (in the expedition)")
    if notes:
        edit = dataclasses.replace(edit, ask=" ".join(notes) + " " + (edit.ask or ASK_END))
    return edit


def _go_there(root: dict, spot: Spot, context: str, data) -> Edit:
    try:
        travel._in_region(*spot.system)
    except ValueError as exc:
        raise EditError(str(exc)) from None
    if spot.planet == 0:
        return travel.wake_in_station(root, travel.Destination(spot.to, spot.galaxy, spot.system),
                                      context, data)
    if spot.position is None:
        raise EditError("This place does not say where on its planet it is.")
    psd_at = psd_path(root, context)
    psd = _node(root, psd_at)
    spawn_at = psd_at[:-1] + ("SpawnStateData",)
    spawn = _node(root, spawn_at)
    universe = api.get(psd, "UniverseAddress")
    here = travel.here(root, context)
    player_now = _vector(api.get(spawn, "PlayerPositionInSystem"))
    if here is None or player_now is None or not isinstance(
            api.get(spawn, "LastKnownPlayerState"), str):
        raise EditError("This save does not say where the player is in the way Savecraft knows.")
    computed = systemgen.planet_positions(travel.address_of(spot.galaxy, spot.system))
    bodies = computed["bodies"]
    if not 1 <= spot.planet <= len(bodies):
        raise EditError(f"That system has no planet {spot.planet}.")
    same_system = (here[0], tuple(here[1])) == (spot.galaxy, spot.system)
    if same_system:
        saved = [_vector(v) for v in api.items(psd, "PlanetPositions")]
        if saved != [tuple(float(c) for c in v) for v in computed["PlanetPositions"]]:
            raise EditError("The planets of this system are not where Savecraft computes them, "
                            "so it cannot place you on one.")
    centre = tuple(float(c) for c in computed["PlanetPositions"][spot.planet - 1])
    point = _add(centre, spot.position) if spot.local else spot.position
    away = _norm(_sub(point, centre))
    ground = bodies[spot.planet - 1]["radius"]
    if not ground - BELOW <= away <= ground + ABOVE:
        raise EditError("That place is not on its planet's surface as Savecraft computes it, so "
                        "it cannot place you there.")
    up = _unit(_sub(point, centre))
    if same_system and here[2] == spot.planet and api.get(spawn, "LastKnownPlayerState") == ON_FOOT \
            and _norm(_sub(player_now, point)) < NEAR:
        raise EditError("You are there already.")
    facing = _level(spot.forward, up)
    player = _add(point, up)
    ship = _add(_add(point, facing, SHIP_AHEAD), up, SHIP_UP)
    lengths = {}
    for name in ("ShipTransformUp", "ShipTransformAt"):
        old = _vector(api.get(spawn, name))
        lengths[name] = _norm(old) if old is not None and _norm(old) > 0 else 1.0
    changes = []
    if not same_system:
        changes.append(api.Replace(psd_at + ("PreviousUniverseAddress",), api.dumps(universe)))
    changes.append(api.Replace(psd_at + ("UniverseAddress", "RealityIndex"), api.dumps(spot.galaxy)))
    for name, value in zip(travel._PARTS, (*spot.system, spot.planet)):
        changes.append(api.Replace(psd_at + ("UniverseAddress", "GalacticAddress", name),
                                   api.dumps(value)))
    if not same_system:                 # the new system's, as a save made there keeps
        changes += travel.planet_centres(psd, psd_at, spot.galaxy, spot.system)
    # the ship keeps its size: the game keeps its scale in the lengths of its two directions
    for name, value in (("LastKnownPlayerState", api.dumps(ON_FOOT)),
                        ("PlayerPositionInSystem", _four(player)),
                        ("PlayerTransformAt", _four(facing)),
                        ("ShipPositionInSystem", _four(ship)),
                        ("ShipTransformAt", _four(tuple(c * lengths["ShipTransformAt"]
                                                        for c in facing))),
                        ("ShipTransformUp", _four(tuple(c * lengths["ShipTransformUp"]
                                                        for c in up))),
                        ("ShipHovering", api.dumps(False)),
                        ("PlayerDeathRespawnPositionInSystem", _four(player)),
                        ("PlayerDeathRespawnTransformAt", _four(facing))):
        if api.get(spawn, name) is None:
            raise EditError("This save does not say where the player is in the way Savecraft "
                            "knows.")
        changes.append(api.Replace(spawn_at + (name,), value))
    if api.get(psd, "NextLoadSpawnsWithFreshStart") is True:
        changes.append(api.Replace(psd_at + ("NextLoadSpawnsWithFreshStart",), api.dumps(False)))
    line = loadline.written(root, context, data,
                            "planet" if spot.settlement is None else "settlement", spot.galaxy,
                            spot.system, spot.planet, name=spot.settlement or "",
                            position=_sub(point, centre), centre=centre)
    if line is not None:                # the load screen's line
        changes.append(line)
    return Edit(f"go to {spot.to}", tuple(changes))
