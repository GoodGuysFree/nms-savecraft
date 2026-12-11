"""The names the game makes up for what a player did not name (game 7.14): starships,
multi-tools, the freighter, frigates, star systems, stations, planets, regions, galaxies and
creatures, each from a seed, as the game does every time it shows one. No Tk here; standard
library only.

The method matches the game's own results (0 differences); the data it draws from comes
through the game-data interface: ``namegen.markov`` (the made-up word's letter models),
``namegen.filter`` (its bad-word rules), ``namegen.words`` (which word ids each generator
draws from, and how many) and the word and format texts in ``text.<language>``. A set
without those tables (an older one) gives no generator (:func:`of`): the caller shows what it
showed before.
"""
from __future__ import annotations

import struct

M32 = 0xFFFFFFFF
M64 = (1 << 64) - 1
MWC = 0x5A76F899                      # multiply-with-carry multiplier of cTkPersonalRNG
MIX1, MIX2 = 0x64DD81482CBD31D7, 0xE36AA5C613612997
K128 = 0x9DDFEA08EB382D69             # Hash128to64 multiplier (creature names)
STATION_SEED_ADD = 0xE64916
GALAXY_HASH = (0x3D0000, 0xCC9E2D51, 0x85EBCA6B)
NAME_MAX = 0x7E                       # bytes kept of a name (127-byte buffers)
WORD_MAX = 0x3F                       # letters kept of a procedural word

SELECTORS = ["Generic", "Mineral", "Region_NO", "Region_RU", "Region_CH", "Region_JP",
             "Region_LT", "Region_FL"]  # GcNameGeneratorTypes.MarkovSelectorEnum
SHIP_CLASSES = ["Freighter", "Dropship", "Fighter", "Scientific", "Shuttle", "PlayerFreighter",
                "Royal", "Alien", "Sail", "Robot", "Corvette", "SwarmDrone"]
FRIGATE_CLASSES = ["Combat", "Exploration", "Mining", "Diplomacy", "Support", "Normandy",
                   "DeepSpace", "DeepSpaceCommon", "Pirate", "GhostShip", "Swarm"]
SHIP_ALIEN, SHIP_ROBOT = 7, 9
FRIGATE_FIXED = {5: "UI_NORMANDY_NAME", 9: "UI_GHOSTSHIP_NAME", 6: "UI_EXPED_ROGUE_FRIG_MARKER"}
FRIGATE_LIVING = 7
FREIGHTER_UNFLAGGED_SEED = 0x400
EXOCRAFT_TITLES = ["VEHICLE_BUGGY_TITLE_L", "VEHICLE_BIKE_TITLE_L", "VEHICLE_TRUCK_TITLE_L",
                   "VEHICLE_WHEELEDBIKE_TITLE_L", "VEHICLE_HOVERCRAFT_TITLE_L",
                   "VEHICLE_SUBMARINE_TITLE_L", "VEHICLE_MECH_TITLE_L"]
FREIGHTER_FORMAT = "FRIGATE_NAME_FORMAT_1"
PLANET_STYLE_NEW = "NAMEGEN_PLANET_STYLE_10"
NEW_PLANET_BITS = 0x3D0F5C29          # 0.035f: chance of the "New %PROCNORM%" style
GALAXY_TEXTS = ["MAIN_GALAXY", "SECOND_GALAXY", "THIRD_GALAXY", "FOURTH_GALAXY", "FIFTH_GALAXY"]
GALAXY_FORMAT = "UI_GALAXY_FORMAT"
GALAXY_COUNT = 256
#: The multi-tool models of weapon class Staff (a game-data join, ``likely``).
STAFF_MODELS = frozenset(
    f"MODELS/COMMON/WEAPONS/MULTITOOL/{name}.SCENE.MBIN"
    for name in ("STAFFMULTITOOL", "STAFFMULTITOOLATLAS", "STAFFMULTITOOLBONE",
                 "STAFFMULTITOOLRUIN", "STAFFNPCMULTITOOL"))

VOWELS = frozenset("aeiou")
VOWELS_Y = frozenset("aeiouy")
AEIOU = "aeiou"
LEAD_S_OK = frozenset("hklmnprtwy")   # s + these keeps a leading consonant pair
LEAD_OK = {"h": frozenset("ctw"), "l": frozenset("bcfgps"), "r": frozenset("bcdfgkpt"),
           "w": frozenset("dgt"), "y": frozenset("hmr")}  # second letter -> allowed first letters
