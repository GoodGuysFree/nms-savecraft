"""Named edits (roadmap phase 6): rename an asset or the save, set a currency, make a ship or an
exocraft the one in use. Each builds the core's patch list for one save from the save as it is
now (DESIGN pillar 6: named operations, not raw fields); the core's write pipeline keeps the
old version, writes, checks and can undo.

Nothing here writes; :mod:`writer` does. No Tk here.
"""
from __future__ import annotations

import logging
import math
import unicodedata
from dataclasses import dataclass

from nms_save_vault.core import api

from . import exocraft

#: The field that holds an asset's own name, by kind (pilots have none).
NAME_FIELD = {"ship": "Name", "corvette": "Name", "multitool": "Name", "exocraft": "Name",
              "frigate": "CustomName", "companion": "CustomName", "egg": "CustomName",
              "base": "Name", "location": "Name"}
#: The longest name by kind: (characters, bytes of UTF-8). The game's rename box counts
#: characters (code points): 31 for a ship, multi-tool, exocraft or freighter, 32 for a
#: companion, 42 for a frigate, a base or the save (the game's own limits).
#: The ship, multi-tool, exocraft, freighter and companion fields hold 32 bytes, one for the
#: end, and a frigate's name goes to other players in 32 bytes: 31 bytes for those. A base's
#: and a saved location's field is taken as 64 bytes (as other editors take it; not known from the game), the save's
#: name as its 128-byte copy in the meta. The game does not rename saved locations.
NAME_LIMITS = {"ship": (31, 31), "corvette": (31, 31), "multitool": (31, 31),
               "exocraft": (31, 31), "freighter": (31, 31), "companion": (32, 31),
               "egg": (32, 31), "frigate": (42, 31), "base": (42, 63), "location": (42, 63),
               "save": (42, 127)}
DEFAULT_LIMIT = (31, 31)
#: Currencies by the name the game shows: (field, the most it holds). The save stores them as
#: signed 32-bit numbers read as unsigned (4,294,967,295 is stored as -1).
CURRENCIES = {"Units": ("Units", 0xFFFFFFFF), "Nanites": ("Nanites", 0xFFFFFFFF),
              "Quicksilver": ("Specials", 0xFFFFFFFF)}
#: Kinds that can be made the one in use, and the field that says which.
CURRENT_FIELD = {"ship": "PrimaryShip", "corvette": "PrimaryShip", "exocraft": "PrimaryVehicle"}
#: What can be made the one in use: these, and a multi-tool (more than one field).
CURRENT_KINDS = frozenset({*CURRENT_FIELD, "multitool"})


class EditError(ValueError):
    """An edit that cannot be made as asked; the message says why, for the user."""


#: The texts of questions that only warn (a limit of the game or of Savecraft): the window asks
#: each once a session, after a Yes not again. A question that names what
#: it replaces, or what one save holds, is not one of them.
WARNINGS: list[str] = []
#: What is left of a question once its warning is left out, when it asks nothing more.
_BARE = frozenset({"", "Put it in?", "Make it anyway?", "Put it there anyway?", "Go ahead?"})


def warning(text: str) -> str:
    """``text``, listed in :data:`WARNINGS`."""
    if text not in WARNINGS:
        WARNINGS.append(text)
    return text


def _one_space(text: str) -> str:
    """``text`` trimmed, with no two spaces in a row."""
    while "  " in text:
        text = text.replace("  ", " ")
    return text.strip()


def unwarned(ask: str, seen: set) -> tuple[str, set]:
    """``ask`` without the warnings of ``seen``, and the warnings it still shows; "" when what
    is left asks nothing more."""
    shown, cut = set(), False
    for text in WARNINGS:
        if text in ask:
            if text in seen:
                ask, cut = ask.replace(text, "", 1), True
            else:
                shown.add(text)
    if not cut:
        return ask, shown
    # a warning left out of a sentence leaves no double space behind
    ask = "\n\n".join(_one_space(p) for p in ask.split("\n\n") if p.strip())
    return ("" if ask in _BARE else ask), shown


