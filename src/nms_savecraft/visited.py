"""Every system the player was in (user need 51: "a full index of all
systems that I've visited (in game list doesn't go back very far)"), merged over every save and
vault version of a playthrough, as the save keeps them:

- ``VisitedSystems`` is a ring of the last 512 arrivals, oldest first, each entry X, Y, Z, the
  system's index and a mask of the planets visited, and **no galaxy**;
- a system's galaxy comes from what the saves say elsewhere of it (teleporters, own bases,
  markets, the context's own addresses, discoveries of its planets and life), else
  from the next newer entry's (a galaxy changes rarely): such a row is "inferred";
- teleporters, own bases, markets and the context's own addresses are systems the player was
  in too;
- a system's name is the one given it (its SolarSystem discovery, matched without its galaxy
  byte, which is not always one), else the one the game makes up.

Input: what :func:`saveindex.systems_of` keeps of each save. No Tk here.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from . import namegen

#: Where a row's system was named, in this order.
SOURCES = ("visited", "teleport", "base", "trade", "address")
#: How many systems ``VisitedSystems`` keeps: the newest.
MAX = 512


@dataclass(frozen=True)
class System:
    galaxy: int | None                  # None: no galaxy is known for it
    system: tuple[int, int, int, int]   # X, Y, Z (as the address keeps them), its index
    planets: tuple[int, ...] = ()       # the planets visited (from 1)
    sources: tuple[str, ...] = ()       # of SOURCES
    inferred: bool = False              # the galaxy is the next newer visit's, not said
    # the galaxies the saves have these coordinates in, when a visit could be in either: each
    # is a row of its own (shown as 2 separate locations)
    candidates: tuple[int, ...] = ()
    name: str = ""                      # the name given it; "" for none
    # when the oldest save or vault version listing it was saved (unix seconds; None: not
    # told): the game keeps no visit dates
    first_seen: int | None = None


def address(galaxy: int, system: tuple[int, int, int, int], planet: int = 0) -> int:
    """The 64-bit address (as bases keep it) of ``system`` in ``galaxy``."""
    x, y, z, s = system
    return (planet & 0xF) << 52 | (s & 0xFFF) << 40 | (galaxy & 0xFF) << 32 | (y & 0xFF) << 24 \
        | (z & 0xFFF) << 12 | (x & 0xFFF)


def key(ua: int) -> tuple[int, int, int, int]:
    """The system of a 64-bit address, without its galaxy: X, Y, Z, index."""
    return ua & 0xFFF, (ua >> 24) & 0xFF, (ua >> 12) & 0xFFF, (ua >> 40) & 0xFFF


def galaxy_of(ua: int) -> int:
    return (ua >> 32) & 0xFF


def decode(entry: int) -> tuple[tuple[int, int, int, int], tuple[int, ...]]:
    """A ``VisitedSystems`` entry: its system (as :func:`key`) and the planets visited."""
    mask = (entry >> 44) & 0xFFFF
    return ((entry & 0xFFF, (entry >> 12) & 0xFF, (entry >> 20) & 0xFFF, (entry >> 32) & 0xFFF),
            tuple(k + 1 for k in range(16) if mask >> k & 1))


def encode(system: tuple[int, int, int, int], planets: Iterable[int] = ()) -> int:
    """The ``VisitedSystems`` entry of ``system`` (as :func:`key`) with ``planets`` (from 1)
    visited: :func:`decode`'s inverse; bits 60-63 stay 0."""
    x, y, z, s = system
    mask = sum(1 << (p - 1) for p in set(planets) if 1 <= p <= 16)
    return mask << 44 | (s & 0xFFF) << 32 | (z & 0xFFF) << 20 | (y & 0xFF) << 12 | (x & 0xFFF)


def merge(versions: Iterable[dict | None]) -> list[System]:
    """The systems of ``versions`` (each :func:`saveindex.systems_of`, the newest first, with
    "time": when it was saved, if told), one row a system and galaxy, galaxy then system order."""
    versions = [v for v in versions if v]
    evidence: dict[tuple, set] = defaultdict(set)
    for v in versions:
        for ua, _source in v["evidence"]:
            evidence[key(ua)].add(galaxy_of(ua))
    rows: dict[tuple, dict] = {}

    def row(galaxy, system, time) -> dict:
        r = rows.setdefault((galaxy, system), {"planets": set(), "sources": set(),
                                               "inferred": True, "candidates": (), "seen": None})
        if time and time > 0 and (r["seen"] is None or time < r["seen"]):   # 0: not told
            r["seen"] = time
        return r
    for v in versions:
        time = v.get("time")
        for context, entries in v["visited"].items():
            carry = v["current"].get(context)       # the newest entry is where it is now
            for entry in reversed(entries):
                system, planets = decode(entry)
                said = evidence.get(system, set())
                inferred, candidates = False, ()
                if len(said) == 1:
                    galaxies = [next(iter(said))]
                    carry = galaxies[0]
                elif carry in said:
                    galaxies = [carry]
                elif said:                  # either: each a place of its own
                    galaxies, candidates = sorted(said), tuple(sorted(said))
                else:
                    galaxies, inferred = [carry], True
                for galaxy in galaxies:
                    r = row(galaxy, system, time)
                    r["planets"] |= set(planets)
                    r["sources"].add("visited")
                    r["inferred"] = r["inferred"] and inferred
                    r["candidates"] = candidates or r["candidates"]
    for v in versions:
        for ua, source in v["evidence"]:
            if source in SOURCES:                    # a discovery alone is no visit
                r = row(galaxy_of(ua), key(ua), v.get("time"))
                r["sources"].add(source)
                r["inferred"] = False
    names: dict[tuple, dict] = defaultdict(dict)
    for v in versions:                  # newest first: its name wins
        for ua, given in v["names"]:
            names[key(ua)].setdefault(galaxy_of(ua), given)
    places = defaultdict(int)           # how many galaxies a system's coordinates are in
    for galaxy, system in rows:
        places[system] += 1
    out = []
    for (galaxy, system), r in rows.items():
        given = names.get(system, {})
        # a name kept by a record whose galaxy byte is no galaxy is matched
        # by the rest: only when these coordinates are one place
        name = given.get(galaxy) or (next(iter(given.values()))
                                     if len(set(given.values())) == 1 and places[system] == 1
                                     else "")
        out.append(System(galaxy, system, tuple(sorted(r["planets"])),
                          tuple(s for s in SOURCES if s in r["sources"]),
                          r["inferred"] and galaxy is not None, r["candidates"], name,
                          r["seen"]))
    return sorted(out, key=lambda s: (s.galaxy is None, s.galaxy or 0, s.system))


def name(row: System, data) -> str:
    """The name given ``row``'s system, else the game's (``data``: the game data); "" when
    neither can be told."""
    if row.name:
        return row.name
    gen = namegen.of(data) if data is not None and row.galaxy is not None else None
    return gen.system(address(row.galaxy, row.system)) if gen is not None else ""
