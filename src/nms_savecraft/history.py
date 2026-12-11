"""A save's versions in the vault, and what differs between two of them (roadmap phase 4:
"compare two versions"). Read-only; every version is decoded once (:mod:`saveindex`). No Tk.

A version is one save file's content (the SHA-256 of its data). The versions of a save are
those of its playthrough, as NMS Save Vault keeps them; the live save is one of them.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from nms_save_vault.core import api

from .saveindex import Facts, facts_of

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Version:
    vid: str                            # the SHA-256 of its data
    saved_at: int                       # when the game saved it (unix seconds; 0 unknown)
    play_time: int                      # seconds played
    name: str                           # the save's name then
    entry: str                          # a vault entry holding it
    data: str                           # its data file in that entry
    size: int                           # the decompressed size its meta gives (old Xbox)
    base_version: int = 0               # the game's save version (0 unknown)
    # when the vault kept it, local "YYYY-MM-DDTHH:MM:SS" ("" unknown): a copy kept before a
    # write is the save as it was then, saved by the game long before
    kept: str = ""


@dataclass(frozen=True)
class Change:
    kind: str                           # "added", "removed", "changed" or "moved"
    asset: api.Asset                    # as the newer version holds it (the older one: removed)
    before: api.Asset | None = None     # as the older version held it (removed, changed)


def versions(playthrough: str, *, vault_root: Path | None = None) -> list[Version]:
    """Every version of ``playthrough`` the vault holds, newest first. Empty when there is no
    vault; raises nothing for one that cannot be read (logged)."""
    return versions_by_playthrough(vault_root=vault_root).get(playthrough, [])


def versions_by_playthrough(*, vault_root: Path | None = None) -> dict[str, list[Version]]:
    """Every playthrough's versions the vault holds, each newest first, from one read of the
    vault (a page that listed each save's apart used to open the vault once per save, seconds
    at start). Empty when there is no vault; raises nothing (logged)."""
    try:
        entries = api.open_vault(vault_root).entries()
    except (api.StoreError, OSError, ValueError) as exc:
        log.info("the vault cannot be read: %s", type(exc).__name__)
        return {}
    seen: dict[str, Version] = {}
    pids: dict[str, str] = {}
    placed: dict[str, set] = {}

    def written(app: str) -> set:
        if app not in placed:
            try:
                placed[app] = set(api.open_history(vault_root).made_by(app))
            except (api.StoreError, OSError, ValueError):
                placed[app] = set()
        return placed[app]

    for entry in entries:
        origin = getattr(entry, "origin", None)
        # an edit's staged version is in the vault from planning; it was a save only if written
        staged = isinstance(origin, dict) and "edit_of" in origin
        app = str(origin.get("made_by", "")).split(" ")[0] if staged else ""
        for m in entry.members:
            if staged and m.vid not in written(app):
                continue
            kept = str(getattr(entry, "created_local", "") or "")
            if m.valid and m.pid and m.vid not in seen:
                seen[m.vid] = Version(m.vid, int(m.meta_ts or 0), int(m.play_time or 0),
                                      m.name, entry.id, m.data, int(m.size_decompressed or 0),
                                      int(m.base_version or 0), kept)
                pids[m.vid] = m.pid
            elif m.vid in seen and kept > seen[m.vid].kept:
                # kept again (before a later write): the latest time is the one that tells
                seen[m.vid] = replace(seen[m.vid], kept=kept)
    out: dict[str, list[Version]] = {}
    for v in sorted(seen.values(), key=lambda v: (v.saved_at, v.play_time), reverse=True):
        out.setdefault(pids[v.vid], []).append(v)
    return out


class NothingBefore(Exception):
    """The change went into an empty slot: there was no save there before it."""


def version_before(change: dict, app: str, *, vault_root: Path | None = None) -> Version | None:
    """The save a change of ``app``'s list (``writer.changes``) replaced in its own slot, the
    one the game loaded then (the newer of the pair), as the vault keeps it (S50); None when
    the vault does not record that change or holds none of what it replaced. Raises
    :class:`NothingBefore` for a change into an empty slot (a duplicate, S42)."""
    where = change.get("vault")
    root = Path(where) if isinstance(where, str) and where else vault_root
    try:
        done = api.open_history(root).changes_by(app)
        mine = next((c for c in done if c.op_id == change.get("op_id")
                     and c.target.slot == change.get("slot")
                     and c.target.account_key == Path(change.get("folder", "")).name), None)
        if mine is None or mine.evicted is None:  # None: what it replaced is not known
            return None
        replaced = {v for v in mine.evicted if v}
        if not replaced:
            raise NothingBefore()
        found = [Version(m.vid, int(m.meta_ts or 0), int(m.play_time or 0), m.name, entry.id,
                         m.data, int(m.size_decompressed or 0), int(m.base_version or 0))
                 for entry in api.open_vault(root).entries() for m in entry.members
                 if m.valid and m.vid in replaced]
    except (api.StoreError, OSError, ValueError) as exc:
        log.info("the version before a change cannot be read: %s", type(exc).__name__)
        return None
    return max(found, key=lambda v: (v.saved_at, v.play_time), default=None)


def read(version: Version, *, vault_root: Path | None = None,
         cache_dir: Path | None = None) -> Facts:
    """What ``version`` holds. Raises ``OSError``, ``ValueError``, ``api.StoreError`` or
    ``api.SaveDecodeError`` when it cannot be read."""
    try:
        data = api.open_vault(vault_root).read_file(version.entry, version.data)
    except KeyError:                    # the entry left the vault since the list was read
        raise api.StoreUnavailable("That version is no longer in the vault.") from None
    return facts_of(data, hint=version.size, cache_dir=cache_dir)


def read_root(version: Version, *, vault_root: Path | None = None) -> dict:
    """The decoded save of ``version`` (to copy something out of it). Raises as :func:`read`."""
    try:
        data = api.open_vault(vault_root).read_file(version.entry, version.data)
    except KeyError:
        raise api.StoreUnavailable("That version is no longer in the vault.") from None
    return api.decode_save(data, bare_size_hint=version.size or None).root


def compare(older: Facts, newer: Facts) -> list[Change]:
    """The assets that came, went or changed from ``older`` to ``newer``, by kind and key.
    Copies with the same key are paired as alike first, then by name, then by place."""
    def grouped(facts: Facts) -> dict:
        out: dict = {}
        for asset, state in facts.assets:
            out.setdefault((asset.context, asset.kind, asset.key), []).append((asset, state))
        return out

    a, b = grouped(older), grouped(newer)
    changes: list[Change] = []
    for k in sorted(set(a) | set(b), key=str):
        left, right = list(a.get(k, [])), list(b.get(k, []))
        for same in (lambda o, n: o[1] == n[1],
                     lambda o, n: bool(o[0].name) and o[0].name == n[0].name):
            for old in list(left):
                match = next((n for n in right if same(old, n)), None)
                if match is not None:
                    left.remove(old)
                    right.remove(match)
                    if old[1] != match[1]:
                        changes.append(Change("changed", match[0], old[0]))
        near = sorted((abs((n[0].index or 0) - (o[0].index or 0)), i, j)   # by place,
                      for i, o in enumerate(left) for j, n in enumerate(right))  # nearest first
        paired_left, paired_right = set(), set()
        for _distance, i, j in near:
            if i not in paired_left and j not in paired_right:
                paired_left.add(i)
                paired_right.add(j)
                changes.append(Change("changed", right[j][0], left[i][0]))
        left = [o for i, o in enumerate(left) if i not in paired_left]
        right = [n for j, n in enumerate(right) if j not in paired_right]
        changes += [Change("removed", old, old) for old, _s in left]
        changes += [Change("added", new) for new, _s in right]
    states = {id(asset): state for facts in (older, newer) for asset, state in facts.assets}
    changes = _moved(changes, states)
    order = {"added": 0, "removed": 1, "moved": 2, "changed": 3}
    return sorted(changes, key=lambda c: (order[c.kind], c.asset.kind, c.asset.name))


def _moved(changes: list[Change], states: dict | None = None) -> list[Change]:
    """A saved location (or a base) gone from one place and found, by its name and type, at
    another is one change, "moved" (the freighter's teleporter entry follows the freighter: one
    line, not two). A nameless one is never paired: nothing tells it is
    one. A base found again in its own system did not move: its key holds its exact position,
    which the game saves again a few millimetres off (a station base
    seemed to move within its system); it is the same base, "changed" when its state (``states``:
    an asset's id to its state) differs, else not listed."""
    states = states or {}
    out, added = [], [c for c in changes if c.kind == "added" and c.asset.kind in _MOVABLE]
    used: set[int] = set()
    for c in changes:
        if c.kind != "removed" or c.asset.kind not in _MOVABLE or not c.asset.name:
            continue
        match = next((n for n, a in enumerate(added) if n not in used
                      and (a.asset.context, a.asset.name, a.asset.model)
                      == (c.asset.context, c.asset.name, c.asset.model)), None)
        if match is not None:
            used.add(match)
            new = added[match].asset
            same_system = (c.asset.galaxy, c.asset.address) == (new.galaxy, new.address)
            if c.asset.kind == "base" and same_system:
                if states.get(id(c.asset)) != states.get(id(new)):
                    out.append(Change("changed", new, c.asset))
                else:
                    out.append(Change("same", new, c.asset))     # taken out below
                continue
            out.append(Change("moved", new, c.asset))
    gone = {id(c.before) for c in out}
    came = {id(added[n].asset) for n in used}
    kept = [c for c in changes if not (c.kind == "removed" and id(c.asset) in gone)
            and not (c.kind == "added" and id(c.asset) in came)]
    return kept + [c for c in out if c.kind != "same"]


def _key(name: str) -> str:
    """The save's key of a readable field name (the core hashes it)."""
    return next(iter(json.loads(api.dumps_named({name: 0}))))


#: The kinds whose key holds their place: one found again elsewhere has moved.
_MOVABLE = frozenset({"location", "base"})
#: The fields never said: what play moves by itself (the core's VOLATILE: places, trust, moods,
#: times...), as it never makes an asset count as changed; and the owner's block (ownership
#: data, hidden as in the raw view: its time stamps move on every save).
_MOVES = frozenset(json.loads(api.dumps_named({n: 0 for n in (*api.ASSET_VOLATILE, "Owner")})))
#: A field's words where the save's own name says little.
_FRIENDLY = {"Objects": "parts", "Store": "inventory", "Inventory_TechOnly": "technology",
             "Inventory_Cargo": "unused cargo",
             "FreighterInventory_Cargo": "unused freighter cargo"}
#: The kinds kept in numbered slots: "slot N" says which.
_SLOTTED = frozenset({"ship", "corvette", "multitool", "frigate", "pilot", "companion", "egg"})
#: Fields said before "and N more".
SAID = 4
_MISSING = object()


def what(change: Change, older_root: dict | None = None, newer_root: dict | None = None, *,
         names: Callable[[str], str | None] | None = None) -> str:
    """What happened to ``change``'s asset, in a few words (the 'What changed' column, for every
    line, 'added' ones too):

    - added or removed: what it is (its slot, class, parts, expeditions, rank, biome);
    - moved: to another system, or within its system;
    - changed: the fields that differ between the two versions ``older_root`` and
      ``newer_root`` (decoded saves), a short value's before and after; nothing when they were
      not read. ``names`` gives a save key's readable name (the game data's ``save.keys``)."""
    a = change.asset
    if change.kind == "moved":
        old = change.before
        if old is not None and (old.galaxy, old.address) == (a.galaxy, a.address):
            return "within its system"
        if old is not None and old.galaxy == a.galaxy and _system(old.address) is not None \
                and _system(old.address) == _system(a.address):
            return "to another planet of its system"
        return "to another system"
    if change.kind in ("added", "removed"):
        return _what_it_is(change.before if change.kind == "removed" and change.before else a)
    if change.kind != "changed" or older_root is None or newer_root is None \
            or change.before is None:
        return ""
    before, after = _node(older_root, change.before.where), _node(newer_root, a.where)
    if before is _MISSING or after is _MISSING:
        return ""
    return _changed_words(before, after, names)


#: The planet's bits of an address (the core's portal_address: planet, system, galaxy, Y, Z, X
#: from the top).
_PLANET = 0xF << 52


def _system(address: object) -> int | None:
    """``address`` (the hex the core gives) without its planet: the system it is in."""
    try:
        return int(str(address), 16) & ~_PLANET
    except ValueError:
        return None


def _what_it_is(a: api.Asset) -> str:
    facts = a.facts if isinstance(a.facts, dict) else {}
    parts = []
    if a.kind in _SLOTTED and isinstance(a.index, int):
        parts.append(f"slot {a.index + 1}")
    if a.cls:
        parts.append(f"class {a.cls}")
    counted = {"corvette": ("layout_parts", "{:,} parts"), "base": ("parts", "{:,} parts"),
               "frigate": ("expeditions", "{:,} expeditions"), "pilot": ("rank", "rank {}")}
    field, form = counted.get(a.kind, (None, None))
    value = facts.get(field) if field else None
    if isinstance(value, int) and not isinstance(value, bool) and value:
        parts.append(form.format(value))
    if a.kind in ("companion", "egg") and isinstance(facts.get("biome"), str):
        parts.append(facts["biome"])
    if a.kind == "location" and facts.get("favourite") is True:
        parts.append("a favourite")
    return ", ".join(parts)


def _node(root: object, where: tuple) -> object:
    node = root
    for step in where:
        if isinstance(node, list) and isinstance(step, int):
            if not 0 <= step < len(node):
                return _MISSING
            node = node[step]
        else:
            got = api.get(node, step)
            if got is None and not (isinstance(node, dict) and _key(str(step)) in node):
                return _MISSING
            node = got
    return node


def _diff(a: object, b: object, path: tuple = ()) -> list[tuple[tuple, object, object]]:
    """Every leaf that differs: (path of save keys and indexes, before, after)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out: list = []
        for k in dict.fromkeys([*a, *b]):
            if k in _MOVES:
                continue
            out += _diff(a.get(k, _MISSING), b.get(k, _MISSING), path + (k,))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, path + (i,))
        return out
    return [] if a == b else [(path, a, b)]


def _words(name: str) -> str:
    """``CustomSpeciesName`` -> ``custom species name``."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("_", " ").lower()


def _short(value: object) -> str | None:
    """A value short enough to say; None for one that is not (a list, an object)."""
    if value is _MISSING or value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, str):
        text = value.lstrip("^") or "none"
        return text if len(text) <= 24 else text[:23] + "…"
    return None


