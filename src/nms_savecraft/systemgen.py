"""The star systems of No Man's Sky 7.00-7.14, from the universe address alone: a system, its
planets and moons, and where each planet's centre is (``planet_positions``). Savecraft uses it
for **Go there** on a planet: a base, a saved location or a save beacon is
kept relative to its planet's centre, and a save keeps the centres of its own system only.

Every result matches the game's own results, and the planet centres matched all 14 systems of
the test saves to the metre. The code is the same in every game 7.00-7.14; the data it
compiles in was the same 7.03-7.14.

**After a game update**: re-check it against the game data (the values and the rules it
follows), then port it here again; tests/test_systemgen.py holds its self-test vectors
(invented addresses, the game's own outputs).

Stdlib only; no I/O.
"""

from __future__ import annotations

import math
import struct

from . import namegen

M32, M64 = namegen.M32, namegen.M64
f32, bits = namegen.f32, namegen.bits_f32
MIX64 = namegen.mix64
REGION_MASK = 0xFF_FFFFFFFF               # galaxy byte + voxel X, Y, Z: the Threefry key
SYSTEM_MASK = (1 << 52) - 1               # the UA without the planet bits

# ---------------------------------------------------------------------------- game data (run time)
GOAL_GAP_VOXEL_DIST = bits(0x41000000)    # 8.0   GcGameplayGlobals.GoalGapVoxelDist
ABANDONED = tuple(bits(b) for b in (0x00000000, 0x3DCCCCCD, 0x3DCCCCCD, 0x00000000, 0x3EB33333))
EMPTY = tuple(bits(b) for b in (0x00000000, 0x3ECCCCCD, 0x3ECCCCCD, 0x3F733333, 0x3E4CCCCD))
PIRATE = tuple(bits(b) for b in (0x3E800000, 0x3E19999A, 0x3E19999A, 0x3F000000, 0x3D4CCCCD))
PERCENT_CHANCE_EXTRA_PRIME = 33           # GcSolarGenerationGlobals.PercentChanceExtraPrime
MASSIVE_SOLAR_SYSTEMS = True              # GcSolarGenerationGlobals.MassiveSolarSystems: moons on

# ---------------------------------------------------------------------------- code constants
F_1440, F_120, F_127 = bits(0x44B40000), bits(0x42F00000), bits(0x42FE0000)
F_0_1, F_0_3 = bits(0x3DCCCCCD), bits(0x3E99999A)          # wealth thresholds, compared as float32
F_0_5, F_0_8 = bits(0x3F000000), bits(0x3F4CCCCD)          # settlement level thresholds
F_ONE = bits(0x3F800000)
GUIDE_STARS, PURPLE_START, PURPLE_COUNT = 0x78, 0x3E8, 0x41
TRANSIT_RANGE, TRANSIT_PERP = (5.0, 10.0), 5.0             # voxel fields the roll does not read
MAX_MOONS = 2                                              # per Large planet
PLANET_SIZE_DEFAULT = 2                                    # what the constructor leaves in a slot
THREEFRY_PARITY = 0x1BD11BDAA9FC1A22
THREEFRY_ROT = ((14, 16), (52, 57), (23, 40), (5, 37), (25, 33), (46, 12), (58, 22), (32, 32))

# ---------------------------------------------------------------------------- the game's enums
STAR_TYPES = ("Yellow", "Green", "Blue", "Red", "Purple")                    # GcGalaxyStarTypes
TRADING_CLASSES = ("Mining", "HighTech", "Trading", "Manufacturing", "Fusion", "Scientific",
                   "PowerGeneration")                                        # GcTradingClass
WEALTH_CLASSES = ("Poor", "Average", "Wealthy", "Pirate")                    # GcWealthClass
CONFLICT_LEVELS = ("Low", "Default", "High", "Pirate")                       # GcPlayerConflictData
ALIEN_RACES = ("Traders", "Warriors", "Explorers", "Robots", "Atlas", "Diplomats", "Exotics",
               "None", "Builders")                                           # GcAlienRace
ANOMALIES = ("None", "AtlasStation", "AtlasStationFinal", "BlackHole", "MiniStation",
             "BackgroundSwarmHive")                                          # GcGalaxyStarAnomaly
PLANET_SIZES = ("Large", "Medium", "Small", "Moon", "Giant")                 # GcPlanetSize
ANOMALY_FROM_ROLL = {0: 0, 1: 1, 2: 3}    # the roll's code (1 Atlas, 2 black hole) -> enum

# ---------------------------------------------------------------------------------------- text ids
TRADING_TEXT = ("UI_ECON_CLASS_MINING_", "UI_ECON_CLASS_TECH_", "UI_ECON_CLASS_TRADE_",
                "UI_ECON_CLASS_MANUFACT_", "UI_ECON_CLASS_ALLOY_", "UI_ECON_CLASS_SCIENCE_",
                "UI_ECON_CLASS_POWER_")
WEALTH_TEXT = ("UI_ECON_LEVEL_LOW_", "UI_ECON_LEVEL_MED_", "UI_ECON_LEVEL_HIGH_",
               "UI_ECON_LEVEL_PIRATE")
