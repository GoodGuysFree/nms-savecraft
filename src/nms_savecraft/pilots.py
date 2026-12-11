"""A squadron pilot's traits and class (from the game's own
rules, game 7.16).

The save keeps per pilot only ``TraitsSeed`` (a u64, "0x..") and ``PilotRank`` (0 C, 1 B, 2 A,
3 S); the game rebuilds the six lines of its Pilot Information page from them at every draw:
two skills out of 10 and a quality out of 15, each with a grade from the rank's range, a quirk
out of 20 with a grade of any rank, the confirmed kills from the rank's range and a note out of
25. So a pilot's traits are changed by writing another ``TraitsSeed`` (found by trying seeds
with the game's own hashes, ported here) and its class by writing ``PilotRank`` (0-3 only: the
game reads past its tables at 4). No Tk here.
"""
from __future__ import annotations

import json
import random
import struct
import time
from dataclasses import dataclass

from nms_save_vault.core import api

from . import copies
from .edits import Edit, EditError, psd_path

LIST, UNLOCKED = "SquadronPilots", "SquadronUnlockedPilotSlots"
#: An empty squadron bay as the game's dismiss writes it (game 7.16; not tried in the
#: game yet): both resources reset, no traits, no rank;
#: the bay stays bought. Built from no other bay.
_RESOURCE = {"Filename": "", "Seed": [False, "0x0"], "ProceduralTexture": {"Samplers": []},
             "AltId": ""}
EMPTY_PILOT = {"NPCResource": _RESOURCE, "ShipResource": _RESOURCE, "TraitsSeed": 0,
               "PilotRank": 0}


def empty_pilot(current: object) -> dict:
    """:data:`EMPTY_PILOT` in the save's spelling, in the shape of ``current`` (the bay's own
    entry)."""
    return copies.shaped(json.loads(api.dumps_named(EMPTY_PILOT)), current)
CLASSES = "CBAS"
SKILLS, QUALITIES, QUIRKS, NOTES, GRADES = 10, 15, 20, 25, 10

M64, M32 = (1 << 64) - 1, (1 << 32) - 1
_K, _MWC = 0x9DDFEA08EB382D69, 0x5A76F899
TRAIT_RANGES = [(0.0, 0.7), (0.2, 0.8), (0.4, 0.9), (0.5, 1.0)]   # C B A S
KILLS = [(0, 5), (5, 25), (25, 100), (100, 250)]
#: The best (lowest) grade total a class can give its two skills, quality and quirk: grades
#: 4, 3, 2 and 1 at best by class, the quirk's 1 at any.
BEST_SCORE = (13, 10, 7, 4)


def h128(u: int, v: int) -> int:
    """CityHash's Hash128to64, as the game inlines it."""
    a = ((u ^ v) * _K) & M64
    a ^= a >> 47
    b = ((v ^ a) * _K) & M64
    b ^= b >> 47
    return (b * _K) & M64


def keyed(salt: str, seed: int) -> int:
    """The hash of a 16-byte id (upper case, at most 15 characters, NUL padded) and ``seed``."""
    lo, hi = struct.unpack("<QQ", salt.upper().encode()[:15].ljust(16, b"\0"))
    return h128(seed, h128(hi, lo))


class Rng:
    """The game's multiply-with-carry generator, seeded from a 64-bit hash."""

    def __init__(self, h: int) -> None:
        lo, hi = h & M32, h >> 32
        self.x = lo + (lo == 0)
        self.c = (((lo >> 16) | (lo << 16)) & M32) ^ hi ^ lo

    def next(self) -> int:
        t = self.x * _MWC + self.c
        self.x, self.c = t & M32, t >> 32
        return self.x


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def grade(h: int, rank: int) -> int:
    """A grade, 1 (Unrivaled) to 10 (Non-existent), from the rank's range."""
    r = Rng(h)
    x1, x2, x3, x4 = r.next(), r.next(), r.next(), r.next()
    s = _f32(x2 * 2.0 ** -32)
    for x in (x1, x3, x4):
        s = _f32(s + _f32(x * 2.0 ** -32))
    lo, hi = (_f32(v) for v in TRAIT_RANGES[rank])
    v = _f32(_f32(_f32(_f32(s * 0.25) * _f32(hi - lo)) + lo) * 10.0)
    return max(1, min(10 - int(v), 10))


def _pick(salt: str, seed: int, n: int) -> int:
    return ((Rng(keyed(salt, seed)).next() * n) >> 32) + 1


