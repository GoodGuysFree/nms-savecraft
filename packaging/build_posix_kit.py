"""Assemble the portable Linux and macOS kits of NMS Savecraft.

Output, next to the Windows kit:
    dist/NMSSavecraft-<version>-linux-x86_64.tar.gz   the folder NMSSavecraft-<version>/
    dist/NMSSavecraft-<version>-macos-arm64.tar.gz    the same, with NMSSavecraft.app in it
    and beside each a ``.sha256`` file: "<sha256>  <name>"

Each kit is the Windows kit's ``_runtime/app`` folder (the same Savecraft, NMS Save Vault core
and game data, so every kit carries the same thing) without the Windows-only LZ4 library (the
core reads saves without it), a Python with Tk 8.6 for that system (python-build-standalone,
the one NMS Save Vault's kits ship, checked against its published SHA-256), and a shell
launcher. The macOS kit also has a double-clickable NMSSavecraft.app: a thin bundle whose
launcher runs the same runtime, so the kit carries one interpreter.

Both are .tar.gz: the runtime goes tar to tar, never written to disk, so its modes and symbolic
links survive a build on Windows (as NMS Save Vault's packaging/build_posix_kit.py does it), and
the Finder opens a .tar.gz with a double-click.

Run after build_portable.ps1, from the repo:
    uv run python packaging/build_posix_kit.py [linux | macos | all] [--kit <Windows kit folder>]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
#: The interpreter, as NMS Save Vault's kits pin it: the 3.12 series against Tcl/Tk 8.6.
PYTHON_VERSION = "3.12.12"
PBS_RELEASE = "20251217"
PBS_BASE = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PBS_RELEASE}"
#: The runtimes' SHA-256, pinned here from python-build-standalone's published SHA256SUMS
#: (a list fetched on the first download is not trusted as it came). A new
#: PBS_RELEASE or Python needs its two lines here.
RUNTIME_SHA256 = {
    "cpython-3.12.12+20251217-aarch64-apple-darwin-install_only_stripped.tar.gz":
        "341f9fa5d92a019475ac88a90b5a06746245848d3852ed8609751cd2bb8d2b3b",
    "cpython-3.12.12+20251217-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz":
        "9f5474351378aeca746ee8a2ff3b187edec71d791ef92827eca14ab5b0e15441",
}
#: Where a runtime downloaded before is kept: NMS Save Vault's cache first (beside this repo).
CACHES = (ROOT.parent / "NMSVault" / "build" / "runtime-cache", ROOT / "build" / "runtime-cache")
#: Proof that the runtime can draw the window, and with Tk 8.6, the one the app runs on.
TK_EVIDENCE = ("_tkinter", "libtk8.6", "libtcl8.6", "lib/tk8.6/", "lib/tcl8.6/")
#: What of the Windows kit's app folder stays out: the Windows-only LZ4 library, byte code.
LEFT_OUT = ("lz4", "__pycache__")
KIT = "NMSSavecraft"
BUNDLE_ID = "com.goodguysfree.nmssavecraft"
#: Said wherever the macOS kit is offered: nobody has run it on a Mac yet.
ISSUES = "https://github.com/GoodGuysFree/nms-savecraft/issues"


class Target(NamedTuple):
    key: str        # linux, macos
    title: str      # as the README names the system
    triple: str     # python-build-standalone's
    arch: str       # in the kit's name
    bundle: bool    # a double-clickable .app as well (macOS)

    @property
    def runtime(self) -> str:
        return f"cpython-{PYTHON_VERSION}+{PBS_RELEASE}-{self.triple}-install_only_stripped.tar.gz"

    def kit_name(self, version: str) -> str:
        return f"{KIT}-{version}-{self.key}-{self.arch}.tar.gz"


TARGETS = {
    "linux": Target("linux", "Linux", "x86_64-unknown-linux-gnu", "x86_64", bundle=False),
    "macos": Target("macos", "macOS", "aarch64-apple-darwin", "arm64", bundle=True),
}

LAUNCHER = """\
#!/bin/sh
# NMS Savecraft launcher. Keep it with the _runtime folder beside it: the interpreter and the
# app both live in there.
set -eu
self=$0
[ -L "$self" ] && self=$(readlink -f -- "$self")
here=$(CDPATH= cd -- "$(dirname -- "$self")"{up} && pwd -P)
# an update cut short (the computer stopped half-way): the old version back in place
if ! [ -e "$here/_runtime" ] && [ -d "$here/.update/old/_runtime" ]; then
    mv "$here/.update/old/_runtime" "$here/_runtime"
