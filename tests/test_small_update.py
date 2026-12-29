"""Small updates: which update kits lead to a new version, the new version put together from
them and the installed files, and the whole zip whenever they do not do."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import zipfile
from pathlib import Path

import pytest

from nms_savecraft import smallupdate, updates

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the Windows kit; Linux has "
                                                         "test_linux_update.py")
ROOT = Path(__file__).resolve().parents[1]
SITE = "https://github.com/GoodGuysFree/nms-savecraft/releases/download"


def _load(path: str):
    spec = importlib.util.spec_from_file_location(Path(path).stem, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = _load("packaging/build_update_kit.py")


def _release(old: str, new: str, size: int = 1000, **asset) -> dict:
    name = smallupdate.kit_name(old, new)
    return {"tag_name": f"v{new}", "assets": [
        {"name": f"NMSSavecraft-{new}-windows.zip", "size": 160_000_000,
         "browser_download_url": f"{SITE}/v{new}/a.zip"},
        {"name": name, "size": size, "digest": "sha256:" + "a" * 64,
         "browser_download_url": f"{SITE}/v{new}/{name}", **asset}]}


def _names(kits) -> list[tuple[str, str]]:
    return [(k.old, k.new) for k in kits]


# --- which kits ----------------------------------------------------------------

LIST = [_release("0.1.4", "0.2.0"), _release("0.1.3", "0.1.4"), _release("0.1.2", "0.1.3")]


def test_every_kit_between_the_two_versions_in_order():
    assert _names(smallupdate.plan(LIST, "0.1.2", "0.1.4")) == [("0.1.2", "0.1.3"),
                                                               ("0.1.3", "0.1.4")]
    assert _names(smallupdate.plan(LIST, "0.1.3", "0.2.0")) == [("0.1.3", "0.1.4"),
                                                               ("0.1.4", "0.2.0")]


@pytest.mark.parametrize("current, target", [
    ("0.1.2", "1.0.0"), ("0.1.2", "0.3.0"), ("0.1.4", "0.1.4"), ("0.2.0", "0.1.4"),
    ("0.1.1", "0.1.4"), ("", "0.1.4")])
def test_versions_too_far_apart_or_not_linked_take_the_whole_zip(current, target):
    releases = [*LIST, _release("0.1.2", "1.0.0"), _release("0.1.2", "0.3.0")]
    assert smallupdate.plan(releases, current, target) == ()


def test_a_release_on_the_way_without_a_kit_takes_the_whole_zip():
    gap = {"tag_name": "v0.1.3", "assets": LIST[2]["assets"][:1]}
    assert smallupdate.plan([LIST[1], gap], "0.1.2", "0.1.4") == ()


def test_kits_over_50_mb_together_take_the_whole_zip():
    half = smallupdate.MAX_TOTAL // 2
    fits = [_release("0.1.2", "0.1.3", half), _release("0.1.3", "0.1.4", half)]
    over = [fits[0], _release("0.1.3", "0.1.4", half + 1)]
    assert len(smallupdate.plan(fits, "0.1.2", "0.1.4")) == 2
    assert smallupdate.plan(over, "0.1.2", "0.1.4") == ()


@pytest.mark.parametrize("asset", [
    {"digest": None}, {"digest": "sha256:short"}, {"size": 0}, {"size": "9"},
    {"browser_download_url": "https://cdn.example.com/x.update"},
    {"name": "NMSSavecraft-0.1.2-to-0.1.3-linux-x86_64.update"},
    {"name": "NMSSavecraft-0.1.2-to-0.1.9-windows.update"}, {"name": None}])
def test_a_kit_that_cannot_be_checked_or_is_another_s_is_not_used(asset):
    assert smallupdate.plan([_release("0.1.2", "0.1.3", **asset)], "0.1.2", "0.1.3") == ()


@pytest.mark.parametrize("payload", [None, {}, [None, 3, {"tag_name": 5}],
                                     [{"tag_name": "v0.1.3", "assets": [None, 4]}]])
def test_a_list_of_another_shape_has_no_kits(payload):
    assert smallupdate.plan(payload, "0.1.2", "0.1.3") == ()


def test_drafts_and_pre_releases_are_not_used():
    for mark in ("draft", "prerelease"):
        assert smallupdate.plan([{**LIST[2], mark: True}], "0.1.2", "0.1.3") == ()


def test_an_older_updater_still_finds_the_zip():
    """0.1.0 and 0.1.1 take a release's first .zip."""
    assert not smallupdate.kit_name("0.1.2", "0.1.3").endswith(".zip")
    assert updates._pick_asset({"assets": LIST[2]["assets"][::-1]})[1].endswith("windows.zip")


