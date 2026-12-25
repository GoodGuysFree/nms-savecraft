"""Storage kept in the vault: assets stored aside without another save. Park in storage
exports the asset to a file in the vault, with full information: which save file and version
it came from, when it was taken out, any notes the user wants to add.

The vault keeps a folder for it beside the saves (the Vault core's ``api.storage_dir``; the
vault never scans, thins or deletes inside it, and its full backups take it along). It holds
one file per parked asset, ``<id>.json``, and nothing else: the asset's file as Export to a
file writes it (:func:`share.export_asset`), with a ``parked`` part saying where it came from
(platform, the save's code and name, its game, its game version), when it was parked, and the
user's notes. Import from a file reads one as it reads any Savecraft file (the ``parked`` part
is not looked at). A file is written as ``<id>.json.part`` and then put in place, inside the
core's storage lock, so a backup never takes half a file.

Parking is a held change of its save (the asset taken out) that carries its file
(:class:`Park`); fetching back is a held change of the save it goes into (the asset put in)
that carries the file to take out (:class:`Fetch`). Nothing is written until Apply All
Changes, so an Undo or a discard leaves no file behind and loses no asset. When the changes
are applied (:func:`around_write`) the files go first, then the saves: a write that fails
leaves the asset in its save and in storage both, never in neither. A file fetched back is
kept in Savecraft's own folder, so the Changes page's undo of that write puts it back first,
before the save is written (:func:`around_undo`); one whose save was put back some other way
is listed for the user to put back (:func:`stranded`). What the storage is too busy for when
a write is done is tried again, and the user is told what stays (:class:`Left`).

A planet or space base is parked too: it leaves its planet as the game's
Delete Base takes it away, with its teleporter entry and the ground under it, and is put back
where it stood (:mod:`parkbase`).

Before this, the storage was a save the user chose in Settings ("the storage save"): which
one it was is still read (:func:`key_of`, :func:`place_of`), once, to offer moving what it
holds into the vault's storage (:func:`parked`). No Tk here.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import logging
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from nms_save_vault.core import api

from . import config, copies, share
from .edits import Edit, EditError, find, psd_path
from .saveindex import Place, changed_place

log = logging.getLogger(__name__)

#: The folder's name in the vault until the core names it (``api.storage_dir``): the name agreed
#: with NMS Save Vault's core.
FOLDER = "asset-storage"
SUFFIX = ".json"
PART = ".part"
#: What a stored file's ``parked`` part says it is, and the newest form of it this reads.
FORMAT = "nms-savecraft-storage"
VERSION = 1
#: The kinds parked: those a file holds and a move took to the storage save before (an egg
#: goes only with its item). A base too, of :data:`PARKED_BASES` (:func:`parkable`), but never
#: from the storage save of before (:func:`parked`): its bases are the player's own.
PARKABLE = frozenset({"ship", "corvette", "multitool", "pilot", "companion", "frigate", "egg"})
#: The bases parked: a planet base and a space base, as the game's Delete Base removes them; a
#: freighter's goes with its freighter, a corvette's with its corvette, a station stays.
PARKED_BASES = frozenset({"HomePlanetBase", "PlayerSpaceBase"})


def parkable(asset) -> bool:
    """Whether ``asset`` is parked in storage: a kind of :data:`PARKABLE`, or a planet or
    space base."""
    return asset.kind in PARKABLE or (asset.kind == "base"
                                      and getattr(asset, "model", None) in PARKED_BASES)


def account_of(place: Place, key: str = "") -> str:
    """Which platform account the save at ``place`` is of, as a parked base's file keeps it (a
    base fetched back into a save of another account is a copy there): a
    digest of its platform and folder keyed with ``key``, a random secret Savecraft keeps in
    its own settings (the plain digest of a Steam folder could be reversed to the
    account id); the plain digest older files keep without one. Never the account id."""
    import hashlib
    import hmac
    text = f"{place.platform}|{Path(place.folder).name}".lower().encode("utf-8")
    if key:
        return "k" + hmac.new(key.encode("utf-8"), text, hashlib.sha256).hexdigest()[:16]
    return hashlib.sha256(text).hexdigest()[:16]


def same_account(token: object, place: Place, key: str) -> bool:
    """Whether a parked base's ``token`` names the account of the save at ``place``: in the
    keyed form, or the plain one an older file keeps (nothing parked before breaks)."""
    return isinstance(token, str) and bool(token) and token in (account_of(place, key),
                                                                account_of(place))
#: The longest notes kept with one.
NOTES_LIMIT = 2000
#: Where Savecraft keeps the files it fetched back (and those a Changes-page undo took out of
#: storage), so an undo of that write can put each back.
KEPT = "storage-kept"


# --- the folder (the one place that asks the core) -------------------------------------------

def storage_dir(vault_root: Path | None = None, *, create: bool = True) -> Path:
    """The vault's storage folder: the core's (``api.storage_dir``) when it has one, else
    ``asset-storage`` in the vault (``vault_root``, else the vault NMS Save Vault chose).
    Made when ``create``. Raises ``api.StoreUnavailable`` (the core's) or ``OSError``."""
    named = getattr(api, "storage_dir", None)
    if named is not None:
        return Path(named(vault_root, create=create))
    root = Path(vault_root) if vault_root is not None else Path(api.vault_dir())
    folder = root / FOLDER
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


#: What the storage folder's calls raise: no vault there or an old one (StoreError), its lock
#: busy (StorageError, core 0.6.9.1), a file that cannot be read or written.
ERRORS: tuple = (api.StoreError, OSError) + tuple(
    e for e in (getattr(api, "StorageError", None),) if e is not None)


def storage_lock(vault_root: Path | None = None, wait: float | None = None):
    """The core's lock on the storage folder (a backup or a restore takes it too), held while
    files are written or taken out; none before the core has one. ``wait``: how long it is
    waited for, when the core takes a time (its own otherwise)."""
    named = getattr(api, "storage_lock", None)
    if named is None:
        return contextlib.nullcontext()
    if wait is not None:
        try:
            return named(vault_root, timeout=wait)
        except TypeError:
            pass
    return named(vault_root)


# --- a stored file -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Stored:
    """One parked asset, read from its file."""
    path: Path
    # the asset, checked as any file of Savecraft's (share.Shared); an egg or a stack (Entry)
    shared: object
    details: dict                       # its ``parked`` part

    @property
    def id(self) -> str:
        return self.path.name[:-len(SUFFIX)]

    def text(self, key: str) -> str:
        value = self.details.get(key)
        return value if isinstance(value, str) else ""

    @property
    def kind(self) -> str:
        return self.shared.kind

    @property
    def shown(self) -> str:
        """Its name as Savecraft showed it when it was parked (the game's made-up name for an
        unnamed one), else its own."""
        return self.text("shown") or self.shared.name or copies.a_kind(self.kind)

    @property
    def notes(self) -> str:
        return self.text("notes")

    @property
    def base_version(self) -> int:
        return self.shared.base_version

    @property
    def parked_at(self) -> float | None:
        """When it was parked (the write that took it out of its save), as a time stamp."""
        return when(self.text("parked_at"))


def when(text: str) -> float | None:
    """The time ``text`` ("2026-12-06T22:45:01Z") names; None for none."""
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def shared_in(data: bytes):
    """What a parked file's bytes hold (share.Shared, or an Entry), checked as
    :func:`read_stored` checks it; None for what is not one."""
    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=share._refuse)
        if isinstance(doc, dict) and doc.get("format") == ENTRY_FORMAT:
            return _read_entry(doc)
        return share.read_shared(data)
    except (EditError, UnicodeDecodeError, ValueError, RecursionError):
        return None


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_stored(path: Path) -> Stored:
    """The parked asset in the file ``path``. Raises EditError, saying why, for a file that is
    not one (damaged, or not Savecraft's), OSError when it cannot be read."""
    path = Path(path)
    if path.stat().st_size > share.MAX_BYTES:
        raise EditError("That file is too large to be an asset file.")
    data = path.read_bytes()
    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=share._refuse)
    except (UnicodeDecodeError, ValueError, RecursionError):
        doc = None
    if isinstance(doc, dict) and doc.get("format") == ENTRY_FORMAT:
        shared = _read_entry(doc)       # an egg or a stack
    else:
        shared = share.read_shared(data)    # every check a file of Savecraft's gets
        doc = json.loads(data.decode("utf-8"))
    details = doc.get("parked")
    if not isinstance(details, dict) or details.get("format") != FORMAT:
        details = {}                    # a plain asset file put there by hand: listed all the same
    elif isinstance(details.get("version"), int) and details["version"] > VERSION:
        raise EditError("That file was parked by a newer Savecraft; update Savecraft to use it.")
    # an older base's owner fields are never used (Savecraft keeps no ownership data)
    details = {k: v for k, v in details.items() if k not in _OWNER_PARTS}
    return Stored(path, shared, details)


