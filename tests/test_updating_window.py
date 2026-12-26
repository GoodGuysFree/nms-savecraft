"""The window's side of checking for a newer Savecraft and installing it, as NMS Save Vault
does it: asked once; then quietly once a day at
startup; a bar at the top when there is a newer one; installing is a second yes. No test here
touches the network or opens a real dialog: ``updates.check`` and every message box are
replaced. Made-up saves."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config, updates

from .test_gui import close, open_app, pump, save

NEWER = updates.Release("9.9.9", "https://github.com/GoodGuysFree/nms-savecraft/releases/9",
                        asset_url="https://github.com/o/r/releases/download/v9.9.9/a.zip")


@pytest.fixture
def window(tmp_path):
    """One window per test, opened inside the test's own user folders (a window opened
    earlier, by a module fixture, would reach the owner's vault), on a made-up vault."""
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        win = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "cache",
                       vault_root=tmp_path / "vault", history=False, watch=False)
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            yield win
        finally:
            close(win)


@pytest.fixture
def app(window, monkeypatch):
    """The window with the settings as a new user has them, the bar hidden, nothing kept on
    disk and every message box recorded instead of shown."""
    from nms_savecraft.gui import updating
    window.settings = config.Settings()
    monkeypatch.setattr(window, "keep_settings", lambda s: setattr(window, "settings", s))
    told: list = []
    for name in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(updating.messagebox, name,
                            lambda *a, _n=name, **k: told.append((_n, a)))
    window.told = told
    yield window
    updating.hide_bar(window)
    window.held.changes.clear()


def _no_network(monkeypatch):
    calls: list = []
    monkeypatch.setattr(updates, "check", lambda *a, **k: calls.append(a) or None)
    return calls


def test_a_window_a_test_opens_never_checks(window, monkeypatch):
    """Only the user's own settings (read at start) check: a test's or a caller's never."""
    assert window._remember is False
    assert window.update_started is False


def test_startup_does_nothing_when_the_user_said_no(app, monkeypatch):
    from nms_savecraft.gui import updating
    calls = _no_network(monkeypatch)
    app.settings = replace(app.settings, update_check=updates.OFF)
    updating.startup(app)
    assert calls == []


def test_the_first_start_asks_and_keeps_the_answer(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updating, "check", lambda *a, **k: None)
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)
    updating.startup(app)
    assert app.settings.update_check == updates.ON
    app.settings = replace(app.settings, update_check=updates.ASK)
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: False)
    updating.startup(app)
    assert app.settings.update_check == updates.OFF


def test_the_question_says_what_goes_online(app, monkeypatch):
    from nms_savecraft.gui import updating
    asked: list = []
    monkeypatch.setattr(updating.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a) or False)
    updating.ask(app)
    text = asked[0][1]
    assert "api.github.com" in text and "once a day" in text
    assert "Nothing about you or your saves is sent" in text
    assert "Settings" in text


def test_startup_checks_at_most_once_a_day(app, monkeypatch):
    from nms_savecraft.gui import updating
    checked: list = []
    monkeypatch.setattr(updating, "check", lambda a, *, quiet: checked.append(quiet))
    app.settings = replace(app.settings, update_check=updates.ON,
                           update_last_check=date.today().isoformat())
    updating.startup(app)
    assert checked == []
    app.settings = replace(app.settings,
                           update_last_check=(date.today() - timedelta(days=1)).isoformat())
    updating.startup(app)
    assert checked == [True]                    # quiet: a startup check says nothing offline


def test_a_newer_release_shows_the_bar(app):
    from nms_savecraft import __version__
    from nms_savecraft.gui import updating
    updating.done(app, NEWER, quiet=True)
    assert app.update_bar.winfo_manager() == "pack"
    assert app.update_text.get() == f"Version 9.9.9 of NMS Savecraft is out: you have {__version__}."
    # its own coloured band, not the grey of the title and status lines
    assert str(app.update_bar.cget("style")) == "Update.TFrame"
    assert {str(w.cget("style")) for w in app.update_bar.winfo_children()
            if w.winfo_class() == "TLabel"} == {"Update.TLabel"}


def test_being_up_to_date_shows_no_bar_and_a_check_asked_for_says_so(app):
    from nms_savecraft.gui import updating
    updating.done(app, None, quiet=True)
    assert app.update_bar.winfo_manager() == "" and app.told == []
    updating.done(app, None, quiet=False)
    assert app.told and app.told[0][0] == "showinfo" and "up to date" in app.told[0][1][1]