# --- the check ------------------------------------------------------------------


def _check(monkeypatch, releases):
    latest = {"tag_name": "v0.1.3", "assets": LIST[2]["assets"]}

    def get(url, timeout):
        if url == updates.API_LATEST:
            return latest
        if isinstance(releases, Exception):
            raise releases
        return releases
    monkeypatch.setattr(updates, "_get_json", get)
    monkeypatch.setattr(updates, "can_install", lambda r=None: (True, ""))
    return updates.check("0.1.2")


def test_the_check_finds_the_kits_and_their_size(monkeypatch):
    found = _check(monkeypatch, LIST)
    assert _names(found.kits) == [("0.1.2", "0.1.3")]
    assert found.download_size == 1000 and found.asset_size == 160_000_000


@pytest.mark.parametrize("answer", [updates.UpdateCheckError("offline"), {"message": "x"}, []])
def test_no_list_of_releases_leaves_the_whole_zip(monkeypatch, answer):
    found = _check(monkeypatch, answer)
    assert found.kits == () and found.download_size == 160_000_000 and found.has_asset


# --- putting the new version together ---------------------------------------------

PICTURE = b"picture" * 5000
BIG = bytes(range(256)) * 400


def _tree(version: str, build: str, **more: bytes) -> dict[str, bytes]:
    return {
        "NMSSavecraft.exe": b"MZ launcher", "README.txt": f"readme {version}".encode(),
        "_runtime/app/nms_savecraft/__init__.py": f'__version__ = "{version}"\n'.encode(),
        f"_runtime/nmsdata/pictures/{build}/ship.png": PICTURE,
        "_runtime/nmsdata/icons/a.png": BIG, "_runtime/nmsdata/icons/b.png": BIG,
        "_runtime/empty.txt": b"", **{k.replace("__", "/"): v for k, v in more.items()}}


V2 = _tree("0.1.2", "100", gone=b"dropped later")
V3 = _tree("0.1.3", "200", _runtime__new3=b"came in 0.1.3", _runtime__brief=b"0.1.3 only")
V4 = _tree("0.1.4", "200", _runtime__new3=b"came in 0.1.3", _runtime__new4=b"came in 0.1.4")
del V4["_runtime/empty.txt"]


def _lay(root: Path, tree: dict[str, bytes]) -> Path:
    for path, data in tree.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    return root


def _read(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def _zip(where: Path, version: str, tree: dict[str, bytes]) -> Path:
    path = where / f"NMSSavecraft-{version}-windows.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in tree.items():
            z.writestr(f"NMSSavecraft/{name}", data)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n", encoding="utf-8")
    return path


class World:
    """An installed 0.1.2, and a GitHub with 0.1.3 and 0.1.4."""

    def __init__(self, tmp_path: Path, monkeypatch):
        self.install = _lay(tmp_path / "installed", V2)
        self.work = tmp_path / "work"
        site = tmp_path / "site"
        site.mkdir()
        zips = {v: _zip(site, v, t) for v, t in (("0.1.2", V2), ("0.1.3", V3), ("0.1.4", V4))}
        self.kits = (builder.make(zips["0.1.2"], zips["0.1.3"], site),
                     builder.make(zips["0.1.3"], zips["0.1.4"], site))
        self.zip = zips["0.1.4"]
        self.files = {f"{SITE}/{p.name}": p for p in (*self.kits, self.zip)}
        self.asked: list[str] = []

        def download(url, dest, progress=None, timeout=None):
            data = self.files[url].read_bytes()
            self.asked.append(self.files[url].name)
            Path(dest).write_bytes(data)
            if progress:
                progress(0, len(data))
                progress(len(data), len(data))
            return Path(dest)
        monkeypatch.setattr(updates, "download", download)
        monkeypatch.setattr(updates, "verify_signature", lambda exe: None)

    def kit(self, path: Path) -> smallupdate.Kit:
        _, old, _, new, _ = path.stem.split("-")
        return smallupdate.Kit(old, new, f"{SITE}/{path.name}", path.name, path.stat().st_size,
                               hashlib.sha256(path.read_bytes()).hexdigest())

    def release(self) -> updates.Release:
        return updates.Release("0.1.4", "https://github.com/x", asset_name=self.zip.name,
                               asset_url=f"{SITE}/{self.zip.name}",
                               asset_size=self.zip.stat().st_size,
                               asset_sha256=hashlib.sha256(self.zip.read_bytes()).hexdigest(),
                               kits=tuple(self.kit(p) for p in self.kits))

    def prepare(self, release=None, **kw):
        return updates.prepare(release or self.release(), self.install, workdir=self.work,
                               pid=4242, **kw)

    def remake(self, path: Path, change) -> None:
        """Rewrite a kit on the site, its digest too (a kit made wrong, not one damaged)."""
        with zipfile.ZipFile(path) as z:
            held = {n: z.read(n) for n in z.namelist()}
        change(held)
        with zipfile.ZipFile(path, "w") as z:
            for name, data in held.items():
                z.writestr(name, data)


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def test_a_kit_holds_only_what_is_new(world):
    with zipfile.ZipFile(world.kits[0]) as z:
        held = {z.read(n) for n in z.namelist() if n.startswith("files/")}
    assert held == {V3["README.txt"], V3["_runtime/app/nms_savecraft/__init__.py"],
                    b"came in 0.1.3", b"0.1.3 only"}     # not the pictures, in a new folder


def test_two_versions_behind_gives_exactly_the_new_version(world):
    staged = world.prepare()
    assert _read(staged.app_dir) == V4 and staged.version == "0.1.4"
    assert world.asked == [world.kits[1].name, world.kits[0].name]
    assert _read(world.install) == V2                   # only read


def test_progress_counts_all_the_kits(world):
    seen = []
    world.prepare(progress=lambda done, total: seen.append((done, total)))
    total = world.release().download_size
    assert {t for _, t in seen} == {total} and seen[-1][0] == total
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)