#: Why something is not parked: Fetch back could not read its file (an asset whose
#: file is refused would leave its save for good).
NOT_READ_BACK = "It is not parked: Fetch back could not read its file back ({why})"


def check_readable(data: bytes) -> None:
    """That a parked file is one Fetch back reads, before its asset leaves its save (the
    size and every check of Import from a file; an egg's or a stack's own).
    Raises EditError, saying why."""
    try:
        if len(data) > share.MAX_BYTES:
            raise EditError("it is larger than an asset file may be")
        doc = json.loads(data.decode("utf-8"), parse_constant=share._refuse)
        if isinstance(doc, dict) and doc.get("format") == ENTRY_FORMAT:
            _read_entry(doc)
        else:
            share.read_shared(data)
    except EditError as exc:
        raise EditError(NOT_READ_BACK.format(why=str(exc).rstrip("."))) from None
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise EditError(NOT_READ_BACK.format(why="it is damaged")) from None


def listed(folder: Path) -> tuple[list[Stored], list[tuple[str, str]]]:
    """What the storage folder ``folder`` holds: every file read, oldest parked first, and
    (file name, why) of each that cannot be read. None there: nothing."""
    stored, bad = [], []
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.is_file()
                       and e.name.lower().endswith(SUFFIX))
    except OSError:
        return [], []
    for name in names:
        try:
            stored.append(read_stored(Path(folder) / name))
        except EditError as exc:
            bad.append((name, str(exc)))
        except (OSError, ValueError) as exc:
            bad.append((name, f"it cannot be read ({exc.__class__.__name__})"))
    stored.sort(key=lambda s: (s.parked_at or 0, s.id))
    return stored, bad


def share_bytes(stored: Stored) -> bytes:
    """``stored``'s asset file as Export to a file writes it: without the ``parked`` part (its
    save's name and the notes are the user's own, not for a friend). An egg or a stack has no
    file of its own to share (EditError)."""
    if stored.kind in ENTRY_KINDS:
        raise EditError(NOT_SHARED)
    doc = json.loads(stored.path.read_bytes().decode("utf-8"))
    doc.pop("parked", None)
    return (json.dumps(doc, ensure_ascii=True, indent=1) + "\n").encode("ascii")


def _record(data: bytes, details: dict) -> bytes:
    """The file of a parked asset: its asset file ``data`` with ``details`` as its ``parked``
    part."""
    doc = json.loads(data.decode("ascii"))
    doc["parked"] = {"format": FORMAT, "version": VERSION, **details}
    return (json.dumps(doc, ensure_ascii=True, indent=1) + "\n").encode("ascii")


#: How often a file put in place is tried again while something holds it open.
REPLACE_TRIES = 5


def _put(path: Path, data: bytes) -> None:
    """``data`` into ``path`` whole: written beside it as ``.part`` first, then put in place (a
    backup never takes half a file). Raises OSError."""
    part = path.with_name(path.name + PART)
    try:
        # this user's only on Linux and macOS (report 0.1.3.t1 F10); Windows ignores the mode
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0),
                     0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # an antivirus, the indexer or a backup may hold the file a moment (as
        # the core's own atomic write tries again)
        for n in range(REPLACE_TRIES):
            try:
                os.replace(part, path)
                break
            except PermissionError:
                if n == REPLACE_TRIES - 1:
                    raise
                time.sleep(0.05 * (n + 1))
    finally:
        if part.exists():
            part.unlink()


