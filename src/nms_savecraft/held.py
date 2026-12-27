"""Changes held until the user applies them all.

Savecraft holds every change instead of writing it: one list across every save, newest last.
Undo takes back the newest held change, one at a time; **Apply All Changes** writes them all;
quitting with changes held asks first. Nothing is written in between, so the saves stay as
they were at the last apply (or when Savecraft read them first).

A held change is made at once to an in-memory copy of each save it touches. The core makes
it and proves it as a write would (``api.edit_text``), and the window shows those copies.
Applying writes every touched save as one operation: each save's changes in the order they
were made (``api.Steps``), tied to the version they were made from, so one undo in the list
of applied changes puts all of it back (:mod:`writer`).

A save that changed on disk since its changes were made (the game saved it) cannot take
them: :meth:`Held.drop` takes them out, with every later change that touched one of the
same saves, since each was made from what the ones before it left, and every later change
made from one of them as held (a copy out of it). No Tk here.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from nms_save_vault.core import api

from .edits import EditError
from .saveindex import Facts, Place, root_facts, slot_facts

Mark = tuple                            # a readable path in one save: what a change touched


@dataclass(frozen=True)
class Change:
    """One held change: what it does, and each save it changes with its edits, in the order
    they are written (a move: the save that receives first)."""

    what: str
    parts: tuple[tuple[Place, tuple], ...]
    marks: tuple[tuple[Place, Mark], ...] = ()      # what it touched, for the window's dots
    reads: frozenset = frozenset()      # saves it was made from as held, and does not change
    carries: tuple | None = None        # a move's asset, by its content: where it starts and ends
    # the window's rows of what it takes out (assets.Copy, as shown before it): struck through
    # until it is applied
    gone: tuple = ()
    # an unlock for a whole account, not a save's change (a pending change with Undo): (its
    # save folder, ((account list, id), ...), the rewards' names); such a change has no parts
    unlock: tuple | None = None
    # an in-play unlock in a save: (its place, the ids it adds), for the dots
    learns: tuple | None = None
    # what a save forgets: (its place, the ids it takes out), for the dots
    forgets: tuple | None = None
    # each list it set anew whole, its elements kept in another order (a multi-tool that left,
    # the others closed up: multitools.py): (place, its path, each old element's new place or
    # None), so the marks of the changes before it follow them
    renumbers: tuple = ()
    # what it puts into the vault's storage or takes out of it when it is applied
    # (storage.Park, storage.Fetch): nothing before then, so
    # an undo or a discard leaves no file and loses no asset
    stores: tuple = ()

    @property
    def places(self) -> tuple[Place, ...]:
        return tuple(place for place, _edits in self.parts)


@dataclass
class Base:
    """A save as Savecraft read it before its first held change."""

    member: api.MemberView              # the version every held change to it was made from
    data: bytes
    stat: tuple[int, int] = (0, 0)      # its data file's size and time then
    _text: bytes | None = field(default=None, repr=False, compare=False)

    @property
    def sha(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def text(self) -> bytes:
        """Its JSON text (decompressed once). Raises ``api.EditRefused`` for an old container."""
        if self._text is None:
            self._text = api.save_text(self.data)
        return self._text


def read_base(member: api.MemberView) -> Base:
    """The save ``member`` as it is on disk now. Raises ``OSError``."""
    path = Path(member.data_path)
    st = os.stat(path)
    return Base(member, path.read_bytes(), (st.st_size, st.st_mtime_ns))


Shown = tuple                           # (Facts, the save's name): what the window shows of it


def shown_of(text: bytes) -> Shown:
    return _shown(api.parse_text(text))


def _shown(root: dict, inventories=None) -> Shown:
    name = api.get(root, "CommonStateData", "SaveName")
    return root_facts(root, inventories), name if isinstance(name, str) else ""


#: How long each step of making a change takes, in timings.log (gui.timing keeps the file).
timing = logging.getLogger("nms_savecraft.timing")
#: The lists of an inventory's slots themselves: a change inside these alone changes what the
#: window shows of the save in its stacks only (saveindex.slot_facts).
_SLOT_LISTS = ("Slots", "ValidSlotIndices", "SpecialSlots")


def _path(edit) -> tuple:
    """Where ``edit`` changes the save: a member added, by its own name."""
    where = tuple(edit.where)
    return where + (edit.name,) if isinstance(edit, api.AddMember) else where


def _slots_only(edits: Iterable) -> bool:
    """Whether every edit of ``edits`` is inside an inventory's slot lists (a list added, such
    as a damaged slot's SpecialSlots, too), and none in an exocraft's (its state reads its
    slots: exocraft.states)."""
    edits = tuple(edits)
    for edit in edits:
        where = _path(edit)
        at = next((i for i, step in enumerate(where) if step in _SLOT_LISTS), None)
        if at is None or at == 0 or "VehicleOwnership" in where[:at]:
            return False
    return bool(edits)


def _egg_ids(node: object) -> bool:
    """Whether an egg's item (``^EGG<n>``) is anywhere in ``node`` (a slot, or a list of them)."""
    todo = [node]
    while todo:
        here = todo.pop()
        if isinstance(here, dict):
            if any(isinstance(v, str) and v.startswith("^EGG") for v in here.values()):
                return True
            todo.extend(v for v in here.values() if isinstance(v, (dict, list)))
        elif isinstance(here, list):
            todo.extend(v for v in here if isinstance(v, (dict, list)))
    return False


