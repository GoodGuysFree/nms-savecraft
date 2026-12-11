"""Remove what the player placed outside a base: a save beacon, a save point, a Geobay (need 52:
"ability to remove save beacons that I've lost track of").

From the game's own rules: such an object is one entry of the context's ``BaseBuildingObjects``;
nothing else in the save points at it, and removing it removes nothing else. Save beacons and
save points are confirmed; a Geobay asks first: its exocraft stays, the console goes. It is not
in the 21,000-part limit; its removal frees one of the planet's places. No Tk here.
"""
from __future__ import annotations

from nms_save_vault.core import api

from . import inventory_edits as ie
from .edits import Edit, EditError
from .goto import BEACON_NAMES, GEOBAY_EXOCRAFT

#: The kinds of row this removes (assets.beacon_copies).
KINDS = ("beacon", "geobay")

GEOBAY_ASK = ("Remove this Geobay? The exocraft stays yours and can still be summoned from "
              "another Geobay; this console goes, and its place on the planet is freed.")


def what_of(oid: str) -> str:
    """What the object ``oid`` is, in words: "save beacon", "save point", "Geobay"."""
    return BEACON_NAMES.get(oid) or ("Geobay" if oid in GEOBAY_EXOCRAFT else "object")


def remove(root: dict, asset: api.Asset) -> Edit:
    """The edit that removes the object ``asset`` (a row of assets.beacon_copies) from the
    decoded save ``root``: its entry of ``BaseBuildingObjects``, found where the row says and
    checked to be the same object (its id and when it was placed); refused otherwise."""
    if asset.kind not in KINDS:
        raise EditError("Only a save beacon, a save point or a Geobay is removed here.")
    where = tuple(asset.where)
    if len(where) < 2 or where[-2] != "BaseBuildingObjects" or not isinstance(where[-1], int):
        raise EditError("Savecraft cannot tell where that is in the save.")
    node = ie._node(root, where)
    placed = (asset.facts or {}).get("placed") if isinstance(asset.facts, dict) else None
    if not isinstance(node, dict) or api.get(node, "ObjectID") != asset.model \
            or (placed is not None and api.get(node, "Timestamp") != placed):
        raise EditError("That changed since it was shown; the list was read again.")
    words = what_of(asset.model)
    ask = GEOBAY_ASK if asset.model in GEOBAY_EXOCRAFT else ""
    return Edit(f"remove a {words} placed outside a base", (api.Remove(where),), ask)
