"""Something shows that Savecraft is working: Apply All Changes takes a few seconds, and
nothing used to show that anything was happening.

While a change is planned and written, the window shows the hourglass and takes no clicks (Tk's
busy window; the window keeps painting); while the saves are read again, the pointer is the
arrow with the hourglass and the window still answers. Either way a moving bar sits by the
status bar's words. On the Assets and Inventories pages (app.BLOCKING_PAGES) the window takes
no clicks either way and a box in its middle says what goes on, with a moving bar, instead.
Made-up saves; no real dialog."""
from __future__ import annotations

import sys

from nms_save_vault.core import testing

from nms_savecraft.gui import actions, waiting
from nms_savecraft.gui import app as app_module

from .test_gui import app, applied, editable, pump, world  # noqa: F401 - the fixtures


#: The pointer while work goes on away from the window: Windows' "app starting"; Tk has none
#: elsewhere, where the watch is shown (waiting.STARTING, waiting.WAIT).
BUSY = waiting.STARTING if sys.platform == "win32" else waiting.WAIT


def _held(app) -> bool:
    return bool(int(app.tk.call("tk", "busy", "status", app._w)))


def _shown(app) -> dict:
    return {"held": _held(app), "bar": bool(app.working_bar.winfo_manager()),
            "cursor": str(app.cget("cursor"))}


def _box(app) -> bool:
    return app._work_box is not None and bool(app._work_box.winfo_manager())


def _elsewhere(app) -> None:
    """A page that is not a blocking one: the bar by the status bar's words."""
    app.show("items")
    app.update()


def test_a_change_being_written_shows_the_hourglass_and_the_moving_bar(app):
    _elsewhere(app)
    seen = []
    app.after(30, lambda: seen.append(_shown(app)))

    def work():
        import time
        time.sleep(0.3)                 # the write, off the window's thread
        return "done"
    assert actions.busy(app, "Writing the saves...", work) == "done"
    assert seen and seen[0]["held"] and seen[0]["bar"]
    app.update()
    assert _shown(app) == {"held": False, "bar": False, "cursor": ""}


def test_reading_the_saves_again_shows_it_but_the_window_still_answers(app):
    _elsewhere(app)
    seen = []

    def sample():
        if app._loading:
            seen.append(_shown(app))
        if app._loading or not seen:
            app.after(20, sample)
    app.reload()
    sample()
    assert pump(app, lambda: not app._loading and seen)
    app.update()
    assert seen[0] == {"held": False, "bar": True, "cursor": BUSY}
    assert pump(app, lambda: _shown(app) == {"held": False, "bar": False, "cursor": ""})


def test_apply_all_changes_shows_it_from_the_press_to_the_end(editable, monkeypatch):
    """The case met: Apply All Changes, seconds with nothing shown."""
    app, _asked, _live = editable
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)
    actions.rename_asset(app, copy)
    seen = []

    def sample():
        if app.working:
            seen.append(_shown(app))
        app.after(10, sample)
    sample()
    with testing.game_closed():
        applied(app)
    assert app.current in app_module.BLOCKING_PAGES
    assert seen and all(s["held"] and not s["bar"] for s in seen)


def test_on_a_blocking_page_work_holds_the_window_behind_a_box(app):
    """Assets and Inventories: no click goes through while Savecraft works, and once it has
    gone on a moment a box says what it does, with a moving bar; none for quick work."""
    for key in sorted(app_module.BLOCKING_PAGES):
        app.show(key)
        app.update()
        seen = []

        def sample(seen=seen):
            seen.append({**_shown(app), "box": _box(app),
                         "words": app.status_text.get()})
        app.after(60, sample)
        app.after(int((app_module.OVERLAY_AFTER_S + 0.35) * 1000), sample)

        def work():
            import time
            time.sleep(app_module.OVERLAY_AFTER_S + 0.6)
            return "done"
        assert actions.busy(app, "Making the change...", work) == "done"
        early, late = seen[0], seen[-1]
        assert early["held"] and not early["bar"] and not early["box"]
        assert late["held"] and late["box"] and not late["bar"]
        assert late["words"] == "Making the change..."
        app.update()
        assert not _held(app) and not _box(app) and not app.working_bar.winfo_manager()


def test_quick_work_on_a_blocking_page_shows_no_box(app):
    app.show("assets")
    app.update()
    seen = []
    app.after(20, lambda: seen.append(_box(app)))
    assert actions.busy(app, "Making the change...", lambda: "done") in ("done",)
    app.update()
    assert not any(seen) and not _box(app)


