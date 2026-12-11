"""Ship slots pictures while the saves are read again (on the first start after
an update, every save was read again in the background, 82 s; the page took "4 or 5 seconds per
ship", then "stopped in the middle": 5 of 12 pictures drawn, the rest never).

- A refill while pictures are drawn (the background read landing) stopped the drawing, and the
  cards that showed the same were kept as they were, without their pictures, for good.
- The background read shared one Python with the pictures: each took 0.2-0.6 s alone and
  2.5-4 s beside it. The background read now steps aside while pictures are drawn."""
from __future__ import annotations

import threading
import time

from nms_savecraft.gui import loader, waiting

from .test_shipslots_page import _drawn, _page, _tiny_png, window  # noqa: F401 - the fixture
from .test_gui import pump


def _rooms(page) -> dict:
    """Each card that has a ship: the label its picture goes in."""
    return {slot: page.cards[slot].winfo_children()[1].winfo_children()[0]
            for slot, card in enumerate(page.slots.cards) if card.asset is not None}


def test_a_refill_while_pictures_are_drawn_still_draws_every_picture(window, monkeypatch):
    page = _page(window)

    def slow(what, item, *_):
        time.sleep(0.15)
        return _tiny_png()
    monkeypatch.setattr(page, "_picture", slow)
    page._card_sigs.clear()                          # every card made again, nothing kept
    page._by_sig.clear()
    folder = page._picture_dir()
    for f in folder.glob("*.png") if folder else ():
        f.unlink()
    page.read()                                      # the drawing begins
    assert page._drawing
    page.read()                                      # the background read lands: a refill
    _drawn(page, window)
    pump(window, lambda: not page._drawing, seconds=20)
    rooms = _rooms(page)
    assert rooms
    assert all(str(room.cget("image")) for room in rooms.values()), \
        [slot for slot, room in rooms.items() if not str(room.cget("image"))]


def test_background_work_waits_while_it_is_held():
    quiet = waiting.Quiet()
    times = []

    def background():
        quiet.wait()
        times.append(time.monotonic())
    with quiet.held():
        began = time.monotonic()
        t = threading.Thread(target=background)
        t.start()
        time.sleep(0.4)
    t.join(5)
    assert times and times[0] - began >= 0.35
    began = time.monotonic()
    quiet.wait()                                     # nothing holds it: at once
    assert time.monotonic() - began < 0.1


def test_a_stuck_hold_never_stops_background_work_for_good():
    quiet = waiting.Quiet()
    with quiet.held():
        began = time.monotonic()
        quiet.wait(most=0.3)
        assert 0.25 <= time.monotonic() - began < 2


def test_pictures_being_drawn_hold_the_background_read(window, monkeypatch):
    page = _page(window)
    held = []
    monkeypatch.setattr(page, "_picture", lambda what, item, *_: held.append(
        window.quiet.holding()) or _tiny_png())
    page._card_sigs.clear()
    page._by_sig.clear()
    folder = page._picture_dir()
    for f in folder.glob("*.png") if folder else ():
        f.unlink()
    page.read()
    _drawn(page, window)
    pump(window, lambda: not page._drawing, seconds=20)
    assert held and all(held)
    assert not window.quiet.holding()                # let go once every picture is drawn


def test_work_the_user_waits_for_holds_the_background_read(window):
    """A change made, a save read for a page, Apply: what the user waits for comes first."""
    from nms_savecraft.gui import actions
    assert actions.busy(window, "Working...", window.quiet.holding) is True
    assert not window.quiet.holding()


def _reads(window, monkeypatch) -> list:
    """Each read's first progress report: when it came."""
    said = []
    snap = window.snapshot

    def load(*a, progress=None, **k):
        progress("reading the vault's history: 1 of 1 versions")
        said.append(time.monotonic())
        return snap
    monkeypatch.setattr(loader, "load", load)
    return said


def test_the_full_read_in_the_background_waits_for_the_pictures(window, monkeypatch):
    said = _reads(window, monkeypatch)
    with window.quiet.held():
        began = time.monotonic()
        window.reload()
        pump(window, lambda: False, seconds=0.5)
    assert pump(window, lambda: said and not window._loading, seconds=10)
    assert said[0] - began >= 0.4


def test_a_read_the_user_waits_for_never_waits_for_pictures(window, monkeypatch):
    """A light read follows a change the user just made (a drag): it is what they wait for."""
    said = _reads(window, monkeypatch)
    with window.quiet.held():
        began = time.monotonic()
        window.reload(light=True)
        assert pump(window, lambda: bool(said), seconds=5)
    assert said[0] - began < 0.4
