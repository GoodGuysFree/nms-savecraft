"""Shared fixtures. Keeps every test away from this machine's real user folders and your
manual save backups (see the write guard). Ported from NMS Save Vault's suite."""
from __future__ import annotations

import errno
import functools
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

from . import cpu_share

# --- a turn of Tk's events that always comes back ------------------------------------------
#
# ``update()`` returns only once no event waits. On a Mac (Tk 8.6) drawing can outlast the
# timers a window runs, so one is always due and ``update()`` never returned: the app's own
# waits hung for minutes (D1, actions.pump), and once a full run hung at 97% inside a test's
# ``root.update()`` (a tester's T3). In the tests every ``update()`` handles what waits, as
# before, but for at most UPDATE_MOST_S, then comes back: a test that needs more turns asks
# again (test_gui.pump loops).
UPDATE_MOST_S = 2.0


def _bounded_update(self) -> None:
    import _tkinter
    import time
    end = time.perf_counter() + UPDATE_MOST_S
    flags = _tkinter.ALL_EVENTS | _tkinter.DONT_WAIT
    while self.tk.dooneevent(flags) and time.perf_counter() < end:
        pass


def _bound_tk_update() -> None:
    try:
        import tkinter
    except ImportError:                 # no Tk here: nothing to bound
        return
    tkinter.Misc.update = _bounded_update


_bound_tk_update()


def pytest_configure(config):
    """At most four xdist workers, off one of the fastest cores, at idle priority, so the user
    can still work while the suite runs (at least one performance core is left free; see
    tests/cpu_share.py); once, in pytest's own process: its workers and all the tests start
    inherit it."""
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        asked = getattr(config.option, "numprocesses", None)
        n = cpu_share.workers(asked)
        if n != asked:
            config.option.numprocesses = n
            # xdist made its list of workers from -n already (its pytest_cmdline_main)
            tx = list(getattr(config.option, "tx", None) or ())
            if tx and all(t == "popen" for t in tx):
                config.option.tx = ["popen"] * n
        cpu_share.apply()


# --- the write guard --------------------------------------------------------------------
#
# Real save data is strictly read-only, and so is everything in the real user folders. Two
# layers:
#
# 1. every test (but the slow real-data checks, which read real data on purpose) runs with
#    the user folders pointed at fresh temp folders (%LOCALAPPDATA%, %APPDATA%, HOME, XDG);
# 2. an audit hook sees every file write, rename, delete and mkdir of the process and
#    REFUSES one under the real folders or the backups (PermissionError: the write never
#    happens), for every test. The test that tried fails; a try outside any test (a session
#    fixture, its teardown) fails the run at the end.

_REAL_ENV = {name: os.environ.get(name) for name in (
    "LOCALAPPDATA", "APPDATA", "HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")}
_REAL_HOME = Path.home()
#: Your own manual save backups, which no test may write to either: the folders this variable
#: names, separated as PATH is (none when it is not set). The repo never names them.
PROTECT_ENV = "NMSSAVECRAFT_TEST_PROTECT"


def _protected(value: str | None) -> tuple[Path, ...]:
    return tuple(Path(p.strip()) for p in (value or "").split(os.pathsep) if p.strip())


BACKUPS = _protected(os.environ.get(PROTECT_ENV))


def _norm(path) -> str:
    try:
        text = os.fsdecode(path)
    except TypeError:
        return ""
    # a long-path or device name (\\?\C:\..., \\.\C:\..., \\?\UNC\server\share\...) names the
    # same file as the plain one: the vault's store opens its files so (core safety.long_path)
    forward = text.replace("/", "\\")
    if os.name == "nt" and forward[:8].upper() == "\\\\?\\UNC\\":
        text = "\\\\" + forward[8:]
    elif os.name == "nt" and forward[:4] in ("\\\\?\\", "\\\\.\\"):
        text = forward[4:]
    return os.path.normcase(os.path.abspath(text))