def test_history_reading_what_changed_shows_it_too(app, tmp_path, monkeypatch):
    """A compare's What changed is read away from the window, seconds for a large save."""
    import threading

    from nms_savecraft import history

    from .test_history_page import _two_versions
    release = threading.Event()
    real = history.read_root

    def slow(version, **kw):
        release.wait(10)
        return real(version, **kw)
    monkeypatch.setattr(history, "read_root", slow)
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now", "v0"])
    app.update()
    try:
        assert page.what_pending is not None
        app.indicate()
        assert _shown(app) == {"held": False, "bar": True, "cursor": BUSY}
    finally:
        release.set()
    assert pump(app, lambda: page.what_pending is None)
    app.indicate()
    assert _shown(app)["bar"] is False


def test_the_hand_over_what_can_be_clicked_and_the_arrow_over_what_cannot(app):
    from tkinter import ttk
    from nms_savecraft.gui import widgets
    page = app.pages["inventories"] if "inventories" in app.pages else app.page("inventories")
    on, off = ttk.Button(page, text="on"), ttk.Button(page, text="off")
    off.state(["disabled"])
    elsewhere = ttk.Button(app.page("items"), text="elsewhere")
    for b in (on, off, elsewhere):
        b.event_generate("<Enter>")
    assert str(on.cget("cursor")) == widgets.HAND
    assert str(off.cget("cursor")) == ""
    assert str(elsewhere.cget("cursor")) == ""
    on.state(["disabled"])
    on.event_generate("<Motion>")
    assert str(on.cget("cursor")) == ""


def test_clear_sort_is_on_only_while_something_is_sorted(app):
    from tkinter import ttk
    page = app.page("assets")
    button = next(b for b, p in app._sort_buttons if p is page)
    tree = next(w for w in _all(page) if isinstance(w, ttk.Treeview)
                and getattr(w, "sorter", None) is not None and w["columns"])
    tree.sorter.clear()
    app.sorts_changed()
    assert button.instate(["disabled"])
    tree.sorter.by(tree["columns"][0])
    assert not button.instate(["disabled"])
    app.clear_sort()
    assert button.instate(["disabled"])


def _all(w):
    found = [w]
    while found:
        x = found.pop()
        yield x
        found.extend(x.winfo_children())


def test_on_a_blocking_page_the_window_grabs_while_work_goes_on(app):
    """A Mac tester (Tk 8.6) still picked other slots behind the box: Tk's busy window alone
    let the clicks through. While the work goes on the window's grab holds every click of
    Savecraft's windows; the keys are left to the busy window's guard (_keys_aside), the
    focus never on the grab's frame. (Tk's ``event generate``
    goes round a grab, so whether a real click is held is the tester's to see: here only
    that the grab is taken, given back, and clicks arrive again.)"""
    from tkinter import ttk
    app.deiconify()                         # a grab needs a window that shows
    app.show("inventories")
    app.update()
    page = app.pages["inventories"]
    target = ttk.Label(page, text="a slot")
    target.pack()
    app.update()
    got = []
    target.bind("<ButtonPress-1>", lambda e: got.append("click"))
    target.focus_force()
    app.update()
    during = []
    app.after(40, lambda: during.append((str(app.grab_current() or ""),
                                         str(app.tk.call("focus", "-lastfor", app._w)))))

    def work():
        import time
        time.sleep(0.4)
        return "done"
    assert actions.busy(app, "Making the change...", work) == "done"
    app.update()
    assert during and during[0][0] == str(app._grabber)
    assert during[0][1] != str(app._grabber)
    assert app.grab_current() is None
    target.event_generate("<ButtonPress-1>", x=2, y=2)
    app.update()
    assert got == ["click"]


def test_a_hidden_window_takes_no_grab_and_its_clicks_still_arrive(app):
    """Tk, grabbing inside a window that does not show, drops its clicks after the release:
    no grab then (nothing could be clicked anyway)."""
    from tkinter import ttk
    app.withdraw()
    app.show("inventories")
    app.update()
    target = ttk.Label(app.pages["inventories"], text="a slot")
    target.pack()
    app.update()
    got = []
    target.bind("<ButtonPress-1>", lambda e: got.append("click"))
    during = []
    app.after(40, lambda: during.append(app.grab_current()))
    assert actions.busy(app, "Making the change...", lambda: __import__("time").sleep(0.3)) is None
    app.update()
    assert during == [None]
    target.event_generate("<ButtonPress-1>", x=2, y=2)
    app.update()
    assert got == ["click"]


def test_a_dialog_s_grab_is_never_taken(app):
    from nms_savecraft.gui import widgets
    app.show("inventories")
    app.update()
    dialog = widgets.tk.Toplevel(app)
    try:
        dialog.update_idletasks()
        dialog.grab_set()
        assert actions.busy(app, "Making the change...", lambda: "done") == "done"
        assert str(app.grab_current()) == str(dialog)
    finally:
        dialog.destroy()
