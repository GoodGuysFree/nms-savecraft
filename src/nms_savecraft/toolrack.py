"""A save's multi-tool rack storage (the multi-tool cold storage a
player reaches from a multi-tool rack built on any base; from the game's own rules, game 7.16).

``PlayerStateData.ArchivedMultitools`` is one fixed list of 18 records per context, shared by
every rack: a rack holds nothing itself, and a record names no rack. A record is a whole
multi-tool (``MultitoolData``, as ``Multitools`` keeps one, its Store and look included) and
three fields the rack's cards show (``ArchivedName``, ``ArchivedInventoryClass``,
``WeaponClass``). A record is filled when its ``Seed`` is valid and its model is set. The game
keeps the list dense, as the Starship Archive's: Savecraft keeps it so too and leaves one
with a gap alone. Unlike a ship, a stored multi-tool keeps everything. No Tk here.
"""
from __future__ import annotations

import copy as _copy
import json
from dataclasses import dataclass

from nms_save_vault.core import api

from . import copies, multitools
from .edits import Edit, EditError, psd_path

LIST = "ArchivedMultitools"
SIZE = 18
#: The type a record names when its model's is not known (only its card shows it).
FALLBACK_TYPE = "Pistol"
#: An empty record as the game writes one, readable keys.
EMPTY_RECORD = {
    "MultitoolData": {
        "ScreenData": {"ScreenOffset": [0.0, 0.0, 0.0], "ScreenRotation": [0.0, 0.0, 0.0, 0.0],
                       "ScreenScale": 1.0},
        "Store": {"Slots": [], "ValidSlotIndices": [], "Class": {"InventoryClass": "C"},
                  "StackSizeGroup": {"InventoryStackSizeGroup": "Default"}, "BaseStatValues": [],
                  "SpecialSlots": [], "Width": 0, "Height": 0, "IsCool": False, "Name": "",
                  "Version": 0, "NumSlotsFromTech": 0},
        "CustomisationData": {"DescriptorGroups": [], "PaletteID": "^", "Colours": [],
                              "TextureOptions": [], "BoneScales": [], "Scale": 1.0},
        "Resource": {"Filename": "", "Seed": [False, "0x0"], "ProceduralTexture": {"Samplers": []},
                     "AltId": ""},
        "Layout": {"Slots": 10, "Seed": [True, "0x1"], "Level": 1},
        "Seed": [False, "0x0"], "PrimaryMode": 0, "SecondaryMode": 0, "Name": "",
        "IsLarge": False, "UseLegacyColours": True},
    "ArchivedInventoryClass": {"InventoryClass": "C"},
    "WeaponClass": {"WeaponStatClass": "Pistol"},
    "ArchivedName": ""}


@dataclass(frozen=True)
class Stored:
    at: int                     # its place in the list
    name: str                   # as the rack's card shows it
    inventory_class: str        # S, A, B, C: ArchivedInventoryClass
    weapon_class: str           # Pistol, Rifle...: WeaponClass
    model: str
    seed: str                   # its own Seed, "0x..." ("" when none)
    tool: dict                  # MultitoolData, as the save has it (its picture's look)


@dataclass(frozen=True)
class Rack:
    context: str
    records: tuple[Stored, ...]     # the filled ones, in their order
    size: int                       # how long the save's list is (18; 0: none)
    gap: bool                       # a filled record after an empty one

    @property
    def full(self) -> bool:
        return len(self.records) >= self.size


def _k(name: str) -> str:
    return copies._key(name)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _seed(tool: object) -> str:
    seed = api.get(tool, "Seed")
    return seed[1] if isinstance(seed, list) and len(seed) == 2 and isinstance(seed[1], str) \
        else ""


def _filled(record: object) -> bool:
    tool = api.get(record, "MultitoolData")
    seed = api.get(tool, "Seed")
    return (isinstance(seed, list) and bool(seed) and seed[0] is True
            and bool(_text(api.get(tool, "Resource", "Filename")).strip()))


def rack_of(root: dict, context: str = "base") -> Rack:
    """The rack storage of ``root``'s ``context``; a save with no such context, or none of
    it, reads as an empty rack of size 0."""
    try:
        psd = copies._node(root, psd_path(root, context))
    except EditError:
        return Rack(context, (), 0, False)
    records = api.items(psd, LIST)
    out, gap, seen_empty = [], False, False
    for at, record in enumerate(records):
        if not _filled(record):
            seen_empty = True
            continue
        gap = gap or seen_empty
        tool = api.get(record, "MultitoolData")
        name = _text(api.get(record, "ArchivedName")) or _text(api.get(tool, "Name"))
        out.append(Stored(at, name,
                          _text(api.get(record, "ArchivedInventoryClass", "InventoryClass")),
                          _text(api.get(record, "WeaponClass", "WeaponStatClass")),
                          _text(api.get(tool, "Resource", "Filename")), _seed(tool),
                          tool if isinstance(tool, dict) else {}))
    return Rack(context, tuple(out), len(records), gap)


