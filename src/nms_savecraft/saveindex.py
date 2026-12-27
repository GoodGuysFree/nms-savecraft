"""What one save version holds, decoded once: every stack in its inventories (:mod:`items`) and
every asset it owns, with its state (:mod:`assets`), read through the core library.

A version is named by the SHA-256 of its data file. What it holds is kept in ``cache_dir``,
one file per version, so a save the game has not saved again, and every version in the vault,
is decoded only once.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import logging
import os
import tempfile
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

from nms_save_vault.core import api

from . import construction, exocraft, freighter
from .travel import active_context

log = logging.getLogger(__name__)

#: Raised when what a cache file holds changes meaning; older files are then read again. A
#: file is also read again when the core's readers changed (``api.INDEX_VERSION``), never only
#: because the core is of another release (the cache survives core updates; after core 0.6.8
#: every vault version used to be read anew, 107 s).
#: 4: the cut Hovercraft left out; 5: a game's frigates and freighter inventories left out while
#: it owns no freighter
READER_VERSION = 5
#: What the cached ``names`` hold; older ones are read again (a live save): 3 adds a
#: companion's species (stored, or its seeds); 5 a companion's and an egg's time and a
#: pilot's ship seed (their made-up names).
NAMES_VERSION = 5
#: What the cached ``parts`` hold (the construction limit's totals); older
#: files lack them and are read again once (a live save); 2: 7.16 leaves the build grid out.
PARTS_VERSION = 2
#: The egg issues' shape in the cache (eggcheck.to_rows); another is read again: 2 adds each
#: record's creature.
EGGS_VERSION = 2
#: The claimed settlements' shape in the cache (settlement_rows); another is read again.
SETTLEMENTS_VERSION = 1
#: The split of each context's base parts by kind in the cache (construction.splits, need 50);
#: 2: 7.16 leaves the build grid out.
PARTS_BY_VERSION = 2
#: The save beacons' and save points' shape in the cache (beacon_rows, Go there); another is
#: read again.
BEACONS_VERSION = 2                     # 2: Geobays outside bases too
#: Where the player is (goto.where_now) in the cache; another is read again.
PLAYER_VERSION = 1
#: Each ship's and multi-tool's base stats (stats_of; need 35) in the cache; another shape
#: is read again.
STATS_VERSION = 3                       # 2: a multi-tool's seeds too; 3: lines
#: The systems a save says its player was in (systems_of) in the cache; another
#: shape is read again.
SYSTEMS_VERSION = 1
#: Whether each context has room for one more of a kind (room_of) in the
#: cache; another shape is read again.
ROOM_VERSION = 2                        # 2: "freighter" and "frigate" too
#: Each storage container's own name (chests_of; the names are shown
#: everywhere) in the cache; another shape is read again.
CHESTS_VERSION = 1
#: Whether each context has unlocked purple systems (purple_of) in the
#: cache; another shape is read again.
PURPLE_VERSION = 1
#: The names the player gave planets (planet_names_of; a name given in one save is shown for
#: that planet in every save) in the cache; another shape is read again.
PLANETS_VERSION = 1
#: The key of a multi-tool's seeds in the stats map: its ``name_key`` and this, the rows
#: ``[["own", seed], ["resource", seed]]`` (upgrades.tool_seeds), to tell its type.
SEEDS = "#seeds"
#: A companion's and an egg's line, by :func:`name_key` + this: its seeds (and a companion's
#: BirthTime), what tells an egg's ancestor (need 33).
LINEAGE = "#line"
#: The fields an egg shares with the companion whose creature it carries (need 33: 622 of
#: 684 eggs in the test saves match a companion on all of them; CreatureID is the asset's model).
LINE_FIELDS = ("CreatureSeed", "CreatureSecondarySeed", "SpeciesSeed", "GenusSeed",
               "ColourBaseSeed", "BoneScaleSeed", "UA")
_ASSET_FIELDS = tuple(f.name for f in dataclasses.fields(api.Asset))


#: The platforms whose saves Savecraft changes: Steam (GOG with it) and Xbox / Game Pass (core
#: 0.6.5.3).
CHANGED_PLATFORMS = frozenset({"steam", "xbox"})


def changed_platform(platform: object) -> bool:
    """Whether Savecraft changes saves of ``platform`` (a Place's)."""
    return platform in CHANGED_PLATFORMS


def xgs_only(place) -> bool:
    """An Xbox folder of the game's second copy only (``xgs``, no Game Pass save beside it):
    the core writes no such folder (XGS_READ_ONLY)."""
    return place.platform == "xbox" and Path(place.folder).parent.name.lower() == "xgs"


def changed_place(place) -> bool:
    """Whether Savecraft changes the save at ``place``: its platform's, and not only read."""
    return changed_platform(place.platform) and not xgs_only(place)


@dataclass(frozen=True)
class Place:
    """A live save: the save a slot loads. ``folder``'s name holds the platform account id:
    never show it."""

    folder: Path
    platform: str
    slot: int
    # "A" or "B": the one the game loads. Not part of which save it is: the game turns
    # between the two as it saves, and the place stays the same.
    member: str = field(compare=False)


@dataclass(frozen=True)
class Facts:
    stacks: tuple[tuple, ...]           # (context, owner, index, field, number, item, kind,
                                        #  amount, max_amount, x, y), as items.Stack has them
    assets: tuple[tuple[api.Asset, str], ...]   # each asset with its state (api.state_of)
    galaxy: dict[str, int | None]       # the galaxy each context is in now
    active: str | None = None           # the context the game loads; None: cached before it was kept
    # what the game makes each unnamed multi-tool's, freighter's and frigate's name from
    # (:func:`name_inputs`), by :func:`name_key`; None: cached before it was kept
    names: dict | None = None
    # each exocraft's state (exocraft.states: summon, gone, never, cut) by "context|index";
    # None: cached before it was kept (marked on the Assets page too)
    vehicles: dict | None = None
    # how each ship and multi-tool is coloured, for its picture, by :func:`name_key`:
    # [legacy colours, its fabricator customisation (CustomData as the save keeps it) or
    # None]; only those with either; None: cached before it was kept
    looks: dict | None = None
    # the parts each context's bases count against the game's construction limit
    # (construction.totals), by context; None: cached before it was kept
    parts: dict | None = None
    # its eggs whose record and item do not match (eggcheck.to_rows);
    # None: cached before it was kept
    eggs: tuple | None = None
    # the settlements it has claimed (settlement_rows; on the Assets page);
    # None: cached before it was kept
    settlements: tuple | None = None
    # each context's base parts by kind (construction.splits; need 50, a workshop draft stands
    # out); None: cached before it was kept
    parts_by: dict | None = None
    # its save beacons and save points (beacon_rows; Go there); None: cached
    # before it was kept
    beacons: tuple | None = None
    # where the player is and the places they are at (goto.where_now; the
    # Assets page's Where you are); {} when the save does not say; None: cached before it was kept
    player: dict | None = None
    # each ship's, corvette's and multi-tool's base stats (stats_of: [[stat id, value], ...]
    # as the save keeps them), by :func:`name_key`; None: cached before it was kept
    stats: dict | None = None
    # the systems it says its player was in (systems_of; every system visited);
    # None: cached before it was kept
    systems: dict | None = None
    # whether each context has room for one more multi-tool, ship, squadron pilot, companion
    # (room_of; copy only into a save with room); None: cached before it was kept
    room: dict | None = None
    # each storage container's own name, by "context|field" (chests_of; only those named);
    # None: cached before it was kept
    chests: dict | None = None
    # whether each context has unlocked purple systems (purple_of;
    # Unlock purple systems is greyed for one that has); None: cached before it was kept
    purple: dict | None = None
    # the names its player gave planets (planet_names_of: [[the planet's 64-bit address, its
    # name], ...]); None: cached before it was kept
    planets: list | None = None


def _views(folders: Iterable[Path] | None) -> Iterator[tuple[Path, str, object]]:
    """Each folder of ``folders`` (default: every live save folder on this machine) scanned
    once: (folder, platform, view). A folder that cannot be scanned is left out."""
    for folder in api.live_save_dirs() if folders is None else folders:
        try:
            view = api.scan_save_dir(folder)
            platform = api.platform_of(folder)
        except (OSError, ValueError) as exc:
            log.warning("a save folder could not be scanned: %s", type(exc).__name__)
            continue
        yield Path(folder), platform, view


def live_members(folders: Iterable[Path] | None = None, *,
                 views: list | None = None) -> Iterator[tuple[Place, api.MemberView]]:
    """The save each slot of ``folders`` loads (default: every live save folder on this
    machine). A folder that cannot be scanned is left out. ``views``: the folders scanned
    already (:func:`_views`)."""
    for folder, platform, view in (_views(folders) if views is None else views):
        for number, slot in sorted(view.slots.items()):
            member = slot.newest
            if member is not None:
                yield Place(folder, platform, number, member.ref.member_label), member


@dataclass(frozen=True)
class LiveSave:
    place: Place
    member: api.MemberView
    facts: Facts


@dataclass(frozen=True)
class Live:
    """Every live save that was read, and the ones that could not be."""

    saves: tuple[LiveSave, ...]
    unreadable: tuple[Place, ...]
    # each slot's other save (the one the game does not load next), where there is one
    # (S46 part 2); unreadable ones are left out
    others: tuple[LiveSave, ...] = ()


#: What a save of a shape Savecraft's own readers do not expect raises: that save is unreadable,
#: never every save (one base part's ObjectID a list once stopped the whole read)
#: A save too deep for the walks is said unreadable like any odd one.
ODD_DATA = (TypeError, KeyError, IndexError, AttributeError, RecursionError)


def read_live(folders: Iterable[Path] | None = None, *, cache_dir: Path | None = None,
              held: dict | None = None) -> Live:
    """What each save the slots of ``folders`` load holds (default: every live save folder on
    this machine). A save that cannot be read is in ``unreadable``; it never stops the others.
    ``held``: saves with changes held in memory, as (facts, name) by place; they are shown so."""
    saves: list[LiveSave] = []
    unreadable: list[Place] = []
    views = list(_views(folders))           # each folder scanned once (responsiveness, 2026-11-23)
    for place, member in live_members(views=views):
        if held and place in held:
            facts, name = held[place]
            if member.info is not None and name != member.info.save_name:
                member = dataclasses.replace(member, info=dataclasses.replace(
                    member.info, save_name=name))
            saves.append(LiveSave(place, member, facts))
            continue
        try:
            saves.append(LiveSave(place, member, member_facts(member, cache_dir)))
        except (OSError, ValueError, api.SaveDecodeError, *ODD_DATA) as exc:
            log.warning("slot %d could not be read: %s", place.slot, type(exc).__name__)
            unreadable.append(place)
    others: list[LiveSave] = []
    for place, member in other_members(views=views):
        try:
            others.append(LiveSave(place, member, member_facts(member, cache_dir)))
        except (OSError, ValueError, api.SaveDecodeError, *ODD_DATA) as exc:
            log.info("slot %d's other save could not be read: %s", place.slot,
                     type(exc).__name__)
    return Live(tuple(saves), tuple(unreadable), tuple(others))


def other_members(folders: Iterable[Path] | None = None, *,
                  views: list | None = None) -> Iterator[tuple[Place, api.MemberView]]:
    """Each slot's other save: the one the game does not load next, where the slot holds
    both and it can be read (S46 part 2). ``views``: the folders scanned already."""
    for folder, platform, view in (_views(folders) if views is None else views):
        for number, slot in sorted(view.slots.items()):
            newest = slot.newest
            other = next((m for m in (slot.a, slot.b) if m is not None and m.exists
                          and m.valid and newest is not None and m is not newest), None)
            if other is not None:
                yield Place(folder, platform, number, other.ref.member_label), other


#: How long the list of live save folders is kept for the poll (the
#: core's look for them could take seconds on a Mac, and the window polls every 4 s).
LIVE_DIRS_TTL = 60.0
_live_dirs: tuple[float, list] | None = None


def _now() -> float:
    return time.monotonic()


def polled_live_dirs() -> list:
    """The live save folders for the poll: :func:`api.live_save_dirs` at most once a minute,
    so a new folder (a new account, a game installed) still shows within a minute."""
    global _live_dirs
    now = _now()
    if _live_dirs is None or now - _live_dirs[0] >= LIVE_DIRS_TTL:
        _live_dirs = (now, list(api.live_save_dirs()))
    return _live_dirs[1]


def forget_live_dirs() -> None:
    """Look for the live save folders again at the next poll (tests)."""
    global _live_dirs
    _live_dirs = None


def live_stamp(folders: Iterable[Path] | None = None) -> tuple:
    """Size and time of every file in ``folders`` (default: every live save folder, the list
    kept a minute: :func:`polled_live_dirs`): it moves when the game saves, or anything else
    changes a save. Cheap enough to poll."""
    out = []
    for folder in polled_live_dirs() if folders is None else folders:
        for dirpath, _dirs, names in os.walk(folder):
            for name in names:
                try:
                    st = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
                out.append((os.path.join(dirpath, name), st.st_size, st.st_mtime_ns))
    return tuple(sorted(out))


#: What each live save read held, by its file as it stood (path, size, time, file id): a save
#: that did not change since is not read, hashed and looked up again (every read after
#: each held change used to read every save file whole). A file
#: changed less than :data:`SETTLE_NS` ago is read again every time, as git does: two writes
#: within one step of the clock could leave the same size and time.
_READ: dict[tuple, Facts] = {}
_READ_MAX = 256
SETTLE_NS = 2_000_000_000


def forget_read() -> None:
    """Forget what the saves read held (tests)."""
    _READ.clear()


def member_facts(member: api.MemberView, cache_dir: Path | None) -> Facts:
    """:func:`facts_of` a live save; one that did not change since it was read last is not
    read again. Raises ``OSError``, ``ValueError`` or ``api.SaveDecodeError`` when it cannot
    be read."""
    # an older Xbox container is one bare block: its size comes from the meta, as read_member does
    hint = member.info.size_decompressed if member.info is not None else None
    path = Path(member.data_path)
    st = path.stat()
    stood = (st.st_size, st.st_mtime_ns, st.st_ino)
    key = (os.path.normcase(str(path)), *stood, hint, str(cache_dir))
    settled = time.time_ns() - st.st_mtime_ns > SETTLE_NS
    if settled and key in _READ:
        return _READ[key]
    facts = facts_of(path.read_bytes(), hint=hint, cache_dir=cache_dir)
    try:
        now = path.stat()
    except OSError:
        return facts
    if settled and (now.st_size, now.st_mtime_ns, now.st_ino) == stood:   # not changed meanwhile
        if len(_READ) >= _READ_MAX:
            _READ.pop(next(iter(_READ)))
        _READ[key] = facts
    return facts


def keep_written(cache_dir: Path | None, data: bytes, facts: Facts) -> None:
    """Keep ``facts`` as what the save data ``data`` holds: a save Savecraft just wrote, whose
    held changes it knew already, so the read after the write does not decode it whole again
    (responsiveness). Never raises."""
    if cache_dir is None:
        return
    try:
        path = Path(cache_dir) / f"{hashlib.sha256(data).hexdigest()}.json"
        if not path.exists():
            _store(path, facts)
    except OSError as exc:
        log.info("what a save written holds was not kept: %s", type(exc).__name__)


def cached_facts(vid: str, cache_dir: Path | None) -> Facts | None:
    """What the version whose data hashes to ``vid`` holds, when it was read before."""
    if cache_dir is None or not re.fullmatch(r"[0-9a-f]{64}", vid or ""):
        return None
    return _load(Path(cache_dir) / f"{vid}.json")


def facts_of(data: bytes, *, hint: int | None = None, cache_dir: Path | None = None) -> Facts:
    """What the save data ``data`` holds, from the cache when this version was read before.
    ``hint`` is the decompressed size its meta gives (an old Xbox save needs it)."""
    vid = hashlib.sha256(data).hexdigest()
    path = None if cache_dir is None else Path(cache_dir) / f"{vid}.json"
    if path is not None:
        cached = _load(path)
        # a live save cached by an older Savecraft is read again once, for what it lacks
        if cached is not None and cached.active is not None and cached.names is not None \
                and cached.vehicles is not None and cached.looks is not None \
                and cached.parts is not None and cached.eggs is not None \
                and cached.settlements is not None and cached.parts_by is not None \
                and cached.beacons is not None and cached.player is not None \
                and cached.stats is not None and cached.systems is not None \
                and cached.room is not None and cached.chests is not None \
                and cached.purple is not None and cached.planets is not None:
            return cached
    facts = root_facts(api.decode_save(data, bare_size_hint=hint or None).root)
    if path is not None:
        _store(path, facts)
    return facts


def root_facts(root: dict, inventories: list | None = None) -> Facts:
    """What the decoded save ``root`` holds (a save with changes held in memory, too).
    ``inventories``: its inventories when they were found already."""
    inventories = api.inventories_of(root) if inventories is None else inventories
    every = inventories                 # the egg check reads them all, from one walk
    none = freighter.without(root)
    inventories = _listed(inventories, none)
    stacks = _stacks(inventories)
    assets = _assets(root, none)
    _save, contexts = api.contexts_of(root)
    galaxy = {}
    for name, ctx in contexts.items():
        g = api.get(ctx.psd, "UniverseAddress", "RealityIndex")
        galaxy[name] = g if isinstance(g, int) and not isinstance(g, bool) else None
    vehicles = {f"{context}|{index}": state
                for (context, index), state in exocraft.states(root).items()
                if not exocraft.never_owned("exocraft", index)}
    from . import eggcheck
    return Facts(stacks, assets, galaxy, active_context(root),
                 name_inputs(root, [a for a, _state in assets]), vehicles,
                 looks_of(root, [a for a, _state in assets]), construction.totals(root),
                 eggcheck.to_rows(eggcheck.issues(root, every)), settlement_rows(root),
                 construction.splits(root), beacon_rows(root), _where_now(root),
                 stats_of(root, [a for a, _state in assets]), systems_of(root), room_of(root),
                 chests_of(root, inventories), purple_of(root), planet_names_of(root))


def planet_names_of(root: dict) -> list:
    """[[a Planet discovery's 64-bit address (planet and galaxy in it), the name its player
    gave it], ...]: the names this save keeps are only the ones its own player gave."""
    store = ("DiscoveryManagerData", "DiscoveryData-v1")
    out = []
    for r in [*api.items(root, *store, "Store", "Record"), *api.items(root, *store, "Available")]:
        if api.get(r, "DD", "DT") != "Planet":
            continue
        ua, given = _number(api.get(r, "DD", "UA")), api.get(r, "DM", "CN")
        if ua is not None and isinstance(given, str) and given.strip():
            out.append([ua, given])
    return out


def _planets_ok(held: object) -> bool:
    return isinstance(held, list) and all(
        isinstance(r, list) and len(r) == 2 and type(r[0]) is int and isinstance(r[1], str)
        for r in held)


def given_planet_names(saves: Iterable[LiveSave], skip: Place | None = None) -> dict[int, str]:
    """{a planet's 64-bit address: the name its player gave it} over ``saves`` (live saves of
    every platform read), the newest save's name winning; ``skip``'s save left out."""
    out: dict[int, str] = {}
    for save in sorted(saves, key=lambda s: -(s.member.effective_timestamp or 0)):
        if save.place == skip or not save.facts.planets:
            continue
        for ua, given in save.facts.planets:
            out.setdefault(ua, given)
    return out


def _listed(inventories: list, none) -> list:
    """The inventories the window lists: the cut Hovercraft is never listed
    (exocraft.never_owned), nor what it holds; nor, in a game that owns no freighter
    (``none``: freighter.without), the freighter's starting inventories and the starter
    frigate."""
    return [i for i in inventories if not exocraft.never_owned(i.owner, i.index)
            and not freighter.hides_inventory(i, none)]


def _stacks(inventories: list) -> tuple:
    return tuple((inv.context, inv.owner, inv.index, inv.field, s.number, s.item, s.kind,
                  s.amount, s.max_amount, s.x, s.y)
                 for inv in inventories for s in inv.slots)


def _assets(root: dict, none) -> tuple:
    """Each asset the window lists with its state (api.state_of: a digest of its content, its
    inventories with it); ``none``: freighter.without."""
    return tuple((a, api.state_of(root, a)) for a in api.assets_of(root)
                 if not exocraft.never_owned(a.kind, a.index)
                 and not freighter.hides_asset(a, none))


def slot_facts(before: Facts, root: dict, inventories: list | None = None, *,
               eggs: bool = True) -> Facts:
    """:func:`root_facts` of ``root`` after a change of inventory slots alone (a slot
    repaired, an amount, stacks moved or put in, cells opened), made from ``before``, the
    facts of the save just before it: only what such a change can change is made again, its
    stacks, its assets' states (a digest of each asset's content, its inventories with it,
    wherever they are kept: some tens of milliseconds) and its egg check when ``eggs`` (an
    egg's item in the slots changed). The rest (bases, systems, looks, stats, names...) reads
    no slot of a listed inventory; a change of an exocraft's slots is not one of these (its
    state reads them: exocraft.states)."""
    inventories = api.inventories_of(root) if inventories is None else inventories
    none = freighter.without(root)
    out = replace(before, stacks=_stacks(_listed(inventories, none)), assets=_assets(root, none))
    if eggs:
        from . import eggcheck
        out = replace(out, eggs=eggcheck.to_rows(eggcheck.issues(root, inventories)))
    return out


def purple_of(root: dict) -> dict:
    """{context: whether its player has unlocked purple systems} (travel.purple_access, as the
    game tests it) for each context ``root`` has."""
    from .edits import EditError
    from .travel import purple_access
    out = {}
    for context in ("base", "expedition"):
        try:
            out[context] = purple_access(root, context)[0]
        except (EditError, KeyError, TypeError, ValueError):
            continue
    return out


def _purple_ok(held: object) -> bool:
    return isinstance(held, dict) and all(
        isinstance(k, str) and isinstance(v, bool) for k, v in held.items())


def chests_of(root: dict, inventories: list) -> dict:
    """{"context|field": name} of each storage container of ``inventories`` (the save
    ``root``'s) that has a name of its own, as the game shows it (present.container_name)."""
    from .present import container_name
    out = {}
    for inv in inventories:
        if inv.owner == "storage" and _CHEST.fullmatch(inv.field):
            name = container_name(api.get(_node(root, tuple(inv.where)), "Name"))
            if name:
                out[f"{inv.context}|{inv.field}"] = name
    return out


_CHEST = re.compile(r"Chest\d+Inventory")


def _chests_ok(held: object) -> bool:
    return isinstance(held, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in held.items())


#: The inventories a kind keeps its base stats in, the first that has them read (a ship rolls
#: the same stats into each of its three; upgrades.FIELDS).
STAT_FIELDS = {"ship": ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"),
               "corvette": ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"),
               "multitool": ("Store",)}


def stats_of(root: dict, assets: Iterable[api.Asset]) -> dict[str, list]:
    """Each ship's, corvette's and multi-tool's ``BaseStatValues`` of the decoded save
    ``root`` (need 35: its asset card), by :func:`name_key`: ``[[stat id, value], ...]`` in
    the save's order, the id without its ``^``; only the assets that keep any."""
    out: dict[str, list] = {}
    for a in assets:
        if a.kind in ("companion", "egg") and a.where:
            line = _line(_node(root, tuple(a.where)), a.kind)
            if line:
                out[name_key(a) + LINEAGE] = line
            continue
        fields = STAT_FIELDS.get(a.kind)
        if fields is None or a.index is None or len(a.where) < 2:
            continue
        node = _node(root, tuple(a.where))
        for name in fields:
            inv = api.get(node, name) if isinstance(node, dict) else None
            rows = [[str(api.get(v, "BaseStatID") or "").lstrip("^"), api.get(v, "Value")]
                    for v in api.items(inv, "BaseStatValues")] if isinstance(inv, dict) else []
            rows = [r for r in rows if r[0] and _ok(r[1], int, float)]
            if rows:
                out[name_key(a)] = rows
                break
        if a.kind == "multitool" and name_key(a) in out:
            from .upgrades import _own_seed, seed_of
            seeds = [[n, s] for n, s in (("own", _own_seed(node)), ("resource", seed_of(node)))
                     if s is not None]
            if seeds:
                out[name_key(a) + SEEDS] = seeds
    return out


def _line(node: object, kind: str) -> list:
    """A creature record's line: ``[[field, number], ...]`` for each of :data:`LINE_FIELDS` it
    holds, and a companion's BirthTime."""
    if not isinstance(node, dict):
        return []
    out = []
    for name in LINE_FIELDS:
        text = _seed_text(api.get(node, name))
        if text is not None:
            out.append([name, int(text, 16)])
    born = api.get(node, "BirthTime")
    if kind == "companion" and _ok(born, int):
        out.append(["BirthTime", born])
    return out


def line_of(kept: dict, asset) -> list:
    """The companions of ``kept`` (a save's stats map) of ``asset``'s line, an egg's: all its
    seeds and its creature alike, as ``(name key, birth time)``, the earliest-born first."""
    mine = dict(kept.get(name_key(asset) + LINEAGE) or [])
    seeds = {k: v for k, v in mine.items() if k in LINE_FIELDS}
    if "CreatureSeed" not in seeds:
        return []
    out = []
    for key, rows in kept.items():
        if not key.endswith(LINEAGE) or key == name_key(asset) + LINEAGE:
            continue
        theirs = dict(rows)
        if "BirthTime" in theirs and {k: theirs.get(k) for k in LINE_FIELDS} == {
                k: seeds.get(k) for k in LINE_FIELDS}:
            out.append((key[:-len(LINEAGE)], theirs["BirthTime"]))
    return sorted(out, key=lambda t: t[1])


def _stats_ok(stats: object) -> bool:
    return isinstance(stats, dict) and all(
        isinstance(k, str) and isinstance(v, list) and all(
            isinstance(r, list) and len(r) == 2 and isinstance(r[0], str)
            and _ok(r[1], int, float) for r in v)
        for k, v in stats.items())


def _where_now(root: dict) -> dict:
    from . import goto
    try:
        return goto.where_now(root)
    except (KeyError, TypeError, ValueError, IndexError):
        return {}


def _player_ok(player: object) -> bool:
    if not isinstance(player, dict):
        return False
    if not player:
        return True
    there = player.get("there")
    return isinstance(player.get("context"), str) and isinstance(player.get("state"), str) \
        and _ok(player.get("galaxy"), int) and _ok(player.get("planet"), int) \
        and isinstance(player.get("system"), list) and len(player["system"]) == 4 \
        and all(_ok(v, int) for v in player["system"]) and isinstance(there, list) and all(
            isinstance(t, list) and len(t) == 2 and isinstance(t[0], list)
            and all(_ok(s, str, int) for s in t[0]) and isinstance(t[1], str) for t in there)


def beacon_rows(root: dict) -> tuple:
    """The save beacons and save points ``root`` placed outside its bases (from the
    game data), as the cache keeps them: [context, object id, address (hex: planet, system,
    galaxy, Y, Z, X), placed (unix seconds, or None), path of its record]."""
    from . import goto
    from .edits import EditError, psd_path
    out = []
    for context in ("base", "expedition"):
        try:
            psd = psd_path(root, context)
        except EditError:
            continue
        node: object = root
        for step in psd:
            node = api.get(node, step)
        for i, o in enumerate(api.items(node, "BaseBuildingObjects")):
            oid = api.get(o, "ObjectID")
            if oid not in goto.BEACON_NAMES and oid not in goto.GEOBAY_EXOCRAFT:
                continue
            address = api.get(o, "GalacticAddress")
            number = int(address, 16) if isinstance(address, str) and address.lower().startswith(
                "0x") else (address if type(address) is int else None)
            placed = api.get(o, "Timestamp")
            out.append([context, oid, f"0x{number:016X}" if number is not None else None,
                        placed if type(placed) is int else None,
                        [*psd, "BaseBuildingObjects", i]])
    return tuple(out)


def _number(v: object) -> int | None:
    if type(v) is int:
        return v
    if isinstance(v, str):
        try:
            return int(v, 16) if v.lower().startswith("0x") else int(v)
        except ValueError:
            return None
    return None


#: Where a save says its player was (from the game data): each with an
#: address whose galaxy can be trusted; all but "discovery" are systems of their own too. Not a
#: companion's or an egg's address: in the test saves hundreds name a galaxy (130) nothing else
#: does.
SYSTEM_SOURCES = ("discovery", "teleport", "base", "trade", "address")
#: The player's own bases (another player's, downloaded, are no visit).
OWN_BASES = ("HomePlanetBase", "FreighterBase", "PlayerSpaceStationBase", "PlayerSpaceBase")
#: The single addresses a context keeps of where its player was.
PLACES_KEPT = ("UniverseAddress", "PreviousUniverseAddress", "GameStartAddress1",
               "GameStartAddress2", "FreighterUniverseAddress", "GraveUniverseAddress",
               "NexusUniverseAddress")
SYSTEM_BITS = ~(0xF << 52) & ((1 << 64) - 1)     # an address with its planet cleared


def _block_address(block: object) -> int | None:
    """A ``UniverseAddress`` block as a 64-bit address (galaxy in it), its planet cleared."""
    galaxy = api.get(block, "RealityIndex")
    parts = [api.get(block, "GalacticAddress", n)
             for n in ("VoxelX", "VoxelY", "VoxelZ", "SolarSystemIndex")]
    if type(galaxy) is not int or not all(type(n) is int for n in parts):
        return None
    x, y, z, s = parts
    return (s & 0xFFF) << 40 | (galaxy & 0xFF) << 32 | (y & 0xFF) << 24 | (z & 0xFFF) << 12 \
        | (x & 0xFFF)


def systems_of(root: dict) -> dict:
    """What ``root`` says of the systems its player was in (every system visited; from
    the game data), as the save keeps it, merged only when shown:
    {"visited": {context: [each VisitedSystems entry, oldest first]}, "current": {context: its
    galaxy now}, "evidence": [[a system's 64-bit address (planet cleared), its source], ...]
    (:data:`SYSTEM_SOURCES`; a galaxy to trust), "names": [[a SolarSystem discovery's address,
    the name it was given], ...] (its galaxy byte is not always one: matched by the rest)}."""
    from .edits import EditError, psd_path
    visited, current, evidence = {}, {}, set()
    for context in ("base", "expedition"):
        try:
            at = psd_path(root, context)
        except EditError:
            continue
        psd = api.get(root, *at)
        rows = [n for n in (_number(v) for v in api.items(psd, "VisitedSystems")) if n is not None]
        if rows:
            visited[context] = rows
        galaxy = api.get(psd, "UniverseAddress", "RealityIndex")
        if type(galaxy) is int:
            current[context] = galaxy
        for name in PLACES_KEPT:
            evidence.add((_block_address(api.get(psd, name)), "address"))
        warp = _number(api.get(psd, "LastUABeforePortalWarp"))
        evidence.add((None if warp is None else warp & SYSTEM_BITS, "address"))
        for end in api.items(psd, "TeleportEndpoints"):
            evidence.add((_block_address(api.get(end, "UniverseAddress")), "teleport"))
        for base in api.items(psd, "PersistentPlayerBases"):
            if api.get(base, "BaseType", "PersistentBaseTypes") in OWN_BASES:
                ua = _number(api.get(base, "GalacticAddress"))
                evidence.add((None if ua is None else ua & SYSTEM_BITS, "base"))
        for row in api.items(psd, "TradingSupplyData"):
            ua = _number(api.get(row, "GalacticAddress"))
            evidence.add((None if ua is None else ua & SYSTEM_BITS, "trade"))
    names = []
    store = ("DiscoveryManagerData", "DiscoveryData-v1")
    for r in [*api.items(root, *store, "Store", "Record"), *api.items(root, *store, "Available")]:
        ua = _number(api.get(r, "DD", "UA"))
        if ua is None:
            continue
        if api.get(r, "DD", "DT") != "SolarSystem":    # its galaxy is one
            evidence.add((ua & SYSTEM_BITS, "discovery"))
            continue
        given = api.get(r, "DM", "CN")
        if isinstance(given, str) and given.strip():
            names.append([ua & SYSTEM_BITS, given])
    return {"visited": visited, "current": current,
            # system 0 is none (an address never set)
            "evidence": sorted([ua, source] for ua, source in evidence
                               if ua is not None and (ua >> 40) & 0xFFF),
            "names": names}


#: The kinds whose room :func:`room_of` keeps (a corvette takes a ship's slot).
ROOM_KINDS = ("multitool", "ship", "pilot", "companion")


def room_of(root: dict) -> dict:
    """{context: {kind: whether a copy of one more fits}} for :data:`ROOM_KINDS`, as Copy to
    another save finds a slot (copies.slot_for: an empty one, or one it may unlock first); a
    kind it cannot tell is left out (a copy goes only into a save with room). Also
    "freighter": whether the game owns one, and "frigate": whether one more joins its fleet
    (copies.place_frigate: a freighter and fewer than its most frigates)."""
    from . import copies
    from .edits import EditError, psd_path
    out = {}
    for context in ("base", "expedition"):
        try:
            psd_path(root, context)
        except EditError:
            continue
        room = {}
        for kind in ROOM_KINDS:
            try:
                copies.slot_for(root, context, kind)
                room[kind] = True
            except EditError:
                room[kind] = False
            except (KeyError, TypeError, ValueError, IndexError):
                continue
        psd = copies._node(root, psd_path(root, context))
        room["freighter"] = freighter.owns(psd)
        fleet = api.get(psd, "FleetFrigates")
        room["frigate"] = room["freighter"] and isinstance(fleet, list) \
            and len(fleet) < copies.FLEET_LIMIT
        out[context] = room
    return out


def _room_ok(held: object) -> bool:
    return isinstance(held, dict) and all(
        isinstance(k, str) and isinstance(v, dict) and all(
            isinstance(n, str) and isinstance(b, bool) for n, b in v.items())
        for k, v in held.items())


def _systems_ok(held: object) -> bool:
    return isinstance(held, dict) and set(held) == {"visited", "current", "evidence", "names"} \
        and isinstance(held["visited"], dict) and all(
            isinstance(k, str) and isinstance(v, list) and all(type(n) is int for n in v)
            for k, v in held["visited"].items()) \
        and isinstance(held["current"], dict) and all(
            isinstance(k, str) and type(v) is int for k, v in held["current"].items()) \
        and isinstance(held["evidence"], list) and all(
            isinstance(r, list) and len(r) == 2 and type(r[0]) is int
            and r[1] in SYSTEM_SOURCES for r in held["evidence"]) \
        and isinstance(held["names"], list) and all(
            isinstance(r, list) and len(r) == 2 and type(r[0]) is int and isinstance(r[1], str)
            for r in held["names"])


def _beacon_rows_ok(rows: object) -> bool:
    return isinstance(rows, (list, tuple)) and all(
        isinstance(r, list) and len(r) == 5 and isinstance(r[0], str) and isinstance(r[1], str)
        and _ok(r[2], str, None) and (r[3] is None or type(r[3]) is int)
        and isinstance(r[4], list) and all(_ok(step, str, int) for step in r[4]) for r in rows)


def settlement_rows(root: dict) -> tuple:
    """The settlements ``root`` has claimed (main game), as the cache keeps them: [context,
    seed (hex), name, address (hex: planet, system, galaxy, Y, Z, X), population (or None),
    path of its state]."""
    from . import settlements
    from .edits import EditError, psd_path
    try:
        found = settlements.claimed(root)
        psd = psd_path(root, "base")
    except (EditError, KeyError, TypeError, IndexError):
        return ()
    out = []
    for s in found:
        node = settlements._node(root, psd + (settlements.STATES, s.state))
        ua = settlements.number(api.get(node, "UniverseAddress"))
        pop = api.get(node, "Population")
        out.append([s.context, f"0x{s.seed:X}", s.name,
                    f"0x{ua:016X}" if ua is not None else None,
                    pop if type(pop) is int else None, [*psd, settlements.STATES, s.state]])
    return tuple(out)


def _settlement_rows_ok(rows: object) -> bool:
    return isinstance(rows, (list, tuple)) and all(
        isinstance(r, list) and len(r) == 6 and isinstance(r[0], str) and isinstance(r[1], str)
        and isinstance(r[2], str) and _ok(r[3], str, None) and (r[4] is None or type(r[4]) is int)
        and isinstance(r[5], list) and all(_ok(step, str, int) for step in r[5]) for r in rows)


def _customised(custom: object) -> bool:
    """A fabricator build's customisation: parts, colours or texture options chosen (an entry
    with none of them is what every ship never customised has)."""
    return isinstance(custom, dict) and any(
        api.items(custom, field) for field in ("DescriptorGroups", "Colours", "TextureOptions"))


#: Where each exocraft's look is kept in ``CharacterCustomisationData``, by its index in
#: ``VehicleOwnership`` (from the game data; 4, the cut Hovercraft, has none drawn).
EXOCRAFT_PLACES = {0: 1, 1: 9, 2: 10, 3: 11, 5: 13, 6: 14}
#: Where the freighter's look is kept there.
FREIGHTER_PLACE = 15
#: What a corvette's picture needs of each of its parts (pictures/corvette.py).
CORVETTE_FIELDS = ("ObjectID", "Position", "Up", "At", "UserData")
#: What :attr:`Facts.looks` keeps of an asset.
LOOK_FIELDS = frozenset({"legacy", "custom", "objects", "entry", "seed", "table", "ids",
                         "seedless"})
#: The shape of Facts.looks kept in the cache: one kept by another build is read again (an
#: empty map from before companions and corvettes had looks was once trusted)
LOOKS_VERSION = 4                       # 3: a frigate's and a pilot's seeds; 4: seedless


def _look_ok(look: object) -> bool:
    """A cached look of the shape :func:`looks_of` makes, field by field (a
    damaged file that still parses is read again, never trusted)."""
    if not isinstance(look, dict) or not set(look) <= LOOK_FIELDS:
        return False
    checks = {"legacy": lambda v: v is True, "custom": lambda v: isinstance(v, dict),
              "entry": lambda v: isinstance(v, dict),
              "seed": lambda v: isinstance(v, str), "table": lambda v: isinstance(v, str),
              "ids": lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v),
              "objects": lambda v: isinstance(v, list) and all(isinstance(o, dict) for o in v),
              "seedless": lambda v: v is True}
    return all(checks[k](v) for k, v in look.items())