CONFLICT_TEXT = ("UI_CONFLICT_LEVEL_LOW_", "UI_CONFLICT_LEVEL_MED_", "UI_CONFLICT_LEVEL_HIGH_",
                 "UI_CONFLICT_LEVEL_PIRATE")
LEVEL_TEXTS = (8, 8, 8, 1)                # synonyms drawn per wealth / conflict level
TRADING_TEXTS = 4                         # synonyms drawn per economy class (callers pass 0 -> 4)
RACE_TEXT = ("MISSION_FACTION_1", "MISSION_FACTION_2", "MISSION_FACTION_3", "", "", "", "",
             "MISSION_FACTION_NONE", "MISSION_FACTION_BUI")
NO_CONFLICT_TEXT, NO_ECON_TEXT = "UI_GALAXYMAP_NO_CONFLICT_INFO", "UI_GALAXYMAP_NO_ECON_INFO"


def _enum(names: tuple[str, ...], v: int) -> dict:
    return {"value": v, "name": names[v]}


def _sx(v: int, nbits: int) -> int:
    return v - (1 << nbits) if v >> (nbits - 1) else v


# ---------------------------------------------------------------------------- Threefry stream
def _rotl(x: int, r: int) -> int:
    return ((x << r) | (x >> (64 - r))) & M64


def threefry4x64(ctr: tuple[int, int, int, int], key: tuple[int, int, int, int]) -> list[int]:
    """Random123 Threefry-4x64, 20 rounds, key injected every 4 rounds."""
    ks = list(key) + [THREEFRY_PARITY ^ key[0] ^ key[1] ^ key[2] ^ key[3]]
    x = [(ctr[i] + ks[i]) & M64 for i in range(4)]
    for r in range(20):
        ra, rb = THREEFRY_ROT[r % 8]
        if r % 2 == 0:
            x[0] = (x[0] + x[1]) & M64; x[1] = _rotl(x[1], ra) ^ x[0]
            x[2] = (x[2] + x[3]) & M64; x[3] = _rotl(x[3], rb) ^ x[2]
        else:
            x[0] = (x[0] + x[3]) & M64; x[3] = _rotl(x[3], ra) ^ x[0]
            x[2] = (x[2] + x[1]) & M64; x[1] = _rotl(x[1], rb) ^ x[2]
        if r % 4 == 3:
            s = (r + 1) // 4
            for i in range(4):
                x[i] = (x[i] + ks[(s + i) % 5]) & M64
            x[3] = (x[3] + s) & M64
    return x


def stream_word(region: int, p: int) -> int:
    """Word p of a region's stream: block p >> 3 is Threefry(ctr=(p >> 3, 0, 0, 0),
    key=(region, 0, 0, 0)); word 2i is the low half of output i, word 2i + 1 the high half."""
    out = threefry4x64((p >> 3, 0, 0, 0), (region & M64, 0, 0, 0))
    w = out[(p & 7) >> 1]
    return (w & M32) if (p & 1) == 0 else (w >> 32)


# ---------------------------------------------------------------------------- the RNG, traced
class _Stream:
    """namegen.Rng (cTkPersonalRNG) with the optional draw log of system(trace=True)."""

    def __init__(self, seed: int, name: str, trace: list | None) -> None:
        self.rng = namegen.Rng(seed)
        self.name, self.trace, self.n = name, trace, 0

    def _log(self, n, value, word: int, what: str) -> None:
        self.n += 1
        if self.trace is not None:
            self.trace.append({"stream": self.name, "draw": self.n, "n": n, "value": value,
                               "word": word, "decides": what})

    def raw(self, what: str) -> int:
        w = self.rng.next()
        self._log("raw", w, w, what)
        return w

    def pick(self, n: int, what: str) -> int:
        w = self.rng.next()
        v = (w * n) >> 32
        self._log(n, v, w, what)
        return v

    def unit(self, what: str) -> float:
        w = self.rng.next()
        v = f32(w * 2.0 ** -32)           # cvtsi2sd, mulsd 2^-32, cvtpd2ps
        self._log("unit", v, w, what)
        return v

    def seed(self, what: str) -> int:
        low = self.raw(f"{what}: low half")
        high = self.raw(f"{what}: high half")
        s = MIX64((high << 32) | low)
        if self.trace is not None:
            self.trace[-1]["decides"] += f" -> 0x{s:016X}"
        return s


# ---------------------------------------------------------------------------- player state
class State:
    """The player and game state the attribute roll reads. The defaults are normal play: a fresh
    game, no expedition, nothing owned in the system; the self-test vectors assume it. (A plain
    class, not a dataclass, so the module also loads by file path without a sys.modules entry.)

    destroyed_atlas        addresses as the roll receives them
    settlement_level       mean of an owned settlement's 8 normalised stats
    all_systems_abandoned  custom game or expedition with every system abandoned
    abandoned_start_ua     the expedition start system that ForceStartSystemAbandoned empties
    loading                app state APPGLOBALLOAD: both forced paths are skipped
    """

    def __init__(self, destroyed_atlas: set[int] | None = None, settlement_level: float | None = None,
                 all_systems_abandoned: bool = False, abandoned_start_ua: int | None = None,
                 loading: bool = False) -> None:
        self.destroyed_atlas = set(destroyed_atlas or ())
        self.settlement_level = settlement_level
        self.all_systems_abandoned = all_systems_abandoned
        self.abandoned_start_ua = abandoned_start_ua
        self.loading = loading


