"""The first-start welcome: a bold title line, what keeps a save safe, and the offer to back
the saves up before anything is touched, with Don't show this again."""
from __future__ import annotations

from dataclasses import replace
from tkinter import font as tkfont

import pytest

from nms_savecraft.gui import welcome

from .test_gui import app, world  # noqa: F401 - the fixtures


def _bold_words(win) -> list[str]:
    text = win.words
    ranges = text.tag_ranges("bold")
    return [text.get(a, b) for a, b in zip(ranges[0::2], ranges[1::2])]


def test_the_welcome_says_what_keeps_a_save_safe_in_the_words_approved(app):
    win = welcome.WelcomeWindow(app)
    try:
        assert win.heading.cget("text") == "Welcome to NMS Savecraft"
        assert tkfont.Font(font=win.heading.cget("font")).actual()["weight"] == "bold"
        assert win.text() == (
            "1. Nothing changes until you press Apply All Changes. Every change waits on the "
            "Changes page, where you can drop it.\n"
            "2. Before a save is changed, Savecraft keeps a copy of it in its vault, and Undo on "
            "the Changes page puts it back.\n"
            "3. Close No Man's Sky (and the Xbox app) before you apply.")
        assert _bold_words(win) == ["Apply All Changes", "Undo"]
        assert win.backup_btn is None             # no backup to offer: no fourth line
    finally:
        win.destroy()


def test_with_a_backup_to_offer_it_asks_before_anything_is_touched(app):
    made = []
    win = welcome.WelcomeWindow(app, back_up=lambda parent: made.append(parent) or None)
    try:
        assert win.text().endswith("4. Before we touch anything: make your own backup of your "
                                   "save folders, a zip outside the vault?")
        assert "Before we touch anything:" in _bold_words(win)
        assert win.backup_btn.cget("text") == "Back up my saves..."
        win.backup_btn.invoke()                   # cancelled: the welcome stays
        assert made == [win] and win.winfo_exists()
    finally:
        if win.winfo_exists():
            win.destroy()


@pytest.mark.parametrize("offer", [False, True])
def test_the_welcome_is_as_tall_as_its_words(app, offer):
    """The welcome came out far too tall: its lines were
    counted while the text was 1 pixel wide (313 lines, 4792 pixels), and the buttons fell off
    the screen. Every line shows, without empty lines below, and the buttons are inside."""
    win = welcome.WelcomeWindow(app, back_up=(lambda parent: None) if offer else None)
    try:
        win.deiconify()
        win.update()
        text = win.words
        last = text.dlineinfo("end-1c")             # the last line: (x, y, width, height, base)
        assert last is not None, "the last line is not shown"
        below = text.winfo_height() - (last[1] + last[3])
        line = tkfont.Font(font=text.cget("font")).metrics("linespace")
        assert 0 <= below < 2 * line, (below, line)   # all of it, and no empty lines below
        assert win.winfo_height() < win.winfo_screenheight() // 2
        bottom = win.winfo_rooty() + win.winfo_height()
        for button in (win.not_now, win.backup_btn):
            if button is not None:
                assert button.winfo_rooty() + button.winfo_height() <= bottom
    finally:
        win.destroy()


def test_a_backup_made_closes_the_welcome(app):
    win = welcome.WelcomeWindow(app, back_up=lambda parent: "saves.zip")
    win.backup_btn.invoke()
    assert not win.winfo_exists() and win.hidden is False


def test_not_now_closes_it_and_it_comes_again(app, monkeypatch):
    kept = []
    monkeypatch.setattr(app, "keep_settings", kept.append)
    win = welcome.WelcomeWindow(app)
    win.not_now.invoke()
    assert not win.winfo_exists() and win.hidden is False and kept == []


def test_dont_show_this_again_is_kept(app, monkeypatch):
    kept = []
    monkeypatch.setattr(app, "keep_settings", kept.append)
    win = welcome.WelcomeWindow(app)
    win.hide.set(True)
    win.not_now.invoke()
    assert win.hidden is True and [s.welcome_hidden for s in kept] == ["1"]


def test_it_shows_at_a_start_with_the_user_s_own_settings_until_hidden(app, monkeypatch):
    monkeypatch.setattr(welcome, "AT_START", True)
    monkeypatch.setattr(app, "_remember", True)
    assert welcome.due(app)
    monkeypatch.setattr(app, "settings", replace(app.settings, welcome_hidden="1"))
    assert not welcome.due(app)
    monkeypatch.setattr(app, "settings", replace(app.settings, welcome_hidden=""))
    monkeypatch.setattr(app, "_remember", False)            # a test's or a caller's settings
    assert not welcome.due(app)


def test_the_welcome_comes_first_then_what_s_new(app, monkeypatch):
    order = []
    monkeypatch.setattr(welcome, "show", lambda a, *k: order.append("welcome"))
    monkeypatch.setattr(app, "show_whats_new", lambda: order.append("whats new"))
    monkeypatch.setattr(app, "welcome_started", True)
    monkeypatch.setattr(app, "whats_new_started", True)
    monkeypatch.setattr(app, "update_started", False)
    app._at_start()
    assert order == ["welcome", "whats new"]
