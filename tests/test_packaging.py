"""The portable kit's dispatcher (packaging/sitecustomize.py) and build script agree."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGING = Path(__file__).resolve().parent.parent / "packaging"


@pytest.fixture(scope="module")
def dispatcher():
    spec = importlib.util.spec_from_file_location("savecraft_sitecustomize", PACKAGING / "sitecustomize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)        # a plain python.exe: it stays out of the way
    return module


def test_the_launchers_the_build_makes_are_the_ones_dispatched(dispatcher):
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    for name in ("NMSSavecraft.exe", "NMSSavecraft-console.exe"):
        assert f'"{name}"' in script and name.lower() in dispatcher.ENTRY_POINTS


@pytest.mark.parametrize("line, expected", [
    (["NMSSavecraft.exe"], []),
    (["NMSSavecraft.exe", "--x"], []),                       # a Python option
    (["NMSSavecraft.exe", "-u", "-X", "utf8", "a"], ["a"]),
    (["NMSSavecraft-console.exe", "-c", "print(1)"], None),
    (["NMSSavecraft-console.exe", "-m", "pytest"], None),
    (["NMSSavecraft-console.exe", "-Xutf8", "-c", "x"], None),
])
def test_the_app_starts_unless_the_launcher_is_driven_as_python(dispatcher, line, expected):
    assert dispatcher.app_arguments(line) == expected


def test_the_kit_never_points_the_core_at_itself(dispatcher):
    """NMS Save Vault's portable root would move the vault's settings next to Savecraft."""
    text = (PACKAGING / "sitecustomize.py").read_text(encoding="utf-8")
    assert "NMSVAULT_PORTABLE_ROOT" not in text


def test_the_kit_tells_the_updater_where_it_is(dispatcher):
    """The updater replaces the folder this names, so the kit
    sets it to its own folder when it starts the app, under the updater's own name."""
    from nms_savecraft import updates
    assert dispatcher.ROOT_ENV == updates.ROOT_ENV == "NMSSAVECRAFT_PORTABLE_ROOT"
    text = (PACKAGING / "sitecustomize.py").read_text(encoding="utf-8")
    start = text.index("def _bootstrap")
    assert "os.environ[ROOT_ENV] = str(exe.resolve().parent)" in text[start:]


def test_the_kit_uses_its_own_tcl_even_when_one_is_inherited(dispatcher, tmp_path):
    """Regression: the app the updater restarts inherits the old process's TCL_LIBRARY and
    TK_LIBRARY. Kept, they can name a Tcl the new kit no longer has (a newer Python brings a
    newer Tcl), and Tk would not start. The kit's own always win."""
    runtime = tmp_path / "_runtime"
    env = {"TCL_LIBRARY": r"C:\elsewhere\tcl8.6", "TK_LIBRARY": r"C:\elsewhere\tk8.6",
           "OTHER": "kept"}
    dispatcher.use_own_tcl(runtime, env)
    assert env == {"TCL_LIBRARY": str(runtime / "tcl" / "tcl8.6"),
                   "TK_LIBRARY": str(runtime / "tcl" / "tk8.6"), "OTHER": "kept"}
    text = (PACKAGING / "sitecustomize.py").read_text(encoding="utf-8")
    assert "setdefault" not in text


def test_the_build_info_names_the_version():
    """An installed kit says which version it is without starting it."""
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    assert '"Version: $appVersion"' in script
    assert script.index("$appVersion =") < script.index('"Version: $appVersion"')


