"""Everything in a save that is a problem, for the Problems page: everything that could be
considered a problem, with a Fix it button where possible.

Each kind of problem is one small detector: it takes a save as a :class:`Look` (the decoded
save, the game data, the save's game version) and returns :class:`Problem` s. A problem says
what is wrong (``words``) and, when Savecraft can put it right, what Fix it does (``fix``); the
kind's fixer then builds an ``edits.Edit`` from the save as it is when Fix it is pressed, held as
any change. A warning (``warning``) is something to know and is never fixed here. ``where`` names
the page that shows it (Go there). A problem is plain data: kept between runs, per save version.

To add a kind: write ``detect(look) -> list[Problem]`` and, when it has a fix, ``fix(root,
problem, data) -> Edit``; register them with ``@kind("name", fix=fix)`` on the detector. Every
save is checked again once (the kept answers name the kinds they were found with). No Tk here.
"""
from __future__ import annotations

import dataclasses
import functools
import logging
from collections.abc import Callable
from dataclasses import dataclass

from nms_save_vault.core import api

from . import authentication, basepermissions, construction, copies, eggcheck, missions, multitools, present
from . import inventory_edits as ie
from . import exocraft, freighter, optimize, orb, shiparchive, shipslots, toolrack, writer
from .edits import Edit, EditError, game_of, psd_path

log = logging.getLogger(__name__)

#: Raised when what a kept answer means changes: every save is checked again. 2: only fixes
#: that can be made are offered; an uninstalled technology is a warning; no stuck missions.
#: 3: the warning of a save too old to change is known by its args (TOO_OLD). 4: each names
#: its asset (the Problems page's Asset column), a whole save's its game as "". 5: a
#: corvette's own inventories are the Corvette's. 6: the corvettes of an expedition too.
#: 7: an egg of a creature the game data doesn't know is left as it is.
VERSION = 7
#: The args of the warning that a game too old for Savecraft made the save: alone, the save
#: is not listed (alone it is no reason to show the save).
TOO_OLD = ("too old",)
#: Said when Fix it finds the problem changed since it was checked.
CHANGED = "This changed since it was checked; checking again."
#: Bases at this many parts are near the game's construction limit (a warning).
NEAR_LIMIT = construction.LIMIT * 9 // 10
#: The most names or ids one problem lists before "and N more".
LISTED = 3


@dataclass(frozen=True)
class Problem:
    kind: str                   # the detector's name (:data:`KINDS`)
    words: str                  # what is wrong, in a sentence or two
    fix: str = ""               # what Fix it does; "" when Savecraft has no fix
    warning: bool = False       # something to know, not counted, never fixed here
    context: str = "base"       # the game of the save it is in: "base" or "expedition"; ""
                                # for the whole save (its game version, unreadable)
    where: tuple = ()           # Go there: (page, what on it...); () for none
    args: tuple = ()            # what the fix needs, plain values
    # what causes it, as the Problems page's Asset column names it (filterable
    # by the type of asset causing the trouble); "" for :func:`asset_of`'s
    asset: str = ""
    # something that works but may be better changed: not counted, with Fix it (GGF
    # 2026-12-31: problems and suggestions have Fix it, warnings are what Savecraft can't
    # help). Last, so problems kept by an older version still read in their order.
    suggestion: bool = False


@dataclass(frozen=True)
class Look:
    """A save as the detectors look at it."""
    root: dict
    data: object = None         # gamedata.GameData, or None without game data
    base_version: int | None = None
    newest: object = None       # gamedata.SetInfo of the newest game data, or None
    known_format: bool = True   # the core may write it (api.known_game_version)

    # read once for every detector of a check, not once per detector (GGF 2026-12-24)
    @functools.cached_property
    def inventories(self) -> list:
        return api.inventories_of(self.root)

    @functools.cached_property
    def no_freighter(self):
        return freighter.without(self.root)


@dataclass(frozen=True)
class Kind:
    name: str
    detect: Callable[[Look], list[Problem]]
    fix: Callable[[dict, Problem, object], Edit] | None = None


#: Every kind of problem, in the order the page lists them within a save.
KINDS: dict[str, Kind] = {}


def kind(name: str, fix: Callable[[dict, Problem, object], Edit] | None = None):
    """Register the detector it decorates as the kind ``name``, with its ``fix``."""
    def register(detect: Callable[[Look], list[Problem]]):
        KINDS[name] = Kind(name, detect, fix)
        return detect
    return register


def check(look: Look) -> list[Problem]:
    """Every problem of the save ``look``, kind by kind. A detector that fails is logged and
    left out: it never stops the others."""
    out: list[Problem] = []
    for k in KINDS.values():
        try:
            out += [_fixable(look, _named(p)) for p in k.detect(look)]
        except Exception:  # noqa: BLE001 - one detector never stops the others
            log.warning("the %s check failed on a save", k.name, exc_info=True)
    return out