# ---------------------------------------------------------------------------- address and voxel
def clamped_address(ua: int) -> int:
    """The address the system roll works on: planet bits dropped, X and Z raised to >= -0x7FF
    and Y to >= -0x7F, so only X or Z = 0x800 (to 0x801) and Y = 0x80 (to 0x81) change."""
    x = max(-0x7FF, _sx(ua & 0xFFF, 12))
    z = max(-0x7FF, _sx((ua >> 12) & 0xFFF, 12))
    y = max(-0x7F, _sx((ua >> 24) & 0xFF, 8))
    return (((ua >> 40) & 0xFFF) << 40 | ((ua >> 32) & 0xFF) << 32
            | (y & 0xFF) << 24 | (z & 0xFFF) << 12 | (x & 0xFFF))


def _address(ua: int) -> dict:
    return {"ua": ua & M64, "hex": f"0x{ua & M64:016X}", "system_ua": ua & SYSTEM_MASK,
            "planet_index": (ua >> 52) & 0xF, "system_index": (ua >> 40) & 0xFFF,
            "galaxy": (ua >> 32) & 0xFF, "x": _sx(ua & 0xFFF, 12), "y": _sx((ua >> 24) & 0xFF, 8),
            "z": _sx((ua >> 12) & 0xFFF, 12)}


def voxel(ua: int) -> dict:
    """GcGalaxyVoxelAttributesData of the UA's voxel, plus its integer distance from
    the centre. Index lists are in roll units (system index - 1). RegionColourValue (a noise
    value the roll never reads) is not ported: None."""
    x, z, y = _sx(ua & 0xFFF, 12), _sx((ua >> 12) & 0xFFF, 12), _sx((ua >> 24) & 0xFF, 8)
    guide, n_bh, n_atlas, renegade, inside = GUIDE_STARS, 1, 1, 0, False
    h = min(F_ONE, max(0.0, f32(math.sqrt(x * x + z * z) / 2047.0)))
    edge = min(F_ONE, max(0.0, f32(h + f32(float(abs(y)) / F_127))))
    dist = int(math.sqrt(x * x + y * y + z * z)) & M32      # cvttsd2si, then compared as float32
    fd = float(dist)
    if GOAL_GAP_VOXEL_DIST > fd:
        guide = n_bh = n_atlas = 0
        inside = True
    if F_1440 > fd and fd > GOAL_GAP_VOXEL_DIST:
        k = int(f32(f32(f32(fd - GOAL_GAP_VOXEL_DIST) * F_120) / F_1440))
        renegade = GUIDE_STARS - min(max(k, 0), GUIDE_STARS)
    bh = [guide + i for i in range(n_bh)]
    atlas = [guide + n_bh + i for i in range(n_atlas)]
    return {"AtlasStationIndices": atlas + [-1] * (12 - n_atlas),
            "BlackholeIndices": bh + [-1] * (12 - n_bh),
            "TransitPopulationDistanceRange": list(TRANSIT_RANGE),
            "AtlasStationCount": n_atlas, "BlackholeCount": n_bh,
            "GuideStarMinimumCount": guide, "GuideStarRenegadeCount": renegade,
            "PurpleSystemsCount": PURPLE_COUNT, "PurpleSystemsStart": PURPLE_START,
            "RegionColourValue": None, "TransitPopulationPerpDistance": TRANSIT_PERP,
            "UnitDistanceFromGoalEdge": edge, "InsideGoalGap": inside, "distance": dist}


