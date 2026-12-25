"""The Linux and macOS kits (packaging/build_posix_kit.py). Made from the Windows kit's app
folder (the same app, core and game data) and a Python with Tk for that system, tar to tar so the
modes and links survive a build on Windows; a shell launcher (and on macOS a .app around the same
runtime); no Windows-only library. Made-up kit and runtime."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _builder():
    spec = importlib.util.spec_from_file_location("build_posix_kit",
                                                  ROOT / "packaging" / "build_posix_kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _windows_kit(root: Path, info: str = "NMS Savecraft, built 2026-11-28 from commit abc1234",
                 data: str = "Game data: 7.15.1, bundled") -> Path:
    kit = root / "NMSSavecraft"
    app = kit / "_runtime" / "app"
    for rel, text in {"nms_savecraft/__init__.py": "__version__ = '9.9.9'\n",
                      "nms_savecraft/__main__.py": "",
                      "nms_savecraft/nmsdata/sets/1/set.json": "{}",
                      "nms_save_vault/core/api.py": "",
                      "lz4/__init__.py": "", "lz4/block/_block.cp312-win_amd64.pyd": "x",
                      "nms_savecraft/__pycache__/x.cpython-312.pyc": "x"}.items():
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_text(text, encoding="utf-8")
    (kit / "BUILD-INFO.txt").write_text(f"{info}\n{data}\n", encoding="utf-8")
    (kit / "LICENSE.txt").write_text("licence", encoding="utf-8")
    (kit / "HOW-TO-USE.md").write_text("how", encoding="utf-8")
    (kit / "CHANGELOG.md").write_text("changes", encoding="utf-8")
    (kit / "NMSSavecraft.exe").write_bytes(b"MZ")
    return kit


def _runtime(root: Path, tk: bool = True) -> Path:
    out = root / "runtime.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        def add(name, data=b"", mode=0o644):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
        add("python/bin/python3", b"#!elf", 0o755)
        link = tarfile.TarInfo("python/bin/python3.12")
        link.type, link.linkname = tarfile.SYMTYPE, "python3"
        tar.addfile(link)
        if tk:
            add("python/lib/python3.12/lib-dynload/_tkinter.cpython-312-x86_64-linux-gnu.so")
            add("python/lib/libtk8.6.so")
            add("python/lib/libtcl8.6.so")
            add("python/lib/tk8.6/tk.tcl")
            add("python/lib/tcl8.6/init.tcl")
    return out


def _members(path: Path) -> dict[str, tarfile.TarInfo]:
    with tarfile.open(path, "r:gz") as tar:
        return {m.name: m for m in tar.getmembers()}


def test_the_kit_holds_the_runtime_the_app_and_a_launcher(tmp_path):
    b = _builder()
    out = b.build(_windows_kit(tmp_path), _runtime(tmp_path), tmp_path / "out", "9.9.9")
    assert out.name == "NMSSavecraft-9.9.9-linux-x86_64.tar.gz"
    m = _members(out)
    # one folder, named with the version ("NMSSavecraft-0.0.1/")
    assert {n.split("/")[0] for n in m} == {"NMSSavecraft-9.9.9"}
    assert m["NMSSavecraft-9.9.9/_runtime/python/bin/python3"].mode & 0o111      # still runnable
    assert m["NMSSavecraft-9.9.9/_runtime/python/bin/python3.12"].issym()
    assert "NMSSavecraft-9.9.9/_runtime/app/nms_savecraft/nmsdata/sets/1/set.json" in m
    assert "NMSSavecraft-9.9.9/_runtime/app/nms_save_vault/core/api.py" in m
    assert not [n for n in m if "/lz4/" in n or "__pycache__" in n or n.endswith(".exe")]
    launcher = m["NMSSavecraft-9.9.9/NMSSavecraft"]
    assert launcher.mode == 0o755
    with tarfile.open(out, "r:gz") as tar:
        text = tar.extractfile(launcher).read().decode("utf-8")
        readme = tar.extractfile("NMSSavecraft-9.9.9/README.txt").read().decode("utf-8")
        info = tar.extractfile("NMSSavecraft-9.9.9/BUILD-INFO.txt").read().decode("utf-8")
    assert text.startswith("#!/bin/sh") and "-m nms_savecraft" in text and "\r" not in text
    assert "_runtime/python/bin/python3" in text and "_runtime/app" in text
    assert "Proton" in readme and "9.9.9" in readme and "7.15.1" in readme
    assert "belongs to\nHello Games and is not covered by Savecraft's GPL-3.0" in readme
    assert "commit abc1234" in info and "linux" in info.lower()
    for name in ("LICENSE.txt", "HOW-TO-USE.md", "CHANGELOG.md"):
        assert f"NMSSavecraft-9.9.9/{name}" in m


def test_its_checksum_file_names_it(tmp_path):
    b = _builder()
    out = b.build(_windows_kit(tmp_path), _runtime(tmp_path), tmp_path / "out", "9.9.9")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    assert (out.parent / (out.name + ".sha256")).read_text(encoding="utf-8") == \
        f"{digest}  {out.name}\n"


def test_a_runtime_with_no_tk_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="Tk"):
        _builder().build(_windows_kit(tmp_path), _runtime(tmp_path, tk=False), tmp_path / "out",
                         "9.9.9")


def test_a_kit_built_from_uncommitted_source_is_refused(tmp_path):
    kit = _windows_kit(tmp_path, info="NMS Savecraft, built ... (with uncommitted changes)")
    with pytest.raises(SystemExit, match="uncommitted"):
        _builder().build(kit, _runtime(tmp_path), tmp_path / "out", "9.9.9")


@pytest.mark.parametrize("data", [
    "Game data: not bundled (build with -GameData; names show as game ids)", ""])
def test_a_kit_without_bundled_game_data_is_refused(tmp_path, data):
    # its README would have said "for No Man's Sky not"
    kit = _windows_kit(tmp_path, data=data)
    with pytest.raises(SystemExit, match="no game data"):
        _builder().build(kit, _runtime(tmp_path), tmp_path / "out", "9.9.9")
    assert not (tmp_path / "out").exists()      # nothing written


def test_the_macos_kit_has_an_app_around_the_same_runtime(tmp_path):
    b = _builder()
    out = b.build(_windows_kit(tmp_path), _runtime(tmp_path), tmp_path / "out", "9.9.9",
                  b.TARGETS["macos"])
    assert out.name == "NMSSavecraft-9.9.9-macos-arm64.tar.gz"
    m = _members(out)
    top = "NMSSavecraft-9.9.9"
    assert {n.split("/")[0] for n in m} == {top}
    assert m[f"{top}/_runtime/python/bin/python3"].mode & 0o111
    assert m[f"{top}/_runtime/python/bin/python3.12"].issym()
    assert not [n for n in m if "/lz4/" in n or "__pycache__" in n or n.endswith(".exe")]
    # one interpreter: no second runtime inside the bundle
    assert not [n for n in m if n.startswith(f"{top}/NMSSavecraft.app/") and "_runtime" in n]
    app = m[f"{top}/NMSSavecraft.app/Contents/MacOS/NMSSavecraft"]
    assert app.mode == 0o755 and m[f"{top}/NMSSavecraft"].mode == 0o755
    with tarfile.open(out, "r:gz") as tar:
        launcher = tar.extractfile(app).read().decode("utf-8")
        plist = tar.extractfile(f"{top}/NMSSavecraft.app/Contents/Info.plist").read().decode()
        readme = tar.extractfile(f"{top}/README.txt").read().decode("utf-8")
        info = tar.extractfile(f"{top}/BUILD-INFO.txt").read().decode("utf-8")
    # the bundle's launcher climbs out of NMSSavecraft.app/Contents/MacOS to the kit's folder
    assert '"$(dirname -- "$self")"/../../.. ' in launcher and "\r" not in launcher
    assert "-m nms_savecraft" in launcher and "_runtime/python/bin/python3" in launcher
    assert "<string>NMSSavecraft</string>" in plist and "<string>9.9.9</string>" in plist
    assert "<string>APPL</string>" in plist
    assert "less tested than the Windows one" in readme and "waiting for" not in readme
    assert "Library/Application Support/HelloGames/NMS" in readme
    assert "com.apple.quarantine NMSSavecraft-9.9.9" in readme and "Proton" not in readme
    assert "7.15.1" in readme and "macOS arm64" in info and "commit abc1234" in info


def test_the_linux_kit_has_no_app_bundle(tmp_path):
    b = _builder()
    out = b.build(_windows_kit(tmp_path), _runtime(tmp_path), tmp_path / "out", "9.9.9",
                  b.TARGETS["linux"])
    assert not [n for n in _members(out) if ".app/" in n]


def test_each_target_takes_its_own_runtime():
    b = _builder()
    assert "aarch64-apple-darwin" in b.TARGETS["macos"].runtime
    assert "x86_64-unknown-linux-gnu" in b.TARGETS["linux"].runtime
    assert all(t.runtime.endswith("install_only_stripped.tar.gz") for t in b.TARGETS.values())


def test_the_command_line_builds_the_chosen_kit_from_the_kit_named(tmp_path, monkeypatch):
    b = _builder()
    built = []
    monkeypatch.setattr(b, "runtime_tarball", lambda target: f"runtime-{target.key}")
    monkeypatch.setattr(b, "build", lambda kit, runtime, out, version, target:
                        built.append((kit, runtime, target.key)))
    assert b.main(["macos", "--kit", str(tmp_path)]) == 0
    assert built == [(tmp_path, "runtime-macos", "macos")]
    built.clear()
    b.main([])
    assert [k for _, _, k in built] == ["linux", "macos"]
