"""Write notes, the vault's names and thinning: each a failing test first. Made-up saves, notes and vaults."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft import writer
from nms_savecraft.gui import actions

from .test_writer import world  # noqa: F401 - the fixture


def _note(code, severity, text):
    return SimpleNamespace(code=code, severity=severity, text=text)


CLOUD = _note("STEAM_CLOUD_OTHER_DEVICE", "info",
              "If Steam asks at the next launch, choose the copy on this PC.")


def _app():
    shown, later = [], []
    return SimpleNamespace(set_status=shown.append, when_shown=later.append), shown


def test_a_note_of_one_write_never_shows_after_another():
    """A note kept for a write that did not end in said_after_write (an Undo before the fix,
    a failed Apply) showed after the next, unrelated Apply."""
    app, shown = _app()
    plan = SimpleNamespace(warnings=(CLOUD,), blocked=(), confirmations=frozenset())
    assert actions.confirm(app, plan, "Undo anyway?") is True        # its write then fails
    quiet = SimpleNamespace(warnings=(), blocked=(), confirmations=frozenset())
    assert actions.confirm(app, quiet, "Apply the changes anyway?") is True
    actions.said_after_write(app, "Applied 1 change.")
    assert shown[-1] == "Applied 1 change."


def test_a_vault_that_cannot_be_read_names_no_save(world, monkeypatch):  # noqa: F811
    _live, vault, place, _data = world
    monkeypatch.setattr(writer, "_kept_versions", lambda root: None)
    assert writer.unkept_words([place], vault) == ""


def test_after_the_write_it_is_said_as_done_on_one_line(world):  # noqa: F811
    _live, vault, place, _data = world
    said = writer.unkept_words([place], vault, done=True)
    assert "\n" not in said and "was copied to the vault first" in said
    assert "has no copy in the vault yet" not in said


def test_a_duplicate_s_words_tell_the_copy_from_the_save():
    """The game shows no slot numbers and the copy has the original's name."""
    words = writer.duplicate_undo_words({"save": "First", "slot": 5})
    assert "slot 5" not in words and "Rename" in words


def test_thinning_that_stops_never_claims_backups_went(monkeypatch):
    """The core refuses some thinning before it deletes anything (busy, damaged, another
    vault); the words said backups were gone all the same."""
    from nms_save_vault.core import api

    from nms_savecraft.gui import thinning
    said = []
    monkeypatch.setattr(thinning.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(thinning, "choose", lambda app, plan: ["e1"])
    monkeypatch.setattr(api, "plan_thin", lambda root: SimpleNamespace(
        candidates=["e1"], blocked=[]))

    def refused(root, plan, chosen, progress=None):
        raise api.ThinError("busy", "the vault is busy: nothing was deleted")
    monkeypatch.setattr(api, "run_thin", refused)
    app = SimpleNamespace(working=False, checking=False, held=[], vault_root=None,
                          set_status=lambda text="": None, after=lambda ms, fn: None,
                          reload=lambda: None)
    monkeypatch.setattr(thinning, "_root", lambda app: None)
    monkeypatch.setattr(thinning.actions, "busy", lambda app, text, work, **kw: work())
    thinning.thin(app)
    assert said and "stopped part-way" not in said[-1]
    assert "If it had begun deleting" in said[-1] and "busy" in said[-1]


def test_a_write_not_put_back_points_to_savecraft_s_own_offer():
    """The core's words (0.6.8.1, ROLLBACK_FAILED) say not to load it and that Savecraft
    offers to put it back at its next start; Savecraft only adds what happened to the
    changes waiting, never a Restore of NMS Save Vault's."""
    import inspect
    source = inspect.getsource(actions._apply_all)
    assert "Restore puts it back" not in source and "waiting were let" in source
