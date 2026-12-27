"""Installing an update: what is downloaded, what is refused, and what gets swapped.

Nothing here touches the network, the real install folder, or PowerShell -- every one of
those is replaced. The one thing that is exercised for real is the file work: unpacking a
zip and the shape of the batch that does the swap.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from nms_savecraft import updates

# --- where a download is allowed to come from --------------------------------


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://github.com/GoodGuysFree/nms-savecraft/releases/download/v1/a.zip", True),
        ("https://objects.githubusercontent.com/blob/1", True),
        ("https://release-assets.githubusercontent.com/x", True),
        ("http://github.com/a.zip", False),          # plain HTTP is never acceptable
        ("https://github.evil.com/a.zip", False),    # a suffix trick on the host
        ("https://githubusercontent.com.evil/x", False),
        ("https://example.com/a.zip", False),
        ("", False),
        ("not a url", False),
    ],
)
def test_only_github_over_https_is_trusted(url, ok):
    assert updates.is_trusted_url(url) is ok


def test_download_refuses_an_untrusted_url(tmp_path):
    """The URL comes out of a JSON document, so it is data, not a decision this app made."""
    with pytest.raises(updates.UpdateInstallError):
        updates.download("https://example.com/evil.zip", tmp_path / "x.zip")


def test_a_redirect_off_github_is_refused():
    handler = updates._TrustedRedirect()
    with pytest.raises(updates.UpdateInstallError):
        handler.redirect_request(None, None, 302, "Found", {}, "https://example.com/x.zip")


# --- reading the release ------------------------------------------------------


def _payload(**extra):
    return {"tag_name": "v9.9.9", "html_url": "https://github.com/o/r/releases/9", **extra}


def _fake_urlopen(payload):
    import json

    class Response:
        def read(self):
            return json.dumps(payload).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    return lambda request, timeout=None: Response()


def test_fetch_latest_picks_up_the_zip_asset(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    url = "https://github.com/o/r/releases/download/v9.9.9/NMSSavecraft-Setup-v9.9.9.zip"
    monkeypatch.setattr(
        updates.urllib.request,
        "urlopen",
        _fake_urlopen(_payload(assets=[{"name": "NMSSavecraft-Setup-v9.9.9.zip",
                                        "browser_download_url": url, "size": 1234}])),
    )
    release = updates.fetch_latest()
    assert release.asset_url == url
    assert release.asset_name.endswith(".zip")
    assert release.asset_size == 1234
    assert release.has_asset


def test_a_release_with_no_zip_offers_no_install(monkeypatch):
    monkeypatch.setattr(
        updates.urllib.request,
        "urlopen",
        _fake_urlopen(_payload(assets=[{"name": "notes.txt", "browser_download_url": "https://github.com/x"}])),
    )
    release = updates.fetch_latest()
    assert not release.has_asset
    assert updates.can_install(release)[0] is False


def test_an_asset_hosted_elsewhere_is_ignored(monkeypatch):
    monkeypatch.setattr(
        updates.urllib.request,
        "urlopen",
        _fake_urlopen(_payload(assets=[{"name": "app.zip",
                                        "browser_download_url": "https://cdn.example.com/app.zip"}])),
    )
    assert not updates.fetch_latest().has_asset


# --- can this build replace itself? ------------------------------------------


def _fake_install(root: Path, version: str = "9.9.9") -> Path:
    """A folder shaped like the packaged app: launcher + _runtime/app/nms_savecraft."""
    root.mkdir(parents=True, exist_ok=True)
    (root / updates.LAUNCHER).write_bytes(b"MZ fake")
    pkg = root / "_runtime" / "app" / "nms_savecraft"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    return root


def test_portable_root_needs_the_whole_layout(tmp_path):
    good = _fake_install(tmp_path / "installed")
    assert updates.portable_root(str(good)) == good
    assert updates.portable_root("") is None
    assert updates.portable_root(str(tmp_path / "nope")) is None

    # A launcher on its own is not an install -- there is nothing to replace.
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / updates.LAUNCHER).write_bytes(b"MZ")
    assert updates.portable_root(str(bare)) is None


@pytest.mark.skipif(sys.platform == "darwin",
                    reason='a Mac says "no updater on this system" before the source-checkout '
                           'words')
def test_running_from_source_says_so_plainly(monkeypatch):
    monkeypatch.delenv(updates.ROOT_ENV, raising=False)
    ok, why = updates.can_install()
    assert ok is False
    assert "source checkout" in why


# --- unpacking ----------------------------------------------------------------


def _release_zip(path: Path, version: str = "9.9.9", *, folder: str = updates.APP_FOLDER) -> Path:
    """A stand-in for the published installer zip: the app folder plus loose installer files."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{folder}/{updates.LAUNCHER}", "MZ fake")
        z.writestr(f"{folder}/_runtime/app/nms_savecraft/__init__.py", f'__version__ = "{version}"\n')
        z.writestr("install.bat", "@echo off\n")
        z.writestr("README.txt", "hello\n")
    return path


