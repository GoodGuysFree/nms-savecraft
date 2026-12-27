"""Each of these was proven first by a test that failed:
the short code as NMS Save Vault writes it (GOG, several accounts); unnamed assets worded by
the name shown on every path; a damaged changes line; an unnamed save in a move's row; a
pilot's markup; an older data set; an undo no longer in its save; lists that refill keep
their sort; the both-match count, the kind counts with a platform unticked; a kept text size
out of range; the window found by its class. Made-up saves; no real dialog opens."""
from __future__ import annotations

import sys
import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import assets, config, copies, gamedata, namegen, present, writer
from nms_savecraft.gui import actions, pages_items, theme, widgets
from nms_savecraft.saveindex import Place

from .test_copies import empty_ship, empty_tool, root_of, save, ship, squadron, tool
from .test_freighter_copy import CAPITAL, FREIGHTER, MINE, THEIRS, freighter
from .test_freighter_copy import psd as fpsd
from .test_freighter_copy import save as fsave
from .test_gui import app, close, open_app, world  # noqa: F401 - the fixtures

from .conftest import newest_build  # noqa: E402
from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL) if REAL is not None else ""
NPC = "MODELS/COMMON/PLAYER/PLAYERCHARACTER/{}.SCENE.MBIN"
needs_real = pytest.mark.skipif(REAL is None or not (REAL / "sets" / BUILD / "set.json").is_file(),
                                reason="no game data here")


# --- the short code as NMS Save Vault writes it -----------------------------------------------

def test_a_gog_save_s_code_is_g_and_one_of_several_accounts_carries_its_number():
    gog = Place(Path("C:/Users/x/AppData/Roaming/HelloGames/NMS/DefaultUser"), "steam", 9, "")
    assert api.platform_of(gog.folder) == "steam"
    assert present.place_code(gog) == "G9"
    steam = Place(Path("C:/x/st_76561198000000001"), "steam", 9, "")
    assert present.place_code(steam) == "S9" and present.place_code(steam, 2) == "S2.9"
    assert present.platform_key(gog) == "gog" and present.platform_key(steam) == "steam"


def test_two_accounts_number_steam_and_gog_apart():
    from nms_savecraft.gui import loader
    gog = Place(Path("C:/g/DefaultUser"), "steam", 1, "")
    one = Place(Path("C:/s/st_1"), "steam", 1, "")
    assert loader.account_numbers([gog, one]) == {}           # one Steam, one GOG: no numbers
    two = Place(Path("C:/s/st_2"), "steam", 1, "")
    assert loader.account_numbers([one, two, gog]) == {one.folder: 1, two.folder: 2}


# --- unnamed assets worded by the name shown --------------------------------------------------

def test_an_unnamed_freighter_s_copy_says_the_name_shown_once(monkeypatch):
    source = fsave(fpsd(CAPITAL, "", 40, THEIRS))
    target = fsave(fpsd(FREIGHTER, "Home", 7, MINE))
    unnamed = freighter(source)
    assert unnamed.name == ""
    made = copies.copy_asset(source, unnamed, target)
    assert "the freighter the freighter" not in made.what
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "Gelzong Defiance")
    fake = SimpleNamespace(snapshot=SimpleNamespace(data=None))
    what = actions._named(fake, SimpleNamespace(asset=unnamed), made).what
    assert "'Gelzong Defiance'" in what and "the freighter the freighter" not in what


def test_a_move_between_the_main_game_and_the_expedition_says_the_name_shown(tmp_path,
                                                                             monkeypatch):
    live = tmp_path / "st_76561198000000001"
    base = save("X", [tool("Main", 1), empty_tool()], [ship("Home"), ship("", seed=0x77),
                                                       empty_ship()], [False, False, False])
    exp = save("X", [tool("Trip", 2), empty_tool()], [ship("Flown", seed=0x76), empty_ship()],
               [False, False])
    root = {"CommonStateData": base["CommonStateData"], "ActiveContext": "Season",
            "BaseContext": base["BaseContext"], "ExpeditionContext": exp["BaseContext"]}
    testing.write_steam_save(live, 1, root, name="X")
    now = root_of(live, 1)
    unnamed = next(a for a in api.assets_of(now) if a.kind == "ship" and a.context == "base"
                   and a.name == "" and a.index == 1)
    built = []
    monkeypatch.setattr(actions, "_shown_old", lambda app: False)
    monkeypatch.setattr(actions, "_egg_first", lambda app, copy: True)
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **kw: built.append(build))
    monkeypatch.setattr(present, "generated_name", lambda copy, data: "Gleaming Spire DX4")
    fake = SimpleNamespace(snapshot=SimpleNamespace(data=None))
    actions.move_to_game(fake, SimpleNamespace(asset=unnamed, place=Place(live, "steam", 1, "A")),
                         "expedition")
    (build,) = built
    assert build(now).what.startswith("move 'Gleaming Spire DX4' from the main game")