@dataclass(frozen=True)
class Traits:
    """A pilot's six lines, as numbers: each trait its number in the game's list (1-based)
    and its grade (1 best .. 10 worst)."""
    skills: tuple[tuple[int, int], tuple[int, int]]     # (UI_SQUADRON_FACT_PILOT<n>, grade)
    quality: tuple[int, int]                            # (UI_SQUADRON_FACT_GOOD<n>, grade)
    quirk: tuple[int, int]                              # (UI_SQUADRON_FACT_ROGUE<n>, grade)
    kills: int
    note: int                                           # UI_SQUADRON_SHIP_FACT<n>


def traits(rank: int, seed: int) -> Traits:
    """The six lines the game shows for ``TraitsSeed`` ``seed`` at class ``rank`` (0-3)."""
    if rank not in (0, 1, 2, 3):
        raise ValueError("a pilot's class is 0-3")
    vec = list(range(1, SKILLS + 1))
    r = Rng(keyed("CHOOSEPILOTTRAIT", seed))
    for i in range(SKILLS - 1, 0, -1):
        j = (r.next() * (i + 1)) >> 32
        vec[i], vec[j] = vec[j], vec[i]
    skills = tuple((p, grade(keyed(f"PILOT_TRAIT{p}", seed), rank)) for p in vec[:2])
    good = _pick("CHOOSEGOODTRAIT", seed, QUALITIES)
    rogue = _pick("CHOOSEROGUETRAIT", seed, QUIRKS)
    kmin, kmax = KILLS[rank]
    return Traits(skills, (good, grade(keyed(f"GOOD_TRAIT{good}", seed), rank)),
                  (rogue, _pick(f"ROGUE_TRAIT{rogue}", seed, GRADES)),
                  _pick("NUMKILLS", seed, kmax - kmin + 1) - 1 + kmin,
                  _pick("CHOOSESHIPFACT", seed, NOTES))


def names(seed: int) -> tuple[tuple[int, int], int, int, int]:
    """The traits ``seed`` names, without their grades: (the two skills, the quality, the
    quirk, the note). The same at every class; cheaper than :func:`traits` (a search tries
    the names first)."""
    vec = list(range(1, SKILLS + 1))
    r = Rng(keyed("CHOOSEPILOTTRAIT", seed))
    for i in range(SKILLS - 1, 0, -1):
        j = (r.next() * (i + 1)) >> 32
        vec[i], vec[j] = vec[j], vec[i]
    return ((vec[0], vec[1]), _pick("CHOOSEGOODTRAIT", seed, QUALITIES),
            _pick("CHOOSEROGUETRAIT", seed, QUIRKS), _pick("CHOOSESHIPFACT", seed, NOTES))


def recruit_seed(npc_seed: int, ship_seed: int) -> int:
    """The ``TraitsSeed`` the game gives a pilot it recruits."""
    return h128(npc_seed, ship_seed)


def recruit_rank(seed: int) -> int:
    """The class the game gives a pilot it recruits with ``seed``: 0 C .. 3 S."""
    return Rng(seed).next() >> 30


# --- a save's pilots ------------------------------------------------------------------------

@dataclass(frozen=True)
class Pilot:
    bay: int
    unlocked: bool
    seed: int                   # TraitsSeed as the game reads it (0 -> the NPC's seed)
    rank: int


def _seed_value(value: object) -> int | None:
    if isinstance(value, list) and len(value) == 2:
        value = value[1]
    try:
        return int(value, 16) if isinstance(value, str) else (
            value if isinstance(value, int) and not isinstance(value, bool) else None)
    except ValueError:
        return None


def pilots_of(root: dict, context: str = "base") -> list[Pilot]:
    """The filled squadron bays of ``root``'s ``context`` (a pilot counts when both its
    resources are set)."""
    try:
        psd = copies._node(root, psd_path(root, context))
    except EditError:
        return []
    flags = api.items(psd, UNLOCKED)
    out = []
    for bay, p in enumerate(api.items(psd, LIST)):
        if not api.get(p, "NPCResource", "Filename"):     # as the asset list counts one
            continue
        seed = _seed_value(api.get(p, "TraitsSeed")) or 0
        if seed == 0:                   # the game reads the NPC's seed then
            npc = api.get(p, "NPCResource", "Seed")
            seed = _seed_value(npc) if isinstance(npc, list) and npc and npc[0] is True else 0
        rank = api.get(p, "PilotRank")
        out.append(Pilot(bay, bay < len(flags) and flags[bay] is True, seed or 0,
                         rank if isinstance(rank, int) and rank in (0, 1, 2, 3) else 0))
    return out


