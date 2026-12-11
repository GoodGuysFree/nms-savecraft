"""Copy to another save for systems visited (U30). Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import assets
from nms_savecraft.gui import actions, itemactions

from .test_copy_systems import SYSTEM, _system


def _one_steam_save():
    place = SimpleNamespace(platform="steam")
    return place, SimpleNamespace(snapshot=SimpleNamespace(live=SimpleNamespace(
        saves=[SimpleNamespace(place=place)])))


def test_a_system_goes_into_its_own_save_with_no_other_steam_save():
    """A system's own save is a target (it may lack the system): one Steam
    save is enough; any other kind still needs another."""
    place, app = _one_steam_save()
    system = SimpleNamespace(asset=_system(), place=place)
    ship = SimpleNamespace(asset=SimpleNamespace(kind="ship"), place=place)
    assert actions.copy_targets(app.snapshot, system) and not actions.copy_targets(app.snapshot, ship)
    assert itemactions.copy_to_why(app, system) == ""


def test_the_system_copied_is_marked_on_its_row(app, monkeypatch):  # noqa: F811
    """The change marks the row the target's playthrough lists the system on (its
    galaxy: the one the target's player is in, as the list carries it)."""
    held = {}
    monkeypatch.setattr(actions, "run_edit", lambda app_, place, build, **kw: held.update(kw))
    first, second = app.snapshot.live.saves[:2]
    c = assets.Copy(first.place, "First", 1, 1, 0, _system(), "visited")
    from nms_save_vault.core import testing
    with testing.game_closed():         # the real game running on the machine is not asked
        actions._copy_system(app, c, second.place, "base")
    pid = api.playthrough_of(second.member)
    assert held["marks"] == (("VisitedSystems", str(pid), "0", *map(str, SYSTEM)),)


from .test_gui import app, world  # noqa: E402, F401 - the fixtures
