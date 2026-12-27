"""The manual suite's Savecraft-side checks of saves and changes (docs/manual-test-suite.md),
run on the real window: M-ids name the manual cases they automate."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing


def test_m01_every_page_opens_without_an_error(driver):
    """M01: each page of the side bar shows, and the window reports no failure."""
    labels = [label for _k, label, _c in driver.app.page_defs]

    def scenario(d):
        for label in labels:
            yield from d.go(label)

    driver.run(scenario)
    assert driver.errors == []


def _name_on_disk(sandbox, slot: int) -> tuple[str, str]:
    """(the name in the save's JSON, the name in its meta), as the game would read them."""
    member = api.scan_save_dir(sandbox.steam).slots[slot].newest
    root = api.read_member(member).root
    return api.get(root, "CommonStateData", "SaveName"), member.info.save_name


def rename(d, save: str, new: str):
    yield from d.go("Saves")
    page = d.app.pages["saves"]
    yield d.select(page.tree, save)
    yield d.click(d.find("Rename save...", cls="Button"))
    box = yield d.wait_dialog("Rename save")
    field = d.find(cls="Entry", within=box)
    assert d.find_all(save, cls="Entry", within=box), "the box starts with the current name"
    yield d.type(field, new)
    yield d.click(d.find("OK", cls="Button", within=box))
    yield d.wait_closed(box)


def answer_if_asked(d, done, button: str):
    """Wait for ``done()``; a question that comes first is answered with ``button``."""
    asked = yield d.wait("the change or its question",
                         lambda: (done() and "done") or (d.dialogs() and d.dialogs()[-1]), 60)
    if asked != "done":
        asked = yield d.wait_dialog()       # laid out: its buttons are there
        yield d.click(d.find(button, cls="Button", within=asked))
        yield d.wait_closed(asked)
        yield d.wait("the change", lambda: done() or None, 60)


def apply_all(d):
    """Apply All Changes: written at once, or after its question (a write with something to
    confirm), answered yes. Clicked once the window is free: while a command still works
    (several assets end with one read of the saves) Apply does nothing."""
    yield d.wait("the window to be free", lambda: d.idle() or None, 60)
    yield d.click(d.app.apply_top)
    done = yield d.wait("the write or its question",
                        lambda: (not d.app.held.changes and "written")
                        or (d.dialogs() and d.dialogs()[-1]), 60)
    if done != "written":
        done = yield d.wait_dialog()
        yield d.click(d.find("Apply anyway", cls="Button", within=done))
        yield d.wait_closed(done)
        yield d.wait("the write to finish", lambda: not d.app.held.changes or None, 60)
    yield d.wait_loaded()


@pytest.mark.made_up
def test_m02_rename_a_save_apply_and_undo(driver):
    """M02 (G1, G15): a save renamed is held until Apply All Changes, then written to the
    save and its meta together; Undo on the Changes page puts the old name back."""
    sandbox = driver.sandbox
    if sandbox.real:
        import pytest
        pytest.skip("a made-up save's name is known; a real save's is not")
    assert _name_on_disk(sandbox, 1) == ("First", "First")

    def scenario(d):
        yield from rename(d, "First", "Renamed by E2E")
        yield d.wait("the change to be held", lambda: len(d.app.held.changes) == 1 or None)
        assert _name_on_disk(sandbox, 1) == ("First", "First"), "nothing written yet"
        yield from apply_all(d)

    with testing.game_closed():
        driver.run(scenario)
    assert _name_on_disk(sandbox, 1) == ("Renamed by E2E", "Renamed by E2E")
    assert _name_on_disk(sandbox, 2) == ("Second", "Second"), "the other save is untouched"

    def undo(d):
        yield d.wait_loaded()
        yield from d.go("Changes")
        page = d.app.pages["changes"]
        yield d.select(page.tree, "Renamed by E2E")
        yield d.click(page.undo_btn)
        yield from answer_if_asked(d, lambda: _name_on_disk(sandbox, 1)[0] == "First",
                                   "Undo")
        yield d.wait_loaded()

    with testing.game_closed():
        driver.run(undo)
    assert _name_on_disk(sandbox, 1) == ("First", "First")


def _currencies_on_disk(sandbox, slot: int) -> dict[str, int | None]:
    from nms_savecraft import edits
    return edits.currencies(sandbox.root(slot), "base")


@pytest.mark.made_up
def test_m03_currencies_past_the_signed_limit(driver):
    """M03 (G5): Units set above 2,147,483,647 are written in the game's own 32-bit form and
    read back as set; the other currencies are untouched."""
    sandbox = driver.sandbox
    if sandbox.real:
        import pytest
        pytest.skip("made-up amounts")
    big = 3_000_000_000

    def scenario(d):
        yield from d.go("Saves")
        yield d.select(d.app.pages["saves"].tree, "First")
        yield d.click(d.app.pages["saves"].money_btn)
        box = yield d.wait_dialog("Currencies")
        yield d.type(d.field("Units", within=box), f"{big:,}")
        yield d.click(d.find("Change", cls="Button", within=box, exact=True))
        yield d.wait_closed(box)
        yield d.wait("the change to be held", lambda: d.app.held.changes or None)
        yield from apply_all(d)

    with testing.game_closed():
        driver.run(scenario)
    assert _currencies_on_disk(sandbox, 1) == {"Units": big, "Nanites": 500, "Quicksilver": 20}
    raw = api.get(sandbox.root(1), "BaseContext", "PlayerStateData", "Units")
    assert raw == big - 2**32, "stored as the game stores it: signed 32-bit"


@pytest.mark.made_up
def test_m04_discard_pending_changes_writes_nothing(driver):
    """M04: changes waiting are dropped by Discard all pending changes; no save is written."""
    sandbox = driver.sandbox
    if sandbox.real:
        import pytest
        pytest.skip("made-up names")
    before = {p: p.read_bytes() for p in sandbox.steam.iterdir()}

    def scenario(d):
        yield from rename(d, "First", "Never written")
        yield d.wait("the change to be held", lambda: d.app.held.changes or None)
        yield from d.go("Changes")
        yield d.click(d.app.pages["changes"].discard_btn)
        yield from answer_if_asked(d, lambda: not d.app.held.changes, "Discard")

    driver.run(scenario)
    assert {p: p.read_bytes() for p in sandbox.steam.iterdir()} == before