@dataclass(frozen=True)
class Edit:
    what: str                           # what it does, for the user and the vault's record
    changes: tuple                      # api.Replace / api.AddMember, for LiveSession.plan_edit
    ask: str = ""                       # a question to ask before writing (it replaces something)
    # the multi-tools it leaves for the game to drop, (place, asset, names) each: the window
    # names them as it shows them and asks first (multitools.py)
    drops: tuple = ()
    # the multi-tools it moves in their list, (place, context, from, to) each: a page showing
    # one follows it (multitools.py)
    moved: tuple = ()
    # what it puts into the vault's storage or takes out of it when it is applied
    # (storage.Park, storage.Fetch)
    stores: tuple = ()


def clean_name(name: str, limit: tuple[int, int]) -> str:
    """``name`` trimmed; refused when empty, too long (``limit``: characters, bytes of UTF-8,
    :data:`NAME_LIMITS`) or holding a control character (the game ignores TAB, LF, CR and
    ESC; every other letter of Unicode it takes)."""
    if not isinstance(name, str):
        raise EditError("A name must be text.")
    chars, size = limit
    name = name.strip()
    if not name:
        raise EditError("A name cannot be empty.")
    if len(name) > chars:
        raise EditError(f"A name can be at most {chars} characters long.")
    if len(name.encode("utf-8", "surrogatepass")) > size:
        raise EditError(f"A name can be at most {min(chars, size)} characters long (fewer with "
                        f"accents or other letters beyond plain English).")
    if any(unicodedata.category(ch) in ("Cc", "Cs", "Cn") for ch in name):
        raise EditError("A name cannot hold control or unknown characters.")
    return name


def psd_path(root: dict, context: str) -> tuple[str, ...]:
    """Where a context's ``PlayerStateData`` is in ``root``."""
    if isinstance(api.get(root, "PlayerStateData"), dict):
        if context != "base":
            raise EditError("This save has no expedition.")
        return ("PlayerStateData",)
    outer = "BaseContext" if context == "base" else "ExpeditionContext"
    if not isinstance(api.get(root, outer, "PlayerStateData"), dict):
        raise EditError("This save has no " + ("expedition." if context != "base" else "main game."))
    return (outer, "PlayerStateData")


def game_of(root: dict) -> str:
    """The game a page of one game shows of ``root`` (Ship slots, Multi-tools, Eggs/
    Companions): its main game ("base"), else its expedition when that is all it has (a
    save with only an expedition side is still shown)."""
    try:
        psd_path(root, "base")
        return "base"
    except EditError:
        pass
    try:
        psd_path(root, "expedition")
        return "expedition"
    except EditError:
        return "base"


GAME_WORDS = {"base": "the main game",
              "expedition": "the expedition (this save has no main game)"}


def find(root: dict, wanted: api.Asset) -> api.Asset:
    """``wanted`` as the save ``root`` holds it now: the same kind, key and context, nearest
    its old place. Raises EditError when the save no longer has it (the game saved since)."""
    same = [a for a in api.assets_of(root) if (a.context, a.kind, a.key) == (
        wanted.context, wanted.kind, wanted.key)]
    here = [a for a in same if a.index == wanted.index]
    named = [a for a in same if a.name == wanted.name]
    for found in ([a for a in here if a.name == wanted.name], named, here):
        if len(found) == 1:             # in its place, or moved with its name, or renamed there
            return found[0]
    # gone from its place under its name: another with the same key is never taken for it
    raise EditError("This save no longer holds it as shown; the list was read again.")


def _set(root: dict, where: tuple, field: str, value: object) -> object:
    """Replace ``field`` of the object at ``where``, or add it when the object lacks it."""
    node = root
    for step in where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    if not isinstance(node, dict):
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    if api.get(node, field) is not None:
        return api.Replace(tuple(where) + (field,), api.dumps(value))
    return api.AddMember(tuple(where), field, api.dumps(value))