def _usable(root: dict, context: str) -> tuple[tuple, dict, list, Rack]:
    at = psd_path(root, context)
    psd = copies._node(root, at)
    records = api.items(psd, LIST)
    rack = rack_of(root, context)
    if not records:
        raise EditError("This save has no multi-tool rack storage (an older game made it).")
    if rack.gap:
        raise EditError("The multi-tool rack storage of this save has an empty place between "
                        "its multi-tools, which the game does not expect, so Savecraft leaves it "
                        "alone.")
    return at, psd, records, rack


def _empty_record(records: list, n: int) -> dict:
    """An empty record in the save's own shape: one of its own when it has one, else the
    game's, cut to the fields its records keep."""
    own = next((r for r in records[n:] if isinstance(r, dict) and not _filled(r)), None)
    if own is not None:
        return _copy.deepcopy(own)
    empty = json.loads(api.dumps_named(EMPTY_RECORD))
    shape = records[-1] if records and isinstance(records[-1], dict) else empty
    out = {k: v for k, v in empty.items() if k in shape}
    tool, theirs = _k("MultitoolData"), shape.get(_k("MultitoolData"))
    if isinstance(theirs, dict) and isinstance(out.get(tool), dict):
        out[tool] = {k: v for k, v in out[tool].items() if k in theirs}
    return out


def _shift_out(at: tuple, records: list, j: int, n: int) -> list:
    """The changes that take record ``j`` out of the dense list of ``n``: the later ones move
    down by one and the last place is left empty (the game's DESTROY MULTI-TOOL)."""
    changes = [api.Replace(at + (LIST, k), api.dumps(records[k + 1])) for k in range(j, n - 1)]
    changes.append(api.Replace(at + (LIST, n - 1), api.dumps(_empty_record(records, n))))
    return changes


def _record_at(rack: Rack, j: object) -> Stored:
    found = next((r for r in rack.records if r.at == j), None) if isinstance(j, int) \
        and not isinstance(j, bool) else None
    if found is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    return found


def _quoted(name: str, fallback: str) -> str:
    return f"'{name}'" if name else fallback


def _raw(value: object) -> bytes:
    """``value`` as the game writes a save (never with spaces)."""
    return api.dumps(value)


def _put_at(at: tuple, records: list, n: int, tool: dict, name: str, type_of) -> api.Replace:
    """The change that fills record ``n`` (the first free one) with the multi-tool ``tool``,
    whole and unchanged, and the three fields the rack's card shows, as the game's ARCHIVE
    MULTI-TOOL writes them."""
    record = _empty_record(records, n)
    record[_k("MultitoolData")] = _copy.deepcopy(tool)
    record[_k("ArchivedName")] = name
    inv_class = api.get(tool, "Store", "Class")
    if isinstance(inv_class, dict):
        record[_k("ArchivedInventoryClass")] = _copy.deepcopy(inv_class)
    model = _text(api.get(tool, "Resource", "Filename"))
    kind = (type_of(model, _seed(tool)) if type_of is not None else None) or FALLBACK_TYPE
    record[_k("WeaponClass")] = json.loads(api.dumps_named({"WeaponStatClass": kind}))
    return api.Replace(at + (LIST, n), _raw(record))


def _room(root: dict, context: str) -> tuple[tuple, list, Rack]:
    """The rack storage of ``context`` when a multi-tool may go into it: there is one, with
    no gap, and not full. Raises ``EditError`` saying why not."""
    at, _psd, records, rack = _usable(root, context)
    if rack.full:
        raise EditError(f"The multi-tool rack storage of that save is full ({rack.size} "
                        f"multi-tools).")
    return at, records, rack


def empty_tool(root: dict, context: str = "base") -> dict:
    """The multi-tool of the rack's first free record, as the save keeps an empty one: what a
    tool of another game version takes its missing fields from (share.checked_entry). Raises
    ``EditError`` when nothing may go into the rack (:func:`_room`)."""
    _at, records, rack = _room(root, context)
    tool = _empty_record(records, len(rack.records)).get(_k("MultitoolData"))
    if not isinstance(tool, dict):
        raise EditError("Savecraft could not read the multi-tool rack storage of that save, so "
                        "nothing was changed.")
    return tool


