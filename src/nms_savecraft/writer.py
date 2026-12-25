"""Writing an edit to a live save, and undoing it, through the core's LiveSession: the core keeps
what the slot held in the vault first, writes, checks the result, and can put it back (DESIGN:
Savecraft never owns a write path). No Tk here.

Before anything is planned, :func:`readiness` says whether the save may be edited at all: a
Steam save (the core writes Steam saves only), the game closed, a game version the core
knows, and the newest game version Savecraft has data for (S10). Then the session must write
the very folder the save was read from (two folders can share a name), and no write that
stopped part-way may be waiting on that folder (:class:`Interrupted`).

Undo is offered only for the newest of Savecraft's changes to a slot that is not undone yet:
putting back an older one would silently drop the newer ones made after it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from nms_save_vault.core import api

from . import __version__, assets, config, copies, gamedata, held, multitools, present, saveindex
from .edits import Edit, EditError
from .edits import psd_path as edits_psd_path
from .saveindex import Place

log = logging.getLogger(__name__)

APP = "nms-savecraft"
CHANGES = "changes.jsonl"               # Savecraft's own list of what it did, in its app folder
_FIELDS = {"op_id": str, "what": str, "folder": str, "platform": str, "slot": int}


class NoVault(Exception):
    """There is no vault yet to write through; :func:`api.create_vault` starts one at
    ``where``."""

    def __init__(self, where: Path) -> None:
        super().__init__(f"There is no vault at {where} yet.")
        self.where = where


class Unreachable(api.StoreUnavailable):
    """The vault NMS Save Vault uses is at ``where``, which cannot be reached now (its drive
    not connected). Savecraft asks: retry once it is connected, or start a new vault in the
    default place."""

    def __init__(self, where: Path) -> None:
        super().__init__("The vault NMS Save Vault uses cannot be reached: connect the drive "
                         "it is on.")
        self.where = where


class Interrupted(Exception):
    """Writes that stopped part-way wait for a choice before anything else is written:
    ``pending`` (``api.Interrupted``), each with its choices and the recommended one."""

    def __init__(self, session: api.LiveSession, pending: list) -> None:
        super().__init__("A change that stopped part-way waits to be finished or put back.")
        self.session = session
        self.pending = pending


@dataclass(frozen=True)
class Prepared:
    session: api.LiveSession
    plan: api.WritePlan
    edit: Edit
    place: Place
    save_name: str
    also: tuple[Place, ...] = ()        # other slots the same write changes (a move)
    vault: Path | None = None           # the vault it goes through, when one was named
    also_names: tuple[str, ...] = ()    # the save names of ``also``, for the list of changes


def _slot_json(place: Place) -> dict:
    return {"folder": str(place.folder), "platform": place.platform, "slot": place.slot}


def identify() -> None:
    """Every vault record names the app that wrote it."""
    api.set_app(APP, __version__)


#: Older save versions changed as a newer one's: they keep its fields. Editing is allowed from
#: 7.00 onward. The game's own format data (12 game builds): all
#: Savecraft writes has the same fields from 7.00 (4222) to 7.14; 4229 was never on Steam and
#: the game treats it as 4228. A save keeps its own version stamp (the game upgrades it on load
#: from that: BannerIcon, settlement debt), so it is written as it was. A save of such a
#: version is changed after a question (S10); any other older save is not. A
#: newer game needs a word or a measurement of its own (``python -m nms_savecraft.formatdiff``).
#: Patch day 2026-11-25 (build 26918301, 4235): 5 fields added, none removed or retyped
#: (from the game data); formatdiff on 3 playthroughs shows only those, which the game
#: fills in on load and Savecraft never writes (GameSeed, season data).
#: A save of a NEWER game version than the newest game data is changed too (within 7.0x to
#: 7.1x there are no restrictions, except where save-file differences are known): the core
#: writes it with its warning (UNTESTED_NEWER, NMS Save Vault 0.6.8) and refuses only a newer
#: meta format.
SAME_FORMAT: dict[int, frozenset[int]] = {
    **{base: frozenset({4234, 4235, 4236}) for base in range(4222, 4234)},     # 7.00 .. 7.13
    4234: frozenset({4235, 4236}),                                      # 7.14 -> 7.15, 7.16
    4235: frozenset({4236}),        # 7.15 -> 7.16 (patch day 2026-12-02)
}
#: The release of each save version Savecraft changes, for a question when the game data has
#: no set of it (the export has none before 7.03 and no 7.12; a kit may carry none of them).
RELEASES = {4222: "7.00", 4223: "7.01", 4224: "7.02", 4225: "7.03", 4226: "7.04",
            4227: "7.05", 4228: "7.06", 4230: "7.10", 4231: "7.11", 4232: "7.12", 4233: "7.13",
            4234: "7.14", 4235: "7.15",       # 7.15: confirmed 2026-11-25
            4236: "7.16"}                     # 7.16: build 27085133, 2026-12-02
#: The oldest game release this code changes saves of (the Saves page says the range).
OLDEST = RELEASES[min(SAME_FORMAT)]
#: The newest game release this code changes saves of: the window's title says it,
#: whatever game data is around. A game update adds its version above, and this follows.
SUPPORTED = RELEASES[max(RELEASES)]


def same_format(base_version: int, newest: gamedata.SetInfo | None) -> bool:
    """Whether a save of ``base_version`` keeps the fields a save of the newest game data's
    version keeps (measured: SAME_FORMAT)."""
    return newest is not None and bool(
        SAME_FORMAT.get(base_version, frozenset()) & set(newest.base_versions))


def _writable(base_version: int, newest: gamedata.SetInfo | None) -> bool:
    return newest is not None and (base_version in newest.base_versions
                                   or same_format(base_version, newest)
                                   or _newer(base_version, newest))


def _newer(base_version: int, newest: gamedata.SetInfo | None) -> bool:
    """Whether ``base_version`` is newer than the newest game data's: changed, the core
    warning first."""
    return newest is not None and bool(newest.base_versions) and \
        base_version > max(newest.base_versions)


def writable_version(base_version: int, newest: gamedata.SetInfo | None) -> bool:
    """Whether Savecraft changes saves of save version ``base_version`` (the newest game
    data's, or an older one that keeps its fields)."""
    return _writable(base_version, newest)


def changed_releases(newest: gamedata.SetInfo | None) -> tuple[str, str]:
    """The oldest and the newest game release whose saves Savecraft changes ("7.10", "7.14"):
    the newest game data's, and every older one that keeps its fields (SAME_FORMAT)."""
    if newest is None:
        return "", ""
    olders = [b for b, to in SAME_FORMAT.items() if to & set(newest.base_versions)]
    top = newest.release or RELEASES.get(max(newest.base_versions, default=0), "")
    if not olders:
        return top, top
    return RELEASES.get(min(olders), f"version {min(olders)}"), top


def _too_old(base: int, newest: gamedata.SetInfo | None, whose: str) -> str:
    """Why ``whose`` save of save version ``base`` is not changed, naming the releases that
    are (the words used to say "only saves of game 7.14" of a save older than 7.10).
    A newer one is changed."""
    oldest, top, span = _span(newest)
    which = f"a game version older than {oldest}" if _older(base, newest) else \
        f"another game version than {span}"
    return (f"{whose} is from {which}. Load it in No Man's Sky and save it there first; "
            f"Savecraft changes saves of game {oldest} and newer.")



def version_words(base: int | None, newest: gamedata.SetInfo | None) -> str:
    """Why a save of save version ``base`` is not changed, in a few words, for a list that
    marks it ("" when it is changed): no game data, unreadable, too new, too old (a save
    unsuitable for its version is clearly marked)."""
    if newest is None or not newest.base_versions:
        return "not changed: Savecraft has no game data"
    if base is None:
        return "not changed: it cannot be read"
    if _writable(base, newest):
        return ""
    oldest, _top = changed_releases(newest)
    # the game that loads and saves it again writes it in its own, newer version
    return f"save-version < {oldest} - upgrade first"


def too_old_to_copy(base: int | None, newest: gamedata.SetInfo | None) -> str:
    """Why nothing of a save of save version ``base`` goes onto the clipboard ("" when it may):
    it is older than every save version Savecraft changes (a save from before 7.00 puts nothing
    on the clipboard). Not known (no version, no game data): it may."""
    if not base or newest is None or not newest.base_versions or not _older(base, newest):
        return ""
    oldest, _top = changed_releases(newest)
    return f"too old to copy: older than {oldest}"


def _span(newest: gamedata.SetInfo | None) -> tuple[str, str, str]:
    """The oldest and newest release Savecraft changes saves of, and the two as words:
    ("7.10", "7.14", "7.10 to 7.14"), or ("7.14", "7.14", "7.14")."""
    oldest, top = changed_releases(newest)
    return oldest, top, (top if oldest == top else f"{oldest} to {top}")


def _older(base: int, newest: gamedata.SetInfo | None) -> bool:
    """Whether ``base`` is older than every save version Savecraft changes."""
    return newest is not None and base < min(
        [b for b, to in SAME_FORMAT.items() if to & set(newest.base_versions)]
        + list(newest.base_versions))


def older_release(member: api.MemberView, data_root: Path | None) -> str:
    """The game release of a save Savecraft changes only after a question: one of an older
    version that keeps the newest one's fields (S10). "" for any other save."""
    if not member.valid or member.info is None:
        return ""
    newest = newest_set(data_root)
    base = member.info.base_version
    if newest is None or base in newest.base_versions or not same_format(base, newest):
        return ""
    try:
        exact = [s for s in gamedata.sets(data_root) if base in s.base_versions]
    except gamedata.GameDataError:
        exact = []
    if exact and exact[-1].release:
        return exact[-1].release
    return RELEASES.get(base, f"version {base}")


def newest_set(data_root: Path | None) -> gamedata.SetInfo | None:
    """The newest game-data set: the game version Savecraft changes saves of (S10)."""
    if data_root is None:
        return None
    try:
        known = gamedata.sets(data_root)
    except gamedata.GameDataError:
        return None
    return known[-1] if known else None


#: Why a save of another platform is not changed.
NOT_CHANGED = "Savecraft doesn't change saves of this platform."
#: Why an Xbox folder of the game's second copy only is not.
XGS_ONLY = ("This Xbox folder holds only the Xbox app's sync copy of a save, with no Game "
            "Pass save beside it, so Savecraft only shows it.")
changed_platform = saveindex.changed_platform
changed_place = saveindex.changed_place


def place_why(place: Place) -> str:
    """Why the save at ``place`` is not changed by where it is ("" when it is)."""
    if not changed_platform(place.platform):
        return NOT_CHANGED
    if saveindex.xgs_only(place):
        return XGS_ONLY
    return ""


def readiness(place: Place, member: api.MemberView, data_root: Path | None) -> str | None:
    """Why the save ``member`` (at ``place``) may not be edited now; None when it may."""
    if place_why(place):
        return place_why(place)
    if api.game_running() is not False:
        return "No Man's Sky is running (or Savecraft cannot tell). Close the game first."
    if not api.known_game_version(member, platform=place.platform):
        if not member.valid or member.info is None:
            return "Savecraft cannot read which game version wrote this save; it is not changed."
        return ("This save is in a newer save format than this Savecraft knows, so it is "
                "only shown. A Savecraft that knows that format can change it.")
    if data_root is None:
        return ("Savecraft edits only saves of the game version it has data for. "
                + config.NO_GAME_DATA)
    newest = newest_set(data_root)
    if newest is None or not newest.base_versions:
        return ("The newest game data does not say which saves it is for, so no save is "
                "changed.")
    if not _writable(member.info.base_version, newest):
        return _too_old(member.info.base_version, newest, "This save")
    return None


def source_readiness(member: api.MemberView, data_root: Path | None) -> str | None:
    """Why an asset may not be copied out of the save ``member`` now; None when it may. The
    source is only read, on any platform, but it must be of the game version the destination
    is, so no older entry lands in a newer save."""
    if not member.valid or member.info is None:
        return "That save cannot be read now."
    if data_root is None:
        return config.NO_GAME_DATA
    platform = "xbox" if getattr(member, "xbox", None) is not None else "steam"
    if api.game_version_status(platform, member.info.meta_format,
                               member.info.base_version) == "unsupported":
        # a newer save format than the core knows: never read into a save
        return ("The save it comes from is from a newer game version than this Savecraft "
                "knows. Update Savecraft to take from it.")
    newest = newest_set(data_root)
    if not _writable(member.info.base_version, newest):
        if newest is None:
            return "The save it comes from is not of a game Savecraft knows."
        return _too_old(member.info.base_version, newest, "The save it comes from")
    return None


def version_readiness(base_version: int, data_root: Path | None, *,
                      what: str = "That version") -> str | None:
    """Why an asset may not be taken out of a vault version (or a file, ``what``) of game
    save version ``base_version``; None when it may (the newest game version only, as for a
    save)."""
    newest = newest_set(data_root)
    if not _writable(base_version, newest):
        if newest is None or not newest.base_versions:
            return f"{what} is not of a game Savecraft knows, so nothing is taken out of it."
        oldest, _top, span = _span(newest)
        # the releases Savecraft takes (it used to say "not of game 7.14" of a 7.09 version,
        # though 7.10 to 7.13 ones are taken)
        which = f"a game version older than {oldest}" if _older(base_version, newest) else \
            f"another game version than {span}"
        return (f"{what} is from {which}, so nothing is taken out of it (an entry of another "
                f"version could differ from what the game expects now; Savecraft takes from "
                f"game {oldest} and newer).")
    return None


def file_readiness(base_version: int, data_root: Path | None) -> tuple[str | None, bool]:
    """Why an asset may not be taken out of a file of game save version ``base_version``
    (None when it may), and whether the file is of an older game version than the newest
    game data (its entry is then fitted to the target save's shape: an older
    one is always read; a newer one too)."""
    if data_root is None:
        return config.NO_GAME_DATA, False
    newest = newest_set(data_root)
    if newest is None or not newest.base_versions:
        return ("The newest game data does not say which saves it is for, so no file is "
                "imported."), False
    return None, base_version not in newest.base_versions


def file_fit(base_version: int, target_base: int | None,
             older: bool) -> tuple[bool, bool | None]:
    """Whether a file of game save version ``base_version`` is fitted to the save it goes
    into, and whether it is the newer of the two: judged against that save's own version
    (a file of the game data's version used to be not fitted to a newer save, and was refused
    as "not the shape"). When the save's version is not known (None, or 0 as an
    unread save holds) it is fitted all the same, so its checks (a value of another kind, an
    item the game does not know) run as for any other version, and which is the newer
    is not known: None (a newer clip used to be called older). ``older``
    (:func:`file_readiness`) no longer decides anything here; its callers still pass it."""
    if not target_base:
        return True, None
    return base_version != target_base, base_version > target_base


def release_words(base: int | None) -> str:
    """The game release of save version ``base``, as a question names it: "game 7.10", "a game
    before 7.00", "a game newer than 7.16" (says what is known)."""
    if not base:
        return "a game version Savecraft cannot tell"
    if base in RELEASES:
        return f"game {RELEASES[base]}"
    if base < min(RELEASES):
        return f"a game before {RELEASES[min(RELEASES)]}"
    if base > max(RELEASES):
        return f"a game newer than {RELEASES[max(RELEASES)]}"
    return f"game save version {base}"


#: How a duplicate's line in the list of changes begins (:func:`prepare_duplicate`).
DUPLICATE_WHAT = "duplicate save '"


def is_duplicate(change: dict) -> bool:
    """Whether ``change`` put a copy of a save into an empty slot (Duplicate as a new
    playthrough): never undone, as Savecraft never empties a slot."""
    return str(change.get("what", "")).startswith(DUPLICATE_WHAT)


def duplicate_undo_words(change: dict) -> str:
    """How to remove a duplicate instead (its Undo used to end in the core's "see the steps
    to do it yourself", with no steps)."""
    name = change.get("save") or "that save"
    # the game shows no slot numbers, and the copy has the original's name
    return (f"Savecraft does not undo a duplicate, as it never empties a slot. To remove the "
            f"copy, delete it in the game's load screen; it looks like '{name}', so first "
            f"tell them apart: Saves page, select the copy, Rename save....")


def undo_readiness(change: dict) -> str | None:
    """Why ``change`` may not be undone now; None when it may (the game closed)."""
    if not changed_platform(change.get("platform")):
        return NOT_CHANGED
    if is_duplicate(change):
        return duplicate_undo_words(change)
    if api.game_running() is not False:
        return "No Man's Sky is running (or Savecraft cannot tell). Close the game first."
    if not change.get("undoable"):
        return ("Only the newest change to a save can be undone, one after the other: undoing "
                "an older one would lose the newer ones.")
    return None


def current_member(place: Place, scans: dict | None = None) -> api.MemberView:
    """The save the slot at ``place`` loads now (the game may have saved since it was read).
    ``scans``: folder -> its scan, kept by a caller that looks up several slots, so each
    folder is scanned once (it reads and decrypts every meta in it)."""
    slot = _scan(place.folder, scans).slots.get(place.slot)
    member = slot.newest if slot is not None else None
    if member is None:
        raise ValueError("That slot holds no save now.")
    return member


def _scan(folder, scans: dict | None):
    if scans is None:
        return api.scan_save_dir(folder)
    key = str(folder)
    if key not in scans:
        scans[key] = api.scan_save_dir(folder)
    return scans[key]


#: What the core settled by itself (a write cut off before it changed anything, ended; one cut
#: off after everything was written, finished), not shown yet (never
#: settled in silence). Filled from any thread; :func:`take_settled` empties it.
_SETTLED: list[str] = []
_settled_lock = threading.Lock()


def _keep_settled(session) -> None:
    """Keep what ``session``'s core settled by itself (a core without the call: nothing)."""
    said = getattr(session, "settled", None)
    if said is None:
        return
    try:
        texts = [t for t in said() if isinstance(t, str) and t]
    except Exception:  # noqa: BLE001 - only a note: never stops the write it came with
        log.warning("what the vault settled by itself could not be read", exc_info=True)
        return
    with _settled_lock:
        _SETTLED.extend(t for t in texts if t not in _SETTLED)


def take_settled() -> list[str]:
    """What the core settled by itself since the last call, each once."""
    with _settled_lock:
        out, _SETTLED[:] = list(_SETTLED), []
    return out


#: The open writes each session listed when it was opened (id -> list): the start's note on
#: those settled only elsewhere reads them from here, not the vault again.
_found_at_open: dict[int, list] = {}


def found_open(session) -> list | None:
    """What :func:`open_session` listed as open for ``session`` (once; None when not known)."""
    return _found_at_open.pop(id(session), None)


def look_needed(vault_root: Path | None = None) -> bool:
    """Whether the start must look for a write that stopped part-way: the vault's journal says
    one is open (NMS Save Vault core api.writes_open: only the journal read, in a moment, to
    find out quickly whether something was in the middle).
    True when the core cannot tell (an older core, a journal that cannot be read)."""
    quick = getattr(api, "writes_open", None)
    if quick is None:
        return True
    try:
        return bool(quick(vault_root))
    except Exception:  # noqa: BLE001 - when in doubt, the full look
        log.info("the vault's journal could not be looked at", exc_info=True)
        return True


def open_session(vault_root: Path | None = None,
                 live_dirs: Sequence[Path] | None = None) -> api.LiveSession:
    """A write session; raises :class:`Interrupted` when a write that stopped part-way waits
    for a choice (one the core can settle alone is settled here)."""
    identify()
    try:
        session = api.open_live(vault_root, live_dirs=live_dirs)
    except api.StoreUnavailable as exc:
        root = Path(vault_root) if vault_root is not None else api.vault_dir()
        if not assets.no_vault_yet(vault_root):
            # a vault there that cannot be reached, or the one NMS Save Vault chose on a drive
            # that is not connected: never another in its place unless the user says so
            raise Unreachable(root) from exc
        raise NoVault(root) from exc
    # writes waiting for a choice are offered; one with nothing to choose here (another
    # machine's, a folder switched off) is the core's to refuse for its own folder only
    found = list(session.interrupted())
    _found_at_open[id(session)] = found
    pending = [i for i in found if i.choices and i.recommended != "none"]
    _keep_settled(session)
    if pending:
        raise Interrupted(session, pending)
    return session


#: The game's save slots on PC (Steam): 15, each an auto and a manual save.
GAME_SLOTS = 15


def empty_slots(folder: Path) -> list[int]:
    """The slots of the save folder ``folder`` that hold no file of a save at all (one with
    part of a save, a data file without its meta, is not empty)."""
    view = api.scan_save_dir(folder)

    def empty(n: int) -> bool:
        slot = view.slots.get(n)
        if slot is None:
            return True
        return slot.newest is None and not any(
            Path(p).exists() for m in (slot.a, slot.b) if m is not None
            for p in (m.data_path, m.meta_path))
    return [n for n in range(1, GAME_SLOTS + 1) if empty(n)]


def prepare_duplicate(source: Place, slot: int, *, vault_root: Path | None = None,
                      live_dirs: Sequence[Path] | None = None) -> Prepared:
    """The plan to put a copy of the save at ``source`` into the empty slot ``slot`` of its
    folder as a new playthrough (as the game does; the core gives it a new playthrough id,
    in the save and both metas, and clears its multiplayer lobby). Tied to the version read:
    refused when the game saved in between. Raises as :func:`prepare` does."""
    if slot == source.slot:
        raise EditError("Choose another slot, an empty one.")
    member = current_member(source)
    data = Path(member.data_path).read_bytes()
    session = open_session(vault_root, live_dirs)
    from_ = _check_folder(session, source)
    to = session.slot_at(source.folder, slot)
    if to is None:
        raise EditError("Savecraft cannot write to that slot.")
    name = member.save_name or "unnamed save"
    what = f"{DUPLICATE_WHAT}{name}' into slot {slot} as a new playthrough"
    plan = session.plan_duplicate(from_, to, what=what, expected=hashlib.sha256(data).hexdigest())
    return Prepared(session, plan, Edit(what, ()), Place(source.folder, source.platform, slot,
                                                         source.member), name, vault=vault_root)


@dataclass
class PreparedUnlock:
    """A session and its plan to unlock rewards for an account."""
    session: api.LiveSession
    plan: api.UnlockPlan


def prepare_unlock(folder: Path, unlocks: dict[str, list[str]], what: str, *,
                   vault_root: Path | None = None,
                   live_dirs: Sequence[Path] | None = None) -> PreparedUnlock:
    """The plan to add ``unlocks`` (an account list -> ids) to the account data of the save
    folder ``folder``. Raises as :func:`open_session` does."""
    session = open_session(vault_root, live_dirs)
    return PreparedUnlock(session, session.plan_unlock(folder, unlocks, what=what))


def write_unlock(prepared: PreparedUnlock) -> api.WriteResult:
    """Write the account data as planned (the core keeps it in the vault first)."""
    return prepared.session.write_account(prepared.plan, prepared.plan.confirmations)


#: An account's place in Savecraft's list of changes: its save folder, slot 0 (no save's).
ACCOUNT_SLOT = 0


def write_held_unlock(prepared: PreparedUnlock, folder: Path, what: str,
                      names: Sequence[str], vault: Path | None = None) -> api.WriteResult:
    """Write a held unlock as planned and list it with the changes, so it is undone from
    there; listed before it is written, as every change is (:func:`write`)."""
    token = uuid.uuid4().hex
    through = _through(vault)
    # its platform's (core 0.6.5.4: an Xbox account too), so it is undone as one
    base = {"what": what, "folder": str(folder), "platform": api.platform_of(folder),
            "slot": ACCOUNT_SLOT,
            "save": "", "unlock": [list(a) for a in prepared.plan.adds], "names": list(names),
            **({"vault": str(through)} if through is not None else {})}
    _append({"pending": token, "at": int(time.time()), **base})
    try:
        result = write_unlock(prepared)
    except Exception:
        _append({"dropped": token})
        raise
    if result.status == "done":
        _append({"op_id": result.op_id, "at": int(time.time()), "undoes": "", "token": token,
                 "also": [], "also_saves": [], **base})
    elif result.status != "failed":
        _append({"dropped": token})
    return result


def prepare_unlock_undo(change: dict, *, vault_root: Path | None = None,
                        live_dirs: Sequence[Path] | None = None) -> tuple[api.LiveSession, api.UnlockPlan]:
    """The plan that undoes the unlock ``change`` (one of :func:`changes`): the core takes
    out the ids it added that the account still holds. EditError when it may not be undone."""
    reason = undo_readiness({**change, "undoable": True})
    if reason:
        raise EditError(reason)
    vault_root = Path(change["vault"]) if isinstance(change.get("vault"), str) and \
        change["vault"] else None
    if vault_root is not None and not vault_root.is_dir():
        raise Unreachable(vault_root)
    session = open_session(vault_root, live_dirs)
    # as the Changes page tells it (prepare_undo): a newer change put back elsewhere no longer
    # stands in the way
    listed = changes(vault_root)
    now = next((c for c in marked(listed, read_states(listed, vault_root))
                if c["op_id"] == change["op_id"]), None)
    reason = undo_readiness(now if now is not None else {**change, "undoable": False})
    if reason:
        raise EditError(reason)
    return session, session.plan_unlock_undo(change["op_id"])


def undo_unlock(session: api.LiveSession, plan: api.UnlockPlan, change: dict) -> api.WriteResult:
    """Make the planned undo of an unlock; listed before it is written (:func:`write`)."""
    what = f"undo: {change['what']}"
    token = uuid.uuid4().hex
    through = _through(Path(change["vault"]) if isinstance(change.get("vault"), str)
                       and change["vault"] else None)
    base = {"what": what, "folder": change["folder"], "platform": change["platform"],
            "slot": ACCOUNT_SLOT, "save": "", "undoes": change["op_id"],
            "unlock": [list(r) for r in plan.removes], "names": list(change.get("names", [])),
            **({"vault": str(through)} if through is not None else {})}
    _append({"pending": token, "at": int(time.time()), **base})
    try:
        result = session.write_account(plan, plan.confirmations)
    except Exception:
        _append({"dropped": token})
        raise
    if result.status == "done":
        _append({"op_id": result.op_id, "at": int(time.time()), "token": token, "also": [],
                 "also_saves": [], **base})
    elif result.status != "failed":
        _append({"dropped": token})
    return result


def resolve(session: api.LiveSession, op_id: str, choice: str,
            confirmed: Iterable[str] = ()) -> api.WriteResult:
    """Finish, put back or leave a write that stopped part-way, as the user chose."""
    return session.resolve(op_id, choice, confirmed)


def _check_folder(session: api.LiveSession, place: Place) -> api.LiveTarget:
    """The slot to write for the save at ``place``: the core names it by its folder's path,
    so a change lands in the folder its save was read from."""
    slot = session.slot_at(place.folder, place.slot)
    if slot is None:
        raise EditError("Savecraft cannot change this save: NMS Save Vault's settings do not "
                        "let a change be written to its folder.")
    return slot


def prepare(place: Place, build: Callable[[dict], Edit], *, vault_root: Path | None = None,
            live_dirs: Sequence[Path] | None = None) -> Prepared:
    """Read the save at ``place`` as it is now, build the edit from it (``build(root)``,
    raising ``edits.EditError`` when it cannot be made) and plan the write. Raises
    :class:`NoVault` when there is no vault to write through yet and :class:`Interrupted`
    when a write that stopped part-way waits."""
    member = current_member(place)
    data = Path(member.data_path).read_bytes()
    hint = member.info.size_decompressed if member.info is not None else None
    with copies.target_platform(present.platform_key(place)):
        edit = build(api.decode_save(data, bare_size_hint=hint or None).root)
    session = open_session(vault_root, live_dirs)
    slot = _check_folder(session, place)
    # tied to the version the edit was made from: refused when the game saved in between
    plan = session.plan_edit(slot, list(edit.changes), what=edit.what,
                             expected=hashlib.sha256(data).hexdigest())
    return Prepared(session, plan, edit, place, member.save_name, vault=vault_root)


def prepare_move(source: Place, target: Place,
                 build: Callable[[dict, dict], tuple[Edit, Edit]], *,
                 vault_root: Path | None = None,
                 live_dirs: Sequence[Path] | None = None) -> Prepared:
    """Read both saves as they are now, build the source's and the target's edits from them
    (``build(source_root, target_root)``) and plan both as one write (in the core): either both
    saves change or neither, and one undo puts both back. The target is written first: a
    write that dies between the two leaves the asset in both saves, never in neither."""
    if (source.folder, source.slot) == (target.folder, target.slot):
        raise EditError("Choose another save to move it into.")
    read = []
    for place in (source, target):
        member = current_member(place)
        data = Path(member.data_path).read_bytes()
        hint = member.info.size_decompressed if member.info is not None else None
        read.append((member, data, api.decode_save(data, bare_size_hint=hint or None).root))
    with copies.target_platform(present.platform_key(target)):
        leave, arrive = build(read[0][2], read[1][2])
    session = open_session(vault_root, live_dirs)
    slots = [_check_folder(session, place) for place in (source, target)]
    plan = session.plan_edits(
        [(slots[1], list(arrive.changes), hashlib.sha256(read[1][1]).hexdigest()),
         (slots[0], list(leave.changes), hashlib.sha256(read[0][1]).hexdigest())],
        what=arrive.what, slot_whats=[arrive.what, leave.what])
    return Prepared(session, plan, arrive, target, read[1][0].save_name, also=(source,),
                    vault=vault_root, also_names=(read[0][0].save_name,))


class HeldChanged(Exception):
    """Saves with changes held were saved since (by the game, or another app): their changes
    can no longer be applied (``places``)."""

    def __init__(self, places: list[Place]) -> None:
        super().__init__("A save with changes held was saved since.")
        self.places = places


def held_root(store: held.Held, place: Place) -> tuple[dict, dict[Place, held.Base]]:
    """The save a change to ``place`` is made from: its held state, else the save as it is on
    disk now (returned as the fresh base the change starts from)."""
    root = store.shared_root(place)     # read only: a build changes nothing in it
    if root is not None:
        return root, {}
    base = held.read_base(current_member(place))
    return api.parse_text(base.text()), {place: base}


def root_now(store: held.Held, place: Place) -> dict:
    """The save at ``place`` as the user sees it: with its held changes, else as on disk."""
    root = store.root(place)
    return root if root is not None else api.read_member(current_member(place)).root


def keep_written_facts(store: held.Held, places, cache_dir: Path | None) -> None:
    """What each save at ``places`` holds, just written from its held changes (still held),
    kept under the written file's version, so the read after the write does not decode it
    (for responsiveness). Off the window's thread; never raises."""
    scans: dict = {}                    # each folder scanned once, not once per slot
    for place in places:
        facts = store.facts(place) if store.holds(place) else None
        if facts is None:
            continue
        try:
            data = Path(current_member(place, scans).data_path).read_bytes()
        except (OSError, ValueError):
            continue
        saveindex.keep_written(cache_dir, data, facts)


def root_seen(store: held.Held, place: Place) -> dict:
    """:func:`root_now` for a reader that changes nothing in it: a held save is the one
    parse kept (Held.shared_root), not parsed again (responsiveness, 2026-11-23)."""
    root = store.shared_root(place)
    return root if root is not None else api.read_member(current_member(place)).root


def make_held(store: held.Held, place: Place, build: Callable[[dict], Edit], *,
              marks: Iterable[tuple] = (), reads: Iterable[Place] = ()) -> tuple[Edit, held.Made]:
    """Build the edit from the save as held (``build(root)``) and make it in memory; nothing
    is held or written yet (:meth:`held.Held.hold`). ``reads``: other saves ``build`` reads
    as held (a copy's source): their changes taken back take this one back too. Raises
    ``EditError``."""
    root, fresh = held_root(store, place)
    # what a copy is made the player's by
    with copies.target_platform(present.platform_key(place)):
        edit = build(root)              # it reads the save; it changes nothing in it

    def make(parts):
        return store.make(edit.what, parts, fresh=fresh,
                          marks=[(place, tuple(m)) for m in marks], roots={place: root},
                          reads=reads, stores=edit.stores)
    parts = [(place, tuple(edit.changes))]
    made = make(parts)
    kept, drops, moves = _tools_kept(parts, made)
    if kept is None:
        return _told(edit, edit.changes, drops, moves), made
    return _told(edit, kept[0][1], drops, moves), make(kept)


def make_held_move(store: held.Held, source: Place, target: Place,
                   build: Callable[[dict, dict], tuple[Edit, Edit]], *,
                   marks: Iterable[tuple] = (), carries: api.Asset | None = None,
                   identity: Callable[[dict], tuple] | None = None
                   ) -> tuple[Edit, held.Made]:
    """A change of two saves as one (a move): ``build(source_root, target_root)`` gives the
    source's and the target's edits; the target is written first when it is applied. What
    it moves is told by ``carries`` (an asset) or ``identity(source_root)`` (a stack), so one
    moved out and back binds no write order."""
    if (source.folder, source.slot) == (target.folder, target.slot):
        raise EditError("Choose another save to move it into.")
    source_root, fresh = held_root(store, source)
    target_root, more = held_root(store, target)
    with copies.target_platform(present.platform_key(target)):
        leave, arrive = build(source_root, target_root)
    moved = copies.identity(source_root, carries) if carries is not None else (
        identity(source_root) if identity is not None else None)

    def make(parts):
        return store.make(arrive.what, parts, fresh={**fresh, **more},
                          marks=[(source, tuple(m)) for m in marks],
                          roots={source: source_root, target: target_root}, carries=moved)
    parts = [(target, tuple(arrive.changes)), (source, tuple(leave.changes))]
    made = make(parts)
    kept, drops, moves = _tools_kept(parts, made)
    if kept is None:
        return _told(arrive, arrive.changes, drops, moves), made
    return _told(arrive, kept[0][1], drops, moves), make(kept)


def make_held_many(store: held.Held, places: Sequence[Place],
                   build: Callable[[dict], list[tuple[Place, Edit]]]) -> tuple[Edit, held.Made]:
    """A change of several saves as one (Collect all Quicksilver): ``build(roots)`` gives each
    save's edit from the saves as held (``roots`` by place), the first one's words and question
    the change's; applied to all or none, and taken back from all at once."""
    roots, fresh = {}, {}
    for place in places:
        root, more = held_root(store, place)
        roots[place] = root
        fresh.update(more)
    made_edits = build(roots)
    parts = [(place, tuple(edit.changes)) for place, edit in made_edits if edit.changes]
    if not parts:
        raise EditError("Nothing to change.")
    first = made_edits[0][1]
    made = store.make(first.what, parts, fresh=fresh,
                      roots={place: roots[place] for place, _edit in parts})
    return first, made


def _told(edit: Edit, changes: tuple, drops: tuple, moves: tuple) -> Edit:
    """``edit`` with ``changes``, and what it does to the multi-tools (multitools.py)."""
    if not drops and not moves and tuple(changes) == tuple(edit.changes):
        return edit
    return Edit(edit.what, tuple(changes), edit.ask, drops=drops, moved=moves,
                stores=edit.stores)


def _tools_kept(parts: list, made: held.Made) -> tuple[list | None, tuple, tuple]:
    """Each save's multi-tools as the game reads them after the change (multitools.py: the
    others shift to fill the gap): the parts again with the lists
    put in order where they need it (None when none does); the multi-tools the change leaves
    for the game to drop, (place, asset, names) each, for the window to name and ask about
    first; and the moves, (place, context, from, to) each, for a page showing one to follow.
    Raises EditError for a change that would leave the tool in use empty. Only a change that
    reaches the multi-tools is looked at; the saves made are read as parsed already."""
    if not any(multitools.touches(changes) for _place, changes in parts):
        return None, (), ()
    out, drops, moves, moved = [], [], [], False
    for place, changes in parts:
        if not multitools.touches(changes):
            out.append((place, changes))
            continue
        after = made.roots.get(place)
        if after is None:
            after = api.parse_text(made.texts[place])
        before = made.befores.get(place)
        _save, contexts = api.contexts_of(after)
        for context in contexts:
            path = edits_psd_path(after, context)
            kept = multitools.keep_together(api.get(after, *path),
                                            api.get(before, *path) if before is not None else None)
            if kept is None:
                continue
            if kept.dropped_at:
                tools = [a for a in api.assets_of(after)
                         if a.kind == "multitool" and a.context == context]
                names = saveindex.name_inputs(after, tools)
                drops += [(place, a, names) for i in kept.dropped_at
                          for a in tools if a.index == i]
            if not kept.moved:
                continue
            listed, active = path + (multitools.LIST,), path + (multitools.ACTIVE,)
            if any(tuple(c.where) == listed[:len(c.where)] and len(c.where) < len(listed)
                   for c in changes if isinstance(c, api.Replace)):
                continue                # the whole player state replaced: as it was made
            changes = tuple(c for c in changes
                            if tuple(c.where)[:len(listed)] != listed
                            and not (kept.active is not None and tuple(c.where) == active)) + (
                api.Replace(listed, api.dumps(kept.tools)),) + (
                (api.Replace(active, api.dumps(kept.active)),) if kept.active is not None else ())
            moves += [(place, context, was, to) for was, to in kept.moves.items()]
            moved = True
        out.append((place, changes))
    return (out if moved else None), tuple(drops), tuple(moves)


def summary(whats: Sequence[str]) -> str:
    """What several changes do, in one line for the list of changes and the vault's label."""
    if len(whats) == 1:
        return whats[0]
    text = f"{len(whats)} changes: " + "; ".join(whats)
    return text if len(text) <= 200 else text[:197] + "..."


def prepare_apply(store: held.Held, *, vault_root: Path | None = None,
                  live_dirs: Sequence[Path] | None = None) -> Prepared:
    """Plan every held change as one write: each save gets its changes in the order they
    were made, tied to the version they were made from. Raises :class:`HeldChanged` when a
    save was saved since, ``EditError`` when nothing is held, and as :func:`prepare` does."""
    if not store:
        raise EditError("No changes are waiting to be applied.")
    changed = store.changed_on_disk()
    if changed:
        raise HeldChanged(changed)
    places = store.write_order()        # the saves that change, the ones that give last
    if not places:
        raise EditError("The changes waiting cancel each other out: no save changes.")
    session = open_session(vault_root, live_dirs)
    slots = [_check_folder(session, place) for place in places]
    whats = [summary([c.what for c in store.changes if place in c.places]) for place in places]
    what = summary([c.what for c in store.changes if c.unlock is None])    # the saves' only
    plan = session.plan_edits(
        [(slot, store.batches(place), store.base(place).sha) for slot, place in zip(slots, places)],
        what=what, slot_whats=whats)
    first = places[0]

    def named(place: Place) -> str:
        return store.save_name(place) or store.base(place).member.save_name
    return Prepared(session, plan, Edit(what, ()), first, named(first), also=tuple(places[1:]),
                    vault=vault_root, also_names=tuple(named(p) for p in places[1:]))


def _through(vault: Path | None) -> Path | None:
    """The vault a write goes through: the one named, else the one NMS Save Vault chose now
    (written in the change's lines, so a later switch of the chosen vault cannot mislead
    their settling or their undo); None when that cannot be told."""
    if vault is not None:
        return vault
    try:
        return api.vault_dir()
    except (api.StoreError, OSError, ValueError):
        return None


def write(prepared: Prepared, confirmed: Iterable[str] = ()) -> api.WriteResult:
    """Make the planned write. It goes in Savecraft's list of changes before it is made (a
    write that stops part-way and is finished later is still listed), then is marked done or
    dropped."""
    token = uuid.uuid4().hex
    through = _through(prepared.vault)
    # what it writes names it: a version made by this edit, found again in the vault's record
    _append({"pending": token, "at": int(time.time()), "what": prepared.edit.what,
             "folder": str(prepared.place.folder), "platform": prepared.place.platform,
             "slot": prepared.place.slot, "save": prepared.save_name,
             "made": list(prepared.plan.made),
             "also": [_slot_json(p) for p in prepared.also],
             "also_saves": list(prepared.also_names),
             **({"vault": str(through)} if through is not None else {})})
    try:
        result = prepared.session.write(prepared.plan, confirmed)    # a crash leaves it pending
    except Exception:
        _append({"dropped": token})     # refused before anything was written
        raise
    if result.status == "done":
        remember(result.op_id, prepared.edit.what, prepared.place, prepared.save_name, token=token,
                 also=prepared.also, vault=through, also_names=prepared.also_names)
    elif result.status != "failed":
        _append({"dropped": token})     # nothing was written
    return result


def prepare_undo(change: dict, *, vault_root: Path | None = None,
                 live_dirs: Sequence[Path] | None = None) -> tuple[api.LiveSession, api.WritePlan]:
    """The plan that undoes ``change`` (one of :func:`changes`); EditError when it may not be
    undone now."""
    reason = undo_readiness({**change, "undoable": True})      # the game closed, a Steam save
    if reason:
        raise EditError(reason)
    # the vault it went through: the one it names, else the one NMS Save Vault chose,
    # whatever vault this window uses
    vault_root = Path(change["vault"]) if isinstance(change.get("vault"), str) and \
        change["vault"] else None
    if vault_root is not None and not vault_root.is_dir():
        # the vault it went through was there then: its drive is not connected now, never
        # "no vault yet"
        raise Unreachable(vault_root)
    # a write that stopped part-way is finished (or offered) first: what it wrote may be newer
    # than ``change`` on one of its saves, and the list is read again after it
    session = open_session(vault_root, live_dirs)
    # as the Changes page tells it: a newer change put back elsewhere (NMS Save Vault) no
    # longer stands in the way; read here, off the window's thread
    listed = changes(vault_root)
    now = next((c for c in marked(listed, read_states(listed, vault_root))
                if c["op_id"] == change["op_id"]), None)
    reason = undo_readiness(now if now is not None else {**change, "undoable": False})
    if reason:
        raise EditError(reason)
    for place in _places(change):
        _check_folder(session, place)
    return session, session.plan_undo(change["op_id"])


def _places(change: dict) -> list[Place]:
    """Every slot a change wrote: its own, and the others of a move."""
    return [Place(Path(s["folder"]), s["platform"], s["slot"], "")
            for s in [change, *change.get("also", [])]]


def undo(session: api.LiveSession, plan: api.WritePlan, change: dict,
         confirmed: Iterable[str] = ()) -> api.WriteResult:
    """Make the planned undo; listed before it is written, as every change is (:func:`write`)."""
    place = Place(Path(change["folder"]), change["platform"], change["slot"], "")
    what = f"undo: {change['what']}"
    token = uuid.uuid4().hex
    through = _through(Path(change["vault"]) if isinstance(change.get("vault"), str)
                       and change["vault"] else None)
    _append({"pending": token, "at": int(time.time()), "what": what, "folder": str(place.folder),
             "platform": place.platform, "slot": place.slot, "save": change.get("save", ""),
             "undoes": change["op_id"], "also": list(change.get("also", [])),
             "also_saves": list(change.get("also_saves", [])),
             **({"vault": str(through)} if through is not None else {})})
    try:
        result = session.write(plan, confirmed)
    except Exception:
        _append({"dropped": token})
        raise
    if result.status == "done":
        remember(result.op_id, what, place, change.get("save", ""), undoes=change["op_id"],
                 token=token, also=tuple(_places({"folder": "", "platform": "", "slot": 0,
                                                  "also": change.get("also", [])})[1:]),
                 vault=through, also_names=tuple(change.get("also_saves", [])))
    elif result.status != "failed":
        _append({"dropped": token})
    return result


def remember(op_id: str, what: str, place: Place, save_name: str, undoes: str = "",
             token: str = "", also: tuple[Place, ...] = (), vault: Path | None = None,
             also_names: tuple[str, ...] = ()) -> None:
    """Add one change to Savecraft's list, with the vault it went through when one was named
    (a new vault: its undo is planned there), and the names of the other
    saves it wrote (a move). A list that cannot be written only loses its wording: the vault
    records the operation either way."""
    _append({"op_id": op_id, "at": int(time.time()), "what": what, "folder": str(place.folder),
             "platform": place.platform, "slot": place.slot, "save": save_name,
             "undoes": undoes, "token": token, "also": [_slot_json(p) for p in also],
             "also_saves": list(also_names),
             **({"vault": str(vault)} if vault is not None else {})})


def _append(entry: dict) -> None:
    path = config.app_dir() / CHANGES
    try:
        config.private_app_dir()
        with open(path, "a+b") as f:
            f.seek(0, os.SEEK_END)
            if f.tell():                # a line a crash cut short must not swallow this one
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    f.write(b"\n")
            f.write((json.dumps(entry, ensure_ascii=True) + "\n").encode("ascii"))
            f.flush()
            os.fsync(f.fileno())
    except OSError as exc:
        log.warning("the list of changes could not be written: %s", type(exc).__name__)


def changes(vault_root: Path | None = None) -> list[dict]:
    """Savecraft's changes, newest first. Each is marked ``undone`` when a later one undid it,
    and ``undoable`` when it is the newest change to its slot not undone yet (an undo itself is
    not undone from here). A change that stopped part-way is listed once the vault at
    ``vault_root`` records it as finished; while that cannot be told, nothing older on its
    slot can be undone."""
    out: list[dict] = []
    open_: dict[str, dict] = {}
    closed: set[str] = set()
    cleared = -1                        # the line of the last Clear the list
    try:
        lines = (config.app_dir() / CHANGES).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        log.warning("the list of changes cannot be read: %s", type(exc).__name__)
        return []
    for n, line in enumerate(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue                    # a line cut short by a crash
        if not isinstance(entry, dict):
            continue
        if set(entry) == {"cleared"}:
            cleared = n
            continue
        entry["_line"] = n
        if not _sound(entry):
            continue                    # a damaged or hand-made line
        if isinstance(entry.get("pending"), str):
            if all(isinstance(entry.get(k), t) and not isinstance(entry.get(k), bool)
                   for k, t in _FIELDS.items() if k != "op_id"):
                open_[entry["pending"]] = entry
            continue
        if isinstance(entry.get("dropped"), str):
            closed.add(entry["dropped"])
            continue
        if all(isinstance(entry.get(k), t) and not isinstance(entry.get(k), bool)
               for k, t in _FIELDS.items()):
            out.append(entry)
            if entry.get("token"):
                closed.add(entry["token"])
    unknown = _settle_pending([e for t, e in open_.items() if t not in closed],
                              {e["op_id"] for e in out}, vault_root, out)
    out.sort(key=lambda e: e.get("at", 0))
    undone = {e.get("undoes") for e in out if e.get("undoes")}
    blocked = {k for e in unknown for k in _slot_keys(e)}
    seen_slots: set = set()
    for e in reversed(out):             # newest first
        e["undone"] = e["op_id"] in undone
        keys = _slot_keys(e)
        e["undoable"] = False
        e["blocked"] = bool(keys & blocked)
        if e.get("undoes") or e["undone"]:
            continue
        if not (keys & seen_slots) and not e["blocked"]:
            e["undoable"] = True        # the newest change on every slot it wrote
        seen_slots |= keys
    # what was listed before the last Clear the list is not listed again
    return [e for e in out[::-1] if e.get("_line", 0) > cleared]


def clear_changes() -> None:
    """Clear the list of past changes: they are not listed again (the vault keeps every
    version they wrote and replaced; NMS Save Vault's history still names them)."""
    _append({"cleared": int(time.time())})


#: What a past change is to its save now (:func:`read_states`), as the Changes page says it.
STATE_TEXT = {"same": "in your save", "played": "played since", "emptied": "slot emptied since",
              "put_back": "put back already", "replaced": "replaced since"}
#: The states of a change no longer in its save: nothing to undo.
GONE = frozenset({"put_back", "replaced"})
#: How kept a change is, least first: a change over several slots (a move) is as kept as its
#: least kept slot.
_KEPT = ("unknown", "replaced", "put_back", "emptied", "played", "same")


class States(dict):
    """:func:`read_states`' answer: each change's state by op id (a move: its least kept
    slot's) and ``per_slot``, each slot's own (op id -> slot key, as :func:`_slot_keys`), so a
    move still in one of its saves is told from one gone from both."""

    def __init__(self, states=(), *, per_slot: dict | None = None) -> None:
        super().__init__(states)
        self.per_slot: dict[str, dict] = dict(per_slot or {})


def read_states(listed: list[dict], vault_root: Path | None = None,
                live_dirs: Sequence[Path] | None = None) -> dict[str, str]:
    """What each change of ``listed`` (:func:`changes`) is to its save now, by its op id:
    ``same`` (the slot holds what it wrote), ``played`` (the game saved on from it),
    ``put_back`` (the slot holds what it replaced again, whoever put it back: Savecraft, NMS
    Save Vault, a restore by hand), ``replaced`` (something else), ``emptied``, ``unknown``.
    As the core's undo tells them, from the vault's journal (what each wrote and replaced,
    per slot) and the slots' save files as they are. Reads only: no session is opened, no
    lock taken (it runs on every read of the window). A change the vault does not record is
    left out. ``live_dirs`` is unused: each change names its folders."""
    by_vault: dict[str, list[dict]] = {}
    for e in listed:                    # an undo too: it is in its saves, or played over, ...
        if not e.get("undone"):
            by_vault.setdefault(e.get("vault") or "", []).append(e)
    found: dict[str, list[str]] = {}
    per_slot: dict[str, dict] = {}
    slots: dict = {}                    # (folder, slot) -> (its pair now, its newest member)
    for where, entries in by_vault.items():
        wanted = {e["op_id"] for e in entries}
        try:
            root = Path(where) if where else (vault_root or api.vault_dir())
            done = [c for c in api.open_history(root).changes_by(APP) if c.op_id in wanted]
        except (api.StoreError, OSError, ValueError) as exc:
            log.info("the past changes' states cannot be read: %s", type(exc).__name__)
            continue
        folders = {(s["platform"], Path(s["folder"]).name, s["slot"]): Path(s["folder"])
                   for e in entries for s in [e, *e.get("also", [])]}
        keys = {(s["platform"], Path(s["folder"]).name, s["slot"]):
                (os.path.normcase(s["folder"]), s["platform"], s["slot"])
                for e in entries for s in [e, *e.get("also", [])]}
        facts: dict | None = None
        for c in done:
            folder = folders.get((c.target.platform, c.target.account_key, c.target.slot))
            now = _slot_now(folder, c.target.slot, slots) if folder is not None else None
            if now is None:
                state = "unknown"
            else:
                pair, head = now
                placed, evicted = tuple(c.placed), tuple(c.evicted or (None, None))
                if pair == (None, None):
                    state = "emptied"
                elif pair == evicted and pair != placed:
                    state = "put_back"
                elif pair == placed:
                    state = "same"
                else:
                    if facts is None:
                        facts = _version_facts(root)
                    state = "played" if _played_from(head, placed, facts) else "replaced"
            found.setdefault(c.op_id, []).append(state)
            key = keys.get((c.target.platform, c.target.account_key, c.target.slot))
            if key is not None:
                per_slot.setdefault(c.op_id, {})[key] = state
    return States({op: min(states, key=_KEPT.index) for op, states in found.items()},
                  per_slot=per_slot)


def _slot_now(folder: Path, slot: int, seen: dict) -> tuple | None:
    """The slot's pair now (each member's data SHA-256, None for one not there) and its
    newest member; None when the folder cannot be read. ``seen`` keeps what one read of the
    past changes found: each slot, and each folder scanned once (it used to
    be scanned once a slot)."""
    key = (os.path.normcase(str(folder)), slot)
    if key not in seen and not Path(folder).is_dir():
        seen[key] = None                # not there (a drive unplugged): not emptied
    if key not in seen:
        try:
            where = ("folder", key[0])
            if where not in seen:
                seen[where] = api.scan_save_dir(folder)
            view = seen[where].slots.get(slot)
            members = (view.a, view.b) if view is not None else (None, None)
            pair = tuple(_digest(Path(m.data_path)) if m is not None and m.exists else None
                         for m in members)
            seen[key] = (pair, view.newest if view is not None else None)
        except (OSError, ValueError) as exc:
            log.info("a slot cannot be read for the past changes: %s", type(exc).__name__)
            seen[key] = None
    return seen[key]


#: A save file's data SHA-256 by what tells a rewrite: its path, size, time and file id. The
#: game and the core write a save anew (a new file id), so one unchanged is not read again.
_DIGESTS: dict[tuple, str] = {}


def _digest(path: Path) -> str:
    """``path``'s SHA-256, read only when the file changed since it was last read."""
    st = path.stat()
    key = (os.path.normcase(str(path)), st.st_size, st.st_mtime_ns, st.st_ino)
    known = _DIGESTS.get(key)
    if known is None:
        known = _read_digest(path)
        if len(_DIGESTS) > 4096:        # never grows without end over a long session
            _DIGESTS.clear()
        _DIGESTS[key] = known
    return known


def _read_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _version_facts(root: Path) -> dict:
    """Each version the vault holds -> (its playthrough, its play time)."""
    try:
        return {m.vid: (m.pid, int(m.play_time or 0))
                for entry in api.open_vault(root).entries() for m in entry.members if m.vid}
    except (api.StoreError, OSError, ValueError):
        return {}


def _played_from(head, placed: tuple, facts: dict) -> bool:
    """Whether the slot's newest save is the game's, saved on from what a change wrote: the
    same playthrough, no less play time (as the core's undo tells "played since")."""
    if head is None or not head.valid or head.info is None:
        return False
    pid = api.playthrough_of(head)
    played = int(head.info.total_play_time or 0)
    return any(v in facts and pid and facts[v][0] == pid and played >= facts[v][1]
               for v in placed if v)


def marked(listed: list[dict], states: dict[str, str]) -> list[dict]:
    """``listed`` (:func:`changes`, newest first) with each change's ``state``
    (:func:`read_states`; ``unknown`` when not told) and ``undoable`` again: a change no
    longer in its save (:data:`GONE`) is ``gone`` and is not, and the newest change still in
    a save is, whatever was put back above it. For an unknown state the list's own order
    stands (a change made after the states were read: the next read tells it)."""
    out = [dict(e) for e in listed]
    covered: set = set()                # slots with a newer change still in them
    per_slot = getattr(states, "per_slot", {})

    def still_in(e: dict, keys: set, state: str) -> set:
        """The slots that still hold ``e`` though its state (its least kept slot's) is
        gone: a move replaced in one of its saves only."""
        mine = per_slot.get(e["op_id"])
        return {k for k in keys if mine.get(k, state) not in GONE} if mine else set()

    for e in out:
        if e.get("undone"):
            continue
        if e.get("undoes"):             # what it is to its saves now; never undone from here
            e["state"] = state = states.get(e["op_id"], "unknown")
            keys = _slot_keys(e)
            if state in GONE and not (keys & covered) and not still_in(e, keys, state):
                e["gone"] = True        # no longer in its save, as any other row
            continue
        keys = _slot_keys(e)
        state = states.get(e["op_id"], "unknown")
        e["state"] = state
        if state in GONE and not (keys & covered):
            still = still_in(e, keys, state)
            if not still:
                e["gone"], e["undoable"] = True, False
                continue
            # still in some of its saves: not undone from here (its other half changed), and
            # nothing older on those saves either
            e["undoable"] = False
            covered |= still
            continue
        if state != "unknown":
            e["undoable"] = not (keys & covered) and not e.get("blocked")
        covered |= keys
    return out


def _slot_keys(entry: dict) -> set:
    return {(os.path.normcase(s["folder"]), s["platform"], s["slot"])
            for s in [entry, *entry.get("also", [])]}


def _sound(entry: dict) -> bool:
    """The optional fields of a list line are of their kind."""
    made, also = entry.get("made", []), entry.get("also", [])
    saves = entry.get("also_saves", [])
    return (isinstance(made, list) and all(isinstance(v, str) for v in made)
            and isinstance(saves, list) and all(isinstance(v, str) for v in saves)
            and isinstance(also, list) and all(
                isinstance(a, dict) and isinstance(a.get("folder"), str)
                and isinstance(a.get("platform"), str) and isinstance(a.get("slot"), int)
                and not isinstance(a.get("slot"), bool) for a in also)
            and isinstance(entry.get("undoes", ""), str) and isinstance(entry.get("token", ""), str)
            and isinstance(entry.get("at", 0), (int, float)) and isinstance(entry.get("what", ""), str))


def _settle_pending(pending: list[dict], known: set[str], vault_root: Path | None,
                    out: list[dict]) -> list[dict]:
    """Match each change that stopped part-way to the vault's record of an operation of this
    app on its slot made after it began; a matched one joins ``out`` as done. Returns the ones
    that cannot be told (the vault cannot be read): nothing older on their slot is undone."""
    if not pending:
        return []
    # each in the vault it went through (a new one, when it was)
    histories: dict[str, tuple | None] = {}
    unknown = []
    for e in pending:
        # a line that names no vault went through the one NMS Save Vault chose, whatever
        # vault this window uses
        where = e.get("vault") if isinstance(e.get("vault"), str) and e.get("vault") else None
        key = where or ""
        if key not in histories:
            try:
                root = Path(where) if where else api.vault_dir()
                if root.is_dir():
                    history = api.open_history(root)
                    histories[key] = (history.changes_by(APP), history.account_changes_by(APP))
                else:
                    histories[key] = None                           # not reachable: unknown
            except (api.StoreError, OSError, ValueError):
                histories[key] = None
        if histories[key] is None:
            unknown.append(e)
            continue
        done, accounts = histories[key]
        name = Path(e["folder"]).name

        def ours(c) -> bool:
            return (c.op_id not in known and c.target.platform == e["platform"]
                    and c.target.account_key == name and c.target.slot == e["slot"]
                    and c.at >= e.get("at", 0) - 5)

        def the_account(c) -> bool:
            return (c.op_id not in known and c.platform == e["platform"]
                    and c.account_key == name and c.at >= e.get("at", 0) - 5)
        made = set(e.get("made") or ())
        if e.get("slot") == ACCOUNT_SLOT and "unlock" in e:     # an account's
            pairs = _pairs(e["unlock"])
            if e.get("undoes"):         # the undo the vault says undid that unlock
                match = next((c for c in accounts if the_account(c)
                              and c.undo_of == e["undoes"]), None)
            elif pairs:                 # the unlock of just those ids
                match = next((c for c in accounts if the_account(c) and not c.undo_of
                              and set(c.adds) == pairs), None)
            else:
                match = None
        elif made:                      # an edit: the operation that wrote what it made
            match = next((c for c in done if ours(c) and made & set(c.made)), None)
        elif e.get("undoes"):          # an undo: the one the vault says undid that change
            match = next((c for c in done if ours(c) and c.kind == "undo"
                          and getattr(c, "undo_of", None) == e["undoes"]), None)
        else:
            match = None                # nothing to tell it by: never guessed
        if match is not None:
            known.add(match.op_id)
            out.append({**e, "op_id": match.op_id, "at": match.at,
                        "undoes": e.get("undoes") or "",
                        "what": e["what"] + " (finished after it stopped)"})
    return unknown


def _pairs(raw: object) -> set[tuple[str, str]]:
    """A list line's (list, id) pairs; none for any other shape."""
    if not isinstance(raw, list):
        return set()
    return {(p[0], p[1]) for p in raw
            if isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p)}


#: The core's note that a save as it is now has no copy in the vault yet, so it is kept
#: first. Savecraft says it in its own words, naming the save (so it is clear
#: what is not in the vault), and asks nothing for it: it needs nothing from the user.
KEPT_FIRST = "NOT_IN_VAULT"
#: Its words when the save cannot be named.
KEPT_FIRST_WORDS = ("The save as it is now has no copy in the vault yet: it is copied there "
                    "first, before the change. Every copy the vault holds already stays.")


def notices(plan: api.WritePlan, *, now: str | None = None) -> list[str]:
    """What the user must read before confirming ``plan``: its warnings, then why it is
    blocked. ``now``: :func:`unkept_words`, said for the core's KEPT_FIRST note; "" when it
    found every save kept (the note is then not said); None: plain words."""
    out = []
    for n in (*plan.warnings, *plan.blocked):
        if getattr(n, "code", "") != KEPT_FIRST:
            out.append(_said(n))
        elif now is None:
            out.append(KEPT_FIRST_WORDS)
        elif now:
            out.append(now)
    return out


def asks(plan: api.WritePlan) -> bool:
    """Whether ``plan`` needs the user's yes: a warning more than a note ("info"), a block, or
    a confirmation the core asks for. A note alone asks nothing."""
    return bool(plan.blocked or plan.confirmations or any(
        getattr(w, "severity", "warn") != "info" for w in plan.warnings))


def keeps_first(plan: api.WritePlan) -> bool:
    """Whether the core keeps a save as it is now in the vault before it writes."""
    return any(getattr(w, "code", "") == KEPT_FIRST for w in plan.warnings)


def unkept_words(places, vault_root: Path | None, *, done: bool = False) -> str:
    """Which saves of the slots at ``places`` the vault has no copy of yet, as the core's
    KEPT_FIRST note means it: the one the slot loads ("as it is now") or the slot's other
    save (the core says so of either), each named with when it was saved; "" when every one
    is kept, or the vault cannot be read.
    ``done``: said after the write, on one line (the status bar's)."""
    kept = _kept_versions(vault_root)
    if kept is None:
        return ""
    said = []
    scans: dict = {}                    # each folder scanned once, not once per slot
    for place in places:
        try:
            view = _scan(place.folder, scans).slots.get(place.slot)
        except (OSError, ValueError):
            continue
        if view is None:
            continue
        for member in (view.a, view.b):
            if member is None or not member.exists:
                continue
            try:
                vid = _digest(Path(member.data_path))
            except OSError:
                continue
            if vid in kept:
                continue
            when = time.strftime("%d %b %H:%M",
                                 time.localtime(member.effective_timestamp)).lstrip("0")
            which = (f"Your save '{member.save_name}' as it is now (saved {when})"
                     if member is view.newest else
                     f"The slot's other save of '{member.save_name}' (saved {when}, the one "
                     f"the game does not load next)")
            said.append(f"{which} had no copy in the vault: it was copied to the vault first."
                        if done else
                        f"{which} has no copy in the vault yet: it is copied there first, "
                        f"before the change. Every copy the vault holds already stays.")
    return (" " if done else "\n\n").join(said)


def _kept_versions(vault_root: Path | None) -> set[str] | None:
    """Every version the vault keeps, by id: an edit planned and never written is no copy
    (as the History page reads it); None when the vault cannot be read."""
    try:
        reader = api.open_vault(vault_root)
        entries = reader.entries()
    except (api.StoreError, OSError, ValueError):
        return None
    placed: dict[str, set] = {}
    out: set[str] = set()
    for entry in entries:
        origin = getattr(entry, "origin", None)
        staged = isinstance(origin, dict) and "edit_of" in origin
        for m in entry.members:
            if staged:
                app = str(origin.get("made_by", "")).split(" ")[0]
                if app not in placed:
                    try:
                        placed[app] = set(api.open_history(vault_root).made_by(app))
                    except (api.StoreError, OSError, ValueError):
                        placed[app] = set()
                if m.vid not in placed[app]:
                    continue
            out.add(m.vid)
    return out


#: What Savecraft adds to a core notice, so the user knows what it means for this change.
_MORE = {"LIVE_ELSEWHERE": "That is the same playthrough in another slot: only this one "
                           "changes, the other stays as it is."}


def _said(notice) -> str:
    more = _MORE.get(getattr(notice, "code", ""))
    return f"{notice.text} {more}" if more else notice.text
