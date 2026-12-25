"""Where Savecraft keeps its own files, and the user's settings.

Its folder is per user (``%LOCALAPPDATA%\\NMS Savecraft`` on Windows): ``settings.json`` and
``cache\\``, the decoded contents of save versions (:mod:`saveindex`), which can always be
deleted. Nothing of Savecraft's own is ever kept in a save folder or in the vault.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "NMS Savecraft"
#: Overrides the game-data folder (a folder holding ``sets/<build>/set.json``).
GAME_DATA_ENV = "NMS_SAVECRAFT_GAMEDATA"
#: The game data the kit carries beside the app (the user never chooses one).
CARRIED_DATA = Path(__file__).resolve().parent / "nmsdata"
THEMES = ("system", "light", "dark")


def app_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nms-savecraft"


def cache_dir() -> Path:
    return app_dir() / "cache"


def private_app_dir() -> Path:
    """:func:`app_dir`, made if missing, readable by this user only on Linux and macOS (report
    0.1.3.t1 F10: what Savecraft keeps there names save folders and accounts). Windows keeps
    a user's local app data private by itself. Never raises: a folder it cannot change stays
    as it is."""
    path = app_dir()
    try:
        path.mkdir(parents=True, exist_ok=True)
        if os.name == "posix" and path.stat().st_mode & 0o077:
            path.chmod(0o700)
    except OSError:
        pass
    return path


@dataclass(frozen=True)
class Settings:
    theme: str = "system"
    game_data: str = ""                 # a game-data folder, used only with none carried
    # the storage save chosen before storage moved into the vault (storage.key_of; "" = none):
    # only read, for the offer to move what it holds
    storage: str = ""
    # "1": that offer was made (once ever)
    storage_offered: str = ""
    # "0": full backups leave the asset storage out (on by default)
    backup_storage: str = ""
    # the random secret a parked base's account is named with (never a
    # digest that could be reversed to the account id); made at the first base parked
    storage_key: str = ""
    page: str = ""                      # the page the window was closed on
    window: str = ""                    # its size and place then, "WxH+X+Y" (not maximized)
    zoomed: str = ""                    # "1": it was maximized
    zoom: str = ""                      # the text size in percent ("120"); "" = as Windows sets it
    one_row: str = ""                   # "1": Assets shows one row per asset
    hidden: str = ""                    # the platforms Assets leaves out, "xbox" or "steam,xbox"
    # the save the Inventories page showed last (storage.key_of)
    inventory_save: str = ""
    # the check for a newer Savecraft: "ask" until the user is
    # asked, then "on" or "off"; and the day it last asked GitHub ("YYYY-MM-DD")
    update_check: str = "ask"
    update_last_check: str = ""
    # "1": the "which save?" lists are sorted by name
    saves_by_name: str = ""
    # each page's save list: the platforms it leaves out and Sort by name, JSON by page (each
    # page has its own stored state)
    save_lists: str = ""
    # the game each page showed of each save with a main game and an expedition, JSON
    # {page: {save: "base" | "expedition"}} (gamechoice.PickedGames)
    games_shown: str = ""
    # "1": the note that something left a slot's loaded save but stays in its other one
    # was shown (once ever)
    told_other_load: str = ""
    # the Assets page's Group by ("" = Nothing) and each kind's sort, as JSON
    # {kind: [column, reversed, mode]}
    assets_group: str = ""
    # "1": Assets lists every exocraft, also those that cannot be made current (a
    # box, ticked at first, hides them)
    exo_all: str = ""
    assets_sorts: str = ""
    # the vault folder chosen in Settings; "" = NMS Save Vault's, else the default place (a
    # vault "somewhere that isn't the standard place")
    vault: str = ""
    # the version whose What's new was shown (once per version)
    whats_new_seen: str = ""
    # "1": the first-start welcome is not shown again ("Don't show this
    # again")
    welcome_hidden: str = ""
    # the pages whose tip was shown, "assets,saves" (once per page); "1": no page tips at all
    # (the first time a user opens a page, a dialog explains how to use that page)
    page_tips_seen: str = ""
    page_tips_hidden: str = ""
    # the Problems table's sort, column widths and filters, as JSON (the
    # Problems page is sortable and filterable)
    problems_view: str = ""

    def vault_dir(self) -> Path | None:
        """The vault folder chosen here; None to use NMS Save Vault's (or the default)."""
        return Path(self.vault) if self.vault else None

    def game_data_dir(self) -> Path | None:
        """The game-data folder in use: the environment's override, else the one the kit
        carries beside the app, else ``game_data`` (running from source; a folder chosen by
        an older Savecraft never overrides the carried one); None when there is none."""
        for candidate in (os.environ.get(GAME_DATA_ENV, ""), str(CARRIED_DATA), self.game_data):
            if candidate and (Path(candidate) / "sets").is_dir():
                return Path(candidate)
        return None


#: What a message says when the game data Savecraft carries is missing: there is nothing to
#: choose in Settings; installing Savecraft again brings it back.
NO_GAME_DATA = ("Savecraft's game data is missing from its folder: install Savecraft again "
                "(the game data comes with it).")


def load() -> Settings:
    path = app_dir() / "settings.json"
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as exc:
        log.warning("the settings are unreadable; the defaults are used: %s", type(exc).__name__)
        if isinstance(exc, ValueError):
            _keep_aside(path)
        return Settings()
    if not isinstance(held, dict):
        return Settings()
    known = {f.name for f in fields(Settings)}
    out = Settings(**{k: v for k, v in held.items() if k in known and isinstance(v, str)})
    return out if out.theme in THEMES else replace(out, theme="system")


def _keep_aside(path: Path) -> None:
    """Settings that do not parse (a power loss mid-write) are kept as
    ``settings.json.unreadable-<time>`` before the defaults are used: the next save would
    otherwise overwrite the only copy of what was chosen. Never fails."""
    try:
        path.replace(path.with_name(f"{path.name}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}"))
    except OSError as exc:
        log.warning("the unreadable settings could not be kept aside: %s", type(exc).__name__)


def save(settings: Settings) -> None:
    """Atomically. Raises ``OSError`` when the folder cannot be written."""
    folder = app_dir()
    folder.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=folder, prefix="settings", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(asdict(settings), f, indent=1)
            f.flush()
            os.fsync(f.fileno())        # on disk before it replaces the old
        os.replace(temp, folder / "settings.json")
    finally:
        if os.path.exists(temp):
            os.remove(temp)