def test_unpack_returns_the_app_folder(tmp_path):
    app = updates.unpack(_release_zip(tmp_path / "r.zip"), tmp_path / "out")
    assert app.name == updates.APP_FOLDER
    assert (app / updates.LAUNCHER).is_file()
    assert updates.staged_version(app) == "9.9.9"


def test_a_zip_without_the_app_folder_is_refused(tmp_path):
    app = _release_zip(tmp_path / "r.zip", folder="SomethingElse")
    with pytest.raises(updates.UpdateInstallError, match="NMS Savecraft release"):
        updates.unpack(app, tmp_path / "out")


def test_a_corrupt_zip_is_an_error_not_a_crash(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip at all")
    with pytest.raises(updates.UpdateInstallError):
        updates.unpack(bad, tmp_path / "out")


@pytest.mark.parametrize("evil", ["../escaped.txt", "/abs.txt", "C:/abs.txt", "a/../../up.txt"])
def test_a_zip_that_writes_outside_the_folder_is_refused(tmp_path, evil):
    path = tmp_path / "evil.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(evil, "pwned")
    with pytest.raises(updates.UpdateInstallError, match="unsafe path"):
        updates.unpack(path, tmp_path / "out")


def test_staged_version_of_a_tree_without_one_is_blank(tmp_path):
    (tmp_path / "empty").mkdir()
    assert updates.staged_version(tmp_path / "empty") == ""


# --- signature verification ---------------------------------------------------


def _powershell_says(monkeypatch, stdout: str, stderr: str = "", capture: dict | None = None):
    class Done:
        def __init__(self):
            self.stdout = stdout
            self.stderr = stderr
            self.returncode = 0

    def run(cmd, *a, **k):
        if capture is not None:
            capture["cmd"] = cmd
        return Done()

    monkeypatch.setattr(updates.subprocess, "run", run)


def test_a_psf_signed_launcher_passes(monkeypatch, tmp_path):
    _powershell_says(monkeypatch, "Valid\nCN=Python Software Foundation, O=Python Software Foundation\n")
    updates.verify_signature(tmp_path / "x.exe")  # must not raise


def test_the_check_does_not_inherit_another_powershells_variables(monkeypatch, tmp_path):
    """Regression: started from a PowerShell 7 session, the PS7 variables reached Windows
    PowerShell 5.1, which then could not load the module Get-AuthenticodeSignature lives in
    and returned nothing -- refusing every genuine release. Verified by hand: with those
    variables the check fails, without them it accepts the real signed launcher."""
    monkeypatch.setenv("PSModulePath", r"C:\Program Files\PowerShell\7\Modules")
    monkeypatch.setenv("PSExecutionPolicyPreference", "Bypass")
    monkeypatch.setenv("POWERSHELL_DISTRIBUTION_CHANNEL", "MSI")
    monkeypatch.setenv("PATH", "kept")

    env = updates._verify_env(tmp_path / "x.exe")

    assert not [k for k in env if k.upper().startswith("PS") or "POWERSHELL" in k.upper()]
    assert env["PATH"] == "kept"  # everything else is passed through
    assert env["NMSSAVECRAFT_VERIFY_PATH"] == str(tmp_path / "x.exe")


def test_the_check_bypasses_the_execution_policy(monkeypatch, tmp_path):
    """Regression: without this, PowerShell cannot autoload Microsoft.PowerShell.Security
    under the default Restricted policy, Get-AuthenticodeSignature is not found, and every
    single update is refused. It failed closed, but it failed on every genuine release."""
    seen: dict = {}
    _powershell_says(monkeypatch, "Valid\nCN=Python Software Foundation\n", capture=seen)
    updates.verify_signature(tmp_path / "x.exe")
    assert "-ExecutionPolicy" in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("-ExecutionPolicy") + 1] == "Bypass"


def test_an_unsigned_launcher_is_refused(monkeypatch, tmp_path):
    _powershell_says(monkeypatch, "NotSigned\n\n")
    with pytest.raises(updates.UpdateInstallError, match="not validly signed"):
        updates.verify_signature(tmp_path / "x.exe")


