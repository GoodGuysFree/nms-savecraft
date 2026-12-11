"""The player's look from another save (customize). No Tk here.

What the player wears is the first place of ``CharacterCustomisationData`` (the game's
enum: 0 Player; the other places are ships', exocraft's, the freighter's). The six outfits
saved at an appearance modifier are ``Outfits`` with their ``OutfitNames``. Every real save
keeps those shapes (2026-11-10); a save keeping them otherwise is not changed.
"""
from __future__ import annotations

from nms_save_vault.core import api

from .edits import Edit, EditError, psd_path

PLAYER = 0
#: The places of the freighter's and the skiff's looks (GcCustomisationComponentData's
#: CustomisationDataTypeEnum: 15 Freighter, 24 Skiff).
FREIGHTER, SKIFF = 15, 24
_VEHICLES = {"freighter": FREIGHTER, "skiff": SKIFF}


def _node(root: dict, where: tuple) -> object:
    node = root
    for step in where:
        node = api.get(node, step)
    return node


def take_vehicle_look(source: dict, target: dict, source_name: str, which: str, *,
                      context: str = "base", source_context: str = "base") -> Edit:
    """The edit that gives ``target``'s freighter or skiff (``which``) the look of
    ``source``'s: its paint and parts. A freighter's parts belong to its kind, so a freighter
    takes the look of a freighter of the same kind only (``CurrentFreighter.Filename``)."""
    place = _VEHICLES[which]
    where = psd_path(target, context)
    mine, theirs = _node(target, where), _node(source, psd_path(source, source_context))
    if which == "freighter":
        a = api.get(api.get(mine, "CurrentFreighter"), "Filename")
        b = api.get(api.get(theirs, "CurrentFreighter"), "Filename")
        if not isinstance(a, str) or not a or a != b:
            raise EditError("A freighter takes the look of the same kind of freighter only.")
    looks, wanted = (api.items(mine, "CharacterCustomisationData"),
                     api.items(theirs, "CharacterCustomisationData"))
    if place >= len(looks) or place >= len(wanted) or not isinstance(looks[place], dict) or \
            not isinstance(wanted[place], dict) or set(looks[place]) != set(wanted[place]):
        raise EditError(f"One of the saves keeps the {which}'s look in another shape; nothing "
                        f"is changed.")
    if looks[place] == wanted[place]:
        raise EditError(f"This save's {which} looks like that already.")
    return Edit(f"take the {which}'s look of '{source_name}'",
                (api.Replace(where + ("CharacterCustomisationData", place),
                             api.dumps(wanted[place])),))


def _wearing(entry: dict, look: dict) -> dict:
    """``entry`` (a CharacterCustomisationData entry as the save keeps it) wearing ``look`` of
    its own: no stored outfit chosen ("^"), the look as its CustomData."""
    out = dict(entry)
    for k, v in entry.items():          # each field by its name, as the save keys it
        if api.get({k: v}, "SelectedPreset") is not None:
            out[k] = "^"
        elif api.get({k: v}, "CustomData") is not None:
            out[k] = look
    return out


def take_look(source: dict, target: dict, source_name: str, *, outfits: bool = False,
              context: str = "base", source_context: str = "base") -> Edit:
    """The edit that gives ``target``'s player (in ``context``) the look ``source``'s player
    wears, and with ``outfits`` the six saved outfits and their names too. Raises
    ``EditError`` when nothing would change or a save keeps them in another shape."""
    where = psd_path(target, context)
    mine, theirs = _node(target, where), _node(source, psd_path(source, source_context))
    looks, wanted = (api.items(mine, "CharacterCustomisationData"),
                     api.items(theirs, "CharacterCustomisationData"))
    if not looks or not wanted or not isinstance(looks[PLAYER], dict) or \
            not isinstance(wanted[PLAYER], dict) or set(looks[PLAYER]) != set(wanted[PLAYER]):
        raise EditError("One of the saves keeps the player's look in another shape; nothing "
                        "is changed.")
    changes, outfits_change = [], False
    wears = wanted[PLAYER]
    if not outfits:                     # one of its stored outfits: that look, not a reference
        from . import outfits as outfits_   # to the target's own slot
        worn = outfits_._worn(theirs, api.items(theirs, "Outfits"))
        if worn.worn_slot is not None and worn.look is not None:
            wears = _wearing(wanted[PLAYER], worn.look)
    if looks[PLAYER] != wears:
        changes.append(api.Replace(where + ("CharacterCustomisationData", PLAYER),
                                   api.dumps(wears)))
    if outfits:
        for name in ("Outfits", "OutfitNames"):
            have, want = api.get(mine, name), api.get(theirs, name)
            if not (isinstance(have, list) and isinstance(want, list) and len(have) == len(want)):
                raise EditError("One of the saves keeps its saved outfits in another shape; "
                                "nothing is changed.")
            if have != want:
                changes.append(api.Replace(where + (name,), api.dumps(want)))
                outfits_change = True
    if not changes:
        raise EditError("This save's player looks like that already.")
    what = f"take the look{' and the saved outfits' if outfits else ''} of '{source_name}'"
    ask = (f"This save's saved outfits and their names are replaced by those of "
           f"'{source_name}'. Go ahead?") if outfits_change else ""
    return Edit(what, tuple(changes), ask)
