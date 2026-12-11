"""Copy to another save for a saved location (U30: space stations and
other players' bases; not a Geobay or a save beacon). The teleporter's entry as it is, appended (it
shows first), not featured nor a favourite, another player's base with no alliance; one the
game would take for the same destination is not added twice; at the game's cap for its type,
the oldest of that type goes. Made-up saves."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, writer
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_gui import save

ALLIED = {"Id": [7, 8, 9, 10]}


def port(kind, name, ssi=0x55, position=(1.0, 2.0, 3.0), facing=(0.0, 0.0, 1.0), galaxy=0,
         favourite=False, x=10):
    return {"UniverseAddress": {"RealityIndex": galaxy, "GalacticAddress": {
        "VoxelX": x, "VoxelY": -2, "VoxelZ": 30, "SolarSystemIndex": ssi, "PlanetIndex": 1}},
        "Position": list(position), "Facing": list(facing), "TeleporterType": kind,
        "Name": name, "CalcWarpOffset": kind in ("Base", "ExternalBase"), "IsFeatured": True,
        "IsFavourite": favourite, "AllianceId": json.loads(json.dumps(ALLIED))}


def _root(ports, expedition=None) -> dict:
    plain = save("A save")
    plain["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = list(ports)
    if expedition is not None:
        plain["ExpeditionContext"] = {"PlayerStateData": {
            "UniverseAddress": {"RealityIndex": 0}, "TeleportEndpoints": list(expedition)}}
    return api.parse_text(api.dumps(testing.obfuscated(plain)))


SOURCE = [port("Spacestation", "Hub", favourite=True), port("ExternalBase", "Their place", x=11),
          port("Base", "Home", x=12), port("Settlement", "Haven", x=13),
          port("Spacestation", "Nowhere", ssi=0, x=14),
          port("ExternalBase", "Unfaced", facing=(0.0, 0.0, 0.0), x=15)]


def _location(source, name) -> api.Asset:
    return next(a for a in api.assets_of(source) if a.kind == "location" and a.name == name)


def _ports(edit, target) -> list:
    """The main game's teleporter list of ``target`` once ``edit`` is made."""
    assert all("TeleportEndpoints" in c.where for c in edit.changes)
    after = api.parse_text(api.edit_text(api.dumps(target), edit.changes))
    return api.items(after, "BaseContext", "PlayerStateData", "TeleportEndpoints")


def test_a_station_is_appended_as_it_is_not_a_favourite():
    source, target = _root(SOURCE), _root([port("Spacestation", "Mine", x=40)])
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    assert edit.what == "copy the saved location 'Hub' in from another save" and not edit.ask
    after = _ports(edit, target)
    assert len(after) == 2 and api.get(after[0], "Name") == "Mine"
    got = after[-1]
    assert api.get(got, "Name") == "Hub" and api.get(got, "TeleporterType") == "Spacestation"
    assert api.get(got, "IsFavourite") is False and api.get(got, "IsFeatured") is False
    assert api.get(got, "UniverseAddress", "GalacticAddress", "VoxelX") == 10
    assert api.get(got, "Position") == [1.0, 2.0, 3.0]
    assert list(api.get(got, "AllianceId").values()) == [[7, 8, 9, 10]]   # a station keeps it


def test_another_player_s_base_loses_its_alliance_and_asks_first():
    source, target = _root(SOURCE), _root([])
    edit = copies.copy_asset(source, _location(source, "Their place"), target)
    assert "online" in edit.ask
    got = _ports(edit, target)[-1]
    assert list(api.get(got, "AllianceId").values()) == [[0, 0, 0, 0]]
    assert api.get(got, "CalcWarpOffset") is True


@pytest.mark.parametrize("name", ["Home", "Haven", "Nowhere", "Unfaced"])
def test_what_the_game_would_not_list_or_would_drop_is_refused(name):
    """A base's own teleporter goes with its base; a settlement's is the game's; a system
    index 0 is no address; a zero facing the game drops when it adds one (73A)."""
    source, target = _root(SOURCE), _root([])
    with pytest.raises(EditError):
        copies.copy_asset(source, _location(source, name), target)


@pytest.mark.parametrize("theirs", [port("Spacestation", "Hub", position=(500.0, 0.0, 0.0)),
                                    port("Spacestation", "Other", position=(1.5, 2.0, 3.0))])
def test_the_same_destination_there_already_is_refused(theirs):
    """The game's own rule: same type, galaxy and system (planet aside), and the same name or
    a place within 1 unit."""
    source, target = _root(SOURCE), _root([theirs])
    with pytest.raises(EditError, match="already"):
        copies.copy_asset(source, _location(source, "Hub"), target)


def test_another_galaxy_s_is_another_destination():
    source, target = _root(SOURCE), _root([port("Spacestation", "Hub", galaxy=3)])
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    assert len(_ports(edit, target)) == 2


