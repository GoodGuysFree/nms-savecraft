"""Find any item anywhere (roadmap phases 3 and 4): every stack in every inventory of the
saves on this machine, read through the core library.

A save is decoded once per version (:mod:`saveindex`). Items have no identity (R2): a stack of
Oxygen is found, never tracked.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .gamedata import GameData, Item
from .saveindex import Live, Place, read_live

__all__ = ["Found", "Place", "Stack", "all_stacks", "find"]


@dataclass(frozen=True)
class Stack:
    place: Place
    save_name: str
    context: str                        # "base" or "expedition"
    owner: str                          # exosuit, ship, multitool, exocraft, freighter, storage, grave
    index: int | None                   # the ship's, multi-tool's or exocraft's place in its list
    field: str                          # the inventory: Inventory_Cargo, Chest3Inventory, ...
    number: int                         # the slot's place in that inventory
    item: str                           # the item id, without "^"
    kind: str | None
    amount: int | float | None
    max_amount: int | float | None
    x: int | None
    y: int | None


@dataclass(frozen=True)
class Found:
    stacks: tuple[Stack, ...]
    unreadable: tuple[Place, ...]       # saves that could not be read; the others are in


def all_stacks(folders: list[Path] | None = None, *, cache_dir: Path | None = None,
               live: Live | None = None) -> Found:
    """Every stack of every save the slots of ``folders`` load (default: every live save
    folder on this machine), or of ``live`` when it was read already. A save that cannot be
    read is in ``unreadable``; it never stops the others."""
    live = live if live is not None else read_live(folders, cache_dir=cache_dir)
    stacks = [Stack(s.place, s.member.save_name, *row) for s in live.saves for row in s.facts.stacks]
    return Found(tuple(stacks), live.unreadable)


def find(query: str, found: Found, data: GameData) -> list[tuple[Stack, Item | None]]:
    """The stacks whose item's name, as ``data`` gives it, or id holds ``query`` (any case),
    each with its item (None when the data does not know it), in the order found."""
    wanted = query.strip().casefold()
    out = []
    for stack in found.stacks:
        item = data.item(stack.item, stack.kind)
        names = (stack.item, item.name, item.id) if item is not None else (stack.item,)
        if wanted and any(wanted in n.casefold() for n in names):
            out.append((stack, item))
    return out