# ---------------------------------------------------------------------------- attribute roll
def attributes(ua: int, trace: list | None = None, state: State | None = None) -> dict:
    """The attribute roll on the address as given (no clamp; system() clamps first).
    Keys: the GcGalaxyStarAttributesData names it fills (enums as {value, name}; Anomaly and
    IsSystemSafe as the game derives them), plus three the roll has but the struct has not:
    safe_start_planet (1-based, 0 none), guide_star, empty (Race None from the empty roll).
    A list passed as trace receives one row per draw (see system)."""
    st = state or State()
    ua &= M64
    vox = voxel(ua)
    sid = (((ua >> 40) & 0xFFF) - 1) & 0xFFFF             # sub bx, 1 in 16 bits: system 0 -> 0xFFFF
    word = stream_word(ua & REGION_MASK, sid)
    s = _Stream(word, "attr", trace)
    guide = vox["GuideStarMinimumCount"]
    star = anomaly = 0
    guide_star = sid < guide
    if guide_star:
        count = s.pick(4, "NumberOfPlanets - 3 (guide star)") + 3
        safe = s.pick(count, "safe-start planet - 1 (guide star)") + 1
    else:
        if s.pick(100, "< 30: coloured star, else Yellow") < 30:
            star = s.pick(3, "Type - 1 (Green, Blue, Red)") + 1
        e = sid - guide
        if 0 <= e < vox["BlackholeCount"]:
            anomaly, star = 2, 0
        e -= vox["BlackholeCount"]
        if 0 <= e < vox["AtlasStationCount"] and sid < vox["PurpleSystemsStart"]:
            anomaly, star = 1, 0
        count = s.pick(6, "NumberOfPlanets - 1") + 1
        if vox["GuideStarRenegadeCount"] >= 10 or anomaly or star:
            safe = 0
        else:
            safe = s.pick(count + 1, "safe-start planet (0 = none)")
    if anomaly == 1 and ua in st.destroyed_atlas:
        anomaly = 0
    trading = s.pick(7, "TradingClass")
    f = s.unit("WealthClass: < 0.1 Wealthy, < 0.3 Poor, else Average")
    wealth = 2 if F_0_1 > f else (0 if F_0_3 > f else 1)
    if st.settlement_level is not None:                     # no draw
        lvl = f32(st.settlement_level)
        if lvl > F_0_8:
            wealth = 2
        elif lvl > F_0_5 and wealth < 1:
            wealth = 1
    conflict = s.pick(3, "ConflictLevel")
    race = s.pick(3, "Race (Traders, Warriors, Explorers)")
    if sid < vox["GuideStarRenegadeCount"]:
        star = s.pick(3, "renegade guide star: Type - 1") + 1
    if vox["PurpleSystemsStart"] <= sid < vox["PurpleSystemsStart"] + vox["PurpleSystemsCount"]:
        star = 4
    abandoned = ABANDONED[star] > s.unit(f"AbandonedSystem if < {ABANDONED[star]:.2f}")
    if abandoned:
        wealth = conflict = 0
    else:
        forced = not st.loading and (
            (st.abandoned_start_ua is not None and (st.abandoned_start_ua & SYSTEM_MASK) == ua)
            or st.all_systems_abandoned)
        if forced:
            s.raw("consumed: AbandonedSystem forced by the player state")
            abandoned = True
            wealth = conflict = 0
        elif EMPTY[star] > s.unit(f"empty (Race None) if < {EMPTY[star]:.2f}"):
            race = 7
    extra = 6 - count
    if extra < 1:
        prime = 0
    else:
        hit = s.pick(100, f"NumberOfPrimePlanets 2 if < {PERCENT_CHANCE_EXTRA_PRIME} and room, else 1")
        prime = 2 if hit < PERCENT_CHANCE_EXTRA_PRIME and extra >= 2 else 1
    giant = gas_giant = False
    if star == 4:
        prime += count
        count = 0
        if s.pick(100, "IsGiantSystem if < 15") < 15:
            giant = True
            gas_giant = s.pick(100, "IsGasGiantSystem if < 66") < 66
    if gas_giant:
        count, prime = 0, 6
    pirate = False
    if not ((star == 0 and safe > 0) or abandoned or race == 7):
        if PIRATE[star] > s.unit(f"IsPirateSystem if < {PIRATE[star]:.2f}"):
            pirate, conflict, wealth = True, 3, 3
    return {
        "address": _address(ua),
        "voxel": vox,
        "stream": {"region": ua & REGION_MASK, "position": sid, "word": word,
                   "word_hex": f"0x{word:08X}", "draws": s.n},
        "TradingData": {"TradingClass": _enum(TRADING_CLASSES, trading),
                        "WealthClass": _enum(WEALTH_CLASSES, wealth)},
        "Anomaly": _enum(ANOMALIES, ANOMALY_FROM_ROLL[anomaly]),
        "ConflictData": {"ConflictLevel": _enum(CONFLICT_LEVELS, conflict)},
        "NumberOfPlanets": count,
        "NumberOfPrimePlanets": prime,
        "Race": _enum(ALIEN_RACES, race),
        "Type": _enum(STAR_TYPES, star),
        "AbandonedSystem": abandoned,
        "IsGasGiantSystem": gas_giant,
        "IsGiantSystem": giant,
        "IsPirateSystem": pirate,
        "IsSystemSafe": star == 0 and safe != 0,
        "safe_start_planet": safe,
        "guide_star": guide_star,
        "empty": race == 7,
    }


