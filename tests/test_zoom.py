"""Text size: Ctrl and + makes every text larger, Ctrl and - smaller, Ctrl
and 0 as it was; table rows grow with it; the size is kept for the next start. Made-up saves;
no real dialog opens."""
from __future__ import annotations

from tkinter import font as tkfont
from tkinter import ttk

from nms_savecraft import config

from .test_gui import app, world  # noqa: F401 - the fixtures


def _size(name):
    return abs(tkfont.nametofont(name).cget("size"))


def test_ctrl_plus_minus_and_zero_size_every_text_and_the_rows(app):
    base, title = _size("TkDefaultFont"), abs(app.f["title"].cget("size"))
    rows = int(ttk.Style(app).lookup("Treeview", "rowheight"))
    app.zoom(+1)
    app.zoom(+1)
    assert _size("TkDefaultFont") > base and abs(app.f["title"].cget("size")) > title
    assert _size("TkHeadingFont") >= _size("TkDefaultFont") - 2
    assert int(ttk.Style(app).lookup("Treeview", "rowheight")) > rows
    assert "120%" in app.status_text.get()
    app.zoom(0)
    assert _size("TkDefaultFont") == base and abs(app.f["title"].cget("size")) == title
    assert int(ttk.Style(app).lookup("Treeview", "rowheight")) == rows
    for _ in range(20):
        app.zoom(-1)
    assert _size("TkDefaultFont") >= 6                 # never too small to read, never gone
    app.zoom(0)


def test_the_keys_are_bound_and_the_size_is_kept_for_the_next_start(app, monkeypatch):
    for key in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>", "<Control-minus>",
                "<Control-KP_Subtract>", "<Control-Key-0>"):
        assert app.bind_all(key), key
    app.zoom(+1)
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert kept and kept[-1].zoom == "110"
    app.zoom(0)