@pytest.fixture(scope="module")
def bundler():
    spec = importlib.util.spec_from_file_location("savecraft_bundle", PACKAGING / "bundle_gamedata.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_kit_carries_only_the_game_data_savecraft_reads(bundler, tmp_path):
    """The app is self-contained, with the pieces of game data it needs
    (the newest set's tables, the icons they name), not the whole export."""
    import json

    from nms_savecraft import gamedata

    from .test_gamedata import build_root
    source = build_root(tmp_path / "export")
    (source / "icons" / "128" / "unused.png").write_bytes(b"png")
    info_path = source / "sets" / "200" / "set.json"
    info = json.loads(info_path.read_text(encoding="utf-8"))
    french = "tables/text.french/200textfren.json"
    (source / french).parent.mkdir(parents=True)
    (source / french).write_text(json.dumps({"format": 1, "table": "text.french",
                                             "records": {}}), encoding="utf-8")
    info["tables"]["text.french"] = {"key": "id", "count": 0, "status": "complete",
                                     "shards": [french]}
    info_path.write_text(json.dumps(info), encoding="utf-8")
    out = tmp_path / "kit" / "nmsdata"
    report = bundler.bundle(source, out)
    kept = json.loads((out / "sets" / "200" / "set.json").read_text(encoding="utf-8"))["tables"]
    assert "text.english" in kept and "text.french" not in kept     # English only
    assert not (out / french).exists()
    assert [(s.build, s.release, s.base_versions) for s in gamedata.sets(out)] == [
        ("100", "7.12", (4232,)), ("200", "7.13", (4233,))]      # every version known
    older = json.loads((out / "sets" / "100" / "set.json").read_text(encoding="utf-8"))
    assert older["tables"] == {}                                   # no older tables
    data = gamedata.GameData(out, "200")
    assert data.item("CASING", "Product").name == "Metal Plating"
    assert data.item("CASING", "Product").icon == out / "icons" / "128" / "abc.png"
    assert not (out / "icons" / "128" / "unused.png").exists()   # only the icons it names
    assert report["set"] == "200" and report["icons"] == 1
    assert json.loads((out / "BUNDLED.json").read_text(encoding="utf-8"))["release"] == "7.13"


def test_the_kit_carries_the_newest_set_s_pictures_whole(bundler, tmp_path):
    """Asset pictures (about 13 MB extra): the newest set's
    ``pictures/<set>/`` folder goes in as it is; an older set's does not."""
    import json

    from .test_gamedata import build_root
    source = build_root(tmp_path / "export")
    for build, files in (("200", ("index.json", "descriptors.json", "fighter_proc.parts")),
                         ("100", ("index.json",))):
        folder = source / "pictures" / build
        folder.mkdir(parents=True)
        for name in files:
            (folder / name).write_bytes(b"{}" if name.endswith(".json") else b"NMSP1\n")
    out = tmp_path / "kit" / "nmsdata"
    report = bundler.bundle(source, out)
    assert sorted(p.name for p in (out / "pictures" / "200").iterdir()) == [
        "descriptors.json", "fighter_proc.parts", "index.json"]
    assert not (out / "pictures" / "100").exists()
    assert report["pictures"] == 3
    assert json.loads((out / "BUNDLED.json").read_text(encoding="utf-8"))["pictures"] == 3


def test_a_kit_without_pictures_in_the_export_is_built_without_them(bundler, tmp_path):
    from .test_gamedata import build_root
    out = tmp_path / "kit" / "nmsdata"
    assert bundler.bundle(build_root(tmp_path / "export"), out)["pictures"] == 0
    assert not (out / "pictures").exists()


def test_the_build_bundles_the_game_data_where_savecraft_looks_for_it():
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    assert "bundle_gamedata.py" in script and r"nms_savecraft\nmsdata" in script


def test_the_build_s_import_check_writes_no_bytecode():
    """The check after the build wrote .pyc files that carry the
    build folder's path; they shipped in the zip."""
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    probe = next(line for line in script.splitlines() if "imports ok" in line and "-c" in line)
    assert '-B -c' in probe


def test_the_release_zip_leaves_out_compiled_python():
    """... and the kit, run before it is zipped (as the owner tests it), writes them too: the
    zip leaves every __pycache__ out."""
    script = (PACKAGING / "make_release_zip.ps1").read_text(encoding="utf-8")
    assert "__pycache__" in script
    assert script.index("__pycache__") < script.index("Compress-Archive")


def _zip_kit(root: Path, data: str) -> Path:
    kit = root / "NMSSavecraft"
    kit.mkdir()
    (kit / "NMSSavecraft.exe").write_bytes(b"MZ")
    (kit / "BUILD-INFO.txt").write_text(f"NMS Savecraft, built from commit abc1234\n{data}\n",
                                        encoding="utf-8")
    return kit


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell 7 (pwsh)")
@pytest.mark.parametrize("data, made", [
    ("Game data: 7.16 (set 1): 70 tables, 3376 icons, 146 picture files, bundled", True),
    ("Game data: not bundled (build with -GameData; names show as game ids)", False),
    ("", False)])
def test_the_release_zip_refuses_a_kit_without_its_game_data(tmp_path, data, made):
    kit = _zip_kit(tmp_path, data)
    run = subprocess.run(["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(PACKAGING / "make_release_zip.ps1"), "-Kit", str(kit),
                          "-OutDir", str(tmp_path), "-Version", "9.9.9"],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    zipped = (tmp_path / "NMSSavecraft-9.9.9-windows.zip").is_file()
    assert (run.returncode == 0, zipped) == (made, made), run.stdout + run.stderr
    if not made:
        assert "no game data" in run.stdout + run.stderr


def test_the_windows_kit_has_a_readme_with_the_game_data_notice():
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    assert '"README-windows.txt") (Join-Path $OutDir "README.txt")' in script
    readme = (PACKAGING / "README-windows.txt").read_text(encoding="utf-8")
    assert "%APPDATA%\\HelloGames\\NMS" in readme and "NMSSavecraft.exe" in readme
    assert "belongs to\nHello Games and is not covered by Savecraft's GPL-3.0" in readme


def test_the_windows_kit_carries_the_licence_the_guide_and_the_changelog_at_its_root():
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    for source, kept in (('"LICENSE"', "LICENSE.txt"), ('"docs\\using.md"', "HOW-TO-USE.md"),
                         ('"CHANGELOG.md"', "CHANGELOG.md"),
                         ('"NMSSavecraft.ico"', "NMSSavecraft.ico")):
        assert f'Copy-Item (Join-Path $root {source}) (Join-Path $OutDir "{kept}")' in script
    assert (PACKAGING.parent / "CHANGELOG.md").is_file()


INSTALLERS = ("install.bat", "uninstall.bat")
INSTALL_DIR = 'set "INSTALL_DIR=%LOCALAPPDATA%\\Programs\\NMSSavecraft"'


def _bat(name):
    return (PACKAGING / name).read_bytes()


def test_the_windows_kit_carries_install_and_uninstall_at_its_root():
    script = (PACKAGING / "build_portable.ps1").read_text(encoding="utf-8")
    assert ('foreach ($f in @("install.bat", "uninstall.bat")) '
            '{ Copy-Item (Join-Path $pkgDir $f) (Join-Path $OutDir $f) }') in script
    for name in INSTALLERS:
        assert (PACKAGING / name).is_file()


@pytest.mark.parametrize("name", INSTALLERS)
def test_the_installer_scripts_are_ascii_with_crlf_line_ends(name):
    """cmd.exe reads a batch file in the OEM code page, and misjumps on goto and call in one
    with LF line ends (.gitattributes keeps them CRLF in every checkout)."""
    data = _bat(name)
    data.decode("ascii")
    assert data.count(b"\n") == data.count(b"\r\n") > 0
    assert "*.bat text eol=crlf" in (PACKAGING.parent / ".gitattributes").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", INSTALLERS)
def test_install_and_uninstall_name_the_same_program_folder_and_shortcut(name):
    text = _bat(name).decode("ascii")
    assert INSTALL_DIR in text
    assert 'set "EXE=NMSSavecraft.exe"' in text and 'set "CONSOLE=NMSSavecraft-console.exe"' in text
    assert 'set "LNK_NAME=NMS Savecraft.lnk"' in text
    assert "if not defined LOCALAPPDATA" in text           # never "\\Programs\\..." at a drive root
    assert "GetFolderPath" in text                         # where Windows says, OneDrive too


def test_install_copies_the_whole_folder_with_the_icon_and_both_shortcuts():
    text = _bat("install.bat").decode("ascii")
    assert 'set "APPSRC=%~dp0"' in text                    # the kit folder it is in
    # copied beside the old program first, then moved in (review 2 B7)
    assert 'set "STAGE=%INSTALL_DIR%\\_new"' in text
    assert '"%XCOPY%" "%APPSRC%" "%STAGE%" /e /i /y /q' in text
    assert '"%XCOPY%" "%STAGE%" "%INSTALL_DIR%" /e /i /y /q' in text
    assert 'set "XCOPY=%SystemRoot%\\System32\\xcopy.exe"' in text
    assert 'set "ICON=%INSTALL_DIR%\\NMSSavecraft.ico"' in text
    assert "call :mklink Desktop" in text and "call :mklink Programs" in text
    assert "$s.TargetPath = $env:TARGET" in text and "$s.Description = 'NMS Savecraft'" in text
    # run from the installed copy (it carries install.bat too), it copies nothing
    assert 'if /i "%~dp0"=="%INSTALL_DIR%\\" goto installed' in text


@pytest.mark.parametrize("name", INSTALLERS)
def test_install_and_uninstall_refuse_while_the_installed_copy_runs(name):
    text = _bat(name).decode("ascii")
    running = text.index("call :running")
    assert "if not errorlevel 1 goto busy" in text[running:running + 60]
    assert "Get-Process -Name 'NMSSavecraft', 'NMSSavecraft-console'" in text
    gate = text.index('for %%F in ("%EXE%" "%CONSOLE%") do (')
    assert running < gate                                  # asked first, then the delete gate
    assert 'if exist "%INSTALL_DIR%\\%%~F" goto busy' in text[gate:]


def test_uninstall_removes_only_the_program_folder_and_its_own_shortcuts(monkeypatch, tmp_path):
    """Savecraft's settings (config.app_dir), the saves and the vault are never in the
    program folder, and the only folder uninstall.bat deletes is that one."""
    import re

    from nms_savecraft import config
    text = _bat("uninstall.bat").decode("ascii")
    removed = re.findall(r'rmdir /s /q "([^"]+)"', text)
    assert removed and set(removed) == {"%INSTALL_DIR%"}
    # and the marker file it put beside itself to know whether it runs from that folder
    assert re.findall(r'del /f /q "([^"]+)"', text) == ["%INSTALL_DIR%\\%%~F",
                                                         "%~dp0%HEREMARK%"]
    assert "set /p \"GO=" in text                          # it asks first
    # a same-named shortcut to another copy (one run from its own folder) stays
    assert "$t.StartsWith($d, [StringComparison]::OrdinalIgnoreCase)" in text
    if config.sys.platform == "win32":                      # where the settings are kept
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        assert config.app_dir() == tmp_path / "NMS Savecraft"  # not in Programs\NMSSavecraft


@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the Windows kit's install folder and launcher")
def test_an_installed_copy_updates_itself_like_an_extracted_one(tmp_path):
    """The updater replaces the folder the launcher runs from, wherever it is, and brings
    every file of the new kit's root: an installed copy gets the new install.bat and
    uninstall.bat as well."""
    from nms_savecraft import updates
    installed = tmp_path / "AppData" / "Local" / "Programs" / "NMSSavecraft"
    (installed / "_runtime" / "app").mkdir(parents=True)
    (installed / "NMSSavecraft.exe").write_bytes(b"MZ")
    for name in INSTALLERS:
        (installed / name).write_bytes(_bat(name))
    assert updates.portable_root(str(installed)) == installed
    assert 'for %%F in ("%SRC%\\*") do copy /y "%%~fF" "%DST%\\"' in updates._UPDATER


def test_every_pinned_core_wheel_has_a_sha256_and_a_wheel_name():
    import re
    lines = [line for line in (PACKAGING / "core-wheels.sha256").read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")]
    for line in lines:
        assert re.fullmatch(r"[0-9a-f]{64}  nms_save_vault_core-[0-9.]+-py3-none-any\.whl", line), line
    assert ("d061fda0677ad6d70a0f6d1099a3a041122ddb3cb59aa8f033ad6b20afeb311c  "
            "nms_save_vault_core-0.7.2-py3-none-any.whl") in lines


def _pinned_build(tmp_path, wheel_name, pin_it=False):
    """build_portable.ps1 in a copy of the repo with fake downloads in its cache: it must stop
    at a pin before anything is fetched or unpacked."""
    import hashlib
    root = tmp_path / "repo"
    (root / "packaging").mkdir(parents=True)
    shutil.copy(PACKAGING / "build_portable.ps1", root / "packaging")
    pins = (PACKAGING / "core-wheels.sha256").read_text(encoding="utf-8")
    wheel = tmp_path / wheel_name
    wheel.write_bytes(b"not the core")
    if pin_it:
        pins += f"{hashlib.sha256(b'not the core').hexdigest()}  {wheel_name}\n"
    (root / "packaging" / "core-wheels.sha256").write_text(pins, encoding="utf-8")
    cache = root / "build" / "runtime-cache"
    cache.mkdir(parents=True)
    for name in ("python-3.12.10-embed-amd64.zip", "tcltk-3.12.10.msi"):
        (cache / name).write_bytes(b"not from python.org")
    run = subprocess.run(["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(root / "packaging" / "build_portable.ps1"), "-CoreWheel", str(wheel)],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    # pwsh colours an error and wraps its message over lines that start with "|", at any
    # column, even inside a word or a hash: the text without colours and without any spaces
    import re
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", run.stdout + run.stderr)
    out = "".join(line.strip().lstrip("|") for line in text.splitlines())
    return run, "".join(out.split()), cache


def _said(out, words):
    """Whether ``words`` are in the build's output as :func:`_pinned_build` gives it."""
    return "".join(words.split()) in out


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell 7 (pwsh)")
@pytest.mark.parametrize("name, says", [
    ("nms_save_vault_core-9.9.9-py3-none-any.whl", "is not a pinned core wheel"),
    ("nms_save_vault_core-0.7.2-py3-none-any.whl", "not the pinned d061fda0"),
])
def test_the_build_refuses_a_core_wheel_that_is_not_pinned(tmp_path, name, says):
    run, out, cache = _pinned_build(tmp_path, name)
    assert run.returncode != 0 and _said(out, says), out
    assert not _said(out, "==> Runtime")                   # refused before any download
    assert (cache / "python-3.12.10-embed-amd64.zip").is_file()


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell 7 (pwsh)")
def test_the_build_refuses_a_runtime_that_is_not_the_pinned_one(tmp_path):
    run, out, cache = _pinned_build(tmp_path, "nms_save_vault_core-0.0.1-py3-none-any.whl", pin_it=True)
    assert _said(out, "matches its pin"), out
    assert run.returncode != 0
    assert _said(out, "python-3.12.10-embed-amd64.zip has sha256 ")
    assert _said(out, "not the pinned 4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")
    assert not (cache / "python-3.12.10-embed-amd64.zip").exists()  # fetched again next time
    assert not (tmp_path / "repo" / "build" / "portable-work").exists()