fi
NMSSAVECRAFT_PORTABLE_ROOT="$here"
export NMSSAVECRAFT_PORTABLE_ROOT
PYTHONPATH="$here/_runtime/app"
export PYTHONPATH
PYTHONNOUSERSITE=1
export PYTHONNOUSERSITE
exec "$here/_runtime/python/bin/python3" -m nms_savecraft "$@"
"""

#: The macOS kit's launcher (the folder's and the app's): Finder shows nothing when an app's
#: script fails, so it says in a window what is wrong, keeps a log, and finds its _runtime when
#: macOS runs the app from a temporary copy (App Translocation) or the app was moved.
#: ``@UP@``: the way from the script's folder to the kit's.
MAC_LAUNCHER = r'''#!/bin/sh
# NMS Savecraft launcher for macOS. It runs the _runtime folder that came beside NMSSavecraft.app,
# and says what is wrong in a window instead of quitting without a word.
set -u
self=$0
if [ -L "$self" ]; then
    self=$(readlink -f -- "$self" 2>/dev/null || readlink -- "$self")
fi
here=$(CDPATH= cd -- "$(dirname -- "$self")"@UP@ && pwd -P)
logs="$HOME/Library/Logs/NMS Savecraft"
log="$logs/launch.log"
kept="$HOME/Library/Application Support/NMS Savecraft/kit-folder.txt"
mkdir -p "$logs" 2>/dev/null
if [ -f "$log" ] && [ "$(wc -c <"$log" 2>/dev/null || echo 0)" -gt 1000000 ]; then
    mv -f "$log" "$log.old" 2>/dev/null
fi
note() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$log" 2>/dev/null; }
# a window with one button; the text also goes to the log and to Terminal
tell() {
    note "said: $1"
    printf '%s\n' "$1" >&2
    osascript -e 'on run argv' -e 'display dialog (item 1 of argv) buttons {"OK"} default button 1 with title "NMS Savecraft" with icon caution' -e 'end run' "$1" >/dev/null 2>&1
}
# a window with Cancel and the button $2: succeeds when $2 is clicked
ask() {
    note "asked: $1"
    osascript -e 'on run argv' -e 'display dialog (item 1 of argv) buttons {"Cancel", item 2 of argv} default button 2 cancel button 1 with title "NMS Savecraft" with icon caution' -e 'end run' "$1" "$2" >/dev/null 2>&1
}
pick_folder() {
    osascript -e 'on run argv' -e 'POSIX path of (choose folder with prompt (item 1 of argv))' -e 'end run' "$1" 2>/dev/null
}
complete() { [ -x "$1/_runtime/python/bin/python3" ] && [ -d "$1/_runtime/app" ]; }

note "start: $here (macOS $(sw_vers -productVersion 2>/dev/null), $(uname -m))"
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != "1" ]; then
    tell "This NMS Savecraft kit is for Macs with Apple silicon (M1 or later). This Mac has an Intel processor, and there is no kit for it yet."
    exit 1
fi
# an update cut short (the computer stopped half-way): the old version back in place
if ! [ -e "$here/_runtime" ] && [ -d "$here/.update/old/_runtime" ]; then
    mv "$here/.update/old/_runtime" "$here/_runtime"
fi
if ! complete "$here"; then
    if [ -f "$kept" ] && complete "$(cat "$kept")"; then
        here=$(cat "$kept")
    else
        case $here in
            */AppTranslocation/*)
                why="macOS opened NMS Savecraft from a temporary copy, as it does with an app downloaded from the internet, and the copy does not have the _runtime folder that came beside the app." ;;
            *)
                why="NMSSavecraft.app cannot find the _runtime folder that came beside it. Keep the app in the folder it came in." ;;
        esac
        ask "$why

Click Choose Folder and pick the folder you extracted, the one with NMSSavecraft.app and _runtime in it." "Choose Folder..." || exit 1
        dir=$(pick_folder "Pick the NMS Savecraft folder (it holds NMSSavecraft.app and _runtime)") || exit 1
        dir=${dir%/}
        if ! complete "$dir"; then
            tell "That folder has no _runtime folder in it. Pick the folder that holds both NMSSavecraft.app and _runtime."
            exit 1
        fi
        mkdir -p "$(dirname "$kept")" && printf '%s\n' "$dir" >"$kept"
        note "kit folder: $dir"
        here=$dir
    fi
fi
# a folder still marked as downloaded: macOS stops the Python in it without a word
if xattr -p com.apple.quarantine "$here/_runtime/python/bin/python3" >/dev/null 2>&1; then
    ask "macOS still marks this folder as downloaded from the internet, and then stops the Python inside it without a message:

$here

Savecraft can clear that mark on this folder, as the command in README.txt does (xattr -dr com.apple.quarantine)." "Clear and Start" || exit 1
    if ! xattr -dr com.apple.quarantine "$here" 2>>"$log"; then
        tell "The mark could not be cleared. In Terminal, run:

xattr -dr com.apple.quarantine \"$here\"

then open NMS Savecraft again."
        exit 1
    fi
    note "cleared the download mark on $here"
fi
NMSSAVECRAFT_PORTABLE_ROOT="$here"
PYTHONPATH="$here/_runtime/app"
PYTHONNOUSERSITE=1
export NMSSAVECRAFT_PORTABLE_ROOT PYTHONPATH PYTHONNOUSERSITE
note "running $here/_runtime/python/bin/python3"
"$here/_runtime/python/bin/python3" -m nms_savecraft "$@" 2>>"$log"
rc=$?
note "ended: $rc"
if [ "$rc" -ne 0 ]; then
    tell "NMS Savecraft stopped (code $rc). What it said is in the file
~/Library/Logs/NMS Savecraft/launch.log
Please send that file with your report.

The last lines:
$(tail -n 8 "$log" | cut -c 1-160)"
fi
exit "$rc"
'''

INFO_PLIST = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>              <string>NMS Savecraft</string>
    <key>CFBundleDisplayName</key>       <string>NMS Savecraft</string>
    <key>CFBundleIdentifier</key>        <string>{bundle_id}</string>
    <key>CFBundleExecutable</key>        <string>{kit}</string>
    <key>CFBundlePackageType</key>       <string>APPL</string>
    <key>CFBundleShortVersionString</key><string>{version}</string>
    <key>CFBundleVersion</key>           <string>{version}</string>
    <key>LSMinimumSystemVersion</key>    <string>11.0</string>
    <key>NSHighResolutionCapable</key>   <true/>
</dict>
</plist>
"""

