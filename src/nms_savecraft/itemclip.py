"""Copy and paste of item stacks (need 26; a first subset).

The rules, as far as this subset goes:

- In inventories, Ctrl+click picks several items, so they can be copied. Copy takes every
  stack picked (substances and products; never an egg's item, which goes only with its egg,
  nor a technology, which is installed where it is), each with its place relative to the
  others.
- Like cells in a spreadsheet, the stacks picked keep their arrangement: Paste puts them from
  the cell chosen (their top-left corner) in the same arrangement. Ctrl+Shift+V pastes into
  empty slots: the empty open slots in order.
- The result of a paste is never invalid: every target cell must be
  an open, empty, unbroken slot of an inventory that takes that item, and each stack must fit
  the target's stack limit (the game's own, as a move between inventories reads it). Anything
  else refuses the whole paste and says why; nothing is pasted. Overwriting, spilling and
  opening or repairing slots first come later.
- Within one save an item may then appear twice: what may not (an egg) is refused at copy,
  and what the game only tolerates twice asks first, as Duplicate does.
- Technology: pasted into a technology inventory it is installed, as the
  game installs one (its kind, a ship's class, once per owner, the very same module not twice;
  more than 3 modules of a group only asks); pasted anywhere else it goes as the archived
  package the game makes of it; a package pasted into a technology inventory is unpacked and
  installed (the game's own rules).

No Tk here.
"""
from __future__ import annotations

import copy as _copy
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from types import SimpleNamespace

from nms_save_vault.core import api

from . import inventory_edits as ie
from .edits import Edit, EditError
from .gamedata import GameData

#: What the status bar calls a clip of stacks (clipboard.KIND_WORDS).
KIND = "items"


@dataclass(frozen=True)
class Stack:
    """One stack copied: the slot as the save keeps it (every field), what it is, and its place
    relative to the top-left corner of the stacks copied with it."""

    node: object
    item: str
    kind: str | None
    amount: object
    max_amount: object
    dx: int
    dy: int


@dataclass(frozen=True)
class Stacks:
    """What a copy of stacks holds: the stacks row by row, and the inventory they came from
    (its game, stack group and the save's stack-limit setting: what tells their limit)."""

    stacks: tuple[Stack, ...]
    context: str
    stack_group: object
    option: object
    inventory: str = ""


def copy_stacks(root: dict, where: tuple, cells: Iterable[tuple[int, int]],
                data: GameData | None, skipped: list | None = None) -> Stacks:
    """The stacks at ``cells`` of the inventory at ``where`` of the decoded save ``root``;
    empty cells are left out, and so are an egg's item and a damaged slot's placeholder
    among others ((name, why) of each added to ``skipped``). Refused when none holds a stack,
    or all of them are such."""
    inv = ie.inventory(root, where)
    held = {(s.x, s.y): s for s in inv.slots if s.item and s.x is not None and s.y is not None}
    picked = sorted((held[c] for c in set(cells) if c in held), key=lambda s: (s.y, s.x))
    if not picked:
        raise EditError("Pick a stack first (Ctrl+click picks more than one).")
    whys = ["an egg's item goes only with its egg" if ie._egg(s)
            else "a damaged slot is the slot's damage, not a technology" if ie.placeholder(s)
            else "" for s in picked]
    if all(whys):
        if ie._egg(picked[0]):
            raise EditError("An egg's item goes only with its egg (Copy or Move, on the egg's "
                            "card): it is not copied here.")
        raise EditError("A damaged slot is not copied: it is the slot's damage, not a "
                        "technology.")
    if skipped is not None:
        skipped.extend((ie._label(data, s.item, s.kind), why)
                       for s, why in zip(picked, whys) if why)
    picked = [s for s, why in zip(picked, whys) if not why]
    x0, y0 = min(s.x for s in picked), min(s.y for s in picked)
    stacks = tuple(Stack(_copy.deepcopy(ie._node(root, ie._where_slot(inv, s))), s.item, s.kind,
                         s.amount, s.max_amount, s.x - x0, s.y - y0) for s in picked)
    return Stacks(stacks, inv.context, inv.stack_group, ie.stack_option(root, inv),
                  ie._name(inv, root))


