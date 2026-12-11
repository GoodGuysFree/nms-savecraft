"""What changed, in words, on the History page (a column of What changed for every line, so
that "changed companion" or "added" says what happened), and a saved location found again
elsewhere is one line, moved. Made-up assets and saves."""
from __future__ import annotations

from nms_save_vault.core import api, testing


def key(name):
    """The save's key of a readable field name, as the core hashes it."""
    return next(iter(testing.obfuscated({name: 0})))

from nms_savecraft import history
from nms_savecraft.saveindex import Facts


def _asset(kind, index, key, name="", model="M", cls=None, address=None, facts=None,
           where=None):
    return api.Asset("base", kind, index, where or ("BaseContext", "PlayerStateData", "X", index),
                     key, name, model, cls, None, 0 if address else None, address, facts or {})


def _location(index, address, position, name="DSV-5 Oshimanai", model="Freighter"):
    return _asset("location", index, f"{address}|{model}|{position}", name, model,
                  address=address, facts={"favourite": False})


# --- moved: one line -----------------------------------------------------------------------

def test_a_saved_location_found_at_another_place_is_one_moved_line():
    older = Facts((), ((_location(56, "0x0001DD00FD904034", "-3107,-8079,-1046"), "a"),), {})
    newer = Facts((), ((_location(57, "0x0000C600FD904035", "562,3750,-18506"), "b"),), {})
    (change,) = history.compare(older, newer)
    assert change.kind == "moved" and change.before.index == 56 and change.asset.index == 57
    assert history.what(change) == "to another system"


def test_one_moved_within_its_system_says_so():
    older = Facts((), ((_location(3, "0x0001DD00FD904034", "1,2,3"), "a"),), {})
    newer = Facts((), ((_location(3, "0x0001DD00FD904034", "9,9,9"), "b"),), {})
    (change,) = history.compare(older, newer)
    assert change.kind == "moved" and history.what(change) == "within its system"


def test_two_different_locations_are_not_one_moved():
    older = Facts((), ((_location(1, "0x01", "1,1,1", name="Home"), "a"),), {})
    newer = Facts((), ((_location(1, "0x02", "2,2,2", name="Away"), "b"),), {})
    assert sorted(c.kind for c in history.compare(older, newer)) == ["added", "removed"]
    nameless_old = Facts((), ((_location(1, "0x01", "1,1,1", name=""), "a"),), {})
    nameless_new = Facts((), ((_location(1, "0x02", "2,2,2", name=""), "b"),), {})
    assert sorted(c.kind for c in history.compare(nameless_old, nameless_new)) == [
        "added", "removed"]                                  # no name: nothing tells it is one


def _base(key, state_name="Joongx Prime", model="SpaceBase"):
    return _asset("base", 52, key, state_name, model, address="0x0001DD00FD904034",
                  facts={"parts": 120})


def test_a_base_found_again_in_its_system_is_the_same_base_not_moved():
    """A space station base listed as moved within its system: the game saved its height 2 mm
    lower (90.2598 -> 90.2578), and a base's key holds its exact position. A base cannot move:
    found again in its own system it is the same base, listed only when something else of it
    changed."""
    older = Facts((), ((_base("SpaceBase:aaa"), "s"),), {})
    newer = Facts((), ((_base("SpaceBase:bbb"), "s"),), {})
    assert history.compare(older, newer) == []
    changed = Facts((), ((_base("SpaceBase:bbb"), "s2"),), {})
    (change,) = history.compare(older, changed)
    assert change.kind == "changed" and change.before.key == "SpaceBase:aaa"


def test_a_saved_location_moved_within_its_system_still_says_so():
    older = Facts((), ((_location(3, "0x0001DD00FD904034", "1,2,3"), "a"),), {})
    newer = Facts((), ((_location(3, "0x0001DD00FD904034", "900,2,3"), "a"),), {})
    (change,) = history.compare(older, newer)
    assert change.kind == "moved" and history.what(change) == "within its system"


# --- added and removed: what it is ---------------------------------------------------------

def test_what_an_added_or_removed_asset_is():
    ship = _asset("ship", 2, "k1", cls="S")
    assert history.what(history.Change("added", ship)) == "slot 3, class S"
    corvette = _asset("corvette", 6, "k2", cls="C", facts={"layout_parts": 26})
    assert history.what(history.Change("added", corvette)) == "slot 7, class C, 26 parts"
    egg = _asset("egg", 0, "k3", model="FLYINGLIZARD", facts={"biome": "Lush", "type": "FlyingSnake"})
    assert history.what(history.Change("added", egg)) == "slot 1, Lush"
    base = _asset("base", 4, "k4", model="HomePlanetBase", facts={"parts": 1234})
    assert history.what(history.Change("removed", base, base)) == "1,234 parts"
    frigate = _asset("frigate", 0, "k5", cls="S", facts={"race": "Warriors", "expeditions": 42})
    assert history.what(history.Change("added", frigate)) == "slot 1, class S, 42 expeditions"
    pilot = _asset("pilot", 1, "k6", facts={"rank": 2})
    assert history.what(history.Change("added", pilot)) == "slot 2, rank 2"


