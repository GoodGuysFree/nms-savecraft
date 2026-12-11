"""Made-up demo data for the prototype. Nothing here comes from a real save; save and asset
names are invented. Item, type and galaxy names are the game's, for realism only."""
from __future__ import annotations

import json
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

R = random.Random(7)


@dataclass
class Save:
    id: str
    name: str
    platform: str          # steam / xbox / gog
    slot: int
    mode: str
    hours: int
    last_saved: str
    game_version: str
    units: int
    nanites: int
    quicksilver: int
    galaxy: str
    issues: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.name} ({self.platform.title()} {self.slot})"


SAVES = [
    Save("s1", "Main Journey", "steam", 1, "Normal", 612, "2026-11-07 21:14", "7.13", 412_880_150, 88_412, 3_120, "Euclid"),
    Save("s2", "Permadeath Run", "steam", 2, "Permadeath", 74, "2026-11-01 18:02", "7.11", 2_415_900, 4_210, 0, "Euclid"),
    Save("s3", "Creative Builds", "steam", 4, "Creative", 230, "2026-10-28 10:41", "7.10", 999_999_999, 999_999, 9_999, "Calypso",
         ["2 corvette layouts no corvette uses"]),
    Save("s4", "Storage", "steam", 7, "Normal", 12, "2026-10-12 09:30", "7.06", 18_400_000, 1_200, 40, "Euclid"),
    Save("x1", "Couch Save", "xbox", 1, "Normal", 293, "2026-10-30 22:55", "7.10", 98_100_420, 22_080, 1_455, "Hilbert Dimension"),
    Save("x2", "Expedition 22", "xbox", 3, "Expedition", 31, "2026-10-04 16:20", "7.04", 4_800_000, 2_900, 860, "Euclid",
         ["Mission \"Lost in Transit\" has not moved for 6 versions"]),
]
SAVE_BY_ID = {s.id: s for s in SAVES}

GALAXIES = ["Euclid", "Hilbert Dimension", "Calypso", "Hesperius Dimension", "Hyades", "Eissentam"]

KINDS = [
    ("ship", "Ships"), ("corvette", "Corvettes"), ("multitool", "Multitools"),
    ("freighter", "Freighters"), ("frigate", "Frigates"), ("pilot", "Squadron pilots"),
    ("exocraft", "Exocraft"), ("companion", "Companions"), ("egg", "Eggs"), ("base", "Bases"),
    ("settlement", "Settlements"), ("bytebeat", "ByteBeat songs"), ("outfit", "Outfits"),
    ("location", "Saved locations"), ("discovery", "Discoveries"),
]
KIND_LABEL = dict(KINDS)

TYPES = {
    "ship": ["Fighter", "Hauler", "Explorer", "Shuttle", "Exotic", "Living Ship", "Solar",
             "Sentinel Interceptor", "Golden Vector", "Starborn Runner"],
    "corvette": ["Corvette"],
    "multitool": ["Pistol", "Rifle", "Experimental", "Alien", "Royal", "Staff", "Sentinel", "Atlantid"],
    "freighter": ["Capital Freighter", "Freighter", "Dreadnought", "Living Freighter"],
    "frigate": ["Combat", "Exploration", "Industrial", "Trade", "Support", "Living"],
    "pilot": ["Gek", "Korvax", "Vy'keen", "Autophage"],
    "exocraft": ["Roamer", "Nomad", "Colossus", "Pilgrim", "Nautilon", "Minotaur", "Skiff"],
    "companion": ["Cat", "Bone Cat", "Cow", "Flying Lizard", "Fiend", "Flying Beetle", "Quad"],
    "egg": ["Companion egg", "Void Egg"],
    "base": ["Planet base", "Freighter base", "Settlement"],
    "settlement": ["Settlement"],
    "bytebeat": ["ByteBeat song"],
    "outfit": ["Outfit"],
    "location": ["Base teleporter", "Save beacon", "Portal address", "Signal booster"],
    "discovery": ["Planet", "Creature", "Flora", "Mineral", "Solar system"],
}