def words(clip: Stacks, data: GameData | None = None) -> str:
    """The clip in words: "Oxygen (250)", "3 stacks: Oxygen, Carbon, Ferrite Dust"."""
    names = [ie._label(data, s.item, s.kind) for s in clip.stacks]
    if len(names) == 1:
        amount = clip.stacks[0].amount
        return f"{names[0]} ({amount:,})" if isinstance(amount, (int, float)) else names[0]
    return f"{len(names)} stacks: " + ", ".join(names)


def empty_slots(inv: api.Inventory, start: tuple[int, int] | None = None
                ) -> list[tuple[int, int]]:
    """The open, empty, unbroken slots of ``inv``, row by row: where Shift+V (and Ctrl+Shift+V)
    puts stacks (a broken one once refused the whole paste); from the slot ``start``
    onward, then round from the first (the search starts at the place picked, not at the first
    empty slot)."""
    broken = ie.broken_slots(inv)
    free = sorted((p for p in ie.free_slots(inv) if p not in broken), key=lambda p: (p[1], p[0]))
    if start is None:
        return free
    after = [p for p in free if (p[1], p[0]) >= (start[1], start[0])]
    return after + [p for p in free if (p[1], p[0]) < (start[1], start[0])]


def spots(inv: api.Inventory, at: tuple[int, int] | None, clip: Stacks,
          empty_only: bool) -> list[tuple[int, int]]:
    """Where the stacks of ``clip`` go in ``inv``: from ``at`` in their arrangement, or the
    empty open slots in order from ``at`` onward (fewer than the stacks when there are not
    enough)."""
    if empty_only:
        return empty_slots(inv, at)[:len(clip.stacks)]
    x, y = at
    return [(x + s.dx, y + s.dy) for s in clip.stacks]


GRAVE = ("Nothing is pasted into the grave: what lies there is lost when you die again "
         "(Move and Copy never offer it either).")


def _taken(inv: api.Inventory, stack: Stack, data: GameData | None) -> str:
    """Why ``inv`` does not take ``stack`` at all ("" when it does), as a move there says it;
    never the grave."""
    if inv.owner == "grave":
        return GRAVE
    try:
        ie._accepts(inv, stack.kind)
        ie._fits(inv, SimpleNamespace(item=stack.item, kind=stack.kind), data)
    except EditError as exc:
        return str(exc)
    return ""


def _technology(dst: api.Inventory, stack: Stack, data: GameData | None, x: int, y: int,
                pair=(), ship_class: str | None = None, adding=()):
    """How a stack of technology, or an archived package, goes to (x, y) of ``dst``: (why it
    cannot, "" when it can; the slot it becomes; the technology it installs, None when it goes
    packed); None for any other stack, which goes as an item (and so does a package into any
    inventory but a technology one)."""
    tech = ie.tech_of(stack.item, stack.kind, data)
    if tech is None:
        return ("Savecraft cannot tell what this technology is.", None, None) \
            if stack.kind == "Technology" else None
    if ie.installs_into(dst):
        why = ie.install_refused(dst, tech, data, pair, ship_class, adding)
        if why:
            return why, None, None
        if tech.packaged:
            return "", ie.install_node(tech, data, x, y), tech
        node = _copy.deepcopy(stack.node)    # the game's own move keeps charge and damage
        if not isinstance(node, dict):
            return "What the clipboard holds is not a stack.", None, None
        node[ie._key("Index")] = json.loads(ie._index_raw(x, y))
        node[ie._key("MaxAmount")] = ie.tech_max(tech, data)
        return "", node, tech
    if tech.packaged:
        return None
    if dst.owner == "grave":
        return GRAVE, None, None
    why = ie.pack_refused(tech, stack.node, data)
    if why:
        return why, None, None
    package = ie.package_node(tech, data, x, y)       # as any product there (a container's)
    why = _taken(dst, Stack(package, api.get(package, "Id")[1:], "Product", 1, 1, 0, 0), data)
    return (why, None, None) if why else ("", package, None)


#: Why a technology cannot go somewhere that says Savecraft does not know: the paste is refused
#: whole, with why, never left out quietly.
_UNKNOWN = (ie._NO_RULES, "Savecraft cannot tell what this technology is.")


