"""A PC with no vault yet says so (on a PC that never had NMS Save Vault the status
bar said "the vault is not reachable", which read as if a new one had been made). Reading
never makes a vault. The status says "no vault yet" where Savecraft would start one; a vault
NMS Save Vault chose that cannot be reached (an unplugged drive) is still said to be so."""
from __future__ import annotations

from nms_save_vault.core import api

from nms_savecraft import assets


def test_a_vault_folder_that_is_not_there_yet_is_no_vault_yet(tmp_path):
    missing = tmp_path / "vault"
    assert assets._read_history(missing, {"p"}, None, {}, None) == assets.VAULT_NONE
    assert not missing.exists()                     # nothing made by reading


def test_the_default_place_with_no_vault_is_no_vault_yet(tmp_path, monkeypatch):
    default = tmp_path / "default"
    monkeypatch.setattr(api, "vault_dir", lambda: default)
    monkeypatch.setattr(api, "default_vault_dir", lambda: default)
    assert assets._read_history(None, {"p"}, None, {}, None) == assets.VAULT_NONE


def test_a_chosen_vault_on_an_unplugged_drive_is_still_not_reachable(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "vault_dir", lambda: tmp_path / "unplugged" / "Vault")
    monkeypatch.setattr(api, "default_vault_dir", lambda: tmp_path / "default")
    said = assets._read_history(None, {"p"}, None, {}, None)
    assert said not in (assets.VAULT_NONE, assets.VAULT_READ)
    assert "not reachable" in said


def test_the_status_bar_says_no_vault_yet(tmp_path):
    from nms_save_vault.core import testing

    from nms_savecraft import config

    from .test_gui import close, open_app, pump
    from .test_shipslots_page import egg_gifting
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, egg_gifting(), name="Hatchery Run", saved_at=1_790_000_000)
    with testing.game_closed():
        win = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "cache",
                       history=True, watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        try:
            assert pump(win, lambda: win.snapshot is not None and not win._loading)
            win.set_status()
            text = win.status_text.get()
            assert "no vault yet" in text and "reachable" not in text, text
        finally:
            close(win)
