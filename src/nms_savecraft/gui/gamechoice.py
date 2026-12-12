"""The Game choice of the pages that show one game of a save (Ship slots, Multi-tools, Eggs/
Companions): of a save holding a main game and an expedition, which of the two the page shows.
By default the one the game loads; the one picked stays picked for that save, on that page,
while the window is open."""
from __future__ import annotations

from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, travel

#: The games of a save the Game choice shows, by context.
GAMES = {"base": "Main game", "expedition": "Expedition"}


def both_games(root: dict) -> bool:
    """Whether ``root`` holds a main game and an expedition."""
    return len(api.contexts_of(root)[1]) > 1


def game_for(picked: dict, place, root: dict) -> str:
    """The game of ``root`` (the save at ``place``) a page shows: of a save with both, the one
    ``picked`` holds for it, else the one the game loads; else the one it has
    (edits.game_of)."""
    if not both_games(root):
        return edits.game_of(root)
    return picked.get(place) or travel.active_context(root)


def note_words(context: str, both: bool, main: str = "") -> str:
    """The words beside the save: none while the Game choice shows (``both``), else the game
    shown (``main`` for the main game)."""
    if both:
        return ""
    return edits.GAME_WORDS[context] if context != "base" else main


class GameChoice:
    """The "Game:" label and box in a page's top line, packed before ``before`` only while
    the save shown holds both games; ``on_pick`` runs when another is picked."""

    def __init__(self, top, before, on_pick) -> None:
        self.before = before
        self.label = ttk.Label(top, text="Game:")
        self.box = ttk.Combobox(top, state="readonly", width=12, values=list(GAMES.values()))
        self.box.bind("<<ComboboxSelected>>", lambda e: on_pick())

    def picked(self) -> str | None:
        """The game the box says, by context."""
        return next((k for k, v in GAMES.items() if v == self.box.get()), None)

    def show(self, context: str, both: bool) -> None:
        if both:
            if not self.box.winfo_manager():
                self.label.pack(side="left", before=self.before)
                self.box.pack(side="left", padx=(4, 12), before=self.before)
            self.box.set(GAMES[context])
        elif self.box.winfo_manager():
            self.label.pack_forget()
            self.box.pack_forget()