def _steps(world, release=None) -> list[tuple[str, int, int]]:
    seen: list[tuple[str, int, int]] = []
    world.prepare(release, stage=lambda step, done, total: seen.append((step, done, total)))
    return seen


def _order(seen) -> list[str]:
    names: list[str] = []
    for step, _, _ in seen:
        if not names or names[-1] != step:
            names.append(step)
    return names


@pytest.mark.skipif(os.name != "nt", reason="the Windows way: the signature is checked")
def test_the_steps_after_the_download_are_said_one_by_one(world):
    seen = _steps(world)
    assert _order(seen) == [updates.STEP_CHECK_DOWNLOAD, updates.STEP_INSTALLED,
                            updates.STEP_CHECK_DOWNLOAD, updates.STEP_ASSEMBLE,
                            updates.STEP_SIGNATURE]
    counted = [(d, t) for s, d, t in seen if s in (updates.STEP_INSTALLED, updates.STEP_ASSEMBLE)]
    assert counted and all(0 <= d < t for d, t in counted)


@pytest.mark.skipif(os.name != "nt", reason="the Windows way: the zip is unpacked file by file")
def test_the_whole_zip_counts_the_files_it_unpacks(world):
    from dataclasses import replace
    seen = _steps(world, replace(world.release(), kits=()))
    assert _order(seen) == [updates.STEP_CHECK_DOWNLOAD, updates.STEP_UNPACK,
                            updates.STEP_SIGNATURE]
    assert all(0 <= d < t for s, d, t in seen if s == updates.STEP_UNPACK)


def test_an_older_kit_nothing_needs_is_not_downloaded(world):
    _lay(world.install, {"_runtime/new3": b"came in 0.1.3"})
    assert _read(world.prepare().app_dir) == V4
    assert world.asked == [world.kits[1].name]


def test_the_user_s_own_files_and_folders_are_left_out(world):
    _lay(world.install, {"mine/notes.txt": b"came in 0.1.3", "my.txt": b"mine"})
    assert _read(world.prepare().app_dir) == V4
    assert len(world.asked) == 2                        # mine/ was not even looked in


def _whole(world, **kw) -> None:
    """The kits did not do: the whole zip came, and the result is the same."""
    staged = world.prepare(**kw)
    assert world.asked[-1] == world.zip.name
    assert _read(staged.app_dir) == V4


def test_an_installed_file_that_is_missing_takes_the_whole_zip(world):
    (world.install / "_runtime/nmsdata/pictures/100/ship.png").unlink()
    _whole(world)


def test_an_installed_file_that_was_changed_takes_the_whole_zip(world):
    path = world.install / "_runtime/nmsdata/pictures/100/ship.png"
    path.write_bytes(b"X" + PICTURE[1:])                 # the same size
    _whole(world)


def test_a_kit_that_is_not_the_one_github_has_takes_the_whole_zip(world):
    release = world.release()
    data = world.kits[1].read_bytes()
    world.kits[1].write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    _whole(world, release=release)


