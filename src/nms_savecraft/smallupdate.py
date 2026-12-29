"""Small updates: only what changed between two releases, instead of the whole zip.

A release may carry an *update kit*, ``NMSSavecraft-0.1.2-to-0.1.3-windows.update``: the list
of every file of the new version (path, SHA-256, size) and the content the version before it
did not have. Most of a release is game pictures and icons that hardly ever change, so a kit
is usually a few megabytes where the zip is 160.

:func:`plan` works out, from GitHub's list of releases, which kits lead from this version to
the new one; each kit's name says which two versions it joins, so that list is all it needs.
:func:`build` downloads them and puts the new version together in a temp folder, from the
installed files and the kits' content. Files are matched by content (SHA-256), never by name:
a new game version moves all the pictures to another folder without changing them. The newest
kit's list alone says what the new version holds, so several kits need no version in between
to be put together: every file is either installed or in one of the kits.

Each kit is checked against the SHA-256 GitHub gives for it, and every file against the list.
A kit for Linux also lists which files are programs and
the links between files. The install folder is only read. Whatever goes wrong here, ``updates.prepare`` downloads the
whole release instead.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import updates

FORMAT = 1
MANIFEST = "manifest.json"
#: Kits that add up to more than this are not worth it: the whole zip is downloaded.
MAX_TOTAL = 50 * 1024 * 1024
#: A list longer than this is not one of ours (a release's is under 1 MB).
_MAX_MANIFEST = 32 * 1024 * 1024
_CHUNK = 1 << 20

#: Not a ``.zip``, though it is one inside: 0.1.0 and 0.1.1 install the release's first .zip.
_NAME = re.compile(r"^NMSSavecraft-(\d+\.\d+\.\d+)-to-(\d+\.\d+\.\d+)-([a-z0-9_-]+)\.update$")
_DIGEST = re.compile(r"^sha256:([0-9a-f]{64})$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Kit:
    """One update kit on GitHub: from one release to the next."""

    old: str
    new: str
    url: str
    name: str
    size: int
    sha256: str


def kit_name(old: str, new: str, platform: str = "windows") -> str:
    return f"NMSSavecraft-{old}-to-{new}-{platform}.update"


# --- which kits ---------------------------------------------------------------


def _kit_of(item: dict) -> Kit | None:
    """The kit a release carries for this platform, if it is one that can be checked."""
    platform = updates.platform_key()
    for asset in item.get("assets") or ():
        if not isinstance(asset, dict):
            continue
        name, url = asset.get("name"), asset.get("browser_download_url")
        match = _NAME.match(name) if isinstance(name, str) else None
        if not match or match.group(3) != platform:
            continue
        digest = asset.get("digest")
        digest = _DIGEST.match(digest) if isinstance(digest, str) else None
        size = asset.get("size")
        if digest and isinstance(size, int) and size > 0 and isinstance(url, str) \
                and updates.is_trusted_url(url):
            return Kit(match.group(1), match.group(2), url, name, size, digest.group(1))
    return None


def close_enough(current: str, target: str) -> bool:
    """Whether two versions are near enough for kits: the same major version, and at most one
    minor version apart."""
    a, b = updates.parse_version(current), updates.parse_version(target)
    return len(a) == len(b) == 3 and a < b and a[0] == b[0] and b[1] - a[1] <= 1


def plan(payload, current: str, target: str) -> tuple[Kit, ...]:
    """The kits that lead from ``current`` to ``target``, in order; none when the whole zip is
    the way: versions too far apart, a release on the way without a kit, or too much to
    download. ``payload``: GitHub's list of releases."""
    if not isinstance(payload, list) or not close_enough(current, target):
        return ()
    kits: dict[tuple[int, ...], Kit] = {}
    for item in payload:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease") \
                or not updates.is_app_tag(item.get("tag_name")):
            continue
        kit = _kit_of(item)
        version = updates.parse_version(item["tag_name"])
        if kit and updates.parse_version(kit.new) == version:
            kits[version] = kit
    start, at = updates.parse_version(current), updates.parse_version(target)
    chain: list[Kit] = []
    while at != start:                      # back from the new version, one kit at a time
        kit = kits.get(at)
        before = updates.parse_version(kit.old) if kit else at
        if kit is None or not start <= before < at:
            return ()
        chain.append(kit)
        at = before
    return tuple(reversed(chain)) if sum(k.size for k in chain) <= MAX_TOTAL else ()