def _eggs_in(edits: Iterable, before: dict | None, after: dict) -> bool:
    """Whether an egg's item is in a slot ``edits`` change, as it was or as it is (with the
    save before it unknown: yes, to be sure); the egg check is made again then."""
    if before is None:
        return True
    for edit in edits:
        where = _path(edit)
        if b"EGG" in (getattr(edit, "raw", b"") or b""):
            return True
        at = next(i for i, step in enumerate(where) if step in _SLOT_LISTS)
        slot = where[:at + 2]               # the slot itself (or the whole list)
        for root in (before, after):
            if _egg_ids(_node_at(root, slot)):
                return True
    return False


def _node_at(root: dict, where: tuple):
    node = root
    for step in where:
        try:
            node = node[step] if isinstance(node, list) else api.get(node, step)
        except (IndexError, TypeError):
            return None
        if node is None:
            return None
    return node


#: The tests turn this on: a save shared by :meth:`Held.shared_root` that a reader changed
#: fails at the next look, so no reader that changes what it is given gets one.
CHECK_SHARED = False


def _check_text(root: dict) -> str:
    return json.dumps(root, sort_keys=True)


CELL = "cell"                           # a mark of one inventory cell: (CELL, *its where, x, y)
GONE = "gone"                           # a mark of what a change took out: (GONE, *its where)
_GRIDS = ("Slots", "ValidSlotIndices")
#: An inventory's lists of its slots themselves, set whole by an edit of the slots
_WHOLE = ("ValidSlotIndices", "SpecialSlots")


def _cells(edits: Iterable, before: dict | None, after: dict,
           inventories=api.inventories_of) -> Iterable[Mark]:
    """The inventory cells an edit list touches, by position: a stack changed, put in or
    taken out (found in the save as it was built from), a cell opened. ``inventories``: a
    root's inventories, found once for every use (responsiveness, 2026-11-23)."""
    # a stack taken out is found where it was, as any other: its cell is a place
    edits = tuple(edits)
    marks = list(_marks(edits))
    paths = [m[1:] if m[:1] == (GONE,) else m for m in marks]
    # ... in the save before only, and a stack put in in the save after only: the stacks after
    # it in the list moved a place, their cells did not (two red dots used to
    # appear where only one should)
    gone = {m[1:] for m in marks if m[:1] == (GONE,)}
    put = {_put_at(e, edits) for e in edits if isinstance(e, api.Insert)}
    looked = {id(before): [p for p in paths if p not in put],
              id(after): [p for p in paths if p not in gone]}
    if not any(g in m for m in paths for g in _GRIDS + _WHOLE):
        return
    # the slots themselves set anew (opened, damaged, repaired, supercharged): the cells that
    # differ after (Damage a slot used to place no red dot)
    whole = {m[:-1] for m in paths if m and m[0] != GONE and m[-1] in _WHOLE}
    if whole and before is not None:
        was = {tuple(inv.where): inv for inv in inventories(before)}
        for inv in inventories(after):
            where = tuple(inv.where)
            old = was.get(where)
            if where not in whole or old is None:
                continue
            for x, y in sorted(set(old.valid) ^ set(inv.valid)):
                yield (CELL, *where, x, y)
            special = {(s.x, s.y, s.kind) for s in old.special} ^ {
                (s.x, s.y, s.kind) for s in inv.special}
            for x, y in sorted({(x, y) for x, y, _k in special}):
                yield (CELL, *where, x, y)
    for root in (r for r in (before, after) if r is not None):
        for inv in inventories(root):
            where, n = tuple(inv.where), len(inv.where)
            for m in looked[id(root)]:
                if m[:n] != where or len(m) <= n + 1 or m[n] not in _GRIDS \
                        or not isinstance(m[n + 1], int):
                    continue
                if m[n] == "Slots":
                    slot = next((s for s in inv.slots if s.number == m[n + 1]), None)
                    if slot is not None and slot.x is not None:
                        yield (CELL, *where, slot.x, slot.y)
                else:
                    node = _node(root, where + ("ValidSlotIndices", m[n + 1]))
                    x = api.get(node, "X") if isinstance(node, dict) else None
                    y = api.get(node, "Y") if isinstance(node, dict) else None
                    if isinstance(x, int) and isinstance(y, int):
                        yield (CELL, *where, x, y)


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        if isinstance(step, int):
            items = node if isinstance(node, list) else []
            node = items[step] if 0 <= step < len(items) else None
        else:
            node = api.get(node, step) if isinstance(node, dict) else None
        if node is None:
            return None
    return node


