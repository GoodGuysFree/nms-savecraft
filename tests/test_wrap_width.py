"""Words use the room their window gives them (the Before this change window's text once filled
only its left side): a note wraps at
the width of what it sits in, taken from a frame the window sizes (never from the label's own
size, which fed back and hung the window once), however wide or narrow the window is made.
Made-up saves and windows; no real dialog opens."""
from __future__ import annotations

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api

from nms_savecraft import rawview
from nms_savecraft.gui import pages_other, thinning, widgets
from nms_savecraft.gui import rawview as view_mod

from .test_gui import app, world  # noqa: F401 - fixtures


@pytest.fixture(scope="module")
def root():
    for _attempt in range(3):           # Tcl's own files are now and then unread: again
        try:
            r = tk.Tk()
            break
        except tk.TclError as exc:
            if "couldn't read file" not in str(exc) and "usable" not in str(exc):
                pytest.skip(f"no display: {exc}")
    else:
        pytest.fail("Tcl could not start three times running")
    r.withdraw()
    r.snapshot, r.read_only, r.p = None, False, {"bg": "#202020"}
    yield r
    r.destroy()


def _wide(container, width: int) -> None:
    """The window made so wide that ``container`` is ``width`` px across."""
    container.event_generate("<Configure>", width=width, height=200)


def _wrap(label) -> int:
    return int(str(label.cget("wraplength")) or 0)


def test_a_note_wraps_at_its_container_s_width_never_its_own(root):
    frame = ttk.Frame(root)
    label = ttk.Label(frame, text="words " * 40)
    follow = widgets.wrap_to(label, frame, pad=16, floor=200)
    _wide(frame, 1600)
    assert _wrap(label) == 1584
    _wide(frame, 700)
    assert _wrap(label) == 684
    follow(100)                                     # never a sliver
    assert _wrap(label) == 200
    assert not label.bind("<Configure>")            # the label's own size is never read
    frame.destroy()


def test_a_container_laid_out_before_its_note_gives_its_width_all_the_same(root):
    """Tk tells no size to a frame placed before it is drawn: a card made again in a pane
    already dragged wide took no width from it, and its words stayed narrow."""
    frame = ttk.Frame(root)
    frame.winfo_width = lambda: 640                 # laid out already, no Configure to come
    label = ttk.Label(frame, text="words " * 40, wraplength=250)
    widgets.wrap_to(label, frame, pad=16, floor=200)
    root.update_idletasks()
    assert _wrap(label) == 624
    frame.destroy()


def test_a_window_s_note_follows_only_the_window_not_what_is_in_it(root):
    """A window's binding also hears its children's sizes: only its own counts."""
    win = tk.Toplevel(root)
    win.withdraw()
    label = ttk.Label(win, text="words " * 40)
    label.pack()
    widgets.wrap_to(label, win, pad=10, floor=100)
    _wide(win, 900)
    assert _wrap(label) == 890
    _wide(label, 300)                               # a child's size: nothing changes
    assert _wrap(label) == 890
    win.destroy()


def _labels(win) -> list:
    """The window's words, not its bold title line."""
    return [w for w in win.winfo_children() if isinstance(w, ttk.Label)
            and w is not getattr(win, "heading", None)]


def test_the_before_window_s_heading_and_note_take_its_whole_width(root):
    """The window as it was: its heading and the muted note under it stopped at about half."""
    before = SimpleNamespace(saved_at=1_790_000_000)
    live = SimpleNamespace(place=None, member=SimpleNamespace(save_name="First"))
    win = pages_other.BeforeWindow(root, {"what": "Renamed 'Swift' to 'Heron'"}, before, live,
                                   [], [])
    try:
        heading, note = _labels(win)
        tf = win.diffs.master                   # the list, as wide as the window less its edges
        _wide(tf, 1600)
        assert 1500 <= _wrap(heading) <= 1600 and 1500 <= _wrap(note) <= 1600
        _wide(tf, 500)
        assert 400 <= _wrap(heading) <= 500 and 400 <= _wrap(note) <= 500
    finally:
        win.destroy()


