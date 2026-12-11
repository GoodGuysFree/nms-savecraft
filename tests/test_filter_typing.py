"""Typing in the Assets Filter does not list every row again for every key (responsiveness report
Tier 4.1: a 6-letter word rebuilt the thousands of rows 6 times). The first key lists at once; keys
that follow while it lists are taken together once typing pauses. One change of the box (a search
sent there, a step back) lists at once, once."""
from __future__ import annotations

import time

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _counting(page, monkeypatch) -> list:
    calls = []
    real = page.refresh
    monkeypatch.setattr(page, "refresh", lambda: calls.append(page.filter_text.get()) or real())
    return calls


def test_keys_typed_fast_list_the_rows_twice_not_once_per_key(app, monkeypatch):
    page = app.show("assets")
    app.update()
    calls = _counting(page, monkeypatch)
    for text in ("s", "sw", "swi", "swif", "swift"):
        page.filter_text.set(text)              # as the keys come, faster than it lists
    assert calls == ["s"]
    assert pump(app, lambda: calls[-1:] == ["swift"], seconds=5)
    time.sleep(0.3)
    app.update()
    assert calls == ["s", "swift"]
    assert all("Swift" in page.cells(c)["name"] for c in page.rows.values())


def test_one_change_of_the_box_lists_at_once(app, monkeypatch):
    page = app.show("assets")
    app.update()
    time.sleep(0.3)
    calls = _counting(page, monkeypatch)
    page.filter_text.set("Swift")
    assert calls == ["Swift"]


def test_a_step_back_to_a_filtered_list_lists_once(app, monkeypatch):
    page = app.show("assets")
    app.update()
    time.sleep(0.3)
    kind, _text, only, chosen = page.view()
    calls = _counting(page, monkeypatch)
    page.restore((kind, "Swift", only, chosen))
    assert calls == ["Swift"]