def set_traits(root: dict, bay: int, seed: int, rank: int, context: str = "base",
               name: str = "") -> Edit:
    """The edit that gives the pilot in ``bay`` the traits of ``seed`` at class ``rank``:
    its ``TraitsSeed`` and ``PilotRank`` written, nothing else (the name, look,
    ship and stats do not depend on them)."""
    if rank not in (0, 1, 2, 3):
        raise EditError("A pilot's class is C, B, A or S.")
    pilot = next((p for p in pilots_of(root, context) if p.bay == bay), None)
    if pilot is None:
        raise EditError("That squadron bay holds no pilot.")
    # a seed of its own stays, even 0 (a class alone changes)
    if seed != pilot.seed and not (isinstance(seed, int) and 0 < seed <= M64):
        raise EditError("A pilot's traits come from a seed that is not 0.")
    at = psd_path(root, context)
    changes = []
    if pilot.seed != seed:
        changes.append(api.Replace(at + (LIST, bay, "TraitsSeed"), api.dumps(f"0x{seed:X}")))
    if pilot.rank != rank:
        changes.append(api.Replace(at + (LIST, bay, "PilotRank"), api.dumps(rank)))
    if not changes:
        raise EditError("The pilot has these traits and this class already.")
    said = f"'{name}'" if name else f"the pilot in bay {bay + 1}"
    what = (f"give {said} new traits" if pilot.seed != seed else
            f"make {said} class {CLASSES[rank]}")
    if pilot.seed != seed and pilot.rank != rank:
        what += f", class {CLASSES[rank]}"
    ask = "" if pilot.unlocked else (
        f"{said[0].upper()}{said[1:]} sits in a squadron bay that is locked in that save: the "
        f"game does not show the pilot until the bay is bought, so you cannot see the change "
        f"there. Change it anyway?")
    return Edit(what, tuple(changes), ask)


# --- finding a seed -------------------------------------------------------------------------

@dataclass(frozen=True)
class Wanted:
    """What the player picked; None (or 0) for "any"."""
    skills: frozenset = frozenset()     # the skill numbers wanted (at most two, either order)
    quality: int | None = None
    quirk: int | None = None
    note: int | None = None
    best_grades: bool = True            # of those found, the one with the best grades


def fits(t: Traits, w: Wanted) -> bool:
    return _named_fits(((t.skills[0][0], t.skills[1][0]), t.quality[0], t.quirk[0], t.note), w)


def _named_fits(named: tuple, w: Wanted) -> bool:
    skills, quality, quirk, note = named
    return (set(skills) >= set(w.skills)
            and (w.quality is None or quality == w.quality)
            and (w.quirk is None or quirk == w.quirk)
            and (w.note is None or note == w.note))


def score(t: Traits) -> int:
    """Lower is better: the grades of the two skills, the quality and the quirk."""
    return t.skills[0][1] + t.skills[1][1] + t.quality[1] + t.quirk[1]


def search(w: Wanted, rank: int, *, tries: int | None = None, seconds: float = 4.0,
           rng: random.Random | None = None, stop=None) -> int | None:
    """A ``TraitsSeed`` whose traits at ``rank`` fit ``w``: the first found, or with
    ``w.best_grades`` the best of those found within ``seconds`` (stopping early at the best
    grades the class can give). With none found yet it goes on, up to five times as long:
    every line picked is about one seed in 340,000. ``tries``: at most so
    many seeds. None when none fits. ``stop()``: True to give up (a window closed)."""
    rng = rng or random.Random()
    best, best_score = None, None
    floor = BEST_SCORE[rank]
    start = time.monotonic()
    n = 0
    while tries is None or n < tries:
        n += 1
        if n % 2048 == 1:             # the first seed too: a stop is seen at once
            if stop is not None and stop():
                break
            spent = time.monotonic() - start
            if spent > seconds * (1 if best is not None else 5):
                break
        seed = rng.getrandbits(64) or 1
        if not _named_fits(names(seed), w):     # the names first: grades only for a fit
            continue
        if not w.best_grades:
            return seed
        s = score(traits(rank, seed))
        if best_score is None or s < best_score:
            best, best_score = seed, s
            if s <= floor:
                break
    return best