def rename(root: dict, asset: api.Asset, name: str, shown: str = "") -> Edit:
    """Give ``asset`` the name ``name``. ``shown`` is the name the window shows for it (the one
    the game makes up when it has none of its own), so the change says which one it was."""
    now = find(root, asset)
    if now.kind == "multitool" and now.index is None:
        raise EditError("A multi-tool from before multi-tool collections has no name to change.")
    if now.kind == "freighter":
        if now.index is not None:
            raise EditError("Only the current freighter can be renamed.")
        name = clean_name(name, NAME_LIMITS["freighter"])
        change = _set(root, now.where[:-1], "PlayerFreighterName", name)
    elif now.kind in NAME_FIELD:
        name = clean_name(name, NAME_LIMITS.get(now.kind, DEFAULT_LIMIT))
        change = _set(root, now.where, NAME_FIELD[now.kind], name)
    else:
        raise EditError("A squadron pilot has no name of its own.")
    from .present import SINGULAR       # here: present reaches edits through assets
    old = now.name or shown
    old = f" '{old}'" if old else ""
    word = SINGULAR.get(now.kind, now.kind).lower()             # "multi-tool", not "multitool"
    return Edit(f"rename {word}{old} to '{name}'", (change,))


def rename_save(root: dict, name: str) -> Edit:
    """Name the save ``name``: the name on the game's load screen (the core sets the meta's
    copy too)."""
    if not isinstance(api.get(root, "CommonStateData"), dict):
        raise EditError("A save this old has no name of its own.")
    name = clean_name(name, NAME_LIMITS["save"])
    return Edit(f"rename the save to '{name}'", (_set(root, ("CommonStateData",), "SaveName", name),))


def set_currency(root: dict, context: str, currency: str, amount: int) -> Edit:
    """Set ``currency`` (Units, Nanites, Quicksilver) of ``context`` to ``amount``."""
    if currency not in CURRENCIES:
        raise EditError(f"{currency} is not a currency Savecraft knows.")
    field, most = CURRENCIES[currency]
    if not isinstance(amount, int) or isinstance(amount, bool) or not 0 <= amount <= most:
        raise EditError(f"{currency} must be a whole number from 0 to {most:,}.")
    stored = amount if amount < 0x80000000 else amount - 0x100000000
    where = psd_path(root, context)
    return Edit(f"set {currency} to {amount:,}", (_set(root, where, field, stored),))


def set_currencies(root: dict, context: str, amounts: dict[str, int]) -> Edit:
    """Several currencies at once: one change, so one undo puts them all back."""
    if not amounts:
        raise EditError("Nothing to change.")
    parts = [set_currency(root, context, name, amount) for name, amount in amounts.items()]
    return Edit(", ".join(p.what for p in parts), tuple(c for p in parts for c in p.changes))


def set_currencies_of(root: dict, wanted: dict[str, dict[str, int]]) -> Edit:
    """Currencies of the main game and of the expedition part together (``wanted``: context ->
    currency -> amount): one change, so one undo puts them all back."""
    parts = [(context, set_currencies(root, context, amounts))
             for context, amounts in wanted.items() if amounts]
    if not parts:
        raise EditError("Nothing to change.")
    if len(parts) == 1 and parts[0][0] == "base":
        return parts[0][1]
    what = "; ".join(f"{'main game' if c == 'base' else 'expedition'}: {e.what}" for c, e in parts)
    return Edit(what, tuple(ch for _c, e in parts for ch in e.changes))


def has_expedition(root: dict) -> bool:
    """Whether the save keeps an expedition part (its own PlayerStateData)."""
    try:
        psd_path(root, "expedition")
    except EditError:
        return False
    return True


def collect(have: int, others: list[tuple[object, int]],
            most: int = CURRENCIES["Quicksilver"][1]) -> tuple[int, list[tuple[object, int]]]:
    """Collect all Quicksilver: what a save holds after taking each of
    ``others`` (key, amount) in turn, as much as fits under ``most``, and what is taken from
    each (only those it takes from); what does not fit stays where it is."""
    room = max(0, most - have)
    taken = []
    for key, amount in others:
        if amount <= 0 or room <= 0:
            continue
        take = min(amount, room)
        taken.append((key, take))
        room -= take
    return most - room if have <= most else have, taken


def currencies(root: dict, context: str) -> dict[str, int | None]:
    """Each currency of ``context`` as the game shows it (None when the save lacks it)."""
    psd = root
    for step in psd_path(root, context):
        psd = api.get(psd, step)
    out = {}
    for name, (field, _most) in CURRENCIES.items():
        value = api.get(psd, field)
        out[name] = value & 0xFFFFFFFF if isinstance(value, int) and not isinstance(value, bool) else None
    return out