def _left_out(dst: api.Inventory, stacks, data: GameData | None, pair=(),
              ship_class: str | None = None) -> list:
    """For each of ``stacks`` (a Stack, or (item, kind, node)), in order, why the technology
    cannot go into ``dst`` ("" when it can, or is no technology): the game does not pack it,
    or ``dst`` does not install it (one installed there already, or by one before it). A
    reason that only says Savecraft does not know is "": that paste is refused whole."""
    adding, out = [], []
    for s in stacks:
        stack = s if isinstance(s, Stack) else Stack(s[2], s[0], s[1], 1, 1, 0, 0)
        tech = _technology(dst, stack, data, 0, 0, pair, ship_class, adding)
        if tech is None:
            out.append("")
            continue
        why = tech[0]
        if why in _UNKNOWN or dst.owner == "grave":
            why = ""
        if not why and tech[2] is not None:
            adding.append(tech[2])
        out.append(why)
    return out


def packable(dst: api.Inventory, clip: Stacks, data: GameData | None, pair=(),
             ship_class: str | None = None) -> tuple[Stacks, tuple[tuple[str, str], ...]]:
    """``clip`` without the technology that cannot go into ``dst`` (the game does not pack it,
    or ``dst`` does not install it), and (name, why) of each left out: the others are pasted
    all the same. When nothing would be left, the clip as it is: its paste is refused, with
    why."""
    whys = _left_out(dst, clip.stacks, data, pair, ship_class)
    if not any(whys) or all(whys):
        return clip, ()
    return (replace(clip, stacks=tuple(s for s, why in zip(clip.stacks, whys) if not why)),
            tuple((ie._label(data, s.item, s.kind), why) for s, why in zip(clip.stacks, whys)
                  if why))


def left_words(left: Iterable) -> str:
    """What was left out, as the status line says it ("" when nothing was): each its name and
    why, or names alone."""
    parts = [f"{x[0]} ({x[1].rstrip('.')})" if isinstance(x, tuple) else str(x) for x in left]
    return f"Left out: {'; '.join(parts)}." if parts else ""


def _spot_why(inv: api.Inventory, x: int, y: int) -> str:
    """Why nothing can go to (x, y) of ``inv`` ("" when a stack can): an open, empty, unbroken
    slot."""
    if (x, y) not in set(inv.valid):
        return "is not open"
    if (x, y) in ie._occupied(inv):
        return "holds a stack"
    if (x, y) in ie.broken_slots(inv):
        return "is broken (repair it first)"
    return ""


def _why(inv: api.Inventory, x: int, y: int, stack: Stack, data: GameData | None) -> str:
    return _spot_why(inv, x, y) or _taken(inv, stack, data)


def _top(top: int | None, dst: api.Inventory, stack: Stack, clip: Stacks,
         option: object) -> int | None:
    """The target's stack limit ``top`` (from the game's rules or a stack like it), else the
    stack's own when it came from the same kind of inventory under the same stack rules."""
    if top is None and (dst.context, dst.stack_group) == (clip.context, clip.stack_group) \
            and option == clip.option and isinstance(stack.max_amount, int) \
            and stack.max_amount > 0:
        return stack.max_amount
    return top


def _whole(amount: object) -> bool:
    """Whether a stack's amount is one the game keeps: a whole number above 0 (CWE-1284:
    another editor's text, true or -5 once went in unchecked)."""
    return isinstance(amount, int) and not isinstance(amount, bool) and amount > 0


def _too_many(top: int | None, stack: Stack) -> str:
    if top is None:
        return "Savecraft does not know how many fit in a stack there"
    if not _whole(stack.amount):
        return "its amount is not a whole number above 0"
    if stack.amount > top:
        return f"only {top:,} fit in a stack there"
    return ""


