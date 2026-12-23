"""The macOS kit's launcher (packaging/build_posix_kit.MAC_LAUNCHER), run by a POSIX shell with
macOS's tools faked: a Mac user saw nothing at all after macOS ran the app from a temporary copy
without the _runtime folder beside it. Now it says why in a window, finds the folder, clears the
download mark when asked, writes a log, and says when Savecraft stopped with an error."""
from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from .test_build_posix_kit import _builder, _runtime, _windows_kit


def _shell() -> str | None:
    if os.environ.get("NMS_TEST_SH"):                   # another shell, as macOS's /bin/sh
        return os.environ["NMS_TEST_SH"]
    for name in ("dash", "sh"):
        found = shutil.which(name)
        if found and "system32" not in found.lower():      # never WSL's
            return found
    return None


SH = _shell()
pytestmark = pytest.mark.skipif(SH is None, reason="no POSIX shell here")

STUB = """#!/bin/sh
printf '%s\\n' "{name} $*" >>"$CALLS"
{body}
"""


def _stub(folder: Path, name: str, body: str = "") -> None:
    path = folder / name
    path.write_text(STUB.format(name=name, body=body), encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.fixture
def mac(tmp_path):
    """The macOS kit extracted, its Python a stub; fake osascript, sysctl, xattr and sw_vers."""
    b = _builder()
    out = b.build(_windows_kit(tmp_path), _runtime(tmp_path), tmp_path / "out", "9.9.9",
                  b.TARGETS["macos"])
    with tarfile.open(out, "r:gz") as tar:
        tar.extractall(tmp_path / "kits", filter="tar")
    kit = tmp_path / "kits" / "NMSSavecraft-9.9.9"
    python = kit / "_runtime" / "python" / "bin" / "python3"
    python.unlink()
    _stub(python.parent, "python3", 'echo "an error line" >&2; exit "${PY_RC:-0}"')
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    _stub(bin_, "osascript", '''case "$*" in
  *"choose folder"*) printf '%s/\\n' "$PICKED" ;;
  *"cancel button"*) exit "${ASK_RC:-0}" ;;
esac''')
    _stub(bin_, "sysctl", 'echo "${ARM:-1}"')
    _stub(bin_, "xattr", '[ "$1" = -p ] && [ -n "${MARKED:-}" ] && [ ! -e "$CALLS.cleared" ] && exit 0\n'
                         '[ "$1" = -dr ] && touch "$CALLS.cleared" && exit 0\nexit 1')
    _stub(bin_, "sw_vers", "echo 15.2")
    home = tmp_path / "home"
    home.mkdir()

    def run(script: Path, **env) -> tuple[int, list[str], str]:
        calls = tmp_path / "calls.txt"
        calls.unlink(missing_ok=True)
        full = {**os.environ, "PATH": f"{bin_.as_posix()}{os.pathsep}{os.environ['PATH']}",
                "HOME": home.as_posix(), "CALLS": calls.as_posix(), "PICKED": kit.as_posix(),
                **env}
        done = subprocess.run([SH, script.as_posix()], env=full, capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
        log = home / "Library" / "Logs" / "NMS Savecraft" / "launch.log"
        return done.returncode, lines, log.read_text(encoding="utf-8") if log.exists() else ""
    return kit, run, home, tmp_path


def _ran(calls):
    return [c for c in calls if c.startswith("python3")]


def test_the_app_in_its_folder_starts_savecraft_and_logs_it(mac):
    kit, run, _home, _tmp = mac
    rc, calls, log = run(kit / "NMSSavecraft.app" / "Contents" / "MacOS" / "NMSSavecraft")
    assert rc == 0 and _ran(calls) == ["python3 -m nms_savecraft"]
    assert not [c for c in calls if c.startswith("osascript")]     # no window
    assert "running" in log and "an error line" in log and "ended: 0" in log


def test_a_temporary_copy_of_the_app_asks_for_its_folder_once(mac):
    kit, run, home, tmp = mac
    moved = tmp / "AppTranslocation" / "ABC" / "d"
    shutil.copytree(kit / "NMSSavecraft.app", moved / "NMSSavecraft.app")
    script = moved / "NMSSavecraft.app" / "Contents" / "MacOS" / "NMSSavecraft"
    rc, calls, log = run(script)
    assert rc == 0 and _ran(calls)
    asked = [c for c in calls if c.startswith("osascript")]
    assert len(asked) == 2 and "temporary copy" in log and "choose folder" in asked[1]
    kept = home / "Library" / "Application Support" / "NMS Savecraft" / "kit-folder.txt"
    assert kept.read_text(encoding="utf-8").strip() == kit.as_posix()
    rc, calls, _log = run(script)                       # the folder remembered: no question
    assert rc == 0 and _ran(calls) and not [c for c in calls if c.startswith("osascript")]


def test_an_app_moved_away_alone_says_so_and_cancel_starts_nothing(mac):
    kit, run, _home, tmp = mac
    shutil.copytree(kit / "NMSSavecraft.app", tmp / "Applications" / "NMSSavecraft.app")
    rc, calls, log = run(tmp / "Applications" / "NMSSavecraft.app" / "Contents" / "MacOS" /
                         "NMSSavecraft", ASK_RC="1")
    assert rc == 1 and not _ran(calls) and "Keep the app in the folder it came in" in log


def test_a_folder_still_marked_as_downloaded_is_cleared_when_asked(mac):
    kit, run, _home, _tmp = mac
    rc, calls, log = run(kit / "NMSSavecraft", MARKED="1")
    assert rc == 0 and _ran(calls)
    assert any(c.startswith("xattr -dr com.apple.quarantine") for c in calls)
    assert "cleared the download mark" in log
    rc, calls, _log = run(kit / "NMSSavecraft", MARKED="1", ASK_RC="1")
    assert rc == 0                                       # cleared already: asked no more


def test_an_intel_mac_is_told_the_kit_is_for_apple_silicon(mac):
    kit, run, _home, _tmp = mac
    rc, calls, log = run(kit / "NMSSavecraft", ARM="0")
    assert rc == 1 and not _ran(calls) and "Apple silicon" in log


def test_savecraft_stopping_with_an_error_is_said_with_the_log(mac):
    kit, run, _home, _tmp = mac
    rc, calls, log = run(kit / "NMSSavecraft", PY_RC="3")
    assert rc == 3 and "stopped (code 3)" in log and "launch.log" in log
    assert [c for c in calls if c.startswith("osascript")]


def test_the_linux_kit_keeps_its_own_launcher():
    b = _builder()
    text = b.launcher(b.TARGETS["linux"], "").decode()
    assert "osascript" not in text and "-m nms_savecraft" in text
    mac_text = b.launcher(b.TARGETS["macos"], "/../../..").decode()
    assert '"$(dirname -- "$self")"/../../.. ' in mac_text and "@UP@" not in mac_text
