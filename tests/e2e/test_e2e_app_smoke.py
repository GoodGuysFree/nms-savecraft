"""Savecraft started as an outside program (the installed kit, or this checkout), on a sandbox:
it opens its window, stays up, writes nothing until asked, and refuses a sandbox that is not
one. The manual suite's start-up checks (docs/manual-test-suite.md, M00). Only the program's
own files and process group are looked at, never the system's lists of windows or processes.

``NMSSAVECRAFT_E2E_APP`` names the program to start: a kit's launcher (the macOS kit's
``NMSSavecraft.app/Contents/MacOS/...`` or its shell launcher, Windows' ``NMSSavecraft.exe``);
by default this checkout's ``python -m nms_savecraft``. The user folders are temp ones
(tests/conftest.py), so the program's settings and logs are too."""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from nms_save_vault.core import testing

from ..test_gamedata import build_root
from .conftest import STEAM, made_up_save

APP_ENV = "NMSSAVECRAFT_E2E_APP"


def command() -> list[str]:
    value = os.environ.get(APP_ENV, "").strip()
    if not value:
        return [sys.executable, "-m", "nms_savecraft"]
    return shlex.split(value) if not Path(value).exists() else [value]


def digest(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    saves = tmp_path / "saves"
    testing.write_steam_save(saves / STEAM, 1, made_up_save("First", ["Swift"]), name="First")
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv("NMSSAVECRAFT_TEST_VAULT", str(vault))
    monkeypatch.setenv("NMSSAVECRAFT_TEST_SAVES", str(saves))
    if not os.environ.get(APP_ENV):     # a kit carries its game data
        monkeypatch.setenv("NMS_SAVECRAFT_GAMEDATA", str(build_root(tmp_path / "nmsdata")))
    # the temp user folder's settings: past the first start (its welcome, with an offer to back
    # the saves up, What's new, the update question and page tips are the manual suite's M00c;
    # left on, they open over the window on the tester's screen and the backup offer looks
    # like one the run skipped)
    from nms_savecraft import __version__, config
    config.save(config.Settings(welcome_hidden="1", whats_new_seen=__version__,
                                update_check="off", page_tips_hidden="1"))
    return saves


class Run:
    """The program started, its output kept in a file: a launcher that runs the app as its
    child (the macOS kit's, since 0.1.5) leaves the app holding a pipe after the launcher
    ends, and reading the pipe to its end then never returned."""

    def __init__(self, out_path: Path):
        self.out_path = out_path
        out = out_path.open("wb")
        try:
            # its own process group: the launcher and the app it runs are stopped together
            extra = {} if os.name == "nt" else {"start_new_session": True}
            self.proc = subprocess.Popen(command(), stdout=out, stderr=subprocess.STDOUT,
                                         env=dict(os.environ), **extra)
        finally:
            out.close()

    @property
    def pid(self) -> int:
        return self.proc.pid

    def poll(self):
        return self.proc.poll()

    def alive(self) -> bool:
        """The app still runs: the program's process group, asked by its own id (since 0.1.5
        the macOS kit's launcher runs the app as its child)."""
        if os.name == "nt":
            return self.proc.poll() is None
        return _group_alive(self.proc.pid)

    def wait(self, seconds):
        return self.proc.wait(seconds)

    def _signal(self, sig) -> None:
        try:
            if os.name == "nt":
                self.proc.kill() if sig == "kill" else self.proc.terminate()
            else:
                os.killpg(self.proc.pid, signal.SIGKILL if sig == "kill" else signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass

    def stop(self) -> str:
        """Everything it started ended; what it printed."""
        self._signal("term")
        try:
            self.proc.wait(15)
        except subprocess.TimeoutExpired:
            self._signal("kill")
            self.proc.wait(5)
        if os.name != "nt":                         # the app, if it outlived the launcher
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and _group_alive(self.proc.pid):
                time.sleep(0.2)
            self._signal("kill")
        return self.out_path.read_text(encoding="utf-8", errors="replace")


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def start(tmp_path: Path) -> Run:
    return Run(tmp_path / "program-output.txt")


def stop(run: Run) -> str:
    return run.stop()


def _ended(run: Run, seconds: float) -> int | None:
    """The app's exit code: the program's own, or the one the macOS kit's launcher logs (since
    0.1.5 it then shows a dialog and waits for it: the launcher itself does not end)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if run.poll() is not None:
            return run.poll()
        ended = re.findall(r" ended: (-?\d+)$", _launch_log(), re.M)
        if ended:
            return int(ended[-1])
        time.sleep(0.3)
    return None


def _launch_log() -> str:
    """What the macOS kit's launcher (since 0.1.5) kept of the app's errors, in the temp user
    folder (tests/conftest.py)."""
    log = Path.home() / "Library" / "Logs" / "NMS Savecraft" / "launch.log"
    return log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""


def _timings() -> str:
    """The app's own timings.log, in the temp user folder (tests/conftest.py)."""
    from nms_savecraft import config
    log = config.app_dir() / "timings.log"
    return log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""


def test_m00_the_app_opens_its_window_and_writes_nothing(made_up, tmp_path):
    """M00: started on a sandbox, the app makes its window and reads the saves within a minute
    (its own timings.log says "saves read") and stays up; the save copies are byte for byte as
    they were, and no error was logged. Only the app's own files and process group are looked
    at: no list of the system's windows or processes (the rules' blast radius)."""
    before = digest(made_up)
    proc = start(tmp_path)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and proc.alive() and "saves read (full)" not in _timings():
            time.sleep(0.5)
        assert "saves read (full)" in _timings(), (
            f"the saves were not read within a minute (exit {proc.poll()}): "
            f"{stop(proc)[-2000:]}{_launch_log()[-2000:]}")
        time.sleep(3)
        assert proc.alive(), f"the program ended by itself: {stop(proc)[-2000:]}"
    finally:
        out = stop(proc)
    assert digest(made_up) == before
    from nms_savecraft import config
    log = config.app_dir() / "errors.log"
    assert not log.is_file() or not log.read_text(encoding="utf-8").strip(), log.read_text(
        encoding="utf-8")
    assert "Traceback" not in out, out[-2000:]
    assert "Traceback" not in _launch_log(), _launch_log()[-2000:]


@pytest.mark.parametrize("what", ["no copies named", "copies missing"])
def test_m00b_a_test_vault_without_save_copies_never_opens(tmp_path, monkeypatch, what):
    """M00b: the test vault set and the save copies not named (or not there): the program
    stops before any window, saying why (the test vault never writes the live saves)."""
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setenv("NMSSAVECRAFT_TEST_VAULT", str(vault))
    if what == "copies missing":
        monkeypatch.setenv("NMSSAVECRAFT_TEST_SAVES", str(tmp_path / "nothing here"))
    else:
        monkeypatch.delenv("NMSSAVECRAFT_TEST_SAVES", raising=False)
    proc = start(tmp_path)
    try:
        code = _ended(proc, 60)
    finally:
        out = stop(proc)
    assert code is not None and code != 0, "it did not end within a minute"
    said = out + _launch_log()
    if not os.environ.get(APP_ENV) or "NMSSAVECRAFT_TEST_SAVES" in said:
        assert "NMSSAVECRAFT_TEST_SAVES" in said, said[-2000:]
