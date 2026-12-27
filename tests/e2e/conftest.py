"""End-to-end scenarios: the real window, on a sandbox (a test vault and copies of save
folders, never the live ones), driven as a person would (driver.py).

Saves come from one of two places:

- made-up saves (the default), built here: every clone runs them;
- copies of real save folders, when ``NMSSAVECRAFT_E2E_SAVES`` names a folder holding them
  (copies of ``st_...`` or ``DefaultUser``, made with ``tests/e2e/make_sandbox.py``), with the
  game data ``NMS_SAVECRAFT_TEST_GAMEDATA`` names (without it they are read and shown only).
  They are copied again into the test's temp folder, so a scenario never changes the copies
  either.

Run them with ``uv run pytest -m e2e tests/e2e`` (they are left out of the default run, like
the slow suite).
"""
from __future__ import annotations

import faulthandler
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config

from ..conftest import _guarded_roots
from ..gamedata_env import GAMEDATA
from ..test_gamedata import build_root
from ..test_gui import close, open_app, pump
from ..test_items import inventory, slot
from .driver import Driver

SAVES_ENV = "NMSSAVECRAFT_E2E_SAVES"
SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
STEAM = "st_76561198000000001"


#: Plain unit tests in this folder: they stay in the default run (no window, no sandbox).
NOT_E2E = {"test_make_sandbox.py"}
#: The most one scenario may take before its pytest process is stopped with every thread's
#: stack printed: the driver's own watchdog runs only while Tk's loop turns, and a step stuck
#: outside it (a thread waited on) would otherwise hang the run for ever.
HARD_LIMIT_S = {False: 300, True: 1800}     # made-up saves; copies of real ones


def pytest_configure(config):
    config.addinivalue_line("markers", "made_up: names the made-up saves; skipped, before any "
                                       "copy is made or read, on copies of real saves")


def pytest_collection_modifyitems(items):
    here = Path(__file__).parent
    for item in items:
        path = Path(str(item.fspath))
        if here in path.parents and path.name not in NOT_E2E:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(autouse=True)
def _hard_limit(request):
    """Stop a scenario that hangs: faulthandler prints every thread's stack and ends the
    process (under -n, the worker: the test is reported as crashed and the run goes on)."""
    if Path(str(request.node.fspath)).name in NOT_E2E:
        yield
        return
    faulthandler.dump_traceback_later(HARD_LIMIT_S[bool(os.environ.get(SAVES_ENV, "").strip())],
                                      exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


#: Ship slots a made-up save has (the rest of ``ships`` are free ones), as the game keeps them.
SHIP_SLOTS = 4


def made_up_save(name: str, ships: list[str]) -> dict:
    """A small save of the newest game version: an exosuit with two stacks and ``ships``, then
    free ship slots."""
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Units": 1_000_000, "Nanites": 500, "Specials": 20,
        "Inventory": inventory(slot("OXYGEN", 250, 0), slot("CASING", 3, 1, kind="Product")),
        "ShipOwnership": [{"Name": ship, "Resource": {"Filename": SHIP,
                                                      "Seed": [True, f"0x{51 + i:X}"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 2))}
                          for i, ship in enumerate(ships)]
                         + [{"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
                             "Inventory": inventory()}] * (SHIP_SLOTS - len(ships)),
    }}}


@pytest.fixture(autouse=True)
def _no_real_dialogs(monkeypatch):
    """Savecraft's own dialogs are real here: the driver answers them (the suite's own
    fixture of this name answers them as closed). The OS's native ones (file pickers, Tk's
    native boxes) cannot be driven: a scenario stubs the one it reaches; any other fails."""
    from tkinter import filedialog, messagebox, simpledialog
    opened: list[str] = []

    def native(name):
        def dialog(*args, **kwargs):
            opened.append(name)
            return None
        return dialog
    for module, names in ((messagebox, ("showinfo", "showwarning", "showerror", "askyesno",
                                        "askokcancel", "askyesnocancel", "askquestion",
                                        "askretrycancel")),
                          (simpledialog, ("askstring", "askinteger", "askfloat")),
                          (filedialog, ("askopenfilename", "askopenfilenames",
                                        "asksaveasfilename", "askdirectory"))):
        for name in names:
            monkeypatch.setattr(module, name, native(name))
    yield
    if opened:
        pytest.fail(f"a native dialog would have opened: {opened}")


