"""The Problems page: everything that is a problem, with a Fix it button where possible.
Each kind is one detector (problems.py) tried on
made-up saves; the page lists every live save's problems as rows of one table (sortable,
filterable, the selected row whole below it), Fix it holds the right change (nothing
written), Go there shows the right page with the save chosen, and a warning has no Fix it.
Made-up saves and game data in temp folders; no real dialog opens."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, problems, shipslots
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions

from .test_copies import egg, egg_item, empty_egg, empty_tool, hold, ship, tool
from .test_copies import save as tools_save
from .test_corvettes import MINE, base
from .test_gamedata import build_root
from .test_gui import app, close, open_app, pump, world  # noqa: F401 - the fixtures
from .test_inventory_edits import slot
from .test_shipslots import healthy, slot14

NEWEST = gamedata.SetInfo("200", "7.13", (4233,))


def applied(root, edit):
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def look(root, **kw):
    return problems.Look(root, **kw)


def kinds(found, kind=None):
    return [(p.kind, p.warning, bool(p.fix)) for p in found if kind is None or p.kind == kind]


# --- the detectors ---------------------------------------------------------------------------

def test_a_healthy_save_has_no_problem():
    # a suggestion is no problem (its parts sit on one another: Remove duplicates is offered)
    found = problems.check(look(healthy(), newest=NEWEST, base_version=4233))
    assert [p for p in found if not p.suggestion] == []
    assert all(p.fix and not p.warning for p in found)


def test_corvettes_out_of_place_are_problems_and_put_back_where_known():
    """The slot-14 save (test_shipslots): the corvette in slot 2 has its own design on slot 5, the
    Hammer in slot 3 has none, its design is on slot 6: each a problem with Put it back."""
    root = slot14()
    found = problems.corvettes(look(root))
    assert [(p.where, bool(p.fix)) for p in found] == [(("shipslots", 1, None), True),
                                                       (("shipslots", 2, None), True)]
    hammer = found[1]
    assert "The Hammer of the Deep" in hammer.words
    assert "its design (85 parts) in the Ship slots side panel" in hammer.words
    assert hammer.fix == "Put its design back on it."
    edit = problems.fix_edit(root, hammer)
    assert edit.what.startswith("link a 85-part design")
    after = shipslots.slots_of(applied(root, edit))
    assert [d.parts for d in after.cards[2].designs] == [85]
    assert not any(p.where == ("shipslots", 2, None) for p in problems.corvettes(look(
        applied(root, edit))))


def test_a_design_no_ship_uses_goes_to_ship_slots_and_a_draft_is_a_suggestion():
    """A corvette design that would appear on the right-side panel of the Ship slots page has
    a Go there to Ship slots for fixing."""
    root = healthy()
    bases = api.get(root, "BaseContext", "PlayerStateData", "PersistentPlayerBases")
    bases.append(json.loads(api.dumps_named(base("PlayerShipBase", MINE, 0, parts=4,
                                                 ts=1_700_000_000))))
    draft = base("UITempShipBase", MINE)
    draft["Objects"] = [{"ObjectID": "^PART", "Timestamp": 1} for _ in range(12)]
    bases.append(json.loads(api.dumps_named(draft)))
    (orphan,) = problems.corvettes(look(root))
    (drafted,) = problems.corvette_drafts(look(root))
    assert orphan.where == ("shipslots", None, 2) and not orphan.fix and not orphan.warning
    assert "4-part corvette design is linked to slot 1" in orphan.words
    assert drafted.suggestion and not drafted.warning and "12 parts" in drafted.words
    assert drafted.fix and "Clear draft" in drafted.fix and drafted.kind == "draft"
    with pytest.raises(EditError):
        problems.fix_edit(root, orphan)


def _eggs_root(eggs, items, **more):
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = eggs + [empty_egg() for _ in range(18 - len(eggs))]
    psd["Inventory"] = dict(hold(), Slots=items, Width=8,
                            ValidSlotIndices=[{"X": x, "Y": 0} for x in range(8)])
    psd.update(more)
    return testing.obfuscated(root)


def test_eggs_whose_record_and_item_do_not_match_have_the_assets_page_s_fixes():
    grave = dict(hold(), Slots=[egg_item(3, 0)])
    root = _eggs_root([egg("Kit", 1), egg("Pip", 2), egg("Tom", 3)],
                      [egg_item(2, 0), egg_item(2, 1), egg_item(5, 2), egg_item(3, 3)],
                      GraveInventory=grave, SpawnGrave=False)
    found = problems.eggs(look(root))
    no_item = next(p for p in found if "'Kit'" in p.words)
    two = next(p for p in found if "'Pip'" in p.words)
    empty = next(p for p in found if "names egg 5" in p.words)
    stray = next(p for p in found if "'Tom'" in p.words)
    assert "'Kit' has no egg item" in no_item.words and no_item.fix == "Add its missing egg item."
    assert no_item.where == ("companions", 0) and not no_item.warning
    assert "2 egg items" in two.words and two.fix.startswith("Remove the one in Exosuit")
    assert "whose record is empty" in empty.words and empty.fix == "Remove that egg item."
    assert stray.warning and not stray.fix and "grave" in stray.words
    added = applied(root, problems.fix_edit(root, no_item))
    assert not any("'Kit'" in p.words for p in problems.eggs(look(added)))
    removed = applied(root, problems.fix_edit(root, two))
    held = [api.get(s, "Id") for s in api.items(removed, "BaseContext", "PlayerStateData",
                                                "Inventory", "Slots")]
    assert held.count("^EGG2") == 1
    gone = applied(root, problems.fix_edit(root, empty))
    assert not any("names egg 5" in p.words for p in problems.eggs(look(gone)))


def _damaged_root():
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Inventory"] = dict(hold(), Slots=[
        slot("JET1", 50, 100, 0, 0, "Technology", damage=1.0),
        slot("JET2", 50, 100, 1, 0, "Technology", installed=False),
        slot("OXYGEN", 100, 250, 2, 0)],
        SpecialSlots=[{"Type": {"InventorySpecialSlotType": "Broken"}, "Index": {"X": 2, "Y": 0}}])
    return testing.obfuscated(root)


def test_damaged_technology_and_slots_are_repaired_by_repair_all():
    root = _damaged_root()
    (p,) = problems.damaged(look(root))
    assert p.words == ("Exosuit: 1 damaged technology, 1 technology not installed, 1 damaged "
                       "slot. The game drops what 1 slot holds when it loads the save.")
    assert p.fix == "Repair everything in it." and p.where == ("inventories", "exosuit", None,
                                                               "Inventory")
    edit = problems.fix_edit(root, p)
    assert edit.what == "repair everything in Exosuit"
    assert problems.damaged(look(applied(root, edit))) == []


def _mission_data(tmp_path):
    from .test_missions import MISSIONS
    root = tmp_path / "missions-data"
    tables = {}
    for name, records in (("missions", MISSIONS), ("text.english", {"STORY_T": "The Story"})):
        shard = f"tables/{name}/a.json"
        (root / shard).parent.mkdir(parents=True, exist_ok=True)
        (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                  encoding="utf-8")
        tables[name] = {"key": "id", "shards": [shard], "status": "complete"}
    (root / "sets" / "1").mkdir(parents=True)
    (root / "sets" / "1" / "set.json").write_text(json.dumps({
        "format": 1, "set": "1", "game": {"release": "7.14", "base_versions": [4234]},
        "tables": tables}), encoding="utf-8")
    return gamedata.GameData(root, "1")


def test_a_mission_waiting_at_a_marker_is_not_listed_a_log_following_none_is(tmp_path):
    """Every mission at a go-to-marker stage was a warning (noise); Fix a
    mission... on the Saves page still marks them. A mission log that follows a mission that
    does not run is still said."""
    from .test_corvettes import K
    from .test_missions import save as mission_save
    data = _mission_data(tmp_path)
    root = mission_save()
    assert problems.mission_log(look(root, data=data)) == []    # STORY1 waits at a marker
    api.get(root, "BaseContext", "PlayerStateData")[K("CurrentMissionID")] = "^FIX1"
    (note,) = problems.mission_log(look(root, data=data))
    assert note.warning and not note.fix and "FIX1" in note.words


def test_multitools_after_an_empty_place_are_moved_up():
    """The game drops the multi-tools after an empty entry when it next saves
    (tests/test_multitool_gap.py): Fix it moves them up, the one in use followed."""
    root = testing.obfuscated(tools_save("Main", [tool("Spark", 7), empty_tool(), tool("Late", 9)],
                                         [ship("Swift")], [False]))
    (p,) = problems.tool_order(look(root))
    assert "empty place among the multi-tools" in p.words and "'Late'" in p.words
    assert p.fix == "Move them up, so the game keeps them." and p.where == ("multitools",)
    after = applied(root, problems.fix_edit(root, p))
    tools = api.items(after, "BaseContext", "PlayerStateData", "Multitools")
    assert [api.get(t, "Name") for t in tools] == ["Spark", "Late", ""]
    assert problems.tool_order(look(after)) == []


def test_a_multitool_with_nothing_in_its_store_is_said_with_the_ones_it_takes_along():
    empty_store = dict(tool("Bare", 5), Store={"Slots": []})
    root = testing.obfuscated(tools_save("Main", [empty_store, tool("Late", 9)], [ship("Swift")],
                                         [False]))
    (p,) = problems.tool_order(look(root))
    assert "'Bare'" in p.words and "nothing in its Store" in p.words and "'Late'" in p.words
    assert "'Bare' still goes" in p.fix


def test_gaps_in_the_archive_are_problems_in_the_rack_warnings():
    from nms_savecraft import shiparchive, toolrack
    from .test_copies import SHIP, TOOL
    ships = [json.loads(json.dumps(shiparchive.EMPTY_RECORD)) for _ in range(2)]
    ships[1]["Ownership"]["Resource"]["Filename"] = SHIP
    tools = [json.loads(json.dumps(toolrack.EMPTY_RECORD)) for _ in range(2)]
    tools[1]["MultitoolData"]["Resource"]["Filename"] = TOOL
    tools[1]["MultitoolData"]["Seed"] = [True, "0x5"]
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    root["BaseContext"]["PlayerStateData"].update(ArchivedShipOwnership=ships,
                                                  ArchivedMultitools=tools)
    archive, rack = problems.storage_gaps(look(testing.obfuscated(root)))
    assert not archive.warning and "Starship Archive" in archive.words
    assert archive.where == ("shipslots", None, None)
    assert not rack.suggestion and not rack.warning and "wrong multi-tool" in rack.words
    assert rack.where == ("multitools",) and "Close the gap" in rack.fix and not archive.fix
    # the same in the expedition: Go there opens that game's Ship slots
    root["ExpeditionContext"] = json.loads(json.dumps(root["BaseContext"]))
    root["BaseContext"]["PlayerStateData"].update(ArchivedShipOwnership=[],
                                                  ArchivedMultitools=[])
    root["ActiveContext"] = "Season"
    (archive,) = [p for p in problems.storage_gaps(look(testing.obfuscated(root)))
                  if "Starship Archive" in p.words]
    assert (archive.context, archive.where) == ("expedition", ("shipslots", None, None))


def test_items_the_game_data_does_not_know_are_a_warning(tmp_path):
    data = gamedata.GameData(build_root(tmp_path / "nmsdata"), "200")
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    root["BaseContext"]["PlayerStateData"]["Inventory"] = dict(hold(), Slots=[
        slot("OXYGEN", 1, 250, 0, 0), slot("MYSTERY", 1, 1, 1, 0, "Product"),
        egg_item(4, 2)])
    root = testing.obfuscated(root)
    (p,) = [p for p in problems.unknown_items(look(root, data=data, base_version=4233,
                                                   newest=NEWEST))
            if p.where[1] == "exosuit"]
    assert p.warning and not p.fix and "MYSTERY" in p.words and "EGG" not in p.words
    # a save of a newer game than the data: its new items are not said
    assert problems.unknown_items(look(root, data=data, base_version=4236, newest=NEWEST)) == []


@pytest.mark.parametrize("base, known, said, newest", [
    (4100, True, "older than", NEWEST), (4236, True, "newer game than", NEWEST),
    (4233, False, "save format", NEWEST), (4233, True, None, NEWEST),
    # "older than" only when it is older
    (4236, True, "A game version Savecraft doesn't change", gamedata.SetInfo(
        "300", "7.20", (4233, 4240)))])
def test_a_save_s_game_version_is_a_warning_where_savecraft_holds_back(base, known, said,
                                                                        newest):
    found = problems.version(look({}, base_version=base, newest=newest, known_format=known))
    if said is None:
        assert found == []
    else:
        (p,) = found
        assert p.warning and said in p.words
        assert ("older than" in p.words) == (said == "older than")


def test_bases_at_or_near_the_construction_limit():
    from .test_corvettes import save as bases_save

    def with_parts(n):
        home = base("HomePlanetBase", MINE)
        home["Objects"] = [{"ObjectID": "^X", "Timestamp": 1} for _ in range(n)]
        return testing.obfuscated(bases_save("Main", [ship("Swift")], [home]))
    at = problems.part_limit(look(with_parts(21_000)))
    assert [(p.warning, p.where) for p in at] == [(False, ("saves",))]
    assert "21,000 parts" in at[0].words
    near = problems.part_limit(look(with_parts(19_500)))
    assert [p.warning for p in near] == [True]
    assert problems.part_limit(look(with_parts(100))) == []


def test_what_an_expedition_part_holds_is_a_warning():
    from .test_copies import two_contexts
    root = two_contexts([ship("Home")], [ship("Away"), ship("Spare")])
    (p,) = problems.expedition_assets(look(root))
    assert p.warning and p.context == "expedition" and "2 ships" in p.words
    assert problems.expedition_assets(look(healthy())) == []


def test_kept_problems_come_back_as_they_were():
    p = problems.Problem("egg", "Egg 2 has 2 egg items.", "Remove it.", False, "base",
                         ("companions", 1), ("base", 2, "remove", ("exosuit", None, "Inventory",
                                                                    1)))
    assert problems.from_row(json.loads(json.dumps(problems.to_row(p)))) == p
    assert problems.from_row(["odd"]) is None


def test_a_detector_that_fails_never_stops_the_others(monkeypatch):
    def broken(look):
        raise KeyError("odd save")
    monkeypatch.setitem(problems.KINDS, "corvette", problems.Kind("corvette", broken))
    root = testing.obfuscated(tools_save("Main", [tool("Spark", 7), empty_tool(), tool("Late", 9)],
                                         [ship("Swift")], [False]))
    assert [p.kind for p in problems.check(look(root))] == ["multitools"]


def test_a_warning_has_no_fix():
    w = problems.Problem("rack", "words", "", True)
    with pytest.raises(EditError):
        problems.fix_edit({}, w)
    assert problems.unreadable().warning and not problems.unreadable().fix


# --- the page --------------------------------------------------------------------------------

def _troubled():
    """Egg 1 with no item, a damaged technology, a multi-tool after an empty place and a design
    no corvette uses: four problems."""
    root = tools_save("Troubled", [tool("Spark", 7), empty_tool(), tool("Late", 9)],
                      [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [egg("Kit", 1)] + [empty_egg() for _ in range(17)]
    psd["Inventory"] = dict(hold(), Slots=[slot("OXYGEN", 1, 250, 0, 0),
                                           slot("JET1", 5, 100, 1, 0, "Technology", damage=1.0)])
    psd["PersistentPlayerBases"] = [base("PlayerShipBase", MINE, 0, parts=4, ts=1_700_000_000)]
    return root


def _mystery():
    root = tools_save("Mystery", [tool("Spark", 7)], [ship("Swift")], [False])
    root["BaseContext"]["PlayerStateData"]["Inventory"] = dict(hold(), Slots=[
        slot("MYSTERY", 1, 1, 0, 0, "Product")])
    return root


@pytest.fixture
def window(tmp_path, monkeypatch):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _troubled(), name="Troubled", saved_at=1_790_000_000,
                             base_version=4233)
    testing.write_steam_save(live, 2, _mystery(), name="Mystery", saved_at=1_790_000_100,
                             base_version=4233)
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: asked.append(a[1]))
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        win.asked = asked
        try:
            yield win
        finally:
            close(win)


def _checked(window):
    page = window.show("problems")
    page.check_now()
    return page


def _of(page, slot_no):
    return [p for place, p in page.listed_problems() if place.slot == slot_no]


def _column(page, cid):
    """One column of the table, row by row as it shows them."""
    return [page.tree.set(iid, cid) for iid in page.tree.get_children()]


def _row(page, kind, slot_no=1):
    """The table's row of ``kind`` in save ``slot_no``, selected: (iid, place, problem)."""
    iid = next(i for i, (pl, p) in page.entries.items() if p.kind == kind and pl.slot == slot_no)
    page.tree.selection_set(iid)
    page._details()
    return (iid, *page.entries[iid])


