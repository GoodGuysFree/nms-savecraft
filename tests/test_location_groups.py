"""Saved locations in groups (a save can hold almost 2,000 saved locations; grouped like space
stations, other people's bases): under Saved locations on
the Assets page, a row for each kind the save keeps (TeleporterType), with its count. Made-up
saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from .test_goto import THERE
from .test_gui import close, open_app, pump, save, world  # noqa: F401


def _endpoint(kind, name, n):
    return {"UniverseAddress": {"RealityIndex": THERE[0], "GalacticAddress": {
                "VoxelX": 10 + n, "VoxelY": -2, "VoxelZ": 30, "SolarSystemIndex": 0x55,
                "PlanetIndex": 1}},
            "Position": [1.0, 2.0, 3.0], "TeleporterType": kind, "Name": name,
            "CalcWarpOffset": False, "IsFavourite": False}


PLACES = [("Spacestation", "Hub"), ("Spacestation", "Port"), ("ExternalBase", "Theirs"),
          ("ExternalBase", "Friend's"), ("ExternalBase", "Stranger's"), ("Base", "Mine"),
          ("Settlement", "Haven"), ("Freighter", "Ark"), ("Nexus", "Odd one")]


@pytest.fixture
def window(world, tmp_path):
    live, settings, cache = world
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["TeleportEndpoints"] = [
        _endpoint(kind, name, n) for n, (kind, name) in enumerate(PLACES)]
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_500)
    with testing.game_closed():
        win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                       watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _kinds(page):
    return {i: page.kinds.item(i, "values") for i in page.kinds.get_children()}


def test_saved_locations_are_counted_by_kind_under_their_row(window):
    page = window.show("assets")
    window.update()
    kinds = _kinds(page)
    rows = list(kinds)
    assert kinds["location"][1] == "9"
    after = rows[rows.index("location") + 1:]
    groups = {i: (str(v[0]).strip(), v[1]) for i, v in kinds.items() if i.startswith("location/")}
    # a tester took "Your bases" for the Bases list; then
    # "Base teleporters", as wide as "Other players' bases"
    assert groups == {"location/Base": ("Base teleporters", "1"),
                      "location/ExternalBase": ("Other players' bases", "3"),
                      "location/Spacestation": ("Space stations", "2"),
                      "location/Freighter": ("Freighters", "1"),
                      "location/other": ("Other", "1")}     # a settlement's: Settlements lists it
    # (settlements are not shown twice)
    assert after[:len(groups)] == list(groups)         # right under Saved locations
    assert str(kinds["location/Base"][0]).startswith(" ")   # indented under it


def test_a_group_lists_its_locations_alone(window):
    page = window.show("assets")
    window.update()
    page.kinds.selection_set("location/ExternalBase")
    page._on_kind()
    window.update()
    names = sorted(c.asset.name for c in page.rows.values())
    assert names == ["Friend's", "Stranger's", "Theirs"]
    page.kinds.selection_set("location/other")
    page._on_kind()
    window.update()
    assert [c.asset.name for c in page.rows.values()] == ["Odd one"]
    page.kinds.selection_set("location")
    page._on_kind()
    window.update()
    assert len(page.rows) == 9                          # the whole kind still


def test_ctrl_click_kinds_lists_every_kind_picked(window):
    """Multi-tools and freighters both ticked show everything that is either, not only the
    last kind ticked."""
    page = window.show("assets")
    window.update()
    ships = sum(c.asset.kind == "ship" for c in page.snap.index.copies)
    assert ships
    page.kinds.selection_set(("location/ExternalBase", "location/Spacestation"))
    page._on_kind()
    window.update()
    assert sorted(c.asset.name for c in page.rows.values()) == \
        ["Friend's", "Hub", "Port", "Stranger's", "Theirs"]
    page.kinds.selection_set(("ship", "location/Spacestation"))
    page._on_kind()
    window.update()
    kinds = [c.asset.kind for c in page.rows.values()]
    assert kinds.count("ship") == ships and kinds.count("location") == 2
    page._fill_kinds()                                  # made again: both still picked
    assert set(page.kinds.selection()) == {"ship", "location/Spacestation"}
    page.kinds.selection_set(("all", "ship"))           # All with another: everything
    page._on_kind()
    window.update()
    assert page.kind == ""