SAVES = {
    "linux": """\
  No Man's Sky runs under Proton, so its saves are inside a Steam library, by default:
      ~/.local/share/Steam/steamapps/compatdata/275850/pfx/drive_c/users/steamuser/AppData/Roaming/HelloGames/NMS
  To copy it first:
      cp -a ~/.local/share/Steam/steamapps/compatdata/275850/pfx/drive_c/users/steamuser/\\
AppData/Roaming/HelloGames/NMS  ~/nms-save-backup-$(date +%F)
  (If the game is on another drive or an SD card, the folder is in that library instead.)
""",
    "macos": """\
  No Man's Sky keeps its saves in:
      ~/Library/Application Support/HelloGames/NMS
  To copy it first, in Terminal:
      cp -a ~/Library/Application\\ Support/HelloGames/NMS  ~/nms-save-backup-$(date +%F)
""",
}

START = {
    "linux": """\
  1. Extract this archive somewhere you can keep it (your home folder is fine).
  2. Run ./NMSSavecraft from that folder, or launch it from your file manager.

Savecraft finds the saves in every Steam library by itself.""",
    "macos": """\
  1. Double-click the archive to extract it, and keep the folder somewhere (your home
     folder is fine).
  2. Open the folder and double-click NMSSavecraft.app. Keep the app in this folder: it
     runs the _runtime folder beside it, so it does not work on its own in Applications.

  Savecraft is not signed by a registered Apple developer, so macOS refuses the first
  launch. Run this once in Terminal, in the folder above this one, then open it:
      xattr -dr com.apple.quarantine NMSSavecraft-{version}
  (Up to macOS 14, right-clicking NMSSavecraft.app and choosing Open, then Open again, may
  do instead.)

  If macOS opens the app from a temporary copy (it may, for a downloaded app), Savecraft
  asks you to pick this folder, and offers to clear the download mark on it.
  If it does not start, it says why in a window, and writes what happened to
      ~/Library/Logs/NMS Savecraft/launch.log
  Please send that file with a report.

Savecraft looks for the saves there by itself. It is built for Apple silicon (M1 and later).""",
}

