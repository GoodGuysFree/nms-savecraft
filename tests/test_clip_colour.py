"""The clipboard line's colour: green when what is selected on the page shown can take what the
clipboard holds, red (why on the mouse) when it cannot, as it was with no clip or nothing
selected to paste into. Each page answers ``paste_check(clip)`` from what it holds. Made-up
saves in temp folders; no real dialog opens."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import clipboard, config
from nms_savecraft.gui import actions, app as app_module, theme

from .test_assets_several import SAVES, _root, _select
from .test_assets_several import _key as _tree_key
from .test_assets_several import _page as _assets_page
from .test_gamedata import build_root
from .test_gui import close, editable, open_app, pump, world  # noqa: F401 - the fixtures
from .test_inventory_grid import _click
from .test_inventory_paste import _ctrl_click, _key, _ship, _stacks
from .test_inventory_paste import _page as _inventories_page
from .test_shipslots_page import _page as _slots_page
from .test_shipslots_page import window  # noqa: F401 - the fixture


def _light(w):
    w.update()                  # the selection event, then the check once the window is idle
    return w.clip_light


def _style(w):
    return str(w.clip_label.cget("style"))


# --- the rule ---------------------------------------------------------------------------------

def test_no_clip_or_nothing_to_paste_into_is_neutral():
    clip = clipboard.Clip("ship", b"", "x", "S1", base_version=1)
    assert clipboard.light(None, "") == (clipboard.NEUTRAL, "")
    assert clipboard.light(clip, None) == (clipboard.NEUTRAL, "")


def test_the_page_s_reason_then_the_clip_s_own_then_the_game_running():
    clip = clipboard.Clip("ship", b"", "x", "S1", base_version=1)
    asked = []
    assert clipboard.light(clip, "no empty slot", lambda: asked.append(1)) == (
        clipboard.REFUSED, "no empty slot")
    assert not asked                            # the clip's own asked only when it matters
    assert clipboard.light(clip, "", lambda: "too old") == (clipboard.REFUSED, "too old")
    assert clipboard.light(clip, "", read_only=True)[0] == clipboard.REFUSED
    assert clipboard.light(clip, "") == (clipboard.FITS, "")


def test_the_clip_s_own_refusal_is_worked_out_once_per_clip(tmp_path):
    board, calls = clipboard.Clipboard(), []

    def root():
        calls.append(1)
        return None                             # no game data: refused
    board.copy(clipboard.Clip("ship", b"", "x", "S1", base_version=4222))
    assert board.fit_why(root) == config.NO_GAME_DATA
    assert board.fit_why(root) == config.NO_GAME_DATA
    assert len(calls) == 1
    board.copy(clipboard.Clip("ship", b"", "y", "S1", base_version=4222))
    board.fit_why(root)
    assert len(calls) == 2
    board.copy(clipboard.assets_clip([], [], []))
    assert board.fit_why(root) is None and len(calls) == 2


def test_the_words_on_the_mouse():
    assert app_module.clip_tip(clipboard.NEUTRAL, "") == ""
    assert app_module.clip_tip(clipboard.FITS, "") == \
        "What is selected takes it, as far as Savecraft can tell before the paste."
    assert app_module.clip_tip(clipboard.REFUSED, "no empty slot") == \
        "Not pasted here: no empty slot."
    said = "Close No Man's Sky to change anything."
    assert app_module.clip_tip(clipboard.REFUSED, said) == said


@pytest.mark.parametrize("look", ["light", "dark"])
def test_both_colours_read_on_the_status_line(look):
    p = theme.PALETTES[look]
    for key in ("status_ok", "status_bad"):
        assert theme.contrast(p[key], p["status_bg"]) >= 4.5, (look, key)


# --- Ship slots -------------------------------------------------------------------------------

def test_ship_slots_green_on_an_empty_slot_red_on_a_ship_neutral_elsewhere(window):
    page = _slots_page(window)
    assert _light(window)[0] == clipboard.NEUTRAL and _style(window) == "Status.TLabel"
    page.select(3)
    assert page.copy_selected() is not None
    assert _light(window)[0] == clipboard.REFUSED       # slot 4 holds that ship
    assert _light(window)[1] == "only into an empty slot" and _style(window) == \
        "ClipBad.Status.TLabel"
    assert "only into an empty slot" in window.clip_label.tip_text
    empty = next(c.slot for c in page.slots.cards if c.asset is None)
    page.select(empty)
    assert _light(window) == (clipboard.FITS, "") and _style(window) == "ClipOk.Status.TLabel"
    page.select(None)
    assert _light(window)[0] == clipboard.NEUTRAL
    page.select(empty)
    window.show("saves")                        # no page to paste into
    assert _light(window)[0] == clipboard.NEUTRAL and _style(window) == "Status.TLabel"
    window.show("shipslots")
    assert _light(window)[0] == clipboard.FITS
    window.clipboard.clear()
    assert _light(window)[0] == clipboard.NEUTRAL


def test_ship_slots_a_design_goes_only_onto_a_corvette(window):
    page = _slots_page(window)
    corvette = next(c for c in page.slots.cards if c.corvette and c.designs)
    page.select(corvette.slot)
    assert page.copy_selected_design() is not None
    assert _light(window)[0] == clipboard.FITS
    fighter = next(c for c in page.slots.cards if c.asset is not None and not c.corvette)
    page.select(fighter.slot)
    assert _light(window) == (clipboard.REFUSED, "corvettes only")


def test_ship_slots_stacks_on_the_clipboard_say_where_they_go(window):
    page = _slots_page(window)
    page.select(next(c.slot for c in page.slots.cards if c.asset is None))
    window.clipboard.copy(clipboard.Clip("items", None, "2 stacks", "S1", base_version=1))
    state, why = _light(window)
    assert state == clipboard.REFUSED and "Inventories page" in why


# --- Inventories ------------------------------------------------------------------------------

def test_inventories_green_on_a_free_cell_red_where_a_stack_would_land_on_one(editable):
    app, _asked, _live = editable
    page = _inventories_page(app)
    a, b = _stacks(page)[:2]
    _click(page, *a)
    _ctrl_click(page, *b)
    page.key_copy(_key(page))
    page = _ship(app)
    free = [(x, 0) for x in range(5) if (x, 0) not in set(_stacks(page))]
    _click(page, *free[0])
    assert _light(app) == (clipboard.FITS, "")
    _click(page, *_stacks(page)[0])
    state, why = _light(app)
    assert state == clipboard.REFUSED and "holds a stack" in why


def test_inventories_nothing_picked_is_neutral(editable):
    app, _asked, _live = editable
    page = _inventories_page(app)
    _click(page, *_stacks(page)[0])
    page.key_copy(_key(page))
    page = _ship(app)
    page._picked = None
    page.draw()
    assert _light(app)[0] == clipboard.NEUTRAL


# --- Assets: the save of the rows selected ----------------------------------------------------

@pytest.fixture
def several(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    for slot, (name, tools, ships) in SAVES.items():
        testing.write_steam_save(live, slot, _root(name, tools, ships), name=name,
                                 saved_at=1_790_000_000 + slot)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        try:
            w = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                         history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            w.withdraw()
            assert pump(w, lambda: w.snapshot is not None)
            yield SimpleNamespace(window=w, told=told)
        finally:
            close(w)


def test_assets_green_for_a_save_with_room_red_for_one_without(several):
    w = several.window
    page = _assets_page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_tree_key(page))
    assert _light(w)[0] == clipboard.REFUSED            # the save they are in
    _select(page, "Home", save="Bravo")
    assert _light(w) == (clipboard.FITS, "")
    _select(page, "Crow", save="Crowded")
    state, why = _light(w)
    assert state == clipboard.REFUSED and "no free multi-tool slot" in why
    # rows of two saves: Ctrl+V asks which, so nothing to colour
    rows = [i for i, c in page.rows.items() if c.asset.name in ("Home", "Crow")]
    page.tree.selection_set(rows)
    page.update_idletasks()
    assert _light(w)[0] == clipboard.NEUTRAL


def test_assets_a_save_is_checked_once_for_a_clip_and_a_read(several, monkeypatch):
    w = several.window
    page = _assets_page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_tree_key(page))
    calls = []
    real = actions.target_why
    monkeypatch.setattr(actions, "target_why", lambda *a: calls.append(a) or real(*a))
    _select(page, "Home", save="Bravo")
    _light(w)
    page.tree.selection_set([i for i, c in page.rows.items() if c.save_name == "Bravo"][-1:])
    page.update_idletasks()
    _light(w)
    assert len(calls) == 1


def test_assets_while_the_game_runs_is_red(several, monkeypatch):
    w = several.window
    page = _assets_page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_tree_key(page))
    _select(page, "Home", save="Bravo")
    monkeypatch.setattr(w, "_running", True)
    assert w.read_only
    w.clip_check_soon()
    state, why = _light(w)
    assert state == clipboard.REFUSED and "Close No Man's Sky" in why


def test_theme_switch_keeps_both_clip_styles(several):
    w = several.window
    for look in ("dark", "light"):
        theme.apply(w, look)
        style = theme.ttk.Style(w)
        assert style.lookup("ClipOk.Status.TLabel", "foreground") == \
            theme.PALETTES[look]["status_ok"]
        assert style.lookup("ClipBad.Status.TLabel", "foreground") == \
            theme.PALETTES[look]["status_bad"]