@dataclass
class _Save:
    base: Base
    texts: list[bytes]                  # its JSON text before any held change, then after each
    shown: dict[int, Shown] = field(default_factory=dict)      # by len(texts)
    # each text's number, never given twice (0: as read), so a read of the window can say
    # which state of the save it showed (:meth:`Held.since`)
    states: list[int] = field(default_factory=lambda: [0])


@dataclass(frozen=True)
class Made:
    """A change made in memory, not held yet (:meth:`Held.hold` holds it)."""

    change: Change
    texts: dict[Place, bytes]           # each save's text with it made
    fresh: dict[Place, Base]            # saves it is the first held change of
    shown: dict[Place, Shown]
    # each save as the change was made from, and parsed after it: shared, never to be changed
    # (the checks before it is held read them instead of parsing the save again)
    befores: dict[Place, dict] = field(default_factory=dict)
    roots: dict[Place, dict] = field(default_factory=dict)


class Held:
    def __init__(self) -> None:
        self._saves: dict[Place, _Save] = {}
        self.changes: list[Change] = []
        self._states = 0                # the last number given to a save's state
        # the save last held, parsed: (its text, the parse, its check text when CHECK_SHARED);
        # one only: a big save parsed is some 150 MB (responsiveness, 2026-11-23)
        self._parsed: tuple[bytes, dict, str | None] | None = None

    def __len__(self) -> int:
        return len(self.changes)

    def __bool__(self) -> bool:
        return bool(self.changes)

    # --- what is held ---------------------------------------------------------------------

    def places(self) -> list[Place]:
        """Every save with a change held, in the order the changes first touched them."""
        out: list[Place] = []
        for change in self.changes:
            out += [p for p in change.places if p not in out]
        return out

    def changed_places(self) -> list[Place]:
        """The saves whose held changes add up to a change (some cancel out: 5, 900, 5)."""
        return [p for p in self.places() if self._saves[p].texts[-1] != self._saves[p].texts[0]]

    def write_order(self) -> list[Place]:
        """:meth:`changed_places` in the order to write them: a save that gives something
        away (the source of a move) after every save it gives to, so a write that dies
        part-way leaves a copy in both saves, never in neither. Moves held each way between
        saves have no such order; :meth:`make` refuses the one that would close the
        circle."""
        order = _write_order(self.changes, self.changed_places(), self.places())
        if order is None:
            raise EditError("The moves waiting go both ways between saves: no order of the "
                            "writes keeps every asset safe. Take one back.")
        return order

    def holds(self, place: Place) -> bool:
        return place in self._saves

    def base(self, place: Place) -> Base | None:
        save = self._saves.get(place)
        return None if save is None else save.base

    def text(self, place: Place) -> bytes | None:
        save = self._saves.get(place)
        return None if save is None else save.texts[-1]

    def root(self, place: Place) -> dict | None:
        """The save at ``place`` with its held changes made (a fresh copy every time: a
        caller may change it); None when nothing is held for it."""
        text = self.text(place)
        return None if text is None else api.parse_text(text)

    def shared_root(self, place: Place) -> dict | None:
        """The save at ``place`` with its held changes made, parsed once and SHARED: only
        for a reader that changes nothing in it (a change's build, the checks before it is
        held, the Inventories page); else :meth:`root`. None when nothing is held for it
        (for responsiveness: a drag used to parse the whole save up to six times)."""
        text = self.text(place)
        if text is None:
            return None
        kept = self._parsed
        if kept is not None and kept[0] is text:
            if kept[2] is not None and _check_text(kept[1]) != kept[2]:
                raise AssertionError("a shared save was changed by one of its readers")
            return kept[1]
        root = api.parse_text(text)
        self._keep_parsed(text, root)
        return root

    def _keep_parsed(self, text: bytes, root: dict) -> None:
        self._parsed = (text, root, _check_text(root) if CHECK_SHARED else None)

    def shown(self, place: Place) -> Shown | None:
        """What the window shows of a save with changes held: its facts and its name."""
        save = self._saves.get(place)
        if save is None:
            return None
        n = len(save.texts)
        if n not in save.shown:
            save.shown[n] = shown_of(save.texts[-1])
        return save.shown[n]

    def overlay(self) -> dict[Place, Shown]:
        """Every save with changes held, as the window shows it."""
        return {place: self.shown(place) for place in self._saves}

    def facts(self, place: Place) -> Facts | None:
        shown = self.shown(place)
        return None if shown is None else shown[0]

    def save_name(self, place: Place) -> str | None:
        shown = self.shown(place)
        return None if shown is None else shown[1]

    def stamp(self) -> dict[Place, int]:
        """Which state of each save with changes held this is (a save not in it: as read),
        for :meth:`since`: a read of the window keeps the stamp of what it showed."""
        return {place: save.states[-1] for place, save in self._saves.items()}

    def since(self, place: Place, stamp: dict) -> list[tuple] | None:
        """The batches held for ``place`` since the state ``stamp`` (:meth:`stamp`) names, in
        the order they were made; None when that state is held no more (taken back since)."""
        state = stamp.get(place, 0)
        save = self._saves.get(place)
        if save is None:
            return [] if state == 0 else None
        if state not in save.states:
            return None
        return list(self.batches(place))[save.states.index(state):]

    def batches(self, place: Place) -> api.Steps:
        """The held changes of ``place``, one batch each, in the order they were made."""
        return api.Steps([edits for change in self.changes
                          for p, edits in change.parts if p == place])

    def gone(self) -> list[tuple[object, bool, str, tuple | None, tuple]]:
        """What the held changes take out, as the window showed it: (its row, made by the
        newest change, what that change does, where it stood in its save as the save is
        now: the place of what now follows it there, None when what held it was taken out
        too; and where it stood before every held change, for the order of rows taken out
        at one place), oldest change first. A row is shown where it stood. Worked out once
        per set of held changes, not at every drawing (GGF 2026-12-24)."""
        return self._worked_out("gone", self._gone)

    def _worked_out(self, what: str, work):
        key = (what, tuple(id(c) for c in self.changes))
        memo = self.__dict__.setdefault("_memo", {})
        if key not in memo:
            for old in [k for k in memo if k[0] == what]:
                del memo[old]
            memo[key] = work()
        return memo[key]

    def _gone(self) -> list:
        last = len(self.changes) - 1
        out = []
        for k, change in enumerate(self.changes):
            for row in change.gone:
                path = first = tuple(row.asset.where)
                for later in self.changes[k + 1:]:
                    for p, edits in later.parts:
                        if p == row.place and path is not None:
                            path = _gap_shifted(path, edits)
                for earlier in reversed(self.changes[:k]):
                    for p, edits in earlier.parts:
                        if p == row.place:
                            first = _unshifted(first, edits)
                out.append((row, k == last, change.what, path, first))
        return out

    def marks(self) -> tuple[set, set]:
        """(what the newest change touched, what the older ones touched), as (place, path).
        A path names a place in a list as its change saw it; a later change that took an
        element out before it, or put one in, moves it, as one that set the list
        anew in another order. Worked out once per set of held changes."""
        return self._worked_out("marks", self._marks)

    def _marks(self) -> tuple[set, set]:
        if not self.changes:
            return set(), set()
        shown = []
        for k, change in enumerate(self.changes):
            marks = set()
            for place, path in change.marks:
                for later in self.changes[k + 1:]:
                    for p, where, order in later.renumbers:
                        if p == place and path is not None:
                            path = _renumbered(path, where, order)
                    for p, edits in later.parts:
                        if p == place and path is not None:
                            path = _shifted(path, edits)
                if path is not None:
                    marks.add((place, path))
            shown.append(marks)
        newest = shown[-1]
        older = set().union(*shown[:-1]) - newest
        return newest, older

    # --- holding --------------------------------------------------------------------------

    def make(self, what: str, parts: Sequence[tuple[Place, Iterable]], *,
             fresh: dict[Place, Base] | None = None, marks: Iterable[tuple[Place, Mark]] = (),
             facts: bool = True, roots: dict[Place, dict] | None = None,
             reads: Iterable[Place] = (), carries: tuple | None = None,
             stores: tuple = ()) -> Made:
        """Make a change in memory: each part's edits on its save as held now (or as read,
        ``fresh``, for a save with nothing held). Nothing is held yet. ``roots``: each save as
        the change was built from, so a stack it took out is marked where it was. ``reads``:
        other saves it was built from (a copy's source); one with changes held ties it to
        them (:meth:`drop`). Raises :class:`EditError` for a change that cannot be made
        exactly or changes nothing, and for a move back the other way from one held."""
        began = time.perf_counter()
        fresh = dict(fresh or {})
        texts: dict[Place, bytes] = {}
        before: dict[Place, bytes] = {}
        made_parts: dict[Place, tuple] = {}     # the parts the proof parsed (api.edit_text_parts)
        rows = []
        for place, edits in parts:
            edits = tuple(edits)
            if place in texts:
                raise EditError("A change names one save twice.")
            if place in self._saves:
                fresh.pop(place, None)
                before[place] = self._saves[place].texts[-1]
            elif place in fresh:
                before[place] = fresh[place].text()
            else:
                raise EditError("That save was not read before the change was made.")
            try:
                texts[place], made_parts[place] = api.edit_text_parts(before[place], edits)
            except (api.PatchRefused, TypeError) as exc:
                raise EditError(f"That change cannot be made exactly: {exc}") from None
            rows.append((place, edits))
        if all(texts[p] == before[p] for p in texts):
            raise EditError("That changes nothing.")
        if len(rows) > 1:
            # only the saves that change in the end are written (an asset parked and fetched
            # back leaves its storage save as it was)
            every = list(dict.fromkeys([*self.places(), *(p for p, _e in rows)]))
            places = [p for p in every if texts.get(p, self.text(p)) != (
                self._saves[p].texts[0] if p in self._saves else fresh[p].text())]
            if _write_order([*self.changes, Change(what, tuple(rows), carries=carries)],
                            places, every) is None:
                raise EditError("A move the other way between these saves is waiting. Apply "
                                "the changes waiting first, then make this one.")
        steps = {"apply": time.perf_counter() - began}
        touched = [(p, m) for p, edits in rows for m in _marks(edits)]
        shown, afters = {}, {}
        found: dict[int, list] = {}

        def inventories(root: dict) -> list:          # each root's, found once
            if id(root) not in found:
                found[id(root)] = api.inventories_of(root)
            return found[id(root)]
        if facts:
            for place, edits in rows:
                at = time.perf_counter()
                after = afters[place] = self._after(before[place], made_parts[place],
                                                    texts[place], steps)
                steps["parse"] = steps.get("parse", 0.0) + time.perf_counter() - at
                at = time.perf_counter()
                save = self._saves.get(place)
                was = save.shown.get(len(save.texts)) if save is not None else None
                if was is not None and _slots_only(edits):
                    # slots alone: the facts before it, their stacks and states made again
                    eggs = _eggs_in(edits, (roots or {}).get(place), after)
                    shown[place] = (slot_facts(was[0], after, inventories(after), eggs=eggs),
                                    was[1])
                    steps["how"] = "slots, egg check" if eggs else "slots"
                else:
                    shown[place] = _shown(after, inventories(after))
                    steps["how"] = "whole"
                steps["facts"] = steps.get("facts", 0.0) + time.perf_counter() - at
                touched += [(place, m) for m in _cells(edits, (roots or {}).get(place), after,
                                                        inventories)]
        tied = frozenset(p for p in reads if p in self._saves and p not in texts)
        renumbers = tuple((place, where, order) for place, edits in rows
                          for where, order in _renumbering(
                              edits, lambda p=place: (roots or {}).get(p) or api.parse_text(
                                  before[p]),
                              lambda p=place: afters.get(p) or api.parse_text(texts[p])))
        change = Change(what, tuple(rows), tuple(dict.fromkeys(touched + list(marks))), tied,
                        carries, renumbers=renumbers, stores=tuple(stores))
        timing.info("change made in %.2fs (patched and proved %.2fs, read again %.2fs %s, "
                    "facts %s %.2fs): %s", time.perf_counter() - began, steps["apply"],
                    steps.get("parse", 0.0), steps.get("read", "whole"), steps.get("how", "none"),
                    steps.get("facts", 0.0), what)
        return Made(change, texts, {p: b for p, b in fresh.items() if p in texts}, shown,
                    {p: r for p, r in (roots or {}).items() if p in texts}, afters)

    def _after(self, before: bytes, parts: tuple, text: bytes, steps: dict) -> dict:
        """The save ``text`` parsed, made from the parse of ``before`` kept (the save last
        held, :meth:`shared_root`) and the parts of it the change's proof parsed
        (api.root_with_parts: only the containers on the way are copied, the rest is shared
        with that parse, never changed); a whole parse when that parse is not kept. Both
        read exactly the same (the core's contract)."""
        kept = self._parsed
        if kept is not None and kept[0] is before and parts:
            steps["read"] = "from parts"
            return api.root_with_parts(kept[1], parts)
        steps["read"] = "whole"
        return api.parse_text(text)

    def hold(self, made: Made) -> None:
        """Hold a change :meth:`make` made from the saves as they are held now."""
        for place in made.texts:
            if place not in self._saves and place not in made.fresh:
                raise EditError("That change was made from another state of the saves.")
        for place, text in made.texts.items():
            save = self._saves.get(place)
            if save is None:
                base = made.fresh[place]
                save = self._saves[place] = _Save(base, [base.text()])
            save.texts.append(text)
            self._states += 1
            save.states.append(self._states)
            if place in made.shown:
                save.shown[len(save.texts)] = made.shown[place]
            if place in made.roots:             # the next change is made from this parse
                self._keep_parsed(text, made.roots[place])
        self.changes.append(made.change)

    def hold_unlock(self, what: str, folder: Path, adds: Sequence[tuple[str, str]],
                    names: Sequence[str]) -> Change:
        """Hold an unlock for the account of the save folder ``folder``: ``adds`` (account
        list, id) pairs, ``names`` the rewards' names. Raises :class:`EditError` when every
        one of them is held already."""
        held = set(self.unlocks().get(Path(folder), ()))
        fresh = [(name, rid) for name, rid in adds if (name, rid) not in held]
        if not fresh:
            raise EditError("Those unlocks wait already.")
        if len(names) == len(adds):     # one name per id: the names of the ids kept
            names = [n for (name, rid), n in zip(adds, names) if (name, rid) not in held]
        change = Change(what, (), unlock=(Path(folder), tuple(fresh), tuple(names)))
        self.changes.append(change)
        return change

    def unlocks(self) -> dict[Path, list[tuple[str, str]]]:
        """The unlocks held, by account (its save folder), in the order they were held."""
        out: dict[Path, list[tuple[str, str]]] = {}
        for change in self.changes:
            if change.unlock is not None:
                folder, adds, _names = change.unlock
                listed = out.setdefault(folder, [])
                listed += [a for a in adds if a not in listed]
        return out

    def unlock_marks(self, folder: Path) -> dict[str, str]:
        """Each id an unlock held for ``folder``'s account names -> "new" (the newest change
        held, the one Undo takes back next) or "old"."""
        out: dict[str, str] = {}
        for k, change in enumerate(self.changes):
            if change.unlock is not None and _same(change.unlock[0], Path(folder)):
                which = "new" if k == len(self.changes) - 1 else "old"
                out.update({rid.lstrip("^"): which for _name, rid in change.unlock[1]})
        return out

    def forget_marks(self, place: Place) -> dict[str, str]:
        """Each id a Forget held for the save at ``place`` takes out -> "new" (the newest
        change held) or "old"."""
        out: dict[str, str] = {}
        for k, change in enumerate(self.changes):
            if change.forgets is not None and change.forgets[0] == place:
                which = "new" if k == len(self.changes) - 1 else "old"
                out.update({rid: which for rid in change.forgets[1]})
        return out

    def learn_marks(self, place: Place) -> dict[str, str]:
        """Each id an in-play unlock held for the save at ``place`` adds -> "new" (the newest
        change held) or "old"."""
        out: dict[str, str] = {}
        for k, change in enumerate(self.changes):
            if change.learns is not None and change.learns[0] == place:
                which = "new" if k == len(self.changes) - 1 else "old"
                out.update({rid: which for rid in change.learns[1]})
        return out

    def drop_unlocks(self, folder: Path) -> list[Change]:
        """Take out the unlocks held for ``folder``'s account (written, or let go)."""
        dropped = [c for c in self.changes if c.unlock is not None and _same(c.unlock[0], Path(folder))]
        self.changes = [c for c in self.changes if c not in dropped]
        return dropped

    def drop_saves(self) -> list[Change]:
        """Take out every change to a save, keeping the unlocks held (the saves written)."""
        dropped = [c for c in self.changes if c.unlock is None]
        self.changes = [c for c in self.changes if c.unlock is not None]
        self._saves.clear()
        return dropped

    def undo(self) -> Change | None:
        """Take back the newest held change; None when nothing is held."""
        if not self.changes:
            return None
        change = self.changes.pop()
        for place in change.places:
            save = self._saves[place]
            save.shown.pop(len(save.texts), None)
            save.texts.pop()
            save.states.pop()
            if len(save.texts) == 1:
                del self._saves[place]
        return change

    def clear(self) -> list[Change]:
        """Let go of every held change (applied, or discarded); returns them."""
        out, self.changes = self.changes, []
        self._saves.clear()
        return out

    def drop(self, places: Iterable[Place]) -> list[Change]:
        """Take out every change to ``places`` (saves that changed on disk since), and every
        later change that touched a save one of those touched or was made from one as held;
        returns them, oldest first."""
        tainted = set(places)
        keep, dropped = [], []
        for change in self.changes:
            if tainted & (set(change.places) | change.reads):
                dropped.append(change)
                tainted |= set(change.places)
            else:
                keep.append(change)
        self.changes = keep
        for place in list(self._saves):
            n = sum(place in c.places for c in keep)
            save = self._saves[place]
            if n == 0:
                del self._saves[place]
            else:                       # what is kept of a save is the start of its changes
                del save.texts[n + 1:]
                del save.states[n + 1:]
                save.shown = {k: v for k, v in save.shown.items() if k <= n + 1}
        return dropped

    def changed_on_disk(self) -> list[Place]:
        """Held saves whose slot does not load the version their changes were made from now
        (the game saved it, into either of the slot's two files, or another app did). A slot
        that cannot be read counts as changed."""
        out, views = [], {}
        for place, save in self._saves.items():
            try:
                if place.folder not in views:
                    views[place.folder] = api.scan_save_dir(place.folder)
                slot = views[place.folder].slots.get(place.slot)
                now = slot.newest if slot is not None else None
                path = Path(save.base.member.data_path)
                if now is not None and _same(Path(now.data_path), path):
                    st = os.stat(path)
                    if (st.st_size, st.st_mtime_ns) == save.base.stat:
                        continue
                    if hashlib.sha256(path.read_bytes()).hexdigest() == save.base.sha:
                        continue
            except (OSError, ValueError):
                continue                # not known now (a file in use): asked again later
            out.append(place)
        return out


