"""Before a write the core keeps the save as it is now in the vault, when the vault has no copy
of that state yet, and says "Not in the vault yet - it will be copied there first.". With
History showing plenty of the save's versions kept, that warning was confusing and made the tool
look untrustworthy: Savecraft names the save and
when that state was saved, and asks nothing for it (it needs nothing from the user). Made-up
saves and vault."""
from __future__ import annotations

from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import edits, writer

from .test_writer import ship_name, world  # noqa: F401 - the fixture


def _note(code, severity, text):
    return SimpleNamespace(code=code, severity=severity, text=text)


KEEP = _note("NOT_IN_VAULT", "info", "Not in the vault yet - it will be copied there first.")


def test_the_save_as_it_is_now_is_named_with_when_it_was_saved(world):  # noqa: F811
    live, vault, place, _data = world
    said = writer.unkept_words([place], vault)
    assert "'Main'" in said and "as it is now (saved " in said
    assert "no copy in the vault yet" in said and "copied there first" in said
    ship = next(a for a in api.assets_of(api.read_member(writer.current_member(place)).root)
                if a.kind == "ship")
    ready = writer.prepare(place, lambda root: edits.rename(root, ship, "Heron"),
                           vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert writer.unkept_words([place], vault) == ""        # what it wrote is kept


def test_the_core_s_words_are_never_shown_for_it(world):  # noqa: F811
    plan = SimpleNamespace(warnings=(KEEP,), blocked=(), confirmations=frozenset())
    (said,) = writer.notices(plan)
    assert "Not in the vault yet" not in said and "as it is now" in said
    (named,) = writer.notices(plan, now="Your save 'Main' as it is now ...")
    assert named == "Your save 'Main' as it is now ..."


def test_it_asks_nothing_alone_and_is_said_with_a_real_warning(monkeypatch):
    from nms_savecraft.gui import actions
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    plan = SimpleNamespace(warnings=(KEEP,), blocked=(), confirmations=frozenset())
    assert actions.confirm(None, plan, "Apply the changes anyway?") is True and asked == []
    mixed = _note("MIXED_SLOT", "warn", "This slot holds two different saves.")
    plan = SimpleNamespace(warnings=(KEEP, mixed), blocked=(), confirmations=frozenset())
    assert actions.confirm(None, plan, "Go?") is False
    assert "two different saves" in asked[0] and "Not in the vault yet" not in asked[0]
    assert "as it is now" in asked[0]


def test_the_slot_s_other_save_is_named_when_it_is_the_one_not_kept(world, monkeypatch):  # noqa: F811
    """The core says so when either save of the slot has no
    copy; naming only the one the game loads fell back to vague words."""
    from pathlib import Path

    from nms_save_vault.core import testing

    from .test_writer import save
    live, vault, place, _data = world
    testing.write_steam_save(live, 1, save(ship_name="Older"), member=1, name="Main",
                             saved_at=1_700_000_000)
    view = api.scan_save_dir(live).slots[1]
    loaded = view.newest
    other = view.b if view.newest is view.a else view.a
    monkeypatch.setattr(writer, "_kept_versions",
                        lambda root: {writer._read_digest(Path(loaded.data_path))})
    said = writer.unkept_words([place], vault)
    assert "The slot's other save" in said and "as it is now" not in said
    assert other.save_name in said


def test_when_every_save_is_kept_the_note_is_not_said():
    plan = SimpleNamespace(warnings=(KEEP,), blocked=(), confirmations=frozenset())
    assert writer.notices(plan, now="") == []


def test_a_note_shows_with_the_line_after_the_write_and_stays_after_the_read():
    """The note went to the status bar, and "Writing the
    saves..." and the read after replaced it before it was seen."""
    from nms_savecraft.gui import actions
    shown, later = [], []
    app = SimpleNamespace(set_status=shown.append, when_shown=later.append)
    plan = SimpleNamespace(warnings=(KEEP,), blocked=(), confirmations=frozenset())
    assert actions.confirm(app, plan, "Go?") is True
    actions.said_after_write(app, "Applied 1 change.")
    assert "Applied 1 change." in shown[-1] and "as it is now" in shown[-1]
    later[-1](None)                                 # the read after the write is shown
    assert shown[-1] == shown[-2]
    actions.said_after_write(app, "Applied 1 change.")
    assert shown[-1] == "Applied 1 change."         # said once