def _stem(kind: str, name: str) -> str:
    """A new file's name, without its ending: when it is parked, its kind and its name
    ("20261206-224501-ship-Talvenor")."""
    return time.strftime("%Y%m%d-%H%M%S-") + share._named_file(kind, name, "")


def _free(folder: Path, stem: str) -> Path:
    path, n = folder / (stem + SUFFIX), 2
    while path.exists() or path.with_name(path.name + PART).exists():
        path, n = folder / f"{stem}-{n}{SUFFIX}", n + 1
    return path


def set_notes(stored: Stored, notes: str, vault_root: Path | None = None) -> Stored:
    """``stored`` with its notes ``notes`` (kept in its file now: notes are no save's change).
    Raises OSError, EditError for notes too long."""
    notes = clean_notes(notes)
    # read and written in one hold of the lock: a restore or a delete in between is never
    # undone by writing the file back
    with storage_lock(vault_root):
        doc = json.loads(stored.path.read_bytes().decode("utf-8"))
        parked = doc.get("parked") if isinstance(doc.get("parked"), dict) else {
            "format": FORMAT, "version": VERSION}
        parked["notes"] = notes
        doc["parked"] = parked
        _put(stored.path, _text(doc))
    return Stored(stored.path, stored.shared, parked)


def clean_notes(notes: str) -> str:
    """``notes`` as kept: trimmed, at most :data:`NOTES_LIMIT` characters (EditError past it),
    no control character but a line break or a tab."""
    notes = "".join(ch for ch in (notes or "").replace("\r\n", "\n")
                    if ch in "\n\t" or ord(ch) >= 32).strip()
    if len(notes) > NOTES_LIMIT:
        raise EditError(f"Notes can be at most {NOTES_LIMIT:,} characters long.")
    return notes


def can_copy() -> bool:
    """Whether the core keeps the storage and dated copies of it (core 0.6.9.1)."""
    return all(getattr(api, n, None) is not None for n in ("storage_dir", "copy_storage"))


def delete(stored: Stored, vault_root: Path | None = None) -> None:
    """Take ``stored`` out of storage (asked first), the storage copied into the vault first
    when the core can, so Put back an older storage... brings it back (a delete
    used to be for good). Raises OSError, the core's storage errors."""
    if can_copy():                      # outside the lock: the core takes it itself
        api.copy_storage(vault_root, label=f"before deleting {stored.shown}"[:80])
    with storage_lock(vault_root):
        stored.path.unlink()


# --- held changes: what a change puts into storage or takes out when applied ----------------

@dataclass(frozen=True)
class Park:
    """A file a held change puts into storage when it is applied: the asset's file as Export
    to a file writes it, made from its save as held (``data``), and where it comes from
    (``details``; when it was parked is added as it is written)."""
    data: bytes = field(repr=False)
    details: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Fetch:
    """A file a held change takes out of storage when it is applied (its asset went into a
    save): by its name in the storage folder."""
    name: str
    shown: str = ""


def parks(changes: Iterable) -> list[Park]:
    return [s for c in changes for s in getattr(c, "stores", ()) if isinstance(s, Park)]


def fetches(changes: Iterable) -> list[Fetch]:
    return [s for c in changes for s in getattr(c, "stores", ()) if isinstance(s, Fetch)]


def waiting_fetch(changes: Iterable, name: str) -> bool:
    """Whether a held change takes the file ``name`` out of storage."""
    return any(f.name == name for f in fetches(changes))


class StorageFailed(Exception):
    """A file of the storage could not be written, put back or taken out, so nothing was
    written to a save; its words say why, plainly (:func:`words`)."""


@dataclass
class Left:
    """What a write's storage part could not finish because the storage was busy (a backup
    copying it): files parked that do not name their write yet, files fetched back still in
    storage. Tried again in the background (:func:`finish`); what is still left is told
    (:func:`left_words`): each asset is in storage and its save both, never in neither."""
    op: str = ""
    stamps: list = field(default_factory=list)      # paths of files parked
    fetched: list = field(default_factory=list)     # Fetch of files fetched back
    shown: dict = field(default_factory=dict)       # a parked file's path -> its name shown

    def __bool__(self) -> bool:
        return bool(self.stamps or self.fetched)


#: What a core's write raises before anything is written (api.LiveSession.write): only then are
#: the files parked for it taken back (any other error may come in the
#: middle of a write, which the core may finish at its next start).
def _before_write() -> tuple:
    return tuple(e for e in (getattr(api, "ConfirmationRequired", None),
                             getattr(api, "TargetError", None)) if e is not None)


#: How long the storage part after a write waits for the lock (seconds): a busy storage is
#: tried again in the background anyway (finish), so Apply is not held 10 s more each time.
AFTER_WAIT = 1.0