def _plan(where: Path):
    cands = (api.ThinCandidate(
        id="full-steam-20260101-120000", kind="full", created="2026-01-01 12:00",
        created_utc=1_767_268_800, label="", saves=(api.ThinSave(1, "First"),),
        bytes=1_000_000, reason="a newer one that week is kept"),)
    return api.ThinPlan(vault_root=where, now=datetime(2026, 11, 20), candidates=cands, kept=(),
                        entries=10, bytes=1_000_000, blocked=())


def test_the_thinning_window_s_words_take_its_width(root, tmp_path, monkeypatch):
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    win = thinning.ThinWindow(root, _plan(tmp_path))
    try:
        frame = win.split.master
        (heading,) = [w for w in frame.winfo_children() if isinstance(w, ttk.Label)
                      and w is not win.heading]
        _wide(win.split, 1600)
        assert 1500 <= _wrap(heading) <= 1600
        _wide(win.split, 500)
        assert 400 <= _wrap(heading) <= 500
    finally:
        win.destroy()


def test_the_raw_view_s_note_takes_the_width_beside_its_close_button(root):
    view = view_mod.RawView(root, {"Name": "Swift"}, rawview.names_of(None), "probe")
    try:
        foot = view.note.master
        close = next(w for w in foot.winfo_children() if isinstance(w, ttk.Button))
        _wide(foot, 1600)
        assert 1600 - 2 * close.winfo_reqwidth() <= _wrap(view.note) <= 1600 - close.winfo_reqwidth()
        _wide(foot, 600)
        assert _wrap(view.note) <= 600 - close.winfo_reqwidth()
    finally:
        view.win.destroy()


def _all(w):
    yield w
    for c in w.winfo_children():
        yield from _all(c)


def test_the_settings_page_s_notes_take_the_page_s_width(app):  # noqa: F811
    page = app.show("settings")
    page.on_snapshot(app.snapshot)
    notes = [w for w in _all(page) if isinstance(w, ttk.Label)
             and str(w.cget("style")) == "Muted.TLabel"]
    assert len(notes) == 5                  # the vault's too, and the page tips'
    _wide(page, 1600)
    assert all(1500 <= _wrap(n) <= 1600 for n in notes)
    _wide(page, 700)
    assert all(_wrap(n) <= 700 for n in notes)
    # the cache's line, beside its Clear button: wrapped short of it, so the button stays
    _wide(page, 700)
    assert 0 < _wrap(page.cache_note) <= 700 - page.clear_btn.winfo_reqwidth()


@pytest.mark.parametrize("key", ["outfits", "rewards"])
def test_a_page_s_note_under_its_list_wraps_at_the_page_s_width(app, key):  # noqa: F811
    """Long notes under a page's list: wrapped at the page's width, never cut off."""
    page = app.show(key)
    notes = [w for w in page.winfo_children() if isinstance(w, ttk.Label)
             and str(w.cget("style")) == "Muted.TLabel" and len(str(w.cget("text"))) > 80]
    assert notes
    _wide(page, 1600)
    assert all(1500 <= _wrap(n) <= 1600 for n in notes)
    _wide(page, 700)
    assert all(400 <= _wrap(n) <= 700 for n in notes)


def test_the_asset_card_s_words_follow_the_card_as_its_pane_is_dragged(app):  # noqa: F811
    """The card's words wrap at the card's width, as its name and facts already do (as
    on the Inventories card)."""
    page = app.show("assets")
    page.card(None, page.detail)
    (none,) = [w for w in page.detail.winfo_children() if isinstance(w, ttk.Label)]
    _wide(page.detail.ruler, 600)
    assert 550 <= _wrap(none) <= 600
    iid = next(i for i, c in page.rows.items() if c.asset.name == "Swift")
    page.tree.selection_set(iid)
    page._on_select()
    badge = [w for w in page.detail.winfo_children() if isinstance(w, ttk.Label)
             and int(str(w.cget("wraplength")) or 0)]
    assert badge
    _wide(page.detail.ruler, 600)
    assert all(550 <= _wrap(b) <= 600 for b in badge)
    _wide(page.detail.ruler, 300)
    assert all(250 <= _wrap(b) <= 300 for b in badge)
