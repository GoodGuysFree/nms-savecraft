"""A save's Starship Archive, the freighter's cold storage for ships (from the
game's own rules, game 7.16).

``PlayerStateData.ArchivedShipOwnership`` is a fixed list of 18 records per context. A record
is a whole ship (``Ownership``, as ``ShipOwnership`` keeps one) with its look
(``Customisation``), its colour flag (``UsesLegacyColours``) and three fields the archive's
cards show (``ArchivedName``, ``ArchivedClass``, ``ArchivedInventoryClass``). A record is
filled when its model is set. The game keeps the list dense: it adds at the first empty
record and takes one out by moving the later ones down, so a record after a gap would make
the game take out the wrong ship. Savecraft keeps it dense too and refuses to work on one
with a gap.

Archiving (the game's ARCHIVE SHIP) empties the ship's inventory and cargo; its technology
stays with it. Corvettes are never archived. Restoring puts the ship into the lowest empty
ship slot. No Tk here.
"""
from __future__ import annotations

import copy as _copy
import json
from dataclasses import dataclass

from nms_save_vault.core import api

from . import copies
from .edits import Edit, EditError, psd_path
from .shipslots import ABOARD, CORVETTE_MODEL

LIST = "ArchivedShipOwnership"
SIZE = 18
#: Where the game's own ship models are: a model outside it is deleted when restored.
SPACECRAFT = "MODELS/COMMON/SPACECRAFT/"
#: The class a record names when its model's is not known (only its card shows it).
FALLBACK_CLASS = "Fighter"
#: An empty record as the game writes one, readable keys.
_EMPTY_INVENTORY = {"Slots": [], "ValidSlotIndices": [], "Class": {"InventoryClass": "C"},
                    "StackSizeGroup": {"InventoryStackSizeGroup": "Default"},
                    "BaseStatValues": [], "SpecialSlots": [], "Width": 0, "Height": 0,
                    "IsCool": False, "Name": "", "Version": 0, "NumSlotsFromTech": 0}
EMPTY_RECORD = {
    "Ownership": {"Name": "",
                  "Resource": {"Filename": "", "Seed": [False, "0x0"],
                               "ProceduralTexture": {"Samplers": []}, "AltId": ""},
                  "Inventory": _EMPTY_INVENTORY, "Inventory_Cargo": _EMPTY_INVENTORY,
                  "Inventory_TechOnly": _EMPTY_INVENTORY,
                  "InventoryLayout": {"Slots": 10, "Seed": [True, "0x1"], "Level": 1},
                  "Location": 0, "Position": [0.0, 0.0, 0.0, -1.0],
                  "Direction": [0.0, 0.0, 0.0, -1.0], "VehicleCargo": []},
    "Customisation": {"SelectedPreset": "^",
                      "CustomData": {"DescriptorGroups": [], "PaletteID": "^", "Colours": [],
                                     "TextureOptions": [], "BoneScales": [], "Scale": 1.0}},
    "UsesLegacyColours": False, "ArchivedName": "",
    "ArchivedClass": {"ShipClass": "Freighter"}, "ArchivedInventoryClass": {"InventoryClass": "C"}}
#: What the game leaves of the empty record when it archives a ship (it does not write them).
_KEPT_EMPTY = ("Location", "Position", "Direction", "VehicleCargo")
#: The inventories archiving empties; the third, the technology, stays whole.
_EMPTIED = ("Inventory", "Inventory_Cargo")
_ALL_INVENTORIES = ("Inventory", "Inventory_Cargo", "Inventory_TechOnly")


@dataclass(frozen=True)
class Archived:
    at: int                     # its place in the list
    name: str                   # as the archive's card shows it
    ship_class: str             # Fighter, Royal...: ArchivedClass
    inventory_class: str        # S, A, B, C: ArchivedInventoryClass
    model: str
    seed: str                   # "0x..." as the save has it ("" when none)
    legacy: bool = False        # UsesLegacyColours: its picture's colours
    custom: dict | None = None  # its fabricator look (Customisation.CustomData), when chosen


@dataclass(frozen=True)
class Archive:
    context: str
    records: tuple[Archived, ...]   # the filled ones, in their order
    size: int                       # how long the save's list is (18; 0: none)
    gap: bool                       # a filled record after an empty one
    # the save owns a freighter: its fleet terminal is the only way into the archive
    freighter: bool = True

    @property
    def full(self) -> bool:
        return len(self.records) >= self.size


def _k(name: str) -> str:
    return copies._key(name)


def _named(value: dict) -> dict:
    """``value`` (readable keys) in the save's own keys."""
    return json.loads(api.dumps_named(value))