def around_write(vault_root: Path | None, changes: Iterable, write: Callable[[], object],
                 left: Left | None = None):
    """``write()`` (the saves' write of the held ``changes``), with what they put into storage
    or take out of it: the files parked are written first, and each file fetched back is
    checked to be there still (when one cannot be, nothing is written: :class:`StorageFailed`);
    a write that writes nothing, or raises before writing, takes them out again; one that
    failed part-way, or raised an error that may have come in its middle, keeps them (its
    asset may have left its save: in both, never in neither; the error then carries
    ``storage_kept``, their names, to be said). Once it is done, each file parked names the
    write (``op``) and each file fetched back leaves storage for Savecraft's own folder
    (:func:`around_undo`); what the storage was too busy for goes into ``left``. Off the
    window's thread; raises what ``write`` raises."""
    changes = list(changes)
    new, gone = parks(changes), fetches(changes)
    written: list[Path] = []
    shown: dict = {}
    if new or gone:
        try:
            folder = storage_dir(vault_root)
            at = _now()
            with storage_lock(vault_root):
                _tidy_parts(folder)
                # a file fetched back that another window or a restore took since: the asset
                # would be put into a second save (checked under the lock)
                missing = [f for f in gone if not (folder / f.name).exists()]
                if missing:
                    raise StorageFailed(f"'{missing[0].shown or missing[0].name}' is no longer "
                                        f"in storage (another window or a restore took it)")
                try:
                    for park in new:
                        details = {**park.details, "parked_at": at}
                        path = _free(folder, _stem(details.get("kind", "asset"),
                                                   details.get("shown") or details.get("name", "")))
                        _put(path, _record(park.data, details))
                        written.append(path)
                        shown[path] = details.get("shown") or details.get("name") or ""
                except OSError:
                    _unlink(written)        # the lock is held here already
                    raise
        except ERRORS as exc:
            raise StorageFailed(words(exc)) from exc
    try:
        result = write()
    except _before_write():
        _take_back(written, vault_root)
        raise
    except BaseException as exc:
        if written:
            log.warning("a write stopped with an error; %d parked files kept", len(written))
            try:
                exc.storage_kept = [shown.get(p) or p.name for p in written]
            except AttributeError:
                pass
        raise
    status = getattr(result, "status", None)
    if status == "done":
        op = getattr(result, "op_id", None) or ""
        still = Left(op, _stamp(written, op, vault_root, AFTER_WAIT),
                     _keep_fetched(vault_root, gone, op, AFTER_WAIT) if gone else [], shown)
        if left is not None:
            left.op, left.stamps, left.fetched, left.shown = (still.op, still.stamps,
                                                              still.fetched, still.shown)
    elif status != "failed":
        _take_back(written, vault_root)
    return result


def _tidy_parts(folder: Path) -> None:
    """A ``.part`` file a stop left behind (under the lock): gone when its file is there, else
    put in place when it is a whole storage file (the only copy, when the stop came between
    its write and its rename); left as it is otherwise."""
    try:
        parts = [p for p in Path(folder).iterdir() if p.name.endswith(SUFFIX + PART)]
    except OSError:
        return
    for part in parts:
        target = part.with_name(part.name[:-len(PART)])
        try:
            if target.exists():
                part.unlink()
                continue
            doc = json.loads(part.read_bytes().decode("utf-8"))
            if isinstance(doc, dict) and doc.get("format") in (ENTRY_FORMAT, share.FORMAT):
                os.replace(part, target)
        except (OSError, ValueError) as exc:
            log.warning("a half-written storage file was left as it is: %s",
                        type(exc).__name__)


def finish(vault_root: Path | None, left: Left) -> Left:
    """``left`` tried again (the storage may be free now): what is still left."""
    return Left(left.op, _stamp(left.stamps, left.op, vault_root),
                _keep_fetched(vault_root, left.fetched, left.op) if left.fetched else [],
                left.shown)


def left_words(left: Left) -> str:
    """What the user is told of what a write's storage part could not finish."""
    lines = []
    for f in left.fetched:
        lines.append(f"'{f.shown or f.name}' went into its save, and is still in storage too: "
                     f"delete it from storage, or it can be fetched back twice.")
    for path in left.stamps:
        name = left.shown.get(path) or Path(path).name
        lines.append(f"'{name}' is parked, but its file does not name the change: if you undo "
                     f"that change on the Changes page, delete it from storage after.")
    return ("The vault's storage was busy (a backup was copying it), so this was not "
            "finished:\n\n" + "\n".join(f"- {line}" for line in lines))


#: Savecraft's own file of what a write's storage part had not finished when the window closed,
#: finished at the next start.
LEFT_FILE = "storage-left.json"


def save_left(entries: list) -> None:
    """``entries`` ((vault root, Left) each) kept in Savecraft's own folder for the next start.
    Raises OSError."""
    rows = [{"vault": str(v) if v is not None else "", "op": left.op,
             "stamps": [str(p) for p in left.stamps],
             "fetched": [[f.name, f.shown] for f in left.fetched],
             "shown": {str(p): n for p, n in left.shown.items()}} for v, left in entries]
    folder = config.app_dir()
    folder.mkdir(parents=True, exist_ok=True)
    _put(folder / LEFT_FILE, _text({"left": rows}))


def load_left() -> list:
    """What :func:`save_left` kept ((vault root, Left) each), taken out of its file; [] for
    none. Never raises."""
    path = config.app_dir() / LEFT_FILE
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
        path.unlink()
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        log.warning("the storage's unfinished part could not be read: %s", type(exc).__name__)
        return []
    out = []
    for row in doc.get("left", []) if isinstance(doc, dict) else []:
        try:
            vault = Path(row["vault"]) if row.get("vault") else None
            left = Left(str(row.get("op", "")), [Path(p) for p in row.get("stamps", [])],
                        [Fetch(str(n), str(s)) for n, s in row.get("fetched", [])],
                        {Path(p): str(n) for p, n in (row.get("shown") or {}).items()})
        except (KeyError, TypeError, ValueError):
            continue
        if left:
            out.append((vault, left))
    return out


def _take_back(written: list[Path], vault_root: Path | None = None) -> None:
    """The files just written taken out again: the write they went with wrote nothing. Taken
    out even when the lock cannot be had (they are this write's own: none may stay behind)."""
    if not written:
        return
    try:
        with storage_lock(vault_root):
            _unlink(written)
    except ERRORS:
        _unlink(written)