# --- changed: the fields that differ -------------------------------------------------------

def _root(pet):
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {"Pets": [pet]}}})


#: The readable names of the made-up fields (the game data's save.keys gives them for real).
NAMES = {key(n): n for n in ["CustomName", "Scale", "Trust", "HasFur", "Traits",
                             *[f"Field{i}" for i in range(9)]]}


def test_what_changed_names_the_fields_with_short_values_and_skips_what_play_moves():
    where = ("BaseContext", "PlayerStateData", "Pets", 0)
    old = _root({"CustomName": "Rex", "Scale": 1.0, "Trust": 0.1, "HasFur": False,
                 "Traits": [0.1, 0.2, 0.3]})
    new = _root({"CustomName": "Rexy", "Scale": 1.25, "Trust": 0.9, "HasFur": True,
                 "Traits": [0.1, 0.5, 0.7]})
    pet = _asset("companion", 0, "k", where=where)
    said = history.what(history.Change("changed", pet, pet), old, new, names=NAMES.get)
    assert "custom name: Rex → Rexy" in said and "scale: 1 → 1.25" in said
    assert "has fur: no → yes" in said and "traits" in said
    assert "trust" not in said                       # Trust moves with play (the core's VOLATILE)


def test_what_changed_without_the_versions_read_says_nothing():
    pet = _asset("companion", 0, "k")
    assert history.what(history.Change("changed", pet, pet)) == ""


def test_many_changed_fields_are_cut_short():
    where = ("BaseContext", "PlayerStateData", "Pets", 0)
    old = _root({f"Field{n}": n for n in range(9)})
    new = _root({f"Field{n}": n + 1 for n in range(9)})
    pet = _asset("companion", 0, "k", where=where)
    said = history.what(history.Change("changed", pet, pet), old, new, names=NAMES.get)
    assert said.endswith("and 5 more") and said.count(";") == 3


# --- the page: a What changed column -------------------------------------------------------

from .test_gui import app, pump, save, world  # noqa: E402,F401 - the fixtures


def test_the_page_says_what_changed_in_its_own_column(app, tmp_path, monkeypatch):
    """The History page's comparison (as test_gui's): the ship renamed from Rust to Swift says
    so in What changed; the two versions are read for it."""
    from types import SimpleNamespace

    from nms_savecraft import rawview

    from .test_rawview import table_of
    older = save("First")
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Rust"
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    pid = next(c.playthrough for c in app.snapshot.index.copies)
    old = SimpleNamespace(valid=True, pid=pid, vid="old", meta_ts=1_700_000_000, play_time=3600,
                          name="First", data="save.hg", size_decompressed=0, base_version=4233)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [SimpleNamespace(id="e1", origin=None, members=[old])],
        read_file=lambda entry, path: data))
    monkeypatch.setattr(rawview, "names_of", lambda data: rawview.Names(table_of("Name")))
    page = app.show("history")
    page.on_snapshot(app.snapshot)
    page.tree.selection_set(["now", "v0"])
    page.compare()
    assert pump(app, lambda: page.what_pending is None)
    rows = [page.changes.set(i) for i in page.changes.get_children()]
    assert [(r["change"], r["name"], r["what"]) for r in rows] == [
        ("changed", "Swift", "name: Rust → Swift")]
    assert page.changes.heading("what", "text") == "What changed"


def _history_with_an_older_version(app, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nms_savecraft import rawview

    from .test_rawview import table_of
    older = save("First")
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Rust"
    where = tmp_path / "old" / "st_76561198000000001"
    testing.write_steam_save(where, 1, older, name="First")
    data = (where / "save.hg").read_bytes()
    pid = next(c.playthrough for c in app.snapshot.index.copies)
    old = SimpleNamespace(valid=True, pid=pid, vid="old", meta_ts=1_700_000_000, play_time=3600,
                          name="First", data="save.hg", size_decompressed=0, base_version=4233)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [SimpleNamespace(id="e1", origin=None, members=[old])],
        read_file=lambda entry, path: data))
    monkeypatch.setattr(rawview, "names_of", lambda data: rawview.Names(table_of("Name")))
    page = app.show("history")
    page.on_snapshot(app.snapshot)
    return page