def test_the_page_comes_after_history_and_before_changes(window):
    keys = [k for k, _label, _cls in window.page_defs]
    assert keys[keys.index("history") + 1:keys.index("history") + 3] == ["problems", "changes"]


def test_every_save_s_problems_are_rows_of_one_table_counted_in_the_page_list(window):
    """A table, its filters above it, the selected row's details below it."""
    page = _checked(window)
    assert sorted(p.kind for p in _of(page, 1)) == ["corvette", "damaged", "egg", "multitools"]
    (mystery,) = _of(page, 2)
    assert mystery.kind == "unknown" and mystery.warning
    saves = _column(page, "save")
    assert [s.split("  ")[0] for s in saves] == ["Troubled"] * 4 + ["Mystery"]
    assert _column(page, "mark") == ["(!)"] * 4 + ["(i)"]
    assert _column(page, "game") == ["Main game"] * 5
    assert sorted(_column(page, "asset")) == ["Corvette", "Egg", "Exosuit", "Item", "Multi-tool"]
    assert _column(page, "fix") == ["", "Yes", "Yes", "Yes", ""]       # the corvette: Go there
    what = dict(zip(_column(page, "asset"), _column(page, "what")))
    assert what["Exosuit"] == "Exosuit: 1 damaged technology."
    assert "2 saves checked: 4 problems, 1 warning." == page.state_line.cget("text")
    # "Problems (5)" = the problems, not the warnings, once checked
    assert window.nav_buttons["problems"].cget("text").strip() == "Problems (4)"


