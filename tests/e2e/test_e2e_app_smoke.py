"""Savecraft started as an outside program (the installed kit, or this checkout), on a sandbox:
it opens its window, stays up, writes nothing until asked, and refuses a sandbox that is not
one. The manual suite's start-up checks (docs/manual-test-suite.md, M00).

``NMSSAVECRAFT_E2E_APP`` names the program to start: a kit's launcher (the macOS kit's
``NMSSavecraft.app/Contents/MacOS/...`` or its shell launcher, Windows' ``NMSSavecraft.exe``);
by default this checkout's ``python -m nms_savecraft``. The user folders are temp ones
(tests/conftest.py), so the program's settings and logs are too."""
from __future__ import annotations

import hashlib
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest
from nms_save_vault.core import testing

from ..test_gamedata import build_root
from . import oswindows
from .conftest import STEAM, made_up_save

APP_ENV = "NMSSAVECRAFT_E2E_APP"
#: Where a picture of the window is kept, when set (a folder).
SHOTS_ENV = "NMSSAVECRAFT_E2E_SHOTS"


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


def start(**kw) -> subprocess.Popen:
    return subprocess.Popen(command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=dict(os.environ), **kw)


def stop(proc: subprocess.Popen) -> str:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(5)
    return proc.stdout.read().decode("utf-8", "replace") if proc.stdout else ""


def test_m00_the_app_opens_its_window_and_writes_nothing(made_up, tmp_path):
    """M00: started on a sandbox, the window opens within a minute and stays up; the save
    copies are byte for byte as they were, and no error was logged."""
    if oswindows.windows_of({os.getpid()}) is None:
        pytest.skip("no way to list another program's windows on this system")
    before = digest(made_up)
    proc = start()
    try:
        deadline, found = time.monotonic() + 60, []
        while time.monotonic() < deadline and proc.poll() is None:
            found = [w for w in oswindows.windows_of(oswindows.descendants(proc.pid))
                     if w.width >= 400 and w.height >= 300]
            if found:
                break
            time.sleep(0.5)
        assert found, f"no window within a minute (exit {proc.poll()}): {stop(proc)[-2000:]}"
        time.sleep(3)
        assert proc.poll() is None, f"the program ended by itself: {stop(proc)[-2000:]}"
        shots = os.environ.get(SHOTS_ENV, "").strip()
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
            oswindows.screenshot(found[0], Path(shots) / "m00-window.png")
    finally:
        out = stop(proc)
    assert digest(made_up) == before
    from nms_savecraft import config
    log = config.app_dir() / "errors.log"
    assert not log.is_file() or not log.read_text(encoding="utf-8").strip(), log.read_text(
        encoding="utf-8")
    assert "Traceback" not in out, out[-2000:]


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
    proc = start()
    try:
        code = proc.wait(60)
    finally:
        out = stop(proc)
    assert code != 0
    if not os.environ.get(APP_ENV):     # a windowed kit launcher has no output to read
        assert "NMSSAVECRAFT_TEST_SAVES" in out, out[-2000:]