def test_a_download_that_fails_takes_the_whole_zip(world, monkeypatch):
    real = updates.download

    def download(url, dest, **kw):
        if url.endswith(".update"):
            raise updates.UpdateInstallError("HTTP 404")
        return real(url, dest, **kw)
    monkeypatch.setattr(updates, "download", download)
    _whole(world)


def test_content_that_is_not_what_the_list_says_takes_the_whole_zip(world):
    def change(held):
        name = next(n for n, d in held.items() if d == b"came in 0.1.4")
        held[name] = b"something else"
    world.remake(world.kits[1], change)
    _whole(world)


@pytest.mark.parametrize("path", [
    "../evil.txt", "/evil.txt", "C:/evil.txt", "a\\..\\evil.txt", "_runtime/../../evil.txt",
    "a/./b", "a//b", "name:stream", "dots../x", "", None, "readme.TXT"])
def test_a_list_with_a_path_it_should_not_have_takes_the_whole_zip(world, path):
    def change(held):
        data = json.loads(held[smallupdate.MANIFEST])
        data["files"].append([path, hashlib.sha256(b"").hexdigest(), 0])
        held[smallupdate.MANIFEST] = json.dumps(data).encode()
    world.remake(world.kits[1], change)
    _whole(world)
    assert not list(world.work.parent.rglob("evil.txt"))


@pytest.mark.parametrize("key, value", [
    ("format", 2), ("platform", "linux"), ("version", "0.1.5"), ("from", "0.1.1"),
    ("files", [])])
def test_a_kit_of_another_kind_takes_the_whole_zip(world, key, value):
    def change(held):
        held[smallupdate.MANIFEST] = json.dumps(
            {**json.loads(held[smallupdate.MANIFEST]), key: value}).encode()
    world.remake(world.kits[1], change)
    _whole(world)


def test_the_signature_is_checked_on_a_version_put_together_too(world, monkeypatch):
    def refuse(exe):
        raise updates.UpdateInstallError("bad signature")
    monkeypatch.setattr(updates, "verify_signature", refuse)
    with pytest.raises(updates.UpdateInstallError, match="bad signature"):
        world.prepare()
    assert not list(world.work.parent.glob("*.cmd"))


# --- making a kit ------------------------------------------------------------------


def test_a_kit_is_made_only_from_zips_that_match_their_checksums(world, tmp_path):
    old = tmp_path / "site" / "NMSSavecraft-0.1.2-windows.zip"
    with pytest.raises(ValueError, match="not newer"):
        builder.make(world.zip, old, tmp_path)
    old.write_bytes(old.read_bytes() + b"x")
    with pytest.raises(ValueError, match="does not match"):
        builder.make(old, world.zip, tmp_path)


def _repo(tmp_path: Path, *versions: str) -> Path:
    (tmp_path / "dist").mkdir()
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n" + "\n".join(
        f"## {v} - 2026-12-12\n\n- A thing.\n  - Its detail.\n" for v in versions),
        encoding="utf-8")
    return tmp_path


def test_the_release_tool_makes_the_kit_from_the_release_before(tmp_path, monkeypatch):
    release = _load("tools/release.py")
    root = _repo(tmp_path, "0.1.4", "0.1.3", "0.1.1")
    with pytest.raises(release.ReleaseError, match="0.1.3-windows.zip"):
        release.update_kit("0.1.4", root)
    _zip(root / "dist", "0.1.3", V3)
    _zip(root / "dist", "0.1.4", V4)
    kit = release.update_kit("0.1.4", root)
    assert kit.name == "NMSSavecraft-0.1.3-to-0.1.4-windows.update"
    text = release.publish_commands("0.1.4", [kit])
    assert f"dist/{kit.name} dist/{kit.name}.sha256" in text
    monkeypatch.setattr(smallupdate, "MAX_TOTAL", 10)
    assert release.update_kit("0.1.4", root) is None and not kit.exists()
    assert release.update_kit("0.1.3", root) is None      # 0.1.1 cannot use one


def test_the_release_tool_makes_mac_kits_only_from_a_mac_kit_that_can_update(tmp_path):
    """A Mac updates itself from 0.1.8: an update kit from an older Mac kit has no use."""
    release = _load("tools/release.py")
    assert "macos-arm64.tar.gz" in release.UPDATED_KITS
    root = _repo(tmp_path, "0.1.8", "0.1.7", "0.1.6")
    assert release.update_kit("0.1.8", root, "macos-arm64.tar.gz") is None