def _guarded_roots(backups: tuple[Path, ...] | None = None) -> tuple[str, ...]:
    """The real per-user folders on every OS: Windows' AppData, the XDG folders (Linux, with
    the Steam and Proton saves under ~/.local/share/Steam), macOS' Application Support,
    Flatpak's app data; and your manual backups."""
    home = _REAL_HOME
    backups = BACKUPS if backups is None else backups
    roots = [_REAL_ENV["LOCALAPPDATA"], _REAL_ENV["APPDATA"], *(str(b) for b in backups),
             _REAL_ENV["XDG_CONFIG_HOME"] or str(home / ".config"),
             _REAL_ENV["XDG_DATA_HOME"] or str(home / ".local" / "share"),
             _REAL_ENV["XDG_CACHE_HOME"] or str(home / ".cache"),
             str(home / ".steam"), str(home / "Library" / "Application Support"),
             str(home / "Library" / "Caches"), str(home / ".var" / "app")]
    return tuple(_norm(r) for r in roots if r)


_GUARDED = _guarded_roots()
#: Where every tmp_path lives (under %LOCALAPPDATA% on Windows).
_ALLOWED = (_norm(tempfile.gettempdir()),)
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_VIOLATIONS: list[str] = []          # since the current test began
_UNATTRIBUTED: list[str] = []        # outside any test: reported when the session ends


def _under(path: str, roots) -> bool:
    return any(path == root or path.startswith(root + os.sep) for root in roots)


def real_write_target(event: str, args: tuple) -> str | None:
    """The guarded path an audit event would write, or None."""
    if event == "open":
        path, mode, flags = (tuple(args) + (None, None, None))[:3]
        if isinstance(path, int):
            return None
        writes = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            mode is None and isinstance(flags, int) and flags & _WRITE_FLAGS)
        targets = [path] if writes else []
    elif event in ("os.rename", "shutil.move"):          # the source goes away too
        targets = list(args[:2])
    elif event in ("shutil.copyfile", "shutil.copytree", "os.link", "os.symlink"):
        targets = list(args[1:2])                         # copying FROM real data is reading
    elif event in ("os.remove", "os.rmdir", "os.mkdir", "os.truncate", "os.utime",
                   "os.chmod", "shutil.rmtree"):
        targets = list(args[:1])
    else:
        return None
    for target in targets:
        path = _norm(target)
        if not path or not _under(path, _GUARDED) or _under(path, _ALLOWED):
            continue
        if path.endswith(".pyc") or f"{os.sep}__pycache__" in path:
            continue                    # Python's own bytecode cache of an installed runtime
        return f"{event}: {path}"
    return None


def _audit(event: str, args: tuple) -> None:
    if event in _AUDITED:
        hit = real_write_target(event, args)
        if hit:
            _VIOLATIONS.append(hit)
            raise PermissionError(errno.EACCES, "the tests never write here", hit)


_AUDITED = frozenset({"open", "os.rename", "shutil.copyfile", "shutil.copytree", "os.link",
                      "os.symlink", "os.remove", "os.rmdir", "os.mkdir", "os.truncate",
                      "os.utime", "os.chmod", "shutil.rmtree", "shutil.move"})
if _GUARDED:
    sys.addaudithook(_audit)


def take_violations() -> list[str]:
    out = list(_VIOLATIONS)
    _VIOLATIONS.clear()
    return out


def start_test() -> None:
    """Tries made since the last test ended (a session or module fixture's setup) belong to
    no test: they are kept for the end of the session, never dropped."""
    _UNATTRIBUTED.extend(take_violations())


def session_violations() -> list[str]:
    """Everything outside a test, the session's teardown included."""
    return _UNATTRIBUTED + take_violations()