def _unlink(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink()
        except OSError as exc:
            log.warning("a storage file could not be taken out: %s", type(exc).__name__)


def _stamp(written: list[Path], op: str, vault_root: Path | None,
           wait: float | None = None) -> list[Path]:
    """Each file just parked names the write that took its asset out (``op``), so an undo of
    that write takes it out of storage again; those that could not be (the storage busy, a
    file that cannot be written now), to be tried again. ``wait``: how long the lock is waited
    for (the core's own time when None). Never raises."""
    if not op or not written:
        return []
    left = list(written)
    try:
        with storage_lock(vault_root, wait):
            for path in written:
                try:
                    if not Path(path).exists():     # deleted since: nothing to name
                        left.remove(path)
                        continue
                    doc = json.loads(Path(path).read_bytes().decode("utf-8"))
                    doc["parked"]["op"] = op
                    _put(Path(path), _text(doc))
                    left.remove(path)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    log.warning("a parked file could not name its change: %s",
                                type(exc).__name__)
    except ERRORS as exc:
        log.warning("the storage was busy after a write: %s", type(exc).__name__)
    return left


#: What a parked base's file kept of its owner before (Savecraft never keeps ownership
#: data): taken out whenever a storage file, or Savecraft's own copy of one, is written.
_OWNER_PARTS = ("own", "fields")


def _scrubbed(doc: dict) -> dict:
    parked = doc.get("parked") if isinstance(doc, dict) else None
    if isinstance(parked, dict):
        for k in _OWNER_PARTS:
            parked.pop(k, None)
    return doc


def _text(doc: dict) -> bytes:
    return (json.dumps(_scrubbed(doc), ensure_ascii=True, indent=1) + "\n").encode("ascii")


def kept_dir() -> Path:
    return config.app_dir() / KEPT


def _keep_fetched(vault_root: Path | None, gone: list[Fetch], op: str,
                  wait: float | None = None) -> list[Fetch]:
    """Each file fetched back moved out of storage into Savecraft's own folder, naming the
    write (``op``) that put its asset into a save; those that could not be (the storage busy,
    a file held open), to be tried again: in storage and in the save both, never in neither.
    A copy kept for one that then could not leave storage is taken out again, so a later try
    makes no second one. Never raises."""
    left = list(gone)
    try:
        folder = storage_dir(vault_root, create=False)
        keep = kept_dir()
        keep.mkdir(parents=True, exist_ok=True)
        with storage_lock(vault_root, wait):
            for f in gone:
                path = folder / f.name
                kept = None
                try:
                    if not path.exists():           # deleted since: nothing to move
                        left.remove(f)
                        continue
                    doc = json.loads(path.read_bytes().decode("utf-8"))
                    doc["fetched"] = {"op": op, "at": _now()}
                    kept = _free(keep, path.name[:-len(SUFFIX)])
                    _put(kept, _text(doc))
                    path.unlink()
                    left.remove(f)
                except (OSError, ValueError, TypeError) as exc:
                    log.warning("a file fetched back could not leave storage: %s",
                                type(exc).__name__)
                    if kept is not None and f in left:
                        _unlink([kept])
    except ERRORS as exc:
        log.warning("the storage was busy after a write: %s", type(exc).__name__)
    return left


def _kept(key: str, op: str | None = None) -> list[tuple[Path, dict]]:
    """The files in Savecraft's own folder marked ``key`` ("fetched", "undone"), of the write
    ``op`` (None: any): (path, its document). Savecraft's own folder: no lock to read it."""
    out = []
    try:
        paths = sorted(p for p in kept_dir().iterdir() if p.name.endswith(SUFFIX))
    except OSError:
        return []
    for path in paths:
        try:
            doc = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, ValueError):
            continue
        mark = doc.get(key) if isinstance(doc, dict) else None
        if isinstance(mark, dict) and (op is None or mark.get("op") == op):
            out.append((path, doc))
    return out


def around_undo(vault_root: Path | None, op: str, write: Callable[[], object]):
    """``write()`` (the Changes page's undo of the write ``op``), with storage put back as it
    was: each file that write fetched back goes back into storage BEFORE the save is written,
    so a write that fails leaves its asset in both, never in neither (when one cannot be put
    back, nothing is written: :class:`StorageFailed`); a write that writes nothing takes them
    out again. Once it is done, Savecraft's own copies go, and each file the write parked
    leaves storage (its asset is back in its save). (the result, the names of what it parked
    that is still in storage too). Off the window's thread."""
    restored: list[tuple[Path, Path]] = []
    back_in = _kept("fetched", op) if op else []
    if back_in:
        try:
            folder = storage_dir(vault_root)
            with storage_lock(vault_root):
                try:
                    for path, doc in back_in:
                        doc = {k: v for k, v in doc.items() if k != "fetched"}
                        target = _free(folder, path.name[:-len(SUFFIX)])
                        _put(target, _text(doc))
                        restored.append((path, target))
                except OSError:
                    _unlink([t for _p, t in restored])     # the lock is held here already
                    raise
        except ERRORS as exc:
            raise StorageFailed(f"what it fetched back could not be put back into storage "
                                f"first: {words(exc)}") from exc
    try:
        result = write()
    except _before_write():
        _take_back([t for _p, t in restored], vault_root)
        raise
    status = getattr(result, "status", None)
    if status == "done":
        _unlink([p for p, _t in restored])          # storage holds them again
        return result, _take_out_parked(vault_root, op)
    if status != "failed":
        _take_back([t for _p, t in restored], vault_root)
    return result, []


def _take_out_parked(vault_root: Path | None, op: str) -> list[str]:
    """Each file the write ``op`` parked taken out of storage (its asset is back in its save),
    kept in Savecraft's own folder; the names of those that could not be (in storage and their
    save both). Listed under the lock: one another window fetched meanwhile is not named.
    Never raises."""
    if not op:
        return []
    try:
        folder = storage_dir(vault_root, create=False)
    except ERRORS:
        return []
    keep = kept_dir()
    left: list[str] = []
    try:
        with storage_lock(vault_root):
            mine = [s for s in (listed(folder)[0] if folder.is_dir() else [])
                    if s.details.get("op") == op]
            left = [s.shown for s in mine]
            for s in mine:
                kept = None
                try:
                    keep.mkdir(parents=True, exist_ok=True)
                    doc = json.loads(s.path.read_bytes().decode("utf-8"))
                    doc["undone"] = {"op": op, "at": _now()}
                    kept = _free(keep, s.id)
                    _put(kept, _text(doc))
                    s.path.unlink()
                    left.remove(s.shown)
                except (OSError, ValueError, TypeError) as exc:
                    log.warning("a parked file could not leave storage: %s", type(exc).__name__)
                    if kept is not None and s.shown in left:
                        _unlink([kept])
    except ERRORS as exc:
        log.warning("the storage was busy after an undo: %s", type(exc).__name__)
        if not left:
            try:                                    # what is still there, said
                left = [s.shown for s in listed(folder)[0] if s.details.get("op") == op]
            except ERRORS:
                left = []
    return left