def make_current(root: dict, asset: api.Asset) -> Edit:
    """Make ``asset`` (a ship, a corvette, an exocraft or a multi-tool) the one in use. For a
    ship or an exocraft only the index that picks it changes: ``CurrentShip`` is an unused
    placeholder in every real save read (2026-11-09); ``PrimaryVehicle`` alone switches the
    exocraft (as the game does)."""
    now = find(root, asset)
    if now.kind == "multitool":
        return _make_tool_current(root, now)
    if now.kind not in CURRENT_FIELD or now.index is None:
        raise EditError("Only a ship or an exocraft can be made the one in use.")
    if now.current:
        raise EditError("It is the one in use already.")
    if now.kind in ("ship", "corvette"):
        why = _ship_current_why(root, now)
        if why:
            raise EditError(f"It is not made the current ship: {why}.")
    if now.kind == "exocraft":
        # one the save cannot summon is refused
        state = exocraft.states(root).get((now.context, now.index))
        if state != exocraft.SUMMON:
            note = exocraft.NOTE.get(state, "not known")
            raise EditError(f"This exocraft cannot be summoned ({note}): it is not made the "
                            "current one.")
    where = psd_path(root, now.context)
    what = "exocraft" if now.kind == "exocraft" else "ship"
    label = f"'{now.name}'" if now.name else f"#{now.index + 1}"
    return Edit(f"make {what} {label} the current {what}",
                (_set(root, where, CURRENT_FIELD[now.kind], now.index),))


def _ship_current_why(root: dict, now: api.Asset) -> str:
    """Why the ship or corvette ``now`` is not made the one in use ("" when it may be): the
    player is aboard a ship (as Edit ship refuses), or the game would not load it."""
    from . import shipeditor, shipslots
    at = psd_path(root, now.context)
    spawn = root
    for step in at[:-1] + ("SpawnStateData",):
        spawn = api.get(spawn, step)
    if api.get(spawn, "LastKnownPlayerState") in shipslots.ABOARD:
        return shipeditor.ABOARD_WHY
    psd = root
    for step in at:
        psd = api.get(psd, step)
    entries = api.items(psd, "ShipOwnership")
    if not (now.index < len(entries) and shipslots.flies(entries[now.index])):
        return "the game does not load it (it has no model or no valid seed)"
    if now.kind == "corvette":
        card = next((c for c in shipslots.slots_of(root, now.context).cards
                     if c.slot == now.index), None)
        if card is None or not card.designs:
            return "this corvette has no design, and the game does not offer it without one"
    return ""


def make_vehicle_current(root: dict, context: str, index: int) -> Edit:
    """Make the exocraft at ``index`` of ``VehicleOwnership`` the one in use, built or not:
    ``PrimaryVehicle`` alone switches it. Refused, with why, when it is in use already or the
    save cannot summon it (a click explains the refusal)."""
    where = psd_path(root, context)
    if exocraft.primary(root).get(context) == index:
        raise EditError("It is the one in use already.")
    state = exocraft.states(root).get((context, index))
    if state != exocraft.SUMMON:
        note = exocraft.NOTE.get(state, "not in this save")
        raise EditError(f"This exocraft cannot be summoned ({note}): it is not made the "
                        "current one.")
    node = root
    for step in where:
        node = api.get(node, step)
    vehicle = api.items(node, "VehicleOwnership")[index]
    name = api.get(vehicle, "Name")
    label = f"'{name}'" if isinstance(name, str) and name else f"#{index + 1}"
    return Edit(f"make exocraft {label} the current exocraft",
                (_set(root, where, "PrimaryVehicle", index),))