def test_a_failed_startup_check_stays_silent(app):
    from nms_savecraft.gui import updating
    updating.done(app, updates.UpdateCheckError("could not reach GitHub"), quiet=True)
    assert app.told == []


def test_a_failed_check_asked_for_says_why(app):
    from nms_savecraft.gui import updating
    updating.done(app, updates.UpdateCheckError("GitHub returned HTTP 403"), quiet=False)
    assert app.told[0][0] == "showwarning" and "HTTP 403" in app.told[0][1][1]


def test_a_check_keeps_its_date(app):
    from nms_savecraft.gui import updating
    updating.done(app, None, quiet=True)
    assert app.settings.update_last_check == date.today().isoformat()


def test_the_check_runs_off_the_window_s_thread(app, monkeypatch):
    """A slow network never freezes the window: the answer comes back on the window's own
    thread."""
    import threading

    from nms_savecraft.gui import updating
    seen: list = []
    monkeypatch.setattr(updates, "check",
                        lambda *a, **k: seen.append(threading.current_thread()) or NEWER)
    updating.check(app, quiet=True)
    assert pump(app, lambda: app.update_bar.winfo_manager() == "pack", seconds=10)
    assert seen and seen[0] is not threading.main_thread()


def test_the_bar_offers_install_only_where_it_would_work(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (False, "from source"))
    updating.show_bar(app, NEWER)
    assert app.install_button.winfo_manager() == ""
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    updating.show_bar(app, NEWER)
    assert app.install_button.winfo_manager() == "pack"


def test_install_without_a_check_first_says_so(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(app, "release", None, raising=False)
    updating.install(app)
    assert app.told and "Check for a newer version first" in app.told[0][1][1]


def test_install_waits_for_the_changes_not_applied(app, monkeypatch):
    """Installing closes Savecraft: changes made and not applied are applied or taken back
    first, never lost."""
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: pytest.fail("downloaded"))
    updating.show_bar(app, NEWER)
    app.held.changes.append(object())
    updating.install(app)
    assert app.told and "not applied yet" in app.told[0][1][1]


def test_saying_no_downloads_nothing(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: pytest.fail("downloaded"))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: False)
    updating.show_bar(app, NEWER)
    updating.install(app)


def test_a_failed_download_changes_nothing_and_says_why(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)

    def fail(*a, **k):
        raise updates.UpdateInstallError("the download stopped early")

    monkeypatch.setattr(updates, "prepare", fail)
    monkeypatch.setattr(updates, "launch", lambda staged: pytest.fail("launched"))
    updating.show_bar(app, NEWER)
    updating.install(app)
    assert app.told[-1][0] == "showerror" and "stopped early" in app.told[-1][1][1]
    assert "Nothing was changed" in app.told[-1][1][1]


def test_an_install_hands_over_and_closes(app, monkeypatch):
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)
    staged = object()
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: staged)
    launched: list = []
    monkeypatch.setattr(updates, "launch", lambda s: launched.append(s))
    closed: list = []
    monkeypatch.setattr(updating, "_leave", lambda a: closed.append(a))
    updating.show_bar(app, NEWER)
    updating.install(app)
    assert launched == [staged] and closed == [app]


def test_the_wait_window_says_each_step_after_the_download(app, monkeypatch):
    """GGF 2026-12-25: "Downloaded; now checking" sat there with nothing moving."""
    import threading
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(updates, "launch", lambda s: None)
    monkeypatch.setattr(updating, "_leave", lambda a: None)
    shown: list = []
    seen = threading.Event()
    real = updating._show_step

    def show(bar, label, version, step, measured):
        got = real(bar, label, version, step, measured)
        shown.append((label.cget("text"), str(bar.cget("mode")), step))
        if step and step[0] == updates.STEP_SIGNATURE:
            seen.set()
        return got

    def prepare(release, progress=None, stage=None, **k):
        progress(10, 10)
        stage(updates.STEP_ASSEMBLE, 50, 200)
        stage(updates.STEP_SIGNATURE, 0, 0)
        assert seen.wait(10)
        return object()

    monkeypatch.setattr(updating, "_show_step", show)
    monkeypatch.setattr(updates, "prepare", prepare)
    updating.show_bar(app, NEWER)
    updating.install(app)
    texts = [t for t, _, _ in shown]
    assert "Downloaded.\nChecking the signature of version 9.9.9..." in texts
    assert shown[-1][1] == "indeterminate"


