"""A "drop here" tile at the end of the Starship Archive and of the multi-tool rack, while
they have room, and drag and drop on the
Multi-tools page: a carried tool dropped on the rack is stored, a stored one dropped on an empty
slot is taken out (into the first empty slot: the carried tools stay together). With no rack
built, the page says so. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, toolrack
from nms_savecraft.gui import pages_multitools, pages_shipslots

from .test_gui import applied, close, open_app, pump
from .test_multitools_page import _armoury
from .test_multitools_page import _page as _tools_page
from .test_multitools_page import window  # noqa: F401 - the Multi-tools fixture
from .test_play_unlocks import data_root
from .test_ship_archive_page import _keeper
from .test_ship_archive_page import _page as _slots_page


def _texts(widget) -> str:
    out = [str(widget.cget("text"))] if "text" in widget.keys() else []
    for child in widget.winfo_children():
        out.append(_texts(child))
    return " ".join(x for x in out if x)


def _deepest(widget):
    """A widget inside ``widget``, as the pointer finds one over it."""
    while widget.winfo_children():
        widget = widget.winfo_children()[-1]
    return widget


def _pointing_at(page, monkeypatch, widget):
    """The pointer over ``widget``, whatever else other tests' windows show on the screen."""
    monkeypatch.setattr(page, "winfo_containing", lambda _x, _y: _deepest(widget))


# --- Multi-tools --------------------------------------------------------------------------

def test_the_rack_ends_with_a_drop_here_tile(window):
    page = _tools_page(window)
    tile = page.drop_tile
    assert tile is not None and tile.winfo_exists()
    assert pages_multitools.DROP_TOOL in _texts(tile)
    info = tile.grid_info()                   # after the two stored tools
    assert (int(info["row"]), int(info["column"])) == page._rack_place(2)


def test_a_carried_tool_dropped_on_the_rack_is_stored(window, monkeypatch):
    page = _tools_page(window)
    with monkeypatch.context() as m:        # only this: undo() would undo conftest's guards too
        _pointing_at(page, m, page.drop_tile)
        assert page._target_at(0, 0) == ("rack",)
        _pointing_at(page, m, page.rings[("tool", 4)])
        assert page._target_at(0, 0) == ("tool", 4)
    with testing.game_closed():
        page.drop(("tool", 2), ("rack",))               # Spare: not the one in use
        assert len(window.held) == 1
        applied(window)
    page = _tools_page(window)
    assert "Spare" in [r.name for r in page.rack.records]


def test_a_stored_tool_dropped_on_an_empty_slot_is_taken_out(window):
    page = _tools_page(window)
    with testing.game_closed():
        page.drop(("stored", 0), ("tool", 4))           # an empty slot, not the first one
        assert len(window.held) == 1
        applied(window)
    page = _tools_page(window)
    tools = api.items(page._psd(), "Multitools")
    # into the first empty slot: the game drops a tool that comes after an empty entry
    assert api.get(tools[3], "Name") == "Old Faithful" and not api.get(tools[4], "Name")


def test_a_drop_that_cannot_be_done_changes_nothing(window):
    page = _tools_page(window)
    with testing.game_closed():
        page.drop(("tool", 1), ("rack",))               # Lance: the one in use
        page.drop(("stored", 0), ("tool", 0))           # a slot that holds a tool
    assert len(window.held) == 0


def test_with_no_rack_built_the_page_says_so(tmp_path):
    root = _armoury()
    root["BaseContext"]["PlayerStateData"][toolrack.LIST] = []
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="Armoury", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            page = _tools_page(win)
            assert page.drop_tile is None
            assert page.no_rack.winfo_manager() == "grid"
            assert "No multi-tool rack" in page.no_rack.cget("text")
        finally:
            close(win)


# --- the Starship Archive -------------------------------------------------------------------

@pytest.fixture
def keeper(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _keeper(), name="Keeper", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def test_the_archive_ends_with_a_drop_here_tile_a_ship_can_be_dropped_on(keeper, monkeypatch):
    page = _slots_page(keeper)
    tile = page.archive_drop
    assert tile is not None and tile.winfo_exists()
    assert pages_shipslots.DROP_SHIP in _texts(tile)
    _pointing_at(page, monkeypatch, tile)
    assert page._over_archive(0, 0)


def test_a_full_archive_has_no_drop_tile(tmp_path):
    root = _keeper()
    from nms_savecraft import shiparchive
    from .test_ship_archive_page import _stored
    root["BaseContext"]["PlayerStateData"][shiparchive.LIST] = [
        _stored(f"Ship {i}", 0x100 + i) for i in range(18)]
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="Keeper", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            page = _slots_page(win)
            assert page.archive_drop is None
        finally:
            close(win)



def test_a_drop_that_does_nothing_says_why(window):
    page = _tools_page(window)
    page.drop(("tool", 2), ("tool", 4))
    assert "onto the rack" in window.status_text.get()
    page.drop(("stored", 0), ("rack",))
    assert "onto an empty slot" in window.status_text.get()


def test_a_redraw_ends_a_drag(window):
    page = _tools_page(window)
    page._drag = {"what": ("tool", 2), "x": 0, "y": 0, "moved": True}
    page.configure(cursor="fleur")
    page.fill()
    assert page._drag is None and str(page.cget("cursor")) == ""