def test_a_check_that_could_not_run_says_so_rather_than_judging_the_file(monkeypatch, tmp_path):
    """"unknown signature" reads like a verdict on the download; it is not."""
    _powershell_says(monkeypatch, "", stderr="the module could not be loaded")
    with pytest.raises(updates.UpdateInstallError, match="could not be checked"):
        updates.verify_signature(tmp_path / "x.exe")


def test_a_launcher_signed_by_someone_else_is_refused(monkeypatch, tmp_path):
    _powershell_says(monkeypatch, "Valid\nCN=Somebody Else Ltd\n")
    with pytest.raises(updates.UpdateInstallError, match="unexpected publisher"):
        updates.verify_signature(tmp_path / "x.exe")


def test_powershell_being_unavailable_is_an_error_not_a_pass(monkeypatch, tmp_path):
    """Failing open here would let an unverified binary through."""
    def boom(*a, **k):
        raise OSError("powershell not found")

    monkeypatch.setattr(updates.subprocess, "run", boom)
    with pytest.raises(updates.UpdateInstallError):
        updates.verify_signature(tmp_path / "x.exe")


# --- preparing the whole thing ------------------------------------------------


@pytest.fixture
def staged(tmp_path, monkeypatch):
    """A full prepare() against local files: no network, no PowerShell, no real install."""
    if updates.os.name != "nt":
        pytest.skip("the Windows way; Linux has test_linux_update.py")
    install = _fake_install(tmp_path / "installed", version="0.0.1")
    source = _release_zip(tmp_path / "source.zip", version="9.9.9")

    def fake_download(url, dest, progress=None, timeout=None):
        Path(dest).write_bytes(source.read_bytes())
        if progress:
            progress(len(source.read_bytes()), len(source.read_bytes()))
        return Path(dest)

    monkeypatch.setattr(updates, "download", fake_download)
    monkeypatch.setattr(updates, "verify_signature", lambda exe: None)
    release = updates.Release(
        "9.9.9", "https://github.com/o/r/releases/9",
        asset_url="https://github.com/o/r/releases/download/v9.9.9/a.zip",
        asset_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    )
    return release, install, tmp_path / "work"


def test_prepare_stages_and_writes_an_updater(staged):
    release, install, work = staged
    result = updates.prepare(release, install, workdir=work, pid=4242)
    assert result.version == "9.9.9"
    assert result.script.is_file() and result.script.suffix == ".cmd"
    assert (result.app_dir / updates.LAUNCHER).is_file()
    # Nothing in the install folder has been touched yet.
    assert updates.staged_version(install) == "0.0.1"


def test_prepare_reports_progress(staged):
    release, install, work = staged
    seen = []
    updates.prepare(release, install, workdir=work, pid=4242, progress=lambda d, t: seen.append((d, t)))
    assert seen and seen[-1][0] > 0


def test_a_download_that_is_not_the_promised_version_is_refused(staged, monkeypatch):
    """A mismatched build is either the wrong asset or a corrupt download; either way it
    must not be installed."""
    release, install, work = staged
    wrong = replace(release, version="8.8.8")
    with pytest.raises(updates.UpdateInstallError, match="says it is version 9.9.9"):
        updates.prepare(wrong, install, workdir=work, pid=4242)


@pytest.mark.parametrize("digest", ["0" * 64, ""])
def test_a_download_that_is_not_the_file_github_has_is_refused(staged, digest):
    """The whole zip is checked against GitHub's SHA-256, not only the
    launcher's signature; a release with no digest is not installed either."""
    release, install, work = staged
    with pytest.raises(updates.UpdateInstallError, match="not the file GitHub has"):
        updates.prepare(replace(release, asset_sha256=digest), install, workdir=work, pid=4242)
    assert not list(work.parent.glob("*.cmd"))


def test_prepare_verifies_the_signature_before_writing_the_script(staged, monkeypatch):
    release, install, work = staged
    monkeypatch.setattr(
        updates, "verify_signature",
        lambda exe: (_ for _ in ()).throw(updates.UpdateInstallError("bad signature")),
    )
    with pytest.raises(updates.UpdateInstallError, match="bad signature"):
        updates.prepare(release, install, workdir=work, pid=4242)
    assert not list(work.parent.glob("*.cmd"))


def test_prepare_refuses_a_release_with_nothing_to_download(staged):
    _, install, work = staged
    bare = updates.Release("9.9.9", "https://github.com/o/r/releases/9")
    with pytest.raises(updates.UpdateInstallError):
        updates.prepare(bare, install, workdir=work, pid=4242)


