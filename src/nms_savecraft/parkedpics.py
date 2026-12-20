"""The picture of what is parked in storage, from its own file: the asset as the Assets page
draws it, an egg or a stack by its item's icon. No Tk here."""
from __future__ import annotations

import json

from nms_save_vault.core import api

from . import copies, pictures, saveindex, share

#: The list of a save each kind is kept in.
_LISTS = {"ship": "ShipOwnership", "corvette": "ShipOwnership", "multitool": "Multitools",
          "pilot": "SquadronPilots", "companion": "Pets", "frigate": "FleetFrigates"}


def _alone(shared) -> dict:
    """A save's root that holds only the asset ``shared`` (a share.Shared), in the first place
    of its list, with what its file keeps of its look: read as any save's asset is."""
    psd: dict = {_LISTS[shared.kind]: [shared.entry]}
    if shared.kind in copies.SHIPS:
        psd["ShipUsesLegacyColours"] = [shared.legacy_colours is True]
        psd["CharacterCustomisationData"] = [{}] * copies.look_index(0) + [shared.look or {}]
        if isinstance(shared.interior, dict):
            base = _named({"BaseType": {"PersistentBaseTypes": "PlayerShipBase"}, "UserData": 0})
            base[share._key("Objects")] = api.items(shared.interior, "Objects")
            psd["PersistentPlayerBases"] = [base]
    held = {share._key(name): value for name, value in psd.items()}     # the entry as it is
    root = _named({"BaseContext": {"PlayerStateData": {}}})
    api.get(root, "BaseContext", "PlayerStateData").update(held)
    return root


def _named(fields: dict) -> dict:
    """``fields`` with the save's own keys."""
    return json.loads(api.dumps_named(fields))


def picture(data, shared) -> bytes | None:
    """The PNG of the parked asset ``shared``; None for a kind the game data draws no picture
    of (a base), or one it cannot draw."""
    if data is None or shared is None or shared.kind not in _LISTS:
        return None
    root = _alone(shared)
    asset = next((a for a in api.assets_of(root) if a.index == 0
                  and (a.kind == shared.kind or {a.kind, shared.kind} <= set(copies.SHIPS))),
                 None)
    if asset is None:
        return None
    return pictures.of_asset(data, asset, saveindex.looks_of(root, [asset]).get(
        saveindex.name_key(asset)))


def item(data, shared):
    """The item (gamedata.Item) whose icon shows a parked stack or egg; None for an asset, or
    an item the game data does not know."""
    if data is None or shared is None:
        return None
    if shared.kind == "egg":            # its creature's egg, as its inventory shows it
        raw = str(api.get(shared.item, "Id") or "").lstrip("^")
        return data.egg_item(raw, api.get(shared.entry, "CreatureID"))
    if shared.kind == "stack":
        raw = str(api.get(shared.entry, "Id") or "").lstrip("^")
        return data.item(raw, api.get(shared.entry, "Type", "InventoryType"))
    return None