#: The asset each kind's problems are about, as the Problems page's Asset column names it; a
#: kind about more than one says it in its problems (``Problem.asset``) or by its inventory.
ASSETS = {"corvette": "Corvette", "auth": "Starship", "egg": "Egg", "mission": "Missions",
          "multitools": "Multi-tool", "storage": "Storage", "unknown": "Item", "version": "Save",
          "parts": "Base", "expedition": "Save", "unreadable": "Save"}
#: An inventory's owner as the Asset column names it (a damaged slot's, an unknown item's).
OWNERS = {"exosuit": "Exosuit", "ship": "Starship", "multitool": "Multi-tool",
          "freighter": "Freighter", "exocraft": "Exocraft", "storage": "Storage container",
          "grave": "Grave"}


def asset_of(p: Problem) -> str:
    """The asset ``p`` is about: its own when it names one; else, for a damaged inventory, the
    inventory's owner; else its kind's (:data:`ASSETS`)."""
    if p.asset:
        return p.asset
    if p.kind == "damaged" and p.where[:1] == ("inventories",) and len(p.where) > 1:
        return OWNERS.get(str(p.where[1]), "Inventory")
    return ASSETS.get(p.kind, p.kind[:1].upper() + p.kind[1:])


def _named(p: Problem) -> Problem:
    return p if p.asset else dataclasses.replace(p, asset=asset_of(p))


def _fixable(look: Look, p: Problem) -> Problem:
    """``p`` with Fix it only when its fix can be made on this save (an egg with a copy
    of its item in the grave was once offered an item eggcheck always refuses); else
    without it, saying why."""
    if not p.fix or p.warning:
        return p
    k = KINDS.get(p.kind)
    try:
        if k is None or k.fix is None:
            raise EditError("")
        k.fix(look.root, p, look.data)
        return p
    except Exception as exc:  # noqa: BLE001 - the problem stands without its fix
        why = str(exc) if isinstance(exc, EditError) else ""
        if not isinstance(exc, EditError):
            log.info("a %s fix could not be made: %s", p.kind, type(exc).__name__)
        return dataclasses.replace(p, fix="", words=p.words + (
            f" Savecraft can't fix it: {why}" if why else ""))


def fix_edit(root: dict, problem: Problem, data=None) -> Edit:
    """The edit that fixes ``problem``, built from ``root`` (the save as it is held now).
    Raises EditError when it has no fix, or the save changed so that it no longer applies."""
    k = KINDS.get(problem.kind)
    if k is None or k.fix is None or not problem.fix or problem.warning:
        raise EditError("Savecraft has no fix for this.")
    # the problem as the save holds it now (a row shown before a held change
    # could repair another ship, or delete an egg item whose record was rebuilt)
    if not any(_same(problem, p) for p in k.detect(Look(root, data))):
        raise EditError(CHANGED)
    return k.fix(root, problem, data)


def _same(a: Problem, b: Problem) -> bool:
    """Whether ``a`` and ``b`` are one problem: its kind, its words and what its fix acts on."""
    return (a.kind, a.context, a.words, a.where, a.args) == (b.kind, b.context, b.words,
                                                               b.where, b.args)


def signature(data=None) -> str:
    """What kept answers were found with: this module's version, the core's, the game data's
    build and the kinds checked; answers found otherwise are found again."""
    return "|".join((str(VERSION), str(getattr(api, "CORE_VERSION", "")),
                     str(getattr(data, "build", "") or ""), ",".join(KINDS)))


def unreadable() -> Problem:
    """A save Savecraft cannot read (the Saves page says so too)."""
    return Problem("unreadable", "Savecraft can't read this save, so it can't check it (the "
                                 "game may still load it).", warning=True, context="",
                   where=("saves",), asset="Save")


# --- keeping them --------------------------------------------------------------------------

def _plain(value: object) -> object:
    """A kept value back as made: lists as tuples."""
    return tuple(_plain(v) for v in value) if isinstance(value, list) else value


def to_row(p: Problem) -> list:
    return [p.kind, p.words, p.fix, p.warning, p.context, list(p.where), _listed(p.args),
            p.asset]


def _listed(value: object) -> object:
    return [_listed(v) for v in value] if isinstance(value, (list, tuple)) else value


def from_row(row: object) -> Problem | None:
    """A kept problem; None when it is of another shape."""
    if not (isinstance(row, list) and len(row) == 8 and all(isinstance(v, str) for v in row[:3])
            and isinstance(row[3], bool) and isinstance(row[4], str)
            and isinstance(row[5], list) and isinstance(row[6], list) and isinstance(row[7], str)):
        return None
    return Problem(row[0], row[1], row[2], row[3], row[4], _plain(row[5]), _plain(row[6]),
                   row[7])