def test_the_step_text_counts_the_files_when_it_can():
    from nms_savecraft.gui.updating import step_text
    assert step_text("0.1.6", (updates.STEP_ASSEMBLE, 1200, 2400)) == \
        "Downloaded.\nPutting version 0.1.6 together: 1,200 of 2,400 files"
    assert step_text("0.1.6", None) == \
        "Downloaded.\nChecking that the download is the file GitHub has..."
    assert step_text("0.1.6", (updates.STEP_TRY, 0, 0)) == \
        "Downloaded.\nTrying version 0.1.6 on this computer..."


def _downloads_then(app, monkeypatch, meanwhile):
    """An install whose download, while it runs, lets ``meanwhile(app)`` happen."""
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)
    staged = type("Staged", (), {"version": "9.9.9", "script": Path(__file__),
                                 "app_dir": Path(__file__).parent})()
    fetched: list = []

    def prepare(*a, **k):
        fetched.append(1)
        meanwhile(app)
        return staged

    monkeypatch.setattr(updates, "prepare", prepare)
    launched: list = []
    monkeypatch.setattr(updates, "launch", lambda s: launched.append(s))
    closed: list = []
    monkeypatch.setattr(updating, "_leave", lambda a: closed.append(a))
    updating.show_bar(app, NEWER)
    return staged, fetched, launched, closed


@pytest.mark.parametrize("meanwhile,says", [
    (lambda a: a.held.changes.append(object()), "not applied yet"),
    (lambda a: setattr(a, "working", True), "being written"),
    (lambda a: setattr(a, "side_jobs", a.side_jobs + 1), "under way"),
])
def test_what_started_during_the_download_stops_the_hand_over(app, monkeypatch, meanwhile, says):
    """Checked again once the download is in: Savecraft does not close for the update with a
    change held, a write running or work under way since the download began."""
    from nms_savecraft.gui import updating
    staged, fetched, launched, closed = _downloads_then(app, monkeypatch, meanwhile)
    side_jobs = app.side_jobs
    try:
        updating.install(app)
    finally:
        app.working = False
        app.side_jobs = side_jobs - (1 if says == "under way" else 0)
    assert launched == [] and closed == []
    told = " ".join(str(a[1]) for a in app.told) + app.status_text.get()
    assert says in told
    # The download is kept: the next try hands over without fetching it again.
    app.held.changes.clear()
    updating.install(app)
    assert fetched == [1] and launched == [staged] and closed == [app]


def test_the_storage_is_finished_before_the_hand_over(app, monkeypatch):
    """What a write's storage part had left is finished, or kept for the next start, as a
    normal close does, before the updater is started."""
    from nms_savecraft.gui import actions, updating
    order: list = []
    _, _, launched, closed = _downloads_then(app, monkeypatch, lambda a: None)
    monkeypatch.setattr(actions, "storage_on_close", lambda a: order.append("storage"))
    monkeypatch.setattr(updates, "launch", lambda s: order.append("launch"))
    monkeypatch.setattr(updating, "_leave", lambda a: order.append("leave"))
    updating.install(app)
    assert order == ["storage", "launch", "leave"]


def test_esc_on_the_download_window_stops_the_install(app, monkeypatch):
    """The rule: Esc closes every window; here it stops the install, and nothing is
    installed (the download may finish in the background; a later start tidies it)."""
    import threading

    from nms_savecraft.gui import updating

    from .test_gui import fire
    release = threading.Event()
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: release.wait(10) and None)
    launched: list = []
    monkeypatch.setattr(updates, "launch", lambda s: launched.append(s))

    def press_esc() -> None:
        wins = [w for w in app.winfo_children() if w.winfo_class() == "Toplevel"
                and w.title() == "NMS Savecraft - Installing update"]
        assert wins, "the download window is not open"
        fire(wins[0], "<Escape>")

    app.after(300, press_esc)
    try:
        assert updating._download(app, NEWER) is None
    finally:
        release.set()
    assert launched == [] and "was not installed" in app.status_text.get()


