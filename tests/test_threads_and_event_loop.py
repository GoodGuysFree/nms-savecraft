"""Threads and the window's event loop (concurrency): the ship editor draws
one picture at a time, the newest; the pictures kept, the Problems check's shared answers and
an inventory's read are changed in one place at a time; a search says it searches, not that a
change is written; work away from the window reads nothing of it; no other page shows while a
change is written; the freighter editor fits its picture away from the window. Made-up saves
and game data in temp folders; no real dialog opens."""
from __future__ import annotations

import os
import threading
import time

from nms_savecraft import freightereditor as fe
from nms_savecraft import pictures, shipeditor, writer
from nms_savecraft.gui import (actions, backups, editfreighter, editship, finder, pages_items,
                               pages_problems)
from nms_savecraft.pictures import compose

from .test_freighter_editor_gui import _drive as _drive_freighter
from .test_freighter_editor_gui import _freighter
from .test_freighter_editor_gui import window  # noqa: F401 - the fixture
from .test_gui import app, world  # noqa: F401 - the fixtures
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture
from .test_shipslots_page import _page

MAIN = threading.main_thread()


def test_quick_look_changes_draw_one_picture_at_a_time_the_newest_last(editor, monkeypatch):
    """Item 8: each change of the look started a drawing of its own, all at once."""
    page = _page(editor)
    data = editor.snapshot.data
    s = shipeditor.read(page.root, "base", 0)
    real = shipeditor.picture
    lock, at_once, most, drawn = threading.Lock(), [0], [0], []

    def slow(ship, w, d):
        with lock:
            at_once[0] += 1
            most[0] = max(most[0], at_once[0])
        try:
            time.sleep(0.15)
            drawn.append(w.legacy)
            return real(ship, w, d)
        finally:
            with lock:
                at_once[0] -= 1
    monkeypatch.setattr(shipeditor, "picture", slow)
    seen = {}

    def steps(win):
        for _ in range(5):                      # five changes at once
            win.parts["legacy"].invoke()
        seen["legacy"] = bool(win.parts["legacy"].instate(["selected"]))
        tries = {"n": 0}

        def check():
            tries["n"] += 1
            if (at_once[0] or len(drawn) < 2) and tries["n"] < 100:
                editor.after(50, check)
                return
            seen["drawn"] = list(drawn)
            win.parts["cancel"].invoke()
        editor.after(50, check)
    _drive(editor, steps, wait_for=lambda win: str(win.parts["picture"].cget("image")))
    editship.dialog(editor, s, "Swift", data)
    assert most[0] == 1                         # one drawing at a time
    # the first look, then the newest (perhaps one between): never all five
    assert 2 <= len(seen["drawn"]) <= 3 and seen["drawn"][-1] == seen["legacy"]


