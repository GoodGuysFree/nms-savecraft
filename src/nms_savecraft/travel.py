"""Get unstuck (roadmap phase 10, user need #13): the player wakes up in a space station, of
the system they are in or of one they keep something in (their freighter, a base, a saved
location). No Tk here.

Only where the save says the player is changes: the state they were last in
(``SpawnStateData.LastKnownPlayerState`` becomes ``InStation``) and, for another system, the
address (``UniverseAddress``; the one left becomes ``PreviousUniverseAddress``, as a warp leaves
it). No position is written: a station is where the game puts a player in every system, and
it places them there on loading (in-game check G19).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from nms_save_vault.core import api

from .edits import Edit, EditError, _set, psd_path

STATION = "InStation"
_PARTS = ("VoxelX", "VoxelY", "VoxelZ", "SolarSystemIndex", "PlanetIndex")


@dataclass(frozen=True)
class Destination:
    to: str                             # "your freighter's system", ...
    galaxy: int | None                  # None: the system the player is in
    system: tuple[int, ...] | None      # VoxelX, VoxelY, VoxelZ, SolarSystemIndex
    entered: bool = False               # one the user typed in (need 38), not one they keep

    @property
    def label(self) -> str:
        return f"The space station of {self.to}"


#: Every region outside the core has systems 1-122 (121 its black hole, 122 its Atlas station)
#: and the purple ones; the rest of its normal systems come from noise, so a region may lack
#: one (the highest seen in saves is 0x246).
EVERY_REGION = range(1, 0x7B)
PURPLE = range(0x3E9, 0x42A)
HIGHEST_SEEN = 0x246
#: The galaxy's core: no region this near the centre has a system.
CORE = 8


#: Before a trip to a purple system, said only to a save that has not unlocked them (the
#: trip works; afterwards the map, the hyperdrive and portals refuse it) ...
PURPLE_NO_ACCESS = ("This is a purple system, and this save has not unlocked purple systems. You "
                    "can go there, but the galaxy map will not show it, and once you leave, "
                    "neither your hyperdrive nor a portal can bring you back.")
#: ... or the one purple system its story found (the map and the hyperdrive, never a portal).
PURPLE_FIRST = ("This is the purple system your story found. The map shows it and your "
                "hyperdrive can reach it, but other purple systems stay hidden and portals will "
                "not dial it.")
#: When the save is not known.
PURPLE_UNKNOWN = ("This is a purple system: the galaxy map hides purple systems until you have "
                  "unlocked them.")


def _number(value: object) -> int | None:
    """A packed universe address as a save keeps it: a number, or "0x..." text."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 16) if value.lower().startswith("0x") else int(value)
        except ValueError:
            return None
    return None


def purple_access(root: dict, context: str = "base") -> tuple[bool, tuple | None]:
    """(whether the player of ``context`` can reach every purple system, the system of the one
    purple system its story found or None), as the game tests it:
    ``HasDiscoveredPurpleSystems`` of that game, or on an expedition its season's
    ``PurpleSystemsUnlocked``. Creative mode does not count."""
    psd = _psd(root, context)
    reach = api.get(psd, "HasDiscoveredPurpleSystems") is True
    if not reach and context == "expedition":
        reach = api.get(root, "CommonStateData", "SeasonData", "PurpleSystemsUnlocked") is True
    number = _number(api.get(psd, "FirstPurpleSystemUA"))
    first = from_address(number)[1] if number else None     # its galaxy byte is 0xFF
    return reach, first


# --- Unlock purple systems (flag them, and say what is missing) -----------------------------------

#: The fourth hyperdrive upgrade: a warp to a purple star needs it.
ATLANTID_DRIVE = "HDRIVEBOOST4"
#: Why Unlock purple systems is greyed for a save that has them.
PURPLE_HAS = "this save has unlocked purple systems already"
PURPLE_ASK = ("This unlocks purple systems in this save, as its story does in the game: the "
              "galaxy map shows the purple stars, and portals and the hyperdrive can take you "
              "there. Savecraft sets the one setting the game reads for it; the story's own "
              "steps are skipped.")
PURPLE_EXPEDITION = ("This save is on an expedition, the game it loads: they are unlocked in "
                     "the expedition. The main game keeps its own setting.")
PURPLE_NO_DRIVE = ("Your current ship has no Atlantid Drive, the fourth hyperdrive upgrade. "
                   "The hyperdrive needs it to warp to a purple star; portals do not. Savecraft "
                   "adds nothing to the ship: install one in the game.")
PURPLE_UNTESTED = ("Untested in game: the game's code reads only this setting, but nobody has "
                   "tried it in play yet.")