def _write_order(changes: Iterable[Change], places: list[Place],
                 every: Iterable[Place] = ()) -> list[Place] | None:
    """``places`` (the saves written) with each save that gives something away after every
    save it gives to, else in the order given; None when moves go both ways (no such order).
    A move through a save that ends as it was, and so is not written (``every`` holds the
    saves held), still binds: an asset moved on from 1 through 2 to 3 is written into 3
    before it leaves 1; one that comes back where it left binds nothing."""
    written = set(places)
    receives: dict[Place, set] = {}         # giver -> the saves it gives to
    trips: dict[tuple, list] = {}           # a carried asset -> its trips, [first, last save]
    for change in changes:
        if not change.parts:            # an account's unlock: no save's
            continue
        target = change.parts[0][0]
        for giver, _edits in change.parts[1:]:
            if change.carries is not None:  # an asset's trip: only its ends bind
                mine = trips.setdefault(change.carries, [])
                going = next((t for t in mine if t[1] == giver), None)   # on from where it is
                if going is None:
                    mine.append([giver, target])
                else:
                    going[1] = target
            elif giver != target:
                receives.setdefault(giver, set()).add(target)
    for start, end in (t for ts in trips.values() for t in ts):
        if start != end:
            receives.setdefault(start, set()).add(end)

    def first(giver: Place) -> set:
        """The written saves ``giver``'s gifts reach: directly, or on through saves not
        written."""
        out, seen, todo = set(), set(), list(receives.get(giver, ()))
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            if p in written:
                out.add(p)
            else:
                todo.extend(receives.get(p, ()))
        return out - {giver}

    after: dict[Place, set] = {p: first(p) for p in places}
    order: list[Place] = []
    left = list(places)
    while left:
        ready = next((p for p in left if after[p] <= set(order)), None)
        if ready is None:
            return None
        order.append(ready)
        left.remove(ready)
    return order


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _shifted(path: tuple, edits: Iterable) -> tuple | None:
    """``path`` after one batch of edits (each naming its place before the batch): an
    element taken out of a list before it moves it up one, one put in before it down one;
    None when the batch took out what it names. A cell mark (by position) stays."""
    if path[:1] in ((CELL,), (GONE,)):
        return path
    out = list(path)
    for i, step in enumerate(path):
        if not isinstance(step, int):
            continue
        array = tuple(path[:i])
        shift = 0
        for edit in edits:
            where = tuple(edit.where)
            if isinstance(edit, api.Remove) and where[:-1] == array and isinstance(where[-1], int):
                if where[-1] == step:
                    return None
                shift -= where[-1] < step
            elif isinstance(edit, api.Insert) and where == array and edit.index <= step:
                shift += 1
        out[i] = step + shift
    return tuple(out)