# --- the updater script -------------------------------------------------------


@pytest.fixture
def script(tmp_path):
    return updates.updater_script(
        pid=4242,
        src=tmp_path / "work" / "unpacked" / "NMSSavecraft",
        dst=tmp_path / "installed",
        work=tmp_path / "work",
        log=tmp_path / "u.log",
    )


def test_the_script_waits_for_the_app_to_exit_before_touching_anything(script):
    """The whole reason the swap is handed off: the running app holds its own files."""
    wait = script.index(":wait")
    swap = script.index("xcopy")
    assert wait < swap
    # Windows will not delete the image of a running process, so a delete that fails is
    # proof the app is still up. Checked this way because it can only fail safe -- see
    # test_the_wait_cannot_fail_open below.
    assert 'del /f /q "%DST%\\%IMAGE%"' in script
    assert 'if not exist "%DST%\\%IMAGE%" goto ready' in script


def test_the_script_waits_for_the_process_that_started_it(script):
    """The process id is waited on first, whichever program it runs as."""
    assert 'set "PID=4242"' in script
    wait = script[script.index(":wait"):script.index(":ready")]
    assert wait.index("call :running") < wait.index("del /f /q")
    running = script[script.index(":running"):]
    assert 'tasklist.exe" /fi "PID eq %PID%"' in running


def test_the_wait_cannot_fail_open(script):
    """Regression: the first version asked tasklist whether the process was alive, through
    a pipe. When the pipe could not run, the check reported "not running" and the script
    happily swapped the files underneath a live app. Nothing in the wait may let the swap
    start on a helper program's word: the process-id check can only make it wait longer
    (a failed check reads as "gone"), and the delete of the running program is still the
    gate."""
    wait = script[script.index(":wait"):script.index(":ready")]
    for fragile in ("tasklist", "find ", "|", "wmic", "powershell"):
        assert fragile not in wait, f"the wait must not depend on {fragile!r}"
    # "still running" only sends it round again, never on to the swap
    assert "if not errorlevel 1 goto again" in wait
    gate = wait.index('if not exist "%DST%\\%IMAGE%" goto ready')
    assert wait.index("call :running") < gate
    assert wait.count("goto ready") == 1


def test_the_gate_is_the_program_the_app_runs_as(tmp_path):
    """Started by the console launcher, the window's launcher is not locked: deleting it
    proves nothing. The gate is the program the app really runs as."""
    text = updates.updater_script(pid=7, src=tmp_path / "s", dst=tmp_path / "d",
                                  work=tmp_path / "w", log=tmp_path / "u.log",
                                  image="NMSSavecraft-console.exe")
    assert 'set "IMAGE=NMSSavecraft-console.exe"' in text
    assert f'set "EXE={updates.LAUNCHER}"' in text      # still the one started afterwards


def test_prepare_gates_on_the_running_program(staged, monkeypatch):
    release, install, work = staged
    monkeypatch.setattr(updates.sys, "executable", str(install / "NMSSavecraft-console.exe"))
    result = updates.prepare(release, install, workdir=work, pid=4242)
    text = result.script.read_text(encoding=updates._SCRIPT_ENCODING)
    assert 'set "IMAGE=NMSSavecraft-console.exe"' in text


def test_prepare_gates_on_the_launcher_when_running_from_elsewhere(staged, monkeypatch, tmp_path):
    release, install, work = staged
    monkeypatch.setattr(updates.sys, "executable", str(tmp_path / "elsewhere" / "python.exe"))
    result = updates.prepare(release, install, workdir=work, pid=4242)
    text = result.script.read_text(encoding=updates._SCRIPT_ENCODING)
    assert f'set "IMAGE={updates.LAUNCHER}"' in text


def test_every_top_level_file_is_backed_up_before_the_gate(script):
    """The launchers, the Python DLLs and the ._pth sit beside _runtime; the copy writes
    over them, so all of them have to be restorable, not only the launcher."""
    backup = script.index('for %%F in ("%DST%\\*") do copy /y "%%~fF" "%TOP%\\"')
    assert backup < script.index(":wait")
    check = script.index("if defined MISSING")
    assert backup < check < script.index(":wait")
    after_ready = script[script.index(":ready"):script.index(":cleanup")]
    assert after_ready.count("call :restoretop") >= 2  # both failure paths


