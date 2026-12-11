"""Go there on the other game's place: the question says what is not there, by the kind of place
(a saved location that is not a space station: a base there will not be seen). Go there
moves the player only: a base, a beacon of the other game is not there; a space station is in
every game. Made-up saves."""
from __future__ import annotations

import copy

import pytest

from .test_goto_across import EXP, _go, _with_expedition

BASE_GONE = "The base is in the expedition only: you arrive at its place, but it won't be there."


def _plain():
    plain = _with_expedition(active=False)          # the main game is played
    ports = plain["ExpeditionContext"]["PlayerStateData"]["TeleportEndpoints"]
    ports.append(dict(copy.deepcopy(ports[0]), TeleporterType="ExternalBase", Name="Theirs"))
    return plain


@pytest.mark.parametrize("where, said", [
    (("PersistentPlayerBases", 0), BASE_GONE),
    (("TeleportEndpoints", 0), BASE_GONE),                           # a base's teleporter
    (("TeleportEndpoints", 4), "Another player's base shows only while the game is online."),
    (("TeleportEndpoints", 2), "You arrive at the settlement, but it is yours in the expedition "
                               "only."),
    (("SettlementStatesV2", 0), "You arrive at the settlement, but it is yours in the expedition "
                                "only."),
    (("BaseBuildingObjects", 0), "The save beacon is in the expedition only: you arrive at its "
                                 "place, but it won't be there."),
])
def test_the_question_says_what_is_not_there(where, said):
    edit, _before, _after = _go(_plain(), EXP + where, "base")
    assert edit.ask == f"{said} Go there anyway?"


def test_a_space_station_is_in_every_game():
    edit, _before, _after = _go(_plain(), EXP + ("TeleportEndpoints", 1), "base")
    assert "won't be there" not in (edit.ask or "") and "places are not" not in (edit.ask or "")
