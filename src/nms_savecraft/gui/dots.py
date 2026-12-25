"""The small dots that mark what the changes not applied yet touched: red
for the newest change, the one Undo takes back next; yellow for older ones. On the Assets and
Saves lists and on inventory cells."""
from __future__ import annotations

import tkinter as tk

from ..held import CELL, GONE, Held
from .widgets import px

NEW, OLD = "new", "old"
COLOURS = {NEW: "#e5383b", OLD: "#e9b300"}


def _related(a: tuple, b: tuple) -> bool:
    """One path is inside the other (or they are the same)."""
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def _holds(where: tuple, array: tuple) -> bool:
    """``where`` holds the list ``array`` (it is that list or something it is in), and is
    deeper than the save's top (a context's player state holds every list: no row is marked
    for it)."""
    return len(where) > 2 and array[:len(where)] == where


class Marks:
    """What the held changes touched, as the pages ask it, read once per drawing."""

    def __init__(self, held: Held) -> None:
        self.newest, self.older = held.marks()

    def _places(self) -> dict:
        """The marks by save, sorted once per drawing, not searched through for every row."""
        found = self.__dict__.get("_by_place")
        if found is None:
            found = self._by_place = {}
            for which, marks in ((NEW, self.newest), (OLD, self.older)):
                for p, m in marks:
                    found.setdefault(p, {NEW: [], OLD: []})[which].append(m)
        return found

    def of(self, place, where: tuple | None = None) -> str | None:
        """NEW, OLD or None for a save (``where`` None) or an item at ``where`` in it."""
        mine = self._places().get(place)
        if mine is None:
            return None
        for which in (NEW, OLD):
            for m in mine[which]:
                # a cell's mark is by position; what was taken out marks its own
                # struck-through row (GONE) and what holds the list it was in (its inventory,
                # its ship), never a row in that list, as the one that moved
                # into its place
                if where is None or (m[:1] not in ((CELL,), (GONE,))
                                     and _related(m, tuple(where))) or (
                        m[:1] == (GONE,) and _holds(tuple(where), m[1:-1])):
                    return which
        return None

    def cell(self, place, where: tuple, x: int, y: int) -> str | None:
        """NEW, OLD or None for one cell of the inventory at ``where``."""
        key = (CELL, *where, x, y)
        if (place, key) in self.newest:
            return NEW
        if (place, key) in self.older:
            return OLD
        return None


def image(app, which: str | None) -> tk.PhotoImage | str:
    """A round dot of ``which`` for a list's first column; "" for none."""
    if which is None:
        return ""
    cache = app._icons.setdefault("dot", {})
    if which not in cache:
        size = px(app, 10)
        img = tk.PhotoImage(master=app, width=size, height=size)
        r = (size - 1) / 2
        for y in range(size):
            row = [COLOURS[which] if (x - r) ** 2 + (y - r) ** 2 <= (r - 0.5) ** 2 else ""
                   for x in range(size)]
            for x, colour in enumerate(row):
                if colour:
                    img.put(colour, to=(x, y, x + 1, y + 1))
        cache[which] = img
    return cache[which]