def pytest_sessionfinish(session, exitstatus):
    hits = session_violations()
    if hits:
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line("write guard: tried to write under the real user folders "
                                "outside any test:", red=True)
            for hit in hits[:20]:
                reporter.write_line(f"  {hit}", red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


# --- the slow real-data tests read copies ---------------------------------------------------


def newest_build(data_root) -> str:
    """The newest game-data set's build in ``data_root`` ("" when there is none): the tests
    that need real game data read whichever export they find, not one build of it."""
    from nms_savecraft import writer
    if data_root is None:
        return ""
    found = writer.newest_set(Path(data_root))
    return found.build if found is not None else ""


@pytest.fixture(scope="session")
def real_live_folder(tmp_path_factory):
    """``copy(n)``: a copy of this machine's n-th live save folder (``api.live_save_dirs()``
    order), made the first time a test of this process asks for it. The slow real-data tests
    read the copies, never the originals; each xdist worker has its own."""
    from nms_save_vault.core import api
    folders = [Path(f) for f in api.live_save_dirs()]
    dest = tmp_path_factory.mktemp("real-live")
    made: dict[int, Path] = {}

    def copy(n: int) -> Path:
        if n not in made:
            folder = folders[n]
            target = dest / str(n) / folder.name   # the name holds the platform account
            shutil.copytree(folder, target)
            made[n] = target
        return made[n]
    copy.count = len(folders)
    return copy


@pytest.fixture(scope="session")
def real_live_root(real_live_folder):
    """``root((n, slot))``: the parsed newest save of a slot of the n-th live folder's copy,
    read once per process (the tests never change it: every edit is applied to a dump), with
    its game version."""
    from nms_save_vault.core import api
    read: dict[tuple[int, int], tuple[dict, int]] = {}

    def root(save: tuple[int, int]) -> tuple[dict, int]:
        if save not in read:
            member = api.scan_save_dir(real_live_folder(save[0])).slots[save[1]].newest
            read[save] = (api.read_member(member).root, member.info.base_version)
        return read[save]
    return root


@pytest.fixture(scope="session")
def real_live_copy(real_live_folder) -> list[Path]:
    """Copies of this machine's live save folders, for the slow real-data tests: they read the
    copies, never the originals, and check nothing that depends on how many saves the owner
    has. Skips on a machine with none (a fresh clone's)."""
    if not real_live_folder.count:
        pytest.skip("no live saves on this machine")
    return [real_live_folder(n) for n in range(real_live_folder.count)]


def _run_root(tmp_path_factory) -> Path:
    """The run's own base temp folder, which every xdist worker's lies in."""
    base = tmp_path_factory.getbasetemp()
    return base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base


_MAKING: dict[str, threading.Thread] = {}


def _begin_shared(tmp_path_factory, name: str, make) -> None:
    """Start making a folder shared by every xdist worker of the run, in the background, unless
    another process of the run has started it: the first to ask makes it."""
    root = _run_root(tmp_path_factory)
    try:
        (root / f"{name}.lock").mkdir()
    except FileExistsError:
        return
    done = root / f"{name}.done"

    def work():
        try:
            make(root / name)
        except BaseException as exc:            # said to every waiting test, which skips
            done.write_text(f"failed: {type(exc).__name__}: {exc}", encoding="utf-8")
            raise
        done.write_text("ok", encoding="utf-8")
    _MAKING[name] = thread = threading.Thread(target=work, name=f"make {name}", daemon=True)
    thread.start()


def _shared_dir(tmp_path_factory, name: str, make, *, minutes: float = 30) -> Path:
    """The folder ``_begin_shared`` makes (started here when nobody has), once it is made."""
    import time
    _begin_shared(tmp_path_factory, name, make)
    root = _run_root(tmp_path_factory)
    done = root / f"{name}.done"
    deadline = time.monotonic() + minutes * 60
    while not done.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"{name} was not made in {minutes} minutes")
        time.sleep(0.5)
    if name in _MAKING:
        _MAKING[name].join()
    said = done.read_text(encoding="utf-8")
    if said != "ok":
        pytest.skip(f"{name} could not be made: {said}")
    return root / name


def _real_vault() -> Path | None:
    """This machine's vault, or None where there is none."""
    from nms_save_vault.core import api
    try:
        root = Path(api.vault_dir())
    except (OSError, ValueError, api.StoreUnavailable):
        return None
    return root if root.is_dir() else None


def _make_vault_copy(root: Path):
    return lambda target: _copy_vault(root, target / root.name)


@pytest.fixture(scope="session")
def real_vault_copy(tmp_path_factory) -> Path | None:
    """A copy of this machine's vault, or None where there is none. One copy for the whole run,
    shared by the xdist workers (it is large; the tests only read it), started as soon as the
    run's tests are known (pytest_collection_finish)."""
    root = _real_vault()
    if root is None:
        return None
    return _shared_dir(tmp_path_factory, "real-vault", _make_vault_copy(root)) / root.name


