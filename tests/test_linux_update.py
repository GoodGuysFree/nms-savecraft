"""Installing an update on Linux. What needs a real Linux (the script, the lock, modes and
links) runs only there; the rest anywhere."""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

from nms_savecraft import posixswap, smallupdate, updates

from .test_small_update import SITE, _read, builder

linux = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux")
KEY = "linux-x86_64"


@pytest.fixture
def on_linux(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: KEY)


def _tree(version: str) -> dict:
    return {"NMSSavecraft": (f"#!/bin/sh\necho {version} >>started\nsleep 2\n".encode(), 0o755),
            "README.txt": (f"readme {version}".encode(), 0o644),
            "_runtime/app/nms_savecraft/__init__.py": (f'__version__ = "{version}"\n'.encode(), 0o644),
            "_runtime/python/bin/python3.12": (b"#!/bin/sh\nexit 0\n", 0o755),
            "_runtime/python/bin/python3": "python3.12",
            "_runtime/python/share/E/x": (b"upper", 0o644),
            "_runtime/python/share/e/x": (b"lower", 0o644),
            "_runtime/python/share/l": "e/x", f"_runtime/new{version}": (b"new", 0o644)}


def _tar(where: Path, version: str, tree: dict | None = None) -> Path:
    path = where / f"NMSSavecraft-{version}-{KEY}.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for name, held in (tree or _tree(version)).items():
            info = tarfile.TarInfo(f"NMSSavecraft-{version}/{name}")
            if isinstance(held, str):
                info.type, info.linkname = tarfile.SYMTYPE, held
                tar.addfile(info)
            else:
                info.size, info.mode = len(held[0]), held[1]
                tar.addfile(info, io.BytesIO(held[0]))
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n", encoding="utf-8")
    return path


# --- anywhere -------------------------------------------------------------------


def test_each_system_takes_its_own_kit(monkeypatch):
    payload = {"assets": [{"name": f"a-{end}", "size": 5, "digest": "sha256:" + "b" * 64,
                           "browser_download_url": f"{SITE}/a-{end}"}
                          for end in ("linux-x86_64.tar.gz", "linux-x86_64.tar.gz.sha256",
                                      "macos-arm64.tar.gz", "windows.zip")]}
    for key, end in ((KEY, "linux-x86_64.tar.gz"), ("windows", "windows.zip"),
                     ("macos-arm64", "macos-arm64.tar.gz")):
        monkeypatch.setattr(updates, "platform_key", lambda key=key: key)
        assert updates._pick_asset(payload)[1:] == (f"a-{end}", 5, "b" * 64)


@pytest.mark.parametrize("system, machine, key", [
    ("darwin", "arm64", "macos-arm64"),     # the Apple silicon kit updates itself (0.1.8)
    ("darwin", "x86_64", ""),               # an Intel Mac has no kit, so no updater
    ("linux", "x86_64", "linux-x86_64"),
    ("linux", "aarch64", ""),
])
def test_each_system_s_updater_and_which_have_none(monkeypatch, system, machine, key):
    if os.name == "nt":
        monkeypatch.setattr(os, "name", "posix")
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(updates.platform, "machine", lambda: machine)
    assert updates.platform_key() == key


def test_a_system_with_no_updater_says_so(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "")
    ok, why = updates.can_install()
    assert not ok and "on this system" in why


def test_a_linux_kit_lists_programs_and_links_and_names_differing_by_case(tmp_path, on_linux):
    import json
    import zipfile
    kit = builder.make(_tar(tmp_path, "0.1.2"), _tar(tmp_path, "0.1.3"), tmp_path)
    assert kit.name == "NMSSavecraft-0.1.2-to-0.1.3-linux-x86_64.update"
    with zipfile.ZipFile(kit) as z:
        data = json.loads(z.read(smallupdate.MANIFEST))
        held = smallupdate._read_manifest(z, smallupdate.Kit("0.1.2", "0.1.3", "", "", 1, ""))
    assert data["programs"] == ["NMSSavecraft", "_runtime/python/bin/python3.12"]
    assert held.links == [("_runtime/python/bin/python3", "python3.12"),
                          ("_runtime/python/share/l", "e/x")]
    assert {"_runtime/python/share/E/x", "_runtime/python/share/e/x"} <= {f.path for f in held.files}


