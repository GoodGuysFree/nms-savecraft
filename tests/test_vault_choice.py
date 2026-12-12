"""The vault folder Savecraft uses, shown and chosen in Settings (a user whose vault is not in
the standard place, as many NMS Save Vault users' is, can choose it). Made-up folders."""
from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from nms_save_vault.core import api

from nms_savecraft import config
from nms_savecraft.gui import actions

from .test_gui import app, close, open_app, world  # noqa: F401 - the fixtures


@pytest.fixture
def reads(app, monkeypatch):  # noqa: F811
    out = []
    monkeypatch.setattr(app, "reload", lambda light=False: out.append(light))
    return out


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda t, text, **kw: out.append(text))
    return out


def _pick(monkeypatch, folder):
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **kw: str(folder) if folder else "")


def test_a_vault_chosen_is_used_kept_and_read(app, reads, said, monkeypatch, tmp_path):  # noqa: F811
    vault = api.create_vault(tmp_path / "Elsewhere")
    _pick(monkeypatch, vault)
    assert actions.choose_vault(app) == vault
    assert app.vault_root == vault and app.settings.vault == str(vault)
    assert config.load().vault == str(vault)            # kept for the next start
    assert reads == [False] and not said                # the whole vault read again


def test_a_folder_that_holds_no_vault_is_refused(app, reads, said, monkeypatch, tmp_path):  # noqa: F811
    folder = tmp_path / "Pictures"
    (folder / "x").mkdir(parents=True)
    _pick(monkeypatch, folder)
    before = app.vault_root
    assert actions.choose_vault(app) is None
    assert app.vault_root == before and app.settings.vault == "" and not reads
    assert said and "no vault" in said[0]


def test_not_while_changes_wait(app, reads, said, monkeypatch, tmp_path):  # noqa: F811
    place = app.snapshot.live.saves[0].place
    app.held.hold_unlock("unlock", place.folder, [("UnlockedTitles", "^T_1")], ["Title"])
    app.on_held()
    _pick(monkeypatch, api.create_vault(tmp_path / "Elsewhere"))
    assert actions.choose_vault(app) is None and not reads
    assert said and "waiting" in said[0]


def test_not_while_a_write_s_storage_part_waits(app, reads, said, monkeypatch,
                                                 tmp_path):  # noqa: F811
    """A write's storage part still to finish belongs to the vault in use now: tried once
    first; while it still waits no other vault is chosen, and the user is told why."""
    from nms_savecraft import storage
    vault = api.create_vault(tmp_path / "Elsewhere")
    left = storage.Left("op", [], [storage.Fetch("x.json", "Spare")])
    tries = []
    monkeypatch.setattr(storage, "finish", lambda v, lf: tries.append(v) or lf)     # busy
    actions._pending(app)[0] = (tmp_path / "Current", left)
    picked = []
    monkeypatch.setattr(actions.filedialog, "askdirectory",
                        lambda **kw: picked.append(1) or str(vault))
    assert actions.choose_vault(app) is None and not reads and not picked
    assert said == [actions.STORAGE_PENDING] and tries == [tmp_path / "Current"]
    monkeypatch.setattr(storage, "finish", lambda v, lf: storage.Left("op"))       # finished
    assert actions.choose_vault(app) == vault and actions._pending(app) == {}


def test_back_to_nms_save_vault_s(app, reads, said, monkeypatch, tmp_path):  # noqa: F811
    vault = api.create_vault(tmp_path / "Elsewhere")
    _pick(monkeypatch, vault)
    actions.choose_vault(app)
    actions.use_shared_vault(app)
    assert app.settings.vault == "" and app.vault_root is None    # NMS Save Vault's, or default
    assert config.load().vault == ""