def _unshifted(path: tuple, edits: Iterable) -> tuple:
    """Where the element at ``path`` (after a batch) stood in its list before the batch: the
    inverse of :func:`_shifted` for its last step; ``path`` itself for one the batch put in."""
    if not path or not isinstance(path[-1], int):
        return path
    array, at = tuple(path[:-1]), path[-1]
    edits = tuple(edits)
    removed = {tuple(e.where)[-1] for e in edits if isinstance(e, api.Remove)
               and tuple(e.where)[:-1] == array and isinstance(tuple(e.where)[-1], int)}
    put = [e.index for e in edits if isinstance(e, api.Insert) and tuple(e.where) == array]
    for s in range(max(0, at - len(put)), at + len(removed) + 1):
        if s not in removed and s - sum(r < s for r in removed) + sum(i <= s for i in put) == at:
            return array + (s,)
    return path


#: The lists a change sets anew whole when it puts their elements in another order: a save's
#: multi-tools, closed up after one leaves or the game would drop (multitools.py)
_RENUMBERED = ("Multitools",)


def _renumbering(edits: Iterable, before: Callable[[], dict | None],
                 after: Callable[[], dict | None]) -> list[tuple[tuple, tuple]]:
    """For each edit of ``edits`` that sets a list of :data:`_RENUMBERED` anew whole: (its
    path, each element's new place, None for one that went or changed), elements found again
    by their content, else by their seed and model (``before``/``after``: the save before and
    after the batch, read only when such an edit is there). Twins alike in every byte keep
    their order; when fewer of them are left, which one went cannot be told, and none is
    found again rather than a wrong one."""
    wanted = [tuple(e.where) for e in edits if isinstance(e, api.Replace)
              and tuple(e.where)[-1:] and tuple(e.where)[-1] in _RENUMBERED]
    if not wanted:
        return []
    old_root, new_root = before(), after()
    out = []
    for where in wanted:
        old = _node(old_root, where) if old_root is not None else None
        new = _node(new_root, where) if new_root is not None else None
        if not isinstance(old, list) or not isinstance(new, list):
            continue
        order: list[int | None] = [None] * len(old)
        free = set(range(len(new)))
        for same in (api.dumps, _identity):
            spots: dict = {}
            for j in sorted(free):
                spots.setdefault(same(new[j]), []).append(j)
            alike: dict = {}
            for i, element in enumerate(old):
                if order[i] is None:
                    alike.setdefault(same(element), []).append(i)
            for key, olds in alike.items():
                news = spots.get(key, [])
                if not news or len(olds) > len(news):
                    continue            # gone, or one of twins went: not told which
                for i, j in zip(olds, news):
                    order[i] = j
                    free.discard(j)
        out.append((where, tuple(order)))
    return out


