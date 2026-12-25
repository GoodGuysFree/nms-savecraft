"""Everything the window shows, read in one go on a worker thread: the live saves, what they
hold and own, the vault's earlier states, and the game's names. No Tk here."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from nms_save_vault.core import api

from .. import assets, gamedata, items, marks, present, saveindex, writer
from ..config import Settings

#: The order the stores' saves are listed in.
_STORES = ("steam", "gog", "xbox")

log = logging.getLogger(__name__)


#: What a save's expedition adds to its name where it is shown as a save of its own.
EXPEDITION_SIDE = " - Expedition"
#: The mark after a save's game version where a list to pick a save from shows it
#: ("with a red X (too old: before 7.00) or a green
#: check (supported)"): "No colour, marks only".
SUPPORTED_MARK = "\u2713"
TOO_OLD_MARK = "\u2717"


def version_mark(base_version: int | None) -> str:
    """A save version's mark: :data:`TOO_OLD_MARK` before 7.00 (the oldest release Savecraft
    changes saves of, writer.RELEASES), else :data:`SUPPORTED_MARK`; "" when not known."""
    if not base_version:
        return ""
    return TOO_OLD_MARK if base_version < min(writer.RELEASES) else SUPPORTED_MARK


@dataclass(frozen=True)
class SaveRow:
    """One live save as the Saves page lists it."""

    place: saveindex.Place
    name: str
    mode: str                           # Normal, Permadeath, ... as the meta gives it
    play_time: int                      # seconds
    saved_at: int                       # unix seconds
    base_version: int | None
    release: str                        # the game release that writes this version, "" unknown
    readable: bool
    # the parts its bases count against the game's construction limit, in the context the
    # game loads (construction.totals); None: not known
    parts: int | None = None
    # those parts by kind (construction.split ids; need 50: a workshop draft stands out)
    parts_by: dict | None = None
    # where its player is (goto.where_now: the Current location column)
    player: dict | None = None
    # whether the game it loads has unlocked purple systems (saveindex.purple_of);
    # None: not known
    purple: bool | None = None


@dataclass(frozen=True)
class Snapshot:
    live: saveindex.Live
    index: assets.AssetIndex
    found: items.Found
    saves: tuple[SaveRow, ...]
    data: gamedata.GameData | None
    data_note: str                      # which game data is in use, or why there is none
    accounts: dict = None               # folder -> its number, where a platform has several
    change_states: dict | None = None   # each past change's state, by op id (writer.read_states)
    # which state of each save with changes held it shows (held.Held.stamp; F1); None: unknown
    held_stamp: dict | None = None

    def save_label(self, place: saveindex.Place, name: str, context: str = "") -> str:
        """"Main  [S3]"; "Main  [S2.3]" for the second of two Steam accounts
        (2026-11-16: the short code NMS Save Vault shows, in brackets). Never a folder name:
        it holds the platform account id. A save's expedition (``context`` "expedition") is
        shown as a save of its own: "Main - Expedition  [S3]"."""
        side = EXPEDITION_SIDE if context == "expedition" else ""
        return f"{name or 'unnamed save'}{side}  [{self.place_code(place)}]"

    def game_release(self, base_version: int | None) -> str:
        """A save version's game release in a few characters ("7.16"), as a list to pick a save
        from shows it: the game data's ``rules.save_versions``, else the releases Savecraft
        knows, "newer than 7.16" past them, "before 7.00" before them; "" when not known."""
        return release_words(base_version, self.data)

    def picker_label(self, place: saveindex.Place, name: str, base_version: int | None,
                     context: str = "") -> str:
        """A save as a list to pick a save from shows it: its name and code, then its game
        release and its mark, "Main  [S3]  7.16 \u2713", "Old  [S4]  before 7.00 \u2717"
        ("In the name of the save-file, let's add the
        version"). The same save always gets the same words: lists look a save up by them."""
        label = self.save_label(place, name, context)
        release = self.game_release(base_version)
        mark = version_mark(base_version)
        return f"{label}  {release} {mark}".rstrip() if release else label

    def picker_label_of(self, s, context: str = "") -> str:
        """:meth:`picker_label` of the live save ``s``."""
        info = getattr(s.member, "info", None)
        return self.picker_label(s.place, s.member.save_name,
                                 getattr(info, "base_version", None), context)

    def has_expedition(self, place: saveindex.Place) -> bool:
        """Whether the live save at ``place`` has an expedition."""
        return any(s.place == place and "expedition" in (s.facts.galaxy or ())
                   for s in self.live.saves)

    def games_of(self, place: saveindex.Place) -> set:
        """The games ("base", "expedition") the live save at ``place`` has: no "base" for a
        save with only an expedition (a new game started on one); empty when not known."""
        s = next((s for s in self.live.saves if s.place == place), None)
        return set(s.facts.galaxy or ()) if s is not None else set()

    def place_code(self, place: saveindex.Place) -> str:
        """The save's short code: "S3", "S2.3" with several accounts of its platform."""
        return present.place_code(place, (self.accounts or {}).get(place.folder))

    def mark_of(self, copy):
        """The mark of an asset ``copy`` (S46): of the save its slot loads, or of the
        slot's other save (``copy.load`` "other")."""
        if getattr(copy, "load", "") != "other":
            return self.mark(copy.place, copy.asset.context)
        held = next((s for s in self.live.others if s.place == copy.place
                     and s.place.member == copy.place.member), None)
        if held is None:
            return None
        return marks.other(copy.asset.context, held.facts.active,
                           "expedition" in held.facts.galaxy, held.place.member)

    def mark(self, place: saveindex.Place, context: str):
        """Where something in ``context`` of the live save at ``place`` is and
        whether the game loads it (S46, :func:`marks.live`); None: it loads as it is."""
        held = next((s for s in self.live.saves if s.place == place), None)
        if held is None:
            return None
        return marks.live(context, held.facts.active,
                          "expedition" in held.facts.galaxy, held.place.member)

    def active_contexts(self) -> dict:
        """Each live save's place -> the context the game loads ("base" or "expedition")."""
        return {s.place: s.facts.active for s in self.live.saves if s.facts.active}


def account_numbers(places) -> dict:
    """Live folder -> its number among its platform's folders, for platforms with more than
    one (two Steam accounts; Steam and GOG are two platforms, as NMS Save Vault counts)."""
    by_platform: dict = {}
    for place in places:
        by_platform.setdefault(present.platform_key(place), set()).add(place.folder)
    out = {}
    for folders in by_platform.values():
        if len(folders) > 1:
            out.update({folder: n for n, folder in enumerate(sorted(folders, key=str), 1)})
    return out


def game_data(settings: Settings) -> tuple[gamedata.GameData | None, str]:
    """The newest game-data set (names hardly change between builds), and a note for the
    status bar."""
    root = settings.game_data_dir()
    if root is None:
        return None, "no game data came with Savecraft: items show by their ids"
    try:
        known = gamedata.sets(root)
        if not known:
            return None, "the game-data folder holds no data set"
        newest = known[-1]
        return gamedata.GameData(root, newest.build), f"game data {newest.release}"
    except gamedata.GameDataError as exc:
        return None, str(exc)
    except (OSError, ValueError, KeyError, TypeError) as exc:   # never the end of a read
        return None, f"the game data cannot be used ({type(exc).__name__})"


def release_words(base_version: int | None, data=None) -> str:
    """A save version's game release in a few characters ("7.16"), the same words on every
    page (report 0.1.3.t1 RS1): the game data's ``rules.save_versions``, else the releases
    Savecraft knows, "newer than 7.16" past them, "before 7.00" before them; "" when not
    known."""
    if not base_version:
        return ""
    row = None
    if data is not None:
        try:
            row = (data.table("rules.save_versions") or {}).get(str(base_version))
        except Exception:  # noqa: BLE001 - older game data: no such table
            row = None
    if isinstance(row, dict) and row.get("release"):
        return str(row["release"])
    if base_version in writer.RELEASES:
        return writer.RELEASES[base_version]
    if base_version > max(writer.RELEASES):
        return f"newer than {writer.SUPPORTED}"
    if base_version < min(writer.RELEASES):
        return f"before {writer.RELEASES[min(writer.RELEASES)]}"
    return f"version {base_version}"


_NEWEST: dict = {}


def _newest_data(root: Path, build: str):
    """The newest set's game data, kept per root and build (one per read, not per save)."""
    key = (str(root), build)
    if key not in _NEWEST:
        _NEWEST.clear()
        try:
            _NEWEST[key] = gamedata.GameData(root, build)
        except (gamedata.GameDataError, OSError):
            _NEWEST[key] = None
    return _NEWEST[key]


def known_sets(root: Path | None) -> list:
    """The game data's sets that know their save versions, read once for a whole list of saves
    (:func:`release_of` per save read them all again)."""
    if root is None:
        return []
    try:
        return [s for s in gamedata.sets(root) if s.base_versions]
    except gamedata.GameDataError:
        return []


def release_of(root: Path | None, base: int | None, known: list | None = None) -> str:
    """The game release that writes save version ``base``, in the words every page uses
    (:func:`release_words`, from the newest set's ``rules.save_versions``); without that table
    as the sets know it: "7.13", "before 7.03" or "after 7.13"; "" when there is no data or no
    version."""
    if root is None or not base:
        return ""
    if known is None:
        known = known_sets(root)
    newest = _newest_data(root, known[-1].build) if known else None
    if newest is not None:
        try:
            has_table = bool(newest.table("rules.save_versions"))
        except Exception:  # noqa: BLE001 - older game data: no such table
            has_table = False
        if has_table:
            return release_words(base, newest)
    exact = [s for s in known if base in s.base_versions]
    if exact:
        return exact[-1].release
    if known and base < min(min(s.base_versions) for s in known):
        return f"before {known[0].release}"
    if known and base > max(max(s.base_versions) for s in known):
        return f"after {known[-1].release}"
    return f"version {base}" if known else ""


def load(settings: Settings, cache_dir: Path | None, *, folders: list[Path] | None = None,
         vault_root: Path | None = None, history: bool = True,
         progress: Callable[[str], None] | None = None, held: dict | None = None,
         earlier: Snapshot | None = None, since: assets.AssetIndex | None = None) -> Snapshot:
    """Read everything; ``progress(text)`` reports what is being read. ``held``: the saves
    with changes held, as (facts, name) by place (:meth:`held.Held.overlay`): shown so.
    ``earlier``: the last read, when only changes held moved since (a held change writes
    nothing): its vault history and past changes are kept, not read again (seconds on a real
    vault). ``since``: the last read's index, for any other read: only the
    vault versions it had not read are read (after Apply, all were)."""
    say = progress or (lambda _text: None)
    say("reading the saves")
    live = saveindex.read_live(folders, cache_dir=cache_dir, held=held)
    found = items.all_stacks(live=live)

    def versions(done: int, total: int) -> None:
        say(f"reading the vault's history: {done} of {total} versions")

    keep = earlier is not None and history and earlier.index.vault == assets.VAULT_READ
    index = assets.scan(live=live, cache_dir=cache_dir, vault_root=vault_root,
                        history=history and not keep, progress=versions,
                        since=None if keep else since)
    if keep:
        index = replace(index, vault=earlier.index.vault, _states=earlier.index._states,
                        systems=earlier.index.systems, _seen=earlier.index._seen)
    data, note = game_data(settings)
    root = settings.game_data_dir()
    rows = []
    unreadable = set(live.unreadable)
    members = {s.place: s.member for s in live.saves}
    for place, member in saveindex.live_members(folders) if unreadable else ():
        members.setdefault(place, member)
    facts = {s.place: s.facts for s in live.saves}
    with_versions = known_sets(root)    # once for every save, not once per save
    for place, member in members.items():
        info = member.info
        base = info.base_version if info is not None else None
        release = release_of(root, base, with_versions)
        known = facts.get(place)
        totals = known.parts if known is not None else None
        parts = totals.get(known.active or "base") if totals else None
        kinds = known.parts_by if known is not None else None
        parts_by = kinds.get(known.active or "base") if kinds else None
        purple = known.purple if known is not None else None
        rows.append(SaveRow(place, member.save_name, info.difficulty_label if info else "",
                            info.total_play_time if info else 0, member.effective_timestamp,
                            base, release, place not in unreadable, parts, parts_by,
                            known.player if known is not None else None,
                            purple.get(known.active or "base") if purple else None))
    # by store: Steam, then GOG (Steam's format, a store of its own), then Xbox
    rows.sort(key=lambda r: (_STORES.index(present.platform_key(r.place))
                             if present.platform_key(r.place) in _STORES else len(_STORES),
                             str(r.place.folder), r.place.slot))
    accounts = account_numbers([r.place for r in rows])
    if earlier is not None:
        states = earlier.change_states
    else:
        say("reading the past changes")
        states = writer.read_states(writer.changes(vault_root), vault_root, folders)
    return Snapshot(live, index, found, tuple(rows), data, note, accounts, states)


def stamp(folders: list[Path] | None = None, vault_root: Path | None = None) -> tuple:
    """Moves when a live save or the vault changes: the window then reads again."""
    try:
        vault = api.vault_stamp(vault_root)
    except (OSError, ValueError):
        vault = ()
    return saveindex.live_stamp(folders), vault
