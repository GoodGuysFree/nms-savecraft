"""Jumps, sorts and lined stacks: each a test that failed before its fix. Made-up saves."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

from nms_savecraft import goto, itemclip
from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import actions, itemactions, savelist

from .test_gog_saves import two, window  # noqa: F401 - the fixtures
from .test_gui import editable, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click, pages_inventory
from .test_inventory_paste import _ctrl_click, _key, _page, _ship, _stacks
from .test_items import slot
from .test_itemclip import SOURCE, _clip, _inv, _root, _where


def _keep(app):
    app.keep_settings = lambda s: setattr(app, "settings", s)


def _gog(app):
    return next(s.place for s in app.snapshot.live.saves if "[G" in app.snapshot.save_label(
        s.place, s.member.save_name))


# --- a jump into a save of a platform unticked found no save ------------------

def test_a_jump_into_an_unticked_platform_s_save_shows_it(window):
    _keep(window)
    page = window.show("inventories")
    window.update()
    page.filter.platforms["gog"].set(False)
    page.filter.changed()
    assert page.filter.hidden() == {"gog"}
    gog = _gog(window)
    window.open_inventory(gog, "base", "exosuit", None)
    window.update()
    page = window.pages["inventories"]
    assert page.container is not None and page._place() == gog
    assert page.filter.hidden() == set()                  # its platform ticked again, here
    slots = window.show("shipslots")
    window.update()
    slots.filter.platforms["gog"].set(False)
    slots.filter.changed()
    slots.show_ship(gog, 0)
    window.update()
    assert slots.chosen() == gog and slots.filter.hidden() == set()


# --- a "which save?" list's Sort by name; then: each page its own stored state
# --------------------------------------------------------------------------------------------

def test_a_picker_s_sort_by_name_leaves_each_page_s_own(window):
    _keep(window)
    page = window.show("inventories")
    window.update()
    assert not page.filter.by_name.get()
    actions._keep_sorted_by_name(window, True)
    window.update()
    assert not page.filter.by_name.get()
    assert window.settings.saves_by_name == "1"              # the pickers' own


# --- Alt held with fewer empty slots than stacks: all blue, then refused -------------

def test_too_few_empty_slots_are_shown_red():
    root = _root(SOURCE, _inv(slot("SODIUM", 5, 0), slot("SODIUM", 5, 1), slot("SODIUM", 5, 2),
                              width=5, height=1))
    ship = ie.inventory(root, _where(root, "ship"))
    cells = itemclip.preview(ship, (3, 0), _clip(root), None, empty_only=True)
    assert cells and all(why for _x, _y, why in cells), cells


# --- Alt pressed in another window, then Alt+Tab: the preview stayed ------------------

def test_focus_leaving_any_window_lets_alt_go(editable):
    import tkinter as tk
    app, _asked, _live = editable
    page = _page(app)
    page.key_shift(SimpleNamespace(widget=page.canvas), True)   # Shift, no longer Alt
    assert page._shift
    other = tk.Toplevel(app)
    try:
        entry = tk.Entry(other)
        entry.pack()
        app.update()
        entry.event_generate("<FocusOut>")
        app.update()
        assert not page._shift
    finally:
        other.destroy()


# --- an empty cell picked with the stacks copied was lined green --------------------

def test_only_the_stacks_copied_are_lined_green(editable):
    app, _asked, _live = editable
    page = _page(app)
    a = _stacks(page)[0]
    empty = next(c for c in page.container.valid if c not in set(_stacks(page)))
    _click(page, *a)
    _ctrl_click(page, *empty)
    page.key_copy(_key(page))
    page.draw()
    lined = {t for i in page.canvas.find_withtag("clip_source")
             for t in page.canvas.gettags(i) if t.startswith("lining")}
    assert lined == {f"lining{a[0]}_{a[1]}"}, lined


# --- the cell picked lost its box when the outlines lined other cells -----------------

def test_the_cell_picked_keeps_its_box_unless_it_is_lined(editable):
    app, _asked, _live = editable
    page = _page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    taken = _stacks(page)[0]
    _click(page, *taken)                     # on a stack: Shift+V would start past it
    page.key_shift(SimpleNamespace(widget=page.canvas), True)
    lined = {t for tag in ("paste_ok", "paste_bad") for i in page.canvas.find_withtag(tag)
             for t in page.canvas.gettags(i) if t.startswith("lining")}
    if f"lining{taken[0]}_{taken[1]}" not in lined:
        assert page.canvas.find_withtag("picked"), "the cell picked has no mark at all"
    page.key_shift(SimpleNamespace(widget=page.canvas), False)


# --- a space base in a station's system garbled the sentence ------------------------

def test_a_station_sentence_names_the_station_alone():
    player = {"context": "base", "galaxy": 0, "system": [-5, 3, 100, 0x12], "planet": 0,
              "state": "InStation",
              "there": [[["a"], "the base 'Orbit'"], [["b"], "the saved location 'Hub'"]]}
    assert goto.where_sentence(player, "M  [S1]", "Euclid").startswith(
        "Save 'M [S1]' is on 'Hub' station in Euclid: ")
    alone = dict(player, there=[[["a"], "the base 'Orbit'"]])
    assert goto.where_sentence(alone, "M  [S1]", "Euclid").startswith(
        "Save 'M [S1]' is in a space station in Euclid: ")


# --- the sentence lost which part of the save the player is in ----------------------

def test_a_save_in_its_expedition_says_so(editable):
    app, _asked, _live = editable
    page = app.show("assets")
    app.update()
    c = next(c for c in app.snapshot.index.copies if c.load != "other")
    player = {"context": "expedition", "galaxy": 0, "system": [1, 2, 3, 4], "planet": 0,
              "state": "InNexus", "there": []}
    page.facts_of = lambda _c: SimpleNamespace(player=player)
    page._show_where(c)
    assert "Expedition" in page.where_text(), page.where_text()


# --- Every copy on Ship slots went to the main game's cards for an expedition copy ----

def test_an_expedition_copy_is_shown_on_assets(editable, monkeypatch):
    app, _asked, _live = editable
    c = next(c for c in app.snapshot.index.copies if c.asset.kind == "ship" and c.load != "other")
    exp = dataclasses.replace(c, asset=dataclasses.replace(c.asset, context="expedition"))
    shown = []
    real = app.show
    monkeypatch.setattr(app, "show", lambda name, *a, **k: shown.append(name) or real(name, *a,
                                                                                     **k))
    itemactions.show_there(app, exp, "shipslots")
    assert shown and shown[-1] == "assets", shown


# --- a beacon of the slot's other save: an empty group under Go there ---------------

def test_no_empty_group_of_actions(editable):
    from nms_savecraft.assets import Copy
    app, _asked, _live = editable
    page = app.show("assets")
    c = next(c for c in app.snapshot.index.copies if c.load != "other")
    beacon = dataclasses.replace(c, load="other", asset=dataclasses.replace(
        c.asset, kind="beacon", model="^BUILDBEACON"))
    assert isinstance(beacon, Copy)
    assert all(g for g in page.actions_of(beacon)), page.actions_of(beacon)


# --- Height unset: rows on the screen counted as out of sight -----------------------

def test_rows_are_counted_as_the_grid_draws_them(editable, monkeypatch):
    app, _asked, _live = editable
    page = _page(app)
    page.container = dataclasses.replace(page.container, height=None, valid=tuple(
        (x, y) for y in range(3) for x in range(5)))      # three rows open, Height unset
    moves = []
    monkeypatch.setattr(page.canvas, "yview", lambda *a: (0.0, 1.0) if not a else None)
    monkeypatch.setattr(page.canvas, "yview_moveto", moves.append)
    rows = page._shape(page.container)[1]
    page._reveal([rows - 1])
    assert moves == [], moves


# --- sorting by name and a held key ---------------------------------------------------------

def test_an_unnamed_save_sorts_by_the_name_shown():
    """An unnamed save sorted by name once came before "All Parts Building": its name is
    empty. It sorts as shown, "unnamed save"."""
    from pathlib import Path

    from nms_savecraft.saveindex import Place

    def save(name, slot):
        return SimpleNamespace(place=Place(Path("x/st_1"), "steam", slot, "A"),
                               member=SimpleNamespace(save_name=name))
    names = [s.member.save_name for s in sorted(
        [save("", 1), save("Zeta", 2), save("All Parts Building", 3)],
        key=lambda s: savelist.name_of(s).casefold())]
    assert names == ["All Parts Building", "", "Zeta"]


def test_shift_lets_go_when_windows_says_it_is_up(editable, monkeypatch):
    """Alt once acted like a toggle instead of acting only while held: Windows can swallow
    Alt's release (its menu mode), so the key is watched while it is held; Shift, which took
    Alt's place, is watched the same."""
    app, _asked, _live = editable
    page = _page(app)
    held = {"down": True}
    monkeypatch.setattr(pages_inventory, "_shift_held", lambda: held["down"])
    page.key_shift(SimpleNamespace(widget=page.canvas), True)
    page._watch_shift()
    assert page._shift                                  # still held
    held["down"] = False                                # let go, no release event seen
    page._watch_shift()
    assert not page._shift