def preview(inv: api.Inventory, at: tuple[int, int], clip: Stacks, data: GameData | None,
            most: Callable[[str, str | None], int | None] | None = None,
            option: object = None, empty_only: bool = False, pair=(),
            ship_class: str | None = None) -> list[tuple[int, int, str]]:
    """Where each stack of ``clip`` would go, pasted at ``at`` of ``inv``, and why it cannot
    ("" when it can): what the grid marks before a paste (picking a target cell
    highlights the cells that will be overwritten). ``most(item,
    kind)``: the target's stack limit, with ``option`` its save's stack-limit setting; checked
    too when given. ``empty_only``: where Shift+V would put them (Shift held).
    ``pair`` (the owner's other inventory) and ``ship_class``: what tells whether technology
    may be installed there (:func:`inventory_edits.install_refused`)."""
    out, adding = [], []
    clip, _left = packable(inv, clip, data, pair, ship_class)   # as the paste leaves them out
    places = spots(inv, at, clip, empty_only)
    # Shift+V would refuse: fewer empty slots than stacks
    short = (f"{len(places)} empty slots for {len(clip.stacks)} stacks"
             if len(places) < len(clip.stacks) else "")
    for s, (x, y) in zip(clip.stacks, places):
        tech = _technology(inv, s, data, x, y, pair, ship_class, adding)
        if tech is not None:
            why = short or _spot_why(inv, x, y) or tech[0]
            if tech[2] is not None:
                adding.append(tech[2])
        else:
            why = short or _why(inv, x, y, s, data)
            if not why and most is not None:
                why = _too_many(_top(most(s.item, s.kind), inv, s, clip, option), s)
        out.append((x, y, why))
    return out


#: What every paste gives a stack anew (its place and its limit there): a clip that lacks one
#: is not asked about it.
_SET_ANEW = ("Index", "MaxAmount")
#: A stack's own fields: what other stacks hold there says nothing of this one, so one it lacks
#: is never filled from them; the game reads it as its default.
_OWN = ("Id", "Amount", "DamageFactor", "FullyInstalled", "AddedAutomatically")
#: How many field names a question names before "and N more".
_NAMED = 5
#: How long a value filled in is shown in a question, at most.
_SHOWN = 40


def _own_stacks(root: dict) -> dict:
    """The stacks the save ``root`` holds, as it keeps them, by kind (Substance, Product,
    Technology): what a stack of another game version is fitted to."""
    out: dict = {}
    for inv in api.inventories_of(root):
        nodes = ie._node(root, tuple(inv.where) + ("Slots",))
        if not isinstance(nodes, list):
            continue
        for slot in inv.slots:
            node = nodes[slot.number] if slot.number < len(nodes) else None
            if isinstance(node, dict):
                out.setdefault(slot.kind, []).append(node)
    return out


