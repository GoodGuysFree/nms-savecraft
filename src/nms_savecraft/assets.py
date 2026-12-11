"""Everything you own, in every save (roadmap phase 3): each asset of each live save, with its
copies elsewhere and its earlier states in the vault (``docs/research/R2-asset-identity.md``).

An asset is told apart by its kind and key (``api.Asset.key``): the same key in another save
is a copy of it. Its states are told apart by ``api.state_of``: a vault version of the same
playthrough in which it had another state is an earlier state. A raw count of versions is
never shown; an unchanged ship can sit in hundreds of them.
"""
from __future__ import annotations

import logging
import os
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from nms_save_vault.core import api

from . import saveindex, texts
from .saveindex import Live, Place, cached_facts, facts_of, read_live

log = logging.getLogger(__name__)

#: How far the vault's history was read: "read"; "off" (not asked for); "none" (there is no
#: vault yet, where Savecraft would start one); or why it could not be.
VAULT_READ, VAULT_OFF, VAULT_NONE = "read", "off", "none"


def _same_folder(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except OSError:
        return False


def no_vault_yet(vault_root: Path | None) -> bool:
    """No vault yet where Savecraft would start one: ``vault_root`` (else the default place)
    is missing or empty. A vault NMS Save Vault chose that cannot be reached now (a drive not
    connected) is not this: none is ever started in its place unless the user says so."""
    root = Path(vault_root) if vault_root is not None else api.vault_dir()
    try:
        empty = not root.exists() or not any(root.iterdir())
    except OSError:
        return False
    return empty and not (vault_root is None and not _same_folder(root, api.default_vault_dir()))
#: Kinds whose key is only unique inside one playthrough: every save's Roamer is in the
#: Roamer's slot, so an exocraft has copies only in saves of its own playthrough.
PER_PLAYTHROUGH = frozenset({"exocraft"})


def local_key(asset: api.Asset) -> bool:
    """A key that only tells assets apart inside one playthrough: an exocraft's slot; a base
    keyed by its place in the save's list (it has no position, or shares its spot: ``#``);
    a freighter base when the save has no current freighter (``freighter``)."""
    return asset.kind in PER_PLAYTHROUGH or (
        asset.kind == "base" and ("#" in asset.key or asset.key == "freighter"))


@dataclass(frozen=True)
class Copy:
    """One asset as one live save holds it."""

    place: Place
    save_name: str
    saved_at: int                       # when the game saved it (unix seconds)
    playthrough: str | None             # the vault's playthrough id; None when the meta lacks it
    galaxy: int | None                  # the asset's own galaxy, else the one its save is in
    asset: api.Asset
    state: str
    # what the game makes its name from when the player did not name it
    # (saveindex.name_inputs); None for a kind whose asset holds it, or none
    gen: tuple | None = None
    # "other": it is in the slot's other save, which the game does not load next (S47);
    # "": in the save the slot loads
    load: str = ""

    @property
    def identity(self) -> tuple:
        """Equal for every copy of one asset."""
        if local_key(self.asset):
            return self.asset.kind, self.asset.key, self.playthrough
        return self.asset.kind, self.asset.key


@dataclass(frozen=True)
class AssetIndex:
    copies: tuple[Copy, ...]
    unreadable: tuple[Place, ...]       # live saves that could not be read
    vault: str = VAULT_OFF              # VAULT_READ, VAULT_OFF or why the vault was not read
    # (playthrough, context, kind, key) -> every state the vault holds of that asset
    _states: dict = field(default_factory=dict, repr=False, compare=False)
    _by_identity: dict = field(default_factory=dict, repr=False, compare=False)
    # what is only in a slot's other save, or differs there, apart from ``copies``: never
    # acted on as the save that loads (S47)
    others: tuple[Copy, ...] = ()
    # playthrough -> the systems each of its vault versions says its player was in
    # (saveindex.systems_of; every system visited)
    systems: dict = field(default_factory=dict, repr=False, compare=False)
    # the vault versions ``_states`` and ``systems`` were made from, each (its id, the entry
    # it was read from); None when not told: a read that follows this one then reads every
    # version
    _seen: frozenset | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        # built anew from the copies: dataclasses.replace hands over the old one, filled
        # (every copy used to be listed twice after a light read)
        by_identity: dict = {}
        for copy in self.copies:
            by_identity.setdefault(copy.identity, []).append(copy)
        object.__setattr__(self, "_by_identity", by_identity)

    def everywhere(self, copy: Copy) -> list[Copy]:
        """Every live copy of ``copy``'s asset, ``copy`` too, newest save first."""
        return sorted(self._by_identity.get(copy.identity, ()), key=lambda c: -c.saved_at)

    def elsewhere(self, copy: Copy) -> int:
        """How many other live saves have this asset now."""
        return len({c.place for c in self._by_identity.get(copy.identity, ())} - {copy.place})

    def earlier_states(self, copy: Copy) -> int:
        """How many other states of this asset the vault holds for its playthrough. Identical
        copies in one save share a key, so the states of all of them now are left out: one
        is not the other's earlier state."""
        if copy.playthrough is None:
            return 0
        held = self._states.get(
            (copy.playthrough, copy.asset.context, copy.asset.kind, copy.asset.key), ())
        now = {c.state for c in self._by_identity.get(copy.identity, ())
               if c.place == copy.place and c.asset.context == copy.asset.context}
        return len(set(held) - now)

    def latest(self, copies: Iterable[Copy]) -> list[Copy]:
        """Of ``copies`` (already filtered), the newest save's copy of each asset, in the order
        given. Identical copies inside that one save are all kept: they are separate things."""
        copies = list(copies)
        newest: dict[tuple, Copy] = {}
        for c in copies:
            best = newest.get(c.identity)
            if best is None or c.saved_at > best.saved_at:
                newest[c.identity] = c
        return [c for c in copies if c.place == newest[c.identity].place]


def scan(folders: list[Path] | None = None, *, cache_dir: Path | None = None,
         vault_root: Path | None = None, history: bool = True,
         progress: Callable[[int, int], None] | None = None,
         live: Live | None = None, since: AssetIndex | None = None) -> AssetIndex:
    """Every asset of every save the slots of ``folders`` load (default: every live save folder
    on this machine), or of ``live`` when it was read already, and, with ``history``, the
    states the vault at ``vault_root`` (default: the one NMS Save Vault uses) holds of them.
    Nothing is written but the cache. ``progress(done, total)`` is called as vault versions
    are read. ``since``: an earlier scan, whose history is kept and only the versions it did
    not read are read (after Apply, every version used to be read again)."""
    live = live if live is not None else read_live(folders, cache_dir=cache_dir)
    copies: list[Copy] = []
    for save in live.saves:
        member, facts = save.member, save.facts
        pid = api.playthrough_of(member)
        for asset, state in facts.assets:
            galaxy = asset.galaxy if asset.galaxy is not None else facts.galaxy.get(asset.context)
            gen = (facts.names or {}).get(saveindex.name_key(asset))
            copies.append(Copy(save.place, member.save_name, member.effective_timestamp, pid,
                               galaxy, asset, state, tuple(gen) if gen else None))
    states: dict = defaultdict(set)
    systems: dict = defaultdict(list)
    vault = VAULT_OFF
    seen: set = set()
    if history:
        vault = _read_history(vault_root, {c.playthrough for c in copies} - {None}, cache_dir,
                              states, progress, systems, seen=seen, since=since)
    return AssetIndex(tuple(copies), live.unreadable, vault, dict(states),
                      others=tuple(other_copies(live)), systems=dict(systems),
                      _seen=frozenset(seen) if vault == VAULT_READ else None)


def newly_other(before, after) -> list[Copy]:
    """What left the save a slot loads between two reads (``before``, ``after``: AssetIndex)
    while the slot's other save still has it, so it is now listed from there (the
    version of the same thing from the other load slot appears)."""
    def key(c) -> tuple:
        p, a = c.place, c.asset
        return (p.folder, p.platform, p.slot, a.kind, a.key, a.context)
    gone = {key(c) for c in before.copies if c.load != "other"} - \
        {key(c) for c in after.copies if c.load != "other"}
    known = {key(c) for c in getattr(before, "others", ())}
    return [c for c in getattr(after, "others", ()) if key(c) in gone and key(c) not in known]


def other_copies(live: Live) -> list[Copy]:
    """What each slot's other save holds that the save the slot loads does not, or holds
    otherwise (its state differs), by kind, key and part; what is the same in both is left
    out (S47)."""
    out: list[Copy] = []
    loaded = {(s.place.folder, s.place.platform, s.place.slot): s for s in live.saves}
    for other in getattr(live, "others", ()):
        mine = loaded.get((other.place.folder, other.place.platform, other.place.slot))
        if mine is None:
            continue
        held: dict = {}                 # copies of one asset share a key: every state of it
        for a, state in mine.facts.assets:
            held.setdefault((a.kind, a.key, a.context), set()).add(state)
        pid = api.playthrough_of(other.member)
        for asset, state in other.facts.assets:
            if state in held.get((asset.kind, asset.key, asset.context), ()):
                continue
            galaxy = asset.galaxy if asset.galaxy is not None else \
                other.facts.galaxy.get(asset.context)
            gen = (other.facts.names or {}).get(saveindex.name_key(asset))
            out.append(Copy(other.place, other.member.save_name,
                            other.member.effective_timestamp, pid, galaxy, asset, state,
                            tuple(gen) if gen else None, "other"))
    return out


def _read_history(vault_root: Path | None, playthroughs: set[str], cache_dir: Path | None,
                  states: dict, progress: Callable[[int, int], None] | None,
                  systems: dict | None = None, *, seen: set | None = None,
                  since: AssetIndex | None = None) -> str:
    """Fill ``states`` (and ``systems``: playthrough -> each version's systems) from every
    vault version of ``playthroughs``; VAULT_READ, or why not. ``seen`` gets each version
    read, as (its id, the entry it was read from). ``since``: an earlier read; while every
    version it read still comes from the same entry, its states and systems are kept (copied:
    the window still shows that read) and only the versions it did not read are read. A
    version's id is its data's SHA-256, so what was read of it stays true; one gone or taken
    from another entry (the vault thinned, another vault) means all are read, as the entry
    says when the version was saved."""
    try:
        reader = api.open_vault(vault_root)
        entries = reader.entries()
    except (api.StoreError, OSError, ValueError) as exc:
        log.info("the vault's history is not read: %s", type(exc).__name__)
        if no_vault_yet(vault_root):    # "not reachable" read as a vault made
            return VAULT_NONE
        return (texts.scrub(str(exc)) if isinstance(exc, api.StoreError) else "") or             "the vault cannot be read"
    placed: dict[str, set] = {}

    def placed_by(app: str) -> set:
        if app not in placed:
            try:
                placed[app] = set(api.open_history(vault_root).made_by(app))
            except (api.StoreError, OSError, ValueError):
                placed[app] = set()
        return placed[app]

    versions: dict[str, tuple[str, str, str, int, int | None]] = {}
    for entry in entries:
        # An edit keeps the edited version in the vault while it is planned; one the user
        # cancelled (or that was refused) never was in a save, so it is no earlier state.
        origin = getattr(entry, "origin", None)
        staged = isinstance(origin, dict) and "edit_of" in origin
        app = str(origin.get("made_by", "")).split(" ")[0] if staged else ""
        for m in entry.members:
            if staged and m.vid not in placed_by(app):
                continue
            if m.valid and m.pid in playthroughs and m.vid not in versions:
                saved = getattr(m, "meta_ts", None)
                versions[m.vid] = (m.pid, entry.id, m.data, m.size_decompressed,
                                   saved if type(saved) is int and saved > 0 else None)
    todo = versions
    rows: dict[str, dict] = {}          # each version's systems, by its id
    earlier = [row for kept in since.systems.values() for row in kept] if since else []
    if since is not None and since.vault == VAULT_READ and since._seen is not None \
            and all(versions.get(vid, (None, None))[1] == entry for vid, entry in since._seen) \
            and all("vid" in row for row in earlier):
        for key, held in since._states.items():
            states[key] = set(held)
        rows = {row["vid"]: row for row in earlier}
        if seen is not None:
            seen |= since._seen
        had = {vid for vid, _entry in since._seen}
        todo = {vid: v for vid, v in versions.items() if vid not in had}
    for done, (vid, (pid, entry_id, path, size, saved)) in enumerate(todo.items(), 1):
        try:                            # read only a version never read before
            facts = cached_facts(vid, cache_dir)
            if facts is None or (systems is not None and facts.systems is None):
                # never read, or read before its systems were kept: once more
                facts = facts_of(reader.read_file(entry_id, path), hint=size,
                                 cache_dir=cache_dir)
        except (OSError, ValueError, api.StoreError, api.SaveDecodeError) as exc:
            log.warning("a vault version could not be read: %s", type(exc).__name__)
        else:
            for asset, state in facts.assets:
                states[(pid, asset.context, asset.kind, asset.key)].add(state)
            if systems is not None and facts.systems:
                # with when it was saved: a system's first sight
                rows[vid] = dict(facts.systems, time=saved, vid=vid)
            if seen is not None:        # one that failed is not: the next read tries again
                seen.add((vid, entry_id))
        if progress is not None:
            progress(done, len(todo))
    if systems is not None:             # in the vault's order, a version read late too: rows
        for vid, (pid, *_rest) in versions.items():     # of one time merge in it
            if vid in rows:
                systems[pid].append(rows[vid])
    return VAULT_READ


def egg_item_copies(live: Live) -> list[Copy]:
    """A row for each egg item whose record is empty (eggcheck NO_RECORD), in the save each
    slot loads: the game shows it as an egg, but it names no egg (it can
    always be removed). Kind "egg", no place in Eggs; ``facts`` says which item it is."""
    from . import eggcheck
    out: list[Copy] = []
    for save in live.saves:
        member, facts = save.member, save.facts
        pid = api.playthrough_of(member)
        for issue in eggcheck.of_facts(facts):
            if issue.kind != eggcheck.NO_RECORD:
                continue
            for h in issue.items:
                key = f"eggitem:{issue.egg}:{h.owner}:{h.index}:{h.field}:{h.number}"
                asset = api.Asset(context=issue.context, kind="egg", index=None, where=(), key=key,
                                  name="Egg item (no record)", model=None, cls=None, current=None,
                                  galaxy=None, address=None,
                                  facts={eggcheck.ITEM_ROW: issue.egg,
                                         "holder": [h.owner, h.index, h.field, h.number]})
                out.append(Copy(save.place, member.save_name, member.effective_timestamp, pid,
                                facts.galaxy.get(issue.context), asset, "egg item"))
    return out


def system_copies(live: Live, index: AssetIndex | None = None) -> list[Copy]:
    """A row for each system the player of each playthrough was in (every system
    visited; visited.merge), over its live saves and every vault version ``index`` read: kind
    "system", acted on in the playthrough's newest save. Its facts: the system (X, Y, Z,
    index), the planets visited, where the saves name it, whether its galaxy is inferred, and
    the galaxies said when it is not known."""
    from . import visited
    by_playthrough: dict = {}
    for save in live.saves:
        pid = api.playthrough_of(save.member)
        by_playthrough.setdefault(pid if pid is not None else save.place, []).append((pid, save))
    out: list[Copy] = []
    for group in by_playthrough.values():
        pid = group[0][0]
        saves = sorted((s for _p, s in group), key=lambda s: -s.member.effective_timestamp)
        newest = saves[0]
        # newest first: a name given later wins; each with when it was saved,
        # for the system's first sight
        versions = [dict(s.facts.systems, time=s.member.effective_timestamp)
                    for s in saves if s.facts.systems]
        if pid is not None and index is not None:
            versions += index.systems.get(pid, [])
        versions.sort(key=lambda v: -(v.get("time") or 0))
        context = newest.facts.active or "base"
        for row in visited.merge(versions):
            planet = row.planets[0] if row.planets else 0
            address = f"0x{visited.address(row.galaxy, row.system, planet):016X}" \
                if row.galaxy is not None else None
            # a place in no save, so no held change marks it; its playthrough
            # in its key, so each playthrough keeps its own
            where = ("VisitedSystems", str(pid), str(row.galaxy), *map(str, row.system))
            asset = api.Asset(
                context=context, kind="system", index=None, where=where,
                key=f"system:{pid}:{row.galaxy}:{':'.join(map(str, row.system))}", name=row.name,
                model=None, cls=None, current=None, galaxy=row.galaxy, address=address,
                facts={"system": list(row.system), "planets": list(row.planets),
                       "sources": list(row.sources), "inferred": row.inferred,
                       "candidates": list(row.candidates), "first_seen": row.first_seen})
            out.append(Copy(newest.place, newest.member.save_name,
                            newest.member.effective_timestamp, pid, row.galaxy, asset,
                            "visited"))
    return out


def beacon_copies(live: Live) -> list[Copy]:
    """A row for each save beacon and save point each save that a slot loads placed outside its
    bases, kind "beacon" (for Go there): its type, its address (galaxy and
    coordinates, portal glyphs) and when it was placed."""
    out: list[Copy] = []
    for save in live.saves:
        member, facts = save.member, save.facts
        pid = api.playthrough_of(member)
        for context, oid, address, placed, where in facts.beacons or ():
            galaxy = (int(address, 16) >> 32) & 0xFF if address else None
            # a Geobay outside the save's bases: a kind of its own
            from .goto import GEOBAY_EXOCRAFT
            kind = "geobay" if oid in GEOBAY_EXOCRAFT else "beacon"
            asset = api.Asset(context=context, kind=kind, index=where[-1], where=tuple(where),
                              key=f"{kind}:{context}:{address}:{placed}:{oid}", name="", model=oid,
                              cls=None, current=None, galaxy=galaxy, address=address,
                              facts={"placed": placed})
            out.append(Copy(save.place, member.save_name, member.effective_timestamp, pid,
                            galaxy, asset, "placed"))
    return out


def settlement_copies(live: Live) -> list[Copy]:
    """A row for each settlement each save that a slot loads has claimed (main game), kind
    "settlement" (settlements in Assets, even if with minimal features): its
    name, its address (galaxy and coordinates) and population."""
    out: list[Copy] = []
    for save in live.saves:
        member, facts = save.member, save.facts
        pid = api.playthrough_of(member)
        for context, seed, name, address, population, where in facts.settlements or ():
            galaxy = (int(address, 16) >> 32) & 0xFF if address else None
            asset = api.Asset(context=context, kind="settlement", index=None, where=tuple(where),
                              key=f"settlement:{seed}", name=name, model=None, cls=None,
                              current=None, galaxy=galaxy, address=address,
                              facts={"seed": seed, "population": population})
            out.append(Copy(save.place, member.save_name, member.effective_timestamp, pid,
                            galaxy, asset, "claimed"))
    return out