def _filled(record: object) -> bool:
    model = api.get(record, "Ownership", "Resource", "Filename")
    return isinstance(model, str) and bool(model.strip())


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def archive_of(root: dict, context: str = "base") -> Archive:
    """The Starship Archive of ``root``'s ``context``; a save with no such context, or one
    from before the archive, reads as an empty archive of size 0."""
    try:
        psd = copies._node(root, psd_path(root, context))
    except EditError:
        return Archive(context, (), 0, False)
    records = api.items(psd, LIST)
    out, gap, seen_empty = [], False, False
    for at, record in enumerate(records):
        if not _filled(record):
            seen_empty = True
            continue
        gap = gap or seen_empty
        seed = api.get(record, "Ownership", "Resource", "Seed")
        name = _text(api.get(record, "ArchivedName")) or _text(
            api.get(record, "Ownership", "Name"))
        custom = api.get(record, "Customisation", "CustomData")
        out.append(Archived(at, name, _text(api.get(record, "ArchivedClass", "ShipClass")),
                            _text(api.get(record, "ArchivedInventoryClass", "InventoryClass")),
                            _text(api.get(record, "Ownership", "Resource", "Filename")),
                            seed[1] if isinstance(seed, list) and len(seed) == 2
                            and isinstance(seed[1], str) else "",
                            api.get(record, "UsesLegacyColours") is True,
                            custom if _customised(custom) else None))
    model = api.get(psd, "CurrentFreighter", "Filename")
    return Archive(context, tuple(out), len(records), gap,
                   isinstance(model, str) and bool(model.strip()))


def _customised(custom: object) -> bool:
    """A fabricator look: parts, colours or textures chosen (saveindex._customised)."""
    return isinstance(custom, dict) and any(
        api.items(custom, f) for f in ("DescriptorGroups", "Colours", "TextureOptions"))


def _usable(root: dict, context: str) -> tuple[tuple, dict, list, Archive]:
    at = psd_path(root, context)
    psd = copies._node(root, at)
    records = api.items(psd, LIST)
    a = archive_of(root, context)
    if not records:
        raise EditError("This save has no Starship Archive (an older game made it).")
    if a.gap:
        raise EditError("The Starship Archive of this save has an empty place between its "
                        "ships, which the game does not expect, so Savecraft leaves it alone.")
    return at, psd, records, a


def _empty_record(records: list, n: int) -> dict:
    """An empty record in the save's own shape: one of its own when it has one, else the
    game's, cut to the fields its filled records keep (older saves lack ``VehicleCargo``)."""
    own = next((r for r in records[n:] if isinstance(r, dict) and not _filled(r)), None)
    if own is not None:
        return _copy.deepcopy(own)
    empty = _named(EMPTY_RECORD)
    shape = records[-1] if records and isinstance(records[-1], dict) else empty
    out = {k: v for k, v in empty.items() if k in shape}
    owner, theirs = _k("Ownership"), shape.get(_k("Ownership"))
    if isinstance(theirs, dict) and isinstance(out.get(owner), dict):
        out[owner] = {k: v for k, v in out[owner].items() if k in theirs}
    return out


def _shift_out(at: tuple, records: list, j: int, n: int) -> list:
    """The changes that take record ``j`` out of the dense list of ``n``: the later ones move
    down by one and the last place is left empty (the game's DESTROY STARSHIP)."""
    changes = [api.Replace(at + (LIST, k), api.dumps(records[k + 1])) for k in range(j, n - 1)]
    changes.append(api.Replace(at + (LIST, n - 1), api.dumps(_empty_record(records, n))))
    return changes


def _record_at(a: Archive, j: object) -> Archived:
    found = next((r for r in a.records if r.at == j), None) if isinstance(j, int) \
        and not isinstance(j, bool) else None
    if found is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    return found


def _quoted(name: str, fallback: str) -> str:
    return f"'{name}'" if name else fallback


def _items_in(entry: object) -> int:
    return sum(len(api.items(api.get(entry, inv), "Slots")) for inv in _EMPTIED)