def test_fix_it_holds_the_right_change_and_writes_nothing(window):
    page = _checked(window)
    _iid, place, p = _row(page, "egg")
    assert page.fix_btn.instate(["!disabled"])
    data = Path(window.snapshot.live.saves[0].member.data_path)
    before = hashlib.sha256(data.read_bytes()).hexdigest()
    page.fix_btn.invoke()
    assert window.held.changes and "add the missing item of the egg 'Kit'" in \
        window.held.changes[-1].what
    assert hashlib.sha256(data.read_bytes()).hexdigest() == before   # held, not written
    page.check_now()                        # checked as held: that problem is gone
    assert "egg" not in [q.kind for q in _of(page, 1)]
    _row(page, "damaged")
    pump(window, lambda: not window.stale)
    page.fix_btn.invoke()
    assert "repair everything in Exosuit" in window.held.changes[-1].what
    assert len(window.held.changes) == 2


def test_a_warning_has_no_fix_it(window):
    from nms_savecraft.gui import itemactions, pages_problems
    page = _checked(window)
    _iid, _place, warning = _row(page, "unknown", 2)
    assert warning.warning and page.fix_btn.instate(["disabled"])
    assert itemactions.tip_of(page.fix_btn) == pages_problems.A_WARNING
    assert page.go_btn.instate(["!disabled"])
    assert page.fix_selected() is None and not window.held.changes