def _identity(element: object) -> object:
    """A list element's seed and model: the same multi-tool whose content changed."""
    if not isinstance(element, dict):
        return object()                 # never equal: found by its content only
    seed, model = api.get(element, "Seed"), api.get(element, "Resource")
    if not seed or not model or not api.get(model, "Filename"):
        return object()                 # an empty entry: by its content only
    return api.dumps([seed, model])


def _renumbered(path: tuple, where: tuple, order: tuple) -> tuple | None:
    """``path`` after the list at ``where`` was set anew with its elements at ``order`` (each
    old element's new place, None: gone); a cell mark's inventory follows too. None when it
    names an element that went."""
    if path[:1] == (GONE,):
        return path
    cell = path[:1] == (CELL,)
    body = tuple(path[1:-2]) if cell else tuple(path)
    n = len(where)
    if len(body) <= n or body[:n] != tuple(where) or not isinstance(body[n], int) \
            or isinstance(body[n], bool) or not 0 <= body[n] < len(order):
        return path
    to = order[body[n]]
    if to is None:
        return None
    body = body[:n] + (to,) + body[n + 1:]
    return (CELL, *body, *path[-2:]) if cell else body


def _gap_shifted(path: tuple, edits: Iterable) -> tuple | None:
    """The place of something already taken out (``path``: the place of what follows it)
    after a later batch of edits: as :func:`_shifted`, but what followed it taken out too
    leaves it before the next one, at the same place. None when what held it went."""
    edits = tuple(edits)
    if not path or not isinstance(path[-1], int):
        return _shifted(path, edits)
    array = path[:-1]
    head = _shifted(array, edits)       # the list it was in, itself moved or taken out
    if head is None:
        return None
    step = path[-1]
    for edit in edits:
        where = tuple(edit.where)
        if isinstance(edit, api.Remove) and where[:-1] == array and isinstance(where[-1], int):
            step -= where[-1] < path[-1]
        elif isinstance(edit, api.Insert) and where == array and edit.index <= path[-1]:
            step += 1
    return head + (step,)