def looks_of(root: dict, assets: Iterable[api.Asset]) -> dict[str, dict]:
    """What each asset's picture needs from ``root`` besides its model and seed
    (:attr:`Facts.looks`, from the game data, each checked against the game), by
    :func:`name_key`; only the assets that have any:

    - a ship's ``ShipUsesLegacyColours[i]`` (``legacy``) and its fabricator customisation
      (``custom``: ``CustomData`` at ``CharacterCustomisationData`` 3-8 for ships 0-5, 17-22
      for 6-11), with ``seedless`` when its seed is marked not valid (authentication.py); a
      multi-tool's ``UseLegacyColours``;
    - a corvette's parts (``objects``: of its ``PlayerShipBase``, the one whose ``UserData``
      is the ship's place);
    - the freighter's and each exocraft's customisation entry (``entry``: the whole
      ``CharacterCustomisationData`` entry, its preset too);
    - a companion's ``CreatureSeed`` (``seed``), the seed of its colours (``table``:
      ``ColourBaseSeed`` when set, else ``CreatureSeed``) and its parts (``ids``:
      ``Descriptors``);
    - a frigate's ``ResourceSeed`` (``seed``: its hull's shape, a living one's of many) and a
      squadron pilot's ``NPCResource`` seed (``seed``: its parts and colours).

    Everything is kept as the save spells it (obfuscated keys); it is read by name when
    drawn."""
    out: dict[str, dict] = {}
    for a in assets:
        if a.kind not in ("ship", "corvette", "multitool", "freighter", "exocraft",
                          "companion", "frigate", "pilot") or len(a.where) < 2:
            continue
        node = _node(root, tuple(a.where))
        psd = _node(root, tuple(a.where[:-1] if a.kind == "freighter" else a.where[:-2]))
        entries = api.items(psd, "CharacterCustomisationData")
        look: dict = {}
        if a.kind == "multitool" and a.index is not None:
            if api.get(node, "UseLegacyColours") is True:
                look["legacy"] = True
        elif a.kind in ("ship", "corvette") and a.index is not None:
            flags = api.items(psd, "ShipUsesLegacyColours")
            if a.index < len(flags) and flags[a.index] is True:
                look["legacy"] = True
            at = a.index + 3 if a.index < 6 else a.index + 11
            held = api.get(entries[at], "CustomData") if at < len(entries) else None
            if _customised(held):
                look["custom"] = held
                # a seed marked not valid: the game builds it seedless whatever its look holds,
                # so it is never marked as one that lost its authentication
                seed = api.get(node, "Resource", "Seed")
                if isinstance(seed, list) and len(seed) == 2 and seed[0] is False:
                    look["seedless"] = True
            if a.kind == "corvette":
                bases = [b for b in api.items(psd, "PersistentPlayerBases")
                         if api.get(b, "BaseType", "PersistentBaseTypes") == "PlayerShipBase"
                         and api.get(b, "UserData") == a.index]
                # two naming one ship: which is its is not known (copies.interior_of refuses
                # it too): none drawn
                base = bases[0] if len(bases) == 1 else None
                if base is not None:
                    look["objects"] = [{f: api.get(o, f) for f in CORVETTE_FIELDS
                                        if api.get(o, f) is not None}
                                       for o in api.items(base, "Objects") if isinstance(o, dict)]
        elif a.kind == "freighter" and a.index is None:
            if FREIGHTER_PLACE < len(entries):
                look["entry"] = entries[FREIGHTER_PLACE]
        elif a.kind == "exocraft" and a.index in EXOCRAFT_PLACES:
            at = EXOCRAFT_PLACES[a.index]
            if at < len(entries):
                look["entry"] = entries[at]
        elif a.kind == "companion" and a.index is not None:
            seed = _seed_text(api.get(node, "CreatureSeed"))
            colour = api.get(node, "ColourBaseSeed")
            if seed is not None:
                look["seed"] = seed
                look["table"] = _seed_text(colour) if _flagged(colour) else seed
                look["ids"] = [d for d in api.items(node, "Descriptors") if isinstance(d, str)]
        elif a.kind == "frigate" and a.index is not None:
            seed = _seed_text(api.get(node, "ResourceSeed"))
            if seed is not None:
                look["seed"] = seed
        elif a.kind == "pilot" and a.index is not None:
            seed = _seed_text(api.get(node, "NPCResource", "Seed"))
            if seed is not None:
                look["seed"] = seed
        if look:
            out[name_key(a)] = look
    return out