def _same(a: object, b: object) -> bool:
    """Whether two values of a save are one value: 0 and 0.0 are, true and 1
    are not."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _filled(node: dict, pool: list, path: tuple, kind_wide: bool, anew: set, own: set,
            added: list, unset: list) -> dict:
    """``node`` with every field each stack of ``pool`` (the save's own) holds and it lacks,
    in the save's order. ``kind_wide``: the pool is the save's stacks of its kind, two or more,
    so a value they all hold is the kind's (a single stack's could be its own): such a field is
    filled with it (``added``: its place and value). Any other one is left out, for the game to
    read as its default (``unset``), and nothing is guessed: a stack's own fields
    (``own``) always. A field the paste gives anew (``anew``) takes the first stack's, as a
    place holder. A field only some of them hold is not missing."""
    out = {}
    for k in pool[0]:
        if k in node:
            v = node[k]
            theirs = [p.get(k) for p in pool]
            if k not in anew and isinstance(v, dict) \
                    and all(isinstance(t, dict) and t for t in theirs):
                v = _filled(v, theirs, path + (k,), kind_wide, set(), set(), added, unset)
            out[k] = v
        elif all(k in p for p in pool):
            if k in anew:
                out[k] = _copy.deepcopy(pool[0][k])
            elif kind_wide and k not in own and all(_same(pool[0][k], p[k]) for p in pool[1:]):
                out[k] = _copy.deepcopy(pool[0][k])
                added.append((path + (k,), pool[0][k]))
            else:
                unset.append(path + (k,))
    out.update((k, v) for k, v in node.items() if k not in out)
    return out


def _short(value: object) -> str:
    from . import share                 # as fitted: the save's keys by their names
    if isinstance(value, dict):
        return "{" + ", ".join(f"{share.field_words(k)}: {_short(v)}"
                               for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_short(v) for v in value) + "]"
    return json.dumps(value)


def _value_words(value: object) -> str:
    """A value filled in, as a question shows it, cut short (a dict's or a list's
    too)."""
    text = _short(value)
    return f" ({text if len(text) <= _SHOWN else text[:_SHOWN - 3] + '...'})"


def _rebuilt(dst: api.Inventory, stack: Stack, data: GameData | None) -> bool:
    """Whether a paste into ``dst`` makes ``stack``'s slot anew, as the game makes one
    (:func:`_technology`): a technology packed, a package installed. None of the clip's fields
    goes in, so none is fitted nor asked about."""
    tech = ie.tech_of(stack.item, stack.kind, data)
    return tech is not None and tech.packaged == ie.installs_into(dst)


def _named(names: list[str]) -> str:
    shown = ", ".join(names[:_NAMED])
    return shown + (f" and {len(names) - _NAMED} more" if len(names) > _NAMED else "")


def shaped_stacks(root: dict, nodes: list, kind: str) -> list:
    """Stacks Savecraft makes (``nodes``: the fields the game data names, in the save's
    spelling) in the shape the save ``root`` keeps its stacks of ``kind`` in (a field a newer
    game adds to stacks was once missing on them): a field the save keeps on no stack is
    left out; one its stacks of that kind all hold, with one value, is filled with it, and any
    other is left for the game to give its default, as a paste fits a stack (:func:`_filled`);
    in the save's order."""
    from . import share                 # share reads the clipboard's files: no import cycle
    parent, allowed = share._key("Slots"), share._allowed(root)
    pool = _own_stacks(root).get(kind) or []
    anew = {share._key(n) for n in _SET_ANEW}
    mine = {share._key(n) for n in _OWN}
    out = []
    for node in nodes:
        node = share._upgraded(node, None, parent, allowed, (), set(), set())
        if isinstance(node, dict) and pool:
            node = _filled(node, pool, (), len(pool) > 1, anew, mine, [], [])
        out.append(node)
    return out


def fitted(root: dict, clip: Stacks, data: GameData | None, *, base: int | None = None,
           newer: bool | None = False, where: tuple | None = None) -> tuple[Stacks, str]:
    """``clip``, copied from a save of another game version, in the shape the save ``root``
    keeps its stacks in (the fields compared on the spot: filled, and asked), and the question
    to ask first ("" when nothing changed): a field the save keeps nowhere is dropped; a field
    the save's stacks all hold and the clip's lack (a field the newer game added) is filled with
    the value every stack of its kind holds there, when that is the kind's (:func:`_filled`),
    else left for the game to read as its default; a value of a kind the save never holds there,
    or an item the game data does not know, refuses the paste. ``where``: the inventory it goes
    into, where a stack made anew (:func:`_rebuilt`) is not fitted. The question names the
    clip's game version ``base``
    against the save's (``newer``: clipboard.paste_fit's, None when the save's is not known)."""
    from . import share                 # share reads the clipboard's files: no import cycle
    allowed, held = share._allowed(root), share.kinds(root)
    parent = share._key("Slots")
    own = _own_stacks(root)
    every = [n for nodes in own.values() for n in nodes]
    anew = {share._key(n) for n in _SET_ANEW}
    mine = {share._key(n) for n in _OWN}
    dst = ie.inventory(root, where) if where is not None else None
    stacks, dropped, unknown, added, unset = [], set(), [], [], []
    for stack in clip.stacks:
        node = stack.node
        if dst is None or not _rebuilt(dst, stack, data):
            node = share._upgraded(node, None, parent, allowed, (), set(), dropped)
            # what the save's stacks of its kind hold, else what all its stacks do (never
            # filled from those)
            kin = own.get(stack.kind, []) if stack.kind else []
            pool = kin or every
            if isinstance(node, dict) and pool:
                node = _filled(node, pool, (), len(kin) > 1, anew, mine, added, unset)
            odd = share.odd_field(node, parent, held)
        else:
            odd = None
        if odd is not None:
            raise EditError(f"A stack on the clipboard holds its {share.field_words(odd)} as "
                            f"another kind of value than this save keeps there, so nothing was "
                            f"pasted.")
        if data is not None and stack.item and data.item(stack.item, stack.kind) is None \
                and stack.item not in unknown:
            unknown.append(stack.item)
        stacks.append(Stack(node, stack.item, stack.kind, stack.amount, stack.max_amount,
                            stack.dx, stack.dy))
    if unknown:
        shown = ", ".join(unknown[:5]) + (" ..." if len(unknown) > 5 else "")
        raise EditError(f"The clipboard holds what this game version does not know ({shown}), "
                        f"so nothing was pasted.")
    lines = []
    if added:
        # each field once, with the value it gets (the question says what is added)
        filled = {share.field_words(at[-1]) + _value_words(v): None for at, v in added}
        lines.append(f"Added, as every stack of its kind here holds it: {_named(list(filled))}.")
    if unset:
        left = {share.field_words(at[-1]): None for at in unset}
        lines.append(f"Left to the game's default: {_named(list(left))}.")
    if dropped:
        gone = {share.field_words(at[-1]): None for at in sorted(dropped, key=str)}
        lines.append(f"Left out, as this save keeps it nowhere: {_named(list(gone))}.")
    lead = share.version_lead("What the clipboard holds", newer, base)
    ask = (f"{lead}, so it is fitted to this save's stacks first.\n" + "\n".join(lines)
           + "\nPaste it?") if lines else ""
    return Stacks(tuple(stacks), clip.context, clip.stack_group, clip.option,
                  clip.inventory), ask