# --- words ---------------------------------------------------------------------------------

def _game(context: str) -> str:
    return " (expedition)" if context == "expedition" else ""


def _some(names: list[str]) -> str:
    """"'A', 'B' and 2 more"."""
    shown = ", ".join(names[:LISTED])
    return shown + (f" and {len(names) - LISTED} more" if len(names) > LISTED else "")


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _contexts(root: dict) -> list[str]:
    _save, contexts = api.contexts_of(root)
    return list(contexts)


# --- corvettes (the Ship slots page's "(!)") ------------------------------------------------

def _designs(s: shipslots.Slots) -> list[shipslots.Design]:
    return list(s.orphans) + [d for c in s.cards for d in c.designs]


def _own_elsewhere(s: shipslots.Slots, slot: int) -> shipslots.Design | None:
    """A design made for the corvette in ``slot`` that names another slot (Put it back)."""
    return next((d for d in _designs(s) if d.made_for == slot and d.slot != slot), None)


def _put_back(root: dict, p: Problem, data=None) -> Edit:
    context, slot = p.args
    s = shipslots.slots_of(root, context)
    own = _own_elsewhere(s, slot)
    if own is None:
        raise EditError("That corvette's design is not elsewhere now: read the saves again.")
    return shipslots.link(root, own.at, slot, context)


@kind("corvette", fix=_put_back)
def corvettes(look: Look) -> list[Problem]:
    """The corvette problems the Ship slots page marks "(!)", of every game the save holds (its
    main game and the expedition it is on), each naming the expedition's; and the workshop's
    draft, whose parts count toward the base part limit (need 50)."""
    out = []
    for context in _contexts(look.root):
        out += _corvettes_of(look.root, context)
    return out


def _corvettes_of(root: dict, context: str) -> list[Problem]:
    s = shipslots.slots_of(root, context)
    game = " in the expedition" if context == "expedition" else ""
    out = []
    for card in s.cards:
        if not card.problems:
            continue
        name = shipslots.shown_name(card)
        who = (f"The corvette '{name}' (slot {card.slot + 1}){game}"
               if card.asset and card.asset.name
               else f"The corvette in slot {card.slot + 1}{game}")
        own = _own_elsewhere(s, card.slot)
        said = []
        if not card.designs and own is None:
            said.append("has no design, so the game won't offer it")
        if len(card.designs) > 1:
            said.append(f"has {len(card.designs)} designs; the game uses the first")
        if own is not None:
            there = "in the Ship slots side panel" if own in s.orphans else \
                f"on slot {own.slot + 1}"
            mine = "its design" if not card.designs else "its own design"
            said.append(f"has {mine} ({own.parts} parts) {there}")
        out.append(Problem(
            "corvette", f"{who} {' and '.join(said)}.",
            "Put its design back on it." if own is not None else "",
            context=context, where=("shipslots", card.slot, None), args=(context, card.slot)))
    for d in s.orphans:
        if d.aside or d.made_for is not None:   # one made for a corvette: that corvette's
            continue
        on = f"slot {d.slot + 1}" if isinstance(d.slot, int) else "no slot"
        out.append(Problem(
            "corvette", f"A {d.parts}-part corvette design{game} is linked to {on}, which holds "
                        f"no corvette: the game ignores it.",
            context=context, where=("shipslots", None, d.at)))
    return out


def _clear_draft(root: dict, p: Problem, data=None) -> Edit:
    (context,) = p.args
    return shipslots.clear_draft(root, context, data)


@kind("draft", fix=_clear_draft)
def corvette_drafts(look: Look) -> list[Problem]:
    """An unfinished draft at the corvette workshop: its parts count toward the base part limit;
    a suggestion, with Clear draft (its parts back in the cache) as Fix it."""
    out = []
    for context in _contexts(look.root):
        game = " in the expedition" if context == "expedition" else ""
        for draft in shipslots.slots_of(look.root, context).drafts:
            shown = draft.parts if draft.shown is None else draft.shown
            out.append(Problem(
                "draft", f"The corvette workshop{game} holds an unfinished draft ({shown:,} "
                         f"parts). Its parts count toward the base part limit until you finish "
                         f"or cancel it at the workshop.",
                f"Clear draft: its parts go back into the {shipslots.CACHE_NAME}, as the "
                f"workshop's Start fresh design does (asked first).",
                suggestion=True, context=context, where=("shipslots", None, None),
                args=(context,), asset="Corvette"))
    return out


