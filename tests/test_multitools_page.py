"""The Multi-tools page (multi-tools and their cold storage): a save's six carried multi-tools and
its rack storage as tiles; Store in the rack on a carried tool (its menu and the bar), Take out and
Delete... on a stored one; the Assets page's actions for a multi-tool on its menu. Made-up saves in
temp folders; no real dialog opens."""
from __future__ import annotations

import copy

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import toolrack
from nms_savecraft.gui import actions, pages_multitools

from .test_copies import empty_tool, tool
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def _stored(name, seed):
    r = copy.deepcopy(toolrack.EMPTY_RECORD)
    r["MultitoolData"] = tool(name, seed)
    r["ArchivedName"], r["WeaponClass"] = name, {"WeaponStatClass": "Rifle"}
    r["ArchivedInventoryClass"] = {"InventoryClass": "S"}
    return r


def _armoury():
    psd = {"ActiveMultioolIndex": 1, "PrimaryShip": 0, "ShipOwnership": [],
           "ShipUsesLegacyColours": [],
           "Multitools": [tool("Blaster", 1), tool("Lance", 2), tool("Spare", 3), empty_tool(),
                          empty_tool(), empty_tool()],
           toolrack.LIST: [_stored("Old Faithful", 9), _stored("Relic", 10)] + [
               copy.deepcopy(toolrack.EMPTY_RECORD) for _ in range(16)]}
    return {"CommonStateData": {"SaveName": "Armoury"}, "BaseContext": {"PlayerStateData": psd}}


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _armoury(), name="Armoury", saved_at=1_790_000_000)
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


def _page(window):
    page = window.show("multitools")
    page.save_box.current(0)
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _rack(page):
    return {a.text: a for a in page.rack_actions()}


def test_the_page_is_in_the_list_after_ship_slots(window):
    keys = [k for k, _label, _cls in window.page_defs]
    assert keys[keys.index("shipslots") + 1] == "multitools"


def test_the_carried_tools_and_the_rack_are_tiles(window):
    page = _page(window)
    assert sorted(k for k in page.rings if k[0] == "tool") == [("tool", n) for n in range(6)]
    assert sorted(k for k in page.rings if k[0] == "stored") == [("stored", 0), ("stored", 1)]
    assert "3 of 6" in page.carried_title.cget("text")
    assert "2 of 18" in page.rack_title.cget("text")
    assert page.tool_name(0) == "Blaster"


def test_store_in_the_rack_is_on_a_tool_s_menu_and_holds_the_change(window):
    page = _page(window)
    entries = {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(3)}
    assert entries[pages_multitools.STORE] is False                   # an empty slot
    entries = {label.split(": ")[0]: on for label, _cmd, on in page.menu_entries(1)}
    assert entries[pages_multitools.STORE] is False                   # the one in use
    entries = {label: cmd for label, cmd, on in page.menu_entries(2) if on}
    assert "Rename..." in entries                                     # the Assets page's too
    with testing.game_closed():
        entries[pages_multitools.STORE]()
    assert window.held.changes[0].what == "store the multi-tool 'Spare' in the rack"


def test_the_bar_acts_on_the_tool_chosen(window):
    page = _page(window)
    page.choose(0)
    with testing.game_closed():
        page._bar(pages_multitools.STORE)
    assert window.held.changes[0].what == "store the multi-tool 'Blaster' in the rack"


def test_take_out_and_delete_need_a_stored_tool_chosen(window, monkeypatch):
    page = _page(window)
    assert _rack(page)[pages_multitools.TAKE_OUT].why == pages_multitools.CHOOSE_STORED
    page.choose_stored(1)
    with testing.game_closed():
        _rack(page)[pages_multitools.TAKE_OUT].command()
    assert window.held.changes[0].what == "take 'Relic' out of the multi-tool rack"
    page.read()                                 # as on_held does while the page shows
    assert sorted(k for k in page.rings if k[0] == "stored") == [("stored", 0)]
    assert "4 of 6" in page.carried_title.cget("text")
    page.choose_stored(0)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        _rack(page)[pages_multitools.DELETE].command()
    assert asked and "Old Faithful" in asked[0]
    assert window.held.changes[-1].what == "delete 'Old Faithful' from the multi-tool rack"


def test_while_the_game_runs_nothing_changes(window, monkeypatch):
    page = _page(window)
    page.choose_stored(0)
    page.choose(2)
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["!disabled"])
    monkeypatch.setattr(type(window), "read_only", property(lambda _s: True), raising=False)
    page.on_read_only()
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["disabled"])
    store = next(b for b in page.bar_buttons if b.cget("text") == pages_multitools.STORE)
    assert store.instate(["disabled"])
