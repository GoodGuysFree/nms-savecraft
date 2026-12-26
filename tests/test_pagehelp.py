"""How to use a page, the first time it is shown (a dialog that explains how to use the page): once
per page, "Don't show page tips again" for all of them, the page's "?" shows it again, and never
in the tests or with a caller's settings. Made-up saves."""
from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from tkinter import font as tkfont

import pytest

from nms_savecraft import config
from nms_savecraft.gui import pagehelp

from .test_gui import app, pump, world  # noqa: F401 - the fixtures

#: The pages with no tip: Credits and Changelog need none.
NONE = {"credits", "changelog"}


@pytest.fixture
def tips_on(app, monkeypatch):
    """The window as with the user's own settings, no tip seen yet; the settings kept are
    the window's at once (none written). The tips shown, by page, as they open (each closed
    with OK)."""
    monkeypatch.setattr(pagehelp, "ON_FIRST_VISIT", True)
    monkeypatch.setattr(pagehelp, "PAUSE_MS", 10)
    monkeypatch.setattr(pagehelp, "RETRY_MS", 20)
    monkeypatch.setattr(app, "_remember", True)
    monkeypatch.setattr(app, "settings", replace(app.settings, page_tips_seen="",
                                                 page_tips_hidden=""))
    monkeypatch.setattr(app, "keep_settings", lambda s: setattr(app, "settings", s))
    shown: list[str] = []

    def show(window, key):
        win = pagehelp.PageTipWindow(window, key)
        shown.append(key)
        win.ok.invoke()
        return win
    monkeypatch.setattr(pagehelp, "show", show)
    app.deiconify()
    app.update()
    yield shown
    app.withdraw()


def _settle(app, ms: int = 150) -> None:
    """Long enough for a tip due to come (PAUSE_MS is 10 here)."""
    pump(app, lambda: False, seconds=ms / 1000)


def test_every_page_listed_has_a_short_tip(app):
    listed = {k for k, _label, _cls in app.page_defs}
    assert set(pagehelp.TIPS) == listed - NONE
    for key, (what, todo) in pagehelp.TIPS.items():
        assert what and len(what) <= 110, key
        assert 2 <= len(todo) <= 4, key
        for line in (what, *todo):
            assert line.count("**") % 2 == 0, line
            assert len(line) <= 130, line
        assert pagehelp.heading(key) == f"How to use {dict((k, l) for k, l, _c in app.page_defs)[key]}"


def test_a_page_s_tip_shows_on_its_first_visit_and_not_again(app, tips_on):
    app.show("saves")
    assert pump(app, lambda: tips_on == ["saves"], seconds=5), tips_on
    assert "saves" in pagehelp.seen(app.settings)
    app.show("history")
    assert pump(app, lambda: tips_on == ["saves", "history"], seconds=5), tips_on
    app.show("saves")
    app.show("history")
    _settle(app)
    assert tips_on == ["saves", "history"]
    assert app.settings.page_tips_seen == "history,saves"


def test_the_tick_turns_every_page_s_tip_off(app, tips_on, monkeypatch):
    win = pagehelp.PageTipWindow(app, "assets")
    win.hide.set(True)
    win.ok.invoke()
    assert not win.winfo_exists()
    assert app.settings.page_tips_hidden == pagehelp.hide_value()
    assert not any(pagehelp.due(app, k) for k in pagehelp.TIPS)
    for key in ("inventories", "shipslots", "problems"):
        app.show(key)
    _settle(app)
    assert tips_on == []


def test_the_question_mark_shows_it_again(app, tips_on):
    app.show("shipslots")
    assert pump(app, lambda: tips_on == ["shipslots"], seconds=5)
    button = app.help_btn
    assert button is not None and button.cget("text") == "?"
    button.invoke()
    assert tips_on == ["shipslots", "shipslots"]
    # tips turned off: the "?" still shows it, its tick ticked, and unticked they are on again
    app.settings = replace(app.settings, page_tips_hidden="1")
    win = pagehelp.PageTipWindow(app, "shipslots")
    assert win.hide.get() is True
    win.hide.set(False)
    win.ok.invoke()
    assert app.settings.page_tips_hidden == ""


