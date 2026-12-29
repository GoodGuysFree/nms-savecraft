"""Make the small update kit between two releases' Windows zips, or Linux archives
(nms_savecraft.smallupdate).

    python packaging/build_update_kit.py <old kit> <new kit> [--out dist]

Writes ``NMSSavecraft-<old>-to-<new>-<platform>.update``: the new kit's file list, and the files
whose content the old kit does not have. Made from the two archives, not from kit folders, so
it describes exactly what was released (and two Linux files whose names differ only by case stay
two). Both must match the ``.sha256`` beside them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from nms_savecraft import smallupdate, updates  # noqa: E402

_KIT = re.compile(r"^NMSSavecraft-(\d+\.\d+\.\d+)-(?:(windows)\.zip"
                  r"|(linux-x86_64|macos-arm64)\.tar\.gz)$")


def _version(path: Path) -> tuple[str, str]:
    """(version, platform) of a kit."""
    match = _KIT.match(path.name)
    if not match:
        raise ValueError(f"{path.name} is no Windows, Linux or macOS kit")
    sums = path.with_name(path.name + ".sha256").read_text(encoding="utf-8").split()
    if sums[0].lower() != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError(f"{path.name} does not match its .sha256")
    return match.group(1), match.group(2) or match.group(3)


def _contents(path: Path):
    """(path in the kit, content, whether it is a program, link target) of every file and link
    of a kit."""
    if path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                name = member.name.partition("/")[2]
                if member.issym():
                    yield name, b"", False, member.linkname
                elif member.isfile():
                    yield name, archive.extractfile(member).read(), bool(member.mode & 0o100), ""
                elif not member.isdir():
                    raise ValueError(f"neither a file nor a symbolic link: {member.name}")
    else:
        with zipfile.ZipFile(path) as archive:
            for name, data in _files(archive):
                yield name, data, False, ""


def _files(archive: zipfile.ZipFile):
    """(path in the kit, content) of every file of a release zip."""
    for info in archive.infolist():
        if info.is_dir():
            continue
        top, _, path = info.filename.replace("\\", "/").partition("/")
        if top != updates.APP_FOLDER or not path:
            raise ValueError(f"not under {updates.APP_FOLDER}: {info.filename}")
        yield path, archive.read(info)


def make(old_zip: Path, new_zip: Path, out_dir: Path) -> Path:
    (old, platform), (new, also) = _version(old_zip), _version(new_zip)
    if platform != also:
        raise ValueError(f"{old_zip.name} and {new_zip.name} are for different systems")
    if not updates.is_newer(new, old):
        raise ValueError(f"{new} is not newer than {old}")
    known = {hashlib.sha256(data).hexdigest()
             for _, data, _, link in _contents(old_zip) if not link}
    out = Path(out_dir) / smallupdate.kit_name(old, new, platform)
    files, programs, links = [], [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as kit:
        for path, data, program, link in _contents(new_zip):
            if not smallupdate.safe(path) or \
                    (link and not smallupdate.link_stays_inside(path, link)):
                raise ValueError(f"an updater would refuse this path: {path}")
            if link:
                links.append([path, link])
                continue
            if program:
                programs.append(path)
            digest = hashlib.sha256(data).hexdigest()
            files.append([path, digest, len(data)])
            if digest not in known:
                known.add(digest)
                kit.writestr(f"files/{digest}", data)
        kit.writestr(smallupdate.MANIFEST, json.dumps(
            {"format": smallupdate.FORMAT, "platform": platform, "from": old,
             "version": new, "files": sorted(files), "programs": sorted(programs),
             "links": sorted(links)}, separators=(",", ":"), ensure_ascii=False))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8",
                                                   newline="\n")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--out", type=Path, default=Path("dist"))
    args = ap.parse_args()
    out = make(args.old, args.new, args.out)
    print(f"{out} ({out.stat().st_size / 1_048_576:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