def test_the_settings_page_says_which_vault_and_whose(app, monkeypatch, tmp_path):  # noqa: F811
    page = app.show("settings")
    assert str(api.vault_dir()) in page.vault_note.cget("text")
    vault = api.create_vault(tmp_path / "Elsewhere")
    monkeypatch.setattr(app, "reload", lambda light=False: None)
    _pick(monkeypatch, vault)
    actions.choose_vault(app)
    page.on_show()
    assert str(vault) in page.vault_note.cget("text") and "chosen here" in page.vault_note.cget("text")


def test_a_start_with_a_chosen_vault_uses_it_and_is_no_test(world, tmp_path):  # noqa: F811
    live, settings, cache = world
    vault = api.create_vault(tmp_path / "Elsewhere")
    settings = dataclasses.replace(settings, vault=str(vault))
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                      watch=False)
    try:
        assert window.vault_root == Path(vault)
        assert "TEST VAULT" not in window.title()
    finally:
        close(window)


def test_a_chosen_vault_gone_is_never_started_again(app, said, monkeypatch, tmp_path):  # noqa: F811
    """A chosen folder that went (a drive letter taken by another disk, the folder
    moved) is no "vault yet": nothing is started in its place, the user is told."""
    import shutil

    from nms_savecraft import writer
    vault = api.create_vault(tmp_path / "Elsewhere")
    monkeypatch.setattr(app, "reload", lambda light=False: None)
    _pick(monkeypatch, vault)
    actions.choose_vault(app)
    shutil.rmtree(vault)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a) or True)

    def prepare(root):
        raise writer.NoVault(Path(root))
    assert actions._prepare(app, prepare) is None
    assert not asked and not vault.exists()
    assert said and str(vault) in said[0] and "isn't there" in said[0]


def test_a_test_run_s_vault_is_not_changed_in_settings(world, tmp_path):  # noqa: F811
    live, settings, cache = world
    test = api.create_vault(tmp_path / "TestVault")
    window = open_app(settings=dataclasses.replace(settings, vault=str(tmp_path / "Real")),
                      folders=[live], vault_root=test, cache_dir=cache, history=False,
                      watch=False)
    try:
        page = window.show("settings")
        assert all(b.instate(["disabled"]) for b in (page.choose_btn, page.shared_btn))
    finally:
        close(window)


def test_another_vault_than_nms_save_vault_s_is_asked_about(app, reads, monkeypatch,  # noqa: F811
                                                                  tmp_path):
    shared = api.create_vault(tmp_path / "Shared")
    monkeypatch.setattr(actions.api, "vault_dir", lambda: shared)
    other = api.create_vault(tmp_path / "Other")
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda t, text, **k: asked.append(text) or False)
    _pick(monkeypatch, other)
    assert actions.choose_vault(app) is None and app.settings.vault == "" and not reads
    assert asked and str(shared) in asked[0]


def test_a_vault_not_found_now_is_said_so(app, monkeypatch, tmp_path):  # noqa: F811
    gone = tmp_path / "Unplugged"
    monkeypatch.setattr(actions.api, "vault_dir", lambda: gone)
    assert "not found now" in actions.vault_words(app)
    app.vault_root = gone
    app.settings = dataclasses.replace(app.settings, vault=str(gone))
    words = actions.vault_words(app)
    assert "not found now" in words and "starts one" not in words


# --- a beta tester, 2026-12-08 (0.0.3, GOG): "Couldn't select another drive\folder for the
# Vault Folder, defaults to the default SaveVault folder. it didn't perform a Full Backup." An
# empty folder (a new one on another drive) was refused as "no vault", so the vault stayed in
# the default place.

def test_an_empty_folder_starts_a_new_vault_there_and_full_backups_go_into_it(
        app, reads, said, monkeypatch, tmp_path):  # noqa: F811
    from nms_savecraft.gui import backups
    folder = tmp_path / "OtherDrive" / "NMS vault"
    folder.mkdir(parents=True)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda t, text, **k: asked.append((text, k.get("yes"))) or True)
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert asked and str(folder) in asked[0][0] and asked[0][1] == "Start a vault here"
    assert api.open_vault(folder) is not None                   # a vault is there now
    assert app.vault_root == folder and config.load().vault == str(folder) and reads == [False]
    # Make full backup now backs up into the vault chosen, not the default one
    into = []
    monkeypatch.setattr(backups.api, "back_up_live",
                        lambda vault, folders, **k: into.append(vault) or [])
    monkeypatch.setattr(backups.messagebox, "showinfo", lambda *a, **k: None)
    backups.full_backup(app)
    assert into == [folder]


