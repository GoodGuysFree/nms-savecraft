"""Share a multi-tool, a ship, a squadron pilot, a companion or a frigate as a file (roadmap
phase 9): export it from a save, import it into a free slot of another (a frigate: onto the
end of its fleet), on this machine or a friend's.
No Tk here.

The file is JSON: what it is, the game's save version it comes from, and the entry exactly
as the save holds it (its field names hashed, as in the save). Every ship, multi-tool and
pilot of 30 real saves goes through this byte for byte (checked 2026-11-09). Its extension
says its kind (:data:`SUFFIXES`); every ``.sc`` file, and the first ones'
``.nmsasset.json``, is read as Savecraft's. A file is checked field by field before it is
imported: a file from someone else is not trusted. A file of an older game version is
always read: its entry is upgraded to the target save's shape, and the
user is asked when that changes it; a file of a newer game version is fitted the same way.
Only a file of a newer file format (a newer Savecraft's) is refused.
Files the other editors make are read too (:func:`read_foreign`): NomNom's (``.shp``,
``.mlt``, ``.sqd``; its own format and NMS Companion's) and goatfungus's (``.sh0``, ``.wp0``).
They do not say which game version they come from, and their field names are readable,
hashed or both: each name is put into the target save's own spelling, and the entry is
then checked as a Savecraft file of the same game version is.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePath

from nms_save_vault.core import api

from . import copies
from .edits import (
    DEFAULT_LIMIT,
    NAME_FIELD,
    NAME_LIMITS,
    Edit,
    EditError,
    clean_name,
    find,
    psd_path,
)

FORMAT = "nms-savecraft-asset"
#: The newest file format Savecraft reads. 2 adds companions, 3 frigates, 4 corvettes, 5
#: bases, 6 outfits; a file of another kind is still written as 1, which the Savecraft before
#: it reads (a file says the oldest format it needs), and an older Savecraft says to update
#: for a newer kind's file.
VERSION = 6
_FORMAT_OF = {"companion": 2, "frigate": 3, "corvette": 4, "base": 5, "outfit": 6}
#: The extension of each kind's file (``.scb`` is kept for bases; a frigate's ``.scf``
#: follows the same rule, and a corvette's ``.scv``: ``.scc`` is a companion's).
SUFFIXES = {"ship": ".scs", "multitool": ".scm", "pilot": ".scp", "companion": ".scc",
            "frigate": ".scf", "corvette": ".scv", "base": ".scb"}
LEGACY_SUFFIX = ".nmsasset.json"        # the first files' (format 1)
SHAREABLE = frozenset(SUFFIXES)
#: The list each kind's entries are kept in.
_LISTS = {**copies.COPYABLE, "companion": "Pets", "frigate": "FleetFrigates",
          "base": "PersistentPlayerBases"}
MAX_BYTES = 4 * 1024 * 1024             # the largest ship of the real saves is ~60 KB
MAX_TEXT = 256                          # the longest text in a real entry is 72 characters
_DEPTH = 64
_INT = (-(2 ** 63), 2 ** 64 - 1)
#: Fields that hold platform ids and user names (the core's privacy deny list): a file never
#: carries one, either way.
_PRIVATE = ("Owner", "OWS", "SenderData", "UsedDiscoveryOwnersV2", "LastEditedById",
            "LastEditedByUsername", "PlatformToken", "UID", "LID", "USN", "BlockList", "RID",
            # the other fields that hold a player's online id or user name (a ByteBeat song's
            # author; the names in 7.14's save.keys): the Raw view hides the same list
            "AuthorOnlineID", "AuthorPlatform", "AuthorUsername", "OnlineID", "OwnerOnlineId",
            "OwnerPlatformId", "UserId", "Username", "LocalID", "BlockedUserArray")


def _key(name: str) -> str:
    """The save's key for the readable field ``name``."""
    return next(iter(json.loads(api.dumps_named({name: 0}))))


_PRIVATE_KEYS = frozenset(_key(n) for n in _PRIVATE)
#: Who gave a companion's egg (platform ids and a user name): every real companion holds one
#: (empty on every real save, 2026-11-09). A file never carries it; an imported companion
#: takes the target slot's own.
_SENDER = _key("SenderData")