def has_atlantid_drive(root: dict, context: str = "base") -> bool | None:
    """Whether the ship the player of ``context`` flies has the Atlantid Drive installed; None
    when the save does not say which ship that is."""
    psd = _psd(root, context)
    at = api.get(psd, "PrimaryShip")
    ships = api.items(psd, "ShipOwnership")
    if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < len(ships):
        return None
    for field in ("Inventory_TechOnly", "Inventory"):     # older saves keep it in Inventory
        for s in api.items(ships[at], field, "Slots"):
            if str(api.get(s, "Id") or "").lstrip("^").upper() == ATLANTID_DRIVE:
                return True
    return False


def drive_needed(root: dict, context: str = "base") -> bool:
    """Whether a warp to a purple star needs the Atlantid Drive in this save: unless its
    difficulty's ``WarpDriveRequirements`` is off (the Creative preset, or a custom setting;
    as the game tests it)."""
    return api.get(_psd(root, context), "DifficultyState", "Settings",
                   "WarpDriveRequirements") is not False


def unlock_purple(root: dict) -> Edit:
    """Purple systems unlocked for the player of the game the save loads (the
    access the game tests is that game's ``PlayerStateData.HasDiscoveredPurpleSystems``, set
    in game only by the reward of the purple story; untested in game). On an expedition the
    expedition's, which the game loads (said in the question). Nothing else changes: the
    question says when the ship lacks the Atlantid Drive a warp there needs."""
    context = active_context(root)
    if purple_access(root, context)[0]:
        raise EditError("This save has unlocked purple systems already.")
    where = psd_path(root, context)
    said = [PURPLE_ASK]
    if context == "expedition":
        said.append(PURPLE_EXPEDITION)
    if drive_needed(root, context) and has_atlantid_drive(root, context) is False:
        said.append(PURPLE_NO_DRIVE)
    said += [PURPLE_UNTESTED, "Unlock purple systems?"]
    what = "unlock purple systems" + (" in the expedition" if context == "expedition" else "")
    return Edit(what, (_set(root, where, "HasDiscoveredPurpleSystems", True),),
                ask="\n\n".join(said))


def doubt(system: tuple[int, int, int, int], root: dict | None = None,
          context: str = "base") -> str:
    """What to say before a trip to ``system`` (the game's own rules): "" for one
    every region has. The game makes a system its region lacks anyway, from its address alone.
    A purple system is said only to a save (``root``, its player of ``context``) that has not
    unlocked them."""
    index = system[3]
    if index in EVERY_REGION:
        return ""
    if index in PURPLE:
        if root is None:
            return PURPLE_UNKNOWN
        try:
            reach, first = purple_access(root, context)
        except (EditError, KeyError, TypeError, ValueError):
            return PURPLE_UNKNOWN
        if reach:
            return ""
        return PURPLE_FIRST if first is not None and tuple(first) == tuple(system) \
            else PURPLE_NO_ACCESS
    if index < PURPLE.start:
        likely = "very likely does" if index > HIGHEST_SEEN else "may"
        return (f"This system {likely} not exist in this region. The game still makes it, but it "
                "may not show on the galaxy map.")
    return ("No region has this system. The game makes it anyway, a system that does not show "
            "on the galaxy map.")


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >= 1 << (bits - 1) else value


def from_address(address: str | int) -> tuple[int, tuple[int, int, int, int]]:
    """The galaxy and system of a 64-bit galactic address as bases keep it (planet, system,
    galaxy, Y, Z, X from the top)."""
    value = int(address, 16) if isinstance(address, str) else int(address)
    return ((value >> 32) & 0xFF, (_signed(value & 0xFFF, 12), _signed((value >> 24) & 0xFF, 8),
                                   _signed((value >> 12) & 0xFFF, 12), (value >> 40) & 0xFFF))


def active_context(root: dict) -> str:
    """The context the game loads: "expedition" while the player is on one
    (``ActiveContext`` "Season"), else "base"."""
    return "expedition" if api.get(root, "ActiveContext") == "Season" else "base"


def _system_of(universe: object) -> tuple[int | None, tuple[int, ...] | None]:
    """The galaxy and system a ``UniverseAddress`` block names; Nones when it names none."""
    galaxy = api.get(universe, "RealityIndex")
    parts = [api.get(universe, "GalacticAddress", n) for n in _PARTS[:4]]
    if not isinstance(galaxy, int) or isinstance(galaxy, bool) or not all(
            isinstance(p, int) and not isinstance(p, bool) for p in parts):
        return None, None
    return galaxy, tuple(parts)