def test_the_lists_show_before_the_versions_are_read_again_for_what_changed(
        app, tmp_path, monkeypatch):
    """Two versions selected on the History page used to take very long to show the changes
    on the right-side panels: the lists come from what is known of each version at
    once; reading both whole saves again for What changed goes on behind them."""
    import threading

    page = _history_with_an_older_version(app, tmp_path, monkeypatch)
    go = threading.Event()
    real = history.read_root
    monkeypatch.setattr(history, "read_root", lambda *a, **k: go.wait(30) and real(*a, **k))
    page.tree.selection_set(["now", "v0"])
    page.compare()
    rows = [page.changes.set(i) for i in page.changes.get_children()]
    assert [(r["change"], r["name"]) for r in rows] == [("changed", "Swift")]
    assert rows[0]["what"] == "reading..."
    assert page.note.cget("text").startswith("1 assets")
    go.set()
    assert pump(app, lambda: page.what_pending is None)
    (row,) = page.changes.get_children()
    assert page.changes.set(row, "what") == "name: Rust → Swift"


def test_what_changed_for_a_pair_no_longer_picked_is_dropped(app, tmp_path, monkeypatch):
    import threading

    page = _history_with_an_older_version(app, tmp_path, monkeypatch)
    go = threading.Event()
    real = history.read_root
    monkeypatch.setattr(history, "read_root", lambda *a, **k: go.wait(30) and real(*a, **k))
    page.tree.selection_set(["now", "v0"])
    page.compare()
    page.tree.selection_set(["now"])
    page._on_pick()                         # another pick: the comparison goes
    go.set()
    assert pump(app, lambda: page.what_pending is None)
    assert not page.changes.get_children()


# --- the words seen on real saves: counts, ownership, friendly names ----------------------

def _base_root(base):
    return testing.obfuscated({"BaseContext": {"PlayerStateData": {"PersistentPlayerBases": [base]}}})


BASE_NAMES = {key(n): n for n in ["Objects", "Owner", "UID", "TS", "Name", "Store", "Slots",
                                  "Amount", "Inventory_TechOnly", "Inventory_Cargo"]}


def test_a_list_that_grew_says_how_many_and_ownership_is_never_said():
    where = ("BaseContext", "PlayerStateData", "PersistentPlayerBases", 0)
    old = _base_root({"Objects": [{"Amount": 1}] * 2, "Owner": {"UID": "1", "TS": 5}})
    new = _base_root({"Objects": [{"Amount": 1}] * 3, "Owner": {"UID": "1", "TS": 9}})
    base = _asset("base", 0, "k", where=where)
    assert history.what(history.Change("changed", base, base), old, new,
                        names=BASE_NAMES.get) == "parts: 2 → 3"


def test_entries_changed_in_a_list_are_counted_with_friendly_names():
    where = ("BaseContext", "PlayerStateData", "PersistentPlayerBases", 0)
    slots = lambda *amounts: {"Slots": [{"Amount": a} for a in amounts]}   # noqa: E731
    old = _base_root({"Store": slots(1, 2, 3), "Inventory_TechOnly": slots(1),
                      "Inventory_Cargo": slots(5, 5)})
    new = _base_root({"Store": slots(1, 4, 6), "Inventory_TechOnly": slots(2),
                      "Inventory_Cargo": slots(5, 5)})
    tool = _asset("multitool", 0, "k", where=where)
    assert history.what(history.Change("changed", tool, tool), old, new,
                        names=BASE_NAMES.get) == "inventory (2 changed); technology (1 changed)"


def test_a_named_base_found_again_under_another_key_is_one_line():
    """A station base found again under another key in its own system is one line: the same
    base, changed (it did not move; it was "moved, within its system" before)."""
    station = lambda key_: _asset("base", 3, key_, "Ritiset Station", "PlayerSpaceStationBase",  # noqa: E731
                                  address="0x01", facts={"parts": 227})
    older = Facts((), ((station("a|1"), "x"),), {})
    newer = Facts((), ((station("a|2"), "y"),), {})
    (change,) = history.compare(older, newer)
    assert change.kind == "changed" and change.before.key == "a|1"


def test_fields_a_game_update_added_are_said_as_such():
    """A "changed companion" and "changed egg": a game update gave every
    companion and egg its pet battle fields; that is said once, not field by field."""
    where = ("BaseContext", "PlayerStateData", "Pets", 0)
    names = {key(n): n for n in ["PetBattlerLevel", "PetBattlerXP", "PetBattlerTreats", "Scale"]}
    old = _root({"Scale": 1.0})
    new = _root({"Scale": 1.0, "PetBattlerLevel": 1, "PetBattlerXP": 0, "PetBattlerTreats": [0]})
    pet = _asset("companion", 0, "k", where=where)
    said = history.what(history.Change("changed", pet, pet), old, new, names=names.get)
    assert said == "3 new pet battler fields the game added"   # their words in common
    grown = _root({"Scale": 2.0, "PetBattlerLevel": 1})
    said = history.what(history.Change("changed", pet, pet), old, grown, names=names.get)
    assert said == "scale: 1 → 2; 1 new field the game added (pet battler level)"