def test_an_empty_folder_left_alone_when_the_question_is_cancelled(app, reads, said, monkeypatch,
                                                                   tmp_path):  # noqa: F811
    folder = tmp_path / "Empty"
    folder.mkdir()
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: False)
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None
    assert not any(folder.iterdir()) and app.settings.vault == "" and not reads


def test_a_folder_it_cannot_write_to_is_said_in_plain_words(app, reads, said, monkeypatch,
                                                            tmp_path):  # noqa: F811
    folder = tmp_path / "ReadOnly"
    folder.mkdir()
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    told = []
    monkeypatch.setattr(actions.messagebox, "showerror", lambda t, text, **k: told.append(text))

    def refused(root, **k):
        raise PermissionError(13, "Access is denied", str(root))
    monkeypatch.setattr(actions.api, "create_vault", refused)
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None and app.settings.vault == "" and not reads
    assert told and told[0].startswith("No vault was started there: Access is denied")
    assert str(folder) not in told[0]                           # its reason, never its path


def test_a_folder_with_other_files_says_what_to_pick(app, reads, said, monkeypatch,
                                                     tmp_path):  # noqa: F811
    folder = tmp_path / "Documents"
    folder.mkdir()
    (folder / "notes.txt").write_text("x", encoding="utf-8")
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None and not reads
    assert said == [actions.NOT_A_VAULT] and "empty folder" in said[0]


# --- choosing an empty vault folder asks whether to move the existing vault's contents or start
# a brand new one (it matters most when storage holds items), and warns that NMS Save Vault
# will not know of it if they use it

@pytest.fixture
def in_use(monkeypatch, tmp_path):
    """A vault in use now (NMS Save Vault's place), and the question's words and answer."""
    vault = api.create_vault(tmp_path / "Current")
    monkeypatch.setattr(actions.api, "vault_dir", lambda: vault)
    asked: dict = {"answer": False}

    def ask(title, text, **k):
        asked.update(text=text, **k)
        return asked["answer"]
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", ask)
    return vault, asked


def test_an_empty_folder_asks_move_or_new_and_new_starts_an_empty_vault(
        app, reads, said, monkeypatch, tmp_path, in_use):  # noqa: F811
    current, asked = in_use
    monkeypatch.delattr(actions.api, "move_vault", raising=False)
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: pytest.fail("asked a second time"))
    folder = tmp_path / "New"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert (asked["yes"], asked["no"], asked["cancel"]) == (actions.MOVE_WORDS,
                                                            actions.NEW_WORDS, "Cancel")
    assert asked["off"] == {"yes": actions.NO_MOVE}             # no move in this core yet
    assert asked["default"] == "no"
    assert str(current) in asked["text"] and "0 items parked in storage" in asked["text"]
    assert "storage looks empty" in asked["text"] and actions.VAULT_APP_LINE in asked["text"]
    assert api.open_vault(folder) is not None and app.vault_root == folder


def test_with_items_parked_they_are_said_first_and_move_is_the_default(
        app, reads, said, monkeypatch, tmp_path, in_use):  # noqa: F811
    current, asked = in_use
    from types import SimpleNamespace
    monkeypatch.setattr(actions.api, "storage_summary", lambda root: SimpleNamespace(count=3))
    moved = []
    monkeypatch.setattr(actions.api, "move_vault",
                        lambda src, dest, **k: moved.append((src, dest)), raising=False)
    asked["answer"] = True
    folder = tmp_path / "Bigger drive"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert asked["text"].startswith("Parked in storage: 3 items.")
    assert asked["default"] == "yes" and asked["off"] == {}
    assert moved == [(current, folder)] and app.vault_root == folder and reads == [False]


