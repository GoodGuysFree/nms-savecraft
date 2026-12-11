"""History's top row, the save as it is in the slot now, says whether the vault keeps it (it was
unclear what exactly was not in the vault): its Kept column was always empty, and the vault's copy
of that same state was left out of the list and of the count, so the newest state looked never
backed up. Now it shows when the vault kept it, or "not yet: kept before the next change". Made-up
saves and versions."""
from __future__ import annotations

import hashlib
from pathlib import Path

from nms_save_vault.core import api

from nms_savecraft import history

from .test_gui import app, world  # noqa: F401 - the fixtures


def _now_vid(app):  # noqa: F811
    live = next(s for s in app.snapshot.live.saves if s.place.slot == 1)
    return hashlib.sha256(Path(live.member.data_path).read_bytes()).hexdigest(), live


def _page(app, monkeypatch, versions, read=True):  # noqa: F811
    from dataclasses import replace
    monkeypatch.setattr(history, "versions", lambda pid, **kw: versions)
    # the vault's history was read (the window's app fixture reads none)
    app.snapshot = replace(app.snapshot, index=replace(
        app.snapshot.index, vault="read" if read else "off"))
    page = app.show("history")
    page.save.set(next(k for k, s in page.places.items() if s.place.slot == 1))
    page._fill()
    return page


def test_the_save_as_it_is_now_says_when_the_vault_kept_it(app, monkeypatch):  # noqa: F811
    vid, live = _now_vid(app)
    base = live.member.info.base_version
    kept = history.Version(vid, 1_790_000_000, 3600, "First", "e2", "save.hg", 0, base,
                           "2026-12-03T19:32:03")
    older = history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg", 0, base,
                            "2026-11-22T13:31:00")
    page = _page(app, monkeypatch, [kept, older])
    assert page.tree.item("now", "values")[1] == "2026-12-03 19:32"
    assert "2 versions in the vault" in page.note.cget("text")


def test_one_the_vault_has_not_kept_yet_says_so(app, monkeypatch):  # noqa: F811
    _vid, live = _now_vid(app)
    older = history.Version("old", 1_700_000_000, 3600, "First", "e1", "save.hg", 0,
                            live.member.info.base_version, "2026-11-22T13:31:00")
    page = _page(app, monkeypatch, [older])
    assert page.tree.item("now", "values")[1] == "not yet: kept before the next change"
    assert "1 versions in the vault" in page.note.cget("text") or \
        "1 version in the vault" in page.note.cget("text")
    assert api  # the core is what reads a real vault; here the list is made up


def test_with_the_vault_not_read_it_claims_nothing(app, monkeypatch):  # noqa: F811
    """The vault not read (or not reached) is no "not yet"."""
    page = _page(app, monkeypatch, [], read=False)
    assert page.tree.item("now", "values")[1] == ""