# --- putting the new version together -------------------------------------------


@dataclass(frozen=True)
class _File:
    path: str
    sha256: str
    size: int


#: Names Windows takes for a device whatever follows them (CON, NUL.txt, COM1...).
_DEVICES = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)")


def safe(path) -> bool:
    """A plain relative path: nothing that could write outside the folder, or name a stream
    or a device."""
    if not isinstance(path, str) or not path or re.search(r'[\\:*?"<>|\x00-\x1f]', path):
        return False
    return all(part not in ("", ".", "..") and part == part.rstrip(". ")
               and not _DEVICES.match(part) for part in path.split("/"))


def link_stays_inside(path: str, target, links=frozenset()) -> bool:
    """Whether a link at ``path`` leads to somewhere in the kit, by its text alone: never
    through another of the kit's ``links`` (one link through another could lead out)."""
    if not isinstance(target, str) or not target or target.startswith("/") or "\0" in target:
        return False
    at = path.split("/")[:-1]
    parts = [p for p in target.split("/") if p not in ("", ".")]
    for n, part in enumerate(parts):
        if part == "..":
            if not at:
                return False
            at.pop()
        else:
            at.append(part)
            if n < len(parts) - 1 and "/".join(at) in links:
                return False                # it goes on through another link
    return True


@dataclass(frozen=True)
class _List:
    """What the new version holds."""

    files: list[_File]
    programs: list[str]
    links: list[tuple[str, str]]


def _read_manifest(archive: zipfile.ZipFile, kit: Kit) -> _List:
    info = archive.getinfo(MANIFEST)
    if info.file_size > _MAX_MANIFEST:
        raise updates.UpdateInstallError("the update kit's file list is too long")
    data = json.loads(archive.read(info).decode("utf-8"))
    if data.get("format") != FORMAT or data.get("platform") != updates.platform_key() \
            or data.get("from") != kit.old or data.get("version") != kit.new:
        raise updates.UpdateInstallError(f"{kit.name} is not the kit its name says")
    files = [_File(*entry) for entry in data["files"]]
    windows = data["platform"] == "windows"
    # Windows' and a Mac's disks take two names that differ only in case for one file
    fold = windows or data["platform"].startswith("macos")
    seen = set()
    for f in files:
        key = f.path.lower() if fold and isinstance(f.path, str) else f.path
        if not safe(f.path) or not isinstance(f.sha256, str) or not _SHA256.match(f.sha256) \
                or not isinstance(f.size, int) or f.size < 0 or key in seen:
            raise updates.UpdateInstallError(f"{kit.name} lists a file it should not: {f.path}")
        seen.add(key)
    programs = list(data.get("programs") or ())
    links = [(path, target) for path, target in data.get("links") or ()]
    named = frozenset(path for path, _target in links)
    for path, target in links:
        # nothing may be under a link: a file there would be written to where it leads
        if windows or not safe(path) or path in seen \
                or not link_stays_inside(path, target, named - {path}):
            raise updates.UpdateInstallError(f"{kit.name} lists a link it should not: {path}")
        seen.add(path)
    linked = {path for path, _ in links}
    for path in seen:
        parts = path.split("/")
        if any("/".join(parts[:n]) in linked for n in range(1, len(parts))):
            raise updates.UpdateInstallError(f"{kit.name} lists a file under a link: {path}")
    if not set(programs) <= {f.path for f in files}:
        raise updates.UpdateInstallError(f"{kit.name} lists a program it does not have")
    return _List(files, programs, links)


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _installed(install_dir: Path, files: list[_File], stage=None) -> dict[str, Path]:
    """The installed files whose content the new version holds, by SHA-256. Only files of a
    size it needs are read, and only in folders a kit has: the install folder may hold the
    user's own. ``stage(done, total)`` counts the files read."""
    sizes = {f.size for f in files}
    wanted = {f.sha256 for f in files}
    folders = {f.path.split("/")[0].lower() for f in files if "/" in f.path}
    candidates: list[Path] = []
    for where, dirs, names in os.walk(install_dir):
        if Path(where) == install_dir:
            dirs[:] = [d for d in dirs if d.lower() in folders]
        for name in names:
            path = Path(where) / name
            try:
                if path.stat().st_size in sizes:
                    candidates.append(path)
            except OSError:
                continue                    # not readable: as if it were not there
    found: dict[str, Path] = {}
    for n, path in enumerate(candidates):
        if stage and n % 25 == 0:
            stage(n, len(candidates))
        try:
            digest = _hash(path)
        except OSError:
            continue
        if digest in wanted:
            found.setdefault(digest, path)
    return found


