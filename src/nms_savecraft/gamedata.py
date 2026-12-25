"""The game's own data for one build, through the game-data interface (nmsdata
format 1): item names and icons. Savecraft never reads game files (DESIGN S5).

A data root holds one set per Steam build (``sets/<build>/set.json``); a set lists the shards
of each table, whose records are merged. Tables are read when first needed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import modnames

FORMAT = 2
#: The formats read: 2 is 1 without the research notes (nmsdata 2.0.0, response 110: only
#: fields removed, rules.save_versions.confidence added; nothing here reads what went).
FORMATS = (1, 2)

#: Where an id from a save is looked up, by the slot's InventoryType (the game-data interface).
TABLES_FOR = {
    "Product": ("items.product", "items.basepart", "items.customisation", "items.procproduct",
                "items.techbox"),
    "Substance": ("items.substance",),
    "Technology": ("items.technology", "items.proctech"),
}
ALL_ITEM_TABLES = tuple(dict.fromkeys(t for tables in TABLES_FOR.values() for t in tables))
_MARKUP = re.compile(r"<[^<>]*>")
#: Savecraft shows the game's English text only (no language to choose).
LANGUAGE = "english"


class GameDataError(ValueError):
    """A data set that cannot be used: missing, damaged, or of a format this app does not know."""


@dataclass(frozen=True)
class SetInfo:
    build: str                          # the Steam build id
    release: str                        # the game release, "7.13"
    base_versions: tuple[int, ...]      # the save BaseVersions this build writes; () unknown


#: An upgrade module's level is its Quality + 1 (from the game data, confirmed).
QUALITY_LEVEL = {"Normal": 1, "Rare": 2, "Epic": 3, "Legendary": 4, "Illegal": 5, "Sentinel": 6,
                 "Robot": 7, "SeaTrash": 8}
#: The class badge a level draws (from the game data): C B A S, X (illegal), the Sentinel "?"; 7
#: or more the trash "!".
_BADGE = {1: "C", 2: "B", 3: "A", 4: "S", 5: "X", 6: "?"}


def badge(level: int) -> str | None:
    return None if level <= 0 else _BADGE.get(level, "!")


def _whole(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


@dataclass(frozen=True)
class Item:
    id: str                             # the game's id
    seed: int | None                    # a procedural item's seed
    table: str                          # items.product, ...
    name: str                           # the name as the game shows it, markup removed
    icon: Path | None                   # the 128 px icon, when the data has one
    retired: bool
    chargeable: bool = False            # a technology the game recharges (shows its charge)
    cls: str | None = None              # its class badge: C, B, A, S, X, "?" or "!"
    subtitle: str = ""                  # under its name: "Archived Technology Package", ...


def sets(root: str | Path) -> list[SetInfo]:
    """Every data set under ``root``, oldest build first."""
    out = []
    for path in sorted(Path(root).glob("sets/*/set.json")):
        info = _set_json(path)
        try:
            game = info["game"]
            bases = game.get("base_versions") or ()
            out.append(SetInfo(str(info["set"]), str(game.get("release", "")),
                               tuple(int(b) for b in bases)))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise GameDataError(f"the game data set {path.parent.name} is of another shape") from exc
    return sorted(out, key=lambda s: int(s.build) if s.build.isascii() and s.build.isdigit() else 0)


def set_for(root: str | Path, base_version: int) -> SetInfo | None:
    """The set of the build that writes ``base_version``; else the newest older one (the save
    is from a build without a set); None when every set is newer than the save."""
    known = sets(root)
    exact = [s for s in known if base_version in s.base_versions]
    if exact:
        return exact[-1]
    older = [s for s in known if s.base_versions and max(s.base_versions) < base_version]
    return older[-1] if older else None


def plain(text: str) -> str:
    """Game text without its markup (``<STELLAR>``...``<>``)."""
    return _MARKUP.sub("", text)


#: A word the game fills into a text when it shows it (``%FREIGHTER%``, ``%COGADJ%``).
_TOKEN = re.compile(r"%[A-Za-z0-9_]+%")


def without_tokens(text: str) -> str:
    """``text`` without the words the game fills in, and the commas and spaces left around
    them: "Crew Manifest, %FREIGHTER%" is "Crew Manifest"; "%COGADJ% %COGNOUN%" is ""."""
    left = " ".join(_TOKEN.sub(" ", text).split())
    return left.strip(" ,:;-").replace(" ,", ",")


class GameData:
    """One build's data: ``GameData(root, build)``."""

    def __init__(self, root: str | Path, build: str, language: str = LANGUAGE) -> None:
        self.root = Path(root)
        self.info = _set_json(self.root / "sets" / build / "set.json")
        self.build = build
        self.language = language
        self._tables: dict[str, dict] = {}
        self._alike: dict[int, frozenset[str]] = {}

    @property
    def mission_version(self) -> int:
        """The MissionVersion the build's saves number missions by, the one its ``missions``
        table is built for (nmsdata 1.24.0: set.json ``game.mission_version``; a set from
        before it, 7.14 to 7.15.1, is of 41)."""
        return _mission_version(self.info)

    def missions_alike(self, version: object) -> frozenset[str]:
        """The ids of the missions a save of MissionVersion ``version`` numbers as this set
        does (patch day: only the missions that changed are refused): all of them for this
        set's own version; else those whose stages the newest older set of ``version`` gives
        alike (:mod:`missionnumbers`; a kit holds them in its set's ``missions_alike.json``);
        none for a version no older set has (a newer game's save)."""
        if version == self.mission_version:
            return frozenset(self.table("missions"))
        if not isinstance(version, int) or isinstance(version, bool):
            return frozenset()
        if version not in self._alike:
            self._alike[version] = self._numbered_alike(version)
        return self._alike[version]

    def _numbered_alike(self, version: int) -> frozenset[str]:
        from . import missionnumbers
        held = self.root / "sets" / self.build / missionnumbers.FILE
        if held.is_file():
            try:
                ids = json.loads(held.read_text(encoding="utf-8")).get(str(version))
            except (OSError, ValueError, AttributeError):
                return frozenset()
            return frozenset(i for i in ids if isinstance(i, str)) if isinstance(ids, list) \
                else frozenset()
        older = self.older_set(version)
        if older is None:
            return frozenset()
        try:
            return missionnumbers.alike(self.table("missions"), older.table("missions"))
        except GameDataError:
            return frozenset()

    def older_set(self, version: int) -> "GameData | None":
        """The newest set before this one whose saves number missions by ``version``, with a
        ``missions`` table; None when there is none."""
        mine = _build_number(self.build)
        found = None
        for path in self.root.glob("sets/*/set.json"):
            build = path.parent.name
            if _build_number(build) >= mine:
                continue
            try:
                info = _set_json(path)
            except GameDataError:
                continue
            if _mission_version(info) != version or not (info.get("tables") or {}).get("missions"):
                continue
            if found is None or _build_number(build) > _build_number(found):
                found = build
        return GameData(self.root, found, self.language) if found is not None else None

    def table(self, name: str) -> dict:
        """The merged records of one table; empty when the set does not have it."""
        if name not in self._tables:
            records: dict = {}
            for shard in (self.info["tables"].get(name) or {}).get("shards", []):
                try:
                    held = json.loads((self.root / shard).read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise GameDataError(f"the game data's {name} cannot be read") from exc
                if not isinstance(held, dict) or held.get("format") not in FORMATS:
                    raise GameDataError(f"the game data's {name} is not a format Savecraft "
                                        f"reads")
                records.update(held.get("records") or {})
            self._tables[name] = records
        return self._tables[name]

    def text(self, text_id: object) -> str:
        """A localisation id's string; the bare id when the language has none (as the game
        shows it)."""
        if not isinstance(text_id, str):
            return ""
        return self.table(f"text.{self.language}").get(text_id, text_id)

    def egg_icon(self, creature: object) -> Path | None:
        """The icon the game draws for an egg of ``creature`` (its record's CreatureID): by the
        creature's EggType, the first type for one no type names (the game data's
        ``assets.egg_types``, nmsdata 1.16.0); None without that table or a creature."""
        if not isinstance(creature, str) or not creature.strip("^"):
            return None
        types = sorted(self.table("assets.egg_types").values(),
                       key=lambda t: t.get("index", 0) if isinstance(t, dict) else 0)
        types = [t for t in types if isinstance(t, dict)]
        if not types:
            return None
        bare = creature.lstrip("^")
        found = next((t for t in types if bare in (t.get("creatures") or [])),
                     next((t for t in types if t.get("fallback")), types[0]))
        icon = found.get("icon")
        path = self.root / "icons" / "128" / f"{icon}.png" if icon else None
        return path if path is not None and path.is_file() else None

    def egg_item(self, raw: str, creature: object) -> Item | None:
        """An egg's item (``EGG<n>``) as the game draws it: the product, with the icon of its
        egg's creature (the Quad's is a robot egg); the product's own for
        an item whose egg record is empty (``creature`` None)."""
        found = self.item(raw, "Product")
        icon = self.egg_icon(creature)
        return replace(found, icon=icon) if found is not None and icon is not None else found

    def item(self, raw: str, kind: str | None = None) -> Item | None:
        """The item a slot's id names (``Slot.item``: without its ``^``), by the slot's
        InventoryType ``kind`` (any table when None). None when no table has it."""
        base, seed = _split(raw)
        if base is None:
            return None
        if _hashed(base):
            matches = self.table("items.hashed").get(
                base.encode("utf-8", "surrogateescape").hex().upper(), {}).get("matches") or []
            for match in matches:
                found = self._record(match.get("table"), match.get("id"), seed)
                if found is not None:
                    return self._package(found) if kind == "Product" else found
            return None
        for table in TABLES_FOR.get(kind or "", ALL_ITEM_TABLES):
            found = self._record(table, base, seed)
            if found is not None:
                return found
        retired = self.table("items.retired").get(base)
        if retired is not None:
            current = retired.get("current_table") or retired.get("last_table")
            found = self._record(current, base, seed) if current else None
            return found or Item(base, seed, "items.retired", base, None, True)
        return None

    def _level(self, table: str, game: dict) -> int:
        return _level_of(self, table, game)

    def _known_text(self, text_id: str) -> str | None:
        found = self.table(f"text.{self.language}").get(text_id)
        return found if isinstance(found, str) else None

    def _package(self, found: Item) -> Item:
        """A technology held in a product slot, as the game shows it: an archived technology
        package, "<its name> Package" (a living ship's "<its name> Node", likely), with the icon
        its technology's stat names (from the game data), and no class badge but an upgrade
        module's (the UP_SMG4 package shows its S). Anything else a
        hashed id names stays as it is."""
        if found.table not in ("items.technology", "items.proctech"):
            return found
        game = (self.table(found.table).get(found.id) or {}).get("game") or {}
        tech = game
        if found.table == "items.proctech":     # its template technology's stat and kind
            tech = (self.table("items.technology").get(str(game.get("Template") or ""))
                    or {}).get("game") or {}
        living = tech.get("Category") == "AlienShip"
        named = self._known_text("UP_TECH_PACK_ALIEN_NAME_L" if living else "UP_TECH_PACK_NAME_L") \
            or ("%NAME% Node" if living else "%NAME% Package")
        subtitle = self._known_text("UP_TECH_PACK_ALIEN_SUB" if living else "UP_TECH_PACK_SUB") \
            or ("Genetic Repository" if living else "Archived Technology Package")
        icon = found.icon
        boxed = (self.table("rules.tech_package_icons").get(str(tech.get("BaseStat") or ""))
                 or {}).get("icon")
        if isinstance(boxed, str) and boxed:
            path = self.root / "icons" / "128" / f"{boxed}.png"
            icon = path if path.is_file() else icon
        return replace(found, name=plain(named.replace("%NAME%", found.name)), icon=icon,
                       cls=found.cls if found.table == "items.proctech" else None,
                       subtitle=plain(subtitle))

    def _module_name(self, item_id: str, game: dict, seed: int) -> str | None:
        """An upgrade module's name, by the rule the game data gives it
        (``rules.proctech_names``: generated, part or freighter; older data says none:
        the generated name); None when there is none to make."""
        stem = game.get("Name")
        try:
            record = self.table("rules.proctech_names").get(stem) if isinstance(stem, str) \
                else None
        except GameDataError:
            record = None
        record = record if isinstance(record, dict) else {}
        rule = (record.get("rules") or {}).get(item_id, "generated")
        if rule == "part":
            return self._part_name((record.get("parts") or {}).get(item_id) or [], game)
        if rule == "freighter":
            from . import namegen               # (namegen reads the game data: imported here)
            return modnames.freighter_name(record.get("freighter_formats") or [], seed,
                                           self._known_text, namegen.of(self))
        return modnames.name(stem, game.get("Quality"), seed, self._known_text)

    def _part_name(self, parts: list, game: dict) -> str:
        """A corvette part's upgrade: named as the part that installs it (from the game data).
        A slot does not say which part: with several, the words their names share ("Cockpit");
        else the words of the module's group ("Main engines"), else the template technology's
        name ("Upgrade Module")."""
        names = []
        for part in parts:
            found = self.item(str(part), "Product")
            text = (self.table(found.table).get(found.id) or {}).get("game", {}).get(
                "NameLower") if found is not None else None
            if found is not None and isinstance(text, str) and self._known_text(text):
                names.append(found.name)
        names = list(dict.fromkeys(names))
        if len(names) == 1:
            return names[0]
        shared = modnames.shared_end(names) if names else ""
        if shared:
            return shared
        group = self._known_text(str(game.get("Group") or ""))     # "main engines"
        if group and plain(group).strip():
            words = plain(group).strip()
            return words[:1].upper() + words[1:]
        template =(self.table("items.technology").get(str(game.get("Template") or "")) or {}
                    ).get("game") or {}
        return plain(self.text(template.get("NameLower") or template.get("Name") or "")) or ""

    def _procedural_name(self, record: dict, game: dict) -> str:
        """A procedural product's name (``PROC_CREW#40431``: a derelict
        freighter's Crew Manifest once showed the text id ``ITEMGEN_FORMAT_FREI_CRE``),
        as far as the game data tells it. The game makes the whole name from the item's seed
        (its ``%FREIGHTER%``, its adjective and noun), which Savecraft cannot make yet: the
        first of its name texts the language has, without those words ("Crew Manifest,
        %FREIGHTER%" is "Crew Manifest"); with none left (a name of such words only, or one
        whose text the data lacks), its subtitle ("Biological Sample"); "" when neither."""
        made = ((record.get("procedural") or {}).get("NameGeneratorBase") or {}).get("Word")
        for text_id in (game.get("NameLower"), game.get("Name"), made):
            found = self._known_text(text_id) if isinstance(text_id, str) and text_id else None
            left = without_tokens(plain(found)) if found else ""
            if left:
                return left
        subtitle = game.get("Subtitle")
        found = self._known_text(subtitle) if isinstance(subtitle, str) and subtitle else None
        return without_tokens(plain(found)) if found else ""

    def _record(self, table: object, item_id: object, seed: int | None) -> Item | None:
        if not isinstance(table, str) or not isinstance(item_id, str):
            return None
        record = self.table(table).get(item_id)
        if record is None:
            return None
        game = record.get("game") or {}
        if table == "items.techbox":        # shown as the technology it installs
            installed = self.table("items.technology").get(record.get("installs") or "", {})
            game = installed.get("game") or game
        name = plain(self.text(game.get("NameLower") or game.get("Name") or item_id))
        if table == "items.proctech" and seed is not None:     # the game's name for it
            made = self._module_name(item_id, game, seed)
            name = plain(made) if made else name
        if table == "items.procproduct":    # never a text id, never a %WORD%
            name = self._procedural_name(record, game) or item_id
        icon = record.get("icon")
        if not icon and table == "items.proctech":   # an upgrade shows its template's icon
            template = self.table("items.technology").get(str(game.get("Template") or ""), {})
            icon = template.get("icon")
        path = self.root / "icons" / "128" / f"{icon}.png" if icon else None
        charges = table == "items.technology" and game.get("Chargeable") is True
        cls = badge(self._level(table, record.get("game") or {}))
        return Item(item_id, seed, table, name, path if path and path.is_file() else None,
                    bool(record.get("retired")), charges, cls)


def _mission_version(info: dict) -> int:
    """A set's MissionVersion (set.json ``game.mission_version``, nmsdata 1.24.0; a set from
    before it, 7.14 to 7.15.1, is of 41)."""
    value = (info.get("game") or {}).get("mission_version") if isinstance(info, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else 41


def _build_number(build: str) -> int:
    return int(build) if build.isascii() and build.isdigit() else 0


def leftovers(data) -> frozenset[str]:
    """The developer leftovers of ``data``: the corvette parts (base parts with a
    CorvettePartCategory) whose name the game has no text for, so they show a raw text id
    (BLD_BIG_STR_AA_COR_NAME_L); the game's build menu leaves them out even when known.
    Savecraft never offers or lists one from the game data; one a save already holds stays in
    the save as it is, and is shown as it is. Empty without the game's text."""
    texts = data.table(f"text.{getattr(data, 'language', LANGUAGE)}")
    if not texts:
        return frozenset()
    out = set()
    for part_id, record in data.table("items.basepart").items():
        game = record.get("game") if isinstance(record, dict) else None
        if not isinstance(game, dict) or str(game.get("CorvettePartCategory") or "None") == "None":
            continue
        name = game.get("NameLower") or game.get("Name")
        if isinstance(name, str) and name not in texts:
            out.add(part_id)
    return frozenset(out)


def _level_of(data: "GameData", table: str, game: dict) -> int:
    """The level the game draws a slot's class badge from (from the game data, confirmed): a fixed
    technology's first stat Level when it is an upgrade; an upgrade module's Quality + 1 (none
    when its template is no upgrade); a product's module when it deploys into one, else its
    own Level, at most 5."""
    if table == "items.proctech":
        template = (data.table("items.technology").get(str(game.get("Template") or ""))
                    or {}).get("game") or {}
        if template.get("Upgrade") is False:        # the hazard modules: no badge
            return 0
        return QUALITY_LEVEL.get(game.get("Quality"), 0)
    if table == "items.technology":
        stats = game.get("StatBonuses") or []
        if game.get("Upgrade") is True and stats and isinstance(stats[0], dict):
            return _whole(stats[0].get("Level"))
        return 0
    if table in TABLES_FOR["Product"]:
        target = game.get("DeploysInto")
        if isinstance(target, str) and target:
            module = data.table("items.proctech").get(target)
            if module is not None:
                return _level_of(data, "items.proctech", module.get("game") or {})
            if target not in data.table("items.technology"):
                return 0                            # made at run time: not known here
        return min(_whole(game.get("Level")), 5)
    return 0


def _set_json(path: Path) -> dict:
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GameDataError(f"the game data set {path.parent.name} cannot be read") from exc
    if not isinstance(info, dict) or info.get("format") not in FORMATS:
        raise GameDataError(f"the game data set {path.parent.name} is not a format Savecraft "
                            f"reads")
    return info


def _split(raw: str) -> tuple[str | None, int | None]:
    """(id, seed) of a slot's id. A hashed id is six bytes, the first with bit 7 set, then
    perhaps ``#<seed>``; any other id is split at its first ``#``."""
    if not isinstance(raw, str) or not raw:
        return None, None
    data = raw.encode("utf-8", "surrogateescape")
    if len(data) >= 6 and data[0] & 0x80 and (len(data) == 6 or data[6:7] == b"#"):
        seed = data[7:]
        return (data[:6].decode("utf-8", "surrogateescape"),
                int(seed) if seed.isdigit() else None)
    base, _, seed_text = raw.partition("#")
    return base, int(seed_text) if seed_text.isascii() and seed_text.isdigit() else None


def _hashed(base: str) -> bool:
    data = base.encode("utf-8", "surrogateescape")
    return len(data) == 6 and bool(data[0] & 0x80)