def _node(root: object, where: tuple) -> object:
    node = root
    for step in where:
        if isinstance(step, int):
            node = node[step] if isinstance(node, list) and 0 <= step < len(node) else None
        else:
            node = api.get(node, step) if isinstance(node, dict) else None
        if node is None:
            return None
    return node


def name_key(asset: api.Asset) -> str:
    """An asset's key in :attr:`Facts.names`."""
    return f"{asset.context}|{asset.kind}|{asset.index}"


def name_inputs(root: dict, assets: Iterable[api.Asset]) -> dict[str, list]:
    """What the game makes the name of each unnamed multi-tool, freighter and frigate of
    the decoded save ``root`` from, beyond what the core's index keeps (from the
    game data): a multi-tool's own seed only when its flag is set, else its
    Resource.Seed; the freighter's seed, None when its flag is not set (the game then
    uses 0x400), and none at all for a freighter with an AltId; a frigate's seed (its
    class is its asset's model). A ship's seed and model are in its asset. From the game data: a
    companion's BirthTime and an egg's LastEggTime (their CreatureID is the asset's model),
    a companion's species after it; a pilot's ship seed (its race is told by its own model)."""
    out: dict[str, list] = {}
    for a in assets:
        if a.kind in ("companion", "egg"):  # whatever its own name: the species
            node = _at(root, a.where)       # and the time its made-up name is seeded with
            if not isinstance(node, dict):
                continue
            t = api.get(node, "BirthTime" if a.kind == "companion" else "LastEggTime")
            entry = ["pet" if a.kind == "companion" else "egg",
                     str(t) if isinstance(t, int) and not isinstance(t, bool) else None]
            if a.kind == "companion":
                stored = api.get(node, "CustomSpeciesName")   # "^" is empty, as the
                stored = stored[1:] if isinstance(stored, str) and stored.startswith("^") \
                    else stored                               # game writes a text
                species = _seed_text(api.get(node, "SpeciesSeed"))
                genus = _seed_text(api.get(node, "GenusSeed"))
                if isinstance(stored, str) and stored.strip():
                    entry += ["species", stored]
                elif species and genus:
                    entry += ["creature", species, genus]
            out[name_key(a)] = entry
            continue
        if a.kind == "pilot":           # named only in an unlocked slot with a ship
            node = _at(root, a.where)
            unlocked = _at(root, a.where[:-2] + ("SquadronUnlockedPilotSlots", a.index))
            seed = _seed_text(api.get(node, "ShipResource", "Seed")) \
                if isinstance(node, dict) else None
            if unlocked is True and a.model and seed:
                out[name_key(a)] = ["pilot", seed]
            continue
        if a.name or a.kind not in ("multitool", "freighter", "frigate"):
            continue
        node = _at(root, a.where)
        if not isinstance(node, dict):
            continue
        if a.kind == "multitool":
            own = api.get(node, "Seed")
            seed = _seed_text(own if _flagged(own) else api.get(node, "Resource", "Seed"))
            if seed:
                out[name_key(a)] = ["multitool", seed]
        elif a.kind == "freighter":
            if a.index is None and not api.get(node, "AltId"):   # the current one
                own = api.get(node, "Seed")
                out[name_key(a)] = ["freighter", _seed_text(own) if _flagged(own) else None]
        else:
            seed = _seed_text(api.get(node, "ResourceSeed"))
            if seed:
                out[name_key(a)] = ["frigate", seed]
    return out