#: A change's state (writer.read_states) that says its save was put back to before it: what
#: it fetched back is in no save now.
PUT_BACK = frozenset({"put_back", "emptied"})


def stranded(states: dict | None) -> list[tuple[Path, dict]]:
    """Files fetched back whose save was put back to before (NMS Save Vault's undo, a restore,
    a Changes-page undo that stopped part-way): their asset is in no save now, only in
    Savecraft's own folder. By each change's state as the window last read it."""
    if not states:
        return []
    return [(path, doc) for path, doc in _kept("fetched")
            if states.get(doc["fetched"].get("op")) in PUT_BACK]


def back_in_save(stored: Stored, states: dict | None) -> bool:
    """Whether the change that parked ``stored`` was put back since (NMS Save Vault's undo, a
    restore), so its asset is in its save again too: fetching it makes a second one."""
    op = stored.details.get("op")
    return bool(states) and isinstance(op, str) and states.get(op) in PUT_BACK


def fetched_again(vault_root: Path | None) -> list[str]:
    """The names of what storage holds that Savecraft's own folder keeps as fetched back into
    a save since: after an older storage is put back, they are there twice. Never
    raises."""
    try:
        folder = storage_dir(vault_root, create=False)
        names = {p.name for p in folder.iterdir() if p.name.endswith(SUFFIX)}
    except ERRORS:
        return []
    out = []
    for path, doc in _kept("fetched"):
        if path.name in names:
            parked = doc.get("parked") if isinstance(doc.get("parked"), dict) else {}
            out.append(str(parked.get("shown") or doc.get("name") or path.name))
    return out


def put_back(vault_root: Path | None, path: Path) -> Path:
    """A file Savecraft kept (:func:`stranded`) put back into storage. Raises StorageFailed.
    Once it is in storage it is put back, whatever then happens to Savecraft's own copy (left
    there, it is no longer listed)."""
    try:
        doc = json.loads(Path(path).read_bytes().decode("utf-8"))
        doc = {k: v for k, v in doc.items() if k != "fetched"}
        folder = storage_dir(vault_root)
        with storage_lock(vault_root):
            target = _free(folder, Path(path).name[:-len(SUFFIX)])
            _put(target, _text(doc))
    except ValueError as exc:
        raise StorageFailed("that file is damaged") from exc
    except ERRORS as exc:
        raise StorageFailed(words(exc)) from exc
    try:
        Path(path).unlink()
    except OSError as exc:
        log.warning("Savecraft's own copy stayed after it was put back: %s", type(exc).__name__)
        try:                                    # never listed again as left out
            doc["putback"] = {"at": _now()}
            doc["fetched"] = None
            _put(Path(path), _text(doc))
        except OSError:
            pass
    return target


def words(exc: BaseException) -> str:
    """What a failure of the storage folder means, in plain words (never a full path)."""
    if isinstance(exc, api.StoreNotUpgraded):
        return ("this vault has not been opened by NMS Save Vault 0.4 or later yet, so it has "
                "no storage; open it once in a current NMS Save Vault")
    if isinstance(exc, api.StoreUnavailable):
        return "the vault cannot be found; connect the drive it is on"
    busy = getattr(api, "StorageBusy", None)
    if busy is not None and isinstance(exc, busy):
        return "the vault's storage is busy (a backup is copying it); try again in a moment"
    if isinstance(exc, OSError):
        return (exc.strerror or exc.__class__.__name__).rstrip(".")
    text = str(exc).strip()
    return text or exc.__class__.__name__


def backup_options(call, include: bool) -> dict:
    """``include_storage=include`` for a backup ``call`` of a core that takes it (0.6.9.1 and
    later); nothing for an older one."""
    import inspect
    try:
        takes = "include_storage" in inspect.signature(call).parameters
    except (TypeError, ValueError):
        takes = False
    return {"include_storage": include} if takes else {}


# --- taking an asset out of its save --------------------------------------------------------

def _empty_of(root: dict, kind: str, list_name: str) -> dict | None:
    """An empty entry of ``kind`` as the save ``root`` keeps one, in any of its games."""
    _save, contexts = api.contexts_of(root)
    for context in contexts:
        try:
            node = copies._node(root, psd_path(root, context))
        except EditError:
            continue
        found = next((e for e in api.items(node, list_name)
                      if isinstance(e, dict) and copies.is_empty(e, kind)), None)
        if found is not None:
            return found
    return None