def move_across(root: dict, ref: ie.SlotRef, where: tuple, x: int, y: int,
                data: GameData | None) -> Edit:
    """A stack dragged onto the free slot (x, y) of another inventory of the same save: an
    archived package onto a technology inventory is unpacked and installed there, an installed
    technology onto an inventory for items goes as its package, as Paste does it (and refused
    where Paste refuses, with why), but moved: it leaves its slot in the same change, so one
    Undo puts both back. Any other stack moves as Move to does."""
    src, slot = ie._slot(root, ref)
    if tuple(where) == tuple(src.where):
        return ie.move(root, ref, x, y, data)
    dst = ie.inventory(root, where)
    node = ie._node(root, ie._where_slot(src, slot))
    stack = Stack(_copy.deepcopy(node), slot.item, slot.kind, slot.amount, slot.max_amount, 0, 0)
    pair = ie.owner_pair(dst, ie.inventories(root))
    kind = ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None
    tech = _technology(dst, stack, data, x, y, pair, kind)
    if tech is None:
        return ie.move_to(root, ref, where, x, y, data)
    label = ie._label(data, slot.item, slot.kind)
    why, new, installs = tech
    if why:
        raise EditError(f"{label}: {why} Nothing was moved.")
    why = _spot_why(dst, x, y)
    if why:
        raise EditError(f"Column {x + 1}, row {y + 1} of {ie._name(dst, root)} {why}. "
                        "Nothing was moved.")
    ask = ie.group_warning((dst, *pair), [installs] if installs is not None
                           and installs.seed is not None else [], data)
    how = "install" if installs is not None and stack.kind != "Technology" else \
        "pack" if installs is None else "move"
    return ie.mirrored(root, Edit(
        f"{how} {label} from {ie._name(src, root)} into {ie._name(dst, root)}",
        (api.Remove(ie._where_slot(src, slot)),
         api.Insert(tuple(dst.where) + ("Slots",), len(dst.slots), api.dumps(new))), ask))


