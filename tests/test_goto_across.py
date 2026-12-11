"""Go there across games (while the expedition is active, Go there on a base or location of the
inactive main game moves the expedition's current location there, and the other way round):
the place comes from either game's records; the player moved is the one of the
game the save loads. Made-up saves."""
from __future__ import annotations

import copy
from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import goto
from nms_savecraft.gui import itemactions

from .test_goto import root_of, save

EXP = ("ExpeditionContext", "PlayerStateData")
EXP_SPAWN = ("ExpeditionContext", "SpawnStateData")
BASE = ("BaseContext", "PlayerStateData")


def _with_expedition(active: bool) -> dict:
    """``save()`` with an expedition beside the main game, its player where the main game's is;
    its own base 'Camp' where the main game's 'Home' is."""
    plain = save()
    main = plain["BaseContext"]
    exp = copy.deepcopy(main)
    exp["PlayerStateData"]["PersistentPlayerBases"] = [
        dict(main["PlayerStateData"]["PersistentPlayerBases"][0], Name="Camp")]
    plain["ExpeditionContext"] = exp
    if active:
        plain["ActiveContext"] = "Season"
    return plain


def _go(plain: dict, where: tuple, context: str):
    root = root_of(plain)
    before = api.dumps(root)
    edit = goto.go_there(root, goto.place_at(root, where), context)
    text = before if isinstance(before, bytes) else before.encode("utf-8")
    return edit, api.parse_text(text), api.parse_text(api.edit_text(text, edit.changes))


def test_on_an_expedition_a_main_game_base_moves_the_expedition_s_player():
    edit, before, after = _go(_with_expedition(active=True),
                              BASE + ("PersistentPlayerBases", 0), "expedition")
    assert {c.where[0] for c in edit.changes} == {"ExpeditionContext"}
    assert api.get(after, *EXP_SPAWN, "LastKnownPlayerState") == "OnFoot"
    assert api.get(after, *EXP, "UniverseAddress", "RealityIndex") == 1      # THERE's galaxy
    assert api.get(after, "BaseContext") == api.get(before, "BaseContext")    # the main game stays
    assert "main game" in edit.what and "expedition" in edit.what
    # what differs on an expedition, and that the main game's base is not there: asked
    assert "The base is in the main game only" in edit.ask     # by its kind
    assert "rendezvous" in edit.ask and edit.ask.endswith("Go there anyway?")


def test_in_the_main_game_an_expedition_s_base_moves_the_main_game_s_player():
    edit, before, after = _go(_with_expedition(active=False),
                              EXP + ("PersistentPlayerBases", 0), "base")
    assert {c.where[0] for c in edit.changes} == {"BaseContext"}
    assert api.get(after, *BASE, "UniverseAddress", "RealityIndex") == 1
    assert api.get(after, "ExpeditionContext") == api.get(before, "ExpeditionContext")
    assert "the expedition's" in edit.what
    assert edit.ask == ("The base is in the expedition only: you arrive at its place, but it "
                        "won't be there. Go there anyway?")


def test_a_place_of_the_game_the_save_loads_says_no_more():
    edit, _b, _a = _go(_with_expedition(active=False), BASE + ("PersistentPlayerBases", 0), "base")
    assert edit.what == "go to the base 'Home'"


def test_go_there_is_offered_on_either_game_s_places():
    app = SimpleNamespace(snapshot=None)
    for context in ("base", "expedition"):
        asset = SimpleNamespace(context=context, kind="base", model="HomePlanetBase",
                                where=("BaseContext", "PlayerStateData", "PersistentPlayerBases", 0))
        c = SimpleNamespace(asset=asset, place=SimpleNamespace(platform="steam"), load="live")
        assert itemactions.go_there(app, c).why == "", context