def test_the_script_moves_the_old_runtime_aside_rather_than_deleting_it(script):
    assert 'ren "%DST%\\_runtime" "_runtime.old"' in script
    # ... and puts it back if the copy fails.
    rollback = script.index(":rollback")
    assert 'ren "%DST%\\_runtime.old" "_runtime"' in script[rollback:]


def test_the_script_relaunches_the_app_on_every_path(script):
    """Success, rollback, and a failed rename all have to leave the user with a program."""
    assert script.count('start "" "%DST%\\%EXE%"') >= 3


def test_the_live_runtime_is_untouched_until_the_new_one_is_complete(script):
    """Regression: the new runtime was copied straight over the live one. A file held
    part-way left a half-copied _runtime that could neither be removed nor replaced, and the
    app could not start. Now it is copied beside the live one first, and the live one is only
    moved once that copy is whole."""
    copy = script.index('"%SRC%\\_runtime" "%DST%\\_runtime.new\\"')
    checked = script.index('if not exist "%DST%\\_runtime.new\\app" goto newfailed')
    aside = script.index('ren "%DST%\\_runtime" "_runtime.old"')
    swap = script.index('ren "%DST%\\_runtime.new" "_runtime"')
    assert copy < checked < aside < swap
    ready = script[script.index(":ready"):]
    assert 'xcopy.exe" "%SRC%" "%DST%"' not in ready, "nothing is copied over the live runtime"


def _commands(script: str) -> str:
    """The script without its comments and without the words it shows or logs."""
    import re

    lines = []
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("rem") or stripped.startswith("title"):
            continue
        line = re.sub(r'call :say ".*"', "", line)
        line = re.sub(r'(>>?"%LOG%" )?echo .*', "", line)
        lines.append(line)
    return "\n".join(lines)


@pytest.mark.parametrize("tool", ["powershell", "xcopy", "ping", "tasklist", "find", "fc", "cmd"])
def test_every_system_tool_is_called_by_its_full_path(script, tool):
    """The script runs with its working folder in %TEMP%, and cmd looks there before
    System32: a program planted there under one of these names would run in its place."""
    import re

    body = _commands(script)
    uses = [m.start() for m in re.finditer(rf"(?i)(?<![\w.-]){tool}(\.exe)?(?![\w-])", body)]
    for at in uses:
        assert body[at - 1] == "\\", f"{tool} called without its path: {body[at - 40:at + 20]!r}"
    assert 'set "SYS=%SystemRoot%\\System32"' in script


def test_the_script_never_names_the_settings(script):
    """Savecraft keeps its settings per user, outside the install folder: the swap never
    names them."""
    body = "\n".join(line for line in script.splitlines() if not line.strip().startswith("rem"))
    assert "settings.json" not in body


def test_the_script_gives_up_rather_than_swapping_a_running_app(script):
    give_up = script.index("timed out waiting")
    swap = script.index("xcopy")
    assert give_up < swap, "the timeout branch must come before any file is touched"
    assert "goto cleanup" in script


# --- the updater script, run for real against a made-up kit --------------------
#
# cmd.exe runs the script as written, except that it starts no program afterwards and shows
# no message box: both are written to the log instead.

_TOP = ("NMSSavecraft.exe", "NMSSavecraft-console.exe", "python312.dll", "python3.dll",
        "python312._pth")
windows_only = pytest.mark.skipif(os.name != "nt", reason="the updater is a Windows batch")


def _kit(root: Path, tag: str) -> Path:
    """A kit folder: the files beside _runtime, and the runtime, each saying which kit."""
    root.mkdir(parents=True)
    for name in _TOP:
        (root / name).write_text(f"{tag} {name}", encoding="utf-8")
    pkg = root / "_runtime" / "app" / "nms_savecraft"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{tag}"\n', encoding="utf-8")
    return root