def _common_words(names: list[str]) -> list[str]:
    """The words every one of ``names`` starts with."""
    split = [n.split() for n in names]
    out = []
    for words in zip(*split):
        if len(set(words)) != 1:
            break
        out.append(words[0])
    return out


def _changed_words(before: object, after: object, names) -> str:
    groups: dict = {}
    for path, x, y in _diff(before, after):
        groups.setdefault(path[0] if path else "", []).append((path, x, y))
    parts, new = [], []
    for field, found in groups.items():
        shown = (names(field) if names and isinstance(field, str) else None) or str(field)
        shown = shown.split(" / ")[0]
        word = _FRIENDLY.get(shown) or (_words(shown) if field != "" else "its value")
        if all(len(p) == 1 and x is _MISSING for p, x, _y in found):
            new.append(word)                # a field the older version did not have at all
            continue
        (path, x, y), single = found[0], len(found) == 1
        sx, sy = _short(x), _short(y)
        entries = {p[:next(i for i, s in enumerate(p) if isinstance(s, int)) + 1]
                   for p, _x, _y in found if any(isinstance(s, int) for s in p)}
        if single and len(path) <= 1 and sx is not None and sy is not None:
            parts.append(f"{word}: {sx} → {sy}")
        elif single and isinstance(x, list) and isinstance(y, list):
            parts.append(f"{word}: {len(x):,} → {len(y):,}")       # it grew or shrank
        elif entries:
            parts.append(f"{word} ({len(entries):,} changed)")      # entries of a list
        else:
            parts.append(word)
    said = "; ".join(parts[:SAID]) + (f", and {len(parts) - SAID} more" if len(parts) > SAID
                                      else "")
    if new:     # a game update gave it fields it never had (2026-11-20: every companion and egg
        # its pet battle fields): said once, not field by field
        common = _common_words(new) if len(new) > 1 else []
        if common:                          # "8 new pet battler fields the game added"
            tail = f"{len(new)} new {' '.join(common)} fields the game added"
        else:
            named = ", ".join(new[:2]) + (", ..." if len(new) > 2 else "")
            tail = f"{len(new)} new field{'s' if len(new) != 1 else ''} the game added ({named})"
        said = f"{said}; {tail}" if said else tail
    return said


def item_totals(facts: Facts) -> Counter:
    """How much of each item a version holds, over every inventory (technology counted by
    slots, not by charge)."""
    totals: Counter = Counter()
    for (_ctx, _owner, _index, _field, _number, item, kind, amount, _most, _x, _y) in facts.stacks:
        if not item:
            continue
        if kind == "Technology" or not isinstance(amount, (int, float)) or amount < 0:
            totals[(item, kind)] += 1
        else:
            totals[(item, kind)] += amount
    return totals


def item_changes(older: Facts, newer: Facts) -> list[tuple[str, str | None, float, float]]:
    """(item, kind, before, after) for each item whose total changed, the biggest change first."""
    a, b = item_totals(older), item_totals(newer)
    rows = [(item, kind, a.get((item, kind), 0), b.get((item, kind), 0))
            for item, kind in set(a) | set(b) if a.get((item, kind), 0) != b.get((item, kind), 0)]
    return sorted(rows, key=lambda r: (-abs(r[3] - r[2]), r[0]))