_NAMES = {
    "ship": ["Starlight Runner", "Rust Bucket", "Night Heron", "Old Faithful", "Sunwake", "Pearl",
             "Glass Wasp", "Ironbark", "Cinder", "Morning Star", "Blue Thistle", "Comet Tail"],
    "corvette": ["Long Haul", "Tin Castle", "The Ark", "Drift Hall"],
    "multitool": ["Splinter", "Lantern", "Hush", "Brass Key", "Thornstaff", "Echo"],
    "freighter": ["Heavy Lark", "Mother Hen", "Grey Whale"],
    "frigate": ["Pathfinder", "Bulwark", "Merchant Prince", "Far Reach", "Quiet Hand", "Ember"],
    "pilot": ["Wingmate Teso", "Wingmate Ullra", "Wingmate Kiv"],
    "exocraft": ["Roamer", "Nomad", "Colossus", "Nautilon", "Minotaur"],
    "companion": ["Biscuit", "Spark", "Moss", "Pickle", "Captain"],
    "egg": ["Egg (Bone Cat)", "Void Egg"],
    "base": ["Lakeside Farm", "Cliff Lab", "Glass Garden", "Portal Hub", "Dust Mine", "Sky Dock"],
    "settlement": ["Haven's Rest", "Copperfield"],
    "bytebeat": ["Night Drive", "Pulse 7", "Rain on Hulls"],
    "outfit": ["Explorer kit", "Formal", "Sentinel look"],
    "location": ["Home base", "Gas giant beacon", "Glitch hunt portal", "Ancient ruin"],
    "discovery": ["Pemberton Prime", "Velvet Moss", "Rocky Grazer", "Ochre Shard"],
}

CLASSES = ["C", "B", "A", "S"]


@dataclass
class Asset:
    id: str
    kind: str
    name: str
    type: str
    cls: str
    save_id: str
    galaxy: str
    vault_copies: int        # earlier states: older versions in which it was different
    other_platform: int      # elsewhere: other saves / platforms that have it now
    first_seen: str
    detail: dict = field(default_factory=dict)

    @property
    def save(self) -> Save:
        return SAVE_BY_ID[self.save_id]


def _assets() -> list[Asset]:
    out: list[Asset] = []
    n = 0
    for kind, names in _NAMES.items():
        for name in names:
            for _ in range(1 if kind not in ("ship", "multitool") else R.choice([1, 1, 2])):
                n += 1
                save = R.choice(SAVES)
                typ = R.choice(TYPES[kind])
                cls = R.choice(CLASSES) if kind in ("ship", "multitool", "freighter", "frigate", "corvette", "pilot") else ""
                detail: dict = {}
                if kind == "base":
                    detail = {"Parts": R.randint(40, 3200), "Address": "0x%012X" % R.getrandbits(48)}
                elif kind in ("ship", "corvette"):
                    detail = {"Slots": f"{R.randint(30, 120)} general / {R.randint(10, 60)} tech",
                              "Seed": "0x%016X" % R.getrandbits(64)}
                elif kind == "companion":
                    detail = {"Trust": f"{R.randint(10, 100)}%", "Mood": R.choice(["Happy", "Hungry", "Playful"])}
                elif kind == "frigate":
                    detail = {"Expeditions": R.randint(0, 80), "Traits": R.randint(2, 5)}
                out.append(Asset(f"a{n}", kind, name, typ, cls, save.id, R.choice(GALAXIES),
                                 vault_copies=R.choice([0, 0, 1, 2, 3, 5, 9]),
                                 other_platform=R.choice([0, 0, 0, 1, 2]),
                                 first_seen=f"2026-{R.randint(1, 10):02d}-{R.randint(1, 28):02d}",
                                 detail=detail))
    return out


ASSETS = _assets()