def test_a_kind_s_word_takes_an_for_a_vowel():
    assert copies.a_kind("egg") == "an egg" and copies.a_kind("exocraft") == "an exocraft"
    assert copies.a_kind("ship") == "a ship"


# --- the Changes list -------------------------------------------------------------------------

def test_a_damaged_also_saves_is_left_out_like_any_damaged_line():
    from nms_savecraft.gui import pages_other
    config.app_dir().mkdir(parents=True, exist_ok=True)
    good = {"op_id": "op-1", "at": 1, "what": "move a ship in from another save",
            "folder": r"C:\x\st_1", "platform": "steam", "slot": 2, "save": "Second",
            "undoes": "", "token": "", "also": [{"folder": r"C:\x\st_1", "platform": "steam",
                                                 "slot": 1}]}
    lines = [dict(good, op_id="op-1", also_saves=5), dict(good, op_id="op-2", also_saves="ab"),
             dict(good, op_id="op-3", also_saves=["First"])]
    (config.app_dir() / writer.CHANGES).write_text(
        "".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    listed = writer.changes(None)
    assert [c["op_id"] for c in listed] == ["op-3"]
    fake = SimpleNamespace(app=SimpleNamespace(snapshot=None))
    for change in listed:
        pages_other.ChangesPage._saves_text(fake, change)


@pytest.mark.parametrize("change", [
    {"save": "Second", "folder": r"C:\x\st_1", "platform": "steam", "slot": 2,
     "also": [{"folder": r"C:\x\st_1", "platform": "steam", "slot": 1}], "also_saves": [""]},
    {"save": "", "also_saves": ["Second"], "slot": 1, "platform": "steam",
     "also": [{"slot": 2, "platform": "steam", "folder": "x"}]},
])
def test_a_move_with_an_unnamed_save_names_both_saves(change):
    from nms_savecraft.gui import pages_other
    fake = SimpleNamespace(app=SimpleNamespace(snapshot=None))
    text = pages_other.ChangesPage._saves_text(fake, change)
    assert sorted(text.split(", ")) == ["Second", "unnamed save"], text


def test_an_undo_row_no_longer_in_its_save_is_greyed_as_any_other():
    undo = {"op_id": "u1", "what": "undo: move a ship", "folder": r"C:\x\st_1",
            "platform": "steam", "slot": 2, "undoes": "m1", "also": [], "undone": False,
            "undoable": False}
    (row,) = writer.marked([undo], {"u1": "replaced"})
    assert row["state"] == "replaced" and row.get("gone")


# --- a pilot's name ---------------------------------------------------------------------------

def _pilot(live, npc, ship_seed):
    p = {"NPCResource": {"Filename": NPC.format(npc), "Seed": [True, "0x5"]},
         "ShipResource": {"Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
                          "Seed": [True, ship_seed]}, "TraitsSeed": "0x7", "PilotRank": 2}
    squadron(live, 1, [p], [True])
    (c,) = [c for c in assets.scan([live], history=False).copies if c.asset.kind == "pilot"]
    return c


@needs_real
def test_a_pilot_s_name_shown_has_no_game_markup(tmp_path):
    c = _pilot(tmp_path / "st_76561198000000001", "NPCFOURTH", "0xDEADBEEF")
    shown = present.shown_name(c, gamedata.GameData(REAL, BUILD))
    assert shown.startswith("Pilot: Tr") and "<" not in shown and ">" not in shown, shown


@needs_real
def test_without_the_pilot_tables_a_pilot_shows_its_type(tmp_path, monkeypatch):
    real = gamedata.GameData(REAL, BUILD)
    text = dict(real.table("text.english"))
    new = ("NPC_NAME_LAYOUT", "UI_SQUADRON_PILOT_PREFIX")
    for k in [k for k in text if k in new or any(k.startswith(f"{p}_TITLE_") for p in
                                                 ("TRA", "WAR", "EXP", "DIP", "BUI"))]:
        del text[k]
    words = {k: v for k, v in real.table("namegen.words").items()
             if k not in ("PET_EGG_TITLE", "PET_EGG_SUB", *new) and not k.endswith("_TITLE")}
    words["NAMEGEN_CRE"] = dict(words["NAMEGEN_CRE"], drawn={"creature": 300})
    old = namegen.from_tables(lambda name: words if name == "namegen.words" else real.table(name),
                              text)
    monkeypatch.setattr(namegen, "of", lambda data: old)
    c = _pilot(tmp_path / "st_76561198000000001", "NPCKORVAX", "0x1")
    assert present.generated_name(c, real) == ""


# --- lists that refill keep their sort --------------------------------------------------------

def test_find_items_keeps_its_sort_when_it_finds_again(app):
    page = app.show("items")
    page.search("oxygen")
    tree = page.tree
    saves = lambda: [tree.set(k, "save") for k in tree.get_children("")]  # noqa: E731
    natural = saves()
    assert len(set(natural)) > 1, natural
    tree.sorter.by("save")
    if saves() == natural:
        tree.sorter.by("save")
    page.run()
    assert saves() == sorted(saves(), reverse=tree.sorter.rev, key=str.lower)


# --- the Assets counts ------------------------------------------------------------------------

def test_the_both_match_count_is_what_assets_then_lists(app, monkeypatch):
    page = app.show("assets")
    page.one_per_asset.set(True)
    page.fold()
    stack = app.snapshot.found.stacks[0]
    real = pages_items.matches
    monkeypatch.setattr(pages_items, "matches", lambda q, snap: [(stack, None)] * 3
                        if q.casefold() == "swift" else real(q, snap))
    asked = []
    monkeypatch.setattr(actions, "which_list",
                        lambda parent, q, n_assets, n_items, n_unlocks=0:
                        asked.append(n_assets) or "assets")
    app.search.delete(0, "end")
    app.search.insert(0, "Swift")
    app._global_search()
    assert app.current == "assets" and asked == [len(page.rows)] == [1]


def test_a_kind_s_count_is_the_rows_listed_with_a_platform_unticked(app):
    page = app.show("assets")
    page.platforms["steam"].set(False)
    page.fold()                                      # the tick's command
    assert int(page.kinds.item("all", "values")[1].replace(",", "")) == len(page.rows) == 0
    page.platforms["steam"].set(True)
    page.fold()
    assert int(page.kinds.item("all", "values")[1].replace(",", "")) == len(page.rows) == 2


# --- a kept text size out of range ------------------------------------------------------------

@pytest.mark.parametrize("kept", ["500", "0", "-30", "abc"])
def test_a_kept_text_size_out_of_range_is_not_used_as_is(world, kept):
    live, settings, cache = world
    window = open_app(settings=replace(settings, zoom=kept), folders=[live], cache_dir=cache,
                      history=False, watch=False)
    try:
        window.withdraw()
        deadline = time.time() + 30
        while window.snapshot is None and time.time() < deadline:
            window.update()
            time.sleep(0.02)
        assert theme.ZOOM_MIN <= window.zoom_percent <= theme.ZOOM_MAX, window.zoom_percent
    finally:
        close(window)


# --- the open window is found by its class ----------------------------------------------------

@pytest.mark.skipif(sys.platform == "darwin",
                    reason="the open window is found through Windows' user32")
def test_a_second_start_looks_for_savecraft_s_own_window_not_any_of_that_title(monkeypatch):
    """Its window is found by its class and its title as the window has it (with the version:
    an exact "NMS Savecraft" never matched), never a dialog of it or another program."""
    from nms_savecraft.gui import app as app_
    from nms_savecraft.gui import single
    windows = {1: ("#32770", "NMS Savecraft"),                       # a message box
               2: ("TkTopLevel", "NMS Savecraft - Install technology"),
               3: ("TkTopLevel", "NMS Save Vault 0.7.2"),
               4: ("TkTopLevel", app_.title_text())}
    fronted = []

    class User32:
        def EnumWindows(self, each, _lparam):
            for hwnd in windows:
                if not each(hwnd, 0):
                    break

        def GetClassNameW(self, hwnd, buf, _n):
            buf.value = windows[hwnd][0]
            return len(buf.value)

        def GetWindowTextW(self, hwnd, buf, _n):
            buf.value = windows[hwnd][1]
            return len(buf.value)

        def IsIconic(self, _hwnd):
            return False

        def SetForegroundWindow(self, hwnd):
            fronted.append(hwnd)
            return 1
    monkeypatch.setattr(single.ctypes, "WinDLL", lambda name: User32(), raising=False)
    assert single.bring_forward() is True and fronted == [4]
    del windows[4]
    assert single.bring_forward() is False and fronted == [4]
    assert single.is_main_title(app_.title_text())


def test_a_chip_takes_its_platform_s_colour(app):
    gog = Place(Path("C:/g/DefaultUser"), "steam", 3, "")
    label = widgets.chip(app, app, gog)
    try:
        assert label.cget("text") == "G3" and str(label.cget("background")) == app.p["gog"]
        label2 = widgets.chip(app, app, gog, "G2.3")
        assert label2.cget("text") == "G2.3"
        label2.destroy()
    finally:
        label.destroy()


# --- the second pass -------------------------------------------------------------------------

def _window(folders, cache):
    from nms_savecraft.gui import app as app_module  # noqa: F401
    from .test_gui import pump
    window = open_app(settings=config.Settings(), folders=folders, cache_dir=cache,
                      history=False, watch=False)
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def test_the_saves_page_tells_a_gog_save_from_a_steam_one(tmp_path):
    """GOG was numbered apart from Steam, so both rows read "Steam": the platform is
    named as NMS Save Vault names it."""
    steam = tmp_path / "st_76561198000000001"
    gog = tmp_path / "DefaultUser"
    testing.write_steam_save(steam, 1, save("Main", [tool("A", 1), empty_tool()], [ship("S")],
                                            [False]), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(gog, 1, save("Main", [tool("B", 2), empty_tool()], [ship("T")],
                                          [False]), name="Main", saved_at=1_790_000_100)
    window = _window([steam, gog], tmp_path / "c")
    try:
        page = window.show("saves")
        platforms = sorted(page.tree.set(i, "platform") for i in page.tree.get_children(""))
        assert platforms == ["GOG", "Steam"]
        assert present.platform_name(Place(gog, "steam", 1, "")) == "GOG"
    finally:
        close(window)


def test_an_undo_row_under_a_newer_change_is_not_greyed_as_any_other_row():
    slot = {"folder": r"C:\x\st_1", "platform": "steam", "slot": 2, "also": []}
    newer = dict(slot, op_id="b", what="rename ship", undoes="", undone=False)
    undo = dict(slot, op_id="u", what="undo: move a ship", undoes="m", undone=False)
    other = dict(slot, op_id="p", what="rename ship", undoes="", undone=False)
    states = {"b": "same", "u": "replaced", "p": "replaced"}
    _b, u = writer.marked([newer, undo], states)
    _b, p = writer.marked([newer, other], states)
    assert not p.get("gone") and not u.get("gone")


def test_find_items_keeps_the_kept_row_in_view_after_its_sort(tmp_path):
    from .test_items import slot
    slots = [slot("OXYGEN", 10 + x + 10 * y, x, y) for y in range(5) for x in range(10)]
    inv = {"Slots": slots, "ValidSlotIndices": [{"X": x, "Y": y} for y in range(5)
                                                for x in range(10)], "Width": 10, "Height": 5}
    root = save("Main", [tool("A", 1), empty_tool()], [ship("S")], [False])
    root["BaseContext"]["PlayerStateData"]["Inventory"] = inv
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, root, name="Main", saved_at=1_790_000_000)
    window = _window([live], tmp_path / "c")
    try:
        window.deiconify()
        window.geometry("1200x700+10+10")
        page = window.show("items")
        page.search("oxygen")
        tree = page.tree
        tree.sorter.by("amount")
        amount = lambda k: int(tree.set(k, "amount").split()[0].split("/")[0].replace(",", ""))  # noqa: E731
        if amount(tree.get_children("")[0]) < amount(tree.get_children("")[-1]):
            tree.sorter.by("amount")                 # most first
        kids = tree.get_children("")
        assert len(kids) > 30, len(kids)
        least = min(kids, key=amount)
        tree.selection_set(least)
        tree.see(least)
        window.update()
        assert tree.bbox(least)
        page.run()
        window.update()
        (kept,) = tree.selection()
        assert tree.bbox(kept), "the kept row is out of view after the run"
    finally:
        close(window)
