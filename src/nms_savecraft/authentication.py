"""Ships that lost their authentication: marked, with a per-ship action. No Tk here.

What the game does (from its own rules): the game builds a ship
whose model is under ``MODELS/COMMON/SPACECRAFT`` (corvettes too) through its look entry,
``CharacterCustomisationData[slot < 6 ? slot + 3 : slot + 11]``. Any ``DescriptorGroups`` id in
that entry, whatever the model, makes the game build it without its seed: it is not an
"Authenticated Starship" and is worth half in a trade. On the Fabricator's own five models those
parts are the ship's shape, a Fabricator-built ship, never authenticated: never emptied. On any
other model they are parts left behind (likely by a save edit): emptying the entry, the form the
game itself keeps for a ship it gives, builds the ship from its seed again. Its model, name,
class, inventories and technology are not read from the entry. Its look: the same on the Golden
Rasamama, the Vintage Interceptor and a corvette (the leftover parts match
nothing there); on any other model the seedless build took each part group's first option,
so the ship takes its seed's own look. A seed marked not valid builds seedless whatever
the entry holds: such a ship is not marked, and Restore authentication is greyed for it.
"""
from __future__ import annotations

import json

from nms_save_vault.core import api

from . import copies, shipslots
from .edits import Edit, EditError, psd_path

#: The models the game builds through a ship's look entry (its prefix test).
SPACECRAFT = "MODELS/COMMON/SPACECRAFT"
#: The Fabricator's own models: their parts are the ship's shape (never empty a
#: _PROC ship's groups).
FABRICATOR_SCENES = frozenset({"FIGHTER_PROC", "DROPSHIP_PROC", "SCIENTIFIC_PROC",
                               "SHUTTLE_PROC", "SAILSHIP_PROC"})
#: The flag the game data's ships table (assets.ships) carries on a Fabricator model once the
#: export has it (a Fabricator model a game update adds would not be in the set above). Until
#: then the set stands.
FABRICATOR_FLAG = "fabricator"
#: The models whose look the leftover parts leave unchanged (port pictures; a corvette's
#: hull is its design): the question says it keeps its look only for these.
SAME_LOOK = frozenset({"RASAMAMAGOLD", "VINTAGEINTERCEPTOR", "BIGGS"})
#: The look entry the game keeps for a ship with nothing chosen (the game's
#: own clear): what Restore authentication writes, field by field the entry has.
EMPTY_LOOK = {"SelectedPreset": "^"}
EMPTY_CUSTOM = {"DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
                "BoneScales": [], "Scale": 1.0}

#: The action, wherever a ship is.
ACTION = "Restore authentication"
#: The (!) of a ship that lost it: on its Ship slots card, and the Assets list's (!) column.
CARD_LINE = "(!) Not authenticated: Fabricator parts left in its look"
MARK = "NOT AUTH"
WORDS = ("Not an Authenticated Starship: Fabricator parts left in its look make the game build "
         "it without its seed, so it is worth half in a trade. Right-click: Restore "
         "authentication.")
#: A corvette's: the same flag, but whether a corvette is traded in is not known.
CORVETTE_WORDS = ("Not an Authenticated Starship: Fabricator parts left in its look make the "
                  "game build it without its seed. Right-click: Restore authentication.")

# Why Restore authentication is greyed (the words after its own).
AUTHENTIC = "it is authenticated"
FABRICATOR = "a Fabricator-built ship: its parts are its look"
UNKNOWN_MODEL = ("a model this game version does not know, named as the Fabricator's are: its "
                 "parts may be its look")
NOT_SPACECRAFT = "the game does not build this model from a look"
NO_LOOK = "this save keeps no look for this slot"
NO_SEED = "its seed is marked not valid, so the game would not authenticate it"
EMPTY = "the slot is empty"


def words_of(kind: str) -> str:
    """The (!)'s words for a ship or corvette (``kind``) that lost its authentication."""
    return CORVETTE_WORDS if kind == "corvette" else WORDS


def seed_not_valid(seed: object) -> bool:
    """A ``Resource.Seed`` ``[UseSeedValue, "0x.."]`` whose flag is off: the game builds the
    ship seedless whatever its look holds (the flag is that byte)."""
    return isinstance(seed, list) and bool(seed) and seed[0] is False