SETTINGS = {
    "linux": "~/.local/share/nms-savecraft",
    "macos": "~/Library/Application Support/NMS Savecraft",
}


UPDATING = {
    "linux": """Install update then downloads the new version and puts it in this folder, if the
folder is yours to change; the folder keeps its name.""",
    "macos": """Install update then downloads the new version and puts it in this folder, if the
folder is yours to change; the folder keeps its name. On a Mac this has not been tried yet: if it
fails, the old version is put back, and you can download the new kit from the releases page.""",
}


def readme(target: Target, version: str, game_data: str) -> str:
    title = f"NMS Savecraft {version} -- portable kit for {target.title} ({target.arch})"
    status = f"The {target.title} kit is new and less tested than the Windows one."
    return f"""\
{title}
{"=" * len(title)}

A No Man's Sky save editor built around moving things between saves. Every save is kept in
the NMS Save Vault vault before Savecraft changes it, and almost every change can be undone.
https://github.com/GoodGuysFree/nms-savecraft

  ######################################################################
  #   COPY YOUR SAVE FOLDER BEFORE YOU RUN THIS PROGRAM.               #
  {f"#   {status}".ljust(69)}#
  ######################################################################

{SAVES[target.key]}
To start:
{START[target.key].format(version=version)}
Close No Man's Sky before changing a save. Savecraft carries the game data it needs for
No Man's Sky {game_data}, and goes online only to check GitHub for a newer version, if you
allow it. {UPDATING[target.key]}

The game data it carries (item names, icons, pictures and tables from No Man's Sky) belongs to
Hello Games and is not covered by Savecraft's GPL-3.0 license (LICENSE.txt).

Its settings are kept in {SETTINGS[target.key]};
the vault is NMS Save Vault's.
Tell us what goes wrong, or that it works: {ISSUES}
"""


def launcher(target: Target, up: str) -> bytes:
    """The launcher of ``target``'s kit, ``up`` folders from the kit's folder."""
    text = MAC_LAUNCHER.replace("@UP@", up) if target.bundle else LAUNCHER.format(up=up)
    return text.encode("utf-8")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def runtime_tarball(target: Target) -> Path:
    """The target's runtime, from a cache or downloaded, checked against its pinned SHA-256
    (RUNTIME_SHA256)."""
    name = target.runtime
    expected = RUNTIME_SHA256.get(name)
    if expected is None:
        raise SystemExit(f"{name} has no pinned SHA-256 in RUNTIME_SHA256; add it first.")
    found = next((c / name for c in CACHES if (c / name).is_file()), None)
    cache = CACHES[-1]
    if found is None:
        cache.mkdir(parents=True, exist_ok=True)
        found = cache / name
        print(f"  downloading {name}")
        with urllib.request.urlopen(f"{PBS_BASE}/{name}", timeout=120) as r, \
                (cache / (name + ".part")).open("wb") as fh:
            shutil.copyfileobj(r, fh)
        (cache / (name + ".part")).replace(found)
    if _sha256(found) != expected:
        raise SystemExit(f"{name} does not match its pinned SHA-256; not used.")
    return found


def _add(tar: tarfile.TarFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), mode
    info.mtime = int(Path(__file__).stat().st_mtime)
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    tar.addfile(info, io.BytesIO(data))


def _copy_runtime(tar: tarfile.TarFile, source: Path, prefix: str) -> list[str]:
    """The interpreter, tar to tar, with its modes, symlinks and hardlinks."""
    names = []
    with tarfile.open(source, "r:gz") as src:
        for member in src:
            if "__pycache__" in member.name.split("/"):
                continue        # Python writes its own, so they never stay as they came
            member.name = f"{prefix}/{member.name}"
            if member.islnk():
                member.linkname = f"{prefix}/{member.linkname}"
            names.append(member.name)
            tar.addfile(member, src.extractfile(member) if member.isfile() else None)
    return names


#: BUILD-INFO.txt's line for a kit that carries its game data ("Game data: 7.16 (set ...): ...,
#: bundled"); a kit built without it says "Game data: not bundled ...".
BUNDLED = re.compile(r"^Game data: ([^\s,]+).*, bundled\s*$", re.M)


