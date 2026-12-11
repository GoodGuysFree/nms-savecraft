"""Supercharge all slots and Revert supercharged in the window: the Inventories page's buttons
and its grid's right-click menu, and an asset's menu beside Set class. Made-up saves."""
from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import actions, itemactions, widgets

from .test_gui import pump
from .test_page_open_all_and_supercharged import _show, app  # noqa: F401 - the fixture


def _menu(page, monkeypatch, x, y) -> dict[str, bool]:
    shown = {}

    def popup(menu, *_a):
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "command":
                shown[menu.entrycget(i, "label")] = widgets.entry_state(menu, i) != "disabled"
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    # the cell itself, wherever the page draws the inventory picked
    monkeypatch.setattr(page, "_switch_at", lambda e: False)
    monkeypatch.setattr(page, "_cell_at", lambda e: (x, y))
    page._context(SimpleNamespace(x=0, y=0, x_root=0, y_root=0))
    return shown


def test_the_technology_inventory_s_buttons_and_why_they_are_greyed(app):
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert page.charge_btn.instate(["!disabled"])
    assert page.revert_btn.instate(["disabled"])
    assert itemactions.tip_of(page.revert_btn) == ie.DEFAULT_UNKNOWN
    page = _show(app, "ship", 0, "Inventory")              # not a technology inventory
    assert page.charge_btn.instate(["disabled"])
    assert itemactions.tip_of(page.charge_btn) == ie.NOT_CHARGEABLE


def test_supercharge_all_asks_once_and_one_undo_takes_it_back(app, monkeypatch):
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append((title, text)) or True)
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    first = app.snapshot
    page.charge_btn.invoke()
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    assert len(asked) == 1 and asked[0][1].endswith("Supercharge all anyway?")
    assert app.held.changes[-1].what.startswith("supercharge all slots of")
    assert len(app.held.changes) == 1
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert set(page.container.valid) <= {(s.x, s.y) for s in page.container.special
                                         if s.kind == "TechBonus"}
    assert page.charge_btn.instate(["disabled"])
    assert itemactions.tip_of(page.charge_btn) == ie.ALL_SUPERCHARGED


def test_the_grid_s_menu_offers_both_greyed_with_why(app, monkeypatch):
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    shown = _menu(page, monkeypatch, 0, 0)
    assert shown.get(itemactions.SUPERCHARGE_ALL) is True, shown
    assert shown[f"{itemactions.REVERT_SUPERCHARGED}: {ie.DEFAULT_UNKNOWN}"] is False
    page = _show(app, "ship", 0, "Inventory")
    assert not any(k.startswith(itemactions.SUPERCHARGE_ALL) for k in _menu(page, monkeypatch,
                                                                            0, 0))


def test_an_asset_s_menu_has_them_beside_its_class(app):
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    groups = itemactions.of_asset(app, copy, here="assets")
    found = {a.text: a for g in groups for a in g}
    assert found[itemactions.SUPERCHARGE_ALL].why == ""
    assert found[itemactions.REVERT_SUPERCHARGED].why == ie.DEFAULT_UNKNOWN


def test_an_asset_s_supercharge_all_acts_on_its_technology_inventory(app, monkeypatch):
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    copy = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship")
    first = app.snapshot
    assert actions.supercharge_all(app, copy) is not None
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what.startswith("supercharge all slots of")
    page = _show(app, "ship", 0, "Inventory_TechOnly")
    assert ie.supercharge_all_refused(page.container, None) == ie.ALL_SUPERCHARGED