def test_at_the_cap_the_oldest_of_its_type_goes():
    mine = [port("ExternalBase", "First other", x=60)] + [
        port("Spacestation", f"S{n}", x=100 + n) for n in range(copies.LOCATION_CAPS["Spacestation"])]
    source, target = _root(SOURCE), _root(mine)
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    names = [api.get(p, "Name") for p in _ports(edit, target)]
    assert names[0] == "First other" and "S0" not in names and names[-1] == "Hub"
    assert len(names) == len(mine)


def test_it_goes_into_the_game_it_is_in():
    """Same context only."""
    source = _root([], expedition=[port("Spacestation", "Far hub")])
    target = _root([], expedition=[])
    edit = copies.copy_asset(source, _location(source, "Far hub"), target, "expedition")
    (change,) = edit.changes
    assert change.where[0] == "ExpeditionContext"


def test_into_a_save_without_the_list_it_is_added():
    source = _root(SOURCE)
    plain = save("Bare")
    target = api.parse_text(api.dumps(testing.obfuscated(plain)))
    (change,) = copies.copy_asset(source, _location(source, "Hub"), target).changes
    assert isinstance(change, api.AddMember)


def test_a_copy_is_written_and_read_back(tmp_path):
    live = tmp_path / "st_76561198000000001"
    one, two = save("Source"), save("Target")
    one["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = list(SOURCE)
    two["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = [port("Spacestation", "Mine",
                                                                      x=40)]
    testing.write_steam_save(live, 1, one, name="Source")
    testing.write_steam_save(live, 2, two, name="Target")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        source = api.read_member(api.scan_save_dir(live).slots[1].newest).root
        wanted = _location(source, "Hub")
        ready = writer.prepare(Place(live, "steam", 2, "A"),
                               lambda root: copies.copy_asset(source, wanted, root),
                               vault_root=vault, live_dirs=[live])
        assert not ready.plan.blocked, writer.notices(ready.plan)
        assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = api.read_member(api.scan_save_dir(live).slots[2].newest).root
    assert [a.name for a in api.assets_of(after) if a.kind == "location"] == ["Mine", "Hub"]


def _app_with(target_copy):
    index = SimpleNamespace(everywhere=lambda c: [c], copies=[target_copy])
    live = SimpleNamespace(saves=[SimpleNamespace(place="there", facts=SimpleNamespace(room={}))])
    return SimpleNamespace(snapshot=SimpleNamespace(index=index, live=live))


@pytest.mark.parametrize("name, holds", [("Hub", True), ("Elsewhere", False)])
def test_a_save_with_that_destination_is_greyed(name, holds):
    from nms_savecraft.gui import actions
    source = _root(SOURCE)
    hub = _location(source, "Hub")
    theirs = _root([port("Spacestation", name, position=(900.0, 0.0, 0.0))])
    there = SimpleNamespace(place="there", load="", asset=_location(theirs, name))
    why = actions._target_why(_app_with(there), SimpleNamespace(asset=hub, place="here"))
    assert why("there", "base") == (actions.HOLDS_IT if holds else "")


def test_the_card_offers_it_for_a_station_and_another_s_base_only(app):  # noqa: F811
    from nms_savecraft import assets
    from nms_savecraft.gui import itemactions
    source = _root(SOURCE)
    place = app.snapshot.live.saves[0].place

    def offered(name):
        c = assets.Copy(place, "First", 1, 1, 0, _location(source, name), "")
        return next((a for g in itemactions.of_asset(app, c, here="assets") for a in g
                     if a.text == "Copy to another save..."), None)
    assert offered("Hub").why in ("", itemactions.NO_OTHER_STEAM)
    assert offered("Their place").why in ("", itemactions.NO_OTHER_STEAM)
    assert offered("Home").why == itemactions.BASE_PORT
    assert offered("Haven").why == itemactions.NOT_COPIED_LOCATION


from .test_gui import app, world  # noqa: E402, F401 - the fixtures


def _full(kind, n):
    return [port("Spacestation", "Mine", x=60)] + [port(kind, f"S{k}", x=100 + k) for k in range(n)]


def test_at_the_cap_it_asks_first_naming_the_one_that_goes():
    """G74: another station used to go without a word: asked first, the oldest of its type
    named."""
    source = _root(SOURCE)
    target = _root(_full("Spacestation", copies.LOCATION_CAPS["Spacestation"]))
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    assert edit.ask == ("That save's teleporter keeps 70 space stations; 'Mine', the oldest, "
                        "goes to make room. Copy anyway?")


def test_another_player_s_base_at_the_cap_asks_both():
    source = _root(SOURCE)
    target = _root(_full("ExternalBase", copies.LOCATION_CAPS["ExternalBase"] + 1))
    edit = copies.copy_asset(source, _location(source, "Their place"), target)
    assert "online" in edit.ask
    assert "keeps 60 other players' bases; 'S0', the oldest, goes to make room" in edit.ask
