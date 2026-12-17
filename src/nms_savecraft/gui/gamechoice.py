"""The Game choice of the pages that show one game of a save (Ship slots, Multi-tools, Eggs/
Companions; Inventories keeps its own the same way): of a save holding a main game and an
expedition, which of the two the page shows.
By default the one the game loads; the one picked stays picked for that save, on that page,
also at the next start (the settings' ``games_shown``, by page: each page has its own stored
state)."""
from __future__ import annotations

import dataclasses
import json

from tkinter import ttk

from nms_save_vault.core import api

from .. import edits, storage, travel

#: The games of a save the Game choice shows, by context.
GAMES = {"base": "Main game", "expedition": "Expedition"}


def both_games(root: dict) -> bool:
    """Whether ``root`` holds a main game and an expedition."""
    return len(api.contexts_of(root)[1]) > 1


def stored(app) -> dict:
    """Every page's kept games, {page: {save (storage.key_of): context}}."""
    words = getattr(getattr(app, "settings", None), "games_shown", "") or ""
    try:
        held = json.loads(words) if words else {}
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


class PickedGames:
    """The game one page shows of each save with both, by place: the one last shown there,
    kept for the next start. A save with one game ignores it (game_for)."""

    def __init__(self, app, page: str) -> None:
        self.app, self.page = app, page
        held = stored(app).get(page)
        self._held = {k: v for k, v in held.items() if v in GAMES} \
            if isinstance(held, dict) else {}

    def get(self, place, default=None):
        return self._held.get(storage.key_of(place), default) if place is not None else default

    def __setitem__(self, place, context: str) -> None:
        key = storage.key_of(place)
        if context not in GAMES or self._held.get(key) == context:
            return
        self._held[key] = context
        settings = getattr(self.app, "settings", None)
        keep = getattr(self.app, "keep_settings", None)
        if settings is not None and keep is not None and hasattr(settings, "games_shown"):
            held = stored(self.app)
            held[self.page] = dict(self._held)
            keep(dataclasses.replace(settings, games_shown=json.dumps(held, sort_keys=True)))


def game_for(picked, place, root: dict) -> str:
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