# --- station parts put into a corvette (P97, NMS-Unpack docs/corvette-griefing.md) ---------

def _remove_foreign(root: dict, p: Problem, data=None) -> Edit:
    context, slot = p.args
    return shipslots.remove_foreign_parts(root, slot, context)


@kind("foreign parts", fix=_remove_foreign)
def foreign_parts(look: Look) -> list[Problem]:
    """Corvettes whose design holds space-station exterior parts (shipslots.foreign_part): the
    game builds those only on a station's outside and won't delete them in the ship. Fix it
    takes them out, every other part staying."""
    out = []
    for context in _contexts(look.root):
        s = shipslots.slots_of(look.root, context)
        game = " in the expedition" if context == "expedition" else ""
        for card in s.cards:
            if not card.corvette:
                continue
            found = shipslots.foreign_parts(look.root, card.slot, context)
            if not found:
                continue
            ids = [i for _at, part_ids in found for i in part_ids]
            name = shipslots.shown_name(card)
            who = (f"The corvette '{name}' (slot {card.slot + 1}){game}"
                   if card.asset and card.asset.name
                   else f"The corvette in slot {card.slot + 1}{game}")
            out.append(Problem(
                "foreign parts",
                f"{who} holds space-station parts ({shipslots.foreign_words(ids)}). The game "
                f"builds them only on a station's outside, never in a corvette, and won't "
                f"delete them in the ship.",
                "Take the station parts out of its design (not tried in the game yet).",
                context=context, where=("shipslots", card.slot, None),
                args=(context, card.slot), asset="Corvette"))
    return out


# --- ships that lost their authentication (authentication.py) --------------------------------

def _restore_auth(root: dict, p: Problem, data=None) -> Edit:
    context, slot = p.args
    return authentication.restore(root, slot, context, data=data)


@kind("auth", fix=_restore_auth)
def lost_authentication(look: Look) -> list[Problem]:
    """Ships whose look holds Fabricator parts left behind, so the game builds them without
    their seed: not authenticated, worth half in a trade. Fix it is Restore authentication
    (offered where it can be made: not for a seed marked not valid); a Fabricator-built ship
    is never one."""
    root, out = look.root, []
    for context in _contexts(root):
        s = shipslots.slots_of(root, context)
        for slot in authentication.lost_slots(root, context, look.data):
            card = s.cards[slot] if slot < len(s.cards) else None
            what = "corvette" if card is not None and card.corvette else "ship"
            name = card.asset.name if card is not None and card.asset is not None else ""
            who = (f"The {what} '{name}' (slot {slot + 1})" if name
                   else f"The {what} in slot {slot + 1}")
            trade = "" if what == "corvette" else ", so it is worth half in a trade"
            out.append(Problem(
                "auth", f"{who}{_game(context)} is not authenticated: Fabricator parts left in "
                        f"its look make the game build it without its seed{trade}.",
                "Empty its look of those parts, so the game builds it from its seed again.",
                context=context, where=("shipslots", slot, None), args=(context, slot),
                asset="Corvette" if what == "corvette" else "Starship"))
    return out


# --- eggs (Egg check) ----------------------------------------------------------------------

def _holder_words(root: dict, context: str, h: eggcheck.Holder,
                  inventories: list | None = None) -> str:
    for inv in api.inventories_of(root) if inventories is None else inventories:
        if (inv.context, inv.owner, inv.index, inv.field) == (context, h.owner, h.index,
                                                              h.field):
            return ie._named(root, inv)
    return "an inventory"


def _egg_label(root: dict, context: str, n: int) -> str:
    try:
        eggs = api.items(copies._node(root, psd_path(root, context)), "Eggs")
    except EditError:
        eggs = []
    name = api.get(eggs[n - 1], "CustomName") if 1 <= n <= len(eggs) else None
    named = f" '{name}'" if isinstance(name, str) and name.strip() else ""
    return f"Egg {n}{named}{_game(context)}"


def _egg_fix(root: dict, p: Problem, data=None) -> Edit:
    context, n, how, *rest = p.args
    if how == "add":
        return eggcheck.add_item(root, context, n, data)
    return eggcheck.remove_item(root, context, n, eggcheck.Holder(*rest[0]), data)