def archive(root: dict, slot: int, context: str = "base", *, shown_name: str = "",
            class_of=None) -> Edit:
    """The edit that moves the ship in ship slot ``slot`` into the Starship Archive, as the
    game's ARCHIVE SHIP does: a copy of the ship with its inventory
    and cargo emptied (its technology kept), its look and colour flag, and the three fields
    the archive shows, at the end of the archive; the slot left empty as the game leaves one;
    the ship flown moved to the first other ship when it was this one. ``shown_name``: the
    name the game gives the ship (the archive shows it); ``class_of(model)``: its class
    (Fighter, Royal...), None when not known."""
    at, psd, records, a = _usable(root, context)
    entries = api.items(psd, "ShipOwnership")
    if not (isinstance(slot, int) and not isinstance(slot, bool) and 0 <= slot < len(entries)):
        raise EditError("That save has no such ship slot.")
    entry = entries[slot]
    if copies.is_empty(entry):
        raise EditError("That slot is empty: there is no ship to archive.")
    model = _text(api.get(entry, "Resource", "Filename")).strip()
    name = shown_name or _text(api.get(entry, "Name"))
    said = _quoted(name, f"the ship in slot {slot + 1}")
    cls = class_of(model) if class_of is not None else None
    # the game refuses by class: its corvette model, or any it classes so
    if model.upper() == CORVETTE_MODEL or cls == "Corvette":
        raise EditError("The game does not keep corvettes in the Starship Archive.")
    others = [i for i, e in enumerate(entries) if i != slot and not copies.is_empty(e)]
    if not others:
        raise EditError("This is the only ship in that save: the game keeps at least one ship "
                        "out of the archive.")
    if a.full:
        raise EditError(f"The Starship Archive of that save is full ({a.size} ships).")
    if api.get(psd, "CorvetteEditAssociatedShipIndex") == slot:
        raise EditError("The corvette workshop holds a draft for this slot: finish or cancel it "
                        "in the game first.")
    spawn = copies._node(root, at[:-1] + ("SpawnStateData",))
    primary = api.get(psd, "PrimaryShip")
    if primary == slot and api.get(spawn, "LastKnownPlayerState") in ABOARD:
        raise EditError("You are aboard this ship in that save. Leave it in the game and save "
                        "first.")
    asset = next((x for x in api.assets_of(root) if x.context == context
                  and x.kind == "ship" and x.index == slot), None)
    if asset is not None and copies.eggs_held(root, asset):
        raise EditError("This ship holds an egg's item, and archiving empties its inventory: "
                        "take the egg out first (Egg out, on the Assets page).")
    n = len(a.records)
    record = _empty_record(records, n)
    owner = _copy.deepcopy(entry)
    for inv in _EMPTIED:
        node = owner.get(_k(inv))
        if isinstance(node, dict) and _k("Slots") in node:
            node[_k("Slots")] = []
    kept = record.get(_k("Ownership"))
    for field in _KEPT_EMPTY:
        if isinstance(kept, dict) and _k(field) in kept:
            owner[_k(field)] = _copy.deepcopy(kept[_k(field)])
    record[_k("Ownership")] = owner
    look = _look(psd, slot)
    if look is not None and _k("Customisation") in record:
        record[_k("Customisation")] = _copy.deepcopy(look)
    flags = api.items(psd, "ShipUsesLegacyColours")
    if _k("UsesLegacyColours") in record:
        record[_k("UsesLegacyColours")] = flags[slot] is True if slot < len(flags) else False
    record[_k("ArchivedName")] = name
    record[_k("ArchivedClass")] = _named({"ShipClass": cls or FALLBACK_CLASS})
    inv_class = api.get(entry, "Inventory", "Class")
    if isinstance(inv_class, dict):
        record[_k("ArchivedInventoryClass")] = _copy.deepcopy(inv_class)
    # the slot left as the game keeps an empty one: the save's own empty entry where it has
    # one (as Delete ship... does), else this one cleared in place
    spare = next((e for i, e in enumerate(entries) if i != slot and copies.is_empty(e)), None)
    changes = [api.Replace(at + (LIST, n), api.dumps(record)),
               api.Replace(at + ("ShipOwnership", slot),
                           api.dumps(spare if isinstance(spare, dict) else _cleared(entry)))]
    if slot < len(flags) and flags[slot] is not False:
        changes.append(api.Replace(at + ("ShipUsesLegacyColours", slot), api.dumps(False)))
    changes += copies._look_change(at, psd, slot, None)
    if primary == slot:
        ships = [i for i in others if not _corvette(entries[i], class_of)]
        changes.append(api.Replace(at + ("PrimaryShip",), api.dumps((ships or others)[0])))
    used = _items_in(entry)
    # what is lost, never a count of items: one slot may hold a stack of thousands
    ask = (f"Archiving empties its inventory and cargo, as the game does: everything in them "
           f"is lost ({used} slot{'s' if used != 1 else ''} in use). Its technology stays with "
           f"it. Archive {said}?") if used else ""
    return Edit(f"archive the ship {said}" if name else f"archive the ship in slot {slot + 1}",
                tuple(changes), ask)