# ---------------------------------------------------------------------------- bodies
def _layout(ua: int, attrs: dict, trace: list | None, massive: bool) -> dict:
    count = int(attrs["NumberOfPlanets"])
    total = count + int(attrs["NumberOfPrimePlanets"])
    safe = int(attrs["safe_start_planet"])
    stop = safe - 1                                       # a moon run ends at this slot
    seed_in = MIX64(clamped_address(ua))
    s = _Stream(seed_in, "body", trace)
    size, parent, seed = [None] * 16, [-1] * 16, [None] * 16

    def moons(p: int, k: int, end: int, with_seeds: bool) -> int:
        n = s.pick(min(max(end - k, 0), MAX_MOONS) + 1, f"moons of slot {p}")
        row = len(trace) - 1 if trace is not None else None
        while n > 0 and k != stop:
            size[k], parent[k] = 3, p
            if with_seeds:
                seed[k] = s.seed(f"PlanetSeeds[{k}] (moon of slot {p})")
            k += 1
            n -= 1
        if n > 0 and row is not None:
            trace[row]["decides"] += f"; {n} dropped: slot {k} is the safe-start planet"
        return k

    giant = bool(attrs["IsGiantSystem"] or attrs["IsGasGiantSystem"])
    if giant:
        size[0] = 4
        seed[0] = s.seed("PlanetSeeds[0] (the giant)")
        for k in range(1, total):
            size[k], parent[k] = 3, 0
            seed[k] = s.seed(f"PlanetSeeds[{k}] (moon of the giant)")
        n_bodies = max(total, 1)
    else:
        k = 0
        while k < count:                                  # pass 1: sizes and moons, planets
            p = k
            size[k] = s.pick(3, f"PlanetSizes[{k}] (Large, Medium, Small)")
            k += 1
            if size[p] == 0 and massive:
                k = moons(p, k, count, False)
        for j in range(count):                            # pass 2: their seeds
            seed[j] = s.seed(f"PlanetSeeds[{j}]")
        while k < total:                                  # pass 3: prime slots, all inline
            p = k
            size[k] = s.pick(3, f"PlanetSizes[{k}] (Large, Medium, Small; prime slot)")
            seed[k] = s.seed(f"PlanetSeeds[{k}]")
            k += 1
            if size[p] == 0 and massive:
                k = moons(p, k, total, True)
        n_bodies = total

    purple = attrs["Type"]["value"] == 4
    out = []
    for k in range(n_bodies):
        out.append({"slot": k, "planet_index": k + 1, "seed": seed[k], "seed_hex": f"0x{seed[k]:016X}",
                    "size": size[k], "size_name": PLANET_SIZES[size[k]], "is_moon": size[k] == 3,
                    "parent_slot": parent[k] if parent[k] >= 0 else None, "prime": k >= count,
                    "safe_start": k == stop, "initial": k == stop and not purple})
    arrays = {
        "PlanetSeeds": [{"Seed": f"0x{(seed[k] or 0):016X}", "UseSeedValue": k < n_bodies}
                        for k in range(16)],
        "PlanetSizes": [size[k] if k < n_bodies else PLANET_SIZE_DEFAULT for k in range(16)],
        "PlanetParentIndices": parent[:],
    }
    return {"bodies": out, "arrays": arrays, "seed": seed_in, "draws": s.n}


def bodies(ua: int, attrs: dict, trace: list | None = None,
           massive: bool = MASSIVE_SOLAR_SYSTEMS) -> list[dict]:
    """The planets and moons the game draws, one dict per slot (0-based) in the game's order.
    attrs needs NumberOfPlanets, NumberOfPrimePlanets, safe_start_planet, IsGiantSystem,
    IsGasGiantSystem and Type (for `initial` only). The stream is seeded from mix64 of the
    clamped address, so ua may be any address of the system. Per body: seed (VP[0] of its
    Planet record), size (GcPlanetSize), is_moon, parent_slot (a moon's planet), prime (slot >=
    NumberOfPlanets), safe_start (the roll's safe-start planet) and initial (likely: VP[1]
    PlanetClass Initial = the safe-start planet outside purple systems; read from saves)."""
    return _layout(ua, attrs, trace, massive)["bodies"]


def system(ua: int, trace: bool = False, state: State | None = None,
           massive: bool = MASSIVE_SOLAR_SYSTEMS) -> dict:
    """Everything the game makes for the system the address is in: attributes() of the clamped
    address, its 16-slot planet arrays, the body list, and with trace=True one list of every
    draw of both streams: {stream "attr"/"body", draw (1-based per stream), n (pick range, or
    "raw" / "unit"), value (the pick, raw word or float), word (the RNG's 32-bit output),
    decides}. Space POIs (SpacePoi*, NumberOfSpacePois) are not ported."""
    rows: list | None = [] if trace else None
    u48 = clamped_address(ua)
    out = attributes(u48, rows, state)
    lay = _layout(u48, out, rows, massive)
    addr = _address(ua)
    addr.update(clamped=u48, clamped_hex=f"0x{u48:016X}", clamp_changed=u48 != (ua & SYSTEM_MASK),
                x=_sx(u48 & 0xFFF, 12), y=_sx((u48 >> 24) & 0xFF, 8), z=_sx((u48 >> 12) & 0xFFF, 12))
    out["address"] = addr
    out["stream"] = {"attr": out["stream"], "body": {"seed": lay["seed"], "seed_hex": f"0x{lay['seed']:016X}",
                                                     "draws": lay["draws"]}}
    out.update(lay["arrays"])
    out["bodies"] = lay["bodies"]
    out["not_ported"] = ["SpacePoiIds", "SpacePoiSeeds", "SpacePoiInitialDiscoveryLevels",
                         "SpacePoiTypes", "NumberOfSpacePois", "voxel.RegionColourValue"]
    if trace:
        out["trace"] = rows
    return out


