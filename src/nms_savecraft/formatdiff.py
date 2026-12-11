"""What changed in the save format between two game versions (the exact
differences, so older saves can be edited with a warning). No Tk here.

A save's *shape* is the set of its field paths (readable names where the game data names
them, every list element folded to ``[]``) with each one's JSON type; values are never kept.
Two versions of one playthrough, the last of the older game version and the first of the
newer one, show what the update added, took away or retyped; over many playthroughs, a
change seen in every pair is the game's, one seen in a few is how those saves were played.

Run on the vault (read only)::

    python -m nms_savecraft.formatdiff 4233 4234 [--data <nmsdata folder>]
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from nms_save_vault.core import api

#: How many elements of one list are looked at (lists of bases hold thousands of objects).
SAMPLE = 40
_TYPES = {dict: "object", list: "list", str: "text", bool: "bool", int: "number",
          float: "number", type(None): "null"}


def shape(root: object, names: Mapping[str, str] | None = None) -> dict[str, str]:
    """``root``'s field paths and their types: ``{"BaseContext.PlayerStateData.Units":
    "number", ...}``; a list's elements share one path ending in ``[]``."""
    names = names or {}
    types: dict[str, set] = {}

    def walk(node: object, path: str) -> None:
        if path:
            types.setdefault(path, set()).add(_TYPES.get(type(node), type(node).__name__))
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{names.get(k, k)}" if path else names.get(k, k))
        elif isinstance(node, list):
            for v in node[:SAMPLE]:
                walk(v, f"{path}[]")

    walk(root, "")
    # a field that is sometimes null has the type it has otherwise
    return {p: "|".join(sorted(t - {"null"})) or "null" for p, t in types.items()}


@dataclass(frozen=True)
class Diff:
    added: dict[str, str]           # path -> its type in the newer version
    removed: dict[str, str]         # path -> its type in the older version
    retyped: dict[str, tuple[str, str]]


def diff(older: Mapping[str, str], newer: Mapping[str, str]) -> Diff:
    """What ``newer``'s shape has that ``older``'s has not, and the other way round."""
    added = {p: t for p, t in newer.items() if p not in older}
    removed = {p: t for p, t in older.items() if p not in newer}
    retyped = {p: (older[p], newer[p]) for p in older.keys() & newer.keys()
               if older[p] != newer[p] and "null" not in (older[p], newer[p])}
    return Diff(added, removed, retyped)


def _parents_only(paths: Iterable[str]) -> list[str]:
    """The paths whose parent is not in the set too (a new object counts once)."""
    keep = sorted(set(paths))
    out = []
    for p in keep:
        if not any(p.startswith(q + ".") or p.startswith(q + "[]") for q in out):
            out.append(p)
    return out


def report(diffs: list[Diff], older: int, newer: int) -> str:
    """A Markdown report over every pair: each change and in how many of the pairs it shows."""
    n = len(diffs)
    lines = [f"# Save format: game base version {older} to {newer}", "",
             f"From {n} playthrough{'s' if n != 1 else ''} in the vault: the last save of "
             f"version {older} against the first of version {newer}. Field paths only; no "
             f"values. A change seen in every pair is the update's; one seen in a few is "
             f"how those saves were played.", ""]
    for title, pick in (("Added", lambda d: d.added), ("Removed", lambda d: d.removed)):
        counts: Counter = Counter()
        kinds: dict[str, str] = {}
        for d in diffs:
            for p in _parents_only(pick(d)):
                counts[p] += 1
                kinds[p] = pick(d)[p]
        lines += [f"## {title}", ""]
        if not counts:
            lines += ["Nothing.", ""]
            continue
        lines += ["| Field | Type | Pairs |", "|---|---|---|"]
        for p, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"| `{p}` | {kinds[p]} | {c} of {n} |")
        lines.append("")
    retyped: Counter = Counter()
    how: dict[str, tuple[str, str]] = {}
    for d in diffs:
        for p, t in d.retyped.items():
            retyped[p] += 1
            how[p] = t
    lines += ["## Retyped", ""]
    if not retyped:
        lines += ["Nothing.", ""]
    else:
        lines += ["| Field | Was | Is | Pairs |", "|---|---|---|---|"]
        for p, c in sorted(retyped.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"| `{p}` | {how[p][0]} | {how[p][1]} | {c} of {n} |")
        lines.append("")
    return "\n".join(lines)


def pairs_in_vault(reader, older: int, newer: int) -> list[tuple[object, object]]:
    """(entry, member) pairs: per playthrough, its last member of game base version
    ``older`` and its first of ``newer``, by when the game saved them."""
    by_pid: dict[str, dict[int, list]] = {}
    for entry in reader.entries():
        for m in entry.members:
            if m.valid and m.pid and m.base_version in (older, newer):
                by_pid.setdefault(m.pid, {}).setdefault(m.base_version, []).append((entry, m))
    out = []
    for versions in by_pid.values():
        if older in versions and newer in versions:
            last = max(versions[older], key=lambda em: em[1].meta_ts)
            first = min(versions[newer], key=lambda em: em[1].meta_ts)
            out.append((last, first))
    return out


def _decode(reader, entry, member) -> dict:
    data = reader.read_file(entry.id, member.data)
    return api.decode_save(data, bare_size_hint=member.size_decompressed or None).root


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What changed in the save format between two "
                                             "game base versions, from the vault (read only).")
    ap.add_argument("older", type=int)
    ap.add_argument("newer", type=int)
    ap.add_argument("--data", help="an nmsdata folder, for readable field names")
    ap.add_argument("--vault", help="the vault (default: NMS Save Vault's)")
    args = ap.parse_args(argv)
    names: dict[str, str] = {}
    if args.data:
        from . import gamedata, share
        known = gamedata.sets(args.data)
        if known:
            names = share.readable_names(gamedata.GameData(args.data, known[-1].build))
    reader = api.open_vault(args.vault, live_roots=())
    diffs = []
    for (e0, m0), (e1, m1) in pairs_in_vault(reader, args.older, args.newer):
        diffs.append(diff(shape(_decode(reader, e0, m0), names),
                          shape(_decode(reader, e1, m1), names)))
    sys.stdout.write(report(diffs, args.older, args.newer) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
