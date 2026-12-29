"""Install update on Windows: put the downloaded version in place once Savecraft has exited.

Run by the NEW version's own launcher, the Python Software Foundation's signed ``pythonw.exe``
(renamed ``NMSSavecraft.exe``; its signature is checked before it is run), from the folder the
update was unpacked into in ``%TEMP%``, as ``NMSSavecraft.exe -m nms_savecraft.winswap
<args.json>``. Until 0.1.7 a ``.cmd`` script did this; an antivirus that guards folders (Norton
360's Data Protection over Documents) asked before an unknown script changed files there, and a
signed program is the one it is far more likely to trust (expected; not shown with Norton).

Running from the temp folder, never from the install folder: nothing in the folder being
replaced is held open by this process. The new runtime is copied out of the folder this
process runs from, which reading allows.

The steps, and every guarantee, are the batch's (``updates._UPDATER``), in the same order:

1. a backup of every file beside ``_runtime`` (the launchers, the Python DLLs, the ._pth);
   if one did not copy, stop before anything is touched;
2. wait for the app that started it to exit: its process gone, then the program it ran as
   deleted (Windows refuses to delete the image of a running process: the gate install.bat
   uses too), at most :data:`WAIT_TRIES` times a second;
3. the new runtime copied beside the live one (``_runtime.new``), never over it;
4. the files beside ``_runtime`` and any other folder of the new kit copied in, each checked;
5. the swap: the old runtime renamed aside (``_runtime.old``), the new one renamed in; a
   failed second rename puts the old one back;
6. the new version started; leftovers removed.

Any failure before the swap cancels the update with the installed version whole again; after
it, the previous version is restored. If it cannot be made whole, its files are kept and the
user is told where. The log says what happened. No Tk here: messages are Windows' own box.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

#: How many times, a second apart, the app is waited for before the update is called off.
WAIT_TRIES = 60
#: How many times a folder another program holds (a virus scanner) is tried again.
REMOVE_TRIES = 5

NEW, OLD, TOP = "_runtime.new", "_runtime.old", "top.backup"


@dataclass
class Swap:
    """One update's swap. ``say``, ``start``, ``alive`` and ``pause`` are what reaches
    outside the folders (a message box, the new version's process, the process table, the
    clock): tests replace them."""
    pid: int
    src: Path
    dst: Path
    work: Path
    log: Path
    image: str
    launcher: str = "NMSSavecraft.exe"
    wait_tries: int = WAIT_TRIES
    say: object = None
    start: object = None
    alive: object = None
    pause: object = None
    moved: bool = False
    keep: bool = False
    restore_failed: str = ""
    said: list = field(default_factory=list)

    def __post_init__(self):
        self.src, self.dst, self.work, self.log = (Path(p) for p in (self.src, self.dst,
                                                                    self.work, self.log))
        self.say = self.say or _message_box
        self.start = self.start or _start
        self.alive = self.alive or _alive
        self.pause = self.pause or time.sleep
        self.top = self.work / TOP
        self.new = self.dst / NEW
        self.old = self.dst / OLD

    # --- small helpers -------------------------------------------------------------------

    def note(self, line: str) -> None:
        try:
            with self.log.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def tell(self, text: str) -> None:
        self.said.append(text)
        try:
            self.say(text)
        except Exception:  # noqa: BLE001 - a box that cannot show must not stop the swap
            pass

    def remove(self, target: Path) -> bool:
        """``target`` deleted, tried again a few times (a program holding a file in it often
        lets go a moment later); whether it is gone."""
        for n in range(REMOVE_TRIES):
            if not target.exists():
                return True
            shutil.rmtree(target, ignore_errors=True)
            if not target.exists():
                return True
            if n < REMOVE_TRIES - 1:
                self.pause(1)
        return not target.exists()

    def top_files(self, folder: Path) -> list[Path]:
        try:
            return sorted(p for p in folder.iterdir() if p.is_file())
        except OSError:
            return []

    # --- the steps -----------------------------------------------------------------------

    def run(self) -> int:
        """0 installed, 1 cancelled or restored, 2 the previous version not whole again."""
        try:
            self.log.write_text(f"NMS Savecraft update (started by process {self.pid}, "
                                f"{self.image})\n  from {self.src}\n  into {self.dst}\n"
                                "  by Savecraft's own Python (winswap)\n", encoding="utf-8")
        except OSError:
            pass
        if not self.backup():
            self.cleanup()
            return 1
        if not self.wait():
            self.cleanup()
            return 1
        code = self.install()
        self.cleanup()
        return code

    def backup(self) -> bool:
        """Step 1: a copy of every file beside ``_runtime``; if one did not copy, stop before
        anything is touched (the gate below deletes the program the app ran as)."""
        self.remove(self.top)
        try:
            self.top.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        missing = ""
        for f in self.top_files(self.dst):
            try:
                shutil.copy2(f, self.top / f.name)
            except OSError:
                missing = f.name
        for f in self.top_files(self.dst):
            if not (self.top / f.name).is_file():
                missing = f.name
        if not (self.top / self.image).is_file():
            missing = self.image
        if missing:
            self.note(f"ERROR: could not take a backup of {missing}; nothing was attempted")
            self.tell("The update could not be prepared, so nothing was changed. Your existing "
                      "version is intact -- please start NMS Savecraft again.")
            return False
        return True

    def wait(self) -> bool:
        """Step 2: the app gone. Its process first, then the program it ran as deleted: the
        process check can only make the wait longer, the delete is the gate."""
        image = self.dst / self.image
        for n in range(self.wait_tries):
            if not self.alive(self.pid):
                try:
                    image.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    pass
                if not image.exists():
                    return True
            if n < self.wait_tries - 1:
                self.pause(1)
        self.note("ERROR: timed out waiting for the app to close")
        self.tell("NMS Savecraft did not close, so the update was not installed. Nothing was "
                  "changed.")
        return False

    def install(self) -> int:
        # Step 3: the new runtime beside the live one, never over it
        if not self.remove(self.new):
            self.note("ERROR: a _runtime.new left from an earlier update could not be removed")
            return self.cancel()
        try:
            shutil.copytree(self.src / "_runtime", self.new)
        except (OSError, shutil.Error) as exc:
            self.note(f"ERROR: the new version could not be copied in full; the installed one "
                      f"was not touched ({exc})")
            return self.cancel()
        if not (self.new / "app").is_dir():
            self.note("ERROR: the new version could not be copied in full; the installed one "
                      "was not touched")
            return self.cancel()
        # Step 4: the files beside _runtime, and any other folder the new kit brings
        failed = ""
        for f in self.top_files(self.src):
            try:
                shutil.copy2(f, self.dst / f.name)
            except OSError:
                failed = f.name
        try:
            folders = sorted(p for p in self.src.iterdir() if p.is_dir())
        except OSError:
            folders = []
        for d in folders:
            if d.name.lower() == "_runtime":
                continue
            try:
                shutil.copytree(d, self.dst / d.name, dirs_exist_ok=True)
            except (OSError, shutil.Error):
                failed = d.name
        if failed:
            self.note(f"ERROR: could not write {failed}")
            return self.cancel()
        # Step 5: two renames, each checked; the old runtime moved aside, never deleted
        if not self.remove(self.old):
            self.note("ERROR: could not move the old _runtime aside")
            return self.cancel()
        live = self.dst / "_runtime"
        if live.exists():
            try:
                live.rename(self.old)
            except OSError:
                pass
        if live.exists():
            self.note("ERROR: could not move the old _runtime aside")
            return self.cancel()
        try:
            self.new.rename(live)
        except OSError:
            pass
        if self.new.exists() or not (live / "app").is_dir():
            return self.rollback()
        # Step 6
        self.note("Installed.")
        if not self.remove(self.old):
            self.note("Note: the old _runtime.old could not be removed; the next update "
                      "removes it")
        self.launch_new()
        return 0

    def cancel(self) -> int:
        """Called off before the swap: the installed runtime was never touched."""
        if not self.remove(self.new):
            self.note("Note: the unfinished _runtime.new could not be removed; the next update "
                      "removes it")
        self.restore_top()
        if not self.whole():
            return self.broken()
        self.note("Cancelled; the installed version is unchanged.")
        self.tell("The update could not be installed, so it was cancelled. Your existing "
                  f"version is unchanged. Details: {self.log}")
        self.launch_new()
        return 1

    def rollback(self) -> int:
        """The old runtime had been moved aside: put it back."""
        self.moved = True
        self.note("ERROR: the new _runtime could not be put in place; restoring the previous "
                  "version")
        live = self.dst / "_runtime"
        if self.old.exists():
            self.remove(live)
            for n in range(REMOVE_TRIES):
                if live.exists():
                    break
                try:
                    self.old.rename(live)
                except OSError:
                    pass
                if live.exists():
                    break
                if n < REMOVE_TRIES - 1:
                    self.pause(1)
        self.restore_top()
        if not self.whole():
            return self.broken()
        self.remove(self.new)
        self.note("Restored the previous version.")
        self.tell(f"The update could not be installed. The previous version was restored. "
                  f"Details: {self.log}")
        self.launch_new()
        return 1

    def broken(self) -> int:
        """The previous version is not whole again: say so, and keep what it needs."""
        self.keep = True
        old_kept = self.moved and self.old.exists()
        kept = f"{self.old} and {self.top}" if old_kept else str(self.top)
        self.note(f"ERROR: the previous version could not be put back. Its files are kept in "
                  f"{kept}")
        if old_kept:
            self.tell("The update failed, and the previous version could not be put back, so NMS "
                      "Savecraft may not start. Your saves and settings are not in its folder "
                      f"and were not touched. The previous program files are kept in {kept}. To "
                      "put them back by hand: close every program using the folder, delete "
                      f"{self.dst}\\_runtime if it is there, rename _runtime.old to _runtime, "
                      f"and copy the files from {self.top} into {self.dst}. Or download the "
                      f"release again and unzip it over the folder. Details: {self.log}")
        else:
            self.tell("The update failed, and some of the previous program files could not be "
                      "put back, so NMS Savecraft may not start. Your saves and settings are not "
                      "in its folder and were not touched. The previous program files are kept "
                      f"in {self.top}. To put them back by hand: close every program using the "
                      f"folder and copy the files from {self.top} into {self.dst}. Or download "
                      f"the release again and unzip it over the folder. Details: {self.log}")
        return 2

    def restore_top(self) -> None:
        """The files beside _runtime as they were: what the copy added goes, what it wrote over
        (and the program the gate deleted) comes back. A file that cannot be written but
        already holds the old bytes counts as put back."""
        self.restore_failed = ""
        kept = {f.name for f in self.top_files(self.top)}
        for f in self.top_files(self.dst):
            if f.name not in kept:
                try:
                    f.unlink()
                except OSError:
                    pass
        for f in self.top_files(self.top):
            target = self.dst / f.name
            try:
                shutil.copy2(f, target)
                continue
            except OSError:
                pass
            try:
                if target.read_bytes() == f.read_bytes():
                    continue
            except OSError:
                pass
            self.restore_failed = f.name
            self.note(f"ERROR: could not put back {f.name}")

    def whole(self) -> bool:
        """Whether the version is whole again: its launcher, its runtime, every file beside it."""
        return (not self.restore_failed and (self.dst / self.launcher).is_file()
                and (self.dst / "_runtime" / "app" / "nms_savecraft" / "__init__.py").is_file())

    def launch_new(self) -> None:
        try:
            self.start(self.dst / self.launcher)
        except Exception as exc:  # noqa: BLE001 - the swap is done; say why it did not start
            self.note(f"Note: the new version could not be started ({exc}); start it by hand")

    def cleanup(self) -> None:
        """What the update downloaded goes. This process runs from the unpacked folder inside
        ``work``, so what it holds stays: a ``finished`` mark tells the next start's tidying
        (updates.clean_temp) that this swap is over once its process has gone."""
        if self.keep:
            for p in (self.work / "unpacked", self.work / "release.zip"):
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    try:
                        p.unlink()
                    except OSError:
                        pass
            for p in self.work.glob("*.update"):
                try:
                    p.unlink()
                except OSError:
                    pass
        else:
            shutil.rmtree(self.work, ignore_errors=True)
        if self.work.exists():
            try:
                (self.work / FINISHED).write_text(str(os.getpid()), encoding="utf-8")
            except OSError:
                pass


#: In an update's work folder: the swap is over (its content: the swapping process's id).
FINISHED = "finished"


def _alive(pid: int) -> bool:
    from .updates import _alive as alive
    return alive(pid)


def _message_box(text: str) -> None:
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, text, "NMS Savecraft", 0x30)    # MB_ICONWARNING


def _start(launcher: Path) -> None:
    """The new version, on its own: no console, not tied to this process."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    subprocess.Popen([str(launcher)], cwd=str(launcher.parent), creationflags=flags,  # noqa: S603
                     close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def write_args(path: Path, *, pid: int, src: Path, dst: Path, work: Path, log: Path,
               image: str, launcher: str) -> Path:
    """The swap's arguments, for :func:`main` (a file, so no path goes through a command line's
    quoting)."""
    path.write_text(json.dumps({"pid": pid, "src": str(src), "dst": str(dst), "work": str(work),
                                "log": str(log), "image": image, "launcher": launcher}),
                    encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        return 3
    try:
        args = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 3
    swap = Swap(int(args["pid"]), Path(args["src"]), Path(args["dst"]), Path(args["work"]),
                Path(args["log"]), str(args["image"]), str(args.get("launcher") or
                                                          "NMSSavecraft.exe"))
    code = swap.run()
    try:
        Path(argv[0]).unlink()
    except OSError:
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