def scene(model: object) -> str:
    """A model's scene name: "FIGHTER_PROC" for ``.../FIGHTERS/FIGHTER_PROC.SCENE.MBIN``."""
    if not isinstance(model, str):
        return ""
    name = model.strip().replace("\\", "/").rsplit("/", 1)[-1].upper()
    return name.removesuffix(".MBIN").removesuffix(".SCENE")


def built_from_look(model: object) -> bool:
    """Whether the game builds ``model`` through a look entry (every model under
    ``MODELS/COMMON/SPACECRAFT``, corvettes too)."""
    return isinstance(model, str) and model.strip().upper().startswith(SPACECRAFT)


def _ships(data) -> dict:
    """The game data's ships table (assets.ships: model -> record); {} without one."""
    try:
        found = data.table("assets.ships") if data is not None else {}
    except (AttributeError, OSError, ValueError):     # GameDataError: as if not there
        return {}
    return found if isinstance(found, dict) else {}


def fabricator_scenes(data=None) -> frozenset:
    """The Fabricator's models (their scene names): the game data's, where its ships table
    carries :data:`FABRICATOR_FLAG`; else :data:`FABRICATOR_SCENES`."""
    ships = _ships(data)
    if not any(isinstance(r, dict) and FABRICATOR_FLAG in r for r in ships.values()):
        return FABRICATOR_SCENES
    return frozenset(scene(m) for m, r in ships.items()
                     if isinstance(r, dict) and r.get(FABRICATOR_FLAG) is True)


def fabricator_model(model: object, data=None) -> bool:
    """One of the Fabricator's models (:func:`fabricator_scenes`)."""
    return scene(model) in fabricator_scenes(data)


def unknown_fabricator(model: object, data=None) -> bool:
    """A model the game data ``data`` does not know (a newer game's, in a save newer than the
    data) whose name has the Fabricator's form, ``*_PROC`` (never empty a _PROC
    ship's groups): its parts may be its shape, so they are never emptied. False without the
    data's ships table."""
    ships = _ships(data)
    return bool(ships) and isinstance(model, str) \
        and model.strip().replace("\\", "/").upper() not in ships \
        and scene(model).endswith("_PROC")


def _groups(custom: object) -> list:
    return api.items(custom, "DescriptorGroups") if isinstance(custom, dict) else []


def why_not(model: object, custom: object, seed: object = None, data=None) -> str:
    """Why Restore authentication does nothing for a ship of ``model`` whose look entry's
    ``CustomData`` is ``custom`` and whose ``Resource.Seed`` is ``seed`` (None: not known):
    "" when it restores it. ``data``: the game data, which tells the Fabricator's models."""
    if not built_from_look(model):
        return NOT_SPACECRAFT
    if not _groups(custom):
        return AUTHENTIC
    if fabricator_model(model, data):
        return FABRICATOR
    if unknown_fabricator(model, data):
        return UNKNOWN_MODEL
    if seed_not_valid(seed):
        return NO_SEED
    return ""


def lost(model: object, custom: object, seed: object = None, data=None) -> bool:
    """Whether a ship of ``model`` lost its authentication to Fabricator parts left in its
    look entry (``custom``, its ``CustomData``): any ``DescriptorGroups`` on a model the game
    builds through the entry that is not one of the Fabricator's. Not one whose ``seed`` is
    marked not valid: emptying its look would not authenticate it."""
    return built_from_look(model) and not fabricator_model(model, data) \
        and not unknown_fabricator(model, data) and bool(_groups(custom)) \
        and not seed_not_valid(seed)


def _facts_seed(look: dict | None) -> object:
    """The seed's flag as a save's facts keep it (saveindex.looks_of ``seedless``)."""
    return [False, ""] if isinstance(look, dict) and look.get("seedless") else None


def lost_look(asset: api.Asset, look: dict | None, data=None) -> bool:
    """:func:`lost` for ``asset`` from what a save's facts keep of its look
    (saveindex.looks_of: ``custom``, kept only when something is chosen, and ``seedless``)."""
    return asset.kind in ("ship", "corvette") and lost(
        asset.model, (look or {}).get("custom") if isinstance(look, dict) else None,
        _facts_seed(look), data)


def why_not_look(asset: api.Asset, look: dict | None, data=None) -> str:
    """:func:`why_not` for ``asset`` from its save's facts."""
    return why_not(asset.model, (look or {}).get("custom") if isinstance(look, dict) else None,
                   _facts_seed(look), data)


# --- in a save -----------------------------------------------------------------------------