def _uses_the_vault(item) -> bool:
    return "real_vault_copy" in getattr(item, "fixturenames", ())


def pytest_collection_modifyitems(config, items):
    """The tests that read the vault's copy go last, so the workers run the others while it
    is made; of the slow real-data tests, the longest first (the larger the save, the longer),
    so the run does not end waiting for one of them."""
    from . import real_saves

    def cost(item) -> float:
        if item.get_closest_marker("slow") is None:
            return 0
        save = getattr(getattr(item, "callspec", None), "params", {}).get("save")
        return -real_saves.size(save) if save is not None else -float("inf")
    items.sort(key=lambda item: (_uses_the_vault(item), cost(item)))


def pytest_collection_finish(session):
    if any(_uses_the_vault(item) for item in session.items):
        root = _real_vault()
        if root is not None:
            _begin_shared(session.config._tmp_path_factory, "real-vault", _make_vault_copy(root))


def _copy_vault(root: Path, dest: Path) -> None:
    shutil.copytree(root, dest)
    # the copy's catalog names its own backups, not the real vault's (it keeps whole paths);
    # an in-place backup outside the vault is read where it is (the write guard keeps it)
    catalog = dest / "catalog.json"
    if catalog.is_file():
        import json
        held = json.loads(catalog.read_text(encoding="utf-8"))
        real = os.path.normcase(str(root.resolve()))
        for entry in held.get("entries") or []:
            path = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(path, str) and os.path.normcase(path).startswith(real + os.sep):
                entry["path"] = str(dest / Path(path).resolve().relative_to(root.resolve()))
        catalog.write_text(json.dumps(held, indent=2), encoding="utf-8")


#: The game version of the made-up game data the tests use (tests/test_gamedata.build_root:
#: 7.12 writes 4232, 7.13 writes 4233). A test save is of that game unless a test says
#: otherwise, whatever newer game the core has learned of since.
TEST_GAME_BASE = 4233


@pytest.fixture(autouse=True)
def _saves_of_the_test_game(monkeypatch):
    from nms_save_vault.core import testing
    made = testing.write_steam_save
    monkeypatch.setattr(testing, "write_steam_save",
                        functools.partial(made, base_version=TEST_GAME_BASE))
    made_xbox = getattr(testing, "write_xbox_save", None)   # a core after 0.6.5.3
    if made_xbox is not None:                   # Xbox saves number game versions the same way
        monkeypatch.setattr(testing, "write_xbox_save",
                            functools.partial(made_xbox, base_version=TEST_GAME_BASE))


@pytest.fixture(autouse=True)
def _live_folders_looked_for_again():
    """The poll's list of live save folders (kept a minute) is not carried from one test
    into the next, which may patch where the live folders are."""
    from nms_savecraft import saveindex
    saveindex.forget_live_dirs()
    yield
    saveindex.forget_live_dirs()


@pytest.fixture(autouse=True)
def _nothing_settled_left_over():
    """What the vault settled by itself in an earlier test (one that cuts a write off) is not
    said in this one: each test starts with none kept (writer.take_settled)."""
    from nms_savecraft import writer
    writer.take_settled()
    yield
    writer.take_settled()


