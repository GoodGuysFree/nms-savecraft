"""Install update on Windows puts the new version in place with Savecraft's own signed Python
(winswap.py), not a .cmd script: an antivirus that guards folders (Norton 360 over Documents)
asked before an unknown script changed files there. The same steps and guarantees as the batch:
on made-up kits in temp folders; nothing real is installed or started."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from nms_savecraft import updates, winswap

_TOP = ("NMSSavecraft.exe", "NMSSavecraft-console.exe", "python312.dll", "python3.dll",
        "python312._pth")


def _kit(root: Path, tag: str) -> Path:
    root.mkdir(parents=True)
    for name in _TOP:
        (root / name).write_text(f"{tag} {name}", encoding="utf-8")
    pkg = root / "_runtime" / "app" / "nms_savecraft"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{tag}"\n', encoding="utf-8")
    return root


def _says(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def _swap(tmp_path, **kw) -> tuple[winswap.Swap, Path, list]:
    old = _kit(tmp_path / "installed", "old")
    new = _kit(tmp_path / "work" / "unpacked" / "NMSSavecraft", "new")
    started = []
    swap = winswap.Swap(pid=4242, src=new, dst=old, work=tmp_path / "work",
                        log=tmp_path / "u.log", image="NMSSavecraft.exe",
                        say=lambda text: None, start=started.append,
                        alive=kw.pop("alive", lambda pid: False), pause=lambda s: None, **kw)
    return swap, old, started


def test_it_installs_every_file_starts_the_new_version_and_tidies_up(tmp_path):
    swap, installed, started = _swap(tmp_path)
    assert swap.run() == 0
    for name in _TOP:
        assert _says(installed, name) == f"new {name}"
    assert updates.staged_version(installed) == "new"
    assert not (installed / winswap.OLD).exists() and not (installed / winswap.NEW).exists()
    assert not (tmp_path / "work").exists()
    assert started == [installed / "NMSSavecraft.exe"] and swap.said == []
    text = (tmp_path / "u.log").read_text(encoding="utf-8")
    assert "Installed." in text and "winswap" in text


def test_an_app_that_never_closes_calls_it_off_with_nothing_touched(tmp_path):
    swap, installed, started = _swap(tmp_path, alive=lambda pid: True, wait_tries=3)
    assert swap.run() == 1
    assert updates.staged_version(installed) == "old"
    assert _says(installed, "NMSSavecraft.exe") == "old NMSSavecraft.exe"
    assert swap.said and "did not close" in swap.said[0] and started == []
    assert "timed out" in (tmp_path / "u.log").read_text(encoding="utf-8")


def test_the_program_it_ran_as_still_held_is_waited_for(tmp_path, monkeypatch):
    """The process check says gone, but the image cannot be deleted yet: the delete is the gate."""
    swap, installed, _started = _swap(tmp_path, wait_tries=5)
    tries = []
    real_unlink = Path.unlink

    def unlink(self, *a, **k):
        if self.name == "NMSSavecraft.exe" and self.parent == installed and len(tries) < 2:
            tries.append(1)
            raise PermissionError("in use")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", unlink)
    assert swap.run() == 0
    assert len(tries) == 2 and updates.staged_version(installed) == "new"


def test_a_file_that_cannot_be_written_cancels_and_leaves_the_version_as_it_was(tmp_path):
    swap, installed, started = _swap(tmp_path)
    held = installed / "python3.dll"
    os.chmod(held, 0o444)                       # read-only: the copy over it fails
    try:
        assert swap.run() == 1
    finally:
        os.chmod(held, 0o666)
    assert updates.staged_version(installed) == "old"
    for name in _TOP:
        assert _says(installed, name) == f"old {name}"
    assert not (installed / winswap.NEW).exists()
    assert swap.said and "cancelled" in swap.said[0]
    assert started == [installed / "NMSSavecraft.exe"]       # the old version, whole, again


def test_a_failed_swap_puts_the_previous_version_back(tmp_path, monkeypatch):
    swap, installed, started = _swap(tmp_path)
    real_rename = Path.rename

    def rename(self, target):
        if self.name == winswap.NEW:
            raise PermissionError("held")
        return real_rename(self, target)
    monkeypatch.setattr(Path, "rename", rename)
    assert swap.run() == 1
    assert updates.staged_version(installed) == "old"
    assert _says(installed, "NMSSavecraft.exe") == "old NMSSavecraft.exe"
    assert not (installed / winswap.OLD).exists()
    assert swap.said and "previous version was restored" in swap.said[0]
    assert started == [installed / "NMSSavecraft.exe"]


def test_no_backup_of_the_program_stops_before_anything_is_touched(tmp_path):
    swap, installed, started = _swap(tmp_path)
    swap.image = "Missing.exe"
    assert swap.run() == 1
    assert updates.staged_version(installed) == "old" and started == []
    assert swap.said and "could not be prepared" in swap.said[0]


def test_a_version_that_brings_its_own_swap_is_put_in_place_by_its_launcher(tmp_path):
    kit = _kit(tmp_path / "unpacked", "new")
    launcher = kit / updates.LAUNCHER               # NMSSavecraft.exe on Windows (in _TOP),
    if not launcher.exists():                       # NMSSavecraft on a Mac or Linux
        launcher.write_text("new launcher", encoding="utf-8")
    assert not updates.swaps_itself(kit)            # a kit without winswap.py: the batch
    (kit / "_runtime" / "app" / "nms_savecraft" / "winswap.py").write_text("", encoding="utf-8")
    assert updates.swaps_itself(kit)


def test_prepare_writes_the_swap_s_arguments_not_a_script(tmp_path, monkeypatch):
    if os.name != "nt":
        pytest.skip("the Windows way")
    from .test_selfupdate import _fake_install, _release_zip
    import hashlib
    install = _fake_install(tmp_path / "installed", version="0.0.1")
    source = _release_zip(tmp_path / "source.zip", version="9.9.9")
    monkeypatch.setattr(updates, "download",
                        lambda url, dest, progress=None, timeout=None: Path(dest).write_bytes(
                            source.read_bytes()) and Path(dest))
    monkeypatch.setattr(updates, "verify_signature", lambda exe: None)
    monkeypatch.setattr(updates, "swaps_itself", lambda app_dir: True)
    release = updates.Release(
        "9.9.9", "https://github.com/o/r/releases/9",
        asset_url="https://github.com/o/r/releases/download/v9.9.9/a.zip",
        asset_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    staged = updates.prepare(release, install, workdir=tmp_path / "work", pid=4242)
    assert staged.script.suffix == ".json" and staged.script.is_file()
    assert not list(tmp_path.glob("*.cmd"))
    assert updates.swap_command(staged) == [str(staged.app_dir / updates.LAUNCHER), "-m",
                                            "nms_savecraft.winswap", str(staged.script)]


@pytest.mark.skipif(os.name != "nt", reason="the Windows way")
def test_launch_runs_the_new_version_s_launcher_with_no_window(tmp_path, monkeypatch):
    seen = {}

    class FakePopen:
        def __init__(self, args, **kw):
            seen.update(kw, args=args)
    monkeypatch.setattr(updates.subprocess, "Popen", FakePopen)
    args = tmp_path / "nmssavecraft-update-1.json"
    args.write_text("{}", encoding="utf-8")
    staged = updates.StagedUpdate(version="9.9.9", script=args, app_dir=tmp_path / "kit",
                                  install_dir=tmp_path, log=tmp_path / "u.log")
    updates.launch(staged)
    assert seen["args"] == [str(tmp_path / "kit" / updates.LAUNCHER), "-m",
                            "nms_savecraft.winswap", str(args)]
    assert seen["creationflags"] & 0x08000000 and not seen["creationflags"] & 0x00000008
    assert "cmd" not in " ".join(seen["args"]).lower()


@pytest.mark.skipif(os.name != "nt", reason="the Windows way")
def test_the_module_runs_on_its_own_from_its_arguments_file(tmp_path):
    """End to end as the launcher runs it: python -m nms_savecraft.winswap <args.json>."""
    old = _kit(tmp_path / "installed", "old")
    new = _kit(tmp_path / "work" / "unpacked" / "NMSSavecraft", "new")
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    args = winswap.write_args(tmp_path / "a.json", pid=gone.pid, src=new, dst=old,
                              work=tmp_path / "work", log=tmp_path / "u.log",
                              image="NMSSavecraft.exe", launcher="NMSSavecraft.exe")
    done = subprocess.run([sys.executable, "-m", "nms_savecraft.winswap", str(args)],
                          timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert done.returncode == 0
    assert updates.staged_version(old) == "new" and not args.exists()
    log = (tmp_path / "u.log").read_text(encoding="utf-8")
    assert "Installed." in log
    # the made-up launcher is not a program: starting it fails and is noted, nothing else
    assert "could not be started" in log


def test_a_finished_swap_s_leftovers_are_tidied_once_its_process_has_gone(tmp_path):
    entry = tmp_path / f"{updates.TEMP_PREFIX}999999"
    entry.mkdir()
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    (entry / winswap.FINISHED).write_text(str(gone.pid), encoding="utf-8")
    import time
    assert not updates._in_use(entry, time.time())          # even though it changed just now
    (entry / winswap.FINISHED).write_text(str(os.getpid()), encoding="utf-8")
    assert updates._in_use(entry, time.time())              # its swapper still runs