def test_every_page_with_a_tip_has_its_question_mark_in_its_title_row(app):
    app.deiconify()
    try:
        for key, _label, _cls in app.page_defs:
            app.show(key, record=False)
            app.update()
            button = app.help_btn
            if key in NONE:
                assert button is None, key
                continue
            assert button is not None and button.winfo_ismapped(), key
            title = pagehelp._title(app, app.pages[key], pagehelp.PAGE_NAMES[key])
            # on the title's line: the "?" overlaps its height
            top, bottom = title.winfo_rooty(), title.winfo_rooty() + title.winfo_height()
            middle = button.winfo_rooty() + button.winfo_height() // 2
            assert top - 4 <= middle <= bottom + 4, (key, top, bottom, middle)
            assert button.winfo_rootx() > title.winfo_rootx() + title.winfo_width(), key
    finally:
        app.withdraw()


def test_no_tip_in_the_tests_nor_with_a_caller_s_settings(app, monkeypatch):
    assert pagehelp.ON_FIRST_VISIT is False                 # conftest
    assert app._remember is False                           # a test's settings
    assert not any(pagehelp.due(app, k) for k in pagehelp.TIPS)
    monkeypatch.setattr(pagehelp, "ON_FIRST_VISIT", True)
    assert not any(pagehelp.due(app, k) for k in pagehelp.TIPS)   # still a caller's settings
    opened = []
    monkeypatch.setattr(pagehelp, "show", lambda *a: opened.append(a))
    app.deiconify()
    try:
        for key in pagehelp.TIPS:
            app.show(key, record=False)
        _settle(app)
    finally:
        app.withdraw()
    assert opened == []


def test_the_first_page_s_tip_waits_for_the_start_s_own_windows(app, tips_on, monkeypatch):
    from nms_savecraft.gui import welcome
    order = []
    monkeypatch.setattr(welcome, "show", lambda a, *k: order.append("welcome"))
    monkeypatch.setattr(app, "welcome_started", True)
    monkeypatch.setattr(app, "whats_new_started", False)
    monkeypatch.setattr(app, "update_started", False)
    app.starting = True
    app.show("outfits")
    _settle(app)
    assert tips_on == []                                    # the welcome comes first
    app._at_start()
    assert pump(app, lambda: tips_on == ["outfits"], seconds=5), tips_on
    assert order == ["welcome"] and app.starting is False


def test_a_tip_waits_while_a_question_is_open(app, tips_on):
    dialog = tk.Toplevel(app)
    try:
        dialog.update()
        dialog.grab_set()
        app.show("storage")
        _settle(app)
        assert tips_on == []
        dialog.grab_release()
        assert pump(app, lambda: tips_on == ["storage"], seconds=5), tips_on
    finally:
        dialog.destroy()


def test_a_tip_waits_while_a_change_is_written(app, tips_on, monkeypatch):
    """A tip opened inside a write's wait held the write's end until
    it was closed. It waits for the write (and for a check of a stopped one)."""
    for flag in ("working", "checking"):
        monkeypatch.setattr(app, flag, True)
        key = "outfits" if flag == "working" else "multitools"
        app.show(key)
        _settle(app)
        assert key not in tips_on
        monkeypatch.setattr(app, flag, False)
        assert pump(app, lambda: key in tips_on, seconds=5), tips_on


def test_the_window_s_own_notes_wait_for_a_write_too(app, monkeypatch):
    """"The slot's other save" and "Changes taken back" came up from
    an idle moment inside a write's wait. They come once it is done."""
    shown = []
    monkeypatch.setattr(app, "working", True)
    app.when_free(lambda: shown.append("box"))
    pump(app, lambda: False, seconds=0.5)
    assert shown == []
    monkeypatch.setattr(app, "working", False)
    assert pump(app, lambda: shown == ["box"], seconds=5)