def _make_tool_current(root: dict, now: api.Asset) -> Edit:
    """The multi-tool ``now`` made the one in use as the game switches (confirmed;
    38 of 38 test saves agree): ``ActiveMultioolIndex``; the save's copy of
    the tool's inventory (``WeaponInventory``) and layout; ``CurrentWeapon``'s model and seed
    (the tool's ``Seed``, not ``Resource.Seed``); the look in ``CharacterCustomisationData``
    [2] (likely). Refused where the game would not load it so: a tool after an empty place
    (it would build a new tool from ``WeaponInventory``), or a save whose copy of the tool in
    use is not that tool's inventory."""
    if now.index is None:
        raise EditError("A multi-tool from before multi-tool collections is the only one.")
    if now.current:
        raise EditError("It is the one in use already.")
    psd = psd_path(root, now.context)
    node = root
    for step in psd:
        node = api.get(node, step)
    used = {a.index for a in api.assets_of(root)
            if a.kind == "multitool" and a.context == now.context and a.index is not None}
    run = 0
    while run in used:
        run += 1
    if now.index >= run:
        raise EditError("The game would not load this multi-tool as the one in use: an empty "
                        "place comes before it in the save's list of multi-tools.")
    tools = api.items(node, "Multitools")
    tool, active = tools[now.index], api.get(node, "ActiveMultioolIndex")
    if not (isinstance(active, int) and not isinstance(active, bool) and 0 <= active < len(tools)
            and api.get(tools[active], "Store") == api.get(node, "WeaponInventory")):
        raise EditError("The save's copy of the multi-tool in use differs from that tool; "
                        "Savecraft does not touch it.")
    store, model, seed = (api.get(tool, "Store"), api.get(tool, "Resource", "Filename"),
                          api.get(tool, "Seed"))
    if store is None or not model or seed is None:
        raise EditError("Savecraft could not find this where it expected it in the save, so "
                        "nothing was changed.")
    changes = [_set(root, psd, "ActiveMultioolIndex", now.index),
               _set(root, psd, "WeaponInventory", store),
               _set(root, psd + ("CurrentWeapon",), "Filename", model),
               _set(root, psd + ("CurrentWeapon",), "GenerationSeed", seed)]
    layout = api.get(tool, "Layout")
    if layout is not None:
        changes.append(_set(root, psd, "WeaponLayout", layout))
    look, looks = api.get(tool, "CustomisationData"), api.items(node, "CharacterCustomisationData")
    if look is not None and len(looks) > 2 and isinstance(looks[2], dict):
        changes.append(_set(root, psd + ("CharacterCustomisationData", 2), "CustomData", look))
    label = f"'{now.name}'" if now.name else f"#{now.index + 1}"
    return Edit(f"make multi-tool {label} the current multi-tool", tuple(changes))


def forget_location(root: dict, asset: api.Asset) -> Edit:
    """Take the saved location ``asset`` off the teleporter's list (``TeleportEndpoints``). The
    place itself is untouched: a base stays, and the game lists a station again on a visit."""
    now = find(root, asset)
    if now.kind != "location" or now.index is None:
        raise EditError("Only a saved location can be taken off the list.")
    label = f"'{now.name}'" if now.name else "a saved location"
    return Edit(f"take saved location {label} off the teleporter's list",
                (api.Remove(now.where),))


#: A companion's traits, by their place in ``Traits`` (on every real companion three, each
#: from -1 to 1, 2026-11-10; the order as NMSE names them).
TRAITS = ("Helpfulness", "Aggression", "Independence")


def _companion(root: dict, asset: api.Asset) -> tuple[api.Asset, list]:
    now = find(root, asset)
    if now.kind != "companion":
        raise EditError("Only a companion has traits.")
    node = root
    for step in now.where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    held = api.get(node, "Traits")
    if not (isinstance(held, list) and len(held) == len(TRAITS) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in held)):
        raise EditError("This companion keeps its traits in another shape; they are not changed.")
    return now, held


def traits(root: dict, asset: api.Asset) -> dict[str, float]:
    """The companion ``asset``'s traits, by name."""
    _now, held = _companion(root, asset)
    return {name: float(v) for name, v in zip(TRAITS, held)}


#: A companion's size, set with its traits. In the game data, ``Scale`` is the whole size (the
#: game's panel: Scale m tall, Scale x 40 kg), loaded as it is.
SIZE = "Size"
#: The widest sizes the game knows (``PetSizeRange`` 0.1-5.0, ``MaxCreatureSize`` 8.0).
SIZE_RANGE = (0.1, 8.0)
#: The egg species ranges the game data does not carry (``peteggspeciesoverridetable``).
SIZE_OVERRIDES = {"FIEND": (0.5, 3.0), "FLYINGSNAKE": (0.3, 1.0), "FLYINGLIZARD": (0.3, 1.0)}