def _run_script(tmp_path: Path, *, pid: int, image: str = updates.LAUNCHER, wait: bool = True,
                alter=None, edit=None) -> tuple[Path, Path, subprocess.Popen]:
    """``edit``: a change to the script's text, to make one of its steps fail."""
    old = _kit(tmp_path / "installed", "old")
    new = _kit(tmp_path / "work" / "unpacked" / "NMSSavecraft", "new")
    if alter is not None:
        alter(old, new)
    log = tmp_path / "u.log"
    text = updates.updater_script(pid=pid, src=new, dst=old, work=tmp_path / "work", log=log,
                                  image=image)
    if edit is not None:
        text = edit(text)
    text = text.replace('start "" ', '>>"%LOG%" echo STARTED ')
    say = next(line for line in text.splitlines() if "MessageBox" in line)
    text = text.replace(say, '>>"%LOG%" echo SAID %MSG%')
    script = tmp_path / "u.cmd"
    script.write_text(text, encoding=updates._SCRIPT_ENCODING)
    proc = subprocess.Popen([updates._cmd_exe(), "/c", str(script)], cwd=str(tmp_path),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if wait:
        proc.wait(timeout=60)
    return old, log, proc


def _gone_pid() -> int:
    """The id of a process that has already exited."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _says(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


@windows_only
def test_the_script_installs_every_file_and_tidies_up(tmp_path):
    installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), image="NMSSavecraft-console.exe")
    for name in _TOP:
        assert _says(installed, name) == f"new {name}"
    assert updates.staged_version(installed) == "new"
    assert not (installed / "_runtime.old").exists()
    assert not (tmp_path / "work").exists()
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert "Installed." in text and f"STARTED \"{installed}\\{updates.LAUNCHER}\"" in text


@windows_only
def test_the_script_waits_for_the_process_to_exit(tmp_path):
    """No file of the kit is in use here, so only the process id holds the script back."""
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(4)"])
    try:
        installed, log, proc = _run_script(tmp_path, pid=sleeper.pid, wait=False)
        time.sleep(2)
        assert proc.poll() is None, "the script went on while the app still ran"
        assert updates.staged_version(installed) == "old"
        assert _says(installed, updates.LAUNCHER) == f"old {updates.LAUNCHER}"
    finally:
        sleeper.wait(timeout=30)
    proc.wait(timeout=60)
    assert updates.staged_version(installed) == "new"
    assert "Installed." in log.read_text(encoding=updates._SCRIPT_ENCODING)


@windows_only
def test_a_copy_failing_part_way_puts_back_every_file(tmp_path):
    """The copy writes the files beside _runtime first; when it then fails, the old kit
    comes back whole: launchers, DLLs and ._pth as they were, and nothing the new one
    added left behind."""
    def alter(old: Path, new: Path) -> None:
        # The new kit brings a file the old one has a folder in the place of: the copy
        # fails there, after the launchers and the DLLs were written.
        (old / "zz-blocked.txt").mkdir()
        (new / "zz-blocked.txt").write_text("new", encoding="utf-8")
        (new / "python313.dll").write_text("new", encoding="utf-8")

    installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter)
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert "could not write zz-blocked.txt" in text
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert not (installed / "python313.dll").exists()
    assert updates.staged_version(installed) == "old"
    assert not (installed / "_runtime.old").exists()
    assert not (installed / "_runtime.new").exists()
    assert "SAID" in text and "unchanged" in text
    assert f"STARTED \"{installed}\\{updates.LAUNCHER}\"" in text


@windows_only
def test_a_runtime_that_cannot_be_moved_leaves_every_file_in_place(tmp_path):
    """A file of the old runtime still open: the swap is called off before the copy, and
    the program the gate deleted is back."""
    held: list = []

    def alter(old: Path, new: Path) -> None:
        held.append(open(old / "_runtime" / "app" / "nms_savecraft" / "__init__.py", "rb"))  # noqa: SIM115

    try:
        installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter,
                                        image="NMSSavecraft-console.exe")
    finally:
        for f in held:
            f.close()
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert "could not move the old _runtime aside" in text
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert updates.staged_version(installed) == "old"
    assert not (installed / "_runtime.new").exists()
    assert "unchanged" in text and "STARTED" in text


def _hold(path: Path, share: int = 0x1):
    """Open ``path`` the way another program can: nobody else may write, rename or delete
    it while it is held (with ``share=0`` not even read it). Returns the handle to close."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.HANDLE]
    generic_read_write, open_always = 0xC0000000, 4
    handle = kernel32.CreateFileW(str(path), generic_read_write, share, None,
                                  open_always, 0x80, None)
    assert handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    return lambda: kernel32.CloseHandle(handle)


def _many_files(new: Path) -> None:
    """Enough runtime that the copy takes a while, and a file it reaches last."""
    lib = new / "_runtime" / "app" / "lib"
    lib.mkdir(parents=True)
    for i in range(1500):
        (lib / f"m{i:04}.py").write_text("x = 1\n" * 20, encoding="utf-8")
    tk = new / "_runtime" / "tcl" / "tk8.6"
    tk.mkdir(parents=True)
    (tk / "tk.tcl").write_text("new tk", encoding="utf-8")


_PLANT = r"""
import ctypes, sys, time
from ctypes import wintypes
from pathlib import Path

installed, planted, stop = (Path(a) for a in sys.argv[1:4])
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateFileW.restype = wintypes.HANDLE
k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
deadline = time.time() + 60
while time.time() < deadline and not stop.exists():
    runtime = installed / "_runtime.new"
    if not runtime.exists() and (installed / "_runtime.old").exists():
        runtime = installed / "_runtime"
    if (runtime / "app" / "lib").exists():
        target = runtime / "tcl" / "tk8.6" / "tk.tcl"
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = k.CreateFileW(str(target), 0xC0000000, 0x1, None, 4, 0x80, None)
        planted.write_text(str(target), encoding="utf-8")
        while time.time() < deadline and not stop.exists():
            time.sleep(0.05)
        k.CloseHandle(handle)
        break
    time.sleep(0.001)
"""


@windows_only
def test_a_file_held_in_the_new_runtime_mid_copy_leaves_a_working_install(tmp_path):
    """Regression (seen in a real update): once the copy of the new runtime had begun,
    another program opened a file it was about to write. The copy failed, the half-copied
    runtime could not be removed, the old one could not be renamed back, the app could not
    start -- and the user was told the previous version had been restored.

    As in the real case, the file is planted in whichever runtime folder is being written,
    by another process: a thread here could free a test's Tk objects off the main thread."""
    planter: list = []
    stop = tmp_path / "stop"
    planted = tmp_path / "planted"

    def alter(old: Path, new: Path) -> None:
        _many_files(new)
        planter.append(subprocess.Popen([sys.executable, "-c", _PLANT, str(old), str(planted),
                                         str(stop)]))

    try:
        installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter)
    finally:
        stop.write_text("", encoding="utf-8")
        planter[0].wait(timeout=30)
    assert planted.exists(), "the copy finished before the file could be planted"
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert updates.staged_version(installed) == "old"
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert not (installed / "_runtime.old").exists()
    assert "restored" not in text, "nothing was replaced, so nothing was restored"
    assert "SAID" in text and "unchanged" in text
    assert f"STARTED \"{installed}\\{updates.LAUNCHER}\"" in text