def take_out(root: dict, asset: api.Asset, label: str) -> Edit:
    """The edit that takes ``asset`` out of the decoded save ``root`` to park it (``label``:
    how its words name it): its place left as the game leaves one it empties, built from no
    other slot, so it works with every slot of its kind full, when parking is most needed (a
    slot is freed by parking it in storage when all slots are full: a ship's or a corvette's
    slot as Delete ship... frees it, a companion's as the game's release, a pilot's as its
    dismiss). Refused, saying why, for
    the one in use and a frigate on an expedition."""
    from . import companions, pilots, shipslots
    if asset.kind not in PARKABLE or asset.kind == "egg":   # an egg: with its item, egg_out
        raise EditError("Only ships, corvettes, multi-tools, squadron pilots, companions and "
                        "frigates are parked in storage this way.")
    now = find(root, asset)
    kind = now.kind
    what = f"park {label} in storage"
    at = now.where[:-2]
    node = copies._node(root, at)
    if kind in copies.SHIPS:
        if api.get(node, "PrimaryShip") == now.index:
            raise EditError("This is the ship you fly in that save: make another one current "
                            "first, then park it.")
        # the slot as the game frees one; a corvette's interior goes with it; one at
        # the workshop and one holding an egg's item are refused (shipslots)
        made = shipslots.delete(root, now.index, now.context)
        return Edit(what, made.changes)
    if kind == "companion":
        # its slot left as the game's release leaves it
        made = companions.release(root, now.index, now.context)
        return Edit(what, made.changes)
    if kind == "frigate":
        refs = copies._frigate_refs(at, node)
        if any(v == now.index for _p, v in refs):
            raise EditError("This frigate is on an expedition in that save; it can be parked "
                            "once it is back.")
        changes = [api.Remove(now.where)]
        changes += [api.Replace(p, api.dumps(v - 1)) for p, v in refs
                    if isinstance(v, int) and not isinstance(v, bool) and v > now.index]
        return Edit(what, tuple(changes))
    if kind == "multitool":
        active = api.get(node, copies.IN_USE["multitool"])
        if active == now.index:
            raise EditError("This is the multi-tool in use in that save; make another one "
                            "current first, then park it.")
        tools = list(api.items(node, "Multitools"))
        own = next((t for t in reversed(tools) if copies.is_empty(t, "multitool")), None) \
            or _empty_of(root, "multitool", "Multitools")
        if own is None:
            # every slot full: the game's own empty multi-tool, cut to the fields this save's
            # keep (as Store in the rack leaves one)
            from .toolrack import EMPTY_RECORD
            own = copies.shaped(json.loads(api.dumps_named(EMPTY_RECORD["MultitoolData"])),
                                tools[now.index])
        # no gap: the later ones move down a place, the emptied entry goes to the end (as a
        # move out of the save leaves its list)
        kept = tools[:now.index] + tools[now.index + 1:] + [own]
        changes = [api.Replace(at + ("Multitools",), api.dumps(kept))]
        if isinstance(active, int) and not isinstance(active, bool) and active > now.index:
            changes.append(api.Replace(at + (copies.IN_USE["multitool"],), api.dumps(active - 1)))
        return Edit(what, tuple(changes))
    # a squadron pilot: its bay as the game's dismiss leaves it, still bought
    empty = pilots.empty_pilot(copies._node(root, now.where))
    return Edit(what, (api.Replace(now.where, api.dumps(empty)),))


# --- an egg and a stack: kept in a file of storage's own ---------------------------------------

#: A parked egg's or stack's file: Savecraft's own, not an asset file (an egg is its record and
#: its item; a stack is an inventory's slot). Its ``parked`` part is as an asset's.
ENTRY_FORMAT = "nms-savecraft-storage-entry"
ENTRY_KINDS = frozenset({"egg", "stack"})
ENTRY_VERSION = 1
#: Why an egg or a stack is not saved to a file of its own (only an asset's file is shared).
NOT_SHARED = "an egg or a stack is not saved to a file of its own"


@dataclass(frozen=True)
class Entry:
    """An egg or a stack read from its file (what share.Shared is to an asset's file)."""
    kind: str
    name: str
    base_version: int
    entry: dict                         # the egg's record; the stack's slot as its save held it
    item: dict | None = None            # the egg's item as its inventory held it
    where: dict = field(default_factory=dict)   # where it was: its game, a stack's inventory


def entry_bytes(kind: str, name: str, base_version: int, entry: dict, item: dict | None = None,
                where: dict | None = None) -> bytes:
    """The file of a parked egg or stack (its ``parked`` part is added as it is written)."""
    doc = {"format": ENTRY_FORMAT, "version": ENTRY_VERSION, "kind": kind, "name": name,
           "game": {"base_version": int(base_version)}, "entry": entry}
    if item is not None:
        doc["item"] = item
    if where:
        doc["where"] = where
    return _text(doc)


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _read_entry(doc: dict) -> Entry:
    """The egg or stack of a storage file's document. Raises EditError, saying why."""
    version = doc.get("version")
    if _whole(version) and version > ENTRY_VERSION:
        raise EditError("That file was parked by a newer Savecraft; update Savecraft to use it.")
    kind, name, game = doc.get("kind"), doc.get("name"), doc.get("game")
    entry, item, where = doc.get("entry"), doc.get("item"), doc.get("where") or {}
    base = game.get("base_version") if isinstance(game, dict) else None
    ok = (kind in ENTRY_KINDS and isinstance(name, str) and len(name) <= 200
          and _whole(base) and base > 0 and isinstance(entry, dict) and share._plain(entry)
          and isinstance(where, dict) and share._plain(where)
          and (item is None or (isinstance(item, dict) and share._plain(item))))
    if ok and kind == "egg":
        ok = isinstance(item, dict) and not copies._no_creature(entry) \
            and copies.egg_number(api.get(item, "Id")) is not None
    if ok and kind == "stack":
        amount, held = api.get(entry, "Amount"), api.get(entry, "Id")
        ok = item is None and isinstance(held, str) and held.strip("^ ") != "" \
            and copies.egg_number(held) is None and _whole(amount) and amount >= 1 \
            and api.get(entry, "Type", "InventoryType") in ("Substance", "Product")
    if not ok:
        raise EditError("That storage file is damaged or incomplete.")
    return Entry(kind, name, base, entry, item, where)


def egg_out(root: dict, asset: api.Asset, label: str, base: int) -> tuple[bytes, Edit]:
    """The egg ``asset`` taken out of the decoded save ``root`` to park it, with every item
    of it (an egg is its record and its item, so both go: a pair out of its save leaves no
    item naming nothing and no egg holding its slot); its slot emptied as the game empties
    one: the save's own empty egg slot, else the game's default record (the companion clear,
    ``likely`` for an egg). (its file's bytes, the edit). Refused, saying why, for one with no
    item, or an item where Savecraft does not reach."""
    from . import inventory_edits as ie
    from .companions import EMPTY_PET
    now, entry, held = copies._egg_parts(root, asset)
    at = now.where[:-2]
    node = copies._node(root, at)
    game = copies._node(root, at[:-1]) if len(at) > 1 else root
    if copies.egg_count(game, node, now.index + 1) != len(held):
        raise EditError("An item of this egg is also where Savecraft does not reach (an egg "
                        "sequencer or a refiner, perhaps): take it out there in the game "
                        "first, then park the egg.")
    blank = copies._empty_egg(node)
    if blank is None or set(blank) != set(entry):
        blank = copies.shaped(json.loads(api.dumps_named(EMPTY_PET)), entry)
    item = copies._node(root, tuple(held[0][0].where) + ("Slots", held[0][1].number))
    # the later place of each list first: a removal moves the later ones up
    gone = sorted(held, key=lambda p: (str(p[0].where), -p[1].number))
    changes = [api.Remove(tuple(inv.where) + ("Slots", s.number)) for inv, s in gone]
    changes.append(api.Replace(now.where, api.dumps(blank)))
    edit = ie.mirrored(root, Edit(f"park {label} in storage", tuple(changes)))
    return entry_bytes("egg", now.name or "", base, entry, item,
                       {"context": now.context}), edit