def _pet_node(root: dict, now: api.Asset) -> dict:
    node = root
    for step in now.where:
        node = api.get(node, step) if isinstance(step, str) else node[step]
    return node


def pet_size(root: dict, asset: api.Asset) -> float | None:
    """The companion ``asset``'s size (``Scale``); None when it keeps none as a number."""
    now, _held = _companion(root, asset)
    value = api.get(_pet_node(root, now), "Scale")
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok else None


def creature_of(root: dict, asset: api.Asset) -> str:
    now, _held = _companion(root, asset)
    value = api.get(_pet_node(root, now), "CreatureID")
    return value if isinstance(value, str) else ""


def normal_size(data, creature: str) -> tuple[float, float] | None:
    """The sizes the game gives a ``creature`` (a CreatureID) at hatch: its entry's MinScale
    to MaxScale, or the egg species override; None when unknown."""
    key = creature.lstrip("^")
    if key in SIZE_OVERRIDES:
        return SIZE_OVERRIDES[key]
    if data is None:
        return None
    from .gamedata import GameDataError
    try:
        record = (data.table("assets.creatures") or {}).get(key) or {}
    except GameDataError as exc:        # game data that cannot be read: no range, said
        logging.getLogger(__name__).warning("assets.creatures: %s", exc)
        return None
    entry = (record.get("game") or {}).get("creaturedatatable") or {}
    low, high = entry.get("MinScale"), entry.get("MaxScale")
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (low, high)) \
            and 0 < low <= high:
        return float(low), float(high)
    return None


def _size_ask(value: float, normal: tuple[float, float] | None) -> str:
    if normal is None:
        return ""
    low, high = normal
    if value < low:
        return (f"A size of {value:g} is smaller than the game makes for this species (it "
                f"makes {low:g} to {high:g}). It loads and works, but a small companion may no "
                f"longer be big enough to ride. Set it anyway?")
    if value > high:
        return (f"A size of {value:g} is larger than the game normally allows for this species "
                f"({low:g} to {high:g}). It loads and works; an egg it lays carries this size, "
                f"and is set back into that range when it hatches. Set it anyway?")
    return ""


def set_traits(root: dict, asset: api.Asset, wanted: dict[str, float], *, data=None) -> Edit:
    """The edit that gives the companion ``asset`` the traits ``wanted`` (by name, each from
    -1 to 1), and its size (:data:`SIZE`, from 0.1 to 8; asked first when outside what the
    game makes for its species, :func:`normal_size`), the others as they are: one change."""
    if not wanted:
        raise EditError("Nothing to change.")
    for name, value in wanted.items():
        if name == SIZE:
            low, high = SIZE_RANGE
            if not isinstance(value, (int, float)) or isinstance(value, bool) or \
                    not low <= value <= high:
                raise EditError(f"A size goes from {low:g} to {high:g}.")
            continue
        if name not in TRAITS:
            raise EditError(f"{name} is not a trait of a companion.")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or \
                not -1.0 <= value <= 1.0:
            raise EditError(f"{name} goes from -1 to 1.")
    now, held = _companion(root, asset)
    label = f"'{now.name}'" if now.name else "the companion"
    changes = []
    if any(n in wanted for n in TRAITS):
        new = [float(wanted.get(name, v)) for name, v in zip(TRAITS, held)]
        changes.append(api.Replace(tuple(now.where) + ("Traits",), api.dumps(new)))
    ask = ""
    if SIZE in wanted:
        if pet_size(root, asset) is None:
            raise EditError("This companion keeps its size in another shape; it is not changed.")
        changes.append(api.Replace(tuple(now.where) + ("Scale",), api.dumps(float(wanted[SIZE]))))
        ask = _size_ask(float(wanted[SIZE]), normal_size(data, creature_of(root, asset)))
    order = [n for n in (*TRAITS, SIZE) if n in wanted]
    parts = [f"{n.lower()} {wanted[n]:g}" for n in order]
    what = (f"set the {order[0].lower()} of {label} to {wanted[order[0]]:g}"
            if len(order) == 1 else f"set the traits of {label} ({', '.join(parts)})")
    return Edit(what, tuple(changes), ask)