@windows_only
def test_a_new_runtime_that_cannot_be_read_in_full_changes_nothing(tmp_path):
    """The copy of the new runtime fails part-way (here a file of the download is held):
    the installed version is not touched at all, and what was copied is taken away."""
    closers: list = []

    def alter(old: Path, new: Path) -> None:
        _many_files(new)
        closers.append(_hold(new / "_runtime" / "tcl" / "tk8.6" / "tk.tcl", share=0))

    try:
        installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter)
    finally:
        for close in closers:
            close()
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert "could not be copied in full" in text
    assert updates.staged_version(installed) == "old"
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert not (installed / "_runtime.new").exists()
    assert not (installed / "_runtime.old").exists()
    assert "unchanged" in text and "STARTED" in text


@windows_only
def test_a_leftover_new_runtime_is_cleared_first(tmp_path):
    def alter(old: Path, new: Path) -> None:
        stale = old / "_runtime.new" / "app"
        stale.mkdir(parents=True)
        (stale / "stale.txt").write_text("from an earlier try", encoding="utf-8")

    installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter)
    assert updates.staged_version(installed) == "new"
    assert not (installed / "_runtime" / "app" / "stale.txt").exists()
    assert not (installed / "_runtime.new").exists()
    assert "Installed." in log.read_text(encoding=updates._SCRIPT_ENCODING)


@windows_only
def test_a_leftover_new_runtime_that_cannot_be_cleared_cancels(tmp_path):
    held: list = []

    def alter(old: Path, new: Path) -> None:
        stale = old / "_runtime.new"
        stale.mkdir()
        held.append(_hold(stale / "stale.txt"))

    try:
        installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), alter=alter)
    finally:
        for close in held:
            close()
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert updates.staged_version(installed) == "old"
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert "unchanged" in text and "STARTED" in text


_SWAP = 'ren "%DST%\\_runtime.new" "_runtime"'
_PUT_BACK = 'ren "%DST%\\_runtime.old" "_runtime"'


@windows_only
def test_a_swap_that_fails_puts_the_old_runtime_back(tmp_path):
    installed, log, _ = _run_script(
        tmp_path, pid=_gone_pid(),
        edit=lambda t: t.replace(_SWAP, 'ren "%DST%\\_runtime.missing" "_runtime"'))
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    assert updates.staged_version(installed) == "old"
    for name in _TOP:
        assert _says(installed, name) == f"old {name}", name
    assert not (installed / "_runtime.old").exists()
    assert "previous version was restored" in text
    assert f"STARTED \"{installed}\\{updates.LAUNCHER}\"" in text


