"""The manual suite's Savecraft-side checks of assets moved and copied between saves
(docs/manual-test-suite.md), run on the real window."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from .test_e2e_saves import answer_if_asked, apply_all


@pytest.fixture(autouse=True)
def _made_up_only(sandbox):
    if sandbox.real:
        pytest.skip("these scenarios name the made-up saves' ships")


def ships(sandbox, slot: int) -> list[str]:
    root = sandbox.root(slot)
    owned = api.get(root, "BaseContext", "PlayerStateData", "ShipOwnership") or []
    return [str(api.get(s, "Name")) for s in owned if api.get(s, "Name")]


def asset_menu(d, ship: str, save: str):
    """The right-click menu of the row of ``ship`` in ``save`` on the Assets page."""
    yield from d.go("Assets")
    page = d.app.pages["assets"]
    row = next(r for r in d.rows(page.tree)
               if ship in r.words and save in r.words)
    yield d.right_click(page.tree, row.words)


def into_save(d, title: str, save: str, button: str):
    """Answer the which-save question of ``title`` with ``save``."""
    box = yield d.wait_dialog(title)
    yield d.pick(d.find(cls="Listbox", within=box), save)
    yield d.click(d.find(button, cls="Button", within=box))
    yield d.wait_closed(box)


def test_m07_copy_a_ship_into_another_save(driver):
    """M07 (G13): a ship copied into another save is there after Apply All Changes, and the
    first save still has it."""
    sandbox = driver.sandbox
    assert ships(sandbox, 2) == ["Comet"]

    def scenario(d):
        yield from asset_menu(d, "Dart", "First")
        labels = d.menu_labels()
        assert labels["Copy to another save..."] is None, labels
        yield d.choose("Copy to another save...")
        yield from into_save(d, "Copy to another save", "Second", "Copy here")
        yield d.wait("the copy to be held", lambda: d.app.held.changes or None)
        yield from apply_all(d)

    with testing.game_closed():
        driver.run(scenario)
    assert ships(sandbox, 2) == ["Comet", "Dart"]
    assert ships(sandbox, 1) == ["Swift", "Dart"]


def test_m08_move_a_ship_and_undo_puts_both_saves_back(driver):
    """M08 (G13b, G15): a ship moved leaves its save and arrives in the other in one write;
    one Undo puts both saves back as they were."""
    sandbox = driver.sandbox

    def scenario(d):
        yield from asset_menu(d, "Dart", "First")
        yield d.choose("Move to another save...")
        yield from into_save(d, "Move to another save", "Second", "Move here")
        yield d.wait("the move to be held", lambda: d.app.held.changes or None)
        yield from apply_all(d)

    with testing.game_closed():
        driver.run(scenario)
    assert ships(sandbox, 1) == ["Swift"]
    assert ships(sandbox, 2) == ["Comet", "Dart"]

    def undo(d):
        yield d.wait_loaded()
        yield from d.go("Changes")
        page = d.app.pages["changes"]
        yield d.select(page.tree, "Dart")
        yield d.click(page.undo_btn)
        yield from answer_if_asked(d, lambda: ships(sandbox, 2) == ["Comet"], "Undo")
        yield d.wait_loaded()

    with testing.game_closed():
        driver.run(undo)
    assert ships(sandbox, 1) == ["Swift", "Dart"]
    assert ships(sandbox, 2) == ["Comet"]


def test_m09_a_ship_in_use_cannot_be_moved(driver):
    """M09: the ship the player flies is greyed for Move to another save, with the reason."""
    def scenario(d):
        yield from asset_menu(d, "Swift", "First")
        labels = d.menu_labels()
        assert labels["Move to another save..."] == "the ship in use stays", labels
        with pytest.raises(AssertionError, match="greyed"):
            yield d.choose("Move to another save...")
        d.menus.clear()

    driver.run(scenario)
    assert not driver.app.held.changes
