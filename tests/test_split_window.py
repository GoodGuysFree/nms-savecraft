"""The Split window: a slider and a linked box, from 1 to the amount less
one, an even split at first; and the Inventories page holds the split it says. The window is
never on the screen."""
from __future__ import annotations

from tkinter import ttk

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import pages_inventory

from .test_gui import app, editable, world  # noqa: F401 - the fixtures
from .test_gui_edge_cases import _hidden_toplevels


def _widgets(win, kind):
    found, out = [win], []
    while found:
        w = found.pop()
        found.extend(w.winfo_children())
        if isinstance(w, kind):
            out.append(w)
    return out


def _texts(win):
    return [str(w.cget("text")) for w in _widgets(win, ttk.Label)]


def _drive(app, monkeypatch, amount, steps):
    made = _hidden_toplevels(monkeypatch)
    seen = []

    def act():
        win = made[-1]
        (scale,) = _widgets(win, ttk.Scale)
        (box,) = _widgets(win, ttk.Spinbox)
        seen.append(sorted(t for t in _texts(win) if ":" in t))
        for kind, value in steps:
            if kind == "slide":
                scale.set(value)
                scale.event_generate("<Motion>")
                win.update()
                # ttk.Scale calls its command on a user drag; as a drag would
                str(scale.cget("command")) and win.tk.call(scale.cget("command"), value)
            else:
                box.delete(0, "end")
                box.insert(0, value)
            win.update()
            seen.append(sorted(t for t in _texts(win) if ":" in t))
        (ok,) = [b for b in _widgets(win, ttk.Button) if b.cget("text") == "Split"]
        ok.invoke()
        if win.winfo_exists():
            win.destroy()
    app.after(50, act)
    return pages_inventory.split_dialog(app, app, amount, "Oxygen"), seen


def test_it_starts_at_an_even_split(app, monkeypatch):
    keep, seen = _drive(app, monkeypatch, 250, [])
    assert keep == 125
    assert seen[0] == ["New stack: 125", "Stays in this slot: 125"]


def test_the_box_and_the_slider_follow_each_other(app, monkeypatch):
    keep, seen = _drive(app, monkeypatch, 100, [("type", "30"), ("slide", 90.4)])
    assert seen[1] == ["New stack: 30", "Stays in this slot: 70"]
    assert seen[2] == ["New stack: 10", "Stays in this slot: 90"]
    assert keep == 90


def test_the_new_stack_stays_within_one_and_the_amount_less_one(app, monkeypatch):
    keep, _seen = _drive(app, monkeypatch, 10, [("type", "10")])
    assert keep is None                     # refused in the window, then closed by the test


def test_the_page_holds_the_split_the_window_says(editable, monkeypatch):
    app = editable[0]
    page = app.show("inventories")
    app.update()
    c = page.container
    slot = next(s for s in c.slots if s.item and s.kind != "Technology"
                and isinstance(s.amount, int) and s.amount >= 2)
    if not ie.free_slots(c):
        from .test_add_item_context import _page
        page = _page(editable, tech=False)
        c = page.container
        slot = next(s for s in c.slots if s.item and s.kind != "Technology"
                    and isinstance(s.amount, int) and s.amount >= 2)
    monkeypatch.setattr(pages_inventory, "split_dialog", lambda *a, **k: 1)
    made = []
    monkeypatch.setattr(page, "_edit", lambda build, place=None, marks=(): made.append(build))
    page._split(slot)
    assert len(made) == 1