@windows_only
def test_an_old_runtime_that_cannot_be_put_back_is_kept_and_said_plainly(tmp_path):
    """Never "restored" unless it was: the old runtime and the files beside it are kept,
    the log names them, the user is told where they are, and nothing is started."""
    def edit(text: str) -> str:
        text = text.replace(_SWAP, 'ren "%DST%\\_runtime.missing" "_runtime"')
        return text.replace(_PUT_BACK, 'ren "%DST%\\_runtime.missing" "_runtime"')

    installed, log, _ = _run_script(tmp_path, pid=_gone_pid(), edit=edit)
    text = log.read_text(encoding=updates._SCRIPT_ENCODING)
    kept_runtime = installed / "_runtime.old"
    kept_top = tmp_path / "work" / "top.backup"
    assert (kept_runtime / "app" / "nms_savecraft" / "__init__.py").is_file()
    assert (kept_top / updates.LAUNCHER).is_file()
    said = [line for line in text.splitlines() if "SAID" in line]
    assert said and "restored" not in " ".join(said)
    assert "failed" in said[-1] and str(kept_runtime) in said[-1]
    assert "ERROR" in text and str(kept_runtime) in text and str(kept_top) in text
    assert "STARTED" not in text


# --- tidying up ---------------------------------------------------------------


def test_clean_temp_removes_old_work_but_keeps_this_run_and_recent_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.tempfile, "gettempdir", lambda: str(tmp_path))
    old_dir = tmp_path / f"{updates.TEMP_PREFIX}111"
    old_dir.mkdir()
    (old_dir / "junk.txt").write_text("x", encoding="utf-8")
    old_script = tmp_path / f"{updates.TEMP_PREFIX}111.cmd"
    old_script.write_text("@echo off", encoding="utf-8")
    fresh_log = tmp_path / f"{updates.TEMP_PREFIX}111.log"
    fresh_log.write_text("what happened", encoding="utf-8")
    mine = tmp_path / f"{updates.TEMP_PREFIX}999"
    mine.mkdir()
    unrelated = tmp_path / "something-else"
    unrelated.mkdir()
    hour_ago = time.time() - 3600           # not another copy's update running now
    for path in (old_dir, old_script, fresh_log):
        os.utime(path, (hour_ago, hour_ago))
    monkeypatch.setattr(updates, "_alive", lambda pid: False)

    updates.clean_temp(pid=999)

    assert not old_dir.exists()
    assert not old_script.exists()
    assert fresh_log.exists(), "the log is what a failed install told the user to read"
    assert mine.exists()
    assert unrelated.exists()


def test_clean_temp_eventually_takes_the_logs_too(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.tempfile, "gettempdir", lambda: str(tmp_path))
    stale = tmp_path / f"{updates.TEMP_PREFIX}111.log"
    stale.write_text("old news", encoding="utf-8")
    hour_ago = time.time() - 3600
    os.utime(stale, (hour_ago, hour_ago))
    monkeypatch.setattr(updates, "_alive", lambda pid: False)
    updates.clean_temp(pid=999, keep_logs_for=-1)
    assert not stale.exists()


def test_clean_temp_survives_an_unreadable_temp_dir(monkeypatch):
    def boom(*a, **k):
        raise OSError("nope")

    monkeypatch.setattr(updates.Path, "glob", boom)
    updates.clean_temp(pid=1)  # must not raise


def test_clean_temp_leaves_another_copy_s_update_that_may_be_running(tmp_path, monkeypatch):
    """Review 2 B8: a copy whose process runs, or whose update changed lately (its script
    may be swapping now), keeps its folder and script."""
    monkeypatch.setattr(updates.tempfile, "gettempdir", lambda: str(tmp_path))
    hour_ago = time.time() - 3600
    running = tmp_path / f"{updates.TEMP_PREFIX}222"
    running.mkdir()
    os.utime(running, (hour_ago, hour_ago))
    fresh = tmp_path / f"{updates.TEMP_PREFIX}333.cmd"
    fresh.write_text("@echo off", encoding="utf-8")
    monkeypatch.setattr(updates, "_alive", lambda pid: pid == 222)
    updates.clean_temp(pid=999)
    assert running.exists() and fresh.exists()


def test_this_process_is_alive_and_pid_zero_is_not():
    assert updates._alive(os.getpid()) and not updates._alive(0)
