"""Where an item is and whether the game loads it (S46). No Tk here.

The anchor is a (!) mark; after it, letters in a fixed order, each one of a pair:

- L live / V vault: in the save in its slot now, or only in the vault;
- E expedition / M main save, and U used / D dormant: only for a save with an expedition part;
- R restore point / A auto-save: which of the slot's two saves;
- N next / O other load: whether the game loads that save next (not for a dormant part).

Nothing that loads as it is is marked (live, next to load, in the main part the game plays),
so the mark keeps standing out. What is in an expedition part is always marked: a new
expedition replaces it, and what is in it is lost.

This first part marks the live save's parts (:func:`live`); the slot's other save (R/A, N/O
differing) and what is only in the vault (V) follow (roadmap phase 15).
"""
from __future__ import annotations

from dataclasses import dataclass

#: Each letter's word, and what it means, as the tooltip and the details card say it.
LETTERS = {
    "L": ("Live", "in the save in its slot now."),
    "V": ("Vault", "only in the vault, in an earlier version of the save."),
    "E": ("Expedition", "in the save's expedition part: a new expedition replaces that part, "
                        "and what is in it is lost."),
    "M": ("Main save", "in the save's main game."),
    "U": ("Used", "in the part the game plays when it loads this save."),
    "D": ("Dormant", "in the part the game does not play now: the game does not load it "
                     "until the save switches to that part."),
    "R": ("Restore point", "in the slot's restore point."),
    "A": ("Auto-save", "in the slot's auto-save."),
    "N": ("Next", "the game loads this save of the slot next."),
    "O": ("Other load", "the game loads the slot's other save; this one only when you load "
                        "it from the game's options."),
}


@dataclass(frozen=True)
class Mark:
    letters: str                        # "LEDA", in the order of the module's pairs

    @property
    def text(self) -> str:
        """As a list shows it: "(!) LEDA"."""
        return f"(!) {self.letters}"

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(LETTERS[c][0] for c in self.letters)

    @property
    def explained(self) -> tuple[str, ...]:
        """One sentence per letter: "Expedition: in the save's expedition part: ..."."""
        return tuple(f"{LETTERS[c][0]}: {LETTERS[c][1]}" for c in self.letters)

    def tooltip(self) -> str:
        return "\n".join((f"{self.text}: {', '.join(self.words)}", *self.explained))


def live(context: str, active: str | None, has_expedition: bool, member: str) -> Mark | None:
    """The mark of something in ``context`` ("base" or "expedition") of the live save its
    slot loads next (``member``: "A" the auto-save, "B" the restore point), while the game
    plays ``active``; None when it loads as it is (a save with no expedition part, or the
    main part the game plays)."""
    if not has_expedition or active is None:
        return None
    expedition, used = context == "expedition", context == active
    if used and not expedition:
        return None
    return Mark("L" + ("E" if expedition else "M") + ("U" if used else "D")
                + ("R" if member == "B" else "A") + ("N" if used else ""))


def other(context: str, active: str | None, has_expedition: bool, member: str) -> Mark:
    """The mark of something in ``context`` of the slot's other save (``member``: "A" or
    "B"), the one the game does not load next, which plays ``active``: always marked; O only
    when it is in the part that save plays (a dormant part is not loaded either way)."""
    used = context == active
    letters = "L"
    if has_expedition:
        letters += ("E" if context == "expedition" else "M") + ("U" if used else "D")
    letters += "R" if member == "B" else "A"
    if used or not has_expedition:
        letters += "O"
    return Mark(letters)