@pytest.mark.parametrize("kind, slot_no, target", [
    ("egg", 1, "companions"), ("damaged", 1, "inventories"), ("multitools", 1, "multitools"),
    ("corvette", 1, "shipslots"), ("unknown", 2, "inventories")])
def test_go_there_shows_the_page_with_the_save_chosen(window, kind, slot_no, target):
    page = _checked(window)
    _iid, place, _p = _row(page, kind, slot_no)
    page.go_btn.invoke()
    window.update()
    assert window.current == target
    shown = window.pages[target]
    if target == "companions":
        assert shown.shown == place and shown.chosen_tile == ("egg", 0)
    elif target == "inventories":
        assert shown.shown == place
        assert shown.container is not None and shown.container.field == "Inventory"
    elif target == "multitools":
        assert shown.shown == place
    else:
        assert shown.chosen() == place and shown.design == 0
    window.go_back()                        # Back returns to the Problems page
    assert window.current == "problems"


def test_the_page_s_name_has_no_count_before_the_check_or_with_no_problem(app):
    page = app.page("problems")
    page.count = None                       # before the first check
    page._mark_nav()
    assert app.nav_buttons["problems"].cget("text").strip() == "Problems"
    page.check_now()                        # the test world's saves have none
    assert page.count == 0 and page.listed_problems() == []
    assert app.nav_buttons["problems"].cget("text").strip() == "Problems"
    page = app.show("problems")
    assert page.state_line.cget("text") == "No problems found in 2 saves."
    assert page.tree.get_children() == () and page.filter_note.cget("text") == ""


def test_a_version_checked_once_is_kept_between_runs(window, tmp_path, monkeypatch):
    page = _checked(window)
    kept = json.loads((tmp_path / "cache" / "problems-v1.json").read_text(encoding="utf-8"))
    assert kept["signature"] == problems.signature(window.snapshot.data)
    assert len(kept["saves"]) == 2
    from nms_savecraft.gui import pages_problems
    read = []
    real = api.decode_save
    monkeypatch.setattr(pages_problems.api, "decode_save",
                        lambda *a, **k: read.append(1) or real(*a, **k))
    page.kept = pages_problems.load(tmp_path / "cache", page._signature)
    page.found = {}
    page.check_now()
    assert read == [] and len(page.listed_problems()) == 5
    assert {p.asset for _pl, p in page.listed_problems()} == {
        "Corvette", "Egg", "Exosuit", "Item", "Multi-tool"}     # kept with their assets


def test_the_check_reads_no_save_while_a_change_is_written(window):
    """As the Ship slots check: on Windows a save open for reading cannot be
    replaced, so the check waits while a change is planned or written."""
    import time
    page = window.page("problems")
    page.check_now()
    page.kept, page._held_kept = {}, {}         # every save read again
    window.working = True
    try:
        page.check()
        time.sleep(0.4)
        assert page._results.empty() and page.checking
    finally:
        window.working = False
    assert pump(window, lambda: not page.checking)
    assert len(page.listed_problems()) == 5


# --- edge cases ------------------------------------------------------------------------------

def test_a_corvette_s_designs_are_counted_as_they_are():
    from .test_corvettes import CORVETTE
    from .test_corvettes import save as bases_save
    ships = [ship("Swift"), ship("Hall", CORVETTE, 1_760_000_000)]
    designs = [base("PlayerShipBase", MINE, 1, parts=3, ts=1_700_000_000 + n) for n in range(3)]
    root = testing.obfuscated(bases_save("Main", ships, designs))
    (p,) = problems.corvettes(look(root))
    assert "has 3 designs; the game uses the first" in p.words