#: The current ship and exocraft of each save (kind -> save id -> asset id), as the save's
#: PrimaryShip / PrimaryVehicle would say.
CURRENT: dict[str, dict[str, str]] = {"ship": {}, "exocraft": {}}
for _a in ASSETS:
    if _a.kind in CURRENT:
        CURRENT[_a.kind].setdefault(_a.save_id, _a.id)

# --- items --------------------------------------------------------------------------------

CATEGORY_COLOURS = {"Substance": "#3d7fb8", "Product": "#b8863d", "Technology": "#5aa05a",
                    "Curiosity": "#9a5ab8", "Fish": "#3db8a8", "Customisation": "#b85a7a"}

ITEMS = {
    "OXYGEN": ("Oxygen", "Substance"), "CARBON": ("Carbon", "Substance"),
    "FERRITE": ("Ferrite Dust", "Substance"), "SODIUM": ("Sodium", "Substance"),
    "CHROMATIC": ("Chromatic Metal", "Substance"), "DIHYDROGEN": ("Di-hydrogen", "Substance"),
    "TRITIUM": ("Tritium", "Substance"), "COBALT": ("Cobalt", "Substance"),
    "ION_BATTERY": ("Ion Battery", "Product"), "WARP_CELL": ("Warp Cell", "Product"),
    "SALVAGED_DATA": ("Salvaged Data", "Curiosity"), "STASIS": ("Stasis Device", "Product"),
    "NANITES": ("Nanite Cluster", "Product"), "STORM_CRYSTAL": ("Storm Crystal", "Curiosity"),
    "VOID_EGG": ("Void Egg", "Curiosity"), "GLASS": ("Glass", "Product"),
    "LUBRICANT": ("Lubricant", "Product"), "SILVERFISH": ("Silverfin", "Fish"),
    "HYPERDRIVE": ("Hyperdrive", "Technology"), "PULSE_ENGINE": ("Pulse Engine", "Technology"),
    "SHIELD": ("Deflector Shield", "Technology"), "LIFE_SUPPORT": ("Life Support", "Technology"),
    "HAZARD": ("Hazard Protection", "Technology"), "JETPACK": ("Jetpack", "Technology"),
    "SCANNER": ("Scanner", "Technology"), "MINING_BEAM": ("Mining Beam", "Technology"),
    "PHOTON": ("Photon Cannon", "Technology"), "LAUNCH": ("Launch Thruster", "Technology"),
    "HELMET_HORNS": ("Horned helmet", "Customisation"),
}
STACK = {"Substance": 9999, "Product": 10, "Curiosity": 10, "Fish": 10, "Technology": 1, "Customisation": 1}

# Icons: the prototype borrows rendered catalog icons from the folder NMS_SAVECRAFT_PROTO_ICONS
# names, when it is set (the real app gets them through the game-data export). Matched by
# English name.
CATALOG = Path(os.environ["NMS_SAVECRAFT_PROTO_ICONS"]) if os.environ.get("NMS_SAVECRAFT_PROTO_ICONS") else None