def destinations(root: dict, context: str = "base") -> list[Destination]:
    """Where the player of ``context`` can wake up: this system's station first, then the
    systems of the freighter, the bases and the saved locations, each system once."""
    psd = _psd(root, context)
    here = _system_of(api.get(psd, "UniverseAddress"))
    out = [Destination("the system you are in", None, None)]
    seen = {here}

    def add(to: str, galaxy: int | None, system: tuple | None) -> None:
        if galaxy is not None and system is not None and (galaxy, system) not in seen:
            seen.add((galaxy, system))
            out.append(Destination(to, galaxy, system))

    model = api.get(psd, "CurrentFreighter", "Filename")
    if isinstance(model, str) and model.strip():
        add("your freighter's system", *_system_of(api.get(psd, "FreighterUniverseAddress")))
    for asset in api.assets_of(root):
        if asset.context != context or asset.address is None:
            continue
        if asset.kind == "base" and asset.model not in ("FreighterBase", "PlayerShipBase"):
            add(f"the system of the base '{asset.name or 'unnamed'}'", *from_address(asset.address))
        elif asset.kind == "location":
            point = api.items(psd, "TeleportEndpoints")
            if asset.index is not None and asset.index < len(point):
                add(f"the system of the saved location '{asset.name or 'unnamed'}'",
                    *_system_of(api.get(point[asset.index], "UniverseAddress")))
    return out


#: A place on glyphs.had.sh: its galaxy counted from 1, then its twelve glyphs (the card's link).
#: Whatever comes before it is let go, a link of any site or words around it: anything that
#: ends in a valid <galaxy>-<portal-addr> combination is taken.
_HAD = re.compile(r"(?:.*?(?<![0-9A-Za-z]))??(\d+)-([0-9A-Fa-f ]+?)[\s/]*", re.DOTALL)
#: The longest text a place is looked for in: a link with words around it is far shorter, and
#: the pattern above takes time growing with the square of the length (20,000 spaces
#: took over a second on each key typed).
MAX_PLACE_TEXT = 300


def _had(text: str) -> re.Match | None:
    """:data:`_HAD`'s match of the whole of ``text``; None for a text longer than any place."""
    return _HAD.fullmatch(text) if len(text) <= MAX_PLACE_TEXT else None


def _glyphs_of(text: str) -> tuple[int | None, str] | None:
    """The galaxy (from 0; None when ``text`` names none) and the twelve glyphs ``text`` holds,
    upper case without spaces; None when it holds no twelve glyphs, or a galaxy no game has."""
    text = text.strip()
    had = _had(text)
    galaxy = None
    if had:
        galaxy = int(had.group(1)) - 1
        if not 0 <= galaxy <= 255:
            return None
        text = had.group(2)
    digits = "".join(text.split())
    if len(digits) != 12 or any(c not in "0123456789abcdefABCDEF" for c in digits):
        return None
    return galaxy, digits.upper()


def galaxy_named(text: str) -> int | None:
    """The galaxy (from 0) a glyphs.had.sh place in ``text`` names (its link too), for the
    galaxy box to follow (pasted text that holds the galaxy number moves the box); None when
    it names none."""
    found = _glyphs_of(text)
    return found[0] if found is not None else None


def with_galaxy(text: str, galaxy: int) -> str | None:
    """The place ``text`` holds (twelve glyphs, with a galaxy, a link or neither) as
    glyphs.had.sh writes it in ``galaxy`` (from 0): "3-00790156C220" (when the user
    changes the galaxy in the box, the text follows); None when it holds no twelve glyphs (a
    signal booster's coordinates keep theirs)."""
    found = _glyphs_of(text)
    return f"{galaxy + 1}-{found[1]}" if found is not None else None


def _in_region(x: int, y: int, z: int, system: int) -> tuple[int, int, int, int]:
    """``ValueError`` for a place no region has: the game's regions run X and Z -2047..2047 and
    Y -127..127 (it moves -2048 and -128 in), systems 0..FFF."""
    if not (-0x7FF <= x <= 0x7FF and -0x7F <= y <= 0x7F and -0x7FF <= z <= 0x7FF):
        raise ValueError("That place is beyond the edge of the galaxy.")
    if not 0 <= system <= 0xFFF:
        raise ValueError(f"No region has a system {system:X}: they are numbered 1 to FFF.")
    if system == 0:
        raise ValueError("No system is numbered 0: a region's systems start at 1.")
    if int(math.sqrt(x * x + y * y + z * z)) < CORE:
        raise ValueError("That place is in the galaxy's centre, where there are no systems.")
    return x, y, z, system