@pytest.fixture(autouse=True)
def _no_real_learn_window():
    """The Learn window is real here too (the suite's fixture of this name answers it)."""
    yield


@dataclass
class Sandbox:
    folders: list[Path]     # the save folders the window reads and writes (copies)
    vault: Path
    settings: config.Settings
    cache: Path
    real: bool              # copies of real saves

    @property
    def steam(self) -> Path:
        return self.folders[0]

    def root(self, slot: int, folder: Path | None = None) -> dict:
        """The save in ``slot`` as it is on disk now (its newest member, decoded)."""
        found = api.scan_save_dir(folder or self.steam).slots[slot].newest
        return api.read_member(found).root


def _real_copies(tmp_path: Path) -> list[Path] | None:
    value = os.environ.get(SAVES_ENV, "").strip()
    if not value:
        return None
    source = Path(value)
    if not source.is_dir():
        pytest.fail(f"{SAVES_ENV} names {source}, which is not a folder")
    # the user folders are temp ones in a test (conftest): the real ones are checked here
    # a Mac's disk ignores case, which os.path.normcase does not know: fold it there too
    fold = str.casefold if sys.platform == "darwin" else (lambda s: s)
    where = fold(os.path.normcase(str(source.resolve())))
    for root in map(fold, _guarded_roots(backups=())):
        if where == root or where.startswith(root + os.sep) or root.startswith(where + os.sep):
            pytest.fail(f"{SAVES_ENV} names {source}, which holds or sits in the real user "
                        f"folders (the live saves): copy them elsewhere (make_sandbox.py)")
    out = []
    for folder in sorted(p for p in source.iterdir() if p.is_dir()):
        dest = tmp_path / "saves" / folder.name
        shutil.copytree(folder, dest)
        out.append(dest)
    if not out:
        pytest.fail(f"{SAVES_ENV} names {source}, which has no save folder in it")
    return out


@pytest.fixture
def sandbox(request, tmp_path, monkeypatch) -> Sandbox:
    if request.node.get_closest_marker("made_up") and os.environ.get(SAVES_ENV, "").strip():
        pytest.skip("names the made-up saves (nothing copied or read)")
    copies = _real_copies(tmp_path)
    if copies is not None:
        # without the game data the copies are read and shown, never changed (no write
        # scenario runs on them: those name the made-up saves)
        data = GAMEDATA if GAMEDATA is not None and GAMEDATA.is_dir() else None
        folders, real = copies, True
        settings = config.Settings(game_data=str(data) if data else str(tmp_path / "no data"))
    else:
        # the app's own game-data variable and a kit's carried data outrank the settings:
        # the made-up data only (the made-up saves are of its 7.13)
        monkeypatch.delenv(config.GAME_DATA_ENV, raising=False)
        monkeypatch.setattr(config, "CARRIED_DATA", tmp_path / "no carried data")
        live = tmp_path / "saves" / STEAM
        testing.write_steam_save(live, 1, made_up_save("First", ["Swift", "Dart"]),
                                 name="First", saved_at=1_790_000_000)
        testing.write_steam_save(live, 2, made_up_save("Second", ["Comet"]),
                                 name="Second", saved_at=1_790_000_100)
        folders, real = [live], False
        settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    vault = api.create_vault(tmp_path / "vault")
    return Sandbox(folders, vault, settings, tmp_path / "cache", real)


@pytest.fixture
def driver(sandbox, monkeypatch):
    """The window on the sandbox, read, with its driver. The game is taken as closed (a write
    is never refused because No Man's Sky runs on the machine that tests)."""
    with testing.game_closed():
        app = open_app(settings=sandbox.settings, folders=sandbox.folders,
                       vault_root=sandbox.vault, cache_dir=sandbox.cache, history=True,
                       watch=False)
        d = Driver(app)
        d.capture_menus(monkeypatch)
        app.deiconify()
        try:
            # real saves with the full game data are read far slower under the suite's guard
            # and idle priority than in the kit (a test of their own reading is not this)
            started = time.monotonic()
            limit = 600 if sandbox.real else 60
            assert pump(app, lambda: app.snapshot is not None, limit), app.status_text.get()
            d.read_s = time.monotonic() - started
            d.sandbox = sandbox
            yield d
        finally:
            close(app)