# ---------------------------------------------------------------------------- text ids
def texts(attrs: dict, n_trading: int = 0) -> dict:
    """Text ids the game shows for an attributes() / system() result; "" where it shows none.
    Every synonym uses the same draw: the first of init(mix64(system UA)), planet bits 0."""
    w = namegen.Rng(MIX64(attrs["address"]["system_ua"])).next()
    race = attrs["Race"]["value"]
    if attrs["AbandonedSystem"] or race == 7:
        trading, wealth, conflict = NO_ECON_TEXT, "", NO_CONFLICT_TEXT
    else:
        c = attrs["ConflictData"]["ConflictLevel"]["value"]
        v = attrs["TradingData"]["WealthClass"]["value"]
        t = attrs["TradingData"]["TradingClass"]["value"]
        n = n_trading if n_trading > 0 else TRADING_TEXTS
        conflict = f"{CONFLICT_TEXT[c]}{((w * LEVEL_TEXTS[c]) >> 32) + 1}"
        wealth = f"{WEALTH_TEXT[v]}{((w * LEVEL_TEXTS[v]) >> 32) + 1}"
        trading = f"{TRADING_TEXT[t]}{((w * n) >> 32) + 1}"
    return {"TradingClass": trading, "WealthClass": wealth, "ConflictLevel": conflict,
            "Race": RACE_TEXT[race]}


# ---------------------------------------------------------------------------- planet centres
# The game makes the planet centres of any system from its address: the clamped address seeds
# the generator RNG (no mix64), N / P / Type are copied, the placement places the bodies, and
# every component is floored to a whole kilometre. PlayerStateData.PlanetPositions holds the same
# values for the current system.
SOLAR_SYSTEM_SIZE_Y = bits(0x49000000)    # 524288  GcSolarGenerationGlobals.SolarSystemSize.Y
ELEVATION_RANGE = (bits(0xC1F00000), bits(0x41F00000))  # -30, 30  ...ElevationChangeDegreesRange
MAX_RADIUS = {True: bits(0x49742400), False: bits(0x48F42400)}  # 1e6 (Massive), 5e5
ORBIT_SIZE = {True: (0x80, 0x60, 0x40, 0x10, 0x200), False: (0x20, 0x18, 0x10, 4, 0x80)}
PLACE_UNIT = struct.unpack("<d", bytes.fromhex("000010000000f03d"))[0]   # 1 / (2^32 - 1)
F_INV_2PI, F_2PI, F_PI_2, F_PI = bits(0x3E22F983), bits(0x40C90FDB), bits(0x3FC90FDB), bits(0x40490FDB)
F_DEG2RAD, F_RAD2DEG, F_KM = bits(0x3C8EFA35), bits(0x42652EE1), bits(0x3A83126F)
COS_POLY = tuple(bits(b) for b in (0x37CFB4C2, 0x348BDD11, 0x3AB609AA, 0x3D2AAAA3))
SIN_POLY = tuple(bits(b) for b in (0x3638B1AD, 0x32CCAF86, 0x39500BB2, 0x3C088885, 0x3E2AAAAB))
ACOS_POLY = tuple(bits(b) for b in (0x3A3C35D0, 0x3B86E055, 0x3C38B1F9, 0x3CAB9DD2, 0x3D05DF69,
                                    0x3D4F5C74, 0x3DB657D3, 0x3E5BC07B))
LOG2_POLY = tuple(bits(b) for b in (0x3C15B0D9, 0x3D529F3A, 0x3E0BDA0D, 0x3E76ED88, 0x3EB1A9E6,
                                    0x3EF50D4F, 0x3F389DDF, 0x3FB8AA0E))


def _reduce(x: float) -> float:
    t = f32(x * F_INV_2PI)
    t = f32(t + 0.5) if x >= 0 else f32(t - 0.5)
    return f32(x - f32(float(math.trunc(t)) * F_2PI))


def _cos(x: float) -> float:
    """The game's float32 cosine."""
    v, sign = _reduce(x), 1.0
    if v > F_PI_2:
        v, sign = f32(F_PI - v), -1.0
    elif v < -F_PI_2:
        v, sign = f32(-F_PI - v), -1.0
    y = f32(v * v)
    p = f32(COS_POLY[0] - f32(y * COS_POLY[1]))
    p = f32(f32(p * y) - COS_POLY[2])
    p = f32(f32(p * y) + COS_POLY[3])
    p = f32(f32(p * y) - 0.5)
    return f32(f32(f32(p * y) + 1.0) * sign)


def _sin(x: float) -> float:
    """The game's float32 sine."""
    v = _reduce(x)
    if v > F_PI_2:
        v = f32(F_PI - v)
    elif v < -F_PI_2:
        v = f32(-F_PI - v)
    y = f32(v * v)
    p = f32(SIN_POLY[0] - f32(y * SIN_POLY[1]))
    p = f32(f32(p * y) - SIN_POLY[2])
    p = f32(f32(p * y) + SIN_POLY[3])
    p = f32(f32(p * y) - SIN_POLY[4])
    return f32(f32(f32(p * y) + 1.0) * v)


