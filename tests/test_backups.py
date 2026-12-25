"""Backups the user asks for: on the first-start welcome, "Back
up my saves..." zips every save folder where the user picks, outside the vault; in Settings,
"Make full backup now" makes a full backup of every save folder into the vault. The Vault core
makes both (api.zip_live_folders, api.back_up_live); the save folders are only read."""
from __future__ import annotations

import zipfile

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft.gui import backups, welcome

from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixture


@pytest.fixture
def window(world, tmp_path, monkeypatch):
    live, settings, cache = world
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_001)
    api.create_vault(tmp_path / "vault")
    told = []
    monkeypatch.setattr(backups.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    # a failure is an error box, said here as well
    monkeypatch.setattr(backups.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                   watch=False, vault_root=tmp_path / "vault")
    win.withdraw()
    assert pump(win, lambda: win.snapshot is not None)
    win.told = told
    yield win
    close(win)



def test_back_up_my_saves_zips_every_save_folder_where_the_user_picks(window, tmp_path,
                                                                     monkeypatch):
    dest = tmp_path / "mine" / "NMS saves.zip"
    dest.parent.mkdir()
    asked = []
    monkeypatch.setattr(backups.filedialog, "asksaveasfilename",
                        lambda **k: asked.append(k) or str(dest))
    assert backups.zip_saves(window) == dest
    assert asked[0]["defaultextension"] == ".zip" and asked[0]["initialfile"].endswith(".zip")
    with zipfile.ZipFile(dest) as z:
        names = z.namelist()
    assert names and all(n.startswith("Steam - ") for n in names)
    assert window.told and "backed up" in window.told[-1] and str(dest) in window.told[-1]


def test_cancelled_it_makes_nothing(window, monkeypatch):
    monkeypatch.setattr(backups.filedialog, "asksaveasfilename", lambda **k: "")
    assert backups.zip_saves(window) is None and window.told == []


def test_a_zip_inside_the_vault_is_refused_and_said(window, tmp_path, monkeypatch):
    inside = tmp_path / "vault" / "saves.zip"
    monkeypatch.setattr(backups.filedialog, "asksaveasfilename", lambda **k: str(inside))
    assert backups.zip_saves(window) is None
    assert not inside.exists() and window.told[-1].startswith("The backup was not made")


def test_make_full_backup_now_backs_every_save_folder_up_into_the_vault(window):
    done = backups.full_backup(window)
    assert [bool(d.entry_id) for d in done] == [True]
    assert window.told[-1].startswith("1 of the 1 save folders is backed up in the vault")


def test_with_no_vault_yet_it_offers_to_start_one(window, tmp_path, monkeypatch):
    window.vault_root = tmp_path / "new vault"
    asked = []
    monkeypatch.setattr(backups.messagebox, "askyesno", lambda *a, **k: asked.append(a) or True)
    done = backups.full_backup(window)
    assert asked and asked[0][0] == backups.FULL_TITLE and (tmp_path / "new vault").is_dir()
    assert [bool(d.entry_id) for d in done] == [True]


def test_settings_has_the_button(window, monkeypatch):
    made = []
    monkeypatch.setattr(backups, "full_backup", lambda app: made.append(app))
    page = window.show("settings")
    assert page.full_backup_btn.cget("text") == "Make full backup now"
    page.full_backup_btn.invoke()
    assert made == [window]


def test_the_welcome_offers_the_zip_over_itself(window, monkeypatch):
    offered = []
    monkeypatch.setattr(welcome, "show", lambda app, back_up=None: offered.append(back_up))
    zipped = []
    monkeypatch.setattr(backups, "zip_saves", lambda app, over=None: zipped.append((app, over)))
    monkeypatch.setattr(window, "welcome_started", True)
    monkeypatch.setattr(window, "whats_new_started", False)
    monkeypatch.setattr(window, "update_started", False)
    window._at_start()
    offered[0]("the welcome")
    assert zipped == [(window, "the welcome")]


def test_a_folder_with_no_saves_is_no_failure(window, tmp_path):
    empty = tmp_path / "st_76561198000000009"
    empty.mkdir()
    window.folders = [*window.folders, empty]
    done = backups.full_backup(window)
    assert [bool(d.entry_id) for d in done] == [True, False]
    said = window.told[-1]
    assert said.startswith("1 of the 1 save folders is backed up in the vault")
    assert "1 more holds no saves" in said and "st_" not in said


def test_a_vault_chosen_in_settings_that_went_is_never_started_again(window, tmp_path,
                                                                    monkeypatch):
    from dataclasses import replace
    gone = tmp_path / "gone vault"
    window.vault_root = gone
    monkeypatch.setattr(window, "_test_vault", None)
    monkeypatch.setattr(window, "settings", replace(window.settings, vault=str(gone)))
    monkeypatch.setattr(backups.messagebox, "askyesno",
                        lambda *a, **k: pytest.fail("offered to start a vault"))
    assert backups.full_backup(window) is None
    assert not gone.exists() and "isn't there now" in window.told[-1]


def test_the_welcome_waits_while_its_backup_runs(window):
    seen = {}

    def back_up(over):
        win.close()                         # the X or Not now meanwhile: nothing
        seen["open"] = win.winfo_exists()
        seen["greyed"] = win.backup_btn.instate(["disabled"])
        return None                         # cancelled: the welcome stays
    win = welcome.WelcomeWindow(window, back_up=back_up)
    try:
        win.backup_btn.invoke()
        assert seen == {"open": True, "greyed": True}
        assert win.winfo_exists() and not win.backup_btn.instate(["disabled"])
    finally:
        win.destroy()


def test_the_welcome_shows_the_hourglass_while_its_zip_is_made(window, tmp_path, monkeypatch):
    """The hourglass used to show over the app window but not over the welcome's own window:
    the window the zip
    was asked from shows it too while the zip is made, and lets it go after."""
    from nms_savecraft.gui import waiting
    dest = tmp_path / "saves.zip"
    monkeypatch.setattr(backups.filedialog, "asksaveasfilename", lambda **k: str(dest))
    win = welcome.WelcomeWindow(window, back_up=lambda over: backups.zip_saves(window, over))
    seen = []
    real = backups.actions.busy

    def busy(app, text, work, **k):
        seen.append(waiting.is_held(win))
        return real(app, text, work, **k)
    monkeypatch.setattr(backups.actions, "busy", busy)
    try:
        win.deiconify()
        win.update()
        assert not waiting.is_held(win)
        win.backup_btn.invoke()
        assert seen == [True] and dest.exists()
    finally:
        if win.winfo_exists():
            assert not waiting.is_held(win)
            win.destroy()


def test_the_backup_shows_its_progress_in_a_window_that_holds_the_rest(window, tmp_path,
                                                                     monkeypatch):
    """Report 0.1.3.t1 F12 (GGF 2026-12-24): a progress bar, and nothing else can be started
    meanwhile."""
    dest = tmp_path / "NMS saves.zip"
    monkeypatch.setattr(backups.filedialog, "asksaveasfilename", lambda **k: str(dest))
    made = api.zip_live_folders
    seen = []

    def zip_slowly(*a, progress=None, **k):
        def step(done, total):
            progress(done, total)
            seen.append(done)
        return made(*a, progress=step, **k)
    monkeypatch.setattr(backups.api, "zip_live_folders", zip_slowly)
    shown = []
    real_busy = backups.actions.busy

    def busy(app, text, work, **k):
        win, bar, label = app.backup_progress
        shown.append((win.grab_current() == win, win.protocol("WM_DELETE_WINDOW")))
        result = real_busy(app, text, work, **k)
        win.update()
        win.after(150, lambda: None)
        for _ in range(3):
            win.update()
        shown.append((float(bar.cget("value")), str(label.cget("text"))))
        return result
    monkeypatch.setattr(backups.actions, "busy", busy)
    assert backups.zip_saves(window) == dest
    assert seen and shown[0][0] is True
    assert window.backup_progress is None