@pytest.fixture(autouse=True)
def _no_real_dialogs(monkeypatch):
    """No test may open a real dialog: it would wait on the owner's screen. A test that
    expects one patches it itself; any other is answered as if closed, and the test fails."""
    from tkinter import filedialog, messagebox, simpledialog
    opened: list[str] = []

    def answer(name: str, result):
        def dialog(*args, **kwargs):
            opened.append(f"{name}: {str(args[1] if len(args) > 1 else kwargs.get('message', ''))[:120]}")
            return result
        return dialog
    for name, result in (("showinfo", "ok"), ("showwarning", "ok"), ("showerror", "ok"),
                         ("askyesno", False), ("askokcancel", False), ("askyesnocancel", None),
                         ("askquestion", "no"), ("askretrycancel", False)):
        monkeypatch.setattr(messagebox, name, answer(name, result))
    for name in ("askstring", "askinteger", "askfloat"):
        monkeypatch.setattr(simpledialog, name, answer(name, None))
    for name in ("askopenfilename", "askopenfilenames", "asksaveasfilename", "askdirectory"):
        monkeypatch.setattr(filedialog, name, answer(name, ""))
    try:                                # Savecraft's own boxes
        from nms_savecraft.gui import messagebox as own
    except ImportError:                 # no Tk here: no window either
        own = None
    if own is not None:
        for name, result in (("showinfo", "ok"), ("showwarning", "ok"), ("showerror", "ok"),
                             ("askyesno", False), ("askokcancel", False),
                             ("askyesnocancel", None), ("askstring", None),
                             ("askinteger", None), ("asknotes", None)):
            monkeypatch.setattr(own, name, answer(name, result))
    try:                                # the copied station's own window
        from nms_savecraft.gui import actions
        monkeypatch.setattr(actions, "ask_station", answer("ask_station", False))
    except ImportError:                 # no Tk here: no window either
        pass
    try:                                # the expedition milestone warning (its own window)
        from nms_savecraft.gui import milestonewarn
        monkeypatch.setattr(milestonewarn, "asked",
                            lambda app, names: opened.append(
                                f"milestonewarn: {', '.join(names)[:120]}") or False)
    except ImportError:                 # no Tk here: no window either
        pass
    yield
    if opened:
        pytest.fail("a real dialog would have opened:\n" + "\n".join(opened))


@pytest.fixture(autouse=True)
def _no_real_learn_window(monkeypatch):
    """Learn from another save's kinds window waits like a dialog: a test that reaches it
    patches ``actions.choose_kinds`` itself; any other is answered as if closed, and fails."""
    try:
        from nms_savecraft.gui import actions
    except ImportError:                 # no Tk here: no window either
        yield
        return
    opened: list[str] = []
    monkeypatch.setattr(actions, "choose_kinds",
                        lambda app, counts, **k: opened.append(k.get("question", "")))
    yield
    if opened:
        pytest.fail("a real Learn window would have opened: " + "; ".join(opened))


@pytest.fixture(autouse=True)
def _no_update_check_at_start(monkeypatch):
    """A window a test opens never asks whether to check for a newer Savecraft, nor checks
    (the updater's own tests call it themselves)."""
    try:
        from nms_savecraft.gui import updating
    except ImportError:                 # no Tk here: no window either
        return
    monkeypatch.setattr(updating, "AT_START", False)
    from nms_savecraft import whatsnew
    monkeypatch.setattr(whatsnew, "AT_START", False)   # nor shows What's new
    from nms_savecraft.gui import thinning
    monkeypatch.setattr(thinning, "AT_START", False)    # nor finishes a thinning at start
    from nms_savecraft.gui import welcome
    monkeypatch.setattr(welcome, "AT_START", False)     # nor shows the first-start welcome
    from nms_savecraft.gui import pagehelp
    monkeypatch.setattr(pagehelp, "ON_FIRST_VISIT", False)  # nor a page's tip


@pytest.fixture(autouse=True)
def _no_real_user_folders(request, tmp_path_factory, monkeypatch):
    """Point the user folders at temp ones (not for the slow real-data checks), and fail the
    test if it tried to write under the real ones all the same."""
    start_test()
    if request.node.get_closest_marker("slow") is None:
        home = tmp_path_factory.mktemp("user")
        monkeypatch.setenv("LOCALAPPDATA", str(home / "Local"))
        monkeypatch.setenv("APPDATA", str(home / "Roaming"))
        monkeypatch.setenv("HOME", str(home))
        for name, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"),
                          ("XDG_CACHE_HOME", ".cache")):
            monkeypatch.setenv(name, str(home / sub))
    yield
    hits = take_violations()
    if hits:
        pytest.fail("tried to write under the real user folders:\n" + "\n".join(hits[:20]))


# A save Held shares (Held.shared_root) that a reader changed fails at its next look: no
# reader that changes what it is given may get one (responsiveness, 2026-11-23).
from nms_savecraft import held as _held  # noqa: E402

_held.CHECK_SHARED = True
