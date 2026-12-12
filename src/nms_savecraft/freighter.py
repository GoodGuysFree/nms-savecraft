"""Whether a game owns a freighter (the game's own rule, 7.16).

A game owns a freighter when ``CurrentFreighter.Filename`` names one: the game tests that
before a frigate can join the fleet. Before the first freighter the save still holds the
freighter's starting inventories (empty grids) and one frigate: the game makes a starter
frigate at every load while the fleet is empty, with a made-up history of expeditions it never
flew. Neither is the player's yet, so Savecraft does not list them (the save keeps them
untouched). The freighter's seed, its grids, ``FleetFrigates`` and ``CurrentFreighterNPC`` say
nothing about ownership."""
from __future__ import annotations

from nms_save_vault.core import api


def owns(psd: object) -> bool:
    """Whether the game whose ``PlayerStateData`` is ``psd`` owns a freighter."""
    model = api.get(psd, "CurrentFreighter", "Filename")
    return isinstance(model, str) and bool(model.strip())


def without(root: dict) -> frozenset[str]:
    """The games ("base", "expedition") of the decoded save ``root`` that own no freighter."""
    _save, contexts = api.contexts_of(root)
    return frozenset(name for name, ctx in contexts.items() if not owns(ctx.psd))


def hides_asset(asset, none: frozenset[str]) -> bool:
    """Whether Savecraft leaves out ``asset`` (an ``api.Asset``): a frigate of a game in
    ``none`` (:func:`without`)."""
    return asset.kind == "frigate" and asset.context in none


def hides_inventory(inv, none: frozenset[str]) -> bool:
    """Whether Savecraft leaves out ``inv`` (an ``api.Inventory``): a freighter inventory of a
    game in ``none`` (:func:`without`)."""
    return inv.owner == "freighter" and inv.context in none