def test_an_egg_whose_item_is_only_in_the_grave_gets_no_fix_eggcheck_refuses():
    """Add its missing egg item used to be offered, and eggcheck always refuses it while
    a copy of the item is in the grave or a machine."""
    grave = dict(hold(), Slots=[egg_item(1, 0)])
    root = _eggs_root([egg("Kit", 1)], [], GraveInventory=grave, SpawnGrave=False)
    found = problems.check(look(root))
    (kit,) = [p for p in found if "'Kit'" in p.words]
    assert not kit.fix and not kit.warning and "can't fix it" in kit.words
    assert "grave" in kit.words


def test_fix_it_refuses_a_problem_the_save_no_longer_has():
    """A row shown before a held change could repair another ship. The fix is
    made only while the save as held still has that very problem."""
    root = _damaged_root()
    (p,) = problems.damaged(look(root))
    repaired = applied(root, problems.fix_edit(root, p))
    with pytest.raises(EditError, match="changed since it was checked"):
        problems.fix_edit(repaired, p)
    # the same place now another ship's: its words differ, so it is not repaired
    other = problems.Problem(p.kind, p.words.replace("Exosuit", "Ship 'Other'"), p.fix,
                             context=p.context, where=p.where, args=p.args)
    with pytest.raises(EditError, match="changed since it was checked"):
        problems.fix_edit(root, other)


def test_technology_not_installed_yet_is_only_a_warning():
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    root["BaseContext"]["PlayerStateData"]["Inventory"] = dict(hold(), Slots=[
        slot("JET2", 50, 100, 1, 0, "Technology", installed=False)])
    (p,) = problems.damaged(look(testing.obfuscated(root)))
    assert p.warning and not p.fix and "1 technology not installed yet" in p.words
    assert p.where == ("inventories", "exosuit", None, "Inventory")


def test_a_save_checked_by_a_replaced_check_is_not_read_twice(tmp_path, monkeypatch):
    """A check replaced by a new read used to throw its answers away, and the new one
    decoded the save the old one was decoding. Two checks at once read it once."""
    import threading
    import time

    from nms_savecraft import saveindex
    from nms_savecraft.gui import pages_problems
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _troubled(), name="Troubled", saved_at=1_790_000_000)
    place, member = next(saveindex.live_members([live]))
    real, decoded = pages_problems.problems.check, []

    def slow(look):
        decoded.append(1)
        time.sleep(0.4)
        return real(look)
    monkeypatch.setattr(pages_problems.problems, "check", slow)
    kept, held_kept, doing, got = {}, {}, {}, []
    threads = [threading.Thread(target=lambda: got.append(pages_problems.check_one(
        place, member, None, None, None, kept, held_kept, doing))) for _ in range(2)]
    for t in threads:
        t.start()
        time.sleep(0.05)
    for t in threads:
        t.join(10)
    assert decoded == [1] and len(got) == 2
    assert got[0][1] == got[1][1] and sorted(fresh for _k, _f, fresh in got) == [False, True]
    assert list(kept) == [got[0][0]] and doing == {}


def test_a_save_that_cannot_be_read_is_listed_as_a_warning_not_as_checked(window):
    """An unreadable save used to be counted as checked and never listed."""
    import dataclasses
    snap = window.snapshot
    readable, other = snap.live.saves
    page = window.show("problems")
    page.on_snapshot(dataclasses.replace(snap, live=dataclasses.replace(
        snap.live, saves=(readable,), unreadable=(other.place,))))
    page.check_now()
    (said,) = _of(page, 2)
    assert said.warning and "can't read this save" in said.words
    assert page.state_line.cget("text") == ("1 save checked: 4 problems, 0 warnings. 1 save "
                                            "can't be read.")
    assert _column(page, "save")[-1].startswith("Mystery")
    assert (_column(page, "game")[-1], _column(page, "asset")[-1]) == ("", "Save")
    assert window.nav_buttons["problems"].cget("text").strip() == "Problems (4)"


def test_the_check_looks_again_after_waiting_for_the_window_s_drawing(window):
    """Busy used to be looked at before the wait for the window's drawing (actions.busy
    holds it while it writes); a change begun meanwhile could find its save read."""
    import time
    page = window.page("problems")
    page.check_now()
    page.kept, page._held_kept = {}, {}         # every save read again
    drawing = window.quiet.held()
    drawing.__enter__()
    try:
        page.check()
        time.sleep(0.3)                         # the check waits for the drawing
        window.working = True                   # ... and a change begins meanwhile
    finally:
        drawing.__exit__(None, None, None)
    try:
        time.sleep(0.4)
        assert page._results.empty() and page.checking
    finally:
        window.working = False
    assert pump(window, lambda: not page.checking)
    assert len(page.listed_problems()) == 5


def test_a_fix_for_what_changed_since_says_so_and_checks_again(window):
    page = _checked(window)
    _iid, place, p = _row(page, "egg")
    page.fix_btn.invoke()                       # held: the egg has its item now
    assert pump(window, lambda: not window.stale)
    page._stop()
    page.checking = False
    assert page.fix(place, p) is None           # the row as it was shown before
    assert window.asked[-1] == problems.CHANGED
    assert page.checking                        # checked again
    assert len(window.held.changes) == 1


# --- other platforms ticked -------------------------------------------------------------------