def test_a_tip_waits_while_the_search_box_flashes_a_control(app, tips_on):
    """Reached from the search box, a page's first tip came up over the
    control it flashed. It comes once the flash is over."""
    from nms_savecraft.gui import finder
    spot = next(s for s in finder.SPOTS if s.name == "Thin the vault...")
    finder.go(app, spot)
    assert finder.flashing(app)
    _settle(app)
    assert tips_on == []                                    # not over the flash
    assert pump(app, lambda: tips_on == ["history"], seconds=5), tips_on
    assert not finder.flashing(app)


# --- tips and dialogs ----------------------------------------------------------------------


def test_a_tip_waits_while_a_file_dialog_is_open(app, tips_on, monkeypatch):
    """Windows' Open and Save dialogs hold no Tk grab, and the window's
    timers run under them: a tip waiting came up over the dialog and took the keyboard."""
    from nms_savecraft.gui import actions, widgets
    seen: list = []

    def ask(**_options):                # the dialog, open while the window's timers run
        app.show("storage")
        _settle(app)
        seen.append((widgets.native_open(), list(tips_on)))
        return ""
    monkeypatch.setattr(actions.filedialog, "askopenfilename", ask)
    assert actions.import_outfit(app, app.snapshot.saves[0].place, None) is None
    assert seen == [(True, [])]                             # no tip over the dialog
    assert not widgets.native_open()
    assert pump(app, lambda: tips_on == ["storage"], seconds=5), tips_on   # once it is closed


def test_every_dialog_of_the_computer_s_own_says_it_is_open():
    """Every Open, Save, folder and colour dialog runs inside ``native_dialog()``, so what
    waits for the window to be free knows of it."""
    import ast
    import pathlib
    gui = pathlib.Path(pagehelp.__file__).parent
    outside, found = [], 0
    for path in sorted(gui.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        inside: set = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.With) and any(
                    isinstance(i.context_expr, ast.Call)
                    and getattr(i.context_expr.func, "id",
                                getattr(i.context_expr.func, "attr", "")) == "native_dialog"
                    for i in node.items):
                inside.update(id(n) for n in ast.walk(node))
        for node in ast.walk(tree):
            f = getattr(node, "func", None)
            if isinstance(node, ast.Call) and isinstance(f, ast.Attribute) \
                    and isinstance(f.value, ast.Name) \
                    and f.value.id in ("filedialog", "colorchooser") and f.attr.startswith("ask"):
                found += 1
                if id(node) not in inside:
                    outside.append(f"{path.name}:{node.lineno}")
    assert found >= 8 and outside == []


def test_the_question_mark_stays_in_a_narrow_window(app):
    """Packed last in the title row, the "?" was the first thing a narrow
    window dropped (History's long words beside its title); now those words give way."""
    page = app.show("history")
    button = page.help_btn
    row = button.master
    subtitle = [w for w in row.pack_slaves() if w is not button][-1]
    app.deiconify()
    try:
        app.minsize(1, 1)
        app.geometry("560x600")
        app.update()
        assert subtitle.winfo_width() < subtitle.winfo_reqwidth()      # it is narrow now
        assert button.winfo_ismapped()
        assert button.winfo_x() + button.winfo_width() <= row.winfo_width()
        assert button.winfo_width() >= button.winfo_reqwidth() - 2
    finally:
        app.withdraw()