def _hex(text: str) -> int:
    if not text or any(c not in "0123456789abcdefABCDEF" for c in text):
        raise ValueError("Glyphs and coordinates are written with 0-9 and A-F.")
    return int(text, 16)


def parse_place(text: str) -> tuple[int | None, tuple[int, int, int, int]]:
    """The galaxy (from 0; None when ``text`` names none) and the system (VoxelX, VoxelY,
    VoxelZ, SolarSystemIndex) that ``text`` names: twelve portal glyphs as 0-9 and A-F
    ("1079 0156 C220"; the first, the planet, is not needed), a signal booster's coordinates
    ("0A1F:0080:0D6B:0079"), or a glyphs.had.sh place ("3-10790156C220", or its link).
    ``ValueError`` in words for the user for anything else (need 38)."""
    text = text.strip()
    if not text:
        raise ValueError("Enter twelve portal glyphs or a signal booster's coordinates.")
    if len(text) > MAX_PLACE_TEXT:
        raise ValueError("That is too long to be portal glyphs or a link to a place.")
    galaxy = None
    had = _had(text)
    if had:
        galaxy = int(had.group(1)) - 1
        if not 0 <= galaxy <= 255:
            raise ValueError("The galaxies are numbered 1 to 256.")
        text = had.group(2)
    if ":" in text:
        parts = [p.strip() for p in text.split(":")]
        if len(parts) != 4:
            raise ValueError("Coordinates are four groups: X:Y:Z:system, as 0A1F:0080:0D6B:0079.")
        if any(len(p) > 4 for p in parts):
            raise ValueError("Each group of coordinates is up to four of 0-9 and A-F.")
        x, y, z, system = (_hex(p) for p in parts)
        return galaxy, _in_region(x - 0x7FF, y - 0x7F, z - 0x7FF, system)
    digits = "".join(text.split())
    if len(digits) != 12:
        raise ValueError("Portal glyphs are twelve, each one of 0-9 and A-F.")
    value = _hex(digits)
    system, y, z, x = (value >> 32) & 0xFFF, (value >> 24) & 0xFF, (value >> 12) & 0xFFF, value & 0xFFF
    return galaxy, _in_region(_signed(x, 12), _signed(y, 8), _signed(z, 12), system)


#: What is said when the planet glyph is 0 (the portal reads it as 1).
PLANET_ZERO = "The first glyph 0 is read as planet 1, as a portal reads it."


def parse_planet(text: str) -> tuple[int | None, tuple[int, int, int, int], int, str]:
    """As :func:`parse_place`, and the planet the first glyph names (from 1; moons counted, in
    the order the game keeps them); a note when a 0 was read as 1. A signal
    booster's coordinates name no planet: ``ValueError`` in words for the user."""
    galaxy, system = parse_place(text)
    had = _had(text.strip())
    glyphs = had.group(2) if had else text
    digits = "".join(glyphs.split())
    if len(digits) != 12 or ":" in glyphs:
        raise ValueError("A signal booster's coordinates name no planet: enter the twelve "
                         "portal glyphs.")
    planet = int(digits[0], 16)
    return galaxy, system, planet or 1, "" if planet else PLANET_ZERO


def address_of(galaxy: int, system: tuple[int, int, int, int], planet: int = 0) -> int:
    """The 64-bit galactic address of ``system`` in ``galaxy`` (as bases keep it); the inverse
    of :func:`from_address`."""
    x, y, z, s = system
    return (planet & 0xF) << 52 | (s & 0xFFF) << 40 | (galaxy & 0xFF) << 32 | (y & 0xFF) << 24 \
        | (z & 0xFFF) << 12 | (x & 0xFFF)


def entered(galaxy: int, system: tuple[int, int, int, int]) -> Destination:
    """The space station of a system the user entered (need 38)."""
    x, y, z, s = system
    glyphs = f"1{s:03X}{y & 0xFF:02X}{z & 0xFFF:03X}{x & 0xFFF:03X}"    # never 0
    return Destination(f"the system at portal glyphs {glyphs} in galaxy {galaxy + 1}",
                       galaxy, tuple(system), entered=True)


def here(root: dict, context: str = "base") -> tuple[int, tuple[int, ...], int] | None:
    """Where the player of ``context`` is: galaxy, system, planet (0: in space); None when the
    save does not say."""
    try:
        universe = api.get(_psd(root, context), "UniverseAddress")
    except (KeyError, TypeError, ValueError, EditError):
        return None
    galaxy, system = _system_of(universe)
    if system is None:
        return None
    planet = api.get(universe, "GalacticAddress", "PlanetIndex")
    return galaxy, system, planet if isinstance(planet, int) and not isinstance(planet, bool) else 0