@ie.walks_once
def move_many_across(root: dict, refs: list, where: tuple, dragged: ie.SlotRef, x: int, y: int,
                     data: GameData | None) -> Edit:
    """Several technologies, or archived packages, of one inventory dragged together onto another
    of the same save, each as :func:`move_across` moves one. They keep their arrangement round
    ``dragged``, dropped on (x, y), when every one lands on a free slot; else they go into the
    free slots in order. One change (one Undo puts them all back), all or none, but for
    technology the game does not pack: it stays where it is (:func:`staying`)."""
    found = [ie._slot(root, ref) for ref in refs]
    src = found[0][0]
    if any(i.where != src.where for i, _s in found) or tuple(where) == tuple(src.where):
        raise EditError("Those stacks are not in one inventory. Nothing was moved.")
    dst = ie.inventory(root, where)
    slots = ie._node(root, tuple(dst.where) + ("Slots",))
    if not isinstance(slots, list):
        raise EditError("Savecraft could not find this inventory where it expected it in the "
                        "save. Nothing was moved.")
    pair = ie.owner_pair(dst, ie.inventories(root))
    kind = ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None
    whys = _left_out(dst, [(s.item, s.kind, ie._node(root, ie._where_slot(src, s)))
                           for _i, s in found], data, pair, kind)
    going = [f for f, why in zip(found, whys) if not why]
    found = going or found              # none goes: refused below, with why
    places = [(s.x + x - dragged.x, s.y + y - dragged.y) for _i, s in found]
    if any(_spot_why(dst, *at) for at in places):
        places = [at for at in empty_slots(dst) if not _spot_why(dst, *at)]
        if len(places) < len(found):
            raise EditError(f"{ie._name(dst, root)} has {len(places)} empty "
                            f"slot{'s' if len(places) != 1 else ''}, and {len(found)} were "
                            "dragged. Nothing was moved.")
    pair = ie.owner_pair(dst, ie.inventories(root))
    kind = ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None
    added, adding, changes = [], [], []
    for (_i, slot), (cx, cy) in zip(found, places):
        node = ie._node(root, ie._where_slot(src, slot))
        stack = Stack(_copy.deepcopy(node), slot.item, slot.kind, slot.amount, slot.max_amount,
                      0, 0)
        label = ie._label(data, slot.item, slot.kind)
        tech = _technology(dst, stack, data, cx, cy, pair, kind, adding)
        if tech is None:
            raise EditError(f"{label} is no technology: only technology and its packages are "
                            "dragged there together. Nothing was moved.")
        why, new, installs = tech
        if why:
            raise EditError(f"{label}: {why} Nothing was moved.")
        added.append(new)
        if installs is not None:
            adding.append(installs)
        changes.append(api.Remove(ie._where_slot(src, slot)))
    ask = ie.group_warning((dst, *pair), [t for t in adding if t.seed is not None], data)
    # the slots list set whole, as a paste of several sets it
    changes.append(api.Replace(tuple(dst.where) + ("Slots",),
                               api.dumps(_copy.deepcopy(slots) + added)))
    return ie.mirrored(root, Edit(
        f"{'install' if adding else 'pack'} {len(found)} "
        f"technolog{'y' if len(found) == 1 else 'ies'} from "
        f"{ie._name(src, root)} into {ie._name(dst, root)}", tuple(changes), ask))


@ie.walks_once
def staying(root: dict, refs: list, where: tuple, data: GameData | None) -> list:
    """(name, why) of what :func:`move_many_across` leaves where it is: it cannot go there
    (the game does not pack it, or the inventory does not install it); none when all would
    stay (that move is refused)."""
    dst = ie.inventory(root, where)
    found = [ie._slot(root, ref) for ref in refs]
    pair = ie.owner_pair(dst, ie.inventories(root))
    kind = ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None
    whys = _left_out(dst, [(s.item, s.kind, ie._node(root, ie._where_slot(src, s)))
                           for src, s in found], data, pair, kind)
    if all(whys):
        return []
    return [(ie._label(data, s.item, s.kind), why) for (_src, s), why in zip(found, whys) if why]


