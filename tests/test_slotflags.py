"""The Ship slots page's "(!)" answers, kept by a save data file's sha256 (the Vault's version id)
and recorded by every write Savecraft makes: a backup Savecraft makes for any reason writes the
status, so it need not be checked again; only a backup made with NMS Save Vault directly, not
from inside Savecraft, has to be checked."""
from __future__ import annotations

import json
from pathlib import Path

from nms_save_vault.core import api, testing

from nms_savecraft import shipslots, slotflags

from .test_shipslots_page import _page, window  # noqa: F401 - the fixture

A, B = "a" * 64, "b" * 64


def test_answers_are_kept_and_read_back(tmp_path):
    slotflags.record(tmp_path, {A: True})
    slotflags.record(tmp_path, {B: False})
    assert slotflags.load(tmp_path) == {A: True, B: False}


def test_older_keys_are_read_as_their_version_id(tmp_path):
    (tmp_path / slotflags.FILE).write_text(json.dumps(
        {f"0123456789abcdef|{A}": True, "live|C:/x/save3.hg|1790000000.0": True}),
        encoding="utf-8")
    assert slotflags.load(tmp_path) == {A: True}


def test_a_missing_or_broken_file_is_no_answers(tmp_path):
    assert slotflags.load(tmp_path) == {}
    (tmp_path / slotflags.FILE).write_text("{not json", encoding="utf-8")
    assert slotflags.load(tmp_path) == {}


def test_applying_a_fix_records_the_save_before_and_as_written(window, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import messagebox

    from nms_savecraft.gui import actions
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    page = _page(window)
    member = next(s.member for s in page.saves if s.place.slot == 1)
    before = slotflags.sha_of(Path(member.data_path).read_bytes())
    with testing.game_closed():
        page.link(next(d.at for d in page.slots.orphans if d.parts == 85), 2)
        page.link(next(d.at for d in page.slots.orphans if d.parts == 48), 1)
        result = actions.apply_all(window)
    assert result is not None and result.status == "done", result
    folder = Path(member.data_path).parent
    written = api.scan_save_dir(folder).slots[1].newest
    after = slotflags.sha_of(Path(written.data_path).read_bytes())
    flags = slotflags.load(window.cache_dir)
    assert flags[before] is True and flags[after] is False
    assert not shipslots.has_problems(api.read_member(written).root)


def test_nothing_savecraft_wrote_is_checked_again(window, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import messagebox

    from nms_savecraft.gui import actions
    from .test_gui import pump
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    page = _page(window)
    with testing.game_closed():
        page.link(next(d.at for d in page.slots.orphans if d.parts == 85), 2)
        first = window.snapshot
        actions.apply_all(window)
    pump(window, lambda: window.snapshot is not first)
    page = _page(window)
    page.flags = slotflags.load(window.cache_dir)
    live = next(s for s in page.saves if s.place.slot == 1)
    # what Savecraft wrote: this save's versions (the made-up "Other" save shares its
    # playthrough and is checked by the background check in its time)
    wrote = {v.vid for v in page.versions if v.name == live.member.save_name}
    mine = [key for key, _what in page._jobs() if key in wrote or key == page._live_key(live)]
    assert page.versions                    # the Vault kept the save before the write
    assert mine == []
