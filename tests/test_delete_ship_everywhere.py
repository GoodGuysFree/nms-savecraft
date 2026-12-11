"""Delete ship... wherever a ship's menu is: the Assets and Inventories pages' menus hold the same
delete as the Ship slots page (shipslots.delete, asked every time), on the ship's own slot of its
own save; the main game's ships only, as Ship slots shows them. Made-up saves; no real dialog."""
from __future__ import annotations

import dataclasses

from nms_savecraft import shipslots
from nms_savecraft.gui import actions, itemactions

from .test_gui import app, world  # noqa: F401 - the fixtures


def _entry(app, copy, here="assets"):
    groups = itemactions.of_asset(app, copy, here=here)
    return next(a for g in groups for a in g if a.text == "Delete ship...")


def _ship(app, flown=False):
    """The made-up save's one ship, Swift, is the one flown; as another ship (``flown``
    False) it is offered for deleting, as the one flown it is greyed."""
    page = app.show("assets")
    c = next(c for c in page.rows.values() if c.asset.kind == "ship")
    assert c.asset.current
    return c if flown else dataclasses.replace(c, asset=dataclasses.replace(c.asset,
                                                                          current=False))


def test_the_ship_flown_is_greyed_as_in_use(app):
    assert _entry(app, _ship(app, flown=True)).why == itemactions.IN_USE


def test_the_assets_menu_offers_delete_ship_and_runs_the_ship_slots_delete(app, monkeypatch):
    copy = _ship(app)
    entry = _entry(app, copy)
    assert entry.why == "" and entry.command is not None and entry.changes
    ran, asked = [], []
    monkeypatch.setattr(actions, "run_edit",
                        lambda _app, place, build, **k: ran.append((place, build)))
    monkeypatch.setattr(shipslots, "delete", lambda root, slot, context="base", **k:
                        asked.append((slot, context, k["name_of"](None))) or "edit")
    entry.command()
    ((place, build),) = ran
    assert place == copy.place
    assert build({}) == "edit"
    assert asked == [(copy.asset.index, "base", "Swift")]


def test_the_inventories_menu_offers_it_too(app):
    copy = _ship(app)
    entry = _entry(app, copy, here="inventories")
    assert entry.why == "" and entry.command is not None


def test_an_expedition_ship_is_greyed_as_ship_slots_shows_the_main_game_only(app):
    copy = _ship(app)
    other = dataclasses.replace(copy, asset=dataclasses.replace(copy.asset, context="expedition"))
    assert _entry(app, other).why == itemactions.MAIN_GAME
