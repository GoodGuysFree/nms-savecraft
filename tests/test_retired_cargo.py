"""The cargo inventories (``Inventory_Cargo`` of ships, corvettes, the exosuit and exocraft;
``FreighterInventory_Cargo``) the game no longer uses. The Inventories page lists one only
while it still holds something, says in its title that the game no longer uses it, and offers
only taking things out of it: no Open all, Fill, Supercharge, Add item or paste. Its data still
travels with copies and conversions (not changed here). Made-up saves."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import history, present
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import itemactions, pages_inventory, widgets

from .test_gui import close, inventory, open_app, pump, slot

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
#: What a cargo inventory still offers for a stack: taking it out.
TAKE_OUT = {"Move to another inventory...", "Copy to another inventory...",
            "Move to another save...", "Copy to another save...", "Remove",
            pages_inventory.COPY_STACKS, pages_inventory.PARK}


def _root():
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0,
        "Inventory": inventory(slot("OXYGEN", 250, 0)),
        "Inventory_Cargo": inventory(),                 # open slots, nothing in them
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]},
                           "Inventory": inventory(slot("OXYGEN", 900, 2)),
                           "Inventory_Cargo": inventory(slot("FUEL1", 7, 1))}],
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


def _cargo(app):
    page = _show(app, "ship", 0, "Inventory_Cargo")
    assert page.container is not None and page.container.field == "Inventory_Cargo"
    return page


def _offered(page, monkeypatch, x, y) -> dict[str, str]:
    """The slot menu's commands for cell (x, y) of the inventory shown: label -> its state."""
    shown = {}

    def popup(menu, *_a):
        for i in range((menu.index("end") or -1) + 1):
            if menu.type(i) == "command":
                shown[menu.entrycget(i, "label")] = widgets.entry_state(menu, i)
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    monkeypatch.setattr(page, "_switch_at", lambda e: False)
    monkeypatch.setattr(page, "_cell_at", lambda e: (x, y))
    page._context(SimpleNamespace(x=0, y=0, x_root=0, y_root=0))
    return shown


def _inv(field, valid=(), items=()):
    slots = tuple(SimpleNamespace(item=i) for i in items)
    return SimpleNamespace(context="base", owner="ship", index=0, field=field, where=(),
                           width=1, height=1, valid=tuple(valid), special=(),
                           inventory_class="C", stack_group=None, slots=slots)


# --- listed only while it holds something ---------------------------------------------------

@pytest.mark.parametrize("field", ["Inventory_Cargo", "FreighterInventory_Cargo"])
def test_a_cargo_inventory_is_listed_only_while_it_holds_something(field):
    assert not pages_inventory.listed(_inv(field))
    assert not pages_inventory.listed(_inv(field, valid=[(0, 0), (1, 0)]))   # open, empty
    assert pages_inventory.listed(_inv(field, items=["OXYGEN"]))


def test_the_page_lists_the_ship_s_cargo_with_items_not_the_exosuit_s_empty_one(app):
    page = _show(app, "exosuit", None, "Inventory")
    fields = {(i.owner, i.field) for i in page.inventories}
    assert ("ship", "Inventory_Cargo") in fields
    assert ("exosuit", "Inventory_Cargo") not in fields


def test_a_cargo_inventory_is_never_a_place_a_stack_goes():
    assert ie.retired(_inv("Inventory_Cargo")) and ie.retired(_inv("FreighterInventory_Cargo"))
    assert not ie.retired(_inv("Inventory"))
    assert not pages_inventory._listed(_inv("Inventory_Cargo", valid=[(0, 0)], items=["OXYGEN"]))


# --- its title says the game no longer uses it ----------------------------------------------

def test_its_title_says_the_game_no_longer_uses_it(app):
    page = _cargo(app)
    assert "no longer used by the game" in page.title.cget("text")
    assert present.inventory_title("ship", "Inventory_Cargo", "Swift") == \
        "Ship: Swift - Cargo (no longer used by the game)"
    assert present.inventory_label("ship", "Inventory_Cargo", "Swift") == "Ship: Swift - unused cargo"


def test_history_names_it_unused_cargo():
    assert history._FRIENDLY["Inventory_Cargo"] == "unused cargo"


# --- only taking things out -----------------------------------------------------------------

def test_every_tool_button_is_greyed_saying_why(app):
    page = _cargo(app)
    for b in page.tool_buttons + [page.open_btn, page.split_btn]:
        assert b.instate(["disabled"]), b.cget("text")
    for b in page.tool_buttons + [page.open_btn]:
        assert itemactions.tip_of(b) == ie.RETIRED
    assert "cargo" not in page.open_btn.cget("text").lower()
    assert "cargo" not in itemactions.tip_of(page.open_btn).lower()


def test_a_stack_s_menu_offers_only_taking_it_out(app, monkeypatch):
    page = _cargo(app)
    stack = next(s for s in page.container.slots if s.item)
    offered = _offered(page, monkeypatch, stack.x, stack.y)
    assert "Remove" in offered and "Move to another inventory..." in offered
    actions = {label.split(": ")[0] for label in offered}       # a greyed one says why after it
    assert actions <= TAKE_OUT, actions - TAKE_OUT


def test_an_empty_slot_s_menu_offers_nothing_to_put_in(app, monkeypatch):
    page = _cargo(app)
    taken = {(s.x, s.y) for s in page.container.slots if s.item}
    empty = next(v for v in page.container.valid if v not in taken)
    offered = _offered(page, monkeypatch, *empty)
    assert not [label for label in offered if label.startswith(("Add", "Paste", "Supercharge",
                                                                 "Open", "Install"))]


def test_nothing_is_pasted_into_it(app):
    page = _cargo(app)
    page.app.clipboard = SimpleNamespace(clip=SimpleNamespace(kind=pages_inventory.itemclip.KIND))
    page._picked = page.container.valid[0]
    assert page._paste_why(False) == ie.RETIRED
    assert page._paste_why(True) == ie.RETIRED


def test_a_drag_inside_it_moves_nothing(app, monkeypatch):
    page = _cargo(app)
    stack = next(s for s in page.container.slots if s.item)
    called = []
    monkeypatch.setattr(page, "_edit", lambda *a, **k: called.append(a))
    page._drag = (stack, page._ref(stack), page._place())
    page._pressed_at = (0, 0)
    monkeypatch.setattr(page, "_cell_at", lambda e: (stack.x + 1, stack.y))
    monkeypatch.setattr(page.canvas, "canvasx", lambda v: 100)
    monkeypatch.setattr(page.canvas, "canvasy", lambda v: 100)
    page._release(SimpleNamespace(x=100, y=100, state=0))
    assert not called
