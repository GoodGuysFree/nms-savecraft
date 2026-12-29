"""Installing an update on Linux and macOS: the hand-over, once ``updates.prepare`` has the new version
whole and checked in ``.update`` inside the install folder.

It is put together inside the install folder, so that putting it in place is only renames on
one disk. A small ``/bin/sh`` script does them once Savecraft has closed (Python loads its
modules as it needs them, so its folder must not change under it): it moves each old part
aside, moves the new one in, puts everything back if any step fails, and starts Savecraft
again. What went wrong is left in ``.update/result``, which the next start shows.

Every running Savecraft holds a shared lock on its install folder; an update needs that lock
alone, so it never changes the folder under another open window.

On macOS the kit's folder also holds NMSSavecraft.app, a thin bundle whose launcher runs the
folder's ``_runtime``; it is one of the names put in place like the others. Its launcher runs
Savecraft as a child, so the script's pipe ends when Savecraft does, not the launcher; the
launcher only logs after that, from a file already open. The script starts the new version
with the folder's own launcher, as on Linux. Not yet tried on a Mac.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
from pathlib import Path

WORK = ".update"
RESULT = "result"
KEPT = "kept"                   # a failed update left the old files there (its message says so)

#: ``$1`` the install folder, ``$2`` the launcher, then the names to put in place. Its input is
#: a pipe only Savecraft holds open: it ends when Savecraft has closed. Its output is no
#: output but the lock, held until the new Savecraft is started (which must not inherit it).
SCRIPT = r"""#!/bin/sh
# NMS Savecraft: puts a downloaded update in place once Savecraft has closed.
root=$1
exe=$2
shift 2
work="$root/.update"
new="$work/unpacked/NMSSavecraft"
old="$work/old"

cat >/dev/null
cd "$root" || exit 1
log() { printf '%s\n' "$*" >>"$work/log"; }
there() { [ -e "$1" ] || [ -L "$1" ]; }

start() {
    exec "$root/$exe" </dev/null >/dev/null 2>&1
}

undo() {
    log "ERROR: $1; putting the previous version back"
    bad=
    for name in "$@"; do
        [ "$name" = "$1" ] && continue
        if there "$old/$name"; then
            if there "$name"; then mv "$name" "$new/$name" || bad=1; fi
            there "$name" || mv "$old/$name" "$name" || bad=1
        elif there "$name" && ! there "$new/$name"; then
            mv "$name" "$new/$name" || bad=1
        fi
    done
    if [ -n "$bad" ] || ! [ -d _runtime ]; then
        log "ERROR: the previous version could not be put back"
        : >"$work/kept"
        echo "The update failed, and some of the previous program files could not be put back. They are kept in $old. Your saves and settings were not touched. Download the release again and extract it to a new folder." >"$work/result"
    else
        echo "The update could not be installed. The previous version was put back, and nothing else was changed." >"$work/result"
    fi
    start
}

log "update into $root"
mkdir "$old" || undo "could not make $old" "$@"
for name in "$@"; do
    if there "$name"; then
        mv "$name" "$old/$name" || undo "could not move $name aside" "$@"
    fi
    if there "$name"; then undo "$name is still there" "$@"; fi
    mv "$new/$name" "$name" || undo "could not put $name in place" "$@"
done
log "Installed."
start
"""

#: The lock on the install folder, held (shared) for as long as Savecraft runs.
_lock: int | None = None
#: One at a time: the clean-up at the start, or an update being prepared (then no clean-up).
_work = threading.Lock()
_preparing = False


def _flock(fd: int, how: str) -> bool:
    """Take the lock ``how`` ("alone" or "shared") without waiting; False when another window
    holds it. A disk that has no locks counts as taken: there is nothing to ask."""
    import fcntl
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if how == "alone" else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError:
        return True
    return True


def _open(root: Path) -> int:
    global _lock
    if _lock is None:
        _lock = os.open(root, os.O_RDONLY)
    return _lock


def shared(root: Path) -> bool:
    """Take the folder's shared lock; False while an update's script holds it alone (it is
    putting the new version in place: this window must not run from the folder now)."""
    return _flock(_open(root), "shared")


def alone(root: Path, keep: bool = False) -> bool:
    """Whether no other Savecraft runs from ``root``. ``keep``: hold the folder alone from now
    on (the hand-over), else share it again."""
    fd = _open(root)
    only = _flock(fd, "alone")
    if not (only and keep):
        _flock(fd, "shared")
    return only


def begin(root: Path) -> Path:
    """An empty work folder in ``root``, for this process alone."""
    global _preparing
    with _work:
        _preparing = True
        work = root / WORK
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(mode=0o700)
    return work


def done() -> None:
    """The update being prepared is ready or failed: clean-ups may run again."""
    global _preparing
    with _work:
        _preparing = False


def blocked(root: Path) -> str:
    """Why an update cannot be put into ``root`` ("" when it can): it must belong to the user.
    A folder is moved only by one who may write in it, so ``_runtime`` counts too."""
    if all(os.access(p, os.W_OK | os.X_OK) for p in (root, root / "_runtime")):
        return ""
    return (f"Savecraft's folder ({root}) cannot be changed by your user, so the update cannot "
            "be installed there.")


def take_result(root: Path) -> str:
    """What the last update's script had to say, once ("" for nothing)."""
    path = root / WORK / RESULT
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        path.unlink()
    except OSError:
        return ""
    return text


def clean(root: Path) -> None:
    """Remove what an update left, unless one is being prepared, another window may be using
    it, or its result was not shown yet."""
    try:
        with _work:
            work = root / WORK
            # "kept": a failed update's old files, which its message names: never removed
            if not _preparing and work.is_dir() and not (work / RESULT).exists() \
                    and not (work / KEPT).exists() and alone(root):
                shutil.rmtree(work, ignore_errors=True)
    except OSError:
        pass


def write_script(work: Path) -> Path:
    path = work / "swap.sh"
    path.write_text(SCRIPT, encoding="utf-8", newline="\n")
    return path


def names(app_dir: Path) -> list[str]:
    """What the new version has at its top, ``_runtime`` last: the launcher can put the old
    one back if the computer stops half-way."""
    return sorted((p.name for p in app_dir.iterdir()), key=lambda n: (n == "_runtime", n))


def launch(script: Path, app_dir: Path, root: Path, launcher: str) -> None:
    """Start the script, which waits for this process to end. Raises ``OSError``."""
    if not alone(root, keep=True):
        raise OSError("another NMS Savecraft window is open from the same folder; close it first")
    read, write = os.pipe()             # ``write`` stays open, in this process only, to its end
    try:
        subprocess.Popen(  # noqa: S603 - a script this module just wrote
            ["/bin/sh", str(script), str(root), launcher, *names(app_dir)],
            stdin=read, stdout=_lock, stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
    except OSError:
        os.close(write)
        alone(root)
        raise
    finally:
        os.close(read)


def try_out(app_dir: Path) -> str:
    """Run the new version's own Python and load what Savecraft needs ("" when it works)."""
    python = app_dir / "_runtime" / "python" / "bin" / "python3"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONPATH"] = str(app_dir / "_runtime" / "app")
    env["PYTHONNOUSERSITE"] = "1"
    try:
        done = subprocess.run([str(python), "-B", "-c", "import ssl, tkinter, nms_savecraft.updates"],
                              env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    if done.returncode:
        return " ".join(done.stderr.split())[-300:] or f"exit {done.returncode}"
    return ""
