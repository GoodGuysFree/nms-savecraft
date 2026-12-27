"""Copy this machine's live save folders into a sandbox folder, for the manual suite and the
end-to-end scenarios (docs/manual-test-suite.md). The live folders are only read.

    uv run python tests/e2e/make_sandbox.py <sandbox folder> [--backups <folder>]

First, always, a backup: every live save folder zipped into ``--backups`` (default
``~/NMS-Save-Backups``), read back and checked file by file (names and SHA-256) against the
live files; nothing is copied unless it checks. Name that folder in
``NMSSAVECRAFT_TEST_PROTECT`` before running tests. Then the sandbox gets ``saves/`` (a copy
of each live save folder: st_..., DefaultUser, wgs accounts) and an empty ``vault/``. Then, for Savecraft on the sandbox (never the live saves):

    NMSSAVECRAFT_TEST_VAULT=<sandbox>/vault NMSSAVECRAFT_TEST_SAVES=<sandbox>/saves

and for the scenarios on the copies: ``NMSSAVECRAFT_E2E_SAVES=<sandbox>/saves``.
The sandbox must not be in the live folders; an existing ``saves/`` is never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

from nms_save_vault.core import api


def _key(path: Path) -> str:
    """``path`` resolved, in the form two names of one folder share: Windows' and a Mac's
    disks ignore case (os.path.normcase folds it on Windows only)."""
    text = os.path.normcase(str(path.resolve()))
    return text.casefold() if sys.platform == "darwin" else text


def _inside(a: Path, b: Path) -> bool:
    """Whether ``a`` is ``b`` or inside it."""
    ka, kb = _key(a), _key(b)
    return ka == kb or ka.startswith(kb.rstrip(os.sep) + os.sep)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def back_up(live: list[Path], backups: Path) -> Path:
    """Every file of the ``live`` folders in a new zip in ``backups``, read back and checked
    against the live files; its path. Raises ``SystemExit`` when it does not check."""
    for folder in live:
        if _inside(backups, folder) or _inside(backups, folder.parent):
            raise SystemExit(f"{backups} is in the live saves: choose another backup folder")
    backups.mkdir(parents=True, exist_ok=True)
    target = backups / f"NMS-saves-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    wanted: dict[str, str] = {}
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as z:
        for n, folder in enumerate(live):
            top = folder.name if n == 0 or all(f.name != folder.name for f in live[:n]) \
                else f"{folder.name}-{n + 1}"
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                name = f"{top}/{path.relative_to(folder).as_posix()}"
                data = path.read_bytes()
                wanted[name] = _sha(data)
                z.writestr(name, data)
    with zipfile.ZipFile(target) as z:
        bad = z.testzip()
        got = {name: _sha(z.read(name)) for name in z.namelist()}
    if bad is not None or got != wanted or not wanted:
        raise SystemExit(f"the backup {target} does not match the live saves: nothing copied")
    return target


def make(sandbox: Path, live: list[Path]) -> list[Path]:
    """The copies made under ``sandbox/saves``; raises ``SystemExit`` with the reason."""
    for folder in live:
        if _inside(sandbox, folder) or _inside(sandbox, folder.parent) or _inside(folder, sandbox):
            raise SystemExit(f"{sandbox} is in (or holds) the live saves: choose another folder")
    saves = sandbox / "saves"
    if saves.exists():
        raise SystemExit(f"{saves} is there already: remove it first, or choose another folder")
    if not live:
        raise SystemExit("no live save folder on this machine")
    made = []
    for folder in live:
        dest = saves / folder.name
        n = 1
        while dest.exists():            # two platforms' folders of one name
            n += 1
            dest = saves / f"{folder.name}-{n}"
        shutil.copytree(folder, dest)   # copying from the live folder is reading it
        made.append(dest)
    (sandbox / "vault").mkdir(parents=True, exist_ok=True)
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("sandbox", type=Path)
    parser.add_argument("--backups", type=Path, default=Path.home() / "NMS-Save-Backups")
    args = parser.parse_args(argv)
    if api.game_running() is not False:
        # a save written while the folders are read would make the backup and the copies differ
        raise SystemExit("No Man's Sky is running, or it cannot be told whether it is: "
                         "close the game first")
    live = api.live_save_dirs()
    if not live:
        raise SystemExit("no live save folder on this machine")
    saved = back_up(live, args.backups)
    print(f"backed up and checked: {saved}")
    made = make(args.sandbox, live)
    for dest in made:
        print(f"copied: {dest.name}")
    print(f"\nNMSSAVECRAFT_TEST_VAULT={args.sandbox / 'vault'}")
    print(f"NMSSAVECRAFT_TEST_SAVES={args.sandbox / 'saves'}")
    print(f"NMSSAVECRAFT_E2E_SAVES={args.sandbox / 'saves'}")
    print(f"NMSSAVECRAFT_TEST_PROTECT={args.backups}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