def test_the_pictures_kept_are_looked_in_under_their_lock():
    """Item 9: a picture let go between a look and its move to the end raised KeyError."""
    pictures.forget()
    done = threading.Event()
    with pictures._KEPT_LOCK:
        t = threading.Thread(target=lambda: (pictures._keep(("r", "s", "x"), lambda: b"png"),
                                             done.set()))
        t.start()
        assert not done.wait(0.2)               # it waits for the lock
    assert done.wait(5)
    errors: list = []

    def churn(n):
        try:
            for i in range(400):
                pictures._keep(("r", "s", (n * 1000 + i) % 300), lambda: b"x")
        except Exception as exc:  # noqa: BLE001 - what the test looks for
            errors.append(exc)
    threads = [threading.Thread(target=churn, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert errors == [] and len(pictures._KEPT) <= pictures._KEEP
    pictures.forget()


def test_a_change_asked_for_during_a_search_is_told_a_search_runs(app, monkeypatch):
    """Item 10: a search said "A change is being written" to Ctrl+Z, Apply and the like."""
    page = app.show("items")

    def slow(query, snap, known):
        time.sleep(0.4)
        return [], known
    monkeypatch.setattr(pages_items, "search", slow)
    said = []
    app.after(150, lambda: said.append((actions._working(app), app.status_text.get())))
    page.query.set("oxygen")
    page.run()
    assert said == [(True, pages_items.STILL_SEARCHING)]
    assert not app.working and not getattr(app, "busy_why", "")
    app.working = True                          # a change being written says so, as before
    try:
        assert actions._working(app) and app.status_text.get() == actions.WRITING
    finally:
        app.working = False


def test_a_backup_reads_what_it_needs_on_the_window_s_thread(app, monkeypatch):
    """Item 11: the backup's work read the window's settings and vault on its own thread."""
    seen = []
    real = backups.with_storage
    monkeypatch.setattr(backups, "with_storage",
                        lambda a: seen.append(threading.current_thread()) or real(a))
    monkeypatch.setattr(backups.api, "back_up_live", lambda vault, folders, **k: [])
    monkeypatch.setattr(backups.assets, "no_vault_yet", lambda v: False)
    monkeypatch.setattr(backups.messagebox, "showinfo", lambda *a, **k: None)
    backups.full_backup(app)
    assert seen and all(t is MAIN for t in seen)


def test_no_other_page_shows_while_a_change_is_written(app):
    """Item 12: Back or a page's key during a write showed a page that read a live save
    beside the write."""
    app.show("assets")
    app.show("saves")
    app.working = True
    try:
        assert app.go_back() == "break" and app.current == "saves"
        assert app.status_text.get() == actions.WRITING
        spot = next(s for s in finder.SPOTS if s.page == "settings")
        assert finder.go(app, spot) is None and app.current == "saves"
        app.nav_buttons["history"].event_generate("<Button-1>")
        app.update()
        assert app.current == "saves"
    finally:
        app.working = False
    app.go_back()
    assert app.current == "assets"


def test_the_problems_check_s_shared_answers_are_changed_under_a_lock(tmp_path, app):
    """Item 13: a check replaced by a new one may still be finishing beside it."""
    f = tmp_path / "save.hg"
    f.write_bytes(b"x" * 10)
    old = time.time() - 60
    os.utime(f, (old, old))
    pages_problems._SHAS.clear()
    done = threading.Event()
    with pages_problems._SHAS_LOCK:
        t = threading.Thread(target=lambda: (pages_problems._sha_of_file(f), done.set()))
        t.start()
        assert not done.wait(0.2)               # it waits for the lock
    assert done.wait(5)
    page = app.page("problems")
    page._held_kept.update({f"held:{n}": [] for n in range(60)})
    page._done()
    assert list(page._held_kept) == [f"held:{n}" for n in range(10, 60)]


def test_an_inventory_read_keeps_what_it_found_on_the_window_s_thread(app):
    """Item 14: the read's work filled the page's own lists away from the window."""
    page = app.show("inventories")
    seen = []

    class Noted(dict):
        def __setitem__(self, k, v):
            seen.append(threading.current_thread())
            super().__setitem__(k, v)
    page._stack_options, page._chest_names, page._chest_colours = Noted(), Noted(), Noted()
    page._decoded.clear()
    page._read(app.snapshot.live.saves[0])
    assert len(seen) == 3 and all(t is MAIN for t in seen)


def test_the_freighter_editor_fits_its_picture_away_from_the_window(window, monkeypatch):
    """The new editors: the freighter's picture was fitted to its box on the window's thread."""
    data = window.snapshot.data
    fr = fe.read(writer.root_now(window.held, _freighter(window).place), "base", data)
    tiny = compose.png_bytes(bytes([200, 50, 50, 255]) * 64, 8, 8)
    fitted_on = []
    real = pictures.fitted_png
    monkeypatch.setattr(pictures, "fitted_png", lambda png, w, h: fitted_on.append(
        threading.current_thread()) or real(png, w, h))
    shown = {}

    def steps(win):
        tries = {"n": 0}

        def check():
            tries["n"] += 1
            if not str(win.parts["picture"].cget("image")) and tries["n"] < 100:
                window.after(50, check)
                return
            shown["image"] = str(win.parts["picture"].cget("image"))
            win.parts["cancel"].invoke()
        window.after(50, check)
    _drive_freighter(window, steps)
    editfreighter.dialog(window, fr, "Ark", data, lambda: tiny)
    assert shown["image"] and fitted_on and all(t is not MAIN for t in fitted_on)