def test_the_settings_page_turns_the_daily_check_on_and_off(app, monkeypatch):
    page = app.show("settings")
    page.update_check.set(True)
    page._toggle_updates()
    assert app.settings.update_check == updates.ON
    page.update_check.set(False)
    page._toggle_updates()
    assert app.settings.update_check == updates.OFF
    app.show("assets")


def test_check_now_asks_first_when_the_check_is_off(app, monkeypatch):
    from nms_savecraft.gui import updating
    checked: list = []
    monkeypatch.setattr(updating, "check", lambda a, *, quiet: checked.append(quiet))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: False)
    app.settings = replace(app.settings, update_check=updates.OFF)
    updating.check_now(app)
    assert checked == [] and app.settings.update_check == updates.OFF
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: True)
    updating.check_now(app)
    assert checked == [False] and app.settings.update_check == updates.ON


# --- What's new on the bar: the release notes between this version and the offered one --


NOTES = [updates.ReleaseNote("9.9.9", "2026-12-20", "## Added\n- **Big** thing"),
         updates.ReleaseNote("9.9.8", "2026-12-15", "A fix.")]


def _notes_window(app):
    return [w for w in app.winfo_children() if w.winfo_class() == "Toplevel"
            and w.title() == "NMS Savecraft - What's new in version 9.9.9"]


@pytest.fixture
def notes(app, monkeypatch):
    """The bar up for NEWER, the release notes faked (counted), and the notes window closed
    after."""
    from nms_savecraft.gui import releasenotes, updating
    asked: list = []

    def fetch(current, offered):
        asked.append((current, offered))
        return NOTES

    monkeypatch.setattr(updates, "fetch_notes", fetch)
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    updating.show_bar(app, NEWER)
    app.asked = asked
    yield releasenotes
    for win in _notes_window(app):
        win.destroy()


def _text(win) -> str:
    return win.text.get("1.0", "end")


def test_the_bar_has_what_s_new_and_nothing_is_fetched_until_it_is_clicked(app, notes):
    assert app.notes_button.winfo_manager() == "pack"
    assert app.notes_button.cget("text") == "What's new"
    assert app.asked == []


def test_what_s_new_shows_every_version_after_mine_up_to_the_offered_one(app, notes):
    from nms_savecraft import __version__
    win = notes.open_notes(app)
    assert pump(app, lambda: "Big thing" in _text(win), seconds=10)
    text = _text(win)
    assert app.asked == [(__version__, "9.9.9")]
    assert text.index("Version 9.9.9") < text.index("Version 9.9.8")   # newest first
    assert "Added" in text and "**" not in text and "##" not in text
    assert "h" in win.text.tag_names(f"1.0 + {text.index('Added')} chars")   # bold heading


def test_the_notes_are_read_off_the_window_s_thread(app, notes, monkeypatch):
    import threading
    seen: list = []
    monkeypatch.setattr(updates, "fetch_notes",
                        lambda c, o: seen.append(threading.current_thread()) or NOTES)
    win = notes.open_notes(app)
    assert pump(app, lambda: "Big thing" in _text(win), seconds=10)
    assert seen and seen[0] is not threading.main_thread()


def test_notes_that_cannot_be_read_say_so_in_one_line(app, notes, monkeypatch):
    def fail(current, offered):
        raise updates.UpdateCheckError("could not reach GitHub: offline")

    monkeypatch.setattr(updates, "fetch_notes", fail)
    win = notes.open_notes(app)
    assert pump(app, lambda: notes.UNREAD in _text(win), seconds=10)
    line = _text(win).strip()
    assert "\n" not in line and "offline" in line and "still install" in line
    assert win.install_button.winfo_manager() == "pack"            # still there to use


def test_the_notes_are_fetched_once_a_session(app, notes):
    win = notes.open_notes(app)
    assert pump(app, lambda: "Big thing" in _text(win), seconds=10)
    win.destroy()
    win = notes.open_notes(app)
    assert pump(app, lambda: "Big thing" in _text(win), seconds=10)
    assert len(app.asked) == 1


def test_install_on_what_s_new_does_what_the_bar_s_does(app, notes, monkeypatch):
    from nms_savecraft.gui import updating
    installed: list = []
    monkeypatch.setattr(updating, "install", lambda a, **k: installed.append((a, k)))
    win = notes.open_notes(app)
    win.install_button.invoke()
    assert installed == [(app, {"confirm": False})] and not win.winfo_exists()


