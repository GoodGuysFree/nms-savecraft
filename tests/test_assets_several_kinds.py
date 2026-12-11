"""Several assets at once, the actions of a kind: Set class, Copy to the expedition / main game,
Remove... (save beacons, save points, Geobays), Take off the teleporter's list, Copy location (one
link a line) and Copy into the save that loads. Each listed when one of those selected has it on its
card, greyed when one of them cannot, naming that one and why; done as one's own card does it, one
held change each, one question for all where one alone is asked. Made-up saves in temp folders; no
real dialog opens."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, edits, upgrades
from nms_savecraft.gui import actions, itemactions

from .test_assets_beacons import BEACON, POINT, REFINER
from .test_assets_several import EMPTY_TOOL, _choose, _labels, _page, _rows, _tool
from .test_copies import empty_ship, ship
from .test_gamedata import build_root
from .test_goto import THERE
from .test_gui import applied, close, open_app, pump


def _station(name, system):
    return {"UniverseAddress": {"RealityIndex": THERE[0], "GalacticAddress": {
        "VoxelX": 10, "VoxelY": -2, "VoxelZ": 30, "SolarSystemIndex": system,
        "PlanetIndex": 0}},
        "Position": [1.0, 2.0, 3.0], "TeleporterType": "Spacestation", "Name": name,
        "CalcWarpOffset": False, "IsFavourite": False}


def _psd(tools, ships, **more):
    return {"UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0, "ActiveMultioolIndex": 0,
            "Multitools": tools, "ShipOwnership": ships, **more}


def _root(name, main, expedition=None):
    root = {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": main}}
    if expedition is not None:          # the player on the expedition: nothing asked of it
        root.update(ActiveContext="Season", ExpeditionContext={"PlayerStateData": expedition})
    return root


def _halves(live, slot, name="Halves", ships=("Old", "Older")):
    """The auto-save (newer, loads) has room for two more ships; the restore point holds
    ``ships`` too (S47: rows of the slot's other save)."""
    def root(held):
        return _root(name, _psd([_tool("Spark", 7)], held,
                                ShipUsesLegacyColours=[False] * len(held)))
    testing.write_steam_save(live, slot, root([ship("Swift"), empty_ship(), empty_ship()]),
                             member=0, name=name, saved_at=1_790_000_500 + slot)
    testing.write_steam_save(live, slot, root([ship("Swift")] + [
        ship(n, seed=0x60 + i) for i, n in enumerate(ships)]),
                             member=1, name=name, saved_at=1_790_000_100 + slot)


@pytest.fixture
def world(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    alpha = _psd([_tool("Main tool", 1), _tool("Spare A", 2), _tool("Spare B", 3)],
                 [ship("Swift"), ship("Hawk", seed=0x61)],
                 BaseBuildingObjects=[BEACON, REFINER, POINT],
                 TeleportEndpoints=[_station("Hub", 0x55), _station("Dock", 0x56)])
    testing.write_steam_save(live, 1, _root("Alpha", alpha, _psd(
        [EMPTY_TOOL, EMPTY_TOOL], [empty_ship()])), name="Alpha", saved_at=1_790_000_001)
    # room in its expedition for one multi-tool only
    testing.write_steam_save(live, 2, _root("Bravo", _psd(
        [_tool("Main tool", 1), _tool("Spare C", 4), _tool("Spare D", 5)], [ship("Home", seed=0x70)]),
        _psd([EMPTY_TOOL], [empty_ship()])), name="Bravo", saved_at=1_790_000_002)
    _halves(live, 3)
    _halves(live, 4, "Twins", ("Odd", "Oddest"))
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    asked, told = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            yield SimpleNamespace(window=window, live=live, asked=asked, told=told)
        finally:
            close(window)


def _of(page, kind, *names, save="Alpha"):
    """The rows of ``kind`` called ``names`` in the save ``save``, selected, in that order."""
    rows = []
    for name in names:
        rows.append(next(i for i, c in page.rows.items() if c.asset.kind == kind
                         and page.cells(c)["name"] == name and c.save_name == save))
    page.tree.selection_set(rows)
    return [page.rows[i] for i in rows]


def _beacons(page):
    rows = [i for i, c in page.rows.items() if c.asset.kind == "beacon" and c.save_name == "Alpha"]
    page.tree.selection_set(rows)
    return [page.rows[i] for i in rows]


def _whys(page, chosen):
    return {a.text: a.why for g in page._many_actions(chosen) for a in g}


def _root_of(live, slot):
    return api.read_member(api.scan_save_dir(live).slots[slot].newest).root


# --- the menu: what their kind has --------------------------------------------------------

def test_the_menu_lists_only_what_one_of_their_kind_has(world):
    page = _page(world.window)
    tools = _of(page, "multitool", "Spare A", "Spare B")
    whys = _whys(page, tools)
    # what refuses every one of their kind, before the click: the made-up game
    # data has no base stats
    assert whys["Set the class of the 2 selected..."] == f"'Spare A': {upgrades.NO_STATS}"
    assert whys["Copy the 2 selected to the expedition"] == ""
    assert not any("teleporter" in t or "locations" in t or t.startswith("Remove")
                   or "save that loads" in t for t in whys)
    beacons = _beacons(page)
    whys = _whys(page, beacons)
    assert whys["Remove the 2 selected..."] == "" and \
        whys["Copy the locations of the 2 selected"] == ""
    assert not any(t.startswith("Set the class") for t in whys)


def test_one_of_another_kind_greys_the_action_naming_it(world, monkeypatch):
    monkeypatch.setattr(upgrades, "class_why", lambda data, kind: "")     # stats as if there
    page = _page(world.window)
    (spare,) = _of(page, "multitool", "Spare A")
    beacon = _beacons(page)[0]
    whys = _whys(page, [spare, beacon])
    name = actions.called(world.window, beacon)
    assert whys["Set the class of the 2 selected..."] == f"{name}: a save beacon has no class to set"
    assert whys["Copy the locations of the 2 selected"] == \
        "'Spare A': a multi-tool has no place to copy"
    assert whys["Remove the 2 selected..."] == \
        "'Spare A': only a save beacon, a save point or a Geobay is removed here"


def test_two_platforms_grey_what_changes_their_saves(world):
    from dataclasses import replace
    from pathlib import Path

    from nms_savecraft.saveindex import Place
    page = _page(world.window)
    one, two = _of(page, "multitool", "Spare A", "Spare B")
    xbox = replace(two, place=Place(Path("wgs"), "xbox", 1, "A"))
    whys = _whys(page, [one, xbox])
    for text in ("Set the class of the 2 selected...", "Copy the 2 selected to the expedition"):
        assert whys[text] == "'Spare A' and 'Spare B': one platform at a time", text


# --- Set class ------------------------------------------------------------------------------

def test_set_class_asks_once_and_sets_each(world, monkeypatch):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B")
    # the made-up game data has no stats tables: each gets the class in its name instead
    monkeypatch.setattr(upgrades, "class_why", lambda data, kind: "")
    monkeypatch.setattr(upgrades, "set_class",
                        lambda root, asset, cls, data: edits.rename(root, asset, f"{asset.name} {cls}"))
    seen = []
    _choose(monkeypatch, "S class", seen)
    assert actions.set_class_many(w, tools) == 2
    assert [q for q, _n, _w in seen] == [
        "Which class for the 2 selected? Their stats are rolled again for it, as the game does "
        "when it upgrades one."]
    assert len(w.held.changes) == 2
    applied(w)
    names = sorted(a.name for a in api.assets_of(_root_of(world.live, 1)) if a.kind == "multitool")
    assert names == ["Main tool", "Spare A S", "Spare B S"]


# --- Copy to the other game -----------------------------------------------------------------

def test_copy_to_the_other_game_copies_each_into_its_save_s_other_game(world):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B")
    assert actions.copy_to_games(w, tools) == 2, world.told
    assert len(w.held.changes) == 2
    applied(w)
    root = _root_of(world.live, 1)
    assert sorted(a.name for a in api.assets_of(root)
                  if a.kind == "multitool" and a.context == "expedition") == ["Spare A", "Spare B"]


def test_copy_to_the_other_game_without_room_for_all_copies_nothing_in_one_message(world):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare C", "Spare D", save="Bravo")
    assert actions.copy_to_games(w, tools) == 0
    assert not w.held and len(world.told) == 1
    assert world.told[0].startswith("Nothing was copied: Bravo")
    assert "has room for 1 more multi-tool slot, so 'Spare D' does not fit" in world.told[0]


# --- Remove..., Take off the teleporter's list ---------------------------------------------

def test_remove_asks_once_for_all_and_removes_each(world):
    w = world.window
    page = _page(w)
    beacons = _beacons(page)
    assert len(beacons) == 2
    assert actions.remove_placed_many(w, beacons) == 2, world.told
    assert len(world.asked) == 1 and world.asked[0].startswith("Remove the 2 selected?")
    applied(w)
    left = api.items(_root_of(world.live, 1), "BaseContext", "PlayerStateData",
                     "BaseBuildingObjects")
    assert [api.get(o, "ObjectID") for o in left] == ["^BUILD_REFINER1"]


def test_take_off_the_teleporter_s_list_takes_each_off(world):
    w = world.window
    page = _page(w)
    locations = _of(page, "location", "Hub", "Dock")
    whys = _whys(page, locations)
    assert whys["Take the 2 selected off the teleporter's list"] == ""
    assert actions.forget_locations(w, locations) == 2, world.told
    assert world.asked == []                    # as one alone: no question
    applied(w)
    assert api.items(_root_of(world.live, 1), "BaseContext", "PlayerStateData",
                     "TeleportEndpoints") == []


# --- Copy location --------------------------------------------------------------------------

def test_copy_locations_puts_one_link_a_line_on_the_clipboard(world):
    w = world.window
    page = _page(w)
    beacons = _beacons(page)
    text = itemactions.copy_locations(w, beacons)
    lines = text.split("\n")
    assert len(lines) == 2 and all(line.startswith("https://glyphs.had.sh/") for line in lines)
    assert w.clipboard_get() == text
    assert "Copied 2 locations" in w.status_text.get()


# --- Copy into the save that loads -------------------------------------------------------------

def test_rows_of_a_slot_s_other_save_are_copied_into_the_save_that_loads(world):
    w = world.window
    page = _page(w)
    others = [c for c in page.rows.values() if c.load == "other" and c.save_name == "Halves"]
    assert sorted(c.asset.name for c in others) == ["Old", "Older"]
    page.tree.selection_set([i for i, c in page.rows.items() if c in others])
    entries = [[a.text for a in g] for g in page._many_actions(others)]
    assert entries == [["Copy the 2 selected into the save that loads"]]
    assert actions.copy_from_others(w, others) == 2, world.told
    applied(w)
    assert sorted(a.name for a in api.assets_of(_root_of(world.live, 3))
                  if a.kind == "ship" and a.name) == ["Old", "Older", "Swift"]


def test_one_of_the_save_that_loads_with_one_of_the_other_greys_both_ways(world):
    page = _page(world.window)
    old = next(c for c in page.rows.values() if c.load == "other" and c.save_name == "Halves"
               and c.asset.name == "Old")
    swift = next(c for c in page.rows.values() if c.save_name == "Halves" and c.load != "other"
                 and c.asset.kind == "ship")
    whys = _whys(page, [swift, old])
    assert whys["Copy the 2 selected into the save that loads"] == \
        "'Swift': it is in the save that loads already"
    assert whys["Export the 2 selected to files..."].startswith("'Old': it is in the slot's other save")


def test_one_selected_keeps_its_own_menu(world):
    page = _page(world.window)
    (spare,) = _of(page, "multitool", "Spare A")
    labels = _labels(page.row_menu(_rows(page, "Spare A")[0], ""))
    assert not any("selected" in label for label in labels)
    assert {a.label for g in page.actions_of(spare) for a in g} <= set(labels)


def _kept_class(monkeypatch, kept):
    """Set class on made-up game data with no stats tables: each gets the class in its name,
    and ``kept`` (name: (the game's count, the slots it has)) keep more supercharged slots
    than the class gives, asked as upgrades.set_class asks it."""
    monkeypatch.setattr(upgrades, "class_why", lambda data, kind: "")

    def set_class(root, asset, cls, data):
        edit = edits.rename(root, asset, f"{asset.name} {cls}")
        if asset.name in kept:
            words = upgrades.kept_words(asset.kind, cls, *kept[asset.name])
            edit = edits.Edit(edit.what, edit.changes, f"{words} {upgrades.KEPT_ASK}")
        return edit
    monkeypatch.setattr(upgrades, "set_class", set_class)
    monkeypatch.setattr(upgrades, "kept_charges", lambda root, asset, cls, data:
                        kept.get(asset.name))


def test_set_class_lower_than_its_supercharged_slots_asks_first_and_cancel_holds_nothing(
        world, monkeypatch):
    w = world.window
    (spare,) = _of(_page(w), "multitool", "Spare A")
    _kept_class(monkeypatch, {"Spare A": (1, 3)})
    _choose(monkeypatch, "C class", [])
    titles = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda title, text, **k: titles.append(
        (title, text, k.get("yes"))) or False)
    assert actions.set_class(w, spare) is None
    assert titles == [("Set class", "The game itself gives a C-class multi-tool 1 supercharged "
                       "slot; it keeps its 3. Set this class anyway?", "Set class")]
    assert not w.held


def test_set_class_of_several_asks_once_naming_those_that_keep_more(world, monkeypatch):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B", "Main tool")
    _kept_class(monkeypatch, {"Spare A": (1, 3), "Spare B": (1, 3)})
    _choose(monkeypatch, "C class", [])
    assert actions.set_class_many(w, tools) == 3
    assert world.asked == [
        "In class C, 2 of the 3 selected keep more supercharged slots than the game gives:\n\n"
        "- 'Spare A', 'Spare B': The game itself gives a C-class multi-tool 1 supercharged "
        "slot; each keeps its 3.\n\nSet this class anyway?"]
    assert len(w.held.changes) == 3


def test_set_class_of_several_cancelled_at_that_question_holds_none(world, monkeypatch):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B")
    _kept_class(monkeypatch, {"Spare B": (1, 2)})
    _choose(monkeypatch, "C class", [])
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]))
    assert actions.set_class_many(w, tools) == 0
    assert asked == [
        "In class C, 1 of the 2 selected keeps more supercharged slots than the game gives:"
        "\n\n- 'Spare B': The game itself gives a C-class multi-tool 1 supercharged slot; it "
        "keeps its 2.\n\nSet this class anyway?"]
    assert not w.held