def _acos(c: float) -> float:
    """The arc cosine inlined in the placement: sqrt(1 - |c|) times a degree-8 polynomial."""
    s = abs(c)
    t = f32(math.sqrt(f32(1.0 - s)))
    p = f32(s * ACOS_POLY[0])
    for k, coef in enumerate(ACOS_POLY[1:]):
        p = f32(f32(p - coef) if k % 2 == 0 else f32(p + coef))
        p = f32(p * s)
    a = f32(t * f32(p + F_PI_2))
    return f32(F_PI - a) if c < 0 else a


def _log2(v: float) -> float:
    """The game's float32 log2: frexp, then a polynomial in the mantissa."""
    m, e = math.frexp(v)
    x = f32(f32(f32(m) * 2.0) - 1.0)
    p = f32(LOG2_POLY[1] - f32(x * LOG2_POLY[0]))
    for k, coef in enumerate(LOG2_POLY[2:]):
        p = f32(p * x)
        p = f32(p - coef) if k % 2 == 0 else f32(p + coef)
    return f32(f32(p * x) + float(e - 1))


def body_radius(size: int, massive: bool = MASSIVE_SOLAR_SYSTEMS) -> float:
    """A body's radius in metres by GcPlanetSize: the size table's number r,
    p = 2^ceil(log2 r), then (p - max(p - r, 1)) * 32 * 32. Massive: Large 130048, Medium 98304,
    Small 64512, Moon 15360, Giant 523264. The placement spaces bodies with it, and the planet
    code computes the same number."""
    r = ORBIT_SIZE[massive][size] if 0 <= size <= 4 else 8
    p = int(f32(2.0 ** math.ceil(_log2(float(r)))))
    return f32(f32(float(p - max(p - r, 1)) * 32.0) * 32.0)


def _sphere(n: int, seed: int) -> list[tuple[float, float, float]]:
    """n points of a Fibonacci sphere, the start index rotated by the seed."""
    off = f32(2.0 / float(n))
    inc = f32(f32(3.0 - f32(math.sqrt(5.0))) * F_PI)
    half = f32(off * 0.5)
    out = []
    for k in range(n):
        y = f32(f32(f32(float(k) * off) - 1.0) + half)
        r = f32(math.sqrt(f32(1.0 - f32(y * y))))
        phi = f32(float(((k + seed) & M32) % n) * inc)
        out.append((f32(_cos(phi) * r), y, f32(_sin(phi) * r)))
    return out