@pytest.fixture
def two_platforms(tmp_path, monkeypatch):
    """Eight troubled Steam saves (a table taller than its view) and one GOG save."""
    from nms_savecraft import config
    steam = tmp_path / "NMS" / "st_76561198000000001"
    gog = tmp_path / "NMS" / "DefaultUser"
    for n in range(1, 9):
        testing.write_steam_save(steam, n, _troubled(), name=f"Troubled {n}",
                                 saved_at=1_790_000_000 + n)
    testing.write_steam_save(gog, 1, _mystery(), name="Mystery", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "nmsdata"))),
                       folders=[steam, gog], cache_dir=tmp_path / "cache", history=False,
                       watch=False, vault_root=tmp_path / "vault")
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def test_other_platforms_ticked_bring_the_table_to_its_top(two_platforms):
    """Ticking or unticking platforms resets the scrollbar, never scrolled below the rows."""
    window = two_platforms
    window.deiconify()
    window.geometry("1280x800+20+20")
    page = window.show("problems")
    page.check_now()
    tree = page.tree
    assert pump(window, lambda: tree.winfo_height() > 100)
    window.update()
    assert len(tree.get_children()) == 33 and float(tree.yview()[1]) < 1.0
    tree.yview_moveto(1.0)                      # scrolled to the bottom
    window.update()
    assert float(tree.yview()[0]) > 0.3
    page.filter.platforms["steam"].set(False)   # Steam unticked: one short save is left
    page.filter.changed()
    page.check_now()
    window.update()
    assert len(tree.get_children()) == 1
    assert tuple(float(v) for v in tree.yview()) == (0.0, 1.0)
    tree.yview_moveto(1.0)
    page.filter.platforms["steam"].set(True)    # ticked again: the long table, from its top
    page.filter.changed()
    page.check_now()
    window.update()
    assert len(tree.get_children()) == 33 and float(tree.yview()[0]) == 0.0


def test_a_save_too_old_to_change_with_nothing_else_is_not_listed(window):
    """A save too old to change is not listed when that is its only entry (a save
    a game before 7.00 made); with other entries the warning stays with them."""
    (old,) = problems.version(look({}, base_version=4100, newest=NEWEST))
    assert old.args == problems.TOO_OLD and problems.shown([old]) == []
    (between,) = problems.version(look({}, base_version=4236, newest=gamedata.SetInfo(
        "300", "7.20", (4233, 4240))))
    assert problems.shown([between]) == [between]           # not older: still said
    page = _checked(window)
    mystery = next(pl for pl in page.found if pl.slot == 2)
    unknown = page.found[mystery]
    page.found[mystery] = [old]
    page.fill()
    assert [pl.slot for pl, _p in page.listed_problems()] == [1, 1, 1, 1]
    assert page.state_line.cget("text") == "2 saves checked: 4 problems, 0 warnings."
    assert not any(s.startswith("Mystery") for s in _column(page, "save"))
    page.found[mystery] = [old] + unknown
    page.fill()
    assert [p for pl, p in page.listed_problems() if pl.slot == 2] == [old] + unknown


# --- a sortable, filterable table -------------------------------------------------------------

def test_a_heading_sorts_the_table_and_the_sort_is_kept(window):
    """The Problems table sorts by a heading."""
    from nms_savecraft.gui import pages_problems
    page = _checked(window)
    page.sorter.by("asset")
    assert _column(page, "asset") == ["Corvette", "Egg", "Exosuit", "Item", "Multi-tool"]
    page.sorter.by("asset")                     # again: the other way
    assert _column(page, "asset") == ["Multi-tool", "Item", "Exosuit", "Egg", "Corvette"]
    page.sorter.by("mark")                      # the warnings after the problems
    assert _column(page, "mark")[-1] == "(i)"
    page.sorter.by("asset")
    kept = json.loads(window.settings.problems_view)
    assert kept["sort"] == ["asset", False, 0]
    again = pages_problems.ProblemsPage(window.content, window)     # the next start's page
    try:
        assert again.sorter.state() == ("asset", False, 0)
    finally:
        again.destroy()
    window.clear_sort()                         # Clear sort: as the rows came
    assert page.sorter.state()[0] is None
    assert json.loads(window.settings.problems_view)["sort"][0] is None


def test_the_columns_widths_are_kept(window):
    from nms_savecraft.gui import pages_problems
    page = _checked(window)
    page.tree.col_weights["what"] = 777
    page._keep_view()
    assert json.loads(window.settings.problems_view)["weights"]["what"] == 777
    again = pages_problems.ProblemsPage(window.content, window)
    try:
        assert again.tree.col_weights["what"] == 777
    finally:
        again.destroy()


def test_the_save_filter_offers_the_saves_listed_and_shows_one(window):
    """Filterable by save."""
    page = _checked(window)
    values = list(page.save_box.cget("values"))
    assert values[0] == "All" and [v.split("  ")[0] for v in values[1:]] == ["Troubled",
                                                                             "Mystery"]
    page.save_box.set(values[2])
    page._filtered()
    assert [s.split("  ")[0] for s in _column(page, "save")] == ["Mystery"]
    kept = json.loads(window.settings.problems_view)["filters"]["save"]
    assert kept.endswith("|2")                  # by the save, not its words
    page.save_box.set("All")
    page._filtered()
    assert len(page.tree.get_children()) == 5


def test_the_asset_filter_offers_the_assets_that_occur(window):
    """Filterable by the kind of asset causing the trouble."""
    page = _checked(window)
    assert list(page.asset_box.cget("values")) == ["All", "Corvette", "Egg", "Exosuit", "Item",
                                                   "Multi-tool"]
    page.asset_box.set("Egg")
    page._filtered()
    assert _column(page, "asset") == ["Egg"]
    assert json.loads(window.settings.problems_view)["filters"]["asset"] == "Egg"


def test_the_game_filter_offers_the_games_that_occur(window):
    page = _checked(window)
    assert list(page.game_box.cget("values")) == ["All", "Main game"]
    mystery = next(pl for pl in page.found if pl.slot == 2)
    away = problems.Problem("expedition", "Its expedition part holds 1 ship: a new expedition "
                            "replaces that part, and what is in it is lost.", warning=True,
                            context="expedition", asset="Save")
    page.found[mystery] = page.found[mystery] + [away]
    page.fill()
    assert list(page.game_box.cget("values")) == ["All", "Main game", "Expedition"]
    page.game_box.set("Expedition")
    page._filtered()
    assert _column(page, "game") == ["Expedition"]
    page.game_box.set("Main game")
    page._filtered()
    assert set(_column(page, "game")) == {"Main game"} and len(_column(page, "game")) == 5