def _icon_files() -> dict[str, Path]:
    if CATALOG is None:
        return {}
    try:
        data = json.loads((CATALOG / "items.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    by_name: dict[str, Path] = {}
    for it in data.get("items", []):
        name = str(it.get("name", "")).strip().lower()
        png = CATALOG / "icons" / it.get("kind", "") / f"{it.get('id', '')}.png"
        if name and name not in by_name and png.is_file():
            by_name[name] = png
    out = {}
    for key, (name, _cat) in ITEMS.items():
        hit = by_name.get(name.lower())
        if hit:
            out[key] = hit
    return out


ICON_FILES = _icon_files()


@dataclass
class Slot:
    x: int
    y: int
    item: str | None
    amount: int = 0
    supercharged: bool = False
    damaged: bool = False
    enabled: bool = True


@dataclass
class Container:
    name: str
    width: int
    height: int
    max_width: int
    max_height: int
    limit_source: str        # "game data" or "hand-made"
    slots: list[Slot]


def _container(name: str, w: int, h: int, mw: int, mh: int, src: str, tech: bool) -> Container:
    pool = [k for k, (_n, c) in ITEMS.items() if (c == "Technology") == tech]
    slots = []
    for y in range(h):
        for x in range(w):
            item = R.choice(pool) if R.random() < 0.72 else None
            cat = ITEMS[item][1] if item else ""
            amount = R.randint(1, STACK[cat]) if item else 0
            if item == "OXYGEN" and R.random() < 0.5:
                amount = R.choice([4200, 7350, 9999])
            slots.append(Slot(x, y, item, amount, supercharged=tech and R.random() < 0.08,
                              damaged=tech and R.random() < 0.05, enabled=R.random() > 0.04))
    return Container(name, w, h, mw, mh, src, slots)


def _inventories() -> dict[str, list[Container]]:
    out = {}
    for s in SAVES:
        out[s.id] = [
            _container("Exosuit - General", 10, 5, 10, 12, "hand-made", False),
            _container("Exosuit - Technology", 8, 4, 10, 6, "hand-made", True),
            _container("Exosuit - Cargo", 10, 4, 10, 12, "hand-made", False),
            _container("Ship: Starlight Runner - General", 8, 6, 10, 12, "game data", False),
            _container("Ship: Starlight Runner - Technology", 6, 4, 10, 6, "game data", True),
            _container("Multitool: Splinter", 6, 4, 10, 6, "game data", True),
            _container("Freighter - Cargo", 10, 6, 10, 12, "game data", False),
            _container("Exocraft: Nomad", 8, 3, 10, 6, "hand-made", False),
            _container("Storage container 0", 10, 5, 10, 5, "hand-made", False),
            _container("Storage container 1", 10, 5, 10, 5, "hand-made", False),
            _container("Corvette chest", 6, 3, 10, 5, "hand-made", False),
        ]
    return out


INVENTORIES = _inventories()

# --- history ------------------------------------------------------------------------------

CHANGES = ["Played in the game", "Played in the game", "Played in the game",
           "Savecraft: moved 'Night Heron' in from Couch Save",
           "Savecraft: added 2,000 Oxygen to Exosuit - Cargo", "Vault: restored from an older version",
           "Savecraft: sorted Storage container 1", "Played in the game"]


def history(save_id: str) -> list[tuple[int, str, str, str]]:
    r = random.Random(save_id)
    rows = []
    for i in range(18, 0, -1):
        change = r.choice(CHANGES)
        source = "Game" if change.startswith("Played") else change.split(":")[0]
        rows.append((i, f"2026-{r.randint(8, 11):02d}-{r.randint(1, 28):02d} {r.randint(8, 23):02d}:{r.randint(0, 59):02d}",
                     source, change))
    return rows


# --- account, game data -------------------------------------------------------------------

REWARDS = {
    "Quicksilver": ["Horned helmet", "Starborn cape", "Atlas emote", "Golden Vector decal", "Robot companion"],
    "Expedition": ["Exp 1: Pioneer cape", "Exp 5: Utopia Speeder", "Exp 12: Starborn Phoenix", "Exp 18: Golden staff", "Exp 22: Comet trail"],
    "Twitch": ["Twitch 1: Ship trails", "Twitch 4: Fishing rig", "Twitch 9: Robot ears"],
    "Platform": ["Steam: Golden hat", "Xbox: Starborn mask"],
    "Titles": ["Of the Abyss", "Wanderer", "Grand Merchant", "Atlas-Touched"],
}

GAME_DATA = [  # as the game-data export would list it
    ("7.13", "26386568", "7.13.0.0", "2026-11-02"),
    ("7.11", "26295378", "not recorded", "2026-10-30"),
    ("7.10", "26271400", "not recorded", "2026-10-28"),
    ("7.06", "25729564", "not recorded", "2026-10-09"),
    ("(not named yet)", "25625620", "not recorded", "2026-10-02"),
    ("7.04", "25441199", "not recorded", "2026-09-24"),
    ("(not named yet)", "25351301", "not recorded", "2026-09-18"),
]