def stack_out(root: dict, ref, label: str, base: int) -> tuple[bytes, Edit]:
    """The stack ``ref`` (inventory_edits.SlotRef) taken out of its inventory of the decoded
    save ``root`` to park it: its slot as the save holds it,
    and which inventory it was in. (its file's bytes, the edit). Refused, saying why, for an
    egg's item (it goes with its egg), a technology (installed where it is) and a damaged
    slot's marker."""
    from . import inventory_edits as ie
    inv, slot = ie._slot(root, ref)
    if ie.placeholder(slot):
        raise EditError("That slot is damaged: there is no stack in it to park.")
    if ie._egg(slot):
        raise EditError("An egg's item goes with its egg: park the egg itself (on the Assets "
                        "page or the Eggs/Companions page).")
    if slot.kind not in ("Substance", "Product"):
        raise EditError("A technology is installed where it is: only a substance or a product "
                        "is parked on its own.")
    node = ie._node(root, ie._where_slot(inv, slot))
    where = {"context": inv.context, "owner": inv.owner, "field": inv.field,
             "inventory": ie._name(inv, root)}
    edit = ie.mirrored(root, Edit(f"park {label} in storage",
                                  (api.Remove(ie._where_slot(inv, slot)),)))
    return entry_bytes("stack", label.strip("'"), base, node, None, where), edit


def stack_room(target: dict, entry: Entry, where: tuple, data=None) -> str:
    """Why the parked stack ``entry`` does not go into the inventory at ``where`` of ``target``
    ("" when it does, whole)."""
    try:
        stack_in(target, entry, where, data)
    except EditError as exc:
        return str(exc)
    return ""


def stack_in(target: dict, entry: Entry, where: tuple, data=None) -> Edit:
    """The edit that puts the parked stack ``entry`` back into the inventory at ``where`` of
    the decoded save ``target``, as the game adds what it picks up (merging into an existing
    stack when the game would): onto the stacks of the same item there
    first, each up to its limit, the rest into its free slots, each up to the limit there.
    Refused, saying why, when it does not fit whole, or the game would not put it there."""
    import copy as _copy
    from types import SimpleNamespace

    from . import inventory_edits as ie
    inv = ie.inventory(target, where)
    node = entry.entry
    item = str(api.get(node, "Id") or "").lstrip("^")
    kind = api.get(node, "Type", "InventoryType")
    amount = api.get(node, "Amount")
    if ie.tech_only(inv):
        raise EditError(f"{ie._name(inv, target)} holds technology only.")
    ie._accepts(inv, kind)
    ie._fits(inv, SimpleNamespace(item=item, kind=kind), data)
    most = ie.known_max(target, inv, item, kind, data)
    if most is None and _whole(api.get(node, "MaxAmount")) and api.get(node, "MaxAmount") > 0:
        most = api.get(node, "MaxAmount")       # what its own stack held as its limit
    if most is None:
        raise EditError("Savecraft does not know how many of this fit in a stack there.")
    left, changes = amount, []
    for s in sorted(inv.slots, key=lambda s: (s.y, s.x)):
        if left <= 0:
            break
        if s.item != item or s.kind != kind or ie.placeholder(s) or not _whole(s.amount) \
                or not _whole(s.max_amount) or s.amount >= s.max_amount:
            continue
        take = min(left, s.max_amount - s.amount)
        changes.append(ie._set(target, ie._where_slot(inv, s), "Amount", s.amount + take))
        left -= take
    free = ie.free_slots(inv)
    for k, (x, y) in enumerate(free):
        if left <= 0:
            break
        n = min(left, most)
        raw = _copy.deepcopy(node)
        raw.update(json.loads(api.dumps_named({"Amount": n, "MaxAmount": most,
                                               "Index": {"X": x, "Y": y}})))
        changes.append(api.Insert(tuple(inv.where) + ("Slots",), len(inv.slots) + k,
                                  api.dumps(raw)))
        left -= n
    if left > 0:
        raise EditError(f"{ie._name(inv, target)} has room for {amount - left:,} of the "
                        f"{amount:,}: make room there, or choose another inventory.")
    return ie.mirrored(target, Edit(f"fetch '{entry.name}' back from storage, to "
                                    f"{ie._name(inv, target)}", tuple(changes)))


# --- the storage save of before (read once, for the offer to move what it holds) -------------

def key_of(place: Place) -> str:
    """The settings' name for the save ``place`` loads (the storage save's of before, the
    Inventories page's last)."""
    return f"{place.folder}|{place.slot}"


def place_of(places: Iterable[Place], key: str) -> Place | None:
    """The live save ``key`` names among ``places`` (of a platform Savecraft changes); None
    when there is none."""
    if not key:
        return None
    return next((p for p in places if changed_place(p) and key_of(p) == key), None)


def parked(copies_: Iterable, place: Place | None) -> list:
    """What the storage save of before, at ``place``, holds that storage keeps now: its ships,
    corvettes, multi-tools, squadron pilots, companions and frigates, not the one in use."""
    if place is None:
        return []
    return [c for c in copies_ if c.place == place and c.asset.kind in PARKABLE
            and not c.asset.current and getattr(c, "load", "") != "other"]
