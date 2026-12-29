"""Work away from the window whose result changes what it shows: the arrow with the hourglass
(and the moving bar) while it runs (before, the Ship
slots check and pictures, the Outfits pictures, Check now and finishing an interrupted
thinning showed nothing). Made-up saves; no real dialog."""
from __future__ import annotations

import threading
import time

from nms_savecraft.gui import pages_outfits, pages_shipslots, thinning, updating

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


def _shown(app) -> str:
    """The pointer over the window: the busy window's while it is held (as it is now while
    Savecraft works, on every page), the window's own otherwise."""
    app.indicate()
    if int(app.tk.call("tk", "busy", "status", app._w)):
        return str(app.tk.call("tk", "busy", "cget", app._w, "-cursor"))
    return str(app.cget("cursor"))


def test_check_now_shows_it_until_the_answer(app, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(updating.updates, "check", lambda *a, **k: gate.wait(5) and None)
    answered = []
    monkeypatch.setattr(updating, "done", lambda app_, outcome, quiet: answered.append(quiet))
    updating.check(app, quiet=False)
    try:
        assert _shown(app) in ("starting", "watch")
    finally:
        gate.set()
    assert pump(app, lambda: answered == [False])
    assert _shown(app) == ""


def test_a_quiet_check_at_start_shows_nothing(app, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(updating.updates, "check", lambda *a, **k: gate.wait(5) and None)
    answered = []
    monkeypatch.setattr(updating, "done", lambda app_, outcome, quiet: answered.append(quiet))
    updating.check(app, quiet=True)
    try:
        assert _shown(app) == ""
    finally:
        gate.set()
    assert pump(app, lambda: answered == [True])


def test_finishing_an_interrupted_thinning_shows_it(app, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(thinning.api, "finish_thinning", lambda root: gate.wait(5) and None)
    thinning.finish_at_start(app)
    try:
        assert _shown(app) in ("starting", "watch")
    finally:
        gate.set()
    assert pump(app, lambda: _shown(app) == "")


def test_ship_slots_shows_it_while_it_checks_or_draws_and_is_shown(app):
    page = app.show("shipslots")
    app.update()
    assert pump(app, lambda: not page._scanning and not getattr(page, "_drawing", False))
    assert page.reading() is False              # its own check and pictures done
    page._scanning = True
    try:
        assert page.reading() is True
        app.show("assets")
        assert page.reading() is False          # another page shown: not its work to show
    finally:
        page._scanning = False
    app.show("shipslots")
    assert pump(app, lambda: not page._scanning and not getattr(page, "_drawing", False))
    page._drawing = True
    assert page.reading() is True
    page._drawing = False
    assert page.reading() is False


def test_outfits_shows_it_while_pictures_are_left_to_draw(app, monkeypatch):
    monkeypatch.setattr(pages_outfits.pictures, "outfit_picture",
                        lambda data, outfit: time.sleep(0.01) or None)
    page = app.show("outfits")
    app.update()
    if not page.found:
        page._left = 2
        assert page.reading() is True
        page._left = 0
    assert pump(app, lambda: not page.reading())
    assert pages_shipslots.ShipSlotsPage.reading is not None
