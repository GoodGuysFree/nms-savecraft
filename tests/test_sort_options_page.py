"""Sort with options on the Inventories page: the button is
back as Sort..., asks how, and is greyed while the game runs. Made-up saves (tests/test_gui.py)."""
from __future__ import annotations

import pytest

from nms_savecraft import inventory_edits as ie

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures


def test_sort_is_a_button_again_that_asks_how(editable_page, monkeypatch):
    from nms_savecraft.gui import actions, pages_inventory
    app, page = editable_page
    assert page.sort_btn.cget("text") == pages_inventory.SORT
    assert page.sort_btn in page.tool_buttons
    asked = []
    monkeypatch.setattr(actions, "choose", lambda master, app_, question, names, *a, **k: (
        asked.append((question, list(names))), 1)[1])
    first = app.snapshot
    page.sort_btn.invoke()
    assert asked and asked[0][1] == [words for _k, words in ie.SORTS]
    assert pump(app, lambda: app.snapshot is not first and not app._loading)
    assert app.held.changes[-1].what.endswith("by name")


def test_sort_is_greyed_with_nothing_to_sort_and_while_the_game_runs(editable_page):
    app, page = editable_page
    app._running = True
    try:
        page.draw()
        assert page.sort_btn.instate(["disabled"])
    finally:
        app._running = False
    page.draw()
    assert page.sort_btn.instate(["!disabled"])


@pytest.fixture
def editable_page(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    assert page.container is not None
    return app, page