def planet_positions(ua: int, massive: bool = MASSIVE_SOLAR_SYSTEMS, moons_placed: bool = True) -> dict:
    """The planet centres of the system the address is in, as the game computes them: one entry
    per body in slot order, `centre` = PlanetPositions[slot] in the star-system frame (metres,
    whole kilometres), `position_m` = the placement's own value before the kilometre floor, `radius`
    = body_radius(). `PlanetPositions` is the 16-slot array with zeros past the last body.
    moons_placed=False is the placement with its run-time switch at 0: moons stay at
    the origin."""
    s = system(ua, massive=massive)
    n, primes = s["NumberOfPlanets"], s["NumberOfPrimePlanets"]
    sizes, parents = s["PlanetSizes"], s["PlanetParentIndices"]
    rng = namegen.Rng(s["address"]["clamped"])
    draws = [0]

    def unit() -> float:
        draws[0] += 1
        return f32(rng.next() * PLACE_UNIT)

    def nxt() -> int:
        draws[0] += 1
        return rng.next()

    st = {"angle": f32(f32(unit() * 360.0) - 180.0)}
    radius = [body_radius(sizes[k], massive) if k < n + primes else 0.0 for k in range(16)]
    st["n"] = sum(1 for k in range(n) if parents[k] == -1)
    st["dist"] = f32(radius[0] * 2.0)
    st["step"] = f32(360.0 / float(max(st["n"] - 1, 1)))
    pos = [(0.0, 0.0, 0.0)] * 16
    count = [0] * 16

    def place(k: int, draw) -> None:
        half = f32(st["step"] * 0.5)
        delta = f32(f32(draw() * f32(f32(st["step"] * 1.5) - half)) + half)
        lim = max(0.0, f32(f32(SOLAR_SYSTEM_SIZE_Y * 0.5) - f32(radius[k] + radius[k])))
        a = _acos(max(-1.0, min(1.0, f32(lim / st["dist"]))))
        st["angle"] = f32(st["angle"] + delta)
        hi = f32(f32(F_PI_2 - a) * F_RAD2DEG)
        lo = max(f32(-hi), ELEVATION_RANGE[0])
        hi = min(hi, ELEVATION_RANGE[1])
        elev = f32(-f32(f32(draw() * f32(hi - lo)) + lo) * F_DEG2RAD)
        ce, ar, d = _cos(elev), f32(st["angle"] * F_DEG2RAD), st["dist"]
        pos[k] = (float(math.floor(f32(f32(_sin(ar) * ce) * d))), float(math.floor(f32(_sin(elev) * d))),
                  float(math.floor(f32(f32(_cos(ar) * ce) * d))))
        if st["n"] > 0:
            r3 = f32(radius[k] * 3.0)
            t = f32(f32(f32(MAX_RADIUS[massive] - d) / float(st["n"])) - r3)
            st["dist"] = f32(d + f32(f32(f32(t * draw()) + r3) + r3))

    for k in range(n):                                    # the planets
        if sizes[k] == 3:
            count[parents[k]] += 1
        else:
            place(k, unit)
    dirs = {k: _sphere(count[k], nxt()) for k in range(n) if count[k]}
    if st["n"] > 0:
        nxt()                                             # pick(non-moons): flags one planet
    prime_rng = namegen.Rng(0)                            # the prime slots run on a copy
    prime_rng.s0, prime_rng.s1 = rng.s0, rng.s1

    def punit() -> float:
        draws[0] += 1
        return f32(prime_rng.next() * PLACE_UNIT)

    for k in range(n, n + primes):                        # the prime slots
        if parents[k] == -1:
            st["n"] += 1
        if sizes[k] == 3:
            count[parents[k]] += 1
        else:
            place(k, punit)
    if s["Type"]["value"] == 4:
        nxt()                                             # purple: a pick on the main state
    for k in range(n, n + primes):
        if count[k]:
            draws[0] += 1
            dirs[k] = _sphere(count[k], prime_rng.next())
    if moons_placed:
        for k in range(n + primes):                       # moons: beside their planet
            if sizes[k] == 3:
                p = parents[k]
                d = f32(f32(radius[p] * 1.5) + f32(radius[k] + radius[k]))
                count[p] -= 1
                v = dirs[p][count[p]]
                pos[k] = tuple(float(math.floor(f32(f32(d * v[i]) + pos[p][i]))) for i in range(3))
    centre = [tuple(float(math.floor(f32(c * F_KM))) * 1000.0 for c in pos[k]) for k in range(16)]
    total = n + primes
    out = []
    for b in s["bodies"]:
        k = b["slot"]
        out.append({"slot": k, "planet_index": k + 1, "size_name": b["size_name"], "is_moon": b["is_moon"],
                    "parent_slot": b["parent_slot"], "prime": b["prime"], "radius": radius[k],
                    "position_m": list(pos[k]), "centre": list(centre[k])})
    return {"address": s["address"], "bodies": out,
            "PlanetPositions": [list(centre[k]) if k < total else [0.0, 0.0, 0.0] for k in range(16)],
            "draws": draws[0]}


#: PrimeBiomeProbability's Purple list, in GcBiomeType order (index 14: Waterworld): the only
#: list that gives water worlds a weight, so only a purple system's Large, Medium or Small
#: bodies can be one, and none in a giant system (confirmed)
PURPLE_BIOME_WEIGHTS = (1, 1, 1, 1, 1, 1, 1, 1, 0.66, 0.66, 0.66, 0, 0.2, 0.2, 0.66, 0, 0)
WATERWORLD = 14
_UNIT = 1.0 / 4294967295.0              # a double: the game's 1/(2^32 - 1), not 2^-32


def water_worlds(ua: int) -> list[bool]:
    """Which bodies of the system at ``ua`` are water worlds, in slot order (system()'s
    bodies): the biome builder's draw for each (the system RNG's copy after the placement's two
    draws, (x % 11) + 3 skipped, two draws a body; likely: it agrees with 100,000 invented
    systems and every water world in the test saves)."""
    s = system(ua)
    if s["Type"]["value"] != 4 or s["IsGiantSystem"] or s["IsGasGiantSystem"]:
        return [False] * len(s["bodies"])
    weights = [namegen.f32(p) for p in PURPLE_BIOME_WEIGHTS]
    total = 0.0
    for p in weights:
        total = namegen.f32(total + p)
    r = namegen.Rng(s["address"]["clamped"])
    r.next()                            # the placement's two draws: the start angle,
    r.next()                            # the purple pick
    for _ in range(r.next() % 11 + 3):  # the biome builder's skip before the prime slots
        r.next()
    out = []
    for body in s["bodies"]:            # every slot of a purple system is prime: two draws
        t = namegen.f32(namegen.f32(r.next() * _UNIT) * total)
        r.next()                        # the sub-type
        pick = 0
        for i, p in enumerate(weights):
            if p > t:
                pick = i
                break
            t = namegen.f32(t - p)
        out.append(body["size"] != 3 and pick == WATERWORLD)
    return out


def up_at(point: tuple[float, float, float], centre: tuple[float, float, float]) -> tuple[float, float, float]:
    """The planet's up at a system-frame point: (point - centre) normalised."""
    d = [p - c for p, c in zip(point, centre)]
    n = math.sqrt(sum(x * x for x in d)) or 1.0
    return tuple(x / n for x in d)