def _private(value: object) -> bool:
    """Whether ``value`` holds ownership data, named as a save names it or readably (as
    another editor's file may)."""
    if isinstance(value, dict):
        return any(k in _PRIVATE_KEYS or k in _PRIVATE or _private(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_private(v) for v in value)
    return False


#: The inventories an entry of a kind holds, by field.
_INVENTORIES = {"ship": ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"),
                "multitool": ("Store",), "pilot": (), "companion": (), "frigate": ()}
_INVENTORIES["corvette"] = _INVENTORIES["ship"]
_INVENTORIES["base"] = ()
_ITEM_KINDS = ("Substance", "Product", "Technology")


def _whole(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _place(v: object) -> bool:
    return (isinstance(v, dict) and _whole(api.get(v, "X")) and _whole(api.get(v, "Y"))
            and api.get(v, "X") >= 0 and api.get(v, "Y") >= 0)


_GRID = 64                              # the largest inventories are 10 x 16
_MOST = 100_000                         # the largest stack limit in real saves is 9,999


def _inventory_problem(inv: object) -> str | None:
    """What is wrong with an inventory object of a file, as the game keeps one (every ship
    and multi-tool inventory of the 30 real saves, 2026-11-09): its size whole numbers; its
    open slots, and every stack's place, inside that size; each stack with its type, id,
    and whole-number amounts within its limit (technology charge from -1); the other fields
    of their kinds. The core's readers skip what they cannot read, so this is checked field
    by field."""
    if not isinstance(inv, dict):
        return "an inventory that is not one"
    width, height = api.get(inv, "Width"), api.get(inv, "Height")
    if not (_whole(width) and _whole(height) and 1 <= width <= _GRID and 1 <= height <= _GRID):
        return "an inventory of no size"

    def inside(place: object) -> bool:
        return _place(place) and api.get(place, "X") < width and api.get(place, "Y") < height
    slots, valid = api.get(inv, "Slots"), api.get(inv, "ValidSlotIndices")
    if not isinstance(slots, list) or not isinstance(valid, list) or not all(inside(v) for v in valid):
        return "an inventory without its slots"
    for name, kind in (("Class", dict), ("StackSizeGroup", dict), ("SpecialSlots", list),
                       ("BaseStatValues", list), ("Version", int), ("IsCool", bool), ("Name", str)):
        held = api.get(inv, name)
        if held is not None and (not isinstance(held, kind) or (kind is int and isinstance(held, bool))):
            return "an inventory field of the wrong kind"
    for name in ("SpecialSlots", "BaseStatValues"):
        if not all(isinstance(v, dict) for v in api.items(inv, name)):
            return "an inventory field of the wrong kind"
    for stack in slots:
        if not isinstance(stack, dict):
            return "a stack that is not one"
        kind, item = api.get(stack, "Type", "InventoryType"), api.get(stack, "Id")
        amount, most = api.get(stack, "Amount"), api.get(stack, "MaxAmount")
        if (kind not in _ITEM_KINDS or not isinstance(item, str) or not item
                or not _whole(amount) or not _whole(most) or not inside(api.get(stack, "Index"))
                or (api.get(stack, "DamageFactor") is not None and not _number(api.get(stack, "DamageFactor")))
                or (api.get(stack, "FullyInstalled") is not None
                    and not isinstance(api.get(stack, "FullyInstalled"), bool))):
            return "a stack the game does not keep so"
        if not 1 <= most <= _MOST or amount > most or amount < (-1 if kind == "Technology" else 0):
            return "a stack outside its limit"
    return None


def _alone(entry: dict, kind: str) -> dict:
    """A save holding only ``entry`` in its list, for the core to read it as a save."""
    return {_key("BaseContext"): {_key("PlayerStateData"): {_key(_LISTS[kind]): [entry]}}}


def _sound(entry: dict, kind: str) -> str | None:
    """Why ``entry`` is not a sound one of ``kind``, read as the core reads a save: what kind
    it is (a corvette's entry is not a ship's), and its inventories (every stack in a slot
    the inventory has, one per slot, no more than its limit)."""
    if kind == "base":                  # checked where it goes in (copies.place_base)
        return None
    for field in _INVENTORIES[kind]:
        held = api.get(entry, field)
        problem = None if held is None else _inventory_problem(held)
        if problem:
            return f"That file holds {problem}."
    root = _alone(entry, kind)
    if [a.kind for a in api.assets_of(root)] != [kind]:
        return f"That file does not hold a {copies.A[kind][2:]}."
    for inv in api.inventories_of(root):
        valid, seen = set(inv.valid), set()
        if len(inv.slots) > len(valid):
            return "That file's inventory holds more stacks than it has slots."
        for slot in inv.slots:
            at = (slot.x, slot.y)
            if at not in valid or at in seen:
                return "That file's inventory has a stack outside its slots."
            seen.add(at)
            if (isinstance(slot.amount, (int, float)) and isinstance(slot.max_amount, (int, float))
                    and not isinstance(slot.amount, bool) and slot.max_amount > 0
                    and slot.amount > slot.max_amount):
                return "That file's inventory holds a stack above its limit."
    return None


@dataclass(frozen=True)
class Shared:
    """An asset read from a file, checked."""
    kind: str
    name: str
    base_version: int
    entry: dict
    legacy_colours: bool | None
    look: dict | None = None            # a ship's customised look (CharacterCustomisationData)
    accessories: dict | None = None     # a companion's (PetAccessoryCustomisation)
    interior: dict | None = None        # a corvette's (its PlayerShipBase, no ownership data)
    teleporter: dict | None = None      # a base's (its Base teleporter)
    terrain: object = None              # a base's terrain buffers (terrain.from_file form)


def _public(record: dict) -> dict:
    """A base record without its ownership fields (a file never carries one)."""
    return {k: v for k, v in record.items() if k not in _PRIVATE_KEYS}


def export_asset(root: dict, asset: api.Asset, base_version: int, *,
                 parked: tuple | None = None) -> bytes:
    """The file for ``asset`` of the decoded save ``root`` (of game save version
    ``base_version``). ``parked``: a base parked (its teleporter, its own terrain buffers):
    what leaves the save with it, in place of what a copy takes."""
    if asset.kind not in SHAREABLE:
        raise EditError("Only multi-tools, ships, corvettes, squadron pilots, companions, "
                        "frigates and bases can be shared so far.")
    extra: dict = {}
    if asset.kind == "base":            # a planet or space base: no ownership data with it
        now = find(root, asset)
        record = copies._node(root, now.where)
        if now.model not in copies.BASE_LIMITS or not isinstance(record, dict):
            raise EditError("Only a planet base or a space base is shared alone: a freighter's "
                            "goes with its freighter, a corvette's with its corvette.")
        psd = copies._node(root, psd_path(root, now.context))
        entry = _public(record)
        port, found = parked if parked is not None else (
            copies.base_teleporter(psd, record), copies.terrain_of(psd, record))
        if port is not None:
            extra["teleporter"] = port
        from . import terrain as terrain_
        extra["terrain"] = True if found is True else terrain_.to_file(found)
    elif asset.kind == "frigate":
        now = find(root, asset)
        entry = copies._node(root, now.where)
        if not isinstance(entry, dict):
            raise EditError("Savecraft could not find this where it expected it in the save, so "
                            "nothing was changed.")
    elif asset.kind == "companion":
        now, entry, accessories = copies.companion_of(root, asset)
        entry = {k: v for k, v in entry.items() if k != _SENDER}
        if isinstance(accessories, dict):
            extra["accessories"] = accessories
    else:
        now, entry, colour = copies.entry_of(root, find(root, asset))
        if now.kind in copies.SHIPS and isinstance(colour, bool):
            extra["legacy_colours"] = colour
        look = copies.look_of(root, now)
        if look is not None:
            extra["look"] = look
        if now.kind == "corvette":      # its interior goes with it, never whose it is
            node = copies._node(root, now.where[:-2])
            bases = api.items(node, "PersistentPlayerBases")
            extra["interior"] = _public(bases[copies.interior_of(node, now.index)])
    if _private(entry) or any(_private(v) for v in extra.values() if isinstance(v, dict)):
        raise EditError("This one holds ownership data (platform ids), so it is not shared.")
    doc = {"format": FORMAT, "version": _FORMAT_OF.get(now.kind, 1), "kind": now.kind,
           "name": now.name or "", "game": {"base_version": int(base_version)}, "entry": entry,
           **extra}
    return (json.dumps(doc, ensure_ascii=True, indent=1) + "\n").encode("ascii")


_PLAIN_NAMES = {"ship": "ship", "multitool": "multi-tool", "pilot": "squadron pilot",
                "companion": "companion", "frigate": "frigate", "corvette": "corvette",
                "base": "base"}


def file_name(asset: api.Asset, shown: str = "") -> str:
    """A file name for ``asset``'s file: its kind, a hyphen and its name (``shown``, the name
    the game makes for it, when it has none of its own), spaces as hyphens
    ("ship-Talvenor-of-Perfection.scs"), else its kind alone; without what Windows refuses in a
    file name; and its kind's extension. A pilot's "Pilot: <name>" gives its name."""
    name = asset.name or shown or ""
    if asset.kind == "pilot" and not asset.name and ": " in name:
        name = name.split(": ", 1)[1]
    return _named_file(asset.kind, name, SUFFIXES.get(asset.kind, LEGACY_SUFFIX))


def _named_file(kind: str, name: str, suffix: str) -> str:
    """``kind``, a hyphen and ``name`` (spaces as hyphens, without what Windows refuses in a
    file name), else ``kind`` alone; then ``suffix``."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name)
    name = re.sub(r"\s+", "-", name.strip()).strip(" .-")[:60]
    stem = f"{kind}-{name}" if name else kind
    return stem + suffix


def own_file(name: str) -> bool:
    """Whether a file named ``name`` is Savecraft's by its name: ``.sc`` and one letter (the
    kinds of :data:`SUFFIXES`, and the ones a newer Savecraft may write), or the first
    files' ``.nmsasset.json``."""
    lower = name.lower()
    suffix = PurePath(lower).suffix
    return lower.endswith(LEGACY_SUFFIX) or (
        len(suffix) == 4 and suffix.startswith(".sc") and suffix[3].isalpha())


#: How deep a file's values may nest (report 0.1.3.t1 F5): a save's are about 15 deep; a file
#: nested far deeper is refused before any of the walks below meets Python's recursion limit.
MAX_DEPTH = 100


def _parsed(raw: bytes) -> object:
    """``raw`` read as JSON; ValueError when it is not, or nests deeper than MAX_DEPTH."""
    doc = json.loads(raw.decode("utf-8"), parse_constant=_refuse)
    stack = [(doc, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise ValueError("nested too deep")
        if isinstance(node, dict):
            stack.extend((v, depth + 1) for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node if isinstance(v, (dict, list)))
    return doc


def _refuse(constant: str):
    raise ValueError(f"not JSON: {constant}")


def _plain(value: object, depth: int = 0) -> bool:
    """Only what a save holds: objects, lists, short text, whole numbers in 64 bits, finite
    numbers (a huge one reads as infinity, which a save cannot hold), flags."""
    if depth > _DEPTH:
        return False
    if isinstance(value, dict):
        return all(isinstance(k, str) and len(k) <= MAX_TEXT and _plain(v, depth + 1)
                   for k, v in value.items())
    if isinstance(value, list):
        return all(_plain(v, depth + 1) for v in value)
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, str):
        return len(value) <= MAX_TEXT
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, int) and _INT[0] <= value <= _INT[1]


#: A name a file may hold where the game writes longer ones than a Savecraft rename gives: a
#: frigate's rename box takes 42 characters (its 31-byte limit in NAME_LIMITS is Savecraft's,
#: for the copy other players get), so a frigate named in the game comes back.
_FILE_NAME_LIMITS = {"frigate": (42, 42 * 4)}


def _check_name(name: object, limit: tuple[int, int] = DEFAULT_LIMIT) -> None:
    """A name in a file follows the rules of a rename (EditError says why); an unnamed one
    is allowed."""
    if name is None or name == "":
        return
    if not isinstance(name, str) or not name.strip(" ") or any(
            unicodedata.category(ch) in ("Cc", "Cs", "Cn") for ch in name):
        # a control character anywhere, its ends too: clean_name looks only inside the spaces
        # it strips
        raise EditError("That asset's name is not one the game takes.")
    # spaces at its ends are kept: the game writes them so (a real multi-tool's name ends in
    # one, 2026-11-10); within the limit counted with them, and no control character
    chars, size = limit
    try:
        clean_name(name, limit)
    except EditError:
        raise EditError("That asset's name is not one the game takes.") from None
    if len(name) > chars or len(name.encode("utf-8", "surrogatepass")) > size:
        raise EditError("That asset's name is not one the game takes.")


def _layout(entry: dict) -> tuple:
    """An entry's fields and the fields of its objects, which every entry of a kind in one
    save shares (real saves, 2026-11-09; not their values' types: an empty pilot slot holds
    a number where a pilot holds text)."""
    return (frozenset(entry), frozenset((k, frozenset(v)) for k, v in entry.items()
                                        if isinstance(v, dict)))


def read_shared(data: bytes) -> Shared:
    """The asset in the file ``data``. Raises EditError, saying why, when it is not a file
    Savecraft made, is damaged, or holds anything a save would not."""
    if len(data) > MAX_BYTES:
        raise EditError("That file is too large to be an asset file.")
    try:
        doc = _parsed(data)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise EditError("That is not an asset file Savecraft made.") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise EditError("That is not an asset file Savecraft made.")
    version = doc.get("version")
    if _whole(version) and version > VERSION:
        raise EditError("That file was made by a newer Savecraft; update Savecraft to import it.")
    kind, name, game = doc.get("kind"), doc.get("name"), doc.get("game")
    if kind == OUTFIT:                  # its own page puts it in
        raise EditError(OUTFIT_ELSEWHERE)
    entry, colours, look = doc.get("entry"), doc.get("legacy_colours"), doc.get("look")
    accessories, interior = doc.get("accessories"), doc.get("interior")
    teleporter, terrain = doc.get("teleporter"), doc.get("terrain")
    base = game.get("base_version") if isinstance(game, dict) else None
    ship = kind in copies.SHIPS
    is_base = kind == "base"
    if (not _whole(version) or version < 1
            or not isinstance(kind, str) or kind not in SHAREABLE
            or not isinstance(name, str) or len(name) > 200
            or not _whole(base) or base <= 0
            or not isinstance(entry, dict) or not _plain(entry)
            or (copies.is_empty(entry, kind) if not is_base else
                not (api.get(entry, "BaseType", "PersistentBaseTypes") in copies.BASE_LIMITS
                     and api.items(entry, "Objects")))
            or (is_base and not isinstance(terrain, (bool, list)))
            or (is_base and isinstance(terrain, list) and (not _plain(terrain) or _terrain_bad(
                terrain, entry)))
            or (is_base and terrain and api.get(entry, "BaseType", "PersistentBaseTypes")
                != "HomePlanetBase")
            or not (teleporter is None or (is_base and isinstance(teleporter, dict)
                                           and _plain(teleporter)))
            or not (colours is None or (ship and isinstance(colours, bool)))
            or not (look is None or (ship and isinstance(look, dict) and _plain(look)))
            or (kind == "corvette") != isinstance(interior, dict)
            or not (interior is None or (_plain(interior) and _ship_base(interior)))
            or not (accessories is None or (kind == "companion" and isinstance(accessories, dict)
                                            and _plain(accessories)))):
        raise EditError("That asset file is damaged or incomplete.")
    limit = _FILE_NAME_LIMITS.get(kind) or NAME_LIMITS.get(kind, DEFAULT_LIMIT)
    _check_name(api.get(entry, NAME_FIELD.get(kind, "Name")), limit)
    _check_name(name, limit)
    if _private(entry) or any(_private(v) for v in (look, accessories, interior, teleporter)
                              if v is not None):
        raise EditError("That file holds ownership data (platform ids); it is not imported.")
    why = _sound(entry, kind)
    if why:
        raise EditError(why)
    return Shared(kind, name, base, entry, colours, look, accessories, interior, teleporter,
                  terrain if is_base else None)


def _terrain_bad(entries: list, entry: dict) -> bool:
    """Whether a base file's terrain buffers are not as Savecraft writes them."""
    from . import terrain as terrain_
    where = copies.number(api.get(entry, "GalacticAddress"))
    return where is None or terrain_.from_file(entries, where) is None


def _ship_base(record: dict) -> bool:
    """Whether ``record`` is a corvette's interior: a base record of its type."""
    return api.get(record, "BaseType", "PersistentBaseTypes") == copies.INTERIOR


def _children(node: object, parent: str | None, out: dict) -> dict:
    """For every field name of ``node``, the names the objects under it hold (anywhere in
    the save): what may stand under that name."""
    if isinstance(node, dict):
        out.setdefault(parent, set()).update(node)
        for k, v in node.items():
            _children(v, k, out)
    elif isinstance(node, list):
        for v in node:
            _children(v, parent, out)
    return out


#: Fields only some objects of a kind have, so a save may hold none of them yet and still
#: take one (readable names): a base object's ``Message``, the text of a sign or a message
#: module (corvette and base files were once refused for it).
OPTIONAL_FIELDS = {"Objects": ("Message",)}


def _allowed(target: dict) -> dict:
    """For every field name of ``target``, the names that may stand under it: the ones the
    save holds there, and the ones only some objects have (:data:`OPTIONAL_FIELDS`)."""
    allowed = _children(target, None, {})
    for parent, names in OPTIONAL_FIELDS.items():
        if _key(parent) in allowed:
            allowed[_key(parent)] |= {_key(n) for n in names}
    return allowed


def _misplaced(node: object, parent: str, allowed: dict) -> bool:
    """Whether ``node`` (under the field ``parent``) holds a field the save never keeps under
    that name (one that belongs elsewhere: a save's name inside a stack). Under a name the
    save holds nothing for (no filled pilot to learn a pilot's textures from) it cannot
    tell, and the rest of the checks stand."""
    if isinstance(node, dict):
        names = allowed.get(parent)
        if names is None:
            return False
        return any(k not in names or _misplaced(v, k, allowed) for k, v in node.items())
    if isinstance(node, list):
        return any(_misplaced(v, parent, allowed) for v in node)
    return False


#: The readable name of a save's key, for words that name a field (the window sets it from
#: the game data's ``save.keys`` table, as the Raw view names them); None: the key itself.
FIELD_NAMES: Callable[[str], str] | None = None


def field_words(key: str) -> str:
    """A save's key as a message names it."""
    return FIELD_NAMES(key) if FIELD_NAMES is not None else key


#: Text that holds a number: the game writes a 64-bit value as a number while it fits and as
#: "0x..." text past that, and an empty slot holds 0 there (a companion
#: file was once refused by a save whose companion slots are all empty). Whole text only
#: ("123" and a line break was once a number too).
_HEX_TEXT = re.compile(r"-?0[xX][0-9A-Fa-f]{1,16}")
_DIGIT_TEXT = re.compile(r"-?[0-9]+")
#: The kinds of number a save holds (CWE-704: text or 2.5 once went into a whole-number
#: field as "a number"): 0 (an empty slot's 64-bit value), a whole number, one
#: past 32 bits, a fraction, and 64-bit "0x..." text.
_WHOLE = frozenset({"zero", "int", "int64"})
#: A seed's 64-bit text: unsigned, as the game writes every seed.
_SEED_HEX = re.compile(r"0[xX][0-9A-Fa-f]{1,16}")


def _seed(value: object) -> bool:
    """Whether ``value`` is a seed as the game keeps one: whether it is used and its 64-bit
    value as "0x..." text (``[true, "0x1F"]``; every seed field of 32 real saves, 2026-12-11,
    held only these, an empty slot's ``[false, "0x0"]``)."""
    return (isinstance(value, list) and len(value) == 2 and isinstance(value[0], bool)
            and isinstance(value[1], str) and _SEED_HEX.fullmatch(value[1]) is not None)


def _kind_of(value: object) -> str | None:
    """What kind of value a save holds: a dict, a list, text ("digits" when all digits), a
    number (:data:`_WHOLE`, "float"), "0x..." text ("hex"), true/false; None for null and
    for empty text, which stand for anything (an empty song slot's author is "", a song's its
    account number)."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "zero" if value == 0 else "int" if -2 ** 31 <= value < 2 ** 31 else "int64"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        if _HEX_TEXT.fullmatch(value):
            return "hex"
        return "digits" if _DIGIT_TEXT.fullmatch(value) else "text"
    if isinstance(value, list):
        return "seed" if _seed(value) else "list"
    if isinstance(value, dict):
        return "dict"
    return type(value).__name__


def _kind_fits(kind: str, seen: set) -> bool:
    """Whether a value of ``kind`` may stand where the save holds values of the kinds
    ``seen``: one of them; a whole number where it holds whole numbers, fractions or 64-bit
    text; 64-bit text where it holds that, a number past 32 bits, or only 0 (an empty slot's
    64-bit value); text where it holds text of either kind. A fraction where it holds whole
    numbers only, or digits text where it holds numbers, does not. A seed is a list here
    (:func:`odd_seed` tells them apart)."""
    if kind in seen:
        return True
    if kind in ("list", "seed"):
        return bool(seen & {"list", "seed"})
    if kind in _WHOLE:
        return bool(seen & (_WHOLE | {"float", "hex"}))
    if kind == "hex":
        return bool(seen & {"int64"}) or seen == {"zero"}
    if kind in ("text", "digits"):
        return bool(seen & {"text", "digits"})
    return False


def kinds(node: object, parent: str | None = None, out: dict | None = None) -> dict:
    """For every field name under every parent of ``node`` (anywhere in the save), the kinds
    of value the save holds there; a list's items under ``(parent, "[]")``."""
    out = {} if out is None else out
    if isinstance(node, dict):
        for k, v in node.items():
            kv = _kind_of(v)
            if kv is not None:
                out.setdefault((parent, k), set()).add(kv)
            kinds(v, k, out)
    elif isinstance(node, list):
        for v in node:
            kv = _kind_of(v)
            if kv is not None:
                out.setdefault((parent, "[]"), set()).add(kv)
            kinds(v, parent, out)
    return out


def odd_field(node: object, parent: str | None, held: dict) -> str | None:
    """The first field of ``node`` (under the field ``parent``), at any level, whose value is of
    a kind the save never holds under that name there (``held``: :func:`kinds` of the save):
    a list where the save keeps text, a number where it keeps a dict (a file was
    once checked to its second level only). None when there is none. Where the save
    holds nothing under a name, it cannot tell: the other checks stand."""
    if isinstance(node, dict):
        for k, v in node.items():
            seen, kv = held.get((parent, k)), _kind_of(v)
            if seen and kv is not None and not _kind_fits(kv, seen):
                return k
            hit = odd_field(v, k, held)
            if hit is not None:
                return hit
    elif isinstance(node, list):
        seen = held.get((parent, "[]"))
        for v in node:
            kv = _kind_of(v)
            if seen and kv is not None and not _kind_fits(kv, seen):
                return parent
            hit = odd_field(v, parent, held)
            if hit is not None:
                return hit
    return None


def odd_seed(node: object, parent: str | None, held: dict) -> str | None:
    """The first field of ``node`` (under the field ``parent``), at any level, where the save
    holds only seeds (``held``: :func:`kinds` of the save) and ``node`` something else: null,
    empty text, or a list that is not a seed (null once stood for anything, and a file with
    a seed of ``[null, ""]`` was written into a save). None when there is none."""
    if isinstance(node, dict):
        for k, v in node.items():
            if held.get((parent, k)) == {"seed"} and not _seed(v):
                return k
            hit = odd_seed(v, k, held)
            if hit is not None:
                return hit
    elif isinstance(node, list):
        only_seeds = held.get((parent, "[]")) == {"seed"}
        for v in node:
            if only_seeds and not _seed(v):
                return parent
            hit = odd_seed(v, parent, held)
            if hit is not None:
                return hit
    return None


def _seed_words(what: str, key: str) -> str:
    return (f"That {what} holds its {field_words(key)} in a form the game never writes (a seed "
            f"is true or false and a 0x number); the file is damaged or was changed.")


def _name_problem(entry: dict, kind: str, what: str) -> str | None:
    """Why the name of ``entry`` (an asset of ``kind``) is not one a save holds: a save's
    name is always text (empty when unnamed); a file's null once went in."""
    field = NAME_FIELD.get(kind)
    if field is not None and _key(field) in entry and not isinstance(entry[_key(field)], str):
        return (f"That {what} holds its {field} as something other than text; the file is "
                f"damaged or was changed.")
    return None


#: The fields every part of a base holds its place in: three numbers each (every part of 32
#: real saves, 2026-12-11).
_PART_PLACE = ("Position", "Up", "At")


def _ordinal(n: int) -> str:
    tail = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{tail}"


def _parts_problem(record: dict, what: str) -> str | None:
    """Why a part of the base record ``record`` is not one a save holds: every part has an
    ObjectID (its id, never empty) and its place, Position, Up and At, as three numbers
    each (a file whose parts had none, or null, once went in)."""
    for n, part in enumerate(api.items(record, "Objects"), 1):
        which = f"a part (the {_ordinal(n)})"
        if not isinstance(part, dict):
            return f"That {what} holds {which} that is not one; the file is damaged or was changed."
        oid = api.get(part, "ObjectID")
        if not isinstance(oid, str) or not oid:
            return (f"That {what} holds {which} with no ObjectID; the file is damaged or was "
                    f"changed.")
        for field in _PART_PLACE:
            v = api.get(part, field)
            if not (isinstance(v, list) and len(v) == 3 and all(_number(x) for x in v)):
                return (f"That {what} holds {which} whose {field} is not three numbers; the "
                        f"file is damaged or was changed.")
    return None


def _odd_words(what: str, key: str) -> str:
    return (f"That {what} holds its {field_words(key)} as another kind of value than this save "
            f"keeps there; it was not made by the same game version, or it was changed.")


def unknown_items(entry: dict, kind: str, data) -> list[str]:
    """The ids of the items and technology in ``entry``'s inventories that the game data does
    not know (a game version's item it no longer has); [] without game data."""
    if data is None or kind == "base":
        return []
    out: list[str] = []
    try:
        invs = api.inventories_of(_alone(entry, kind))
    except Exception:  # noqa: BLE001 - what cannot be read is said by the other checks
        return []
    for inv in invs:
        for slot in inv.slots:
            if slot.item and data.item(slot.item, slot.kind) is None and slot.item not in out:
                out.append(slot.item)
    return out


def unknown_refused(entry: dict, kind: str, interior: object, data) -> None:
    """Refuse an asset whose inventories hold an item or technology the game data ``data``
    does not know, or whose corvette interior a part (copies.parts_refused), naming them: a
    paste of another game version, and a file of one (CWE-20: a file was
    once never checked)."""
    unknown = unknown_items(entry, kind, data)
    if unknown:
        shown = ", ".join(unknown[:5]) + (" ..." if len(unknown) > 5 else "")
        raise EditError(f"That {copies.A[kind][2:]} holds what this game version does not know "
                        f"({shown}); nothing was changed.")
    if interior is not None:
        copies.parts_refused(interior, data)


def _sig(node: object) -> tuple:
    if isinstance(node, dict):
        return ("dict", frozenset(node))
    if isinstance(node, list):
        return ("list",)
    if isinstance(node, bool):
        return ("bool",)
    if isinstance(node, (int, float)):
        return ("number",)
    return (type(node).__name__,)


def _shapes(node: object, path: tuple, out: dict) -> dict:
    """What stands at each place of ``node`` (list positions alike): objects by their field
    names, other values by their type."""
    out.setdefault(path, set()).add(_sig(node))
    if isinstance(node, dict):
        for k, v in node.items():
            _shapes(v, path + (k,), out)
    elif isinstance(node, list):
        for v in node:
            _shapes(v, path + ("[]",), out)
    return out


def _unlike(node: object, shapes: dict, path: tuple = ()) -> bool:
    """Whether ``node`` holds, anywhere, something the save keeps nothing like there. The
    entries of a list the save keeps only empty at that place are compared with the entries
    it keeps in lists of that name elsewhere (:func:`_by_name`); with none, plain values stand
    and an object or a list does not (a companion's accessories)."""
    if _sig(node) not in shapes.get(path, ()):
        return True
    if isinstance(node, dict):
        return any(_unlike(v, shapes, path + (k,)) for k, v in node.items())
    if isinstance(node, list):
        inner = path + ("[]",)
        if inner not in shapes and path and path[-1] != "[]":
            inner = (_NAMED, path[-1], "[]")
        if inner not in shapes:
            return any(isinstance(v, (dict, list)) for v in node)
        return any(_unlike(v, shapes, inner) for v in node)
    return False


#: Where :func:`_by_name` keeps list entries by the list's field name, apart from any place.
_NAMED = object()
#: The save's looks and its companions' accessories: one kind of customisation data.
_CUSTOMISATION = ("CharacterCustomisationData", "PetAccessoryCustomisation")


def _by_name(node: object, out: dict) -> dict:
    """The shapes of the entries of every list under ``node``, by the list's field name."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, list):
                for e in v:
                    _shapes(e, (_NAMED, k, "[]"), out)
            _by_name(v, out)
    elif isinstance(node, list):
        for v in node:
            _by_name(v, out)
    return out


def _customisation_shapes(psd: object, field: str) -> dict:
    """The shapes of what the save keeps under ``field`` (one of :data:`_CUSTOMISATION`), and
    of the entries of every list of its looks and accessories by name: what the player's look
    keeps in a list (every real save's fills them), a companion's accessory may keep too."""
    out: dict = {}
    for held in api.items(psd, field):
        if isinstance(held, dict):
            _shapes(held, (), out)
    for name in _CUSTOMISATION:
        _by_name(api.items(psd, name), out)
    return out


def _look_shapes(target: dict, context: str) -> dict:
    """The shapes of every look the save ``target`` keeps (the player's, chosen on every real
    save, shows each list's entries)."""
    return _customisation_shapes(copies._node(target, psd_path(target, context)),
                                 "CharacterCustomisationData")


def version_lead(what: str, newer: bool | None, base: int | None) -> str:
    """How a question names ``what`` ("That file") of game save version ``base`` going into a
    save: of an older game version than the save's, or of a newer one; ``newer`` None: the
    save's version is not known, so only its own is said (a newer clip was once
    called older)."""
    if newer is None:
        from . import writer            # writer names the releases; it never imports share
        return (f"{what} is from {writer.release_words(base)}, and Savecraft cannot tell this "
                f"save's game version")
    return f"{what} is from {'a newer' if newer else 'an older'} game version"


def _fitted(newer: bool | None, base: int | None = None) -> str:
    """How the question names a file fitted to the save: of an older game version than the
    save's, or of a newer one (a newer one is taken too); of
    game ``base`` when the save's is not known (``newer`` None)."""
    lead = version_lead("That file", newer, base)
    if newer is None:
        return f"{lead}; it will be fitted to this save's shape"
    return f"{lead}; it will be {'fitted' if newer else 'upgraded'} to this save's"


def _upgraded(node: object, template: object, parent: str, allowed: dict, path: tuple,
              added: set, dropped: set) -> object:
    """``node`` (a file's, under the field ``parent``) in the shape the target save keeps,
    for a file of an older game version: a field ``template`` (the target's
    own at that place: the empty entry of the slot it goes into) has and ``node`` lacks is
    filled from it, in the target's order; a field the target keeps nowhere under that name
    is dropped. An object in a list is only dropped from, never filled: nothing of the
    target's stands for it. ``added`` and ``dropped`` collect the places changed (every
    position of a list as one)."""
    if isinstance(node, dict):
        names = allowed.get(parent)
        model = template if isinstance(template, dict) else {}
        out = {}
        for k, v in model.items():
            if k in node:
                out[k] = _upgraded(node[k], v, k, allowed, path + (k,), added, dropped)
            else:
                out[k] = copy.deepcopy(v)
                added.add(path + (k,))
        for k, v in node.items():
            if k in out:
                continue
            if names is not None and k not in names:
                dropped.add(path + (k,))
                continue
            out[k] = _upgraded(v, None, k, allowed, path + (k,), added, dropped)
        return out
    if isinstance(node, list):
        return [_upgraded(v, None, parent, allowed, path + ("[]",), added, dropped) for v in node]
    return node


def _with_sender(entry: dict, template: object) -> dict:
    """A companion's ``entry`` with the target slot's own SenderData (``template``'s), which
    a file never carries, where the save keeps it."""
    if not isinstance(template, dict) or _SENDER not in template or _SENDER in entry:
        return entry
    out = {k: copy.deepcopy(template[k]) if k == _SENDER else entry[k]
           for k in template if k == _SENDER or k in entry}
    out.update((k, v) for k, v in entry.items() if k not in out)
    return out


def _accessory_shapes(psd: object) -> dict:
    return _customisation_shapes(psd, "PetAccessoryCustomisation")


def _import_base(shared: Shared, target: dict, context: str, upgrade: bool = False,
                 newer: bool | None = False) -> Edit:
    """A base file into ``target``: with the layout the save's own bases have (every own
    base type has one; a file of an older game version first has the fields this save keeps
    nowhere dropped, after a question), then put in as a base copy is
    (``copies.place_base``), made the target player's in the core (``api.owned``: the ids
    never reach Savecraft). Its teleporter goes with it only when it is its base's, of the
    shape the save keeps them in; else one is built."""
    import time
    entry, port, ask = fitted_base(shared, target, context, upgrade, newer)
    made = int(time.time())
    label = f"'{shared.name}'" if shared.name else "a base"
    from . import terrain as terrain_
    where = copies.number(api.get(entry, "GalacticAddress"))
    ground = shared.terrain
    if isinstance(ground, list):
        ground = terrain_.from_file(ground, where) if where is not None else None
    placed = copies.place_base(
        target, context, entry, port, ground,
        lambda copied, ctx: api.owned(copied, target, ctx, made=made,
                                      platform=copies.TARGET_PLATFORM.get()),
        f"put base {label} in from a file")
    if not ask:
        return placed
    rest = placed.ask.removesuffix(" Put it in?") if placed.ask else ""
    return Edit(placed.what, placed.changes, " ".join(p for p in (ask, rest) if p) + " Put it in?")


def fitted_base(shared: Shared, target: dict, context: str, upgrade: bool = False,
                newer: bool | None = False) -> tuple[dict, dict | None, str]:
    """A base file's record in the shape the save ``target``'s own bases have, checked (a
    file of an older game version first has the fields this save keeps nowhere dropped),
    its teleporter when it is its base's (else None), and what to ask when fields were
    dropped ("" when none). Raises EditError, saying why, when it does not fit. A base put in
    from a file, and one fetched back from storage."""
    node = copies._node(target, psd_path(target, context))
    allowed = _allowed(target)
    bases = [b for b in api.items(node, "PersistentPlayerBases") if isinstance(b, dict)]
    entry, ask = shared.entry, ""
    if upgrade and bases:
        added: set = set()
        dropped: set = set()
        entry = _upgraded(entry, _public(bases[0]), _key("PersistentPlayerBases"), allowed, (),
                          added, dropped)
        if added:
            # filling them from another base would give it that base's state (as a frigate)
            raise EditError("That base file is from another game version, which kept fewer "
                            "fields than this save's bases; Savecraft does not fill them in "
                            "from another base.")
        if dropped:
            ask = (f"{_fitted(newer, shared.base_version)} ({len(dropped)} field"
                   f"{'' if len(dropped) == 1 else 's'} dropped).")
    if _misplaced(entry, _key("PersistentPlayerBases"), allowed):
        raise EditError("That file's base holds a field where this save keeps none; it was not "
                        "made by the same game version, or it was changed.")
    held = kinds(target)
    odd = odd_field(entry, _key("PersistentPlayerBases"), held)
    if odd is not None:
        raise EditError(_odd_words("file's base", odd))
    odd = odd_seed(entry, _key("PersistentPlayerBases"), held)
    if odd is not None:
        raise EditError(_seed_words("file's base", odd))
    why = _name_problem(entry, "base", "file's base") or _parts_problem(entry, "file's base")
    if why:
        raise EditError(why)
    if bases and not any(_layout(_public(b)) == _layout(entry) for b in bases):
        raise EditError("That file's base is not the shape this save keeps bases in; it was not "
                        "made by the same game version, or it was changed.")
    return entry, _own_teleporter(shared.teleporter, entry, node, allowed), ask


def _own_teleporter(port: object, record: dict, node: object, allowed: dict) -> dict | None:
    """A base file's teleporter when it is its base's: Base, in the base's system, at its
    place, with the fields the save keeps a teleporter with; else None (one is built)."""
    if not isinstance(port, dict):
        return None
    where = copies.number(api.get(record, "GalacticAddress"))
    packed = copies.packed_address(api.get(port, "UniverseAddress"))
    # its system, any planet: a base's own entries as the game's Delete Base finds them, and
    # as a parked base takes them, so one parked comes back as it was, a favourite still
    if api.get(port, "TeleporterType") != "Base" or where is None or packed is None \
            or copies.system_of(packed) != copies.system_of(where) \
            or copies._distance(api.get(port, "Position"), api.get(record, "Position")) >= 1.0:
        return None
    if _misplaced(port, _key("TeleportEndpoints"), allowed):
        return None
    theirs = [e for e in api.items(node, "TeleportEndpoints") if isinstance(e, dict)]
    if theirs and not any(set(e) == set(port) for e in theirs):
        return None
    return port


#: :func:`_checked`'s template when none is given: the free slot's entry the import goes into.
_FREE = object()


def _checked(shared: Shared, target: dict, context: str, upgrade: bool, chosen: int | None,
             newer: bool | None, data, template: object = _FREE) -> tuple:
    """The checks of :func:`import_asset` (not of a base), and what it puts in: (entry, look,
    accessories, interior, the question to ask). ``template``: the empty entry an entry of
    another game version takes its missing fields from (default: the free slot's it goes
    into; the multi-tool rack gives its own empty record's tool)."""
    kind = shared.kind
    what = copies.A[kind][2:]
    node = copies._node(target, psd_path(target, context))
    held = api.items(node, _LISTS[kind])
    if copies.holds_egg(shared.entry):
        raise EditError(f"That file's {what} holds an egg's item, which names an egg of the "
                        f"save it came from; take the egg out of it first.")
    entry, look, accessories, ask = shared.entry, shared.look, shared.accessories, ""
    interior = shared.interior
    bases = [b for b in api.items(node, "PersistentPlayerBases") if isinstance(b, dict)]
    if kind == "frigate":               # it joins the end of the fleet: shaped as the first
        slot = None
        template = held[0] if held else None
        if template is None:
            # nothing to check the file against: a file is not trusted
            raise EditError("That save's fleet has no frigate yet, so the file's frigate cannot "
                            "be checked against one; copy a frigate in from another save first, "
                            "or get one in the game.")
    else:
        slot = None
        if template is _FREE:
            slot = copies.slot_for(target, context, kind, chosen)[0] if (
                upgrade or kind == "companion" or chosen is not None) else None
            template = held[slot] if slot is not None and slot < len(held) else None
    if kind == "companion":
        entry = _with_sender(entry, template)
    allowed = _allowed(target)
    if upgrade:
        added: set = set()
        dropped: set = set()
        entry = _upgraded(entry, template, _key(_LISTS[kind]), allowed, (), added, dropped)
        if look is not None:
            look = _upgraded(look, copies.blank_look(node), _key("CharacterCustomisationData"),
                             allowed, ("look",), added, dropped)
        if accessories is not None:
            mine = api.items(node, "PetAccessoryCustomisation")
            accessories = _upgraded(accessories, mine[slot] if slot < len(mine) else None,
                                    _key("PetAccessoryCustomisation"), allowed, ("accessories",),
                                    added, dropped)
        if added and kind == "frigate":
            # a fleet has no empty entry to fill new fields from, and another frigate's would
            # give it that frigate's state (its damage, its expeditions)
            raise EditError("That frigate file is from another game version, which kept "
                            "fewer fields than this save's frigates; Savecraft does not fill "
                            "them in from another frigate.")
        if interior is not None and bases:
            # a corvette's interior as a base file's: fields the save keeps nowhere
            # dropped, none filled in from another base, which would give it that base's
            # state (an older game's interior was once refused as "not the shape")
            missing: set = set()
            interior = _upgraded(interior, _public(bases[0]), _key("PersistentPlayerBases"),
                                 allowed, ("interior",), missing, dropped)
            if missing:
                raise EditError("That corvette's interior is from another game version, which "
                                "kept fewer fields than this save's bases; Savecraft does not "
                                "fill them in from another base.")
        # a newer game's items and parts (a file's were once never checked)
        unknown_refused(entry, kind, interior, data)
        if added or dropped:
            ask = (f"{_fitted(newer, shared.base_version)} ({len(added)} field"
                   f"{'' if len(added) == 1 else 's'} added, {len(dropped)} dropped). Put it in?")
        why = _sound(entry, kind)
        if why:
            raise EditError(why)
    if _misplaced(entry, _key(_LISTS[kind]), allowed):
        raise EditError(f"That file's {what} holds a field where this save keeps none; it was "
                        f"not made by the same game version, or it was changed.")
    # every level, each value of a kind this save holds there
    held_kinds = kinds(target)
    odd = odd_field(entry, _key(_LISTS[kind]), held_kinds)
    if odd is not None:
        raise EditError(_odd_words(f"file's {what}", odd))
    odd = odd_seed(entry, _key(_LISTS[kind]), held_kinds)
    if odd is not None:
        raise EditError(_seed_words(f"file's {what}", odd))
    why = _name_problem(entry, kind, f"file's {what}")
    if why:
        raise EditError(why)
    if not any(isinstance(e, dict) and _layout(e) == _layout(entry) for e in held):
        raise EditError(f"That file's {what} is not the shape this save keeps one in; it was "
                        f"not made by the same game version, or it was changed.")
    for extra in (look, accessories):
        if extra is not None and _private(extra):
            raise EditError("That file holds ownership data (platform ids); it is not imported.")
    if look is not None and _unlike(look, _look_shapes(target, context)):
        raise EditError("That file's ship look is not the shape this save keeps one in.")
    if accessories is not None and _unlike(accessories, _accessory_shapes(node)):
        raise EditError("That file's companion accessories are not the shape this save keeps "
                        "them in.")
    for extra, under in ((look, "CharacterCustomisationData"),
                         (accessories, "PetAccessoryCustomisation")):
        odd = odd_field(extra, _key(under), held_kinds) if extra is not None else None
        if odd is not None:
            raise EditError(_odd_words(f"file's {what}", odd))
        odd = odd_seed(extra, _key(under), held_kinds) if extra is not None else None
        if odd is not None:
            raise EditError(_seed_words(f"file's {what}", odd))
    if interior is not None:
        # every own base of a real save has one layout, whatever its type (2026-11-10)
        # (with none, the core says the save has no base of its player's)
        if (_misplaced(interior, _key("PersistentPlayerBases"), allowed)
                or odd_field(interior, _key("PersistentPlayerBases"), held_kinds) is not None
                or bases and not any(_layout(_public(b)) == _layout(interior) for b in bases)):
            raise EditError("That file's corvette interior is not the shape this save keeps "
                            "bases in; it was not made by the same game version, or it was "
                            "changed.")
        odd = odd_seed(interior, _key("PersistentPlayerBases"), held_kinds)
        if odd is not None:
            raise EditError(_seed_words("file's corvette interior", odd))
        why = _parts_problem(interior, "file's corvette interior")
        if why:
            raise EditError(why)
    return entry, look, accessories, interior, ask


def checked_entry(shared: Shared, target: dict, context: str, template: object, *,
                  upgrade: bool = False, newer: bool | None = False, data=None) -> tuple[dict, str]:
    """A multi-tool file's entry with every check :func:`import_asset` makes, fitted to the
    save's shape from ``template`` (an empty entry of the save's) when ``upgrade``, for a place
    of the save's other than a free slot (the multi-tool rack, toolrack.put): (the entry, the
    question to ask first, "" when none). Raises ``EditError``."""
    if shared.kind != "multitool":
        raise EditError("That cannot be pasted here.")
    entry, _look, _acc, _interior, ask = _checked(shared, target, context, upgrade, None, newer,
                                                  data, template)
    return entry, ask


def import_asset(shared: Shared, target: dict, context: str = "base", *,
                 upgrade: bool = False, slot: int | None = None,
                 newer: bool | None = False, data=None) -> Edit:
    """The edit that puts the asset of a file into a free slot of the decoded save
    ``target``. ``upgrade``: the file is of another game version than the save (writer.
    file_fit), so its entry (and a ship's look, a companion's accessories, a corvette's
    interior as a base file's) is put in this save's shape first (:func:`_upgraded`), and
    when that changes it the user is asked (``Edit.ask``; ``newer``: the file's version is the
    newer of the two, None when the save's is not known); a corvette's parts the game data
    ``data`` does not know refuse it (copies.parts_refused). Then,
    as for a file of this game version, it must have the shape this save keeps one in.
    ``slot``: a ship's or a corvette's goes into that empty ship slot (the clipboard's paste);
    a design left there is kept aside."""
    kind = shared.kind
    chosen = slot
    if kind == "base":
        return _import_base(shared, target, context, upgrade, newer)
    entry, look, accessories, interior, ask = _checked(shared, target, context, upgrade, chosen,
                                                       newer, data)
    label = f"'{shared.name}'" if shared.name else copies.A[kind]
    if kind == "frigate":
        made = copies.place_frigate(target, entry, f"put {label} in from a file", context)
    elif kind == "companion":
        made = copies.place_companion(target, entry, accessories, f"put {label} in from a file",
                                      context)
    else:
        made = copies.place_entry(target, kind, entry, shared.legacy_colours,
                                  f"put {label} in from a file", context, look, chosen)
        if interior is not None:
            slot = chosen if chosen is not None else copies.free_slot(target, context, kind)
            made = Edit(made.what, made.changes + tuple(
                copies.interior_from_file(interior, target, context, slot,
                                          aside=chosen is not None)), made.ask)
    # into an expedition the game does not play now: S26's warning, as a copy gives it
    # (an import once gave none)
    return copies._asking(copies._asking(made, ask), copies._expedition_warning(target, context))


# --- an outfit's file ----------------------------------------------------------------------

#: An outfit's file (outfits are imported and exported): the file
#: an asset's is, of the kind "outfit", its entry the look as an outfit slot keeps it (its
#: field names hashed, as in the save) and its name. The Outfits page writes and reads it.
OUTFIT = "outfit"
OUTFIT_SUFFIX = ".sco"
OUTFIT_ELSEWHERE = ("That file holds an outfit: import it on the Outfits page (right-click an "
                    "outfit slot).")
#: An outfit's name: ``OutfitNames`` is a str32, at most 31 bytes.
OUTFIT_NAME_LIMIT = (31, 31)
#: A look's lists, and what each holds (every look of the test saves and the game's 70 presets).
_LOOK_LISTS = {"DescriptorGroups": str, "Colours": dict, "TextureOptions": dict,
               "BoneScales": dict}


@dataclass(frozen=True)
class SharedOutfit:
    """An outfit read from a file, checked."""
    name: str
    base_version: int
    look: dict


def export_outfit(look: object, name: str, base_version: int) -> bytes:
    """The file of an outfit: its ``look`` (a CustomData as an outfit slot keeps it) and its
    ``name``, of game save version ``base_version``."""
    from .outfits import has_look
    if not has_look(look):
        raise EditError("That outfit slot is empty: there is nothing to save.")
    if _private(look):
        raise EditError("This one holds ownership data (platform ids), so it is not shared.")
    doc = {"format": FORMAT, "version": _FORMAT_OF[OUTFIT], "kind": OUTFIT, "name": name or "",
           "game": {"base_version": int(base_version)}, "entry": look}
    return (json.dumps(doc, ensure_ascii=True, indent=1) + "\n").encode("ascii")


def outfit_file_name(name: str) -> str:
    """A file name for an outfit's file: "outfit-<its name>.sco", or "outfit.sco"."""
    return _named_file(OUTFIT, name or "", OUTFIT_SUFFIX)


def _look_sound(look: dict) -> bool:
    """Whether ``look``'s lists hold what a look's lists hold, and its palette and scale are
    text and a number."""
    for field, kind in _LOOK_LISTS.items():
        held = api.get(look, field)
        if held is not None and (not isinstance(held, list)
                                 or not all(isinstance(v, kind) for v in held)):
            return False
    palette, scale = api.get(look, "PaletteID"), api.get(look, "Scale")
    return (palette is None or isinstance(palette, str)) and (scale is None or _number(scale))


def read_outfit(data: bytes) -> SharedOutfit:
    """The outfit in the file ``data``. Raises EditError, saying why, when it is not an outfit
    file Savecraft made, is damaged, or holds anything a save would not."""
    from .outfits import has_look
    if len(data) > MAX_BYTES:
        raise EditError("That file is too large to be an outfit file.")
    try:
        doc = _parsed(data)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise EditError("That is not an outfit file Savecraft made.") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise EditError("That is not an outfit file Savecraft made.")
    version, kind = doc.get("version"), doc.get("kind")
    if _whole(version) and version > VERSION:
        raise EditError("That file was made by a newer Savecraft; update Savecraft to import it.")
    if kind != OUTFIT:
        if isinstance(kind, str) and kind in SHAREABLE:
            raise EditError(f"That file holds a {_PLAIN_NAMES[kind]}, not an outfit: import it on "
                            f"the Assets page.")
        raise EditError("That is not an outfit file Savecraft made.")
    name, game, look = doc.get("name"), doc.get("game"), doc.get("entry")
    base = game.get("base_version") if isinstance(game, dict) else None
    if (not _whole(version) or version < 1
            or not isinstance(name, str) or len(name) > 200
            or not _whole(base) or base <= 0
            or not isinstance(look, dict) or not _plain(look)
            or not has_look(look) or not _look_sound(look)):
        raise EditError("That outfit file is damaged or incomplete.")
    # as an asset's name in a file: the rules of a rename, refused when it breaks them
    # (OutfitNames keeps at most 31 bytes)
    try:
        _check_name(name, OUTFIT_NAME_LIMIT)
    except EditError:
        raise EditError(f"That outfit's name is not one the game takes (at most "
                        f"{OUTFIT_NAME_LIMIT[1]} letters, fewer with accents or other letters "
                        f"beyond plain English).") from None
    if _private(look):
        raise EditError("That file holds ownership data (platform ids); it is not imported.")
    why = _look_out_of_range(look)
    if why:
        raise EditError(f"That outfit file holds {why}; it is not imported.")
    return SharedOutfit(name, base, look)


#: The sizes the game gives a player's look (Vy'keen 1.1, every other 1.0; the
#: 70 presets hold no other), and the range of a body slider (BoneScales; the presets hold 0
#: to 1) and of a colour channel. A float32's last digit aside.
LOOK_SCALES = (1.0, 1.1)
LOOK_FRACTION = (0.0, 1.0)
_FLOAT32_SLACK = 1e-6


def _beyond(value: object, low: float, high: float) -> bool:
    """A number outside ``low`` to ``high``; any other value is the kind checks' to say."""
    return _number(value) and not low - _FLOAT32_SLACK <= value <= high + _FLOAT32_SLACK


def _look_out_of_range(look: dict) -> str:
    """What of an outfit file's look is out of the range the game gives a look ("" when
    nothing): its size, a body slider or a colour (CWE-1284: Scale 1e300
    was once taken). Refused, not clamped: the file is not what the game makes."""
    scale = api.get(look, "Scale")
    if _beyond(scale, *LOOK_SCALES):
        return f"a size the game never gives a player (Scale {scale}; it gives 1.0 or 1.1)"
    for bone in api.items(look, "BoneScales"):
        value = api.get(bone, "Scale") if isinstance(bone, dict) else None
        if _beyond(value, *LOOK_FRACTION):
            return f"a body shape outside the game's sliders ({value}; they go from 0 to 1)"
    for colour in api.items(look, "Colours"):
        channels = api.get(colour, "Colour") if isinstance(colour, dict) else None
        if isinstance(channels, list) and any(_beyond(c, *LOOK_FRACTION) for c in channels):
            return "a colour outside the game's range (each channel goes from 0 to 1)"
    return ""


def _outfit_shapes(psd: object) -> dict:
    """The shapes of every look the player state ``psd`` keeps: its outfit slots, what each of
    its looks holds of its own, and every list's entries by the list's name."""
    out: dict = {}
    for held in api.items(psd, "Outfits"):
        if isinstance(held, dict):
            _shapes(held, (), out)
    for entry in api.items(psd, "CharacterCustomisationData"):
        own = api.get(entry, "CustomData") if isinstance(entry, dict) else None
        if isinstance(own, dict):
            _shapes(own, (), out)
    _by_name(api.items(psd, "Outfits"), out)
    for name in _CUSTOMISATION:
        _by_name(api.items(psd, name), out)
    return out


def unknown_parts(look: object, data) -> list[str]:
    """The parts (DescriptorGroups ids, without ``^``) of ``look`` the game data does not know:
    none of the game's customisation groups (the picture set's); [] when it does not tell."""
    from . import pictures
    # the picture set's groups, else the game data's own table of them (the same 1,002 in
    # 7.16): no longer silently unchecked
    known = pictures.known_parts(data) or _customisation_groups(data)
    if not known:
        return []
    out: list[str] = []
    for g in api.items(look, "DescriptorGroups"):
        part = g.lstrip("^") if isinstance(g, str) else ""
        if part and part.upper() not in known and part not in out:
            out.append(part)
    return out


def _customisation_groups(data) -> frozenset[str]:
    """The game's customisation groups (assets.customisation), upper case; empty without."""
    try:
        table = data.table("assets.customisation") if data is not None else {}
    except (AttributeError, OSError, ValueError):     # GameDataError: as if not there
        return frozenset()
    return frozenset(str(k).upper() for k in table) if isinstance(table, dict) else frozenset()


def import_outfit(shared: SharedOutfit, target: dict, *, slot: int | None, wear: bool = False,
                  keep: int | None = None, upgrade: bool = False, newer: bool = False,
                  data=None) -> Edit:
    """The edit that puts the outfit of a file into the decoded save ``target``, in the game it
    plays: into outfit slot ``slot`` (0-5) with its name, or worn (``wear``), what it wore kept
    in the empty slot ``keep`` (outfits.copy_outfit). ``upgrade``: the file is of another game
    version than the save (writer.file_fit), so its look is put in this save's shape first,
    filled only from an empty slot (:func:`_empty_outfit`), and the user is asked when that
    changes it (``newer``: the file's is the newer). Then, as for a file of this game version,
    it must have the shape this save keeps a look in, every value of a kind the save holds
    there, and no part the game data ``data`` does not know. A filled slot it replaces
    is asked about first."""
    from . import outfits
    node = copies._node(target, psd_path(target, outfits.context_of(target)))
    stored = [o for o in api.items(node, "Outfits") if isinstance(o, dict)]
    if not stored:
        raise EditError("This save keeps no outfit slots, so the file's outfit cannot be checked "
                        "against one; nothing is changed.")
    look, asks = shared.look, []
    allowed = _allowed(target)
    if upgrade:
        template = _empty_outfit(stored)
        lacking = [k for k in stored[0] if k not in look and k not in template]
        if lacking:
            # never filled from another outfit (its bone scales once came along)
            raise EditError(f"That outfit file is from another game version and lacks its "
                            f"{field_words(lacking[0])}, which this save keeps; Savecraft does "
                            f"not fill it in from another outfit.")
        added: set = set()
        dropped: set = set()
        look = _upgraded(look, template, _key("Outfits"), allowed, (), added, dropped)
        if added or dropped:
            asks.append(f"{_fitted(newer)} ({len(added)} field"
                        f"{'' if len(added) == 1 else 's'} added, {len(dropped)} dropped).")
    if _misplaced(look, _key("Outfits"), allowed):
        raise EditError("That file's outfit holds a field where this save keeps none; it was not "
                        "made by the same game version, or it was changed.")
    if _unlike(look, _outfit_shapes(node)):
        raise EditError("That file's outfit is not the shape this save keeps one in; it was not "
                        "made by the same game version, or it was changed.")
    unknown = unknown_parts(look, data)
    if unknown:
        shown = ", ".join(unknown[:5]) + (" ..." if len(unknown) > 5 else "")
        raise EditError(f"That outfit holds parts this game version does not know ({shown}), so "
                        f"it is not put in.")
    outfit = outfits.Outfit(None, shared.name, look)
    made = outfits.copy_outfit(target, outfit, "", slot=slot, wear=wear, keep=keep,
                               from_file=True)
    held = outfits.outfits_of(target)
    if slot is not None and 0 <= slot < len(held) - 1 and not held[slot + 1].empty:
        # a filled slot is asked about first, as Clear asks
        old = held[slot + 1]
        asks.append(f"Outfit {slot + 1} holds {outfits._called(old) if old.name else 'an outfit'}"
                    f", which the file's outfit replaces. The Vault keeps the save as it was "
                    f"before, and Undo puts it back.")
    return copies._asking(made, " ".join(asks) + " Put it in?" if asks else "")


def _empty_outfit(stored: list) -> dict:
    """What an outfit file of another game version is filled from (never another
    outfit's look): an empty outfit slot of the save, else the empty slot as the game keeps one
    (outfits.EMPTY_LOOK), with only the fields the save's slots keep."""
    from . import outfits
    empty = next((o for o in stored if not outfits.has_look(o)), None)
    if empty is not None:
        return empty
    blank = json.loads(api.dumps_named(outfits.EMPTY_LOOK))
    return {k: v for k, v in blank.items() if k in stored[0]}


# --- the other editors' files ----------------------------------------------------------------

#: The files other editors make for one asset, by extension.
FOREIGN = {".shp": "ship", ".mlt": "multitool", ".sqd": "pilot",       # NomNom, NMS Companion
           ".sh0": "ship", ".wp0": "multitool",                         # goatfungus
           ".nmsship": "ship"}                                          # NMS Model IO Tool
#: Other editors' files Savecraft reads but never writes.
READ_ONLY_FORMATS = frozenset({".nmsship"})
#: Where NomNom (FileVersion 2) and NMS Companion (1) put the entry in their wrapper.
_WRAPPED = {"ship": ("Ship", "Starship"), "multitool": ("Multitool", "MultiTool", "Weapon"),
            "pilot": ("Pilot", "Squadron")}


@dataclass(frozen=True)
class Foreign:
    """An asset read from another editor's file: its entry as the file spells it."""
    kind: str
    made_by: str
    entry: dict
    legacy_colours: bool | None
    colours: list | None = None         # a ship's colours (NomNom keeps them without its parts)
    look: dict | None = None            # a ship's whole look (NMS Model IO Tool's ccd.json)
    objects: list | None = None         # a corvette's parts (its objects.json)

    @property
    def name(self) -> str:
        found = self.entry.get("Name", self.entry.get(_key("Name")))
        return found if isinstance(found, str) else ""


def read_foreign(data: bytes, file_name: str) -> Foreign:
    """The asset in another editor's file ``data``, named ``file_name`` (its extension says
    what it holds). Raises EditError, saying why, when it is none Savecraft reads."""
    kind = FOREIGN.get(PurePath(file_name).suffix.lower())
    if kind is None:
        raise EditError("Savecraft reads ships, multi-tools and squadron pilots from NomNom "
                        "(.shp, .mlt, .sqd), goatfungus (.sh0, .wp0) and NMS Model IO Tool "
                        "(.nmsship) files.")
    if len(data) > MAX_BYTES:
        raise EditError("That file is too large to be an asset file.")
    zipped = data[:4] == b"PK\x03\x04"
    if PurePath(file_name).suffix.lower() in READ_ONLY_FORMATS:     # by its name
        if not zipped:
            raise EditError("That file cannot be read (it is not an NMS Model IO Tool file).")
        return _read_nmsship(data)
    if zipped:
        raise EditError("That file is a ZIP archive, not a NomNom or goatfungus file.")
    try:
        doc = _parsed(data)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise EditError("That file cannot be read (it is not JSON).") from None
    if not isinstance(doc, dict):
        raise EditError("That file does not hold an asset.")
    legacy, made_by, entry, colours = None, "goatfungus", doc, None
    version = doc.get("FileVersion")
    if "FileVersion" in doc and (version not in (1, 2) or isinstance(version, bool)):
        raise EditError("That file was made by a version of NomNom Savecraft does not read.")
    if isinstance(doc.get("Data"), dict) and version == 2:           # NomNom's own
        made_by, wrapped = "NomNom", doc["Data"]
        entry = next((wrapped[k] for k in _WRAPPED[kind] if isinstance(wrapped.get(k), dict)), None)
        legacy, colours = wrapped.get("UseLegacyColours"), wrapped.get("Colours")
    elif version == 1:                                               # NMS Companion's
        made_by, colours = "NMS Companion", doc.get("Colours")
        held = next((doc[k] for k in _WRAPPED[kind] if isinstance(doc.get(k), dict)), None)
        entry = held
        if isinstance(held, dict) and not _has(held, "Resource") and not _has(held, "Store") \
                and not _has(held, "NPCResource"):
            # {"<ShipOwnership key>": the ship, "<ShipUsesLegacyColours key>": its flag}
            entry = next((v for v in held.values() if isinstance(v, dict)), None)
            legacy = next((v for v in held.values() if isinstance(v, bool)), None)
    if not isinstance(entry, dict) or not _plain(entry):
        raise EditError("That file is damaged or holds no asset of its kind.")
    if not (legacy is None or (kind == "ship" and isinstance(legacy, bool))):
        legacy = None
    if not (kind == "ship" and isinstance(colours, list) and colours and _plain(colours)):
        colours = None
    return Foreign(kind, made_by, entry, legacy, colours)


def _member(archive, info) -> bytes:
    """A ZIP member unpacked a piece at a time, never past MAX_BYTES whatever size the archive
    says it has; only stored or deflated members, whose unpacking is bounded
    per piece (bzip2 and lzma unpack a whole input block at once)."""
    import zipfile
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise EditError("That NMS Model IO Tool file is packed in a way Savecraft does not read.")
    if info.file_size > MAX_BYTES:
        raise EditError("That file is too large to be an asset file.")
    out = bytearray()
    with archive.open(info) as member:
        while True:
            piece = member.read(64 * 1024)
            if not piece:
                return bytes(out)
            out += piece
            if len(out) > MAX_BYTES:
                raise EditError("That file is too large to be an asset file.")


def _read_nmsship(data: bytes) -> Foreign:
    """NMS Model IO Tool's ship file: a ZIP of ``so.json`` (the ship's entry), ``ccd.json`` (its
    look) and ``objects.json`` (a corvette's parts), as NMSE reads it. Each part is read only
    when it is no larger than a whole asset file may be."""
    import io
    import lzma
    import zipfile
    import zlib
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        parts = {}
        with archive:
            infos = {i.filename: i for i in archive.infolist()}
            if "so.json" not in infos:
                raise EditError("That NMS Model IO Tool file holds no ship.")
            for name in ("so.json", "ccd.json", "objects.json"):
                if name in infos:
                    raw = _member(archive, infos[name])
                    parts[name] = _parsed(raw)
    except EditError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, UnicodeDecodeError, ValueError,
            RecursionError, OSError, NotImplementedError, EOFError, RuntimeError, zlib.error,
            lzma.LZMAError):
        # also an encrypted member (RuntimeError) or a damaged stream
        raise EditError("That file cannot be read (it is not an NMS Model IO Tool file).") \
            from None
    entry, look, objects = parts.get("so.json"), parts.get("ccd.json"), parts.get("objects.json")
    if not isinstance(entry, dict) or not entry:
        raise EditError("That NMS Model IO Tool file holds no ship.")
    if not _plain(entry) or not (look is None or (isinstance(look, dict) and _plain(look))) \
            or not (objects is None or (isinstance(objects, list) and _plain(objects))):
        raise EditError("That file is damaged or holds no asset of its kind.")
    return Foreign("ship", "NMS Model IO Tool", entry, None, None, look or None, objects)


def foreign_kind_name(foreign: Foreign) -> str:
    """What a file from another editor holds, as a question names it: a corvette when an NMS
    Model IO Tool file brings its parts."""
    if foreign.made_by == "NMS Model IO Tool" and foreign.objects:
        return "corvette"
    return copies.A[foreign.kind][2:]


def _interior_for(target: dict, context: str, objects: list, known: set) -> dict:
    """A corvette's interior for the parts ``objects`` (as the file spells them): a base
    record with the layout the target's own bases have (every own base type of a real save
    has one layout), no ownership data (the core gives it the target player's), at no place
    yet (the game sets it when the corvette is next used; as NMSE does)."""
    node = copies._node(target, psd_path(target, context))
    template = next((b for b in api.items(node, "PersistentPlayerBases") if isinstance(b, dict)
                     and api.get(b, "BaseType", "PersistentBaseTypes") in _OWN_TYPES), None)
    if template is None:
        raise EditError("That save has no base of yours yet (not even a freighter), so the "
                        "corvette's interior cannot be made yours there.")
    record = _public(copy.deepcopy(template))
    record[_key("BaseType")][_key("PersistentBaseTypes")] = copies.INTERIOR
    record[_key("Objects")] = _spelled(objects, known)
    for name, value in (("Name", ""), ("UserData", 0), ("GalacticAddress", 0),
                        ("Position", [0.0, 0.0, 0.0]), ("Forward", [0.0, 0.0, 1.0]),
                        ("LastUpdateTimestamp", 0), ("IsReported", False),
                        ("IsFeatured", False)):
        if _key(name) in record:
            record[_key(name)] = value
    return record


#: The base types a save's own player has (the core's privacy.OWN_BASES).
_OWN_TYPES = ("HomePlanetBase", "FreighterBase", "PlayerShipBase", "PlayerSpaceBase",
              "PlayerSpaceStationBase")


def _has(node: dict, name: str) -> bool:
    return name in node or _key(name) in node


def _hashed(name: str) -> str | None:
    """The save's key for the readable ``name``; None when it cannot be one (a hashed key)."""
    try:
        return _key(name)
    except api.PatchRefused:
        return None


def _keys_of(node: object, out: set) -> set:
    if isinstance(node, dict):
        out.update(node)
        for v in node.values():
            _keys_of(v, out)
    elif isinstance(node, list):
        for v in node:
            _keys_of(v, out)
    return out


def _spelled(value: object, known: set) -> object:
    """``value`` with every field name in the spelling ``known`` (the target save's keys):
    kept when the save spells it so, hashed when it is a readable name; EditError for one
    the save has nowhere."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            hashed = _hashed(k)
            name = k if k in known else hashed if hashed in known else None
            if name is None or name in out:
                raise EditError("That file holds a field this save does not have (it may be "
                                "from another game version).")
            out[name] = _spelled(v, known)
        return out
    if isinstance(value, list):
        return [_spelled(v, known) for v in value]
    return value


def import_foreign(foreign: Foreign, target: dict, context: str = "base", *,
                   slot: int | None = None, data=None) -> Edit:
    """The edit that puts the asset of another editor's file into a free slot of the decoded
    save ``target``: its field names in the save's spelling, then checked as a Savecraft
    file is (the name, ownership data, its kind and inventories as the core reads them, the
    shape of the save's own entries). ``slot``: the empty ship slot a ship or corvette goes
    into (the Ship slots page's right-click). Such a file does not say which game version
    made it, so its items and parts are checked against the game data ``data`` as a file of
    another version's are (:func:`unknown_refused`)."""
    known = _keys_of(target, set())
    entry = _spelled(foreign.entry, known)
    name = api.get(entry, "Name")
    _check_name(name)
    kind = foreign.kind
    if foreign.made_by == "NMS Model IO Tool" and kind == "ship" and             [a.kind for a in api.assets_of(_alone(entry, "ship"))] == ["corvette"]:
        kind = "corvette"               # its file has a corvette's parts too; its model tells
    if copies.is_empty(entry, kind):
        raise EditError("That file holds an empty slot.")
    if _private(entry) or any(_private(v) for v in (foreign.look, foreign.objects)
                              if v is not None):
        raise EditError("That file holds ownership data (platform ids); it is not imported.")
    why = _sound(entry, kind)
    if why:
        raise EditError(why)
    interior = None
    if kind == "corvette":
        if not foreign.objects:
            raise EditError("That file's corvette has no interior with it, so it is not "
                            "imported (a corvette without one has no rooms).")
        interior = _interior_for(target, context, foreign.objects, known)
    look, note = None, ""
    if foreign.look is not None:        # its whole look, when this save keeps looks so
        spelled = None
        try:
            spelled = _spelled(foreign.look, known)
        except EditError:
            pass
        if spelled is not None and not _unlike(spelled, _look_shapes(target, context)):
            look = spelled
        else:
            note = ", without its look (not as this save keeps looks)"
    if foreign.colours is not None:     # its colours on a look with nothing else chosen
        if _private(foreign.colours):
            raise EditError("That file holds ownership data (platform ids); it is not imported.")
        blank = copies.blank_look(copies._node(target, psd_path(target, context)))
        if blank is None:
            note = ", without its colours (this save keeps no look to put them on)"
        else:
            look = copy.deepcopy(blank)
            try:
                look[_key("CustomData")][_key("Colours")] = _spelled(foreign.colours, known)
            except EditError:
                look = None
            if look is None or _unlike(look, _look_shapes(target, context)):
                look, note = None, ", without its colours (not as this save keeps colours)"
    unknown_refused(entry, kind, interior, data)
    shared = Shared(kind, name if isinstance(name, str) else "", 0, entry,
                    foreign.legacy_colours, look, interior=interior)
    made = import_asset(shared, target, context,
                        slot=slot if kind in copies.SHIPS else None)
    return _noted(made, note) if note else made


def _noted(made: Edit, note: str) -> Edit:
    """``made`` said with ``note`` after what it does, its question and the rest kept
    (the note once dropped the question)."""
    return dataclasses.replace(made, what=made.what + note)


#: NomNom's file of each kind (FileVersion 2, as libNOM.collect writes it).
NOMNOM = {"ship": ".shp", "multitool": ".mlt", "pilot": ".sqd"}
#: goatfungus's file of each kind: the bare entry, its field names readable.
GOATFUNGUS = {"ship": ".sh0", "multitool": ".wp0"}


def readable_names(data) -> dict[str, str]:
    """The save's keys and their readable names, from the game data (``save.keys``: a key's
    first name; goatfungus names every field it knows alike)."""
    out = {}
    for k, record in (data.table("save.keys") or {}).items():
        names = record.get("names") if isinstance(record, dict) else None
        if isinstance(names, list) and names and isinstance(names[0], str):
            out[k] = names[0]
    return out


def _named(value: object, names: dict[str, str]) -> object:
    if isinstance(value, dict):
        out = {names.get(k, k): _named(v, names) for k, v in value.items()}
        if len(out) != len(value):
            raise EditError("Two of its fields have one readable name; it is not written in "
                            "goatfungus's format.")
        return out
    if isinstance(value, list):
        return [_named(v, names) for v in value]
    return value


def export_goatfungus(root: dict, asset: api.Asset, names: dict[str, str]) -> bytes:
    """``asset`` (a ship or a multi-tool) of the decoded save ``root`` as goatfungus's editor
    exports one: the bare entry on one line, its field names readable (``names``: the save's
    keys to their names, :func:`readable_names`); a key with no name stays as the save spells
    it, as goatfungus keeps one it does not know. No colours or colour flag: goatfungus's
    file has none."""
    if asset.kind not in GOATFUNGUS:
        raise EditError("Only a ship or a multi-tool goes in goatfungus's file.")
    _found, entry, _colour = copies.entry_of(root, find(root, asset))
    if _private(entry):
        raise EditError("This one holds ownership data (platform ids), so it is not shared.")
    return json.dumps(_named(entry, names), ensure_ascii=True,
                      separators=(",", ":")).encode("ascii")


def export_nomnom(root: dict, asset: api.Asset, *, now: str) -> bytes:
    """``asset`` of the decoded save ``root`` as NomNom's file for it: its own wrapper, the
    entry with the save's hashed field names (NomNom maps them as it reads), and for a ship
    its colour flag and colours. ``now`` is the time to write as made (UTC, ISO 8601). One
    line with no spaces: NomNom tells its files apart by the text ``"FileVersion":2``."""
    if asset.kind not in NOMNOM:
        raise EditError("Only multi-tools, ships and squadron pilots can be shared so far.")
    found, entry, colour = copies.entry_of(root, find(root, asset))
    look = copies.look_of(root, found)
    if _private(entry) or (look is not None and _private(look)):
        raise EditError("This one holds ownership data (platform ids), so it is not shared.")
    if found.kind == "ship":
        colours = api.get(look, "CustomData", "Colours") if look is not None else None
        data = {"Ship": entry, "UseLegacyColours": colour if isinstance(colour, bool) else False,
                "Colours": colours if isinstance(colours, list) else None,
                "PersistentPlayerBases": None}
    elif found.kind == "multitool":
        data = {"Multitool": entry, "Type": None}
    else:
        data = {"Pilot": entry}
    doc = {"Data": data, "DateCreated": now, "Description": "", "FileVersion": 2,
           "Preview": None, "Preview2": None, "Preview3": None, "Preview4": None,
           "Preview5": None, "Preview6": None, "Starred": False}
    return json.dumps(doc, ensure_ascii=True, separators=(",", ":")).encode("ascii")