def test_show_lists_problems_or_warnings_only(window):
    from nms_savecraft.gui import pages_problems
    page = _checked(window)
    page.show_box.set(pages_problems.SHOW_PROBLEMS)
    page._filtered()
    assert _column(page, "mark") == ["(!)"] * 4
    page.show_box.set(pages_problems.SHOW_WARNINGS)
    page._filtered()
    assert _column(page, "mark") == ["(i)"]


def test_filters_that_hide_every_row_say_so(window):
    from nms_savecraft.gui import pages_problems
    page = _checked(window)
    page.save_box.set(list(page.save_box.cget("values"))[2])     # Mystery: a warning only
    page.show_box.set(pages_problems.SHOW_PROBLEMS)
    page._filtered()
    assert page.tree.get_children() == ()
    assert page.filter_note.cget("text").startswith("Nothing matches these filters: 5 rows")
    page.show_box.set(pages_problems.SHOW_BOTH)
    page._filtered()
    # one that hides some says how many
    assert len(page.tree.get_children()) == 1
    assert page.filter_note.cget("text") == ("Showing 1 of 5 rows: the filters hide the "
                                             "rest.")
    # Clear Filter: every filter back to All, every row again; greyed with none set
    assert not page.clear_filter_btn.instate(["disabled"])
    page.clear_filter_btn.invoke()
    assert len(page.tree.get_children()) == 5 and page.filter_note.cget("text") == ""
    assert page.save_box.get() == pages_problems.ALL
    assert page.clear_filter_btn.instate(["disabled"])


def test_a_filter_on_what_no_longer_occurs_lets_go(window):
    """A save whose last problem of that kind was fixed: every row again, never an empty table
    for a choice no longer offered."""
    page = _checked(window)
    page.asset_box.set("Egg")
    page._filtered()
    troubled = next(pl for pl in page.found if pl.slot == 1)
    page.found[troubled] = [p for p in page.found[troubled] if p.kind != "egg"]
    page.fill()
    assert page.asset_box.get() == "All" and len(page.tree.get_children()) == 4


def test_the_selected_row_is_shown_whole_below_the_table(window):
    from nms_savecraft.gui import itemactions, pages_problems
    from nms_savecraft.gui.widgets import Selectable
    page = _checked(window)
    assert page.detail_text.cget("text") == pages_problems.NOTHING_SELECTED
    assert isinstance(page.detail_text, Selectable)            # its words can be copied
    for button in (page.go_btn, page.fix_btn):
        assert button.instate(["disabled"])
        assert itemactions.tip_of(button) == pages_problems.SELECT_ONE
    _iid, _place, p = _row(page, "egg")
    assert page.detail_text.cget("text") == p.words + "\n\nFix it: Add its missing egg item."
    head = page.detail_head.cget("text")
    assert head.startswith("Troubled") and head.endswith("Main game - Egg")
    assert page.go_btn.instate(["!disabled"]) and page.fix_btn.instate(["!disabled"])
    # the game running: Fix it greyed, saying why
    window._running = True
    try:
        page.on_read_only()
        assert page.fix_btn.instate(["disabled"])
        assert itemactions.tip_of(page.fix_btn) == pages_problems.GAME_RUNS
    finally:
        window._running = False
        page.on_read_only()
    # the corvette's design: Go there, no fix
    _row(page, "corvette")
    assert page.fix_btn.instate(["disabled"]) and page.go_btn.instate(["!disabled"])
    assert itemactions.tip_of(page.fix_btn) == pages_problems.NO_FIX


def test_a_row_s_menu_and_its_double_click(window, monkeypatch):
    page = _checked(window)
    iid, place, _p = _row(page, "unknown", 2)
    menu = page._menu(iid)
    labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
    assert labels[0] == "Go there" and labels[1].startswith("Fix it: a warning")
    assert menu.entrycget(1, "state") == "disabled"
    egg_iid, _pl, _p = _row(page, "egg")
    menu = page._menu(egg_iid)
    assert [menu.entrycget(i, "label") for i in range(2)] == ["Go there", "Fix it"]
    # a double-click on a row: Go there
    monkeypatch.setattr(page.tree, "identify_region", lambda x, y: "cell")
    monkeypatch.setattr(page.tree, "identify_row", lambda y: iid)
    from types import SimpleNamespace
    assert page._double(SimpleNamespace(x=5, y=5)) == "break"
    assert window.current == "inventories" and window.pages["inventories"].shown == place


# --- selection and checks --------------------------------------------------------------------

def test_words_selected_in_the_details_stay_selected_while_the_check_runs(window):
    """A check's results come every moment after an Apply or a game save: the details' words
    are written again only when the selected row's words change."""
    page = _checked(window)
    _row(page, "egg")
    text = page.detail_text
    text.tag_add("sel", "1.0", "1.5")
    page._shown = None
    page.fill()                                 # results of a check come in
    page._details()
    assert text.tag_ranges("sel")
    _row(page, "damaged")                       # another row: its words
    assert "damaged technology" in text.cget("text") and not text.tag_ranges("sel")


def test_a_kept_save_filter_whose_save_has_no_row_lets_go_once_checked(window):
    """What the Save box shows is what filters: a save kept from the last start that has no
    row once every save is checked is let go, never jumped to when it gets a problem later."""
    from nms_savecraft import storage
    page = _checked(window)
    mystery = next(pl for pl in page.found if pl.slot == 2)
    page._kept_save = storage.key_of(mystery)  # as kept: its rows show, it is chosen again
    page.save_box.set("All")
    page._shown = None
    page.fill()
    assert page.save_box.get().startswith("Mystery")
    unknown = page.found[mystery]
    page.found[mystery] = []                    # its one row fixed
    page.save_box.set("All")
    page._shown = None
    page.fill()
    window.update()
    assert page._kept_save == "" and page.save_box.get() == "All"
    assert json.loads(window.settings.problems_view)["filters"]["save"] == ""
    page.found[mystery] = unknown               # a problem again: every save's rows stay
    page.fill()
    assert page.save_box.get() == "All" and len(page.tree.get_children()) == 5