def put(root: dict, tool: dict, context: str = "base", *, shown_name: str = "",
        type_of=None, what: str = "") -> Edit:
    """The edit (worded ``what``) that puts the multi-tool ``tool``, a carried tool's whole
    entry from elsewhere (a paste), into the first free place of the rack storage, as
    :func:`store` writes one; the save's carried tools stay as they are. The rack's rules are
    :func:`store`'s: a rack with room and no gap, a tool with something in its Store and no
    egg's item. ``shown_name`` and ``type_of`` as :func:`store` takes them."""
    at, records, rack = _room(root, context)
    if not multitools.filled(tool):
        raise EditError("That is no multi-tool, so nothing goes into the rack.")
    model = api.get(tool, "Resource", "Filename")
    if isinstance(model, str) and multitools.NPC_STAFF in model.upper():
        # Take out leaves one alone: one put in could not come back out
        raise EditError("This is an NPC's staff, which the game never loads, so it does not go "
                        "into the rack.")
    if not api.items(api.get(tool, "Store"), "Slots"):
        raise EditError("This multi-tool has nothing in its Store, and the game drops such a "
                        "multi-tool when it comes back out of the rack. Put an item in its "
                        "Store first.")
    if copies.holds_egg(tool):
        raise EditError("This multi-tool holds an egg's item: take the egg out first (Egg out, "
                        "on the Assets page).")
    name = shown_name or _text(api.get(tool, "Name"))
    return Edit(what or f"put {_quoted(name, 'a multi-tool')} in the rack",
                (_put_at(at, records, len(rack.records), tool, name, type_of),))


def store(root: dict, index: int, context: str = "base", *, shown_name: str = "",
          type_of=None) -> Edit:
    """The edit that puts the multi-tool ``Multitools[index]`` into the rack storage, as the
    game's ARCHIVE MULTI-TOOL does: the whole tool, unchanged, at the
    end of the rack, with the three fields its card shows; the later tools move down a place
    so the list keeps no gap (``ActiveMultioolIndex`` follows its tool). The tool in use stays
    (make another one current first, as for a move to another save). ``shown_name``: the
    name the game gives it; ``type_of(model, seed)``: its type (Pistol, Rifle...), None when
    not known."""
    at, psd, records, rack = _usable(root, context)
    tools = list(api.items(psd, multitools.LIST))
    if not (isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(tools)):
        raise EditError("That save has no such multi-tool slot.")
    tool = tools[index]
    if not multitools.filled(tool):
        raise EditError("That slot is empty: there is no multi-tool to store.")
    if not api.items(api.get(tool, "Store"), "Slots"):        # a one-way trip
        raise EditError("This multi-tool has nothing in its Store, and the game drops such a "
                        "multi-tool when it comes back out of the rack. Put an item in its "
                        "Store first.")
    name = shown_name or _text(api.get(tool, "Name"))
    said = _quoted(name, "this multi-tool")
    if api.get(psd, multitools.ACTIVE) == index:
        raise EditError("This is the multi-tool in use in that save; make another one current "
                        "first, then store it.")
    if not any(multitools.filled(t) for i, t in enumerate(tools) if i != index):
        raise EditError("This is the only multi-tool in that save: the game keeps at least one "
                        "out of storage.")
    if rack.full:
        raise EditError(f"The multi-tool rack storage of that save is full ({rack.size} "
                        f"multi-tools).")
    if copies.holds_egg(tool):
        raise EditError("This multi-tool holds an egg's item: take the egg out first (Egg out, "
                        "on the Assets page).")
    n = len(rack.records)
    # out of the list with no gap left: the later ones move down a place, the save's own empty
    # entry to the end (as a move to another save does, copies.move_asset)
    own = next((t for t in reversed(tools) if not multitools.filled(t)), None)
    if own is None:
        own = json.loads(api.dumps_named(EMPTY_RECORD["MultitoolData"]))
        own = {k: v for k, v in own.items() if k in tool}
    kept = tools[:index] + tools[index + 1:] + [own]
    # only the places that change, so the window's dots mark those
    changes = [_put_at(at, records, n, tool, name, type_of)] + [
        api.Replace(at + (multitools.LIST, k), _raw(kept[k]))
        for k in range(index, len(tools)) if kept[k] != tools[k] or k == index]
    active = api.get(psd, multitools.ACTIVE)
    if isinstance(active, int) and not isinstance(active, bool) and active > index:
        changes.append(api.Replace(at + (multitools.ACTIVE,), api.dumps(active - 1)))
    return Edit(f"store the multi-tool {said} in the rack", tuple(changes))