@kind("egg", fix=_egg_fix)
def eggs(look: Look) -> list[Problem]:
    """Eggs whose record and item do not match (eggcheck.py), with the Assets page's fixes:
    add the missing item, remove an extra one or one whose record is empty. An egg of a
    creature the game data doesn't know is listed, left as it is (DESIGN.md S7)."""
    root, out = look.root, []
    for i in eggcheck.judged(eggcheck.issues(root, look.inventories), look.data,
                             look.base_version):
        label = _egg_label(root, i.context, i.egg)
        where = ("companions", i.egg - 1)       # of either game: the page shows both
        if i.kind == eggcheck.UNKNOWN:
            out.append(Problem("egg", f"{label}: {eggcheck.UNKNOWN_WORDS}.", warning=True,
                               context=i.context, where=where))
        elif i.kind == eggcheck.NO_ITEM:
            out.append(Problem("egg", f"{label} has no egg item, so the game doesn't show it.",
                               "Add its missing egg item.", context=i.context, where=where,
                               args=(i.context, i.egg, "add")))
        elif i.kind == eggcheck.DUPLICATE:
            h = i.items[-1]
            out.append(Problem(
                "egg", f"{label} has {len(i.items)} egg items (a glitch).",
                f"Remove the one in "
                f"{_holder_words(root, i.context, h, look.inventories)}.", context=i.context,
                where=where, args=(i.context, i.egg, "remove", dataclasses.astuple(h))))
        elif i.kind == eggcheck.NO_RECORD:
            h = i.items[0]
            at = _holder_words(root, i.context, h, look.inventories)
            out.append(Problem(
                "egg", f"The egg item in {at} names egg {i.egg}, whose record is empty: it is "
                       f"not a real egg (the Assets page can also rebuild its record from the "
                       f"vault).",
                "Remove that egg item.", context=i.context, where=where,
                args=(i.context, i.egg, "remove", dataclasses.astuple(h))))
        else:
            out.append(Problem("egg", f"{label}: {eggcheck.mark_of(i)[1]}", warning=True,
                               context=i.context, where=where))
    return out


# --- damaged technology and slots (Inventories, Repair all) ----------------------------------

def _repair(root: dict, p: Problem, data=None) -> Edit:
    return ie.repair_all(root, tuple(p.args[0]))


def _inventory_asset(root: dict, inv) -> str:
    """The asset whose inventory ``inv`` is, as the Asset column names it: a corvette's is the
    Corvette's, as its other problems are (else a corvette's damaged slots would be
    listed as Starship); else by its owner (:data:`OWNERS`)."""
    where = tuple(inv.where)
    if inv.owner == "ship" and len(where) >= 2 and shipslots._is_corvette(
            copies._node(root, where[:-1])):
        return "Corvette"
    return OWNERS.get(inv.owner, "Inventory")


@kind("damaged", fix=_repair)
def damaged(look: Look) -> list[Problem]:
    """Inventories with damaged technology or damaged slots (a crashed ship's too): Repair all
    mends them; a slot marked broken (Savecraft before 0.0.1) loses what it holds on load.
    Technology not installed yet, and nothing damaged: a warning (it is how the
    game leaves what you place until you install it)."""
    root, out = look.root, []
    none = look.no_freighter
    for inv in look.inventories:
        if exocraft.never_owned(inv.owner, inv.index, look.data):
            continue                    # the cut Hovercraft: never shown
        if freighter.hides_inventory(inv, none):
            continue                    # no freighter owned: its starting grids, never shown
        if not ie.repairs(inv):
            continue
        tech = [s for s in inv.slots if s.item and ie.needs_repair(s)]
        broken = sum(1 for s in tech if ie.broken(s))
        idle = len(tech) - broken
        cells = ie.damaged_cells(inv)
        lost = ie.dropped_on_load(inv)
        where = ("inventories", inv.owner, inv.index, inv.field)
        asset = _inventory_asset(root, inv)
        if not broken and not cells:
            out.append(Problem("damaged", f"{ie._named(root, inv)}: "
                                          f"{_count(idle, 'technology', 'technologies')} not "
                                          f"installed yet.", warning=True, context=inv.context,
                               where=where, asset=asset))
            continue
        said = []
        if broken:
            said.append(_count(broken, "damaged technology", "damaged technologies"))
        if idle:
            said.append(_count(idle, "technology not installed", "technologies not installed"))
        if cells:
            said.append(_count(len(cells), "damaged slot", "damaged slots"))
        words = f"{ie._named(root, inv)}: {', '.join(said)}."
        if lost:
            words += (f" The game drops what {_count(len(lost), 'slot', 'slots')} hold"
                      f"{'s' if len(lost) == 1 else ''} when it loads the save.")
        out.append(Problem("damaged", words, "Repair everything in it.", context=inv.context,
                           where=where, args=(tuple(inv.where),), asset=asset))
    return out


# --- missions (Saves, Fix a mission...) ------------------------------------------------------

_MISSION_GAMES = {"BaseContext": "base", "ExpeditionContext": "expedition"}


