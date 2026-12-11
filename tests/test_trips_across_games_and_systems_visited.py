"""Go there across games and every system visited. Made-up saves and numbers."""
from __future__ import annotations

import copy
from pathlib import Path

from nms_save_vault.core import api

from nms_savecraft import goto, travel, visited
from nms_savecraft.gui import dots, itemactions

from .test_goto import HERE, THERE, root_of, save
from .test_visited_merge import entry, facts, ua


def _expedition(at_start: bool) -> dict:
    """``save()`` playing its expedition, its player where the main game's is; its start
    system HERE's (``at_start``) or THERE's."""
    plain = save()
    exp = copy.deepcopy(plain["BaseContext"])
    g, (x, y, z, s) = HERE if at_start else THERE
    exp["PlayerStateData"]["GameStartAddress1"] = {"RealityIndex": g, "GalacticAddress": {
        "VoxelX": x, "VoxelY": y, "VoxelZ": z, "SolarSystemIndex": s, "PlanetIndex": 0}}
    plain["ExpeditionContext"] = exp
    plain["ActiveContext"] = "Season"
    return plain


def test_a_trip_on_an_expedition_says_what_is_known():
    """A station trip on an expedition asked nothing (Go there on a visited system,
    Get unstuck), and the galaxy caveat was never said."""
    root = root_of(_expedition(at_start=True))
    edit = travel.wake_in_station(root, travel.Destination("there", *THERE), "expedition")
    assert travel.START_NOTE in edit.ask and travel.GALAXY_NOTE in edit.ask
    assert travel.RENDEZVOUS_NOTE in edit.ask and edit.ask.endswith("Go there anyway?")
    assert "not checked" not in edit.ask
    # not at its start system: nothing to say of it
    root = root_of(_expedition(at_start=False))
    edit = travel.wake_in_station(root, travel.Destination("there", *THERE), "expedition")
    assert travel.START_NOTE not in edit.ask and travel.RENDEZVOUS_NOTE in edit.ask
    # the main game: no question
    plain = save()
    edit = travel.wake_in_station(root_of(plain), travel.Destination("there", *THERE))
    assert edit.ask == ""


def test_a_guessed_galaxy_is_asked_first():
    root = root_of(save())
    edit = goto.to_system(root, travel.Destination("there", *THERE), "base", inferred=True)
    assert goto.INFERRED_NOTE in edit.ask and edit.ask.endswith("Go there anyway?")
    assert goto.to_system(root, travel.Destination("there", *THERE), "base").ask == ""


def test_a_system_row_has_no_place_a_held_change_marks(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import assets
    monkeypatch.setattr(api, "playthrough_of", lambda member: member.pid)
    rows = assets.system_copies(SimpleNamespace(saves=[_live_save()]))
    held = SimpleNamespace(marks=lambda: ([(rows[0].place, ("BaseContext", "SpawnStateData"))],
                                          []))
    marks = dots.Marks(held)
    assert rows and all(marks.of(c.place, c.asset.where) is None for c in rows)


def test_the_newest_version_s_name_wins():
    a = (1, 1, 1, 0x11)
    (row,) = visited.merge([facts([entry(*a)], names=[(ua(0, *a), "New name")]),
                            facts([entry(*a)], names=[(ua(0, *a), "Old name")])])
    assert row.name == "New name"


def test_each_playthrough_keeps_its_own_rows(monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import assets
    monkeypatch.setattr(api, "playthrough_of", lambda member: member.pid)
    one, two = _live_save("0000000000000001", 1), _live_save("0000000000000002", 2)
    rows = assets.system_copies(SimpleNamespace(saves=[one, two]))
    keys = {c.asset.key for c in rows}
    assert len(keys) == len(rows)                       # one identity a row, per playthrough


def test_a_galaxy_nothing_says_is_greyed_for_that_reason():
    from types import SimpleNamespace
    c = SimpleNamespace(galaxy=None, place=SimpleNamespace(platform="steam"),
                        asset=SimpleNamespace(facts={"candidates": []}))
    assert itemactions.go_to_system(None, c).why == itemactions.NO_GALAXY_SAID


def _live_save(pid: str = "0000000000000001", slot: int = 1):
    """A live save's view, as saveindex.read_live gives it, with a visit in an unknown
    galaxy and one where the player is."""
    from types import SimpleNamespace

    from nms_savecraft.saveindex import Place
    systems = facts([entry(1, 1, 1, 0x11), entry(2, 2, 2, 0x22)], galaxy=0)
    member = SimpleNamespace(save_name=f"S{slot}", effective_timestamp=1_790_000_000 + slot,
                             pid=pid)
    place = Place(Path(f"st_{slot}"), "steam", slot, "A")
    return SimpleNamespace(member=member, place=place,
                           facts=SimpleNamespace(systems=systems, active="base"))