# --- nothing half done, one message ---------------------------------------------------------

def test_set_class_with_no_stats_for_them_says_so_once_before_the_question(world, monkeypatch):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B")
    monkeypatch.setattr(actions, "choose", lambda *a, **k: pytest.fail("asked the class"))
    assert actions.set_class_many(w, tools) == 0
    assert world.told == [f"No class was set: 'Spare A': {upgrades.NO_STATS}."]
    assert not w.held


def test_set_class_refused_for_some_says_once_naming_them_and_sets_none(world, monkeypatch):
    w = world.window
    page = _page(w)
    tools = _of(page, "multitool", "Spare A", "Spare B", "Main tool")
    monkeypatch.setattr(upgrades, "class_why", lambda data, kind: "")

    def set_class(root, asset, cls, data):
        if asset.name != "Spare A":
            raise edits.EditError("Savecraft cannot tell this multi-tool's type.")
        return edits.rename(root, asset, f"{asset.name} {cls}")
    monkeypatch.setattr(upgrades, "set_class", set_class)
    _choose(monkeypatch, "A class", [])
    assert actions.set_class_many(w, tools) == 0
    assert len(world.told) == 1, world.told
    said = world.told[0]
    assert said.startswith("No class was set: it cannot be given to 2 of the 3 selected.")
    assert "'Spare B', 'Main tool': Savecraft cannot tell this multi-tool's type." in said
    assert not w.held


def test_copy_into_the_save_that_loads_checks_every_save_they_come_from_first(world,
                                                                             monkeypatch):
    """One slot's other save may not be copied from: nothing is held, not even the other
    slot's, and one message names those it refuses."""
    from nms_savecraft import writer
    w = world.window
    page = _page(w)
    others = [c for c in page.rows.values() if c.load == "other"]
    assert sorted(c.save_name for c in others) == ["Halves", "Halves", "Twins", "Twins"]
    real = writer.source_readiness
    monkeypatch.setattr(writer, "source_readiness", lambda member, data_root: (
        "That save is of a newer game version." if member.save_name == "Twins"
        else real(member, data_root)))
    assert actions.copy_from_others(w, others) == 0
    assert not w.held
    assert len(world.told) == 1, world.told
    assert world.told[0].startswith("Nothing was copied: a save they come from cannot be "
                                    "copied from now.")
    assert "'Odd', 'Oddest': That save is of a newer game version." in world.told[0]