@kind("mission")
def mission_log(look: Look) -> list[Problem]:
    """A mission log that follows a mission that does not run (missions.tracking_note): a
    warning. A mission waiting at a marker is not listed (else every mission at a
    go-to-marker stage would be); Fix a mission... on the Saves page shows those."""
    if look.data is None:
        return []
    out = []
    for name, _label in missions.CONTEXTS:
        note = missions.tracking_note(look.root, look.data, name)
        if note:
            context = _MISSION_GAMES.get(name, "base")
            out.append(Problem("mission", note[:-1] + f"{_game(context)}.", warning=True,
                               context=context))
    return out


# --- multi-tools the game drops (multitools.py) ----------------------------------------------

def _tools_in_order(root: dict, p: Problem, data=None) -> Edit:
    context = p.args[0]
    path = psd_path(root, context)
    kept = multitools.keep_together(api.get(root, *path))
    if kept is None or not kept.moved:
        raise EditError("The multi-tools are in order now: read the saves again.")
    changes = [api.Replace(path + (multitools.LIST,), api.dumps(kept.tools))]
    if kept.active is not None:
        changes.append(api.Replace(path + (multitools.ACTIVE,), api.dumps(kept.active)))
    return Edit(f"move the multi-tools up{_game(context)}, so the game keeps them",
                tuple(changes))


def _tool_name(entry: object) -> str:
    name = api.get(entry, "Name")
    return f"'{name}'" if isinstance(name, str) and name.strip() else "one with no name"


@kind("multitools", fix=_tools_in_order)
def tool_order(look: Look) -> list[Problem]:
    """Multi-tools after an empty place or after one with nothing in its Store: the game drops
    them when it next saves (tests/test_multitool_gap.py). Fix it moves the
    ones it keeps up, as every change Savecraft makes does."""
    root, out = look.root, []
    for context in _contexts(root):
        path = psd_path(root, context)
        tools = api.items(api.get(root, *path), multitools.LIST)
        kept = multitools.keep_together(api.get(root, *path))
        if kept is None or not kept.moved:
            continue
        first = next(i for i, t in enumerate(tools) if not multitools.counted(t))
        lost = [_tool_name(t) for t in tools[first:] if multitools.counted(t)]
        empty = [_tool_name(t) for t in tools[:first + 1] if multitools.filled(t)
                 and not multitools.counted(t)]
        if not lost:
            continue
        if empty:
            words = (f"The multi-tool {empty[0]}{_game(context)} has nothing in its Store, so "
                     f"the game drops it and the ones after it ({_some(lost)}) when it next "
                     f"saves.")
            fix = (f"Move {_some(lost)} up, so the game keeps them ({empty[0]} still goes "
                   f"unless something is put in its Store).")
        else:
            words = (f"There is an empty place among the multi-tools{_game(context)}: the game "
                     f"drops the ones after it ({_some(lost)}) when it next saves.")
            fix = "Move them up, so the game keeps them."
        out.append(Problem("multitools", words, fix, context=context,
                           where=("multitools",), args=(context,)))
    return out


# --- gaps the game does not expect (rack storage, Starship Archive) --------------------------

def _close_gap(root: dict, p: Problem, data=None) -> Edit:
    context, which = p.args
    if which != "rack":
        raise EditError("Savecraft has no fix for this.")
    return toolrack.close_gap(root, context)


@kind("storage", fix=_close_gap)
def storage_gaps(look: Look) -> list[Problem]:
    """An empty place between the multi-tools of the rack storage (a warning: the game does not
    expect it), or between the ships of the Starship Archive (the game would take out the wrong
    ship). Savecraft leaves both alone."""
    root, out = look.root, []
    for context in _contexts(root):
        if shiparchive.archive_of(root, context).gap:
            out.append(Problem(
                "storage", f"The Starship Archive{_game(context)} has an empty place between its "
                           f"ships: the game would take out the wrong ship after it. Savecraft "
                           f"leaves the archive alone.",
                context=context, where=("shipslots", None, None), asset="Starship Archive",
                args=(context, "archive")))
        if toolrack.rack_of(root, context).gap:
            out.append(Problem(
                "storage", f"The multi-tool rack storage{_game(context)} has an empty place "
                           f"between its multi-tools: the game would take out or destroy the "
                           f"wrong multi-tool after it.",
                "Close the gap: the multi-tools after it move down, in their order, and the "
                "empty places go to the end, as the game keeps the list (asked first; not tried "
                "in the game yet).",
                context=context, where=("multitools",),
                asset="Multi-tool rack", args=(context, "rack")))
    return out


# --- items the game data does not know -------------------------------------------------------

def _newer(look: Look) -> bool:
    """The save is of a newer game than the game data (its new items are not known there)."""
    bases = getattr(look.newest, "base_versions", None) or ()
    return look.base_version is not None and bool(bases) and look.base_version > max(bases)