def _put_at(edit, edits: tuple) -> tuple:
    """Where the element ``edit`` (an Insert) puts in ends up: each edit of a batch names its
    place in the list as it was, so what the batch takes out before it, or puts in before it,
    moves it (G74: a station copied at the cap was marked a place too far)."""
    where = tuple(edit.where)
    at = edit.index
    for other in edits:
        w = tuple(other.where)
        if isinstance(other, api.Remove) and w[:-1] == where and isinstance(w[-1], int):
            at -= w[-1] < edit.index
        elif other is not edit and isinstance(other, api.Insert) and w == where \
                and other.index < edit.index:
            at += 1
    return where + (at,)


def _marks(edits: Iterable) -> Iterable[Mark]:
    """The paths an edit list touches: a value replaced or removed, a member added, an
    element inserted (where it ends up: :func:`_put_at`)."""
    edits = tuple(edits)
    for edit in edits:
        where = tuple(edit.where)
        if isinstance(edit, api.AddMember):
            yield where + (edit.name,)
        elif isinstance(edit, api.Insert):
            yield _put_at(edit, edits)
        elif isinstance(edit, api.Remove):
            # what comes next now has that place: the mark is the removed thing's,
            # shown on its struck-through row, never on the row that moved up
            yield (GONE, *where)
        else:
            yield where
