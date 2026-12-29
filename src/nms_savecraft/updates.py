"""Check GitHub for a newer release, and install it: NMS Save Vault's updater, for
Savecraft.

Network use is opt-in and is the only network use Savecraft has: the first run asks, the
answer is kept in the settings (``config.Settings.update_check``: ``ask`` / ``on`` / ``off``),
and nothing is contacted until the answer is ``on``. Checks are throttled to once a day.

Installing is a second, separate consent -- the check alone never downloads anything.
When the user does ask for it, the flow is:

    fetch_latest -> download the release zip -> unpack to a temp folder -> verify it
    -> write a small updater script -> launch it detached and exit

When the releases carry update kits (``smallupdate``), only what changed is downloaded and the
new version is put together from that and the installed files; the rest is the same, and the
whole zip stays the way back whenever the kits cannot be used.

The hand-off is not optional. A running app holds its own launcher and its runtime DLLs
open, so it cannot overwrite itself; something outside the process has to wait for it to
exit and then swap the files. That is all the updater script does.

Only the packaged portable app can update itself. Running from a source checkout there is
no ``_runtime`` layout to replace, and :func:`portable_root` returns ``None``.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from . import __version__

# Values for AppState.update_check
ASK = "ask"
ON = "on"
OFF = "off"

API_LATEST = "https://api.github.com/repos/GoodGuysFree/nms-savecraft/releases/latest"
RELEASES_PAGE = "https://github.com/GoodGuysFree/nms-savecraft/releases/latest"
#: Every release with its notes, for What's new on the bar: read only when it is clicked.
API_RELEASES = "https://api.github.com/repos/GoodGuysFree/nms-savecraft/releases?per_page=100"

TIMEOUT_SECONDS = 6
#: A release zip is tens of megabytes; the per-read timeout has to be far more generous
#: than the one used for a small JSON call.
DOWNLOAD_TIMEOUT_SECONDS = 60
_CHUNK = 64 * 1024

_USER_AGENT = f"NMSSavecraft/{__version__} (+{RELEASES_PAGE})"  # GitHub rejects requests without one

_NUMBER = re.compile(r"\d+")
#: A Savecraft app release's tag ("v0.1.0"); core-only wheels are tagged "core-v...".
_APP_TAG = re.compile(r"^[vV]\d+(\.\d+)*$")
_VERSION_LINE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)

#: The install folder is a folder, not a file: this is its launcher and the folder the
#: release zip wraps everything in.
LAUNCHER = "NMSSavecraft.exe" if os.name == "nt" else "NMSSavecraft"
APP_FOLDER = "NMSSavecraft"
#: Exported by ``packaging/sitecustomize.py`` (Windows) or the launcher; the install directory of the packaged app.
ROOT_ENV = "NMSSAVECRAFT_PORTABLE_ROOT"
#: Temp folders and scripts left by an update, cleaned up on the next start.
TEMP_PREFIX = "nmssavecraft-update-"
#: How long an update log is kept before the sweep takes it (a week).
LOG_RETENTION_SECONDS = 7 * 24 * 60 * 60

#: Where a release asset is allowed to come from. GitHub redirects the download to a
#: storage host, so the check has to cover the redirect target too (see _TrustedRedirect).
_TRUSTED_HOSTS = frozenset({"github.com", "api.github.com", "codeload.github.com"})
_TRUSTED_SUFFIX = ".githubusercontent.com"


class UpdateCheckError(Exception):
    """The check could not be completed (offline, rate-limited, bad response, ...)."""


class UpdateInstallError(Exception):
    """The download or the install could not be completed."""


@dataclass(frozen=True)
class Release:
    version: str
    page_url: str
    name: str = ""
    #: The downloadable installer zip. Empty when the release has no zip attached, in
    #: which case the app can only offer the download page.
    asset_url: str = ""
    asset_name: str = ""
    asset_size: int = 0
    #: The SHA-256 GitHub gives for it, or blank.
    asset_sha256: str = ""
    #: The update kits (``smallupdate.Kit``) that lead here from this version, in order; none
    #: when only the whole zip does.
    kits: tuple = ()

    @property
    def has_asset(self) -> bool:
        return bool(self.asset_url)

    @property
    def download_size(self) -> int:
        """What installing it downloads: the kits when there are any, else the zip."""
        return sum(kit.size for kit in self.kits) or self.asset_size


def parse_version(text: str) -> tuple[int, ...]:
    """``"v0.0.10"`` -> ``(0, 0, 10)``. Non-numeric junk is ignored rather than fatal."""
    return tuple(int(n) for n in _NUMBER.findall(text or ""))


def is_newer(candidate: str, current: str = __version__) -> bool:
    """True if ``candidate`` is a strictly higher version than ``current``.

    Compared component-wise as integers, so 0.0.10 correctly beats 0.0.9 (string
    comparison would not).
    """
    a, b = parse_version(candidate), parse_version(current)
    if not a or not b:
        return False  # unparseable: never nag on a guess
    length = max(len(a), len(b))
    return a + (0,) * (length - len(a)) > b + (0,) * (length - len(b))


def due(last_check: str, today: date | None = None) -> bool:
    """True if a check has not yet run today. A blank or unparseable date means 'due'."""
    today = today or date.today()
    try:
        return date.fromisoformat(last_check) < today
    except (TypeError, ValueError):
        return True


# --- talking to GitHub -------------------------------------------------------


def is_trusted_url(url: str) -> bool:
    """True for an HTTPS URL on a GitHub host.

    The download URL arrives inside a JSON document, so it is data, not something this
    program decided. Pinning the host means a surprising or tampered-with response cannot
    aim the downloader at an arbitrary server.
    """
    parts = urllib.parse.urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    return host in _TRUSTED_HOSTS or host.endswith(_TRUSTED_SUFFIX)


class _TrustedRedirect(urllib.request.HTTPRedirectHandler):
    """Keeps the host check honest across the redirect GitHub uses for asset downloads."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_trusted_url(newurl):
            raise UpdateInstallError(f"the download was redirected off GitHub, to {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


#: The kit each system updates itself with, by its platform key: the end of its file name.
KIT_ENDINGS = {"windows": ".zip", "linux-x86_64": "-linux-x86_64.tar.gz",
               "macos-arm64": "-macos-arm64.tar.gz"}


def platform_key() -> str:
    """The kit this computer updates itself with, as the release files name it; blank where
    there is no updater (an Intel Mac, which has no kit). The macOS updater is the Linux one
    (posixswap.py) on the Apple silicon kit; it has not been tried on a Mac yet."""
    if os.name == "nt":
        return "windows"
    if sys.platform == "linux" and platform.machine() in ("x86_64", "AMD64"):
        return "linux-x86_64"
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "macos-arm64"
    return ""


def _pick_asset(payload: dict) -> tuple[str, str, int, str]:
    """The kit attached to a release for this computer: ``(url, name, size, sha256)``, or
    blanks. The zip is the Windows one, the release's first."""
    ending = KIT_ENDINGS.get(platform_key(), ".zip")
    for asset in payload.get("assets") or ():
        name = asset.get("name") or ""
        url = asset.get("browser_download_url") or ""
        if name.lower().endswith(ending) and is_trusted_url(url):
            digest = str(asset.get("digest") or "")
            return (url, name, int(asset.get("size") or 0),
                    digest[7:].lower() if digest.startswith("sha256:") else "")
    return "", "", 0, ""


def _get_json(url: str, timeout: int):
    """One JSON answer from the GitHub API. Raises :class:`UpdateCheckError` on any failure."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise UpdateCheckError(f"GitHub returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateCheckError(f"could not reach GitHub: {exc}") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise UpdateCheckError(f"unexpected response from GitHub: {exc}") from exc


#: Where a release's page may be: Savecraft's own releases on GitHub.
_PAGE_PREFIX = "https://github.com/GoodGuysFree/nms-savecraft/releases/"


def release_page(url: object) -> str:
    """The page to open for a release: GitHub's own ``html_url`` when it is a page of
    Savecraft's releases on github.com over https, else the fixed releases page; a browser is
    never sent anywhere else by what an answer says."""
    if isinstance(url, str) and url.startswith(_PAGE_PREFIX) and not any(
            c in url for c in ' \t\r\n"<>\\'):
        return url
    return RELEASES_PAGE


def fetch_latest(url: str = API_LATEST, timeout: int = TIMEOUT_SECONDS) -> Release:
    """Ask GitHub for the latest release. Raises :class:`UpdateCheckError` on any failure."""
    payload = _get_json(url, timeout)

    # an answer of another shape is a failed check, never "up to date"
    try:
        if not isinstance(payload, dict):
            raise TypeError("not a release")
        tag = payload.get("tag_name") or payload.get("name") or ""
        if not isinstance(tag, str):
            raise TypeError("a version tag that is not text")
        if not tag:
            raise UpdateCheckError("GitHub returned a release with no version tag")
        asset_url, asset_name, asset_size, asset_sha256 = _pick_asset(payload)
        return Release(
            version=tag.lstrip("vV"),
            page_url=release_page(payload.get("html_url")),
            name=str(payload.get("name") or ""),
            asset_url=asset_url,
            asset_name=asset_name,
            asset_size=asset_size,
            asset_sha256=asset_sha256,
        )
    except (AttributeError, TypeError, ValueError) as exc:
        raise UpdateCheckError(f"unexpected response from GitHub: {exc}") from exc


def check(current: str = __version__, url: str = API_LATEST) -> Release | None:
    """The newer release, or ``None`` if this build is already current."""
    latest = fetch_latest(url)
    if not is_newer(latest.version, current):
        return None
    return replace(latest, kits=find_kits(latest, current)) if can_install(latest)[0] else latest


def find_kits(release: Release, current: str = __version__, url: str = API_RELEASES,
              timeout: int = TIMEOUT_SECONDS) -> tuple:
    """The update kits from ``current`` to ``release``; none when there are none to use, or
    GitHub's list of releases cannot be read: the whole zip is there for that."""
    from . import smallupdate
    if not smallupdate.close_enough(current, release.version):
        return ()
    try:
        return smallupdate.plan(_get_json(url, timeout), current, release.version)
    except (UpdateCheckError, AttributeError, KeyError, TypeError, ValueError):
        return ()


# --- the release notes between two versions -----------------------------------


@dataclass(frozen=True)
class ReleaseNote:
    version: str
    #: The day it was published (``YYYY-MM-DD``), or blank.
    date: str
    #: The release's notes as GitHub keeps them: markdown.
    body: str


def is_app_tag(tag) -> bool:
    """True for a Savecraft app release's tag; not a core-only wheel's (``core-v...``)."""
    return isinstance(tag, str) and bool(_APP_TAG.match(tag))


def select_notes(payload, current: str, offered: str) -> list[ReleaseNote]:
    """The notes of every app release after ``current`` up to and including ``offered``,
    newest first: no pre-release, no draft, no core-only release. A malformed entry is
    skipped."""
    notes: dict[tuple[int, ...], ReleaseNote] = {}
    for item in payload:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        if not is_app_tag(tag):
            continue
        version = tag.lstrip("vV")
        if not is_newer(version, current) or is_newer(version, offered):
            continue
        published = item.get("published_at")
        body = item.get("body")
        notes.setdefault(parse_version(version), ReleaseNote(
            version, published[:10] if isinstance(published, str) else "",
            body if isinstance(body, str) else ""))
    return [notes[key] for key in sorted(notes, reverse=True)]


def fetch_notes(current: str = __version__, offered: str = "", url: str = API_RELEASES,
                timeout: int = TIMEOUT_SECONDS) -> list[ReleaseNote]:
    """Ask GitHub for the release notes from ``current`` (not included) to ``offered``.
    Raises :class:`UpdateCheckError` on any failure."""
    payload = _get_json(url, timeout)
    if not isinstance(payload, list):
        raise UpdateCheckError("unexpected response from GitHub: not a list of releases")
    return select_notes(payload, current, offered)


# --- is this build even replaceable? -----------------------------------------


def portable_root(env_value: str | None = None) -> Path | None:
    """The install folder of the packaged app, or ``None`` when running from source.

    Both parts of the layout are checked rather than trusting the variable, because the
    updater replaces whatever this points at.
    """
    root = env_value if env_value is not None else os.environ.get(ROOT_ENV)
    if not root:
        return None
    path = Path(root)
    ok = (path / LAUNCHER).is_file() and (path / "_runtime" / "app").is_dir()
    return path if ok else None


def can_install(release: Release | None = None) -> tuple[bool, str]:
    """Whether an update can be installed in place, and why not when it cannot."""
    if not platform_key():
        return False, "Savecraft cannot update itself on this system yet."
    root = portable_root()
    if root is None:
        return False, (
            "This copy is running from a source checkout, not the packaged app, so there "
            "is nothing for the updater to replace. Update it with git instead."
        )
    if release is not None and not release.has_asset:
        return False, "That release has no download for this system attached to it."
    if os.name != "nt":
        from . import posixswap
        if why := posixswap.blocked(root):
            return False, why
    return True, ""


# --- downloading -------------------------------------------------------------


def download(url: str, dest: Path, progress=None, timeout: int = DOWNLOAD_TIMEOUT_SECONDS) -> Path:
    """Stream ``url`` into ``dest``. ``progress(done, total)`` is called as it arrives.

    ``total`` is 0 when the server does not say how big the file is.
    """
    if not is_trusted_url(url):
        raise UpdateInstallError(f"refusing to download from an unexpected host: {url}")
    dest = Path(dest)
    opener = urllib.request.build_opener(_TrustedRedirect)
    request = urllib.request.Request(
        url, headers={"User-Agent": _USER_AGENT, "Accept": "application/octet-stream"}
    )
    done = 0
    try:
        with opener.open(request, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            if progress:
                progress(0, total)
            with dest.open("wb") as fh:
                while True:
                    chunk = response.read(_CHUNK)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
    except UpdateInstallError:
        raise
    except urllib.error.HTTPError as exc:
        raise UpdateInstallError(f"the download failed with HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateInstallError(f"the download failed: {exc}") from exc

    if total and done != total:
        raise UpdateInstallError(
            f"the download stopped early ({done} of {total} bytes); nothing was installed"
        )
    return dest


def unpack(zip_path: Path, dest: Path, stage=None) -> Path:
    """Extract the release zip into ``dest`` and return the app folder inside it;
    ``stage(STEP_UNPACK, done, total)`` counts the files."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            _reject_escaping_members(archive)
            members = archive.infolist()
            for n, member in enumerate(members):
                if stage and n % 25 == 0:
                    stage(STEP_UNPACK, n, len(members))
                archive.extract(member, dest)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateInstallError(f"the downloaded file is not a usable zip: {exc}") from exc

    app_dir = dest / APP_FOLDER
    if not (app_dir / LAUNCHER).is_file():
        raise UpdateInstallError(
            f"the download does not look like a NMS Savecraft release "
            f"(no {APP_FOLDER}\\{LAUNCHER} inside it)"
        )
    return app_dir


def unpack_tar(tar_path: Path, dest: Path) -> Path:
    """Extract a Linux or macOS kit into ``dest`` and return the app folder inside it. Python's
    "data" filter refuses what would write, or link, outside the folder; it keeps the programs'
    execute bit and the runtime's relative links (the macOS kit's NMSSavecraft.app comes with
    it, the folder's other launcher)."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    app_dir = dest / APP_FOLDER
    try:
        with tarfile.open(tar_path, "r:gz") as archive:
            archive.extractall(dest, filter="data")
        tops = list(dest.iterdir())
        if len(tops) == 1 and (tops[0] / LAUNCHER).is_file():
            tops[0].rename(app_dir)     # NMSSavecraft-<version> in the archive
    except (tarfile.TarError, EOFError, zlib.error, OSError) as exc:
        raise UpdateInstallError(f"the downloaded file could not be unpacked: {exc}") from exc
    if not (app_dir / LAUNCHER).is_file():
        raise UpdateInstallError("the download does not look like a NMS Savecraft release")
    return app_dir


def _reject_escaping_members(archive: zipfile.ZipFile) -> None:
    """Refuse an archive whose entries would write outside the folder we extract into."""
    for name in archive.namelist():
        parts = Path(name.replace("\\", "/")).parts
        if name.startswith("/") or ".." in parts or (len(name) > 1 and name[1] == ":"):
            raise UpdateInstallError(f"the zip contains an unsafe path: {name}")


def staged_version(app_dir: Path) -> str:
    """The version the extracted tree declares, or ``""`` if it cannot be read."""
    init = Path(app_dir) / "_runtime" / "app" / "nms_savecraft" / "__init__.py"
    try:
        text = init.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    match = _VERSION_LINE.search(text)
    return match.group(1) if match else ""


def _powershell() -> str:
    """Windows PowerShell by full path, so PATH cannot decide which one runs."""
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    built_in = system32 / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(built_in) if built_in.is_file() else "powershell"


def _verify_env(exe: Path) -> dict:
    """The environment for the signature check, with PowerShell's own variables removed.

    They are dropped rather than inherited because they may have been set by a *different*
    PowerShell: when the app is started from a PowerShell 7 session, the PS7 variables get
    passed down to Windows PowerShell 5.1, which then fails to load the module
    ``Get-AuthenticodeSignature`` lives in ("the member AuditToString is already present")
    and reports nothing at all. That is a refusal to install every genuine release, so the
    check is given a clean environment instead of a borrowed one.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("PS") and "POWERSHELL" not in key.upper()
    }
    env["NMSSAVECRAFT_VERIFY_PATH"] = str(exe)
    return env


def verify_signature(exe: Path) -> None:
    """Refuse a launcher that is not a validly signed Python Software Foundation binary.

    The packaged launcher is a verbatim renamed copy of CPython's signed ``pythonw.exe``
    (see ``packaging/build_portable.ps1``, which refuses to package anything else), so a
    download whose launcher fails this check is either corrupt or not ours.

    This proves the launcher is genuine; it says nothing about the Python code in
    ``_runtime\\app``, which is unsigned. That part rests on the HTTPS connection to
    GitHub and the host pinning in :func:`is_trusted_url`.
    """
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "$s = Get-AuthenticodeSignature -LiteralPath $env:NMSSAVECRAFT_VERIFY_PATH; "
        "Write-Output $s.Status; "
        "Write-Output $s.SignerCertificate.Subject"
    )
    try:
        # -ExecutionPolicy Bypass applies to this one process and changes nothing on the
        # machine; without it the default Restricted policy can stop PowerShell loading
        # the module Get-AuthenticodeSignature lives in.
        proc = subprocess.run(
            [
                _powershell(), "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass", "-Command", script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=_verify_env(exe),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateInstallError(
            f"could not verify the signature of the downloaded program: {exc}"
        ) from exc

    lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
    status = lines[0] if lines else ""
    subject = lines[1] if len(lines) > 1 else ""
    if not status:
        # No answer at all means the check did not run. Say why rather than reporting an
        # "unknown" signature, which reads like a verdict on the file.
        detail = " ".join((proc.stderr or "").split())[:300] or "no output"
        raise UpdateInstallError(
            f"the signature of the downloaded {LAUNCHER} could not be checked ({detail}). "
            "Nothing was installed."
        )
    if status != "Valid":
        raise UpdateInstallError(
            f"the downloaded {LAUNCHER} is not validly signed (status: {status}). "
            "Nothing was installed."
        )
    if "Python Software Foundation" not in subject:
        raise UpdateInstallError(
            f"the downloaded {LAUNCHER} is signed by an unexpected publisher: "
            f"{subject or 'unknown'}. Nothing was installed."
        )


# --- the hand-off ------------------------------------------------------------

# Batch, because it is the one interpreter guaranteed to be on the machine and it has no
# dependency on the runtime we are in the middle of replacing.
_UPDATER = r"""@echo off
setlocal EnableExtensions
title NMS Savecraft - installing update
set "MOVED="
set "SRC={src}"
set "DST={dst}"
set "WORK={work}"
set "LOG={log}"
set "EXE={launcher}"
set "IMAGE={image}"
set "PID={pid}"
set "TOP=%WORK%\top.backup"
set "NEW=%DST%\_runtime.new"
set "OLD=%DST%\_runtime.old"
rem Every program by full path: this runs with its working folder in %TEMP%, and cmd looks
rem there before System32, so a program planted there under one of these names would run.
set "SYS=%SystemRoot%\System32"

> "%LOG%" echo NMS Savecraft update (started by process {pid}, %IMAGE%)
>>"%LOG%" echo   from %SRC%
>>"%LOG%" echo   into %DST%

rem Keep a copy of every file beside _runtime (the launchers, the Python DLLs, the ._pth)
rem before anything else. The copy below writes over them, and deleting the program the
rem app runs as is how the loop below learns it has really gone, so all of them have to be
rem possible to put back if a later step fails. Copying a running executable is allowed;
rem deleting one is not.
if exist "%TOP%" rmdir /s /q "%TOP%"
mkdir "%TOP%" >nul 2>&1
for %%F in ("%DST%\*") do copy /y "%%~fF" "%TOP%\" >nul 2>&1

rem If any of them did not copy there is nothing to restore it from, and the gate below
rem may delete the only launcher on the machine. Stop here instead: not a file has been
rem touched yet, so the existing install is still whole.
set "MISSING="
for %%F in ("%DST%\*") do if not exist "%TOP%\%%~nxF" set "MISSING=%%~nxF"
if not exist "%TOP%\%IMAGE%" set "MISSING=%IMAGE%"
if defined MISSING (
    >>"%LOG%" echo ERROR: could not take a backup of %MISSING%; nothing was attempted
    call :say "The update could not be prepared, so nothing was changed. Your existing version is intact -- please start NMS Savecraft again."
    goto cleanup
)

rem Wait for the app to exit. First for the process that started this script, whichever
rem program it runs as; then Windows refuses to delete the image of a running process, so
rem a delete that fails means it is still up -- the same test install.bat uses. The
rem process check can only make the wait longer: if it cannot run it reads as "gone", and
rem the delete is still the gate. That can only fail safe: if anything goes wrong the
rem delete does not succeed, the loop times out, and not one file has been touched.
set /a tries=0
:wait
call :running
if not errorlevel 1 goto again
del /f /q "%DST%\%IMAGE%" >nul 2>&1
if not exist "%DST%\%IMAGE%" goto ready
:again
set /a tries+=1
if %tries% GEQ 60 (
    >>"%LOG%" echo ERROR: timed out waiting for the app to close
    call :say "NMS Savecraft did not close, so the update was not installed. Nothing was changed."
    goto cleanup
)
"%SYS%\PING.EXE" -n 2 127.0.0.1 >nul
goto wait

:ready
rem The new runtime is copied beside the live one, never over it: until that copy is
rem whole, nothing the installed version needs has been touched, and a copy that fails
rem part-way (a file held by another program) leaves it exactly as it was. Savecraft keeps
rem its settings per user, outside the install folder, so they are never in play.
set "TARGET=%NEW%"
call :remove
if exist "%NEW%" goto stalenew
"%SYS%\xcopy.exe" "%SRC%\_runtime" "%DST%\_runtime.new\" /e /i /y /q /r >>"%LOG%" 2>&1
if errorlevel 1 goto newfailed
if not exist "%DST%\_runtime.new\app" goto newfailed

rem The files beside _runtime, and any other folder the new kit brings. Each copy is
rem checked: the backup taken above puts the old ones back if one of them fails.
set "FAILED="
for %%F in ("%SRC%\*") do copy /y "%%~fF" "%DST%\" >nul 2>&1 || set "FAILED=%%~nxF"
for /d %%D in ("%SRC%\*") do if /i not "%%~nxD"=="_runtime" "%SYS%\xcopy.exe" "%%~fD" "%DST%\%%~nxD\" /e /i /y /q /r >>"%LOG%" 2>&1 || set "FAILED=%%~nxD"
if defined FAILED goto topfailed

rem The swap: two renames, each checked. The old runtime is moved aside, not deleted, so
rem a failed second rename can put back exactly what was there.
set "TARGET=%OLD%"
call :remove
if exist "%OLD%" goto oldbusy
if exist "%DST%\_runtime" ren "%DST%\_runtime" "_runtime.old" >nul 2>&1
if exist "%DST%\_runtime" goto oldbusy
ren "%DST%\_runtime.new" "_runtime" >nul 2>&1
if exist "%NEW%" goto rollback
if not exist "%DST%\_runtime\app" goto rollback

>>"%LOG%" echo Installed.
set "TARGET=%OLD%"
call :remove
if exist "%OLD%" >>"%LOG%" echo Note: the old _runtime.old could not be removed; the next update removes it
start "" "%DST%\%EXE%"
goto cleanup

rem --- the update is called off: the installed runtime was never touched ---
:stalenew
>>"%LOG%" echo ERROR: a _runtime.new left from an earlier update could not be removed
goto cancel
:newfailed
>>"%LOG%" echo ERROR: the new version could not be copied in full; the installed one was not touched
goto cancel
:topfailed
>>"%LOG%" echo ERROR: could not write %FAILED%
goto cancel
:oldbusy
>>"%LOG%" echo ERROR: could not move the old _runtime aside
goto cancel

:cancel
set "TARGET=%NEW%"
call :remove
if exist "%NEW%" >>"%LOG%" echo Note: the unfinished _runtime.new could not be removed; the next update removes it
call :restoretop
call :verify
if errorlevel 1 goto broken
>>"%LOG%" echo Cancelled; the installed version is unchanged.
call :say "The update could not be installed, so it was cancelled. Your existing version is unchanged. Details: %LOG%"
start "" "%DST%\%EXE%"
goto cleanup

rem --- the old runtime had been moved aside: put it back ---
:rollback
set "MOVED=1"
>>"%LOG%" echo ERROR: the new _runtime could not be put in place; restoring the previous version
if not exist "%OLD%" goto rolledback
set "TARGET=%DST%\_runtime"
call :remove
set /a rtries=0
:putback
if exist "%DST%\_runtime" goto rolledback
ren "%DST%\_runtime.old" "_runtime" >nul 2>&1
if exist "%DST%\_runtime" goto rolledback
set /a rtries+=1
if %rtries% GEQ 5 goto rolledback
"%SYS%\PING.EXE" -n 2 127.0.0.1 >nul
goto putback
:rolledback
call :restoretop
call :verify
if errorlevel 1 goto broken
set "TARGET=%NEW%"
call :remove
>>"%LOG%" echo Restored the previous version.
call :say "The update could not be installed. The previous version was restored. Details: %LOG%"
start "" "%DST%\%EXE%"
goto cleanup

rem --- the previous version is not whole again: say so, and keep what it needs ---
:broken
set "KEEP=1"
set "KEPT=%TOP%"
if defined MOVED if exist "%OLD%" set "KEPT=%OLD% and %TOP%"
>>"%LOG%" echo ERROR: the previous version could not be put back. Its files are kept in %KEPT%
if defined MOVED if exist "%OLD%" goto brokenold
call :say "The update failed, and some of the previous program files could not be put back, so NMS Savecraft may not start. Your saves and settings are not in its folder and were not touched. The previous program files are kept in %TOP%. To put them back by hand: close every program using the folder and copy the files from %TOP% into %DST%. Or download the release again and unzip it over the folder. Details: %LOG%"
goto cleanup
:brokenold
call :say "The update failed, and the previous version could not be put back, so NMS Savecraft may not start. Your saves and settings are not in its folder and were not touched. The previous program files are kept in %KEPT%. To put them back by hand: close every program using the folder, delete %DST%\_runtime if it is there, rename _runtime.old to _runtime, and copy the files from %TOP% into %DST%. Or download the release again and unzip it over the folder. Details: %LOG%"
goto cleanup

:cleanup
if defined KEEP goto keep
if exist "%WORK%" rmdir /s /q "%WORK%"
exit /b
:keep
if exist "%WORK%\unpacked" rmdir /s /q "%WORK%\unpacked"
if exist "%WORK%\release.zip" del /f /q "%WORK%\release.zip"
del /f /q "%WORK%\*.update" >nul 2>&1
exit /b

:running
rem errorlevel 0 while the process that started this script is still listed.
"%SYS%\tasklist.exe" /fi "PID eq %PID%" /nh 2>nul | "%SYS%\find.exe" " %PID% " >nul
exit /b

:remove
rem Delete the folder %TARGET%, trying a few times: a program that has a file in it open
rem (a virus scanner, say) often lets go a moment later. errorlevel 1 if it is still there.
set /a rmtries=0
:remove_again
if not exist "%TARGET%" exit /b 0
rmdir /s /q "%TARGET%" >nul 2>&1
if not exist "%TARGET%" exit /b 0
set /a rmtries+=1
if %rmtries% GEQ 5 exit /b 1
"%SYS%\PING.EXE" -n 2 127.0.0.1 >nul
goto remove_again

:restoretop
rem The files beside _runtime as they were: what the copy added there goes, what it wrote
rem over (and the program the gate deleted) comes back from the backup. A file that cannot
rem be written but already holds the old bytes (one the failed copy could not touch
rem either) counts as put back.
set "RESTOREFAILED="
for %%F in ("%DST%\*") do if not exist "%TOP%\%%~nxF" del /f /q "%%~fF" >nul 2>&1
for %%F in ("%TOP%\*") do call :restoreone "%%~nxF"
exit /b 0

:restoreone
copy /y "%TOP%\%~1" "%DST%\" >nul 2>&1 && exit /b 0
"%SYS%\fc.exe" /b "%TOP%\%~1" "%DST%\%~1" >nul 2>&1 && exit /b 0
set "RESTOREFAILED=%~1"
>>"%LOG%" echo ERROR: could not put back %~1
exit /b 0

:verify
rem errorlevel 0 only if the version is whole again: its launcher, its runtime, and every
rem file beside it.
if defined RESTOREFAILED exit /b 1
if not exist "%DST%\%EXE%" exit /b 1
if not exist "%DST%\_runtime\app\nms_savecraft\__init__.py" exit /b 1
exit /b 0

:say
rem This script's console is hidden, so a message box is the only way to be heard.
set "MSG=%~1"
"%SYS%\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show($env:MSG, 'NMS Savecraft', 'OK', 'Warning')"
exit /b 0
"""


#: cmd.exe reads a batch file in the machine's OEM code page, not UTF-8. Writing the
#: script as UTF-8 mangles every non-ASCII character in the paths baked into it -- and a
#: user whose account is "Amelie" with an accent has exactly that in %TEMP%. A mangled
#: %BACKUP% is the worst case: the launcher gets deleted as the gate, the copy back finds
#: nothing, and the install is left with no program at all. So the script is encoded the
#: way cmd will read it.
_SCRIPT_ENCODING = "oem" if os.name == "nt" else "utf-8"


def _write_script(path: Path, text: str) -> None:
    """Write the updater batch in the encoding cmd.exe will read it back in."""
    try:
        path.write_text(text, encoding=_SCRIPT_ENCODING)
    except (UnicodeEncodeError, LookupError):
        # Characters the OEM code page has no room for (a Cyrillic user name on a
        # Western install, say). Refusing is the safe answer: nothing has been touched.
        raise UpdateInstallError(
            "the install or temporary folder contains characters the updater script "
            "cannot represent, so the update was not installed. Download the release "
            "from the releases page and unzip it over the install folder instead."
        ) from None


def updater_script(*, pid: int, src: Path, dst: Path, work: Path, log: Path,
                   image: str = LAUNCHER) -> str:
    """The batch that waits for process ``pid`` to exit and then swaps the folders.
    ``image``: the program in ``dst`` the process runs as, deleted as the proof it is gone."""
    return _UPDATER.format(
        pid=pid, src=str(src), dst=str(dst), work=str(work), log=str(log), launcher=LAUNCHER,
        image=image,
    )


def _running_image(install_dir: Path) -> str:
    """The kit's program this process runs as (``NMSSavecraft.exe`` or
    ``NMSSavecraft-console.exe``); the launcher when it runs from elsewhere."""
    exe = Path(sys.executable)
    try:
        if exe.name and exe.parent.resolve() == Path(install_dir).resolve():
            return exe.name
    except OSError:
        pass
    return LAUNCHER


@dataclass(frozen=True)
class StagedUpdate:
    """A verified update sitting in a temp folder, waiting to be applied."""

    version: str
    script: Path
    app_dir: Path
    install_dir: Path
    log: Path


# What happens after the download, for ``prepare``'s ``stage(step, done, total)``
STEP_CHECK_DOWNLOAD = "check download"
STEP_INSTALLED = "installed files"
STEP_ASSEMBLE = "assemble"
STEP_UNPACK = "unpack"
STEP_SIGNATURE = "signature"
STEP_TRY = "try"


def prepare(
    release: Release,
    install_dir: Path | None = None,
    *,
    progress=None,
    stage=None,
    workdir: Path | None = None,
    pid: int | None = None,
) -> StagedUpdate:
    """Download, unpack and verify ``release``, ready to be applied on exit.

    ``progress(done, total)`` counts the bytes downloaded; ``stage(step, done, total)`` then
    says which ``STEP_*`` is under way (total 0: not counted).

    Nothing in the install folder is touched here; on any failure the running program is
    exactly as it was.
    """
    def step(name: str) -> None:
        if stage:
            stage(name, 0, 0)

    install_dir = Path(install_dir) if install_dir else portable_root()
    if install_dir is None:
        raise UpdateInstallError(can_install(release)[1])
    if not release.has_asset:
        raise UpdateInstallError("that release has no download for this system attached to it")
    if os.name != "nt":
        return _prepare_posix(release, install_dir, progress, stage)

    pid = os.getpid() if pid is None else pid
    work = Path(workdir) if workdir else Path(tempfile.gettempdir()) / f"{TEMP_PREFIX}{pid}"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    app_dir = _from_kits(release, install_dir, work, progress, stage)
    if app_dir is None:
        zip_path = download(release.asset_url, work / "release.zip", progress=progress)
        step(STEP_CHECK_DOWNLOAD)
        _check_digest(zip_path, release)
        app_dir = unpack(zip_path, work / "unpacked", stage)

    found = staged_version(app_dir)
    if found and not _same_version(found, release.version):
        raise UpdateInstallError(
            f"the download says it is version {found}, but {release.version} was expected. "
            "Nothing was installed."
        )
    step(STEP_SIGNATURE)
    verify_signature(app_dir / LAUNCHER)

    log = work.parent / f"{TEMP_PREFIX}{pid}.log"
    if swaps_itself(app_dir):
        # the new version's own signed Python puts it in place (winswap.py): no script runs
        from . import winswap
        script = winswap.write_args(work.parent / f"{TEMP_PREFIX}{pid}.json", pid=pid,
                                    src=app_dir, dst=install_dir, work=work, log=log,
                                    image=_running_image(install_dir), launcher=LAUNCHER)
    else:
        script = work.parent / f"{TEMP_PREFIX}{pid}.cmd"
        _write_script(script, updater_script(pid=pid, src=app_dir, dst=install_dir, work=work,
                                             log=log, image=_running_image(install_dir)))
    return StagedUpdate(
        version=found or release.version,
        script=script,
        app_dir=app_dir,
        install_dir=install_dir,
        log=log,
    )


def swaps_itself(app_dir: Path) -> bool:
    """Whether the downloaded version brings its own swap (winswap.py, from 0.1.8): then its own
    launcher, the Python Software Foundation's signed pythonw.exe checked by
    :func:`verify_signature`, puts it in place, and no script runs. An antivirus that guards
    folders asked before an unknown ``.cmd`` changed files in Documents (Norton 360, 2026-12);
    a signed program is far more likely to be trusted (expected). A version without it (none
    newer than 0.1.7 should be) is put in place by the batch, as before."""
    return (Path(app_dir) / "_runtime" / "app" / "nms_savecraft" / "winswap.py").is_file() \
        and (Path(app_dir) / LAUNCHER).is_file()


def swap_command(staged: "StagedUpdate") -> list[str]:
    """How the new version's launcher runs its swap: from the folder it was unpacked into, in
    %TEMP%, so nothing in the install folder is held open by it."""
    return [str(staged.app_dir / LAUNCHER), "-m", "nms_savecraft.winswap", str(staged.script)]


def _check_digest(path: Path, release: Release) -> None:
    """Refuse a download whose SHA-256 is not the one GitHub publishes for the asset (on Windows
    the launcher's signature alone does not prove the whole zip)."""
    with path.open("rb") as fh:
        digest = hashlib.file_digest(fh, "sha256").hexdigest()
    if not release.asset_sha256 or digest != release.asset_sha256:
        raise UpdateInstallError("the download is not the file GitHub has. Nothing was "
                                 "installed.")


def _prepare_posix(release: Release, install_dir: Path, progress, stage=None) -> StagedUpdate:
    """``prepare`` on Linux and macOS: in the install folder's ``.update`` (posixswap.py)."""
    from . import posixswap
    work = install_dir / posixswap.WORK
    try:
        if not posixswap.alone(install_dir):
            raise UpdateInstallError("another NMS Savecraft window is open from the same folder: "
                                     "close it first")
        posixswap.begin(install_dir)
        app_dir = _from_kits(release, install_dir, work, progress, stage)
        if app_dir is None:
            path = download(release.asset_url, work / "release.tar.gz", progress=progress)
            if stage:
                stage(STEP_CHECK_DOWNLOAD, 0, 0)
            _check_digest(path, release)
            if stage:
                stage(STEP_UNPACK, 0, 0)
            app_dir = unpack_tar(path, work / "unpacked")
            path.unlink()
        found = staged_version(app_dir)
        if not _same_version(found, release.version):
            raise UpdateInstallError(f"the download says it is version {found or '?'}, but "
                                     f"{release.version} was expected. Nothing was installed.")
        if stage:
            stage(STEP_TRY, 0, 0)
        if why := posixswap.try_out(app_dir):
            raise UpdateInstallError(f"the new version does not start on this computer ({why}). "
                                     "Nothing was installed.")
        return StagedUpdate(found, posixswap.write_script(work), app_dir, install_dir,
                            work / "log")
    except OSError as exc:
        shutil.rmtree(work, ignore_errors=True)
        posixswap.done()                # nothing staged: clean-ups may run again
        raise UpdateInstallError(f"the update could not be prepared: {exc}") from exc
    except UpdateInstallError:
        shutil.rmtree(work, ignore_errors=True)
        posixswap.done()
        raise


def swap_running(wait: float = 3.0) -> bool:
    """On Linux and macOS, at the very start: whether an update's script holds this folder alone (it is
    putting the new version in place). Otherwise the folder's shared lock is taken and kept,
    so the script waits for this window. Asked again for ``wait`` seconds first: a window
    that starts or checks takes the folder alone for an instant too (review 3 F3). Never on
    Windows, whose script waits until the program's file is free."""
    root = portable_root()
    if os.name == "nt" or not platform_key() or root is None:
        return False
    from . import posixswap
    end = time.monotonic() + wait
    while True:
        try:
            if posixswap.shared(root):
                return False
        except OSError:
            return False
        if time.monotonic() >= end:
            return True
        time.sleep(0.2)


def at_start() -> str:
    """On Linux and macOS: share the install folder's lock from now on, and what the last update had to
    say, if it failed ("" otherwise, and always on Windows, whose script says it itself)."""
    root = portable_root()
    if os.name == "nt" or not platform_key() or root is None:
        return ""
    from . import posixswap
    try:
        posixswap.alone(root)
    except OSError:
        pass
    return posixswap.take_result(root)


def _from_kits(release: Release, install_dir: Path, work: Path, progress,
               stage=None) -> Path | None:
    """The new version put together from the update kits and the installed files, or ``None``
    when there are no kits or they did not do: then the whole zip is downloaded."""
    if not release.kits:
        return None
    from . import smallupdate
    try:
        app_dir = smallupdate.build(release.kits, install_dir, work, progress, stage)
        if _same_version(staged_version(app_dir), release.version):
            return app_dir
    except Exception:  # noqa: BLE001 - whatever it is, the whole zip does not depend on it
        pass
    shutil.rmtree(work / "unpacked", ignore_errors=True)
    return None


def _same_version(a: str, b: str) -> bool:
    return parse_version(a) == parse_version(b)


def _cmd_exe() -> str:
    """The system's own cmd.exe, by full path.

    The same reasoning as :func:`_powershell`: the working directory handed to the updater
    is a world-writable temp folder, and Windows searches directories before the system
    one, so letting PATH pick the interpreter would let anything named ``cmd.exe`` run in
    its place.
    """
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    built_in = system32 / "cmd.exe"
    return str(built_in) if built_in.is_file() else "cmd"


def launch(staged: StagedUpdate) -> None:
    """Start the updater and return. The caller must then exit promptly -- the script is
    already waiting for this process to release its files."""
    # A hidden console, not none (as NMS Save Vault does): started with no
    # console (DETACHED_PROCESS), every console program the script runs (the ping it waits
    # with, xcopy) opened a visible window of its own.
    if os.name != "nt":
        from . import posixswap
        try:
            posixswap.launch(staged.script, staged.app_dir, staged.install_dir, LAUNCHER)
        except OSError as exc:
            raise UpdateInstallError(f"could not start the updater: {exc}") from exc
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
    )
    if staged.script.suffix.lower() == ".json":
        # the new version's signed launcher (pythonw: no console of its own) runs winswap.py
        env = dict(os.environ)
        env.pop("NMSSAVECRAFT_NO_BOOTSTRAP", None)
        try:
            subprocess.Popen(  # noqa: S603 - the downloaded launcher, its signature checked
                swap_command(staged), cwd=str(staged.script.parent), creationflags=flags,
                close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=env)
        except OSError as exc:
            raise UpdateInstallError(f"could not start the updater: {exc}") from exc
        return
    try:
        subprocess.Popen(  # noqa: S603 - a script this module just wrote, in our temp dir
            [_cmd_exe(), "/c", str(staged.script)],
            cwd=str(staged.script.parent),
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise UpdateInstallError(f"could not start the updater: {exc}") from exc


#: How long another copy's update leftovers are left alone after their last change: its
#: script may be running (review 2 B8).
BUSY_SECONDS = 15 * 60


def _alive(pid: int) -> bool:
    """Whether a process ``pid`` runs (another copy that prepared an update and has not
    exited yet). Unsure counts as running: nothing is deleted on a guess."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.GetLastError() == 5               # access denied: it exists
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) \
                and code.value == 259                       # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _in_use(entry: Path, now: float) -> bool:
    """Whether another copy's update may still be using ``entry``: its copy runs, or the
    entry or that update's log changed lately (its script works now)."""
    m = re.match(re.escape(TEMP_PREFIX) + r"(\d+)", entry.name)
    if m is None:
        return False
    pid = int(m.group(1))
    if entry.is_dir() and (entry / "finished").is_file():
        # its swap ran to the end (winswap.FINISHED); over once the swapping process has gone
        try:
            swapper = int((entry / "finished").read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            swapper = 0
        return _alive(swapper)
    if _alive(pid):
        return True
    for path in (entry, entry.with_name(f"{TEMP_PREFIX}{pid}.log")):
        try:
            if now - path.stat().st_mtime < BUSY_SECONDS:
                return True
        except OSError:
            pass
    return False


def clean_temp(pid: int | None = None, keep_logs_for: float = LOG_RETENTION_SECONDS) -> None:
    """Remove leftovers from a previous update.

    Logs outlive the rest: when an install fails the user is shown the log's path, and
    deleting it on the next start would take the evidence away before they read it.

    Failures are ignored on purpose -- this is tidying, and a file still in use is simply
    cleaned up on a later run.
    """
    root = portable_root()
    if os.name != "nt" and platform_key() and root is not None:
        from . import posixswap
        posixswap.clean(root)
    mine = os.getpid() if pid is None else pid
    try:
        entries = list(Path(tempfile.gettempdir()).glob(f"{TEMP_PREFIX}*"))
    except OSError:
        return
    now = time.time()
    # Matched on the whole pid, not as a prefix: pid 999 must not claim (or spare) the
    # files of pid 9991, which may belong to another instance mid-update.
    ours = f"{TEMP_PREFIX}{mine}"
    for entry in entries:
        if entry.name == ours or entry.name.startswith(f"{ours}."):
            continue  # never delete what this run is using
        try:
            if entry.suffix.lower() == ".log" and now - entry.stat().st_mtime < keep_logs_for:
                continue
            if _in_use(entry, now):
                continue            # another copy's update, maybe running (review 2 B8)
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
        except OSError:
            pass
