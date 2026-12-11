"""The Inventories page of an asset with several inventories (a ship's technology above its
general inventory). Open all slots acts on the inventory picked, and its words say which one;
the technology inventory's own opens its slots. Supercharged and broken slots show in every
inventory of the page, whichever one is picked. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import itemactions

from .test_gui import close, inventory, open_app, pump, slot

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def _root():
    tech = inventory(slot("HYPERDRIVE", 100, 0, kind="Technology"),
                     slot("LAUNCHER", 100, 1, kind="Technology"))
    tech["SpecialSlots"] = [{"Type": {"InventorySpecialSlotType": "TechBonus"},
                             "Index": {"X": 2, "Y": 0}},
                            {"Type": {"InventorySpecialSlotType": "Broken"},
                             "Index": {"X": 3, "Y": 0}}]
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0)),
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 2)),
                           "Inventory_TechOnly": tech}],
    }}}


@pytest.fixture
def app(tmp_path):
    from nms_savecraft import config

    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _root(), name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _show(app, owner, index, field):
    page = app.show("inventories")
    app.update()
    place = next(s.place for s in app.snapshot.live.saves if s.place.slot == 1)
    page.restore((place, "base", owner, index, field, None, None))
    app.update()
    return page


def _room(monkeypatch, more=3):
    """Every inventory may have ``more`` slots than it has open."""
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 10, "max_height": 6, "max_slots": len(set(inv.valid)) + more})


# --- N1: Open all slots ------------------------------------------------------------------------

def test_the_button_names_the_inventory_it_opens(app, monkeypatch):
    _room(monkeypatch)
    page = _show(app, "ship", 0, "Inventory")
    assert page.open_btn.cget("text") == "Open all general slots"
    assert "Ship: Swift" in itemactions.tip_of(page.open_btn)
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert page.open_btn.cget("text") == "Open all tech slots"
    assert "Ship: Swift - Tech" in itemactions.tip_of(page.open_btn)


def test_the_technology_inventory_s_own_button_opens_its_slots(app, monkeypatch):
    _room(monkeypatch)
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    first = app.snapshot
    page.open_btn.invoke()
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what == "open 3 slots in Ship technology"


def test_a_page_of_one_inventory_keeps_its_plain_words(app, monkeypatch):
    _room(monkeypatch)
    page = _show(app, "exosuit", None, "Inventory")          # the exosuit here has one
    assert len(page._page_of(page.container)) == 1
    assert page.open_btn.cget("text") == "Open all slots"


def test_greyed_it_still_says_why(app, monkeypatch):
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: {
        "max_width": 10, "max_height": 6, "max_slots": len(set(inv.valid))})
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert page.open_btn.instate(["disabled"])
    assert itemactions.tip_of(page.open_btn) == "every slot is open"


# --- N4: supercharged slots show whatever is picked ------------------------------------------

def _cell(page, tag):
    cv = page.canvas
    (item,) = cv.find_withtag(tag)
    return (cv.itemcget(item, "fill"), cv.itemcget(item, "outline"),
            float(cv.itemcget(item, "width")))


def test_supercharged_slots_show_while_the_general_inventory_is_picked(app):
    page = _show(app, "ship", 0, "Inventory")
    page._picked = (2, 0)                                 # a general slot selected
    page.draw()
    p = app.p
    assert [inv.field for inv, _y in page.other_blocks] == ["Inventory_TechOnly"]
    assert _cell(page, "o0cell2_0") == (p["slot_super"], p["super"], 3.0)
    assert _cell(page, "o0cell3_0")[0] == p["slot_damaged"]          # a broken slot: red
    assert _cell(page, "o0cell1_0")[1] == p["border"]                # the others as they were


def test_supercharged_slots_look_the_same_picked_or_not(app):
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    chosen = _cell(page, "cell2_0")
    page = _show(app, "ship", 0, "Inventory")
    assert _cell(page, "o0cell2_0") == chosen
