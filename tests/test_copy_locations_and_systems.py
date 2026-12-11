"""Copy to another save for saved locations and systems visited (U30). Made-up saves."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import assets, copies
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, itemactions

from .test_copy_locations import SOURCE, _location, _root, port
from .test_copy_systems import NOW, OLD, SYSTEM, _system
from .test_gui import save


def test_a_system_s_own_save_is_offered_too(app, monkeypatch):  # noqa: F811
    """The row's game is only the newest save's active one; the row comes from both games
    and the vault's versions, so its own save may lack it: offered, greyed only if it holds it."""
    offered = []
    monkeypatch.setattr(actions, "choose", lambda parent, app_, question, names, why=None, **kw:
                        offered.extend(names))
    place = app.snapshot.live.saves[0].place
    c = assets.Copy(place, "First", 1, 1, 0, _system(), "visited")
    actions.copy_to(app, c)
    assert any(name.startswith("First") for name in offered), offered


CASES = [  # the target's station: (name, position, planet)
    ("Other", (1000.6, 2.0, 3.0), 1), ("Hub", (900.0, 0.0, 0.0), 1),
    ("Other", (1001.5, 2.0, 3.0), 1), ("Other", (1000.4, 2.0, 3.0), 3),
    ("Other", (1500.0, 2.0, 3.0), 1), ("Hub", (1000.4, 2.0, 3.0), 2)]


@pytest.mark.parametrize("name, position, planet", CASES)
def test_the_page_and_the_edit_agree_on_the_same_destination(name, position, planet):
    source = _root([port("Spacestation", "Hub", position=(1000.4, 2.0, 3.0))])
    hub = _location(source, "Hub")
    theirs = port("Spacestation", name, position=position)
    theirs["UniverseAddress"]["GalacticAddress"]["PlanetIndex"] = planet
    target = _root([theirs])
    there = SimpleNamespace(place="there", load="", asset=_location(target, name))
    app = SimpleNamespace(snapshot=SimpleNamespace(
        index=SimpleNamespace(everywhere=lambda c: [c], copies=[there]),
        live=SimpleNamespace(saves=[SimpleNamespace(place="there", facts=SimpleNamespace(room={}))])))
    greyed = actions._target_why(app, SimpleNamespace(asset=hub, place="here"))("there", "base")
    try:
        copies.copy_asset(source, hub, target)
        refused = False
    except EditError:
        refused = True
    assert (greyed == actions.HOLDS_IT) is refused


@pytest.mark.parametrize("name, why", [("Nowhere", "NO_SYSTEM_ADDRESS"),
                                       ("Zero place", "NO_PLACE_SET")])
def test_what_every_save_would_refuse_is_greyed_on_the_card(name, why):
    source = _root(SOURCE + [port("ExternalBase", "Zero place", position=(0.0, 0.0, 0.0), x=16)])
    a = _location(source, name)
    assert itemactions._location_copy_why(a) == getattr(itemactions, why)


def test_a_saved_location_goes_into_the_same_game_only():
    """A saved location is copied as it is, into the same game only."""
    source = _root(SOURCE, expedition=[port("Spacestation", "Far hub", x=70)])
    target = _root([], expedition=[])
    with pytest.raises(EditError, match="same"):
        copies.copy_asset(source, _location(source, "Hub"), target, "expedition")
    far = _location(source, "Far hub")
    (change,) = copies.copy_asset(source, far, target, "expedition").changes
    assert change.where[0] == "ExpeditionContext"
    app = SimpleNamespace(snapshot=SimpleNamespace(
        index=SimpleNamespace(everywhere=lambda c: [c], copies=[]),
        live=SimpleNamespace(saves=[SimpleNamespace(place="there", facts=SimpleNamespace(room={}))])))
    why = actions._target_why(app, SimpleNamespace(asset=far, place="here"))
    assert why("there", "base") == actions.OTHER_GAME_LOCATION and why("there", "expedition") == ""


def test_each_entry_is_written_as_the_game_writes_its_value():
    """71B: a number up to 53 bits, else "0x" text, value by value."""
    plain = save("Target")
    plain["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [f"0x{OLD:X}", f"0x{NOW:X}"]
    root = api.parse_text(api.dumps(testing.obfuscated(plain)))
    (change,) = copies.copy_asset(None, _system(), root).changes
    after = json.loads(change.raw)
    assert isinstance(after[1], int) and after[0] == f"0x{OLD:X}"


from .test_gui import app, world  # noqa: E402, F401 - the fixtures