GREEK = [0x3B1 + i for i in range(25) if i != 0x11]  # alpha..omega without final sigma
ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
         (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
SYSTEM_SELECTORS = [2, 3, 4, 5, 7]
LATIN = ["ium", "ima", "ica", "osa", "eus", "era", "eum", "ae", "ea", "ia", "is", "ii", "us", "um"]
PLANET_BITS = 0xF << 52               # cleared from a universe address for the system seed
REGION_MASK = 0xFF_FFFFFFFF           # galaxy byte + voxel X, Y, Z

# Squadron pilots, by GcAlienRace: Traders, Warriors, Explorers,
# Robots, Atlas, Diplomats, Exotics, None, Builders.
RACE_SEL = [2, 4, 3, 0, 0, 7, 0, 3, 0]          # the word's letter model
RACE_TITLE_PREFIX = ["TRA", "WAR", "EXP", "", "", "DIP", "FIF", "", "BUI"]
RACE_TITLE_COUNT = [40, 40, 40, 1, 1, 10, 1, 1, 40]   # 1: an id no language has, shown bare
PILOT_LAYOUT = "NPC_NAME_LAYOUT"                # "%TITLE% %NAME%"
PILOT_LABEL = "UI_SQUADRON_PILOT_PREFIX"        # "Pilot: %NAME%"
#: GcNPCComponentData.Race of each pilot model (SquadronPilots[i].NPCResource.Filename)
NPC_MODEL_RACE = {"NPCGEK": 0, "NPCVYKEEN": 1, "NPCKORVAX": 2, "NPCFOURTH": 5, "NPCFIFTH": 5,
                  "NPCASTRO": 5, "NPCUNIQUE": 5, "NPCSPECIALSHOP": 5, "NPCROBOT": 8,
                  "NPCROBOT_SPIDER": 8}

# Companions and eggs (their seed from the load converter).
PET_HARD = ["ak", "akk", "ash", "ax", "az", "ekk", "esh", "ex", "ez", "ic", "ik", "ikk", "iss", "ix",
            "iz", "ok", "okk", "oss", "osh", "ox", "oxis", "oz", "uk", "ukk", "ush", "uss", "ux",
            "uz"]
PET_SOFT = ["a", "i", "ee", "ia", "ie", "iva", "eve", "elle", "ella", "itso", "ito", "ico", "ina",
            "etta", "inny", "eeny", "etto", "itta", "ita", "inna", "innia", "oz", "y", "pito", "il",
            "ila", "ava", "oop", "ippo", "ipti", "illy"]
#: CreatureIDs with the hard endings; never given a doubled name; given a serial number
PET_HARD_IDS = frozenset({"FIEND", "SCUTTLER_PET", "QUAD_PET", "BUGFIEND", "HORROR_PET",
                          "SPIDERQUAD_PET"})
PET_NO_DOUBLE = frozenset({"FIEND", "SCUTTLER_PET", "BUGFIEND", "LANDSQUID_PET"})
PET_ROBOTIC = frozenset({"QUAD_PET", "ROBO_PET", "HOVER_PET", "ROBO_RODENT", "SPIDERQUAD_PET"})
PET_ID_ALIAS = {"QUAD": "QUAD_PET"}   # the load converter renames the id first
PET_FORM_BITS = (0x3EB33333, 0x3F333333, 0x3F666666)  # 0.35f, 0.7f, 0.9f, each tested as c > r
PET_NAME_MAX = 31                     # bytes the run-time name field keeps
EGG_TITLE, EGG_SUB = "PET_EGG_TITLE", "PET_EGG_SUB"   # namegen.words: by_creature, "*" the rest


class TablesError(ValueError):
    """The game data's name tables are not of the shape the generators expect."""


# --- the random-number generator and its helpers ------------------------------------------------

def f32(x: float) -> float:
    """Round a double to the nearest float32, as the game does."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def bits_f32(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits & M32))[0]


class Rng:
    """cTkPersonalRNG: a 32-bit multiply-with-carry generator seeded from a 64-bit value."""

    def __init__(self, seed: int) -> None:
        lo, hi = seed & M32, (seed >> 32) & M32
        self.s0 = (lo + (1 if lo == 0 else 0)) & M32
        self.s1 = (((lo << 16) | (lo >> 16)) & M32) ^ hi ^ lo

    def next(self) -> int:
        x = self.s0 * MWC + self.s1
        self.s0, self.s1 = x & M32, x >> 32
        return self.s0

    def below(self, n: int) -> int:
        """0..n-1."""
        return (self.next() * n) >> 32

    def unit(self) -> float:
        return f32(self.next() * 2.0 ** -32)


def mix64(h: int) -> int:
    """The 64-bit avalanche the item, region and galaxy generators apply first."""
    h &= M64
    h = ((h ^ (h >> 33)) * MIX1) & M64
    h = ((h ^ (h >> 33)) * MIX2) & M64
    return h ^ (h >> 33)


def hash128to64(a: int, b: int) -> int:
    """CityHash-style Hash128to64 of a creature's two seeds."""
    x = (((a ^ b) & M64) * K128) & M64
    x ^= x >> 47
    y = (((x ^ a) & M64) * K128) & M64
    y ^= y >> 47
    return (y * K128) & M64


def galaxy_seed(index: int) -> int:
    """The 64-bit seed of a galaxy's word, from its 0-based index."""
    k = ((((index ^ GALAXY_HASH[0]) & M32) >> 16) ^ index) & M32
    k = (k * 9) & M32
    k ^= k >> 4
    a = (k * GALAXY_HASH[1]) & M32
    d = (k * GALAXY_HASH[2]) & M32
    return ((a ^ (a >> 15)) << 32) | (d ^ (d >> 15))


def pet_creature_id(cid: str) -> str:
    """A save's CreatureID as the game keys a companion or egg: no ^, QUAD as QUAD_PET."""
    cid = cid[1:] if cid.startswith("^") else cid
    return PET_ID_ALIAS.get(cid, cid)


def pet_seed(cid: str, t: int) -> int:
    """The name seed of a companion (t = BirthTime) or an egg (t = LastEggTime)."""
    raw = pet_creature_id(cid).encode("ascii").ljust(16, b"\0")[:16]
    lo, hi = int.from_bytes(raw[:8], "little"), int.from_bytes(raw[8:], "little")
    return hash128to64(t & M64, hash128to64(lo, hi))


def npc_race(filename: str) -> int | None:
    """GcAlienRace of a pilot's model file (NPCResource.Filename); None for another model."""
    return NPC_MODEL_RACE.get(filename.replace("\\", "/").rsplit("/", 1)[-1].split(".")[0].upper())


def roman(n: int) -> str:
    out = ""
    for value, digits in ROMAN:
        while n >= value:
            out += digits
            n -= value
    return out


def cap(word: str) -> str:
    return word[:1].upper() + word[1:]


def fill(fmt: str, values: list[tuple[str, str]]) -> str:
    """Replace each token once (its first occurrence), in this order; keep NAME_MAX bytes."""
    for token, value in values:
        fmt = fmt.replace(token, value, 1)
    return fmt.encode("utf-8")[:NAME_MAX].decode("utf-8", "ignore")


def letter(rng: Rng) -> str:
    return chr(65 + rng.below(26))


def shipcode(rng: Rng) -> str:
    """%SHIPCODE%: digit, letter, letter drawn in that order, written last letter first."""
    digit = rng.below(9) + 1
    c = letter(rng)
    return letter(rng) + c + str(digit)


def serial(rng: Rng) -> str:
    """%SERIALNUM% / %NUM%: 2 or 3 segments joined by - or /."""
    out = ""
    for seg in range((rng.next() >> 31) + 2):
        kind = rng.below(5)
        if seg:
            out += "-" if rng.next() & 1 else "/"
        if kind == 0:
            c = letter(rng)
            out += c + str(rng.below(99) + 1)
        elif kind == 1:
            out += letter(rng) + letter(rng) + str(rng.below(10))
        elif kind == 2:
            c = letter(rng)
            out += str(rng.below(99) + 1) + c
        elif kind == 3:
            out += letter(rng)
        else:
            out += str(rng.below(10))
    return out


def greek(rng: Rng) -> str:
    return chr(GREEK[rng.below(len(GREEK))])


def _insert(s: str, pos: int, c: str) -> str:
    return s[:pos] + c + s[pos:]


def _choose(opts, f: float, uniform: bool) -> str:
    """Next letter: a fixed one, or from (letter, probability) by f, uniformly or weighted."""
    if isinstance(opts, str):
        return opts
    if uniform:
        return opts[int(f32(f32((len(opts) - 1) * f) + 0.5))][0]
    cum = 0.0
    for c, p in opts:
        cum = f32(cum + p)
        if cum >= f:
            return c
    return opts[-1][0]


def _run4(s: str) -> int:
    """Start of the first run of three non-vowels followed by a fourth that is not a or y, or -1."""
    run = 0
    for i, c in enumerate(s):
        if run == 3:
            if c not in VOWELS_Y:
                return i - 3
            run = 0
        run = 0 if c in VOWELS else run + 1
    return -1


# --- the generators -------------------------------------------------------------------------

class NameGen:
    """The name generators over one set of tables (letter models, filter, words, text)."""

    def __init__(self, markov: list[dict], filters: list[dict], text: dict[str, str],
                 drawn: dict[str, dict[str, int]], words: dict[str, dict] | None = None,
                 galaxies: list[str | None] | None = None) -> None:
        if len(markov) != len(SELECTORS):
            raise TablesError(f"{len(markov)} letter models, expected {len(SELECTORS)}")
        self.start: list[list[str]] = []
        self.next: list[dict] = []
        for entry in markov:
            s = entry["start"]
            self.start.append([s[i:i + 3] for i in range(0, len(s), 3)])
            self.next.append({k: v if isinstance(v, str) else tuple((c, bits_f32(b)) for c, b in v)
                              for k, v in entry["next"].items()})
        self.filters: dict[str, list[tuple[str, int, str]]] = {}
        patterns = sorted(r["pattern"] for r in filters)
        for a, b in zip(patterns, patterns[1:]):
            if b.startswith(a):         # the game's tree lets at most one rule match at a place
                raise TablesError(f"filter patterns {a!r} and {b!r} overlap")
        for r in filters:
            self.filters.setdefault(r["pattern"][0], []).append(
                (r["pattern"], r["offset"], r["options"]))
        self.text = text
        self.drawn = drawn
        self.words = words
        self.galaxies = galaxies

    def t(self, text_id: str) -> str:
        """A text in this set's language; a missing one shows as its bare id, as in the game."""
        return self.text.get(text_id, text_id)

    def draw_id(self, rng: Rng, family: str, gen: str) -> str:
        """One draw over the ids generator ``gen`` uses of ``family``; returns the text id."""
        k = rng.below(self.drawn[family][gen])
        if self.words is not None:
            return self.words[family]["ids"][k]
        return f"{family}_{k + 1}"

    def pick(self, rng: Rng, family: str, gen: str) -> str:
        return self.t(self.draw_id(rng, family, gen))

    # the made-up word

    def _filter(self, rng: Rng, s: str) -> str:
        b = list(s)
        for i in range(len(b)):
            for pattern, offset, options in self.filters.get(b[i], ()):
                if "".join(b[i:i + len(pattern)]) == pattern:
                    b[i + offset] = options[rng.below(len(options))]
                    break
        return "".join(b)

    def word(self, rng: Rng, sel: int, mn: int, mx: int) -> str:
        """One lower-case made-up word of letter model ``sel``, about mn..mx letters."""
        start = self.start[sel]
        buf = start[rng.below(len(start))]
        uniform = bool(rng.next() & 1)
        count = mn - 3 + rng.below(mx - mn + 1)
        total, cur, tries, k = count, sel, 8, 0
        while k < total:
            opts = self.next[cur].get(buf[-3:])
            f = rng.unit()              # drawn even at a dead end
            c = _choose(opts, f, uniform) if opts is not None else ""
            if c:
                if len(buf) < WORD_MAX:
                    buf += c
                count -= 1
            else:
                cur = (cur + 1) & 7
                k -= 1
                tries -= 1              # per word, never reset by a success
                if tries == 0:
                    if count < 3:
                        break
                    new = start[rng.below(len(start))]  # the original model's start table
                    # the game reads buf[k + 3], one letter early after each joining letter
                    last_v = k + 3 < len(buf) and buf[k + 3] in VOWELS
                    first_v = new[0] in VOWELS
                    if last_v and first_v:
                        buf += "'"
                    elif not last_v and not first_v:
                        buf += AEIOU[rng.below(5)]
                    buf = (buf + new)[:WORD_MAX]
                    k += 3
                    count -= 3
                    tries = 1
            k += 1
        out = buf[:WORD_MAX]
        a, b = out[0], out[1] if len(out) > 1 else "\0"
        if a not in VOWELS and b not in VOWELS:
            if not ((a == "s" and b in LEAD_S_OK) or (b in LEAD_OK and a in LEAD_OK[b])):
                out = _insert(out, 1, AEIOU[rng.below(5)])
        if len(out) >= 2:
            d, c = out[-2], out[-1]
            if d == "g":
                need = False
            elif c == "w":
                need = d not in VOWELS
            else:
                need = d in {"b": "gn", "d": "bdfghkmpst", "g": "l", "p": "bdhkt", "r": "bfg",
                             "t": "g"}.get(c, "")
            if need:
                out = _insert(out, len(out) - 1, AEIOU[rng.below(5)])
        run = _run4(out)
        if run != -1:
            pos = run + 1 + ((rng.next() * 3) >> 32)
            out = _insert(out, pos, AEIOU[rng.below(5)])
        return self._filter(rng, out)

    # items (the seed mixed first)

    def ship(self, seed: int, ship_class: int = 2) -> str:
        """A starship of any GcSpaceshipClasses value."""
        if ship_class == SHIP_ALIEN:
            return self.living(seed)
        if ship_class == SHIP_ROBOT:
            return self.robot(seed)
        rng = Rng(mix64(seed))
        noun = self.pick(rng, "NAMEGEN_SHIP_NOUN", "ship")
        verb = self.pick(rng, "NAMEGEN_SHIP_VERB", "ship")
        poss = self.pick(rng, "NAMEGEN_SHIP_POSESSION", "ship")
        prop = self.pick(rng, "NAMEGEN_SHIP_PROPERTY", "ship")
        adj = self.pick(rng, "NAMEGEN_SHIP_ADJ", "ship")
        numeral = roman(rng.below(18) + 2)
        code = shipcode(rng)
        proc = cap(self.word(rng, 5, 5, 8))
        fmt = self.pick(rng, "NAMEGEN_SHIP_FORMAT", "ship")
        return fill(fmt, [("%NOUN%", noun), ("%PROPERTY%", prop), ("%VERB%", verb),
                          ("%ADJECTIVE%", adj), ("%PROCNAME%", proc), ("%SHIPCODE%", code),
                          ("%NUMERAL%", numeral), ("%POSSESSION%", poss)])

    def living(self, seed: int) -> str:
        """Living ships (class Alien) and living frigates (DeepSpaceCommon)."""
        rng = Rng(mix64(seed))
        code = shipcode(rng)
        proc = self.word(rng, 3, 5, 10)
        prefix = self.pick(rng, "PREFIXGEN_WEIRDSHIP_PREFIX", "living")
        fmt = self.pick(rng, "NAMEGEN_WEIRDSHIP_FORMAT", "living")
        return fill(fmt, [("%PROCNAME%", cap(proc)), ("%SHIPCODE%", code), ("%PREFIX%", prefix)])

    def robot(self, seed: int) -> str:
        """Robot (Sentinel) ships; no made-up word."""
        rng = Rng(mix64(seed))
        fmt = self.pick(rng, "NAMEGEN_ROBOTSHIP_FORMAT", "robot")
        sym1 = greek(rng)
        sym2 = greek(rng)
        name = self.pick(rng, "NAMEGEN_ROBOTSHIP_NAME", "robot")
        num = serial(rng)
        return fill(fmt, [("%NAME%", name), ("%SYM1%", sym1), ("%SYM2%", sym2), ("%NUM%", num)])

    def multitool(self, seed: int, staff: bool = False) -> str:
        """A multi-tool; ``staff``: weapon class Staff (a staff model)."""
        rng = Rng(mix64(seed))
        noun = self.pick(rng, "NAMEGEN_WEAP_NOUN", "multitool")
        prop = self.pick(rng, "NAMEGEN_WEAP_PROPERTY", "multitool")
        adj = self.pick(rng, "NAMEGEN_STAFF_ADJ" if staff else "NAMEGEN_WEAP_ADJ", "multitool")
        w1 = self.pick(rng, "NAMEGEN_WEAP_COMP1", "multitool")
        w2 = self.pick(rng, "NAMEGEN_WEAP_COMP2", "multitool")
        sn = serial(rng)
        numeral = roman(rng.below(18) + 2)
        proc = cap(self.word(rng, 3, 5, 8))
        fmt = self.pick(rng, "NAMEGEN_STAFF_FORMAT" if staff else "NAMEGEN_WEAP_FORMAT",
                        "multitool")
        sym = greek(rng)
        return fill(fmt, [("%NOUN%", noun), ("%PROPERTY%", prop), ("%WEAP1%", w1),
                          ("%WEAP2%", w2), ("%PROCNAME%", proc), ("%NUMERAL%", numeral),
                          ("%SERIALNUM%", sn), ("%ADJECTIVE%", adj), ("%SYM%", sym)])

    def freighter(self, seed: int | None = None) -> str:
        """The player's freighter; ``seed`` None: CurrentFreighter.Seed's flag is false."""
        rng = Rng(mix64(FREIGHTER_UNFLAGGED_SEED if seed is None else seed))
        code = self.pick(rng, "NAMEGEN_FRIGATE_CODE", "freighter")
        number = str(rng.below(9) + 1)
        mx = 8 + rng.below(3)
        proc = cap(self.word(rng, 5, 8, mx))
        return fill(self.t(FREIGHTER_FORMAT), [("%PROCNAME%", proc), ("%CODE%", code),
                                               ("%NUMBER%", number)])

    def frigate(self, seed: int, frigate_class: int = 0) -> str:
        """A frigate of any GcFrigateClass value."""
        if frigate_class in FRIGATE_FIXED:
            return self.t(FRIGATE_FIXED[frigate_class])
        if frigate_class == FRIGATE_LIVING:
            return self.living(seed)
        rng = Rng(mix64(seed))
        noun = self.pick(rng, "NAMEGEN_SHIP_NOUN", "frigate")
        verb = self.pick(rng, "NAMEGEN_SHIP_VERB", "frigate")
        poss = self.pick(rng, "NAMEGEN_SHIP_POSESSION", "frigate")
        prop = self.pick(rng, "NAMEGEN_SHIP_PROPERTY", "frigate")
        adj = self.pick(rng, "NAMEGEN_SHIP_ADJ", "frigate")
        code = self.pick(rng, "NAMEGEN_FRIGATE_CODE", "frigate")
        number = str(rng.below(9) + 1)
        proc = cap(self.word(rng, 5, 5, 8))
        fmt = self.pick(rng, "FRIGATE_NAME_FORMAT", "frigate")
        return fill(fmt, [("%NOUN%", noun), ("%PROPERTY%", prop), ("%VERB%", verb),
                          ("%ADJECTIVE%", adj), ("%PROCNAME%", proc), ("%CODE%", code),
                          ("%NUMBER%", number), ("%POSSESSION%", poss)])

    def exocraft(self, index: int) -> str:
        """Not generated: the vehicle type's title by VehicleOwnership index."""
        from .exocraft import never_owned
        if never_owned("exocraft", index):
            return ""                   # the cut Hovercraft is never named
        return self.t(EXOCRAFT_TITLES[index]) if 0 <= index < len(EXOCRAFT_TITLES) else ""

    # places (a seed of each kind's own)

    def system(self, ua: int) -> str:
        """A star system; seed = the universe address with the planet bits cleared, not mixed."""
        rng = Rng(ua & ~PLANET_BITS & M64)
        sel = SYSTEM_SELECTORS[rng.below(len(SYSTEM_SELECTORS))]
        mx = (rng.next() >> 30) + 6
        name = cap(self.word(rng, sel, 6, mx))
        if len(name) <= 7 and rng.below(100) < 50:
            sel2 = SYSTEM_SELECTORS[rng.below(len(SYSTEM_SELECTORS))]
            name = fill(name + "-" + cap(self.word(rng, sel2, 3, 5)), [])
        if rng.below(100) < 30:
            name = fill(name + " " + roman(rng.below(19) + 1), [])
        return name

    def station(self, ua: int, sysname: str | None = None) -> str:
        """A station; ``sysname``: the system's shown name (uploaded, else generated)."""
        seed = ua & ~PLANET_BITS & M64
        rng = Rng((seed + STATION_SEED_ADD) & M64)
        fmt = self.pick(rng, "NAMEGEN_SPACESTATION", "station")
        return fill(fmt, [("%SYSNAME%", self.system(seed) if sysname is None else sysname)])

    def planet(self, seed: int) -> str:
        """A planet; seed = VP[0] of the planet's discovery record, not mixed."""
        rng = Rng(seed & M64)
        adorn = self.pick(rng, "NAMEGEN_PLANET_ADORN", "planet")
        r2 = rng.next()
        r3 = rng.next()
        shortcode = f"{chr(((r3 * 26) >> 32) + 65)}{((r2 * 50) >> 32) + 1}"
        numeral = roman(rng.below(18) + 2)
        n1 = rng.below(9) + 1
        c = letter(rng)
        n2 = rng.below(89) + 11
        longcode = f"{n2}/{c}{n1}"
        procnorm = cap(self.word(rng, 7, 4, 8))
        procshort = cap(self.word(rng, 5, 4, 5))
        proclong = cap(self.word(rng, 7, 6, 10))
        style = self.draw_id(rng, "NAMEGEN_PLANET_STYLE", "planet")
        if rng.unit() < bits_f32(NEW_PLANET_BITS):
            style = PLANET_STYLE_NEW
        return fill(self.t(style), [("%PROCNORM%", procnorm), ("%PROCSHORT%", procshort),
                                    ("%PROCLONG%", proclong), ("%ADORN%", adorn),
                                    ("%NUMERAL%", numeral), ("%LONGCODE%", longcode),
                                    ("%SHORTCODE%", shortcode)])

    def region(self, ua: int) -> str:
        """A region; seed = mix64 of the universe address's galaxy byte and voxel X, Y, Z."""
        rng = Rng(mix64(ua & REGION_MASK))
        mx = (rng.next() >> 30) + 6
        name = cap(self.word(rng, 0, 6, mx))
        if rng.below(100) < 80:
            return fill(self.pick(rng, "NAMEGEN_SUFFIX_REGION", "region"), [("%NAME%", name)])
        return name

    def galaxy_word(self, index: int) -> str:
        """The made-up word of galaxy index >= 5 (no " Galaxy")."""
        rng = Rng(mix64(galaxy_seed(index)))
        mx = (rng.next() >> 30) + 9
        return cap(self.word(rng, 0, 9, mx))

    def galaxy(self, index: int) -> str:
        """The galaxy's name as the game shows it, by 0-based RealityIndex."""
        if not 0 <= index < GALAXY_COUNT:
            raise ValueError(f"galaxy index {index} is not 0..{GALAXY_COUNT - 1}")
        if index < len(GALAXY_TEXTS):
            return self.t(GALAXY_TEXTS[index])
        return fill(self.t(GALAXY_FORMAT), [("%GALNAME%", self.galaxy_word(index))])

    def creature(self, a: int, b: int) -> str:
        """A creature; a = VP[2], b = VP[3] of the Animal record (a pet's SpeciesSeed,
        GenusSeed)."""
        rng = Rng(hash128to64(a & M64, b & M64))
        buf = self.pick(rng, "NAMEGEN_CRE", "creature")
        mx = ((rng.next() * 3) >> 32) + 4
        buf = fill(buf + self.word(rng, 6, 3, mx), [])
        if len(buf) >= 2:
            c = buf[-1]
            if c in "ao":
                suffix = "e"
            elif c in "ei":
                suffix = "a" if rng.next() & 1 else "um"
            else:
                r = rng.next()
                if c == "u":
                    suffix = "m" if r & 1 else "s"
                else:
                    suffix = LATIN[(r * len(LATIN)) >> 32]
            buf = self._filter(rng, fill(buf + suffix, []))
        buf = self._filter(rng, buf)
        run = 0
        for i, ch in enumerate(buf):    # the consonant-run fix inline: no position draw
            if run == 3:
                if ch not in VOWELS_Y:
                    if i != 2:
                        buf = _insert(buf, i - 2, AEIOU[rng.below(5)])
                    break
                run = 0
            run = 0 if ch in VOWELS else run + 1
        return fill(f"{letter(rng)}. {buf}", [])

    # people and pets

    def pilot(self, seed: int, race: int) -> str:
        """A squadron pilot; seed = SquadronPilots[i].ShipResource.Seed, race = its
        model's (:func:`npc_race`). The word on the mixed seed, the title on the raw one; a
        Builders title keeps its %SYM%, as the game does."""
        if not 0 <= race < len(RACE_SEL):
            raise ValueError(f"race {race} is not 0..{len(RACE_SEL) - 1}")
        seed &= M64
        word = cap(self.word(Rng(mix64(seed)), RACE_SEL[race], 3, 9))
        family = f"{RACE_TITLE_PREFIX[race]}_TITLE"
        if "pilot" in self.drawn.get(family, {}):
            title = self.draw_id(Rng(seed), family, "pilot")
        else:
            title = f"{family}_{Rng(seed).below(RACE_TITLE_COUNT[race]) + 1}"
        return fill(self.t(PILOT_LAYOUT), [("%TITLE%", self.t(title)), ("%NAME%", word)])

    def pilot_label(self, seed: int, race: int) -> str:
        """The pilot as the game shows it: "Pilot: <name>". KeyError when the set has not
        the pilot's texts (a set made before generator 1.7.0)."""
        if PILOT_LABEL not in self.text or PILOT_LAYOUT not in self.text:
            raise KeyError("this game data has no squadron pilot names")
        return self.t(PILOT_LABEL).replace("%NAME%", self.pilot(seed, race), 1)

    def _pet_ending(self, rng: Rng, s: str, hard: bool) -> str:
        """The ending, or the hard endings: a suffix by the last letter, then the filter."""
        if len(s) < 2:
            return s
        c = s[-1]
        if hard:
            if c == "a":
                add = "st" if rng.next() & 1 else "sh"
            elif c == "e":
                add = "sh"
            elif c in "iou":
                add = "ss"
            elif c in "xk":
                add = ""
            else:
                add = PET_HARD[rng.below(len(PET_HARD))]
        else:
            r = rng.next()
            if c in "aeiou":
                add = {"a": ("zi", ""), "e": ("enia", "e"), "i": ("sta", ""), "o": ("tto", ""),
                       "u": ("i", "y")}[c][r & 1]
            else:
                add = PET_SOFT[(r * len(PET_SOFT)) >> 32]
        return self._filter(rng, fill(s + add, []))

    def _pet_part(self, rng: Rng, s: str, hard: bool) -> str:
        """The ending, a vowel right after a consonant run's first letter, filter."""
        s = self._pet_ending(rng, s, hard)
        run = _run4(s)
        if run != -1:
            s = fill(_insert(s, run + 1, AEIOU[rng.below(5)]), [])
        return self._filter(rng, s)

    def _pet_word_part(self, rng: Rng, s: str, hard: bool) -> str:
        """Inline in the companion generator: the ending, the species-style run fix (no position
        draw), filter."""
        s = self._pet_ending(rng, s, hard)
        run = 0
        for i, ch in enumerate(s):
            if run == 3:
                if ch not in VOWELS_Y:
                    if i != 2:
                        s = fill(_insert(s, i - 2, AEIOU[rng.below(5)]), [])
                    break
                run = 0
            run = 0 if ch in VOWELS else run + 1
        return self._filter(rng, s)

    def pet_from_seed(self, seed: int, cid: str) -> str:
        """The companion generator (seed, CreatureID): its own output."""
        cid = pet_creature_id(cid)
        hard = cid in PET_HARD_IDS
        rng = Rng(mix64(seed))
        c1 = fill(self.pick(rng, "NAMEGEN_CRE", "pet"), [])
        mx = rng.below(3) + 3
        w1 = cap(self.word(rng, 5, 2, mx))
        c2, w2 = c1, w1
        c1 = self._pet_part(rng, c1, hard)
        c2 = self._pet_part(rng, c2, hard)
        w1 = self._pet_word_part(rng, w1, hard)
        w2 = self._pet_word_part(rng, w2, hard)
        r = rng.unit()                  # drawn in every case
        c35, c70, c90 = (bits_f32(b) for b in PET_FORM_BITS)
        if cid in PET_ROBOTIC:
            out = f"{c1}-{serial(rng)}"
        elif cid not in PET_NO_DOUBLE and len(c1) <= 5:
            out = f"{c1}-{c2 if rng.next() & 1 else c1}"
        elif cid not in PET_NO_DOUBLE and len(w1) <= 5:
            out = f"{w1}-{w2 if rng.next() & 1 else w1}"
        elif (len(c1) >= 8 and len(w1) >= 6) or c35 > r:
            out = c1
        elif c70 > r:
            out = w1
        elif c90 > r:
            out = f"{c1}-{w1}"
        else:
            w3 = cap(self.word(rng, 5, 2, rng.below(3) + 3))
            out = f"{w1}-{self._pet_part(rng, w3, hard)}"
        return fill(out, [])

    def pet(self, cid: str, t: int) -> str:
        """A companion's (t = BirthTime) or an egg's (t = LastEggTime) made-up name as the game
        keeps it, cut to its field's PET_NAME_MAX bytes; cid = the save's CreatureID."""
        name = self.pet_from_seed(pet_seed(cid, t), cid)
        return name.encode("utf-8")[:PET_NAME_MAX].decode("utf-8", "ignore")

    def _by_creature(self, family: str, cid: str) -> str:
        table = self.words[family]["by_creature"]
        return table.get(pet_creature_id(cid), table["*"])

    def egg_title(self, cid: str) -> str:
        """An egg's title, by its CreatureID ("COMPANION EGG" for most)."""
        return self.t(self._by_creature(EGG_TITLE, cid))

    def egg_subtitle(self, cid: str, t: int, own: str = "") -> str:
        """An egg's subtitle: "<name>'s Genetic Material", the name its own (``own``,
        CustomName) else made up from its LastEggTime ``t``; some kinds have one with no name."""
        fmt = self.t(self._by_creature(EGG_SUB, cid))
        if "%NAME%" not in fmt:
            return fmt
        return fmt.replace("%NAME%", own or self.pet(cid, t), 1)


# --- from the game data -----------------------------------------------------------------------

def from_tables(table, text: dict[str, str]) -> NameGen:
    """The generators over a set's tables: ``table(name) -> records``. Raises
    :class:`TablesError` (or ``KeyError``) when they are missing or of another shape."""
    records = table("namegen.markov")
    markov = []
    for i, name in enumerate(SELECTORS):
        rec = records.get(str(i))
        if rec is None or rec.get("name") != name:
            raise TablesError(f"letter model {i} missing or not {name}")
        markov.append(rec)
    filters = [{"pattern": k, "offset": v["offset"], "options": v["options"]}
               for k, v in table("namegen.filter").items()]
    words = table("namegen.words")
    drawn = {family: rec["drawn"] for family, rec in words.items() if "drawn" in rec}
    gal = table("namegen.galaxies")
    galaxies = [gal.get(str(i), {}).get("word") for i in range(GALAXY_COUNT)]
    if not markov or not filters or not drawn:
        raise TablesError("the name tables are empty")
    return NameGen(markov, filters, text, drawn, words=words, galaxies=galaxies)


def of(data) -> NameGen | None:
    """The generators over the game data ``data`` (a :class:`gamedata.GameData`), made once
    per data; None when its set has no name tables (a set made before generator 1.6.0)."""
    if data is None:
        return None
    held = getattr(data, "_namegen", False)
    if held is False:
        try:
            held = from_tables(data.table, data.table(f"text.{data.language}"))
        except (TablesError, KeyError, TypeError, ValueError):
            held = None
        try:
            data._namegen = held
        except AttributeError:          # a data object that keeps nothing: made again
            pass
    return held