def _at(root: dict, where: tuple) -> object:
    node: object = root
    for step in where:
        if isinstance(step, str):
            node = api.get(node, step)
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            return None
    return node


def _flagged(value: object) -> bool:
    """A GcSeed ``[UseSeedValue, \"0x..\"]`` whose flag is set."""
    return isinstance(value, list) and len(value) == 2 and value[0] is True


def _seed_text(value: object) -> str | None:
    """A GcSeed's 64-bit value as ``0x%016X``; None when it holds none."""
    if isinstance(value, list) and len(value) == 2:
        value = value[1]
    if isinstance(value, int) and not isinstance(value, bool):
        return f"0x{value:016X}" if 0 <= value < 1 << 64 else None
    if not isinstance(value, str):
        return None
    try:
        number = int(value, 16)
    except ValueError:
        return None
    return f"0x{number:016X}" if 0 <= number < 1 << 64 else None


def _load(path: Path) -> Facts | None:
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("a cached save is unreadable and is read again: %s", type(exc).__name__)
        return None
    try:
        if not isinstance(held, dict) or (held.get("reader"), held.get("index")) \
                != (READER_VERSION, api.INDEX_VERSION):
            return None
        stacks = tuple(_stack(r) for r in _list(held["stacks"]))
        assets = tuple((_asset(row), _check(state, str))
                       for row, state in (_pair(p) for p in _list(held["assets"])))
        galaxy = held["galaxy"]
        if not isinstance(galaxy, dict) or not all(
                isinstance(k, str) and _ok(v, int, None) for k, v in galaxy.items()):
            raise ValueError("a galaxy map of another shape")
        # kept since the window tells the context the game loads; an older file lacks it
        active = _check(held.get("active"), str, None)
        names = held.get("names") if held.get("names_v") == NAMES_VERSION else None
        if names is not None and not (isinstance(names, dict) and all(
                isinstance(k, str) and isinstance(v, list) and v and isinstance(v[0], str)
                and all(_ok(x, str, None) for x in v) for k, v in names.items())):
            raise ValueError("a names map of another shape")
        vehicles = held.get("vehicles")
        if vehicles is not None and not (isinstance(vehicles, dict) and all(
                isinstance(k, str) and v in exocraft.NOTE.keys() | {exocraft.SUMMON}
                for k, v in vehicles.items())):
            raise ValueError("a vehicles map of another shape")
        # an older build's looks (another shape, or kept for fewer kinds) are read again
        looks = held.get("looks") if held.get("looks_v") == LOOKS_VERSION else None
        if looks is not None and not (isinstance(looks, dict) and all(
                isinstance(k, str) and _look_ok(v) for k, v in looks.items())):
            raise ValueError("a looks map of another shape")
        parts = held.get("parts") if held.get("parts_v") == PARTS_VERSION else None
        if parts is not None and not (isinstance(parts, dict) and all(
                isinstance(k, str) and _ok(v, int) for k, v in parts.items())):
            raise ValueError("a parts map of another shape")
        from . import eggcheck
        eggs = held.get("eggs") if held.get("eggs_v") == EGGS_VERSION else None
        if eggs is not None and not eggcheck.rows_ok(eggs):
            raise ValueError("an egg issues list of another shape")
        towns = held.get("settlements") if held.get("settlements_v") == SETTLEMENTS_VERSION \
            else None
        if towns is not None and not _settlement_rows_ok(towns):
            raise ValueError("a settlements list of another shape")
        parts_by = held.get("parts_by") if held.get("parts_by_v") == PARTS_BY_VERSION else None
        if parts_by is not None and not (isinstance(parts_by, dict) and all(
                isinstance(k, str) and isinstance(v, dict) and all(
                    isinstance(n, str) and _ok(c, int) for n, c in v.items())
                for k, v in parts_by.items())):
            raise ValueError("a parts split of another shape")
        beacons = held.get("beacons") if held.get("beacons_v") == BEACONS_VERSION else None
        if beacons is not None and not _beacon_rows_ok(beacons):
            raise ValueError("a beacons list of another shape")
        player = held.get("player") if held.get("player_v") == PLAYER_VERSION else None
        if player is not None and not _player_ok(player):
            raise ValueError("a player place of another shape")
        stats = held.get("stats") if held.get("stats_v") == STATS_VERSION else None
        if stats is not None and not _stats_ok(stats):
            raise ValueError("a stats map of another shape")
        systems = held.get("systems") if held.get("systems_v") == SYSTEMS_VERSION else None
        if systems is not None and not _systems_ok(systems):
            raise ValueError("a systems list of another shape")
        room = held.get("room") if held.get("room_v") == ROOM_VERSION else None
        if room is not None and not _room_ok(room):
            raise ValueError("a room map of another shape")
        chests = held.get("chests") if held.get("chests_v") == CHESTS_VERSION else None
        if chests is not None and not _chests_ok(chests):
            raise ValueError("a container names map of another shape")
        purple = held.get("purple") if held.get("purple_v") == PURPLE_VERSION else None
        if purple is not None and not _purple_ok(purple):
            raise ValueError("a purple systems map of another shape")
        planets = held.get("planets") if held.get("planets_v") == PLANETS_VERSION else None
        if planets is not None and not _planets_ok(planets):
            raise ValueError("a planet names list of another shape")
        return Facts(stacks, assets, dict(galaxy), active, names, vehicles, looks, parts,
                     tuple(eggs) if eggs is not None else None,
                     tuple(towns) if towns is not None else None, parts_by,
                     tuple(beacons) if beacons is not None else None, player, stats, systems,
                     room, chests, purple, planets)
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("a cached save is unreadable and is read again: %s", type(exc).__name__)
        return None