def test_install_without_its_question_still_installs(app, monkeypatch):
    """What's new's Install update is the yes: the install asks no second time."""
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    monkeypatch.setattr(updating.messagebox, "askyesno", lambda *a, **k: pytest.fail("asked"))
    staged = object()
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: staged)
    launched: list = []
    monkeypatch.setattr(updates, "launch", lambda s: launched.append(s))
    monkeypatch.setattr(updating, "_leave", lambda a: None)
    updating.show_bar(app, NEWER)
    updating.install(app, confirm=False)
    assert launched == [staged]


def test_not_now_on_what_s_new_only_closes_it(app, notes):
    win = notes.open_notes(app)
    assert win.skip_button.cget("text") == "Not now"
    win.skip_button.invoke()
    assert not win.winfo_exists() and app.update_bar.winfo_manager() == "pack"


def test_what_s_new_offers_install_only_where_the_bar_does(app, notes, monkeypatch):
    """Where it cannot install, the release page takes Install update's place."""
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (False, "from source"))
    opened: list = []
    monkeypatch.setattr(updating, "open_page", lambda a: opened.append(a))
    win = notes.open_notes(app)
    assert win.install_button.winfo_manager() == ""
    assert win.page_button.winfo_manager() == "pack"
    assert win.page_button.cget("text") == "Open download page"
    win.page_button.invoke()
    assert opened == [app] and not win.winfo_exists()


def test_a_version_without_notes_says_so(app, notes, monkeypatch):
    monkeypatch.setattr(updates, "fetch_notes",
                        lambda c, o: [updates.ReleaseNote("9.9.9", "", "")])
    win = notes.open_notes(app)
    assert pump(app, lambda: notes.NO_BODY in _text(win), seconds=10)
    monkeypatch.setattr(app, "release_notes", ("9.9.9", []))
    win.destroy()
    win = notes.open_notes(app)
    assert notes.NO_NOTES in _text(win)


def test_esc_closes_what_s_new_and_leaves_the_bar(app, notes):
    from .test_gui import fire
    win = notes.open_notes(app)
    fire(win, "<Escape>")
    assert not win.winfo_exists() and app.update_bar.winfo_manager() == "pack"


def test_the_release_notes_read_as_plain_text():
    from nms_savecraft.gui import releasenotes
    md = ("# Savecraft 9.9.9\r\n\r\n## Fixes\n- **Bold** with `code` and [a link](https://x/y)\n"
          "  * nested\n1. first\n![pic](https://x/p.png)\n<!-- hidden -->\nPlain *words*.\n")
    assert releasenotes.render(md) == [
        ("heading", "", "Savecraft 9.9.9"),
        ("heading", "", "Fixes"),
        ("item", releasenotes.BULLET, "Bold with code and a link"),
        ("subitem", releasenotes.SUB_BULLET, "nested"),
        ("item", "1.", "first"),
        ("text", "", "Plain words."),
    ]


def test_the_question_says_the_small_size_when_only_changes_are_downloaded(app, monkeypatch):
    from nms_savecraft import smallupdate
    from nms_savecraft.gui import updating
    monkeypatch.setattr(updates, "can_install", lambda release=None: (True, ""))
    asked: list = []
    monkeypatch.setattr(updating.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) and False)
    whole = replace(NEWER, asset_size=160 * 1_048_576)
    kit = smallupdate.Kit("9.9.8", "9.9.9", "https://github.com/x", "x", 730_000, "a" * 64)
    for release in (whole, replace(whole, kits=(kit,))):
        app.release = release
        updating.install(app)
    assert "(about 160 MB)" in asked[0] and "that changed" not in asked[0]
    assert "(about 0.7 MB)" in asked[1] and "Only the files that changed" in asked[1]


def test_a_second_install_waits_for_the_download_esc_left_running(app, monkeypatch):
    """Review 2 B4: Esc closes the window, not the download; a second Install would share its
    work folder, so it is refused until that download ends."""
    import threading
    from nms_savecraft.gui import updating
    said: list = []
    monkeypatch.setattr(updating.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    gate = threading.Event()
    running = threading.Thread(target=gate.wait, daemon=True)
    running.start()
    app.update_worker = running
    fetched: list = []
    monkeypatch.setattr(updates, "prepare", lambda *a, **k: fetched.append(1))
    try:
        assert updating._download(app, NEWER) is None
        assert fetched == [] and "still finishing" in said[0]
    finally:
        gate.set()
        running.join(5)