def _corvette(entry: object, class_of=None) -> bool:
    model = _text(api.get(entry, "Resource", "Filename")).strip()
    return model.upper() == CORVETTE_MODEL or (
        class_of is not None and class_of(model) == "Corvette")


def _look(psd: object, slot: int) -> dict | None:
    looks = api.items(psd, "CharacterCustomisationData")
    place = copies.look_index(slot)
    return looks[place] if place < len(looks) and isinstance(looks[place], dict) else None


def _cleared(entry: dict) -> dict:
    """``entry`` as the game leaves a ship slot it empties: no model, no seed, no name and
    nothing in its three inventories (the grids may stay)."""
    out = _copy.deepcopy(entry)
    res = out.get(_k("Resource"))
    if isinstance(res, dict):
        res[_k("Filename")] = ""
        res[_k("Seed")] = [False, "0x0"]
    if _k("Name") in out:
        out[_k("Name")] = ""
    for inv in _ALL_INVENTORIES:
        node = out.get(_k(inv))
        if isinstance(node, dict) and _k("Slots") in node:
            node[_k("Slots")] = []
    return out


def restore(root: dict, j: int, context: str = "base", *, slot: int | None = None) -> Edit:
    """The edit that takes the ship of archive record ``j`` (its place) out of the archive
    into a ship slot, as the game's RESTORE SHIP does: ``slot`` when
    given (it must be empty), else the lowest empty one; its look and colour flag with it; the
    later records moved down. The ship flown stays as it is."""
    at, psd, records, a = _usable(root, context)
    r = _record_at(a, j)
    record = records[j]
    if r.model.strip().upper() == CORVETTE_MODEL:
        raise EditError("This record holds a corvette, which the game never archives, so "
                        "Savecraft leaves it alone.")
    if not r.model.strip().upper().startswith(SPACECRAFT):
        raise EditError("This record's ship is not one the game flies: it would delete it when "
                        "it is put in a slot, so Savecraft leaves it alone.")
    if copies.seedless(api.get(record, "Ownership")):    # it would come back empty
        raise EditError(copies.SEEDLESS)
    entries = api.items(psd, "ShipOwnership")
    workshop = api.get(psd, "CorvetteEditAssociatedShipIndex")
    if slot is not None:
        if not (isinstance(slot, int) and not isinstance(slot, bool)
                and 0 <= slot < len(entries)):
            raise EditError("That save has no such ship slot.")
        if not copies.is_empty(entries[slot]):
            raise EditError("That slot holds a ship: an archived ship goes into an empty slot.")
        if workshop == slot:
            raise EditError("The corvette workshop holds a draft for that slot: choose another "
                            "one.")
    else:
        slot = next((i for i, e in enumerate(entries) if copies.is_empty(e) and i != workshop),
                    None)
        if slot is None and any(copies.is_empty(e) for e in entries):
            raise EditError("The only empty ship slot of that save is the one the corvette "
                            "workshop holds a draft for: finish or cancel it in the game first.")
        if slot is None:
            raise EditError("Every ship slot of that save is full: delete or archive a ship "
                            "first.")
    ship = record.get(_k("Ownership")) if isinstance(record, dict) else None
    if not isinstance(ship, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    changes = [api.Replace(at + ("ShipOwnership", slot), api.dumps(ship))]
    flags = api.items(psd, "ShipUsesLegacyColours")
    colour = api.get(record, "UsesLegacyColours")
    if isinstance(colour, bool) and slot < len(flags) and flags[slot] != colour:
        changes.append(api.Replace(at + ("ShipUsesLegacyColours", slot), api.dumps(colour)))
    look = api.get(record, "Customisation")
    changes += copies._look_change(at, psd, slot, look if isinstance(look, dict) else None)
    changes += _shift_out(at, records, j, len(a.records))
    said = _quoted(r.name, "the archived ship")
    return Edit(f"take {said} out of the Starship Archive into slot {slot + 1}",
                tuple(changes))


def delete(root: dict, j: int, context: str = "base") -> Edit:
    """The edit that deletes the ship of archive record ``j``, as the game's DESTROY
    STARSHIP does: the later records move down. Asked every time."""
    at, _psd, records, a = _usable(root, context)
    r = _record_at(a, j)
    said = _quoted(r.name, "this archived ship")
    ask = (f"Delete {said} from the Starship Archive of this save? Its technology goes with "
           f"it. The Vault keeps the save as it was before, and Undo puts it back.")
    return Edit(f"delete {said} from the Starship Archive",
                tuple(_shift_out(at, records, j, len(a.records))), ask)
