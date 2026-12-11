"""Show on Ship slots, kept ticks and the pickers' sort: each fault proven by a test that failed
before its fix, kept as its test. Made-up saves."""
from __future__ import annotations

import dataclasses
import json

from nms_savecraft import history, present
from nms_savecraft.gui import actions, itemactions, savelist

from .test_copies import root_of
from .test_gog_saves import two, window  # noqa: F401 - the fixtures

GOG_SHIPS = {"Home", "Kite"}


def _keep(app):
    app.keep_settings = lambda s: setattr(app, "settings", s)


def _place(app, platform):
    return next(s.place for s in app.snapshot.live.saves
                if present.platform_key(s.place) == platform)


def _ship_slots_on_steam_gog_unticked(app):
    """Ship slots showing the Steam save, read, with GOG unticked there; another page shown."""
    _keep(app)
    steam = _place(app, "steam")
    app.pick_save(steam)
    slots = app.show("shipslots")
    app.update()
    assert slots._read_for == (steam, 0)
    slots.filter.platforms["gog"].set(False)
    slots.filter.changed()
    app.show("inventories")
    app.update()
    return slots


def _names(slots):
    return {c.asset.name for c in slots.slots.cards if c.asset is not None}


# --- a jump into a save of a platform Ship slots hides showed the other save ---------------

def test_show_on_ship_slots_reads_the_save_it_reveals(window):
    slots = _ship_slots_on_steam_gog_unticked(window)
    gog = _place(window, "gog")
    copy = next(c for c in window.snapshot.index.copies
                if c.place == gog and c.asset.kind == "ship" and c.load != "other")
    itemactions.show_on_ship_slots(window, copy)
    window.update()
    assert slots.chosen() == gog and slots.filter.hidden() == set()
    assert slots._read_for == (gog, 0)              # its cards, not the Steam save's
    assert _names(slots) <= GOG_SHIPS and _names(slots)


def test_show_me_a_vault_version_of_a_save_it_reveals(window, two, monkeypatch):
    _steam_dir, gog_dir, _vault = two
    slots = _ship_slots_on_steam_gog_unticked(window)
    gog = _place(window, "gog")
    v = history.Version(vid="ab" * 32, saved_at=1_790_000_000, play_time=60, name="On GOG",
                        entry="e", data="d", size=0)
    monkeypatch.setattr(slots, "_versions_of", lambda s: [v] if s.place == gog else [])
    monkeypatch.setattr(history, "read_root", lambda version, vault_root=None: root_of(gog_dir, 1))
    window.step()                                   # as App.show_clip_origin goes there
    window.pick_save(gog)
    window.show("shipslots", record=False).show_origin(gog, v.vid, 0, None)
    window.update()
    assert slots._read_for == (gog, 1) and slots._shown_vid == v.vid
    assert _names(slots) <= GOG_SHIPS and _names(slots)


# --- ticks kept in a shape the page never writes stopped the window opening --------

def test_kept_ticks_of_another_shape_are_left_out(window):
    for held in ({"hidden": 1}, {"hidden": True}, {"hidden": "xbox", "by_name": "no"},
                 {"by_name": 1}):
        window.settings = dataclasses.replace(window.settings,
                                              save_lists=json.dumps({"inventories": held}))
        f = savelist.SaveFilter(window, "inventories", lambda: None)
        assert f.hidden() == set(), held
        assert f.by_name.get() is False, held
    window.settings = dataclasses.replace(window.settings, save_lists=json.dumps(
        {"inventories": {"hidden": ["xbox"], "by_name": True}}))
    f = savelist.SaveFilter(window, "inventories", lambda: None)
    assert f.hidden() == {"xbox"} and f.by_name.get() is True


# --- the pickers' Sort by name still set Inventories' at each start -------------------------

def test_inventories_keeps_the_sort_it_started_with(window):
    _keep(window)
    window.settings = dataclasses.replace(window.settings, saves_by_name="1", save_lists="")

    def start():
        return savelist.SaveFilter(window, "inventories", lambda: None,
                                   by_name_at_first=actions._sorted_by_name(window))
    assert start().by_name.get()                    # by name at first, as the pickers were
    actions._keep_sorted_by_name(window, False)     # then a "which save?" list unticked it
    assert start().by_name.get()                    # the next start: Inventories' own still