def test_a_move_that_fails_says_so_and_changes_nothing(app, reads, said, monkeypatch, tmp_path,
                                                        in_use):  # noqa: F811
    current, asked = in_use

    def refuse(src, dest, **k):
        raise OSError(28, "There is not enough space on the disk", str(dest))
    monkeypatch.setattr(actions.api, "move_vault", refuse, raising=False)
    told = []
    monkeypatch.setattr(actions.messagebox, "showerror", lambda t, text, **k: told.append(text))
    asked["answer"] = True
    folder = tmp_path / "Small"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None and not reads and app.settings.vault == ""
    assert told == [f"Your vault was not moved: There is not enough space on the disk. It is "
                    f"still at {current}."]


def test_a_move_the_core_refuses_says_why(app, reads, said, monkeypatch, tmp_path,
                                           in_use):  # noqa: F811
    """Core 0.7.1 refuses with VaultMoveError (not a StoreError): said, nothing changes."""
    current, asked = in_use

    def refuse(src, dest, **k):
        raise api.VaultMoveError("NMS Save Vault is running; close it first", refused=True)
    monkeypatch.setattr(actions.api, "move_vault", refuse)
    told = []
    monkeypatch.setattr(actions.messagebox, "showerror", lambda t, text, **k: told.append(text))
    asked["answer"] = True
    folder = tmp_path / "Other"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None and app.settings.vault == ""
    assert told and told[0].startswith("Your vault was not moved: NMS Save Vault is running")


def test_files_left_in_the_old_folder_are_said(app, reads, said, monkeypatch, tmp_path,
                                                in_use):  # noqa: F811
    current, asked = in_use
    from types import SimpleNamespace
    monkeypatch.setattr(actions.api, "move_vault", lambda src, dest, **k: SimpleNamespace(
        left_behind=("a.lock", "b.tmp"), repointed=(tmp_path / "state.json",)))
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda t, text, **k: told.append(text))
    asked["answer"] = True
    folder = tmp_path / "There"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert told == [actions.LEFT_BEHIND.format(where=folder, old=current, count="2 files")]


def test_the_real_core_moves_the_vault(app, reads, said, monkeypatch, tmp_path,
                                        in_use):  # noqa: F811
    """End to end with the core's own move (no pointer files touched: update_pointer is the
    core's, and the shared settings are redirected by the test harness)."""
    current, asked = in_use
    real = api.move_vault
    monkeypatch.setattr(actions.api, "move_vault",
                        lambda src, dest, **k: real(src, dest, update_pointer=False))
    asked["answer"] = True
    folder = tmp_path / "Moved"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert api.open_vault(folder) is not None and not current.exists()


# --- following NMS Save Vault's moves, and folders refused ---------------------------------


def _moved(monkeypatch, repointed, follow_to=None):
    """A fake core move; ``follow_to``: where NMS Save Vault's settings point after it."""
    from types import SimpleNamespace

    def move(src, dest, **k):
        if follow_to is not None:
            monkeypatch.setattr(actions.api, "vault_dir", lambda: follow_to)
        return SimpleNamespace(left_behind=(), repointed=repointed)
    monkeypatch.setattr(actions.api, "move_vault", move, raising=False)


def test_following_nms_save_vault_a_followed_move_keeps_following(
        app, reads, said, monkeypatch, tmp_path, in_use):  # noqa: F811
    """Savecraft followed NMS Save Vault's vault; the move repointed its settings: Savecraft
    goes on following them, never pinned to the new folder."""
    _current, asked = in_use
    folder = tmp_path / "Followed"
    folder.mkdir()
    _moved(monkeypatch, (tmp_path / "state.json",), follow_to=folder)
    asked["answer"] = True
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert app.settings.vault == "" and app.vault_root is None and not said