def test_the_tip_has_the_app_s_dialog_look(app):
    win = pagehelp.PageTipWindow(app, "inventories")
    try:
        win.deiconify()
        win.update()
        # its title bar says what it is
        assert win.title() == "NMS Savecraft - How to use Inventories"
        assert win.heading.cget("text") == "How to use Inventories"
        heading = tkfont.Font(font=win.heading.cget("font")).actual()
        assert heading["weight"] == "bold"
        assert abs(heading["size"]) > abs(tkfont.nametofont("TkDefaultFont").actual()["size"])
        assert str(win.cget("background")) == app.p["bg"]
        assert win.text().startswith("One inventory, laid out as in the game.\n•  Select a save")
        ranges = win.words.tag_ranges("bold")
        assert [win.words.get(a, b) for a, b in zip(ranges[0::2], ranges[1::2])] == ["Add item..."]
        assert win.tick.cget("text") == "Don't show page tips again"
        assert win.ok.cget("text") == "OK"
        # every line shows, the button inside the window
        last = win.words.dlineinfo("end-1c")
        assert last is not None
        bottom = win.winfo_rooty() + win.winfo_height()
        assert win.ok.winfo_rooty() + win.ok.winfo_height() <= bottom
        assert win.winfo_height() < win.winfo_screenheight() // 2
    finally:
        win.destroy()


def test_escape_closes_it_and_the_page_counts_as_seen(app, monkeypatch):
    monkeypatch.setattr(app, "keep_settings", lambda s: setattr(app, "settings", s))
    monkeypatch.setattr(app, "settings", replace(app.settings, page_tips_seen="saves"))
    from .test_gui import fire
    win = pagehelp.PageTipWindow(app, "problems")
    fire(win, "<Escape>")
    assert not win.winfo_exists()
    assert app.settings.page_tips_seen == "problems,saves"
    assert app.settings.page_tips_hidden == ""


def test_the_settings_keep_the_tips_seen_and_hidden():
    config.save(config.Settings(page_tips_seen="assets,saves", page_tips_hidden="1"))
    kept = config.load()
    assert (kept.page_tips_seen, kept.page_tips_hidden) == ("assets,saves", "1")


def test_a_page_added_after_the_tips_were_turned_off_shows_its_tip_once(app, tips_on,
                                                                         monkeypatch):
    """GGF 2026-12-26: "show the new page tips once" - tips turned off before 0.1.6 ("1")
    still let Terrain and Optimize show theirs, once; the older pages stay quiet."""
    monkeypatch.setattr(app, "settings", replace(app.settings, page_tips_hidden="1"))
    for key in ("inventories", "terrain", "optimize", "terrain"):
        app.show(key)
        pump(app, lambda k=key: k in tips_on, seconds=3)    # a page reading its save waits
    assert tips_on == ["terrain", "optimize"]


def test_turned_off_now_a_page_added_later_still_shows_once(app, tips_on, monkeypatch):
    monkeypatch.setattr(app, "settings", replace(
        app.settings, page_tips_hidden="assets,inventories"))   # kept before "terrain" came
    assert pagehelp.due(app, "terrain") and not pagehelp.due(app, "inventories")


def test_settings_turns_the_page_tips_back_on(app, tips_on, monkeypatch):
    monkeypatch.setattr(app, "settings", replace(app.settings, page_tips_hidden="1",
                                                 page_tips_seen="assets"))
    page = app.show("settings")
    page.on_show()
    assert not page.page_tips.get()
    page.page_tips.set(True)
    page._toggle_tips()
    assert app.settings.page_tips_hidden == "" and app.settings.page_tips_seen == ""
    page.page_tips.set(False)
    page._toggle_tips()
    assert app.settings.page_tips_hidden == pagehelp.hide_value()


def test_whatever_has_a_tooltip_shows_the_question_mark(app):
    """GGF 2026-12-26: "Everything that has a tooltip should have this superscript (?)"."""
    from tkinter import ttk

    from nms_savecraft.gui import widgets
    from nms_savecraft.gui.itemactions import tip
    label = ttk.Label(app, text="Base areas")
    tip(label, "what it is")
    assert label.tk.splitlist(label.cget("image")) == (str(widgets.help_mark(label)),)
    assert str(label.cget("compound")) == "right"
    tip(label, "")                                  # no words: a blank, the same width
    assert label.tk.splitlist(label.cget("image")) == (str(widgets.help_mark(label, True)),)
    button = ttk.Button(app, text="?")
    tip(button, "How to use this page", mark=False)
    assert not button.tk.splitlist(button.cget("image"))
    label.destroy()
    button.destroy()
