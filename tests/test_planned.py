"""The Changelog page's Planned Features: a window listing what is planned, one short line
each, closed by Close, Enter or Escape. Made-up saves."""
from __future__ import annotations

import tkinter as tk

from nms_savecraft import planned
from nms_savecraft.gui import pages_changelog

from .test_gui import app, fire, world  # noqa: F401 - the fixtures


def _planned_windows(app):
    return [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)
            and w.title() == "NMS Savecraft - Planned Features"]


def test_the_list_is_short_lines():
    assert planned.PLANNED and len(set(planned.PLANNED)) == len(planned.PLANNED)
    assert all(isinstance(line, str) and 0 < len(line) <= 60 for line in planned.PLANNED)


def test_the_button_opens_every_bullet_and_closes(app):  # noqa: F811
    page = app.show("changelog")
    assert page.planned_btn.cget("text") == "Planned Features"
    page.planned_btn.invoke()
    (win,) = _planned_windows(app)
    try:
        assert win.heading.cget("text") == "Planned Features"
        shown = win.words.get("1.0", "end-1c").splitlines()
        assert [line.lstrip("• ").strip() for line in shown] == list(planned.PLANNED)
        assert str(win.words.cget("state")) == "disabled"       # read only, still selectable
        fire(win, "<Escape>")
        assert not _planned_windows(app)
        page.planned_btn.invoke()
        (again,) = _planned_windows(app)
        again.close.invoke()
        assert not _planned_windows(app)
    finally:
        for w in _planned_windows(app):
            w.destroy()


def test_enter_closes_it_too(app):  # noqa: F811
    win = pages_changelog.planned_window(app)
    fire(win, "<Return>")
    assert not win.winfo_exists()


def test_the_button_sits_bottom_left_below_the_text(app):  # noqa: F811
    page = app.show("changelog")
    app.update()
    btn, text = page.planned_btn, page.text
    assert btn.winfo_rooty() >= text.winfo_rooty() + text.winfo_height()
    assert abs(btn.winfo_rootx() - page.winfo_rootx()) <= 2