def _place(root: dict, context: str, slot: int) -> tuple[tuple, object, tuple, object]:
    """(the ship's entry's path, the entry, its look entry's path, the look entry)."""
    psd = psd_path(root, context)
    node = copies._node(root, psd)
    ships = api.items(node, "ShipOwnership")
    looks = api.items(node, "CharacterCustomisationData")
    at = copies.look_index(slot)
    entry = ships[slot] if isinstance(slot, int) and 0 <= slot < len(ships) else None
    look = looks[at] if isinstance(slot, int) and 0 <= at < len(looks) else None
    return (psd + ("ShipOwnership", slot), entry,
            psd + ("CharacterCustomisationData", at), look)


def why_not_in(root: dict, context: str, slot: int, data=None) -> str:
    """Why Restore authentication does nothing for ship slot ``slot`` of ``context`` in
    ``root`` ("" when it restores it)."""
    try:
        _where, entry, _at, look = _place(root, context, slot)
    except EditError:
        return EMPTY
    if entry is None or copies.is_empty(entry):
        return EMPTY
    model = api.get(entry, "Resource", "Filename")
    if not isinstance(look, dict):
        return NO_LOOK if built_from_look(model) else NOT_SPACECRAFT
    return why_not(model, api.get(look, "CustomData"), api.get(entry, "Resource", "Seed"), data)


def lost_in(root: dict, context: str, slot: int, data=None) -> bool:
    """Whether the ship in slot ``slot`` of ``context`` lost its authentication (:func:`lost`)."""
    try:
        _where, entry, _at, look = _place(root, context, slot)
    except EditError:
        return False
    if entry is None or copies.is_empty(entry) or not isinstance(look, dict):
        return False
    return lost(api.get(entry, "Resource", "Filename"), api.get(look, "CustomData"),
                api.get(entry, "Resource", "Seed"), data)


def lost_slots(root: dict, context: str, data=None) -> list[int]:
    """The ship slots of ``context`` whose ships lost their authentication."""
    try:
        ships = api.items(copies._node(root, psd_path(root, context)), "ShipOwnership")
    except EditError:
        return []
    return [i for i in range(len(ships)) if lost_in(root, context, i, data)]


def _emptied(look: dict) -> dict:
    """``look`` (as the save keeps it) with nothing chosen: :data:`EMPTY_LOOK` and
    :data:`EMPTY_CUSTOM`, each field it has; any other field kept."""
    out = json.loads(json.dumps(look))
    for name, value in EMPTY_LOOK.items():
        if copies._key(name) in out:
            out[copies._key(name)] = value
    custom = out.get(copies._key("CustomData"))
    if isinstance(custom, dict):
        for name, value in EMPTY_CUSTOM.items():
            if copies._key(name) in custom:
                custom[copies._key(name)] = value
    return out


def restore(root: dict, slot: int, context: str = "base", *, name_of=None,
            data=None) -> Edit:
    """The edit that restores the authentication of the ship in slot ``slot``:
    its look entry emptied, as the game keeps one for a ship it gives; the ship's own entry,
    its colour flag and everything else left alone. Refused, saying why, for any ship it would
    not authenticate (:func:`why_not_in`), above all a Fabricator-built one, or one the game
    data ``data`` does not know that may be (:func:`unknown_fabricator`). Asked first, naming
    what changes."""
    why = why_not_in(root, context, slot, data)
    if why:
        raise EditError(f"{ACTION}: {why}.")
    _where, entry, at, look = _place(root, context, slot)
    s = shipslots.slots_of(root, context)
    card = s.cards[slot] if slot < len(s.cards) else None
    name = shipslots._quoted(card, name_of) if card is not None else f"the ship in slot {slot + 1}"
    corvette = card is not None and card.corvette
    trade = "" if corvette else ", and it is worth half in a trade"
    # its look: kept only where it is known to stay; elsewhere its seed's own
    looks = ("it should look the same" if corvette or scene(api.get(
        entry, "Resource", "Filename")) in SAME_LOOK else
        "its parts and colours may change to its seed's own")
    # short and plain, no "look entry" or "part groups"
    ask = (f"Restore the authentication of {name}?\n\nFabricator parts left in its look make "
           f"the game count it as not authenticated{trade}. This takes those parts out of "
           f"its look, and the game builds it from its seed again. Its model, name, class, "
           f"inventories and technology stay; {looks}. Undo takes it back.")
    return Edit(f"restore the authentication of {name}",
                (api.Replace(at, api.dumps(_emptied(look))),), ask)