# What a cache file holds is checked field by field: a damaged file that still parses must be
# read again, never trusted (an asset's path is what an edit will use).
_NUM = (int, float)
_STACK = ((str,), (str,), (int, None), (str,), (int,), (str,), (str, None), (*_NUM, None),
          (*_NUM, None), (int, None), (int, None))
_ASSET = {"context": (str,), "kind": (str,), "index": (int, None), "key": (str,),
          "name": (str,), "model": (str, None), "cls": (str, None), "current": (bool, None),
          "galaxy": (int, None), "address": (str, None)}


def _ok(value: object, *types: object) -> bool:
    if value is None:
        return None in types
    if isinstance(value, bool):
        return bool in types
    return any(isinstance(value, t) for t in types if isinstance(t, type))


def _check(value: object, *types: object) -> object:
    if not _ok(value, *types):
        raise ValueError("a cached value of another type")
    return value


def _list(value: object) -> list:
    return _check(value, list)


def _pair(value: object) -> tuple:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("an asset entry of another shape")
    return value[0], value[1]


def _stack(row: object) -> tuple:
    if not isinstance(row, list) or len(row) != len(_STACK):
        raise ValueError("a stack row of another shape")
    for value, types in zip(row, _STACK):
        _check(value, *types)
    return tuple(row)


