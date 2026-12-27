"""A held save is parsed once per change, not once per look (responsiveness
plan Tier 1.2: one inventory drag parsed the whole 18 MB save up to six times: to build the
change, after it, to count base parts before and after, to tell unlocks before and after, and
for the Inventories page). The save as last held is kept parsed, shared with the readers that
only read it; Held.root still hands out a fresh copy to any caller that may change it, and in
the tests a shared save changed by anyone fails at the next look (held.CHECK_SHARED)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import edits, held, writer

from .test_held import hold, psd, world  # noqa: F401 - the fixtures


def _units(n):
    return lambda root: edits.set_currency(root, "base", "Units", n)


def _parses(monkeypatch) -> list:
    calls = []
    real = held.api.parse_text
    monkeypatch.setattr(held.api, "parse_text", lambda text: calls.append(len(text)) or real(text))
    return calls


def test_the_save_as_held_is_kept_parsed_and_shared(world, monkeypatch):
    _live, _vault, place, _other = world
    store = held.Held()
    hold(store, place, _units(7))
    calls = _parses(monkeypatch)
    first = store.shared_root(place)
    again = store.shared_root(place)
    assert first is again and calls == []                  # the parse made by the change
    assert api.get(psd(first), "Units") == 7


def test_the_next_change_is_made_from_the_kept_parse(world, monkeypatch):
    _live, _vault, place, _other = world
    store = held.Held()
    hold(store, place, _units(7))
    calls = _parses(monkeypatch)
    hold(store, place, _units(8))
    # not even the save after it: made from the kept parse and the parts its proof parsed
    assert calls == []
    assert api.get(psd(store.shared_root(place)), "Units") == 8


def test_held_root_is_still_a_fresh_copy(world):
    _live, _vault, place, _other = world
    store = held.Held()
    hold(store, place, _units(7))
    fresh = store.root(place)
    assert fresh is not store.shared_root(place) and fresh == store.shared_root(place)


def test_a_change_taken_back_shares_the_save_as_it_is_then(world):
    _live, _vault, place, _other = world
    store = held.Held()
    hold(store, place, _units(7))
    hold(store, place, _units(8))
    store.undo()
    assert api.get(psd(store.shared_root(place)), "Units") == 7


def test_a_made_change_carries_the_saves_before_and_after_it(world):
    _live, _vault, place, _other = world
    store = held.Held()
    hold(store, place, _units(7))
    _edit, made = writer.make_held(store, place, _units(9))
    assert api.get(psd(made.befores[place]), "Units") == 7
    assert api.get(psd(made.roots[place]), "Units") == 9


def test_a_shared_save_changed_by_a_reader_is_caught_in_the_tests(world):
    _live, _vault, place, _other = world
    assert held.CHECK_SHARED                                # the suite turns it on
    store = held.Held()
    hold(store, place, _units(7))
    store.shared_root(place)["changed by a reader"] = 99      # a reader that should not
    with pytest.raises(AssertionError, match="shared"):
        store.shared_root(place)


def test_the_unlock_and_part_checks_parse_nothing_again(app_world, monkeypatch):
    """_under_the_limit and _unlocks_wanted take the change's own before and after."""
    from nms_savecraft.gui import actions
    app, place = app_world
    store = app.held
    _edit, made = writer.make_held(store, place, _units(9))
    calls = _parses(monkeypatch)                # the one core api module, as actions uses it
    monkeypatch.setattr(actions.construction, "touches", lambda edit: True)
    monkeypatch.setattr(actions.gates, "touches", lambda edit: True)
    monkeypatch.setattr(actions.writer, "root_now",
                        lambda *a: calls.append("root_now") or None)
    assert actions._under_the_limit(app, _edit, made) is True
    assert actions._unlocks_wanted(app, _edit, made) == []
    assert calls == []


@pytest.fixture
def app_world(world):
    from .test_gui import close, open_app
    from nms_savecraft import config
    from .test_gamedata import build_root
    live, vault, place, _other = world
    app = open_app(settings=config.Settings(game_data=str(build_root(live.parent / "nmsdata"))),
                   folders=[live], cache_dir=live.parent / "cache", vault_root=vault.root
                   if hasattr(vault, "root") else live.parent / "vault",
                   history=False, watch=False)
    app.withdraw()
    from .test_gui import pump
    assert pump(app, lambda: app.snapshot is not None)
    yield app, place
    close(app)