def test_a_corvette_s_own_damaged_inventory_is_the_corvette_s():
    """As its lost authentication is: Asset = Corvette lists both."""
    from .test_corvettes import CORVETTE
    from .test_corvettes import save as bases_save
    hall, swift = ship("Hall", CORVETTE, 1_760_000_000), ship("Swift")
    for s in (hall, swift):
        s["Inventory"] = dict(hold(), Slots=[slot("JET1", 5, 100, 0, 0, "Technology",
                                                  damage=1.0)])
    root = testing.obfuscated(bases_save("Main", [swift, hall], [
        base("PlayerShipBase", MINE, 1, parts=3, ts=1_760_000_000)]))
    found = [p for p in problems.check(look(root)) if p.kind == "damaged"]
    assert sorted(p.asset for p in found) == ["Corvette", "Starship"]


# --- stuck as an orb -------------------------------------------------------------------------

def _orb_save(*, converted=True, end=1_000, start=True, flag=True, expedition=False):
    psd = {"OrbPlayer": flag, "ShipOwnership": [], "Multitools": []}
    root = {"CommonStateData": {"SaveName": "Orb", "SeasonData": {
        "SeasonId": 99, "StartAsOrb": start, "Stages": [{"Milestones": []}],
        "HasBeenConverted": converted, "EndTimeUTC": end}}}
    if expedition:
        root.update(ActiveContext="Season", BaseContext={"PlayerStateData": {
            "OrbPlayer": False, "ShipOwnership": [], "Multitools": []}},
            ExpeditionContext={"PlayerStateData": psd})
    else:
        root["BaseContext"] = {"PlayerStateData": psd}
    return json.loads(api.dumps_named(root))


def test_a_player_stuck_as_an_orb_after_its_expedition_is_a_problem_fixed_by_the_flag():
    """A save converted while its player was an
    orb keeps the season's data and the flag, and the game keeps the orb for good."""
    root = _orb_save()
    (p,) = problems.stuck_as_orb(look(root))
    assert not p.warning and p.asset == "Player" and p.words.startswith("Stuck as an orb")
    assert "Appearance Modifier" in p.words and "not tried in the game" in p.fix
    edit = problems.fix_edit(root, p)
    assert edit.changes and len(edit.changes) == 1 and "Not tried in the game" in edit.ask
    after = applied(root, edit)
    assert api.get(after, "BaseContext", "PlayerStateData", "OrbPlayer") is False
    # nothing else: the season's data as the game wrote it
    assert api.get(after, "CommonStateData", "SeasonData") == api.get(root, "CommonStateData",
                                                                      "SeasonData")
    assert problems.stuck_as_orb(look(after)) == []
    # not converted but past its end: the same; any season that starts as an orb, not one id
    (q,) = problems.stuck_as_orb(look(_orb_save(converted=False, end=1_000)))
    assert not q.warning and q.fix


def test_an_orb_while_its_expedition_runs_is_only_a_warning():
    root = _orb_save(converted=False, end=4_000_000_000, expedition=True)
    (p,) = problems.stuck_as_orb(look(root))
    assert p.warning and not p.fix and p.context == "expedition" and "milestone" in p.words
    with pytest.raises(EditError):
        problems.fix_edit(root, p)


def test_the_orb_flag_alone_or_a_season_with_no_orb_is_no_problem():
    assert problems.stuck_as_orb(look(_orb_save(start=False))) == []   # the game ignores it
    assert problems.stuck_as_orb(look(_orb_save(flag=False))) == []
    assert any(p.kind == "orb" for p in problems.check(look(_orb_save())))


def _gapped_rack(extra=None):
    from nms_savecraft import toolrack
    from .test_copies import TOOL
    tools = [json.loads(json.dumps(toolrack.EMPTY_RECORD)) for _ in range(5)]
    for n, seed in ((1, "0x5"), (3, "0x6")):            # places 2 and 4 filled: two gaps
        tools[n]["MultitoolData"]["Resource"]["Filename"] = TOOL
        tools[n]["MultitoolData"]["Seed"] = [True, seed]
        tools[n]["ArchivedName"] = f"Tool {seed}"
    if extra is not None:
        extra(tools)
    root = tools_save("Main", [tool("Spark", 7)], [ship("Swift")], [False])
    root["BaseContext"]["PlayerStateData"]["ArchivedMultitools"] = tools
    return testing.obfuscated(root)


def test_close_the_gap_moves_the_tools_down_in_order_and_asks_first():
    """GGF 2026-12-31: the rack gap is a suggestion; its fix moves the stored tools down, in
    their order, the empty places to the end; nothing else changes."""
    from nms_savecraft import toolrack
    root = _gapped_rack()
    (rack,) = [p for p in problems.storage_gaps(look(root)) if p.args[1] == "rack"]
    edit = problems.fix_edit(root, rack)
    assert edit.ask and "not tried in the game" in edit.ask.lower()
    after = applied(root, edit)
    r = toolrack.rack_of(after)
    assert not r.gap and [s.at for s in r.records] == [0, 1]
    assert [s.name for s in r.records] == ["Tool 0x5", "Tool 0x6"]     # in their order
    assert r.size == 5                                                # the list's size kept
    assert problems.storage_gaps(look(after)) == []


def test_a_place_that_only_looks_empty_is_never_written_over():
    from nms_savecraft import toolrack

    def stray(tools):                                   # place 1: no model, but a seed
        tools[0]["MultitoolData"]["Seed"] = [True, "0x9"]
    root = _gapped_rack(stray)
    with pytest.raises(EditError, match="Place 1 .* still holds something"):
        toolrack.close_gap(root)