def _asset(row: object) -> api.Asset:
    if not isinstance(row, list) or len(row) != len(_ASSET_FIELDS):
        raise ValueError("an asset row of another shape")
    fields = dict(zip(_ASSET_FIELDS, row))
    for name, types in _ASSET.items():
        _check(fields[name], *types)
    if fields["kind"] not in api.ASSET_KINDS or not isinstance(fields["facts"], dict):
        raise ValueError("an asset row of another shape")
    where = _list(fields["where"])
    if not where or not all(_ok(step, str, int) for step in where):
        raise ValueError("an asset path of another shape")
    fields["where"] = tuple(where)
    return api.Asset(**fields)


def _store(path: Path, facts: Facts) -> None:
    """Atomically: a reader never sees half a file. A cache that cannot be written is only
    slower next time."""
    held = {"reader": READER_VERSION, "core": api.CORE_VERSION, "index": api.INDEX_VERSION,
            "stacks": facts.stacks,
            "assets": [[[getattr(a, f) for f in _ASSET_FIELDS], state] for a, state in facts.assets],
            "galaxy": facts.galaxy, "active": facts.active, "names": facts.names,
            "names_v": NAMES_VERSION, "vehicles": facts.vehicles, "looks": facts.looks,
            "looks_v": LOOKS_VERSION, "parts": facts.parts, "parts_v": PARTS_VERSION,
            "eggs": list(facts.eggs) if facts.eggs is not None else None, "eggs_v": EGGS_VERSION,
            "settlements": list(facts.settlements) if facts.settlements is not None else None,
            "settlements_v": SETTLEMENTS_VERSION, "parts_by": facts.parts_by,
            "parts_by_v": PARTS_BY_VERSION,
            "beacons": list(facts.beacons) if facts.beacons is not None else None,
            "beacons_v": BEACONS_VERSION, "player": facts.player, "player_v": PLAYER_VERSION,
            "stats": facts.stats, "stats_v": STATS_VERSION,
            "systems": facts.systems, "systems_v": SYSTEMS_VERSION,
            "room": facts.room, "room_v": ROOM_VERSION,
            "chests": facts.chests, "chests_v": CHESTS_VERSION,
            "purple": facts.purple, "purple_v": PURPLE_VERSION,
            "planets": facts.planets, "planets_v": PLANETS_VERSION}
    # ASCII escapes keep an id's undecodable bytes (lone surrogates) exactly through the file.
    body = json.dumps(held, ensure_ascii=True, separators=(",", ":"))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(body)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
    except OSError as exc:
        log.warning("a save's contents could not be cached: %s", type(exc).__name__)