def paste(root: dict, where: tuple, at: tuple[int, int] | None, clip: Stacks,
          data: GameData | None, *, same_save: bool, empty_only: bool = False,
          most: Callable[..., int | None] | None = None) -> Edit:
    """The edit that pastes ``clip`` into the inventory at ``where`` of the decoded save
    ``root``: from the cell ``at`` in the arrangement copied, or (``empty_only``) into its
    empty open slots in order. ``same_save``: the stacks came from this save (an item the game
    only tolerates twice asks first). ``most``: the target's stack limit (tests);
    :func:`inventory_edits.known_max` by default. Technology the game does not pack is left out
    where it would go packed (:func:`packable`); the rest all or nothing: refused with why."""
    dst = ie.inventory(root, where)
    clip, _left = packable(dst, clip, data, ie.owner_pair(dst, ie.inventories(root)),
                           ie.ship_class(data, ie.model_of(root, dst))
                           if dst.owner == "ship" else None)
    limit = most or ie.known_max
    places = spots(dst, at, clip, empty_only)
    if len(places) < len(clip.stacks):
        free = len(empty_slots(dst))
        raise EditError(f"{ie._name(dst, root)} has {free} empty slot{'s' if free != 1 else ''}; "
                        f"the clipboard holds {len(clip.stacks)} stacks. Nothing was pasted.")
    slots = ie._node(root, tuple(dst.where) + ("Slots",))
    if not isinstance(slots, list):
        raise EditError("Savecraft could not find this inventory where it expected it in the "
                        "save: the save may have changed since it was read. Nothing was "
                        "changed.")
    added, asks, adding = [], [], []
    pair = ie.owner_pair(dst, ie.inventories(root))
    kind = ie.ship_class(data, ie.model_of(root, dst)) if dst.owner == "ship" else None
    for stack, (x, y) in zip(clip.stacks, places):
        label = ie._label(data, stack.item, stack.kind)
        tech = _technology(dst, stack, data, x, y, pair, kind, adding)
        why = tech[0] if tech is not None else _taken(dst, stack, data)
        if why:
            raise EditError(f"{label}: {why} Nothing was pasted." if tech is not None
                            else f"{why} Nothing was pasted.")
        why = _spot_why(dst, x, y)
        if why:
            # the empty slots would take them: say so (the live saves: half the pastes in
            # their arrangement fell on a stack or a closed slot)
            hint = (" Shift+V puts them in the empty slots instead."
                    if not empty_only and len(empty_slots(dst)) >= len(clip.stacks) else "")
            raise EditError(f"{label} would go to column {x + 1}, row {y + 1}, which {why}. "
                            f"Nothing was pasted.{hint}")
        if tech is not None:                # installed, or packed: the slot it becomes
            added.append(tech[1])
            if tech[2] is not None:
                adding.append(tech[2])
            continue
        top = _top(limit(root, dst, stack.item, stack.kind, data), dst, stack, clip,
                   ie.stack_option(root, dst))
        if top is None:
            raise EditError(f"Savecraft does not know how many {label} fit in a stack in "
                            f"{ie._name(dst, root)}. Nothing was pasted.")
        if not _whole(stack.amount):
            raise EditError(f"{label} on the clipboard holds an amount the game does not keep "
                            f"(a whole number above 0). Nothing was pasted.")
        if stack.amount > top:
            raise EditError(f"Only {top:,} {label} fit in a stack in {ie._name(dst, root)}; the "
                            f"clipboard holds {stack.amount:,}. Nothing was pasted.")
        if same_save:
            asks.append(ie._twice_refused(SimpleNamespace(item=stack.item, kind=stack.kind),
                                          data))
        # one the game never holds (added with Show non-item items): asked, as Add item asks
        never = ie.add_refused(dst, stack.item, stack.kind, data) if data is not None else None
        if never and not ie.add_refused(dst, stack.item, stack.kind, data, tolerated=True):
            asks.append(f"{label}: {never} Paste it anyway? The game may drop it when it "
                        "loads the save.")
        node = _copy.deepcopy(stack.node)
        if not isinstance(node, dict):
            raise EditError("What the clipboard holds is not a stack. Nothing was pasted.")
        node[ie._key("Index")] = json.loads(ie._index_raw(x, y))
        node[ie._key("MaxAmount")] = top
        added.append(node)
    # the slots list set whole, each slot there kept as it is and the new ones after it: the
    # core puts no two elements in at one point of one list in one change (savepatch.apply)
    # more upgrade modules of a group than the game keeps working: asked, never refused (only
    # a warning)
    asks.append(ie.group_warning((dst, *pair), [t for t in adding if t.seed is not None], data))
    ask = next((a for a in asks if a), "")
    whole = api.Replace(tuple(dst.where) + ("Slots",), api.dumps(_copy.deepcopy(slots) + added))
    return ie.mirrored(root, Edit(f"paste {words(clip, data)} into {ie._name(dst, root)}",
                                  (whole,), ask))