def planet_centres(psd: object, psd_at: tuple, galaxy: int,
                   system: tuple[int, int, int, int]) -> list:
    """The change that has the save keep the planet centres (``PlanetPositions``) of the system
    it now names, as a save the game makes there does; none for a save that keeps none.
    Without it the old system's stay until the game saves (G61: the next trip there was
    refused)."""
    if not isinstance(api.get(psd, "PlanetPositions"), list):
        return []
    from . import systemgen
    centres = systemgen.planet_positions(address_of(galaxy, system))["PlanetPositions"]
    return [api.Replace(psd_at + ("PlanetPositions",),
                        api.dumps([[float(c) for c in v] for v in centres]))]


def _psd(root: dict, context: str) -> dict:
    node = root
    for step in psd_path(root, context):
        node = api.get(node, step)
    return node


#: What to say before a trip on an expedition (the game loads the place as written; nothing
#: moves the player back).
START_NOTE = "Leaving the expedition's start system ends that system's protections."
GALAXY_NOTE = ("A trip to another galaxy skips what the game does on a galaxy jump (on some "
               "expeditions it damages your technology).")
RENDEZVOUS_NOTE = ("Whether arriving this way completes an expedition's rendezvous milestone is "
                   "not known.")


def trip_notes(root: dict, context: str, galaxy: int, system: tuple) -> list[str]:
    """What to say before the player of ``context`` goes to ``system`` in ``galaxy``: nothing
    in the main game; on an expedition, leaving its start system (``GameStartAddress1``, the
    season's start), another galaxy, and the rendezvous milestones."""
    if context == "base":
        return []
    now = here(root, context)
    start = _system_of(api.get(_psd(root, context), "GameStartAddress1"))
    target = (galaxy, tuple(system))
    notes = []
    if now is not None and start[1] is not None and \
            (now[0], tuple(now[1])) == (start[0], tuple(start[1])) != target:
        notes.append(START_NOTE)
    if now is not None and now[0] != galaxy:
        notes.append(GALAXY_NOTE)
    return notes + [RENDEZVOUS_NOTE]


def wake_in_station(root: dict, destination: Destination, context: str = "base",
                    data=None) -> Edit:
    """The edit that has the player of ``context`` wake up in the space station of
    ``destination``'s system; the load screen's line says the station (``data``: the game
    data, for the names the game makes up)."""
    psd_at = psd_path(root, context)
    psd = _psd(root, context)
    spawn_at = psd_at[:-1] + ("SpawnStateData",)
    spawn = root
    for step in spawn_at:
        spawn = api.get(spawn, step)
    state = api.get(spawn, "LastKnownPlayerState")
    universe = api.get(psd, "UniverseAddress")
    if not isinstance(state, str) or _system_of(universe) == (None, None):
        raise EditError("This save does not say where the player is in the way Savecraft knows.")
    changes = []
    # a trip to another system, not only a wake-up in this one's station (the load screen's
    # line used to make a wake-up here count as one)
    moved = destination.system is not None and \
        (destination.galaxy, destination.system) != _system_of(universe)
    if moved:
        changes.append(api.Replace(psd_at + ("PreviousUniverseAddress",), api.dumps(universe)))
        changes.append(api.Replace(psd_at + ("UniverseAddress", "RealityIndex"),
                                   api.dumps(destination.galaxy)))
        for name, value in zip(_PARTS, (*destination.system, 0)):
            changes.append(api.Replace(psd_at + ("UniverseAddress", "GalacticAddress", name),
                                       api.dumps(value)))
        changes += planet_centres(psd, psd_at, destination.galaxy, destination.system)
    if state != STATION:
        changes.append(api.Replace(spawn_at + ("LastKnownPlayerState",), api.dumps(STATION)))
    if not changes:
        raise EditError("The player already wakes up in this system's space station.")
    from . import loadline              # it reads addresses as this module makes them
    galaxy, system = (destination.galaxy, destination.system) if destination.system is not None \
        else _system_of(universe)
    line = loadline.written(root, context, data, "station", galaxy, tuple(system))
    if line is not None:
        changes.append(line)
    where = " (in the expedition)" if context == "expedition" else ""
    ask = ""
    if moved:
        # a system the user typed in (need 38), and on an expedition what is known of it
        notes = [doubt(destination.system, root, context)] if destination.entered else []
        notes += trip_notes(root, context, destination.galaxy, destination.system)
        if any(notes):
            ask = " ".join(n for n in notes if n) + " Go there anyway?"
    return Edit(f"wake up in the space station of {destination.to}{where}", tuple(changes), ask)
