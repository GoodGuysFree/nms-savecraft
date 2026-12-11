"""Copy the game data Savecraft reads into the portable kit (the app is
self-contained; it carries the pieces of game data it needs, not the whole export).

From the game-data export (``sets/<build>/set.json``, ``tables/``, ``icons/128/``) it keeps:

- every set's ``set.json``, so Savecraft knows which game version wrote each save, but the
  tables of the newest set only (an older set's ``tables`` is left empty);
- of the newest set, every table but the ones Savecraft never reads (:data:`SKIP`);
- the 128 px icons those tables name (``icon``, and a portal glyph's tablet, ``alt_icon``),
  and no others;
- the newest set's asset pictures (``pictures/<set>/``), whole, when the export has them.

Run by ``build_portable.ps1``; standard library only::

    python packaging/bundle_gamedata.py <export folder> <kit>/_runtime/app/nms_savecraft/nmsdata
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

#: Tables of the newest set Savecraft does not read (big, and of no use to it).
SKIP = ("assets.base_objects", "changes")
#: The game's text in these languages only (English only, to save space).
LANGUAGES = ("english",)
ICONS = Path("icons") / "128"
#: The keys that name an icon Savecraft shows (``alt_icon``: a portal glyph's tablet, per the
#: game-data export; its ``locked_icon`` is not shown).
ICON_KEYS = ("icon", "alt_icon")
#: The asset pictures, one folder per set (index.json, descriptors.json, *.parts).
PICTURES = Path("pictures")


def _sets(source: Path) -> list[tuple[int, Path, dict]]:
    out = []
    for path in sorted(source.glob("sets/*/set.json")):
        info = json.loads(path.read_text(encoding="utf-8"))
        build = str(info.get("set", path.parent.name))
        out.append((int(build) if build.isdigit() else 0, path, info))
    return sorted(out, key=lambda s: s[0])


def _icons(node: object, found: set) -> set:
    """Every icon id a table names (``"icon": "<id>"``, :data:`ICON_KEYS`, anywhere in a
    record)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ICON_KEYS and isinstance(value, str) and value:
                found.add(value)
            else:
                _icons(value, found)
    elif isinstance(node, list):
        for value in node:
            _icons(value, found)
    return found


def bundle(source: str | Path, out: str | Path) -> dict:
    """Write the trimmed game data from ``source`` into ``out`` (made anew). Returns what was
    kept: the set, its release, the tables and the icons."""
    source, out = Path(source), Path(out)
    every = _sets(source)
    known = [s for s in every if (s[2].get("game") or {}).get("base_versions")]
    if not known:
        raise SystemExit(f"no game-data set with save versions in {source}")
    if every[-1] is not known[-1]:      # the kit's newest set would have no tables: no edits
        raise SystemExit(f"the newest game-data set ({every[-1][1].parent.name}) says no save "
                         f"versions; Savecraft would change no save with it. Re-export it.")
    if out.exists():
        shutil.rmtree(out)
    newest = known[-1]
    icons: set = set()
    tables = 0
    for _n, path, info in _sets(source):
        keep = dict(info)
        if path == newest[1]:
            kept = {}
            for name, table in (info.get("tables") or {}).items():
                if name in SKIP or name.split(".")[0] in SKIP:
                    continue
                if name.startswith("text.") and name.removeprefix("text.") not in LANGUAGES:
                    continue
                for shard in table.get("shards", []):
                    target = out / shard
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source / shard, target)
                    _icons(json.loads((source / shard).read_text(encoding="utf-8")), icons)
                kept[name] = table
                tables += 1
            keep["tables"] = kept
        else:
            keep["tables"] = {}         # its version only: which game wrote a save
        target = out / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
    copied = 0
    (out / ICONS).mkdir(parents=True, exist_ok=True)
    for icon in sorted(icons):
        png = source / ICONS / f"{icon}.png"
        if png.is_file():
            shutil.copyfile(png, out / ICONS / png.name)
            copied += 1
    game = newest[2].get("game") or {}
    build = str(newest[2].get("set", newest[1].parent.name))
    # the asset pictures of the newest set, whole, as the game-data export has them
    pictures = 0
    there = source / PICTURES / build
    if there.is_dir():
        shutil.copytree(there, out / PICTURES / build)
        pictures = sum(1 for p in (out / PICTURES / build).rglob("*") if p.is_file())
    report = {"set": build, "release": str(game.get("release", "")), "tables": tables,
              "icons": copied, "pictures": pictures}
    (out / "BUNDLED.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: bundle_gamedata.py <export folder> <out folder>")
    done = bundle(sys.argv[1], sys.argv[2])
    print(f"{done['release']} (set {done['set']}): {done['tables']} tables, {done['icons']} icons, "
          f"{done['pictures']} picture files")
