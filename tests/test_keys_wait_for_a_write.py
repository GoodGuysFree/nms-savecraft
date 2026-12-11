"""While a change is written, or the start's look for a write that stopped part-way runs, the
window still takes keys and runs its timers. A read of the saves started then could hold a
save file open while the look replaces it (on Windows the replace then fails), so a read asked
meanwhile runs once, after it. The search key, Ctrl+Z, the text size keys and the check for
changed saves do nothing meanwhile (said in the status bar); the check looks again later.
Made-up saves in temp folders."""
from __future__ import annotations

import threading

import pytest

from nms_savecraft.gui import actions

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


@pytest.mark.parametrize("wait", [actions.busy, actions._looking])
def test_a_read_asked_meanwhile_starts_after_the_write_or_the_look(app, wait):
    first = app.snapshot
    asked = threading.Event()
    seen = {}

    def ask() -> None:
        app.reload()
        seen["loading"] = app._loading
        asked.set()

    def work():
        assert asked.wait(10)
        return "done"
    app.after(50, ask)                              # once the wait has begun
    assert wait(app, "Looking...", work) == "done"
    assert seen == {"loading": False}               # not while it ran
    assert pump(app, lambda: app.snapshot is not first)     # once, after it


@pytest.mark.parametrize("flag", ["working", "checking"])
def test_keys_and_the_change_check_wait_meanwhile(app, monkeypatch, flag):
    from nms_savecraft.gui import app as app_module
    boxes, reads = [], []
    monkeypatch.setattr(app_module.messagebox, "showinfo", lambda *a, **k: boxes.append(a))
    monkeypatch.setattr(app, "reload", lambda light=False: reads.append(light))
    app.show("rewards")
    zoom = app.zoom_percent
    app.search.delete(0, "end")
    app.search.insert(0, "oxygen")
    app._stamp = None                               # the saves changed on disk
    setattr(app, flag, True)
    try:
        app._global_search()
        assert app.undo_key() == "break"
        assert app.zoom(+1) == "break"
        app._check_changes()
        said = app.status_text.get()
    finally:
        setattr(app, flag, False)
    assert app.current == "rewards" and app.zoom_percent == zoom
    assert not boxes and not reads
    assert said                                     # why nothing happened
    app._check_changes()                            # looked at again later
    assert reads == [False]
