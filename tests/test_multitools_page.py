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
from .test_gui import close, fire, open_app, pump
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
    store = next(b for b in page.bar_buttons if b.cget("text") == pages_multitools.STORE)
    page.choose(2)
    assert store.instate(["!disabled"])
    page.choose_stored(0)
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["!disabled"])
    monkeypatch.setattr(type(window), "read_only", property(lambda _s: True), raising=False)
    page.on_read_only()
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["disabled"])
    page.choose(2)
    assert store.instate(["disabled"])


def _click(widget):
    """A left click on ``widget``, through the window, as the mouse gives it."""
    widget.event_generate("<Button-1>", x=4, y=4)
    widget.event_generate("<ButtonRelease-1>", x=4, y=4)
    widget.update()


def _boxed(page) -> list:
    """The tiles boxed in the accent colour: what shows as chosen."""
    accent = page.app.p["accent"]
    return sorted(k for k, ring in page.rings.items()
                  if ring.cget("highlightbackground") == accent)


def _frame(page, key):
    return page.rings[key].winfo_children()[0]


def test_choosing_a_stored_tool_lets_the_carried_tool_chosen_go(window):
    """One thing chosen on the page at a time: a tool in the rack chosen after a carried one,
    only it is boxed and the bar's buttons grey."""
    page = _page(window)
    store = next(b for b in page.bar_buttons if b.cget("text") == pages_multitools.STORE)
    _click(_frame(page, ("tool", 2)))
    assert _boxed(page) == [("tool", 2)] and store.instate(["!disabled"])
    _click(_frame(page, ("stored", 1)))
    assert _boxed(page) == [("stored", 1)]
    assert page.selected is None and page.stored == 1
    assert store.instate(["disabled"]) and page.what.cget("text") == ""
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["!disabled"])


def test_choosing_a_carried_tool_lets_the_stored_tool_chosen_go(window):
    page = _page(window)
    _click(_frame(page, ("stored", 0)))
    assert _boxed(page) == [("stored", 0)]
    _click(_frame(page, ("tool", 0)))
    assert _boxed(page) == [("tool", 0)]
    assert page.stored is None and page.selected == 0
    assert page.rack_buttons[pages_multitools.TAKE_OUT].instate(["disabled"])
    with testing.game_closed():
        page._bar(pages_multitools.STORE)
    assert window.held.changes[0].what == "store the multi-tool 'Blaster' in the rack"


def test_the_keyboard_choosing_a_tool_lets_the_other_go(window):
    page = _page(window)
    _click(_frame(page, ("tool", 1)))
    fire(page.rings[("stored", 1)], "<space>")
    page.update()
    assert _boxed(page) == [("stored", 1)] and page.selected is None
    fire(page.rings[("tool", 2)], "<space>")
    page.update()
    assert _boxed(page) == [("tool", 2)] and page.stored is None


def test_a_dragged_tool_carries_its_picture_and_it_goes_when_let_go(window):
    """GGF 2026-12-29: dragging a multi-tool to the rack shows its picture moving, as on
    Ship slots; its name while the picture is not drawn; gone when let go."""
    from types import SimpleNamespace
    import tkinter as tk
    page = _page(window)
    page.images[("tool", 0)] = tk.PhotoImage(width=20, height=10)
    at = page.rings[("tool", 0)]
    x, y = at.winfo_rootx() + 5, at.winfo_rooty() + 5
    page._press(SimpleNamespace(x_root=x, y_root=y), ("tool", 0))
    page._motion(SimpleNamespace(x_root=x + 2, y_root=y + 2))
    assert page._ghost is None                                   # a click is not a drag yet
    page._motion(SimpleNamespace(x_root=x + 40, y_root=y + 40))
    ghost = page._ghost
    assert ghost is not None and ghost.winfo_exists()
    assert str(ghost.winfo_children()[0].cget("image")) == str(page.images[("tool", 0)])
    page._release(SimpleNamespace(x_root=-5000, y_root=-5000, state=0))   # over nothing
    assert page._ghost is None and not ghost.winfo_exists()
    page.images.clear()
    page._press(SimpleNamespace(x_root=10, y_root=10), ("stored", 0))
    page._motion(SimpleNamespace(x_root=60, y_root=60))
    assert page._ghost.winfo_children()[0].cget("text")          # its name, while undrawn
    page._release(SimpleNamespace(x_root=-5000, y_root=-5000, state=0))
    assert page._ghost is None
