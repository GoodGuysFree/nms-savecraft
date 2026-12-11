"""A player stuck as an orb (from the game's own rules). An expedition whose
season starts the player as an orb (``SeasonData.StartAsOrb``; Expedition 23 so far) sets the
context's ``PlayerStateData.OrbPlayer``, and only a milestone's reward clears it. The game reads
the flag whenever the save holds that season's data, running or not; a save converted to a
normal save while still an orb keeps both, so the game keeps it an orb for good: no third-person
model, and the Appearance Modifier says "Third Person Character Models required". The game's
own end state is ``OrbPlayer`` false; nothing else is changed. Not tried in the game yet. No Tk.
"""
from __future__ import annotations

import time

from nms_save_vault.core import api

from .edits import Edit, EditError, psd_path

#: Said before the fix is held: it has not been tried in the game yet.
UNTESTED = ("Not tried in the game yet: the game data says this is all the game itself changes "
            "when the milestone clears it. The Vault keeps the save as it was before.")


def _season(root: dict) -> object:
    return api.get(root, "CommonStateData", "SeasonData")


def starts_as_orb(root: dict) -> bool:
    """Whether the save holds the data of a season that starts the player as an orb (with its
    stages: the game reads the flag then)."""
    season = _season(root)
    return api.get(season, "StartAsOrb") is True and bool(api.items(season, "Stages"))


def running(root: dict, now: float | None = None) -> bool:
    """Whether that season still runs in the save: not converted to a normal save and not past
    its end (an end the save does not give: running)."""
    season = _season(root)
    if api.get(season, "HasBeenConverted") is True:
        return False
    end = api.get(season, "EndTimeUTC")
    if isinstance(end, int) and not isinstance(end, bool) and end > 0:
        return (time.time() if now is None else now) < end
    return True


def is_orb(root: dict, context: str) -> bool:
    """Whether the player of ``context`` is an orb: its flag set, and the season's data there to
    make the game read it."""
    try:
        psd = api.get(root, *psd_path(root, context))
    except EditError:
        return False
    return starts_as_orb(root) and api.get(psd, "OrbPlayer") is True


def unlock(root: dict, context: str) -> Edit:
    """The edit that makes the player of ``context`` a person again: ``OrbPlayer`` false there,
    nothing else (the game's own end state); asked first, as it is untested."""
    if not is_orb(root, context):
        raise EditError("This player is not an orb now.")
    where = psd_path(root, context) + ("OrbPlayer",)
    game = " (expedition)" if context == "expedition" else ""
    return Edit(f"end orb mode{game}: the character model and the Appearance Modifier back",
                (api.Replace(where, api.dumps(False)),),
                "The expedition that started you as an orb is over in this save, but the game "
                "keeps you one. Make your player a person again, so the Appearance Modifier "
                f"opens?\n\n{UNTESTED}")