def _game_data(info: str) -> str:
    """The game version the kit's data is for, as BUILD-INFO.txt names it ("7.16")."""
    m = BUNDLED.search(info)
    return m.group(1) if m else "the version this kit was built for"


def build(kit: Path, runtime: Path, out_dir: Path, version: str,
          target: Target = TARGETS["linux"]) -> Path:
    """The ``target`` kit of the Windows kit ``kit``, with the runtime tarball ``runtime``."""
    info_path = kit / "BUILD-INFO.txt"
    app = kit / "_runtime" / "app"
    if not app.is_dir() or not info_path.is_file():
        raise SystemExit(f"No Windows kit at {kit}: run packaging/build_portable.ps1 first.")
    info = info_path.read_text(encoding="utf-8")
    if "uncommitted changes" in info:
        raise SystemExit("The kit was built from uncommitted source; commit, then build it again.")
    if not BUNDLED.search(info):
        raise SystemExit("The kit carries no game data (BUILD-INFO.txt does not say it is "
                         "bundled): build it again with -GameData.")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / target.kit_name(version)
    part = out.with_name(out.name + ".part")
    # one folder, named with the version ("NMSSavecraft-0.1.0/")
    top = f"{KIT}-{version}"
    with tarfile.open(part, "w:gz") as tar:
        names = _copy_runtime(tar, runtime, f"{top}/_runtime")
        missing = [t for t in TK_EVIDENCE if not any(t in n for n in names)]
        if missing:
            tar.close()
            part.unlink(missing_ok=True)
            raise SystemExit(f"The runtime has no usable Tk (nothing matching {', '.join(missing)}).")
        for path in sorted(app.rglob("*")):
            rel = path.relative_to(app)
            if path.is_dir() or any(p in LEFT_OUT for p in rel.parts):
                continue
            _add(tar, f"{top}/_runtime/app/{rel.as_posix()}", path.read_bytes())
        _add(tar, f"{top}/{KIT}", launcher(target, ""), mode=0o755)
        if target.bundle:
            # the bundle's launcher runs the runtime three folders up: one interpreter, not two
            contents = f"{top}/{KIT}.app/Contents"
            plist = INFO_PLIST.format(bundle_id=BUNDLE_ID, kit=KIT, version=version)
            _add(tar, f"{contents}/Info.plist", plist.encode("utf-8"))
            _add(tar, f"{contents}/MacOS/{KIT}",
                 launcher(target, "/../../.."), mode=0o755)
        _add(tar, f"{top}/README.txt", readme(target, version, _game_data(info)).encode("utf-8"))
        for name in ("LICENSE.txt", "HOW-TO-USE.md", "CHANGELOG.md"):
            if (kit / name).is_file():
                _add(tar, f"{top}/{name}", (kit / name).read_bytes())
        lines = [line for line in info.splitlines()
                 if not line.startswith(("Python ", "LZ4 ", "  sha256 713a"))]
        lines.insert(1, f"{target.title} {target.arch} kit: Python {PYTHON_VERSION} with Tk 8.6 "
                        f"(python-build-standalone {PBS_RELEASE}); no LZ4 C library")
        _add(tar, f"{top}/BUILD-INFO.txt", ("\n".join(lines) + "\n").encode("utf-8"))
    part.replace(out)
    digest = _sha256(out)
    (out.parent / (out.name + ".sha256")).write_text(f"{digest}  {out.name}\n", encoding="utf-8",
                                                     newline="\n")
    print(f"==> Done: {out} ({out.stat().st_size / 1048576:.1f} MB), sha256 {digest}")
    return out


def _version() -> str:
    m = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    if not m or m.group(1) == "0.0.0":
        raise SystemExit("pyproject.toml names no release version.")
    return m.group(1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Linux and macOS kits.")
    parser.add_argument("which", nargs="?", default="all", choices=[*TARGETS, "all"])
    parser.add_argument("--kit", type=Path, default=ROOT / "dist" / KIT,
                        help="the Windows kit folder to take the app from (dist/NMSSavecraft)")
    args = parser.parse_args(argv)
    chosen = list(TARGETS.values()) if args.which == "all" else [TARGETS[args.which]]
    version = _version()
    for target in chosen:
        build(args.kit, runtime_tarball(target), ROOT / "dist", version, target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