def _put(source, dest: Path, want: _File) -> None:
    """Write ``source`` to ``dest``, checking what is written: exactly the file listed."""
    digest, left = hashlib.sha256(), want.size
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as out:
        while chunk := source.read(min(_CHUNK, left + 1)):
            left -= len(chunk)
            if left < 0:
                break
            digest.update(chunk)
            out.write(chunk)
    if left or digest.hexdigest() != want.sha256:
        raise updates.UpdateInstallError(f"{want.path} is not the file the new version has")


def build(kits: tuple[Kit, ...], install_dir: Path, work: Path, progress=None,
          stage=None) -> Path:
    """Download ``kits`` and put the new version together in ``work``; its app folder. Raises
    on anything missing or different from the newest kit's list. ``stage(step, done, total)``
    says what happens after a download (``updates.STEP_*``; total 0: not counted)."""
    def step(name: str, done: int = 0, all_: int = 0) -> None:
        if stage:
            stage(name, done, all_)
    install_dir, work = Path(install_dir), Path(work)
    app_dir = work / "unpacked" / updates.APP_FOLDER
    total, before = sum(k.size for k in kits), 0
    new = _List([], [], [])
    missing: set[str] = set()
    have: dict[str, Path] = {}
    archives: list[zipfile.ZipFile] = []
    inside: dict[str, tuple[zipfile.ZipFile, str]] = {}
    try:
        # the newest first: its list says what is needed, and the older ones are downloaded
        # only for what is still missing
        for n, kit in enumerate(reversed(kits)):
            def report(done: int, _total: int, start: int = before) -> None:
                if progress:
                    progress(start + done, total)
            path = updates.download(kit.url, work / f"kit{n}.update", progress=report)
            before += kit.size
            step(updates.STEP_CHECK_DOWNLOAD)
            if path.stat().st_size != kit.size or _hash(path) != kit.sha256:
                raise updates.UpdateInstallError(f"{kit.name} did not arrive as GitHub has it")
            archive = zipfile.ZipFile(path)
            archives.append(archive)
            if n == 0:
                new = _read_manifest(archive, kit)
                have = _installed(install_dir, new.files,
                                  lambda d, t: step(updates.STEP_INSTALLED, d, t))
                missing = {f.sha256 for f in new.files} - set(have)
            for name in archive.namelist():
                digest = name.removeprefix("files/")
                if digest in missing:
                    inside[digest] = (archive, name)
                    missing.discard(digest)
            if not missing:
                break
        if missing:
            raise updates.UpdateInstallError(f"{len(missing)} files of the new version are "
                                             "neither installed nor in the update kits")
        for n, f in enumerate(new.files):
            if n % 25 == 0:
                step(updates.STEP_ASSEMBLE, n, len(new.files))
            dest = app_dir.joinpath(*PurePosixPath(f.path).parts)
            if f.sha256 in inside:
                archive, name = inside[f.sha256]
                with archive.open(name) as source:
                    _put(source, dest, f)
            else:
                with have[f.sha256].open("rb") as source:
                    _put(source, dest, f)
        for path in new.programs:
            (app_dir / path).chmod(0o755)
        for path, target in new.links:
            (app_dir / path).parent.mkdir(parents=True, exist_ok=True)
            (app_dir / path).symlink_to(target)
    finally:
        for archive in archives:
            archive.close()
    if not (app_dir / updates.LAUNCHER).is_file():
        raise updates.UpdateInstallError(f"the update kit has no {updates.LAUNCHER}")
    return app_dir
