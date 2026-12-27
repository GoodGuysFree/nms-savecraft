"""The manual suite's safety checks (docs/manual-test-suite.md): what Savecraft refuses, and
that a refusal writes nothing. Run on the real window."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from .conftest import made_up_save
from .test_e2e_saves import rename


#: A game version far newer than any the core knows (7.16 writes 4236).
FUTURE = 4736


def _files(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def refused(d, title: str, words: str):
    """The box titled ``title`` that says ``words``, closed with OK; its words."""
    box = yield d.wait_dialog(title)
    said = d.describe(box)
    assert words.casefold() in said.casefold(), said
    yield d.click(d.find("OK", cls="Button", within=box, exact=True))
    yield d.wait_closed(box)
    return said


@pytest.mark.made_up
def test_m10_no_change_while_the_game_runs(driver, monkeypatch):
    """M10: with No Man's Sky running (or not known to be closed) a change is refused before
    anything is asked, and nothing is held or written."""
    sandbox = driver.sandbox
    if sandbox.real:
        pytest.skip("names the made-up save")
    before = _files(sandbox.steam)
    monkeypatch.setattr(api, "game_running", lambda: True)

    def scenario(d):
        yield from d.go("Saves")
        yield d.select(d.app.pages["saves"].tree, "First")
        yield d.click(d.find("Rename save...", cls="Button"))
        yield from refused(d, "Rename save", "running")

    driver.run(scenario)
    assert not driver.app.held.changes
    assert _files(sandbox.steam) == before


@pytest.mark.made_up
def test_m10b_unknown_game_state_is_treated_as_running(driver, monkeypatch):
    """M10b: the check cannot tell (None): refused the same way, never taken as closed."""
    if driver.sandbox.real:
        pytest.skip("names the made-up save")
    monkeypatch.setattr(api, "game_running", lambda: None)

    def scenario(d):
        yield from d.go("Saves")
        yield d.select(d.app.pages["saves"].tree, "First")
        yield d.click(d.find("Rename save...", cls="Button"))
        yield from refused(d, "Rename save", "cannot tell")

    driver.run(scenario)
    assert not driver.app.held.changes


@pytest.mark.made_up
def test_m11_a_save_of_a_newer_game_is_written_only_after_a_warning(driver):
    """M11 (version gate): a save of a newer game version than the core was tested with may be
    changed (the core's rule since 2026-12-04; a newer *meta format* is never written), but
    Apply All Changes warns first; "Not now" writes nothing and keeps the change waiting."""
    sandbox = driver.sandbox
    if sandbox.real:
        pytest.skip("writes a made-up save of a future game version")
    testing.write_steam_save(sandbox.steam, 3, made_up_save("Future", ["Probe"]),
                             name="Future", saved_at=1_790_000_200, base_version=FUTURE)
    before = _files(sandbox.steam)

    def scenario(d):
        yield d.call("read the saves again", d.app.reload)
        yield d.wait_loaded()
        yield from d.go("Saves")
        yield d.wait("the new save to be listed", lambda: any(
            "Future" in r.words for r in d.rows(d.app.pages["saves"].tree)) or None, 60)
        yield from rename(d, "Future", "Future renamed")
        yield d.wait("the change to be held", lambda: d.app.held.changes or None)
        yield d.click(d.app.apply_top)
        box = yield d.wait_dialog("Apply All Changes")
        said = d.describe(box)
        assert "newer" in said.casefold(), said
        yield d.click(d.find("Not now", cls="Button", within=box, exact=True))
        yield d.wait_closed(box)

    with testing.game_closed():
        driver.run(scenario)
    assert driver.app.held.changes, "the change still waits"
    assert _files(sandbox.steam) == before


@pytest.mark.made_up
def test_m12_a_change_with_nothing_typed_is_not_held(driver):
    """M12: Cancel in a question changes nothing (the rename box closed with Cancel)."""
    if driver.sandbox.real:
        pytest.skip("names the made-up save")

    def scenario(d):
        yield from d.go("Saves")
        yield d.select(d.app.pages["saves"].tree, "First")
        yield d.click(d.find("Rename save...", cls="Button"))
        box = yield d.wait_dialog("Rename save")
        yield d.type(d.find(cls="Entry", within=box), "Not this")
        yield d.click(d.find("Cancel", cls="Button", within=box, exact=True))
        yield d.wait_closed(box)

    with testing.game_closed():
        driver.run(scenario)
    assert not driver.app.held.changes

