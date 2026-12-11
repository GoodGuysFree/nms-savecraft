"""One save picked for every page with a save box (a page follows the save picked elsewhere
rather than keep its own last one): Inventories, History, Outfits, Unlocks and Ship slots show
the save picked last on any of them, or on the Saves page, or by a jump that names a save; a page that
cannot show it keeps its own. Made-up saves (First in slot 1, Second in slot 2)."""
from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import replace

import pytest

from nms_savecraft import storage
from nms_savecraft.gui import loader

from .test_gui import app, close, open_app, world  # noqa: F401 - the fixtures


def _slot(place):
    return getattr(place, "slot", None)


def _second(app):
    return next(s.place for s in app.snapshot.live.saves if s.place.slot == 2)


def test_a_save_picked_on_one_page_is_shown_on_the_others(app):
    second = _second(app)
    outfits = app.show("outfits")
    at = next(i for i, s in enumerate(outfits.saves) if s.place == second)
    outfits.save_box.current(at)
    outfits.save_box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert app.picked_save() == second
    assert _slot(app.show("shipslots").chosen()) == 2
    assert _slot(app.show("rewards")._chosen()) == 2
    assert _slot(app.show("inventories").shown) == 2


def test_picking_on_the_ship_slots_page_and_inventories_counts_too(app):
    second = _second(app)
    slots = app.show("shipslots")
    at = next(i for i, s in enumerate(slots.saves) if s.place == second)
    slots.save_box.current(at)
    slots.save_box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert _slot(app.show("outfits").chosen()) == 2
    inv = app.show("inventories")
    first = next(k for k, s in inv.places.items() if s.place.slot == 1)
    inv.save.set(first)
    inv.box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert _slot(app.picked_save()) == 1
    assert _slot(app.show("shipslots").chosen()) == 1


def test_one_save_selected_on_the_saves_page_is_picked(app):
    second = _second(app)
    saves = app.show("saves")
    iid = next(i for i, row in saves.rows.items() if row.place == second)
    saves.tree.selection_set([iid])
    app.update()
    assert app.picked_save() == second
    assert _slot(app.show("outfits").chosen()) == 2


def test_a_jump_to_an_inventory_picks_its_save(app):
    second = _second(app)
    app.open_inventory(second, "base", "ship", 0)
    app.update()
    assert app.picked_save() == second
    assert _slot(app.show("outfits").chosen()) == 2


def test_a_page_that_cannot_show_the_save_keeps_its_own(app, monkeypatch):
    second = _second(app)
    rewards = app.show("rewards")
    kept = rewards._chosen()
    rewards.saves = [s for s in rewards.saves if s.place != second]   # as a non-Steam save
    app.pick_save(second)
    app.show("saves")
    app.show("rewards")
    assert rewards._chosen() == kept


def test_the_save_picked_is_kept_for_the_next_start(app, monkeypatch):
    from nms_savecraft import config
    second = _second(app)
    app.show("inventories")                 # it shows the first save
    app.show("saves")
    app.pick_save(second)                   # picked later, elsewhere
    kept = []
    monkeypatch.setattr(config, "save", kept.append)
    app._remember = True
    app._keep_place()
    assert kept[-1].inventory_save == storage.key_of(second)


def test_at_start_the_save_kept_is_the_one_picked(app):
    second = _second(app)
    app._picked_save = None
    app.settings = replace(app.settings, inventory_save=storage.key_of(second))
    assert app.picked_save() == second


# --- at start (a save shown on the first page is the one the next page shows): the first page is
# filled by the read that comes after it is shown

PAGES = ("shipslots", "outfits", "rewards", "history", "inventories")


def _shown(window, key):
    """The save the page ``key`` shows."""
    page = window.pages[key]
    if key == "rewards":
        return page._chosen()
    if key == "inventories":
        return page.shown
    if key == "history":
        s = page.places.get(page.save.get())
        return None if s is None else s.place
    return page.chosen()


@contextmanager
def _started(world, page: str, kept_slot: int | None):
    """A window started on ``page`` as the last close left it: the save of slot ``kept_slot``
    kept (None: no save kept)."""
    live, settings, cache = world
    kept = ""
    if kept_slot is not None:
        snap = loader.load(settings, cache, folders=[live], history=False)
        kept = storage.key_of(next(s.place for s in snap.live.saves if s.place.slot == kept_slot))
    window = open_app(settings=replace(settings, inventory_save=kept, page=page), folders=[live],
                      cache_dir=cache, history=False, watch=False)
    try:
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        assert window.snapshot is not None, window.status_text.get()
        window.update()
        yield window
    finally:
        close(window)


@pytest.mark.parametrize("first", PAGES)
def test_at_start_the_first_page_shows_the_save_kept_and_so_does_every_page_after_it(world,
                                                                                    first):
    with _started(world, first, kept_slot=2) as window:
        assert window.current == first
        assert _slot(_shown(window, first)) == 2
        for key in PAGES:
            window.show(key)
            assert _slot(_shown(window, key)) == 2, key


@pytest.mark.parametrize("first", PAGES)
def test_with_no_save_kept_the_one_the_first_page_shows_is_picked_and_kept(world, first,
                                                                           monkeypatch):
    from nms_savecraft import config
    with _started(world, first, kept_slot=None) as window:
        shown = _shown(window, first)
        assert shown is not None
        assert window.picked_save() == shown
        for key in PAGES:
            window.show(key)
            assert _shown(window, key) == shown, key
        kept = []
        monkeypatch.setattr(config, "save", kept.append)
        window._remember = True
        window._keep_place()
        assert kept[-1].inventory_save == storage.key_of(shown)


@pytest.mark.parametrize("key", ("shipslots", "outfits", "rewards", "history"))
def test_a_new_read_shows_the_save_picked_on_a_page_not_in_view_too(app, key):
    page = app.show(key)
    assert _slot(_shown(app, key)) == 1
    app.show("saves")
    app.pick_save(_second(app))
    page.on_snapshot(app.snapshot)
    if key == "history":
        page._refresh()                 # listed when next shown (it reads the vault)
    assert _slot(_shown(app, key)) == 2