@kind("unknown")
def unknown_items(look: Look) -> list[Problem]:
    """Items and technology the game data does not know (a mod's, a glitch's, or one the game
    took out): a warning, per inventory. Not said of a save of a newer game than the data."""
    if look.data is None or _newer(look):
        return []
    root, out = look.root, []
    none = look.no_freighter
    for inv in look.inventories:
        if exocraft.never_owned(inv.owner, inv.index, look.data):
            continue                    # the cut Hovercraft: never shown
        if freighter.hides_inventory(inv, none):
            continue                    # no freighter owned: its starting grids, never shown
        ids: list[str] = []
        for s in inv.slots:
            if s.item and copies.egg_number(s.item) is None and look.data.item(
                    s.item, s.kind) is None and present.item_label(s.item) not in ids:
                ids.append(present.item_label(s.item))
        if ids:
            out.append(Problem(
                "unknown", f"{ie._named(root, inv)} holds "
                           f"{_count(len(ids), 'item', 'items')} Savecraft's game data does not "
                           f"know: {_some(ids)}.",
                warning=True, context=inv.context,
                where=("inventories", inv.owner, inv.index, inv.field)))
    return out


# --- a player stuck as an orb (orb.py) -------------------------------------------------------

def _orb_fix(root: dict, p: Problem, data=None) -> Edit:
    return orb.unlock(root, p.args[0])


@kind("orb", fix=_orb_fix)
def stuck_as_orb(look: Look) -> list[Problem]:
    """A player still an orb from an expedition that starts you as one: with the
    expedition over (converted, or past its end) a problem, fixed by ending orb mode; while
    it runs, a warning (its milestone ends it in the game)."""
    root, out = look.root, []
    if not orb.starts_as_orb(root):
        return out
    over = not orb.running(root)
    for context in _contexts(root):
        if not orb.is_orb(root, context):
            continue
        game = _game(context)
        if over:
            out.append(Problem(
                "orb", f"Stuck as an orb{game}: the expedition that started you as one is over, "
                       f"but the game keeps you one, so the Appearance Modifier stays locked "
                       f"(\"Third Person Character Models required\").",
                "Make the player a person again (only the orb flag; not tried in the game "
                "yet).", context=context, args=(context,), asset="Player"))
        else:
            out.append(Problem(
                "orb", f"An orb{game}: this expedition starts you as one, and its milestone "
                       f"ends it; until then the Appearance Modifier is locked.",
                warning=True, context=context, asset="Player"))
    return out


# --- the save's game version -----------------------------------------------------------------

@kind("version")
def version(look: Look) -> list[Problem]:
    """A save Savecraft does not change for its game version (writer's rules: before 7.00, a
    newer save format than the core knows), or changes only after a warning (a newer game than
    the game data)."""
    if not look.known_format:
        return [Problem("version", "It is in a newer save format than this Savecraft knows, so "
                                   "it is only shown. A newer Savecraft can change it.",
                        warning=True, context="")]
    base, newest = look.base_version, look.newest
    if base is None or newest is None or not getattr(newest, "base_versions", None):
        return []
    oldest, top = writer.changed_releases(newest)
    if not writer.writable_version(base, newest):
        # "older" only when it is
        old = bool(writer.too_old_to_copy(base, newest))
        made = (f"A game older than {oldest} made it" if old
                else "A game version Savecraft doesn't change made it")
        return [Problem("version", f"{made}, so Savecraft can't change it. Load it in the game "
                                   f"and save once to bring it up to date.", warning=True,
                        context="", args=TOO_OLD if old else ())]
    if _newer(look):
        return [Problem("version", f"A newer game than Savecraft's game data ({top}) made it: "
                                   f"Savecraft changes it after a warning.", warning=True,
                        context="")]
    return []


# --- the construction limit ------------------------------------------------------------------

@kind("parts")
def part_limit(look: Look) -> list[Problem]:
    """Bases at the game's construction limit (it builds nothing more), or near it (a
    warning); every counted base adds up (construction.py)."""
    out = []
    for context, total in construction.totals(look.root).items():
        if total >= construction.LIMIT:
            out.append(Problem(
                "parts", f"Its bases{_game(context)} have {total:,} parts: at "
                         f"{construction.LIMIT:,} the game builds nothing more "
                         f"({construction.WHAT_COUNTS} count).",
                context=context, where=("saves",)))
        elif total >= NEAR_LIMIT:
            out.append(Problem(
                "parts", f"Its bases{_game(context)} have {total:,} parts, near the game's limit "
                         f"of {construction.LIMIT:,}: past it, the game builds nothing more.",
                warning=True, context=context, where=("saves",)))
    return out