@pytest.mark.parametrize("path, target, inside", [
    ("a/b", "c", True), ("a/b", "../c", True), ("a/b", "../../c", False), ("b", "..", False),
    ("a/b", "/etc/passwd", False), ("a/b", "", False), ("a/b", "x/../../../c", False)])
def test_a_link_may_only_lead_into_the_kit(path, target, inside):
    assert smallupdate.link_stays_inside(path, target) is inside


def test_kits_for_two_systems_are_not_mixed(tmp_path):
    from .test_small_update import V2, _zip
    with pytest.raises(ValueError, match="different systems"):
        builder.make(_zip(tmp_path, "0.1.2", V2), _tar(tmp_path, "0.1.3"), tmp_path)


def test_the_runtime_is_the_last_part_put_in_place(tmp_path):
    for name in ("_runtime", "zz", "NMSSavecraft"):
        (tmp_path / name).mkdir()
    assert posixswap.names(tmp_path) == ["NMSSavecraft", "zz", "_runtime"]


# --- on Linux -------------------------------------------------------------------


@pytest.fixture
def world(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    tars = [_tar(site, v) for v in ("0.1.2", "0.1.3", "0.1.4")]
    with tarfile.open(tars[0]) as tar:
        tar.extractall(tmp_path, filter="data")
    root = (tmp_path / "NMSSavecraft-0.1.2").rename(tmp_path / "my folder")
    (root / "mine.txt").write_text("mine")
    kits = []
    for a, b in zip(tars, tars[1:]):
        path = builder.make(a, b, site)
        _, old, _, new, *_ = path.name.split("-")
        kits.append(smallupdate.Kit(old, new, f"{SITE}/{path.name}", path.name,
                                    path.stat().st_size, smallupdate._hash(path)))
    asked: list[str] = []

    def download(url, dest, progress=None, timeout=None):
        asked.append(url.rsplit("/", 1)[-1])
        shutil.copyfile(site / asked[-1], dest)
        return Path(dest)
    monkeypatch.setattr(updates, "download", download)
    monkeypatch.setattr(posixswap, "_lock", None)
    monkeypatch.setattr(posixswap, "_preparing", False)
    release = updates.Release("0.1.4", "x", asset_url=f"{SITE}/{tars[2].name}",
                              asset_sha256=smallupdate._hash(tars[2]), kits=tuple(kits))
    yield root, release, asked
    if posixswap._lock is not None:
        os.close(posixswap._lock)


def _swap(root: Path, staged, broken: str = "") -> None:
    """The script, run as the hand-over runs it; ``broken``: a part the new version lacks."""
    if broken:
        new = staged.app_dir / broken
        shutil.rmtree(new) if new.is_dir() else new.unlink()
    parts = [*posixswap.names(staged.app_dir), *([broken] if broken else [])]
    subprocess.run(["/bin/sh", str(staged.script), str(root), updates.LAUNCHER, *parts],
                   stdin=subprocess.DEVNULL, timeout=30)


@linux
@pytest.mark.parametrize("small", [True, False])
def test_the_new_version_is_put_in_place_and_started(world, small):
    from dataclasses import replace
    root, release, asked = world
    staged = updates.prepare(release if small else replace(release, kits=()), root)
    assert updates.staged_version(root) == "0.1.2"          # nothing changed yet
    assert all(a.endswith(".update") for a in asked) is small
    _swap(root, staged)
    assert updates.staged_version(root) == "0.1.4"
    assert (root / "started").read_text() == "0.1.4\n" and (root / "mine.txt").exists()
    assert os.readlink(root / "_runtime/python/bin/python3") == "python3.12"
    assert (root / "_runtime/python/share/l").read_bytes() == b"lower"
    assert os.access(root / "_runtime/python/bin/python3", os.X_OK)
    assert not os.access(root / "README.txt", os.X_OK) and not (root / "_runtime/new0.1.2").exists()
    posixswap._preparing = False
    posixswap.clean(root)
    assert not (root / posixswap.WORK).exists()


@linux
@pytest.mark.parametrize("broken", ["NMSSavecraft", "_runtime"])
def test_a_step_that_fails_puts_the_old_version_back(world, broken):
    root, release, _ = world
    before = {k: v for k, v in _read(root).items()}
    _swap(root, updates.prepare(release, root), broken)
    after = {k: v for k, v in _read(root).items() if not k.startswith(".update/")}
    assert after.pop("started") == b"0.1.2\n" and after == before
    assert "previous version was put back" in posixswap.take_result(root)
    assert posixswap.take_result(root) == ""


@linux
def test_a_whole_kit_that_is_not_the_one_github_has_is_refused(world):
    from dataclasses import replace
    root, release, _ = world
    for digest in ("", "0" * 64):
        with pytest.raises(updates.UpdateInstallError, match="not the file GitHub has"):
            updates.prepare(replace(release, kits=(), asset_sha256=digest), root)
    assert not (root / posixswap.WORK).exists()


@linux
def test_a_new_version_that_does_not_start_is_not_installed(world, monkeypatch):
    root, release, _ = world
    monkeypatch.setattr(posixswap, "try_out", lambda app: "no libfoo")
    with pytest.raises(updates.UpdateInstallError, match="no libfoo"):
        updates.prepare(release, root)


@linux
def test_another_open_window_stops_the_update(world):
    import fcntl
    root, release, _ = world
    other = os.open(root, os.O_RDONLY)
    fcntl.flock(other, fcntl.LOCK_SH)
    with pytest.raises(updates.UpdateInstallError, match="close it first"):
        updates.prepare(release, root)
    os.close(other)
    staged = updates.prepare(release, root)
    other = os.open(root, os.O_RDONLY)
    fcntl.flock(other, fcntl.LOCK_SH)
    with pytest.raises(updates.UpdateInstallError, match="close it first"):
        updates.launch(staged)
    os.close(other)


@linux
def test_the_hand_over_waits_for_savecraft_to_end(world, tmp_path):
    """A real process prepares nothing but hands over, stays a while, and ends."""
    root, release, _ = world
    staged = updates.prepare(release, root)
    code = ("import sys,time; from pathlib import Path; from nms_savecraft import posixswap as p;"
            "p.launch(*map(Path, sys.argv[1:4]), 'NMSSavecraft'); time.sleep(2)")
    os.close(posixswap._lock)
    posixswap._lock = None
    app = subprocess.Popen([sys.executable, "-c", code, staged.script, staged.app_dir, root])
    time.sleep(1.2)
    assert updates.staged_version(root) == "0.1.2" and app.poll() is None
    app.wait(20)
    for _ in range(100):
        if (root / "started").exists():
            break
        time.sleep(0.1)
    assert updates.staged_version(root) == "0.1.4"
    assert posixswap.alone(root)        # the new one, still running, did not inherit the lock


@linux
@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root may write anywhere")
def test_a_folder_the_user_cannot_change_is_said(world):
    root, _, _ = world
    assert posixswap.blocked(root) == ""
    (root / "_runtime").chmod(0o555)
    try:
        assert "cannot be changed" in posixswap.blocked(root)
    finally:
        (root / "_runtime").chmod(0o755)


@linux
def test_the_old_files_a_failed_update_kept_are_never_cleaned_away(tmp_path):
    """Review 2 B1: the message names .update/old after a rollback that failed; the clean-up
    at the next start must not delete them."""
    work = tmp_path / posixswap.WORK
    (work / "old" / "_runtime").mkdir(parents=True)
    (work / posixswap.KEPT).write_text("", encoding="utf-8")
    posixswap._preparing = False
    posixswap.clean(tmp_path)
    assert (work / "old" / "_runtime").is_dir()


# --- macOS: the Linux updater on the Apple silicon kit (not yet tried on a Mac) ---------------

MAC = "macos-arm64"


def _mac_tar(where: Path, version: str, tree: dict | None = None) -> Path:
    """A macOS kit: the folder's launcher, the runtime, and NMSSavecraft.app beside them."""
    tree = dict(tree if tree is not None else _tree(version))
    tree["NMSSavecraft.app/Contents/Info.plist"] = (b"<plist/>", 0o644)
    tree["NMSSavecraft.app/Contents/MacOS/NMSSavecraft"] = (b"#!/bin/sh\nexit 0\n", 0o755)
    path = _tar(where, version, tree)
    mac = path.with_name(path.name.replace(KEY, MAC))
    path.replace(mac)
    path.with_name(path.name + ".sha256").unlink()
    mac.with_name(mac.name + ".sha256").write_text(
        f"{hashlib.sha256(mac.read_bytes()).hexdigest()}  {mac.name}\n", encoding="utf-8")
    return mac


def test_a_mac_kit_unpacks_with_its_app_and_the_runtime_goes_in_last(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "LAUNCHER", "NMSSavecraft")     # the Mac's, off a Mac too
    app_dir = updates.unpack_tar(_mac_tar(tmp_path, "0.1.8"), tmp_path / "unpacked")
    assert (app_dir / "NMSSavecraft.app" / "Contents" / "MacOS" / "NMSSavecraft").is_file()
    names = posixswap.names(app_dir)
    assert "NMSSavecraft.app" in names and names[-1] == "_runtime"
    assert updates.staged_version(app_dir) == "0.1.8"


def test_a_mac_update_kit_is_made_and_read_with_its_app(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr(updates, "platform_key", lambda: MAC)
    tree = {k: v for k, v in _tree("0.1.8").items() if k != "_runtime/python/share/E/x"}
    newer = {k: v for k, v in _tree("0.1.9").items() if k != "_runtime/python/share/E/x"}
    kit = builder.make(_mac_tar(tmp_path, "0.1.8", tree), _mac_tar(tmp_path, "0.1.9", newer),
                       tmp_path)
    assert kit.name == "NMSSavecraft-0.1.8-to-0.1.9-macos-arm64.update"
    with zipfile.ZipFile(kit) as z:
        held = smallupdate._read_manifest(z, smallupdate.Kit("0.1.8", "0.1.9", "", "", 1, ""))
    assert "NMSSavecraft.app/Contents/MacOS/NMSSavecraft" in held.programs
    assert ("_runtime/python/bin/python3", "python3.12") in held.links


def test_on_a_mac_two_names_that_differ_only_in_case_are_refused(tmp_path, monkeypatch):
    """A Mac's disk, like Windows', takes them for one file: such a kit is not used there."""
    import zipfile
    monkeypatch.setattr(updates, "platform_key", lambda: MAC)
    kit = builder.make(_mac_tar(tmp_path, "0.1.8"), _mac_tar(tmp_path, "0.1.9"), tmp_path)
    with zipfile.ZipFile(kit) as z, pytest.raises(updates.UpdateInstallError, match="should not"):
        smallupdate._read_manifest(z, smallupdate.Kit("0.1.8", "0.1.9", "", "", 1, ""))


def test_a_mac_kit_is_not_taken_for_a_linux_one(tmp_path, on_linux):
    import zipfile
    kit = builder.make(_mac_tar(tmp_path, "0.1.8"), _mac_tar(tmp_path, "0.1.9"), tmp_path)
    with zipfile.ZipFile(kit) as z, pytest.raises(updates.UpdateInstallError, match="not the kit"):
        smallupdate._read_manifest(z, smallupdate.Kit("0.1.8", "0.1.9", "", "", 1, ""))