def test_a_vault_chosen_here_is_kept_as_the_new_folder(app, reads, said, monkeypatch,
                                                         tmp_path, in_use):  # noqa: F811
    current, asked = in_use
    app.settings = dataclasses.replace(app.settings, vault=str(current))
    app.vault_root = current
    folder = tmp_path / "Pinned"
    folder.mkdir()
    _moved(monkeypatch, (tmp_path / "state.json",), follow_to=folder)
    asked["answer"] = True
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert app.settings.vault == str(folder) and app.vault_root == folder


def test_nms_save_vault_not_told_of_the_move_is_said(app, reads, said, monkeypatch, tmp_path,
                                                     in_use):  # noqa: F811
    """The move named no settings file (NMS Save Vault used its default place): the user is
    told to choose the new folder in NMS Save Vault, and Savecraft keeps the folder itself."""
    current, asked = in_use
    settings = _vault_app_installed()
    folder = tmp_path / "Untold"
    folder.mkdir()
    _moved(monkeypatch, ())
    asked["answer"] = True
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert said == [actions.VAULT_APP_NOT_TOLD.format(old=current, where=folder)]
    assert app.settings.vault == str(folder)
    assert settings.read_text(encoding="utf-8") == '{"sources": []}'   # only read


def test_without_nms_save_vault_installed_no_app_is_told_of(app, reads, said, monkeypatch,
                                                             tmp_path, in_use):  # noqa: F811
    """No settings of NMS Save Vault on this machine: there is no app to tell of the move."""
    current, asked = in_use
    folder = tmp_path / "Alone"
    folder.mkdir()
    _moved(monkeypatch, ())
    asked["answer"] = True
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder
    assert not said and app.settings.vault == str(folder) and app.vault_root == folder


def _vault_app_installed() -> Path:
    """NMS Save Vault's settings file where the core looks for it (in the test's user
    folders)."""
    settings = api.state.state_candidates()[-1]
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text('{"sources": []}', encoding="utf-8")   # a state.json of the app's own
    return settings


@pytest.mark.parametrize("where", ["vault", "saves"])
def test_a_new_vault_inside_the_vault_or_a_save_folder_is_refused(
        app, reads, said, monkeypatch, tmp_path, in_use, where):  # noqa: F811
    current, asked = in_use
    asked["answer"] = False                             # Start a new, empty vault
    inside = (current if where == "vault" else Path(app.folders[0])) / "New vault"
    inside.mkdir()
    made = []
    monkeypatch.setattr(actions.api, "create_vault", lambda root, **k: made.append(root))
    _pick(monkeypatch, inside)
    assert actions.choose_vault(app) is None and not made and not reads
    assert said == [actions.INSIDE_REFUSED]


def test_with_another_vault_than_nms_save_vault_s_its_own_is_named(
        app, reads, said, monkeypatch, tmp_path, in_use):  # noqa: F811
    shared, asked = in_use
    mine = api.create_vault(tmp_path / "Mine")
    app.settings = dataclasses.replace(app.settings, vault=str(mine))
    app.vault_root = mine
    folder = tmp_path / "Fresh"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) == folder              # Start a new, empty vault
    assert actions.VAULT_APP_OTHER.format(shared=shared) in asked["text"]
    assert actions.VAULT_APP_LINE not in asked["text"]


def test_the_vault_is_counted_off_the_window_s_thread(app, reads, said, monkeypatch,
                                                        tmp_path, in_use):  # noqa: F811
    _current, asked = in_use
    waited = []
    real = actions.busy
    monkeypatch.setattr(actions, "busy", lambda a, text, work, **k: (
        waited.append(text), real(a, text, work, **k))[1])
    asked["answer"] = None
    folder = tmp_path / "Counted"
    folder.mkdir()
    _pick(monkeypatch, folder)
    assert actions.choose_vault(app) is None
    assert waited == ["Reading the vault..."]