def _remove_duplicates(root: dict, p: Problem, data=None) -> Edit:
    (context,) = p.args
    return optimize.remove_duplicates(root, context)


@kind("duplicates", fix=_remove_duplicates)
def duplicate_parts(look: Look) -> list[Problem]:
    """Base parts sitting exactly on another copy of themselves (optimize.duplicates): they count
    toward the limit and add nothing; a suggestion, Remove duplicates as Fix it."""
    out = []
    for context in _contexts(look.root):
        found = optimize.duplicates(look.root, context)
        n = sum(len(d.objects) for d in found)
        if not n:
            continue
        out.append(Problem(
            "duplicates", f"Its bases{_game(context)} hold {n:,} part{'s' if n != 1 else ''} "
                          f"sitting exactly on another copy of the same part: they count toward "
                          f"the game's limit of {construction.LIMIT:,} and add nothing.",
            "Remove the copies; the first copy of each part stays (as Optimize's Remove "
            "duplicates).",
            suggestion=True, context=context, where=("optimize",), args=(context,),
            asset="Base"))
    return out


# --- what a new expedition would replace (marks.py "E") --------------------------------------

@kind("expedition")
def expedition_assets(look: Look) -> list[Problem]:
    """What the save's expedition part holds: a new expedition replaces that part, and what is
    in it is lost (marks.py, "E")."""
    held: dict[str, int] = {}
    none = look.no_freighter
    for a in api.assets_of(look.root):
        if a.context == "expedition" and not freighter.hides_asset(a, none):
            held[a.kind] = held.get(a.kind, 0) + 1
    if not held:
        return []
    said = [_count(n, present.SINGULAR.get(k, k).lower(), present.PLURAL.get(k, k).lower())
            for k, n in sorted(held.items(), key=lambda kv: list(present.PLURAL).index(kv[0])
                               if kv[0] in present.PLURAL else len(present.PLURAL))]
    return [Problem("expedition", f"Its expedition part holds {', '.join(said)}: a new "
                                  f"expedition replaces that part, and what is in it is lost.",
                    warning=True, context="expedition")]


# --- who may change the bases in multiplayer (basepermissions.py) ---------------------------

def _protect(root: dict, p: Problem, data=None) -> Edit:
    return basepermissions.protect(root)


@kind("permissions", fix=_protect)
def base_permissions(look: Look) -> list[Problem]:
    """A save whose game's own multiplayer settings let anyone add or delete parts of its
    bases (a new save and a new expedition start at "Can add base parts: Anyone"); fixed by
    setting both to No one in every part of the save, in one change."""
    found = basepermissions.open_to_anyone(look.root)
    if not found:
        return []
    said = "; ".join(f"{'expedition' if c == 'expedition' else 'main game'}: "
                     f"{basepermissions.said(priv)}" for c, priv in found.items())
    return [Problem(
        "permissions", f"Anyone in multiplayer may add or delete parts of its bases ({said}). "
                       f"A new save and a new expedition start with Can add base parts: Anyone "
                       f"and Can delete base parts: Group & Friends.",
        "Set Can add base parts and Can delete base parts to No one, in "
        + basepermissions.parts_changed(look.root)
        + " (the game's own settings; Savecraft setting them is not tried in the game yet). "
          "No one also keeps friends from building in your bases: for that, choose Friends "
          "only in the game's settings instead.",
        suggestion=True, context="", args=tuple(found), asset="Base")]


def _pvp_off(root: dict, p: Problem, data=None) -> Edit:
    return basepermissions.pvp_off(root)


@kind("pvp", fix=_pvp_off)
def pvp_open(look: Look) -> list[Problem]:
    """A save whose "Allow PVP with" is Anyone (a new save starts that way): a suggestion, set
    to No one in one change (NMS-Unpack docs/multiplayer-base-permissions.md)."""
    found = basepermissions.pvp_open(look.root)
    if not found:
        return []
    parts = " and ".join("the expedition" if c == "expedition" else "the main game"
                         for c in found)
    return [Problem(
        "pvp", f"Allow PVP with is Anyone in {parts}: any player in multiplayer can damage you "
               f"and your ship. A new save starts that way.",
        f"Set Allow PVP with to No one in {parts}, so no other player can damage you (the game's "
        f"own setting; Savecraft setting it is not tried in the game yet).",
        suggestion=True, context="", args=tuple(found), asset="Player")]


def shown(found: list[Problem]) -> list[Problem]:
    """What the Problems page lists of a save's ``found``: all of it, but nothing when its one
    entry is the warning that a game too old for Savecraft made it (alone it is no reason to show
    the save)."""
    if len(found) == 1 and found[0].kind == "version" and found[0].args == TOO_OLD:
        return []
    return list(found)
