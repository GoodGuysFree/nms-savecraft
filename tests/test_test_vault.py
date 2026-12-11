"""Savecraft on a side copy of the vault, for the safety tests, never the main vault:
NMSSAVECRAFT_TEST_VAULT names the
vault folder to use instead of the one NMS Save Vault chose; the shared settings are never
touched, and the title says which vault is in use."""
from __future__ import annotations

from pathlib import Path

from nms_savecraft.gui import app as app_module


def test_no_variable_is_the_shared_vault(monkeypatch):
    monkeypatch.delenv(app_module.TEST_VAULT_ENV, raising=False)
    assert app_module.test_vault() is None


def test_the_variable_names_the_vault(monkeypatch, tmp_path):
    monkeypatch.setenv(app_module.TEST_VAULT_ENV, str(tmp_path))
    assert app_module.test_vault() == tmp_path


def test_a_folder_that_is_not_there_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv(app_module.TEST_VAULT_ENV, str(tmp_path / "nope"))
    try:
        app_module.test_vault()
    except SystemExit as exc:
        assert "nope" in str(exc)
    else:
        raise AssertionError("a missing test vault must stop Savecraft, never fall back")


def test_the_title_says_the_test_vault(tmp_path):
    assert str(tmp_path) in app_module.with_vault("NMS Savecraft", tmp_path)
    assert app_module.with_vault("NMS Savecraft", None) == "NMS Savecraft"


# --- the saves too: with the test vault,
# Savecraft reads and writes copies of the save folders, never the live ones, so the core's
# lock and journal (one per vault) cannot leave NMS Save Vault blind to a write ------------------

def _copies(tmp_path):
    root = tmp_path / "saves"
    for name in ("st_76561198000000001", "DefaultUser"):
        (root / name).mkdir(parents=True)
    (root / "notes.txt").write_text("not a folder", encoding="utf-8")
    return root


def test_without_the_test_vault_the_live_folders_are_read(monkeypatch):
    monkeypatch.delenv(app_module.TEST_SAVES_ENV, raising=False)
    assert app_module.test_saves(None) is None


def test_the_test_vault_needs_the_copies_of_the_saves(monkeypatch, tmp_path):
    monkeypatch.delenv(app_module.TEST_SAVES_ENV, raising=False)
    try:
        app_module.test_saves(tmp_path)
    except SystemExit as exc:
        assert app_module.TEST_SAVES_ENV in str(exc)
    else:
        raise AssertionError("the test vault must never write the live saves")


def test_the_copies_are_each_folder_in_the_one_named(monkeypatch, tmp_path):
    root = _copies(tmp_path)
    monkeypatch.setenv(app_module.TEST_SAVES_ENV, str(root))
    monkeypatch.setattr(app_module.api, "live_save_dirs", lambda: [tmp_path / "real" / "st_1"])
    assert app_module.test_saves(tmp_path / "vault") == [root / "DefaultUser",
                                                         root / "st_76561198000000001"]


def test_the_live_folders_are_never_taken_as_the_copies(monkeypatch, tmp_path):
    real = tmp_path / "HelloGames" / "NMS"
    (real / "st_1").mkdir(parents=True)
    monkeypatch.setattr(app_module.api, "live_save_dirs", lambda: [real / "st_1"])
    for named in (real, real / "st_1", tmp_path / "HelloGames"):
        monkeypatch.setenv(app_module.TEST_SAVES_ENV, str(named))
        try:
            app_module.test_saves(tmp_path / "vault")
        except SystemExit as exc:
            assert "live" in str(exc), named
        else:
            raise AssertionError(f"{named} holds the live saves")


def test_a_folder_with_no_save_folder_in_it_is_refused(monkeypatch, tmp_path):
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv(app_module.TEST_SAVES_ENV, str(tmp_path / "empty"))
    monkeypatch.setattr(app_module.api, "live_save_dirs", lambda: [])
    try:
        app_module.test_saves(tmp_path / "vault")
    except SystemExit as exc:
        assert "no save folder" in str(exc)
    else:
        raise AssertionError("nothing to read")


def test_the_title_says_the_copies_too(tmp_path):
    title = app_module.with_vault("NMS Savecraft", tmp_path / "v", tmp_path / "s")
    assert str(tmp_path / "v") in title and str(tmp_path / "s") in title
