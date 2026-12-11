"""A page not in view is not filled again on every read: it is marked and filled when it is
next shown (the responsiveness report: after each inventory drag the Assets page
rebuilt its thousands of rows while hidden, 0.21 s of the 2.0 s from drop to shown on a real
save). Made-up saves."""
from __future__ import annotations

import pytest

from .test_gui import app, pump, world  # noqa: F401 - the fixtures

#: Each page that fills from a read, and the method that does the filling.
FILLS = [("assets", "refresh"), ("storage", "refresh"), ("saves", "_fill_rows"),
         ("changes", "_fill")]


def _read_again(app):
    first = app.snapshot
    app.reload()
    assert pump(app, lambda: app.snapshot is not first and not app._loading)


@pytest.mark.parametrize("key, method", FILLS)
def test_a_page_out_of_view_is_filled_when_it_is_shown_not_on_each_read(app, monkeypatch,
                                                                       key, method):
    page = app.show(key)
    app.update()
    calls = []
    real = getattr(page, method)
    monkeypatch.setattr(page, method, lambda *a, **k: calls.append(1) or real(*a, **k))
    app.show("inventories")
    _read_again(app)
    assert calls == [], f"{key} filled while out of view"
    app.show(key)
    assert len(calls) == 1, f"{key} not filled once when shown"


@pytest.mark.parametrize("key, method", FILLS)
def test_a_page_in_view_is_filled_on_each_read(app, monkeypatch, key, method):
    page = app.show(key)
    app.update()
    calls = []
    real = getattr(page, method)
    monkeypatch.setattr(page, method, lambda *a, **k: calls.append(1) or real(*a, **k))
    _read_again(app)
    assert calls, f"{key} not filled from a read while in view"


def test_find_items_searches_again_only_when_shown(app, monkeypatch):
    page = app.show("items")
    page.search("OXYGEN")
    calls = []
    real = page.run
    monkeypatch.setattr(page, "run", lambda: calls.append(1) or real())
    app.show("inventories")
    _read_again(app)
    assert calls == []
    app.show("items")
    assert len(calls) == 1