def _truly_empty(record: object) -> bool:
    """A record that holds nothing at all: not filled, and no Store slot, seed or model left in
    it (one that only looks empty is never written over)."""
    if _filled(record):
        return False
    tool = api.get(record, "MultitoolData")
    seed = api.get(tool, "Seed")
    return (not api.items(api.get(tool, "Store"), "Slots")
            and not (isinstance(seed, list) and seed and seed[0] is True)
            and not _text(api.get(tool, "Resource", "Filename")).strip())


def close_gap(root: dict, context: str = "base") -> Edit:
    """The edit that closes the gaps of the rack storage (GGF 2026-12-31): every stored
    multi-tool moves down, in its order, over the empty places before it, and the empty places
    go to the end, as the game keeps the list. Refused, naming it, when a place counted empty
    still holds something (a Store, a seed or a model). Asked first."""
    at = psd_path(root, context)
    records = api.items(copies._node(root, at), LIST)
    rack = rack_of(root, context)
    if not rack.gap:
        raise EditError("The multi-tool rack storage has no empty place between its "
                        "multi-tools.")
    odd = [n for n, r in enumerate(records) if not _filled(r) and not _truly_empty(r)]
    if odd:
        raise EditError(f"Place {odd[0] + 1} of the multi-tool rack storage looks empty but "
                        f"still holds something, so Savecraft leaves the rack alone.")
    filled = [r for r in records if _filled(r)]
    order = filled + [r for r in records if not _filled(r)]
    changes = tuple(api.Replace(at + (LIST, n), api.dumps(r))
                    for n, (r, was) in enumerate(zip(order, records)) if r is not was)
    moved = sum(1 for n, r in enumerate(filled) if r is not records[n])
    ask = (f"Close the gap in the multi-tool rack storage? {moved} multi-tool"
           f"{'s' if moved != 1 else ''} move{'' if moved != 1 else 's'} down over the empty "
           f"place{'s' if len(records) - len(filled) != 1 else ''} before "
           f"{'them' if moved != 1 else 'it'}, in their order; nothing else changes. Not tried "
           f"in the game yet. The Vault keeps the save as it was before, and Undo puts it back.")
    return Edit(f"close the gap in the multi-tool rack storage ({moved} moved down)", changes, ask)


def take_out(root: dict, j: int, context: str = "base") -> Edit:
    """The edit that takes the multi-tool of rack record ``j`` (its place) out of the rack
    into the save's multi-tools, as the game's RESTORE MULTI-TOOL does:
    after the tools it has, unchanged; the later records move down. The tool in use stays
    as it is."""
    at, psd, records, rack = _usable(root, context)
    r = _record_at(rack, j)
    tool = api.get(records[j], "MultitoolData")
    if not isinstance(tool, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    said = _quoted(r.name, "the stored multi-tool")
    if multitools.NPC_STAFF in r.model.upper():
        raise EditError("This is an NPC's staff, which the game never loads, so Savecraft "
                        "leaves it alone.")
    if not api.items(api.get(tool, "Store"), "Slots"):
        raise EditError("This multi-tool has nothing in its Store, and the game drops such a "
                        "multi-tool when it next saves, so Savecraft leaves it in the rack.")
    tools = list(api.items(psd, multitools.LIST))
    free = next((i for i, t in enumerate(tools) if not multitools.filled(t)), None)
    if free is None:
        raise EditError(f"That save carries {len(tools)} multi-tools already, the most the game "
                        f"allows: store one in the rack first.")
    changes = [api.Replace(at + (multitools.LIST, free), _raw(tool))]
    changes += _shift_out(at, records, j, len(rack.records))
    return Edit(f"take {said} out of the multi-tool rack", tuple(changes))


def delete(root: dict, j: int, context: str = "base") -> Edit:
    """The edit that deletes the multi-tool of rack record ``j``, as the game's DESTROY
    MULTI-TOOL does: the later records move down. Asked every time."""
    at, _psd, records, rack = _usable(root, context)
    r = _record_at(rack, j)
    said = _quoted(r.name, "this stored multi-tool")
    ask = (f"Delete {said} from the multi-tool rack storage of this save? Everything in its "
           f"Store goes with it. The Vault keeps the save as it was before, and Undo puts it "
           f"back.")
    return Edit(f"delete {said} from the multi-tool rack",
                tuple(_shift_out(at, records, j, len(rack.records))), ask)
