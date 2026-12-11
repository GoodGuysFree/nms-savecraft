"""Changes held until the user applies them all: made in memory and shown,
taken back newest first, written as one, and never applied over a save the game saved since.
Made-up saves in a temp folder, a vault started there."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, writer
from nms_savecraft.saveindex import Place

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def save(name="Main", ship_name="Swift", tools=1):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "PrimaryShip": 0, "PrimaryWeapon": 0,
        "ShipOwnership": [{"Name": ship_name,
                           "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]}}],
        "Multitools": [{"Name": f"Tool {i}", "Resource": {"Filename": TOOL if i < tools else "",
                                                           "Seed": [True, f"0x{i + 1}"]},
                        "Seed": [True, f"0x{i + 1}"]} for i in range(3)],
    }}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save(), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Other", "Heron", tools=0), name="Other",
                             saved_at=1_790_000_100)
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield live, vault, Place(live, "steam", 1, "A"), Place(live, "steam", 2, "A")


def on_disk(place):
    return api.read_member(writer.current_member(place)).root


def psd(root):
    return api.get(root, "BaseContext", "PlayerStateData")


def ship(root):
    return next(a for a in api.assets_of(root) if a.kind == "ship")


def hold(store, place, build, **kw):
    _edit, made = writer.make_held(store, place, build, **kw)
    store.hold(made)
    return made.change


def test_changes_are_held_in_memory_shown_and_written_only_when_applied(world):
    live, vault, one, _two = world
    before = (live / "save.hg").read_bytes()
    store = held.Held()
    hold(store, one, lambda root: edits.rename(root, ship(root), "Heron"))
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 900}))
    assert (live / "save.hg").read_bytes() == before                     # nothing written
    shown = store.root(one)
    assert api.get(psd(shown), "Units") == 900 and ship(shown).name == "Heron"
    assert [a.name for a, _s in store.facts(one).assets if a.kind == "ship"] == ["Heron"]
    assert store.places() == [one] and len(store) == 2

    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    store.clear()
    now = on_disk(one)
    assert api.get(psd(now), "Units") == 900 and ship(now).name == "Heron"
    (change,) = writer.changes()                 # one write: one undo puts both back
    assert change["what"].startswith("2 changes: rename ship 'Swift' to 'Heron'")
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[live])
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"
    assert (live / "save.hg").read_bytes() == before


def test_undo_takes_back_the_newest_held_change_first(world):
    _live, _vault, one, two = world
    store = held.Held()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 10}))
    hold(store, two, lambda root: edits.rename_save(root, "Renamed"))
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 20}))
    assert api.get(psd(store.root(one)), "Units") == 20
    assert store.undo().what.startswith("set")
    assert api.get(psd(store.root(one)), "Units") == 10 and store.save_name(two) == "Renamed"
    store.undo()
    assert not store.holds(two) and store.root(two) is None
    store.undo()
    assert not store and store.places() == [] and store.undo() is None


def test_a_move_between_two_saves_is_held_and_applied_as_one_write(world):
    live, vault, one, two = world
    store = held.Held()
    root = store.root(one) or on_disk(one)
    tool = next(a for a in api.assets_of(root) if a.kind == "multitool" and a.index == 0)
    hold(store, one, lambda r: edits.rename(r, next(a for a in api.assets_of(r)
                                                     if a.kind == "multitool" and a.index == 0),
                                             "Sparky"))
    renamed = next(a for a in api.assets_of(store.root(one))
                   if a.kind == "multitool" and a.index == 0)
    _arrive, made = writer.make_held_move(
        store, one, two, lambda s, t: copies.move_asset(s, renamed, t, "base"))
    store.hold(made)
    assert store.places() == [one, two]
    assert [a.name for a in api.assets_of(store.root(two)) if a.kind == "multitool"] == ["Sparky"]
    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert [a.name for a in api.assets_of(on_disk(two)) if a.kind == "multitool"] == ["Sparky"]
    assert "Sparky" not in [a.name for a in api.assets_of(on_disk(one)) if a.kind == "multitool"]
    assert tool.name == "Tool 0"


def test_changes_to_a_save_the_game_saved_since_are_not_applied(world):
    live, vault, one, two = world
    store = held.Held()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 10}))
    hold(store, two, lambda root: edits.rename_save(root, "Kept"))
    testing.write_steam_save(live, 1, save(), member=1, name="Main", saved_at=1_790_000_500)
    assert store.changed_on_disk() == [one]
    with pytest.raises(writer.HeldChanged) as caught:
        writer.prepare_apply(store, vault_root=vault, live_dirs=[live])
    assert caught.value.places == [one]
    assert [c.what for c in store.drop(caught.value.places)][0].startswith("set")
    assert store.places() == [two] and store.save_name(two) == "Kept"


def test_a_later_change_made_from_a_dropped_one_is_dropped_too(world):
    live, _vault, one, two = world
    store = held.Held()
    hold(store, two, lambda root: edits.rename_save(root, "First"))         # kept
    root = on_disk(one)
    tool = next(a for a in api.assets_of(root) if a.kind == "multitool" and a.index == 0)
    _arrive, made = writer.make_held_move(store, one, two,
                                          lambda s, t: copies.move_asset(s, tool, t, "base"))
    store.hold(made)
    hold(store, two, lambda root: edits.rename_save(root, "Third"))         # after the move
    dropped = store.drop([one])
    assert len(dropped) == 2 and store.save_name(two) == "First" and len(store) == 1


def test_a_change_that_changes_nothing_is_refused(world):
    _live, _vault, one, _two = world
    store = held.Held()
    with pytest.raises(edits.EditError):
        hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 5}))
    assert not store and not store.holds(one)


def test_the_newest_change_s_marks_are_apart_from_the_older_ones(world):
    _live, _vault, one, two = world
    store = held.Held()
    hold(store, one, lambda root: edits.rename(root, ship(root), "Heron"))
    hold(store, two, lambda root: edits.rename_save(root, "New"), marks=[("CommonStateData",)])
    newest, older = store.marks()
    assert (two, ("CommonStateData",)) in newest and all(p == two for p, _m in newest)
    assert any(p == one and m[:3] == ("BaseContext", "PlayerStateData", "ShipOwnership")
               for p, m in older)


def test_nothing_held_is_nothing_to_apply(world):
    live, vault, _one, _two = world
    with pytest.raises(edits.EditError):
        writer.prepare_apply(held.Held(), vault_root=vault, live_dirs=[live])


def test_changes_that_cancel_out_on_one_save_leave_it_out_of_the_write(world):
    """Units 5 -> 900 -> 5 on one save made the core refuse the whole write
    ("the edits change nothing"), so nothing could ever be applied."""
    live, vault, one, two = world
    store = held.Held()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 900}))
    hold(store, two, lambda root: edits.rename_save(root, "Applied"))
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 5}))
    assert store.changed_places() == [two]
    before = (live / "save.hg").read_bytes()
    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[live])
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    assert api.scan_save_dir(live).slots[2].newest.save_name == "Applied"
    assert (live / "save.hg").read_bytes() == before


def test_a_save_that_gives_something_away_is_written_after_the_one_that_receives_it(world):
    """A rename in the first save, then a move out of it: first touched is not
    the order to write in. A crash between the two must leave a copy in both, never none."""
    _live, _vault, one, two = world
    store = held.Held()
    hold(store, one, lambda root: edits.rename_save(root, "Giver"))
    root = store.root(one)
    tool = next(a for a in api.assets_of(root) if a.kind == "multitool" and a.index == 0)
    _arrive, made = writer.make_held_move(store, one, two,
                                          lambda s, t: copies.move_asset(s, tool, t, "base"))
    store.hold(made)
    assert store.places() == [one, two] and store.write_order() == [two, one]


def test_a_save_that_cannot_be_looked_at_for_a_moment_keeps_its_changes(world, monkeypatch):
    """One failed look (a sharing violation) used to drop the changes for good."""
    _live, _vault, one, _two = world
    store = held.Held()
    hold(store, one, lambda root: edits.rename_save(root, "Kept"))

    def busy(folder):
        raise OSError(32, "The file is in use")
    monkeypatch.setattr(api, "scan_save_dir", busy)
    assert store.changed_on_disk() == []


def test_older_marks_follow_their_item_when_a_later_change_takes_one_out_before_it(world):
    """A mark is a place in a list as the change saw it; a later removal before
    it moves the item up one."""
    live, _vault, one, _two = world
    testing.write_steam_save(live, 1, save(tools=3), name="Main", saved_at=1_790_000_200)
    store = held.Held()
    tools = [a for a in api.assets_of(on_disk(one)) if a.kind == "multitool"]
    assert [t.index for t in tools] == [0, 1, 2]
    hold(store, one, lambda r: edits.rename(r, next(a for a in api.assets_of(r)
                                                     if a.kind == "multitool" and a.index == 2),
                                             "Third"))
    tool0 = next(a for a in api.assets_of(store.root(one)) if a.kind == "multitool" and a.index == 0)
    psd_ = ("BaseContext", "PlayerStateData")
    _edit, made = writer.make_held(store, one, lambda r: edits.Edit(
        "take the first tool out", (api.Remove(psd_ + ("Multitools", 0)),)))
    store.hold(made)
    newest, older = store.marks()
    assert (one, psd_ + ("Multitools", 1, "Name")) in older          # "Third" is at 1 now
    assert (one, psd_ + ("Multitools", 2, "Name")) not in older
    assert tool0.name == "Tool 0"


def test_f1_a_read_s_stamp_names_the_changes_held_since_it(world):
    """The window's read keeps which state of each save it showed; the batches held
    since are the ones that moved what it shows. A state taken back is none."""
    _live, _vault, one, two = world
    store = held.Held()
    assert store.stamp() == {} and store.since(one, {}) == []
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 10}))
    read = store.stamp()
    hold(store, two, lambda root: edits.rename_save(root, "Renamed"))
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 20}))
    assert len(store.since(one, read)) == 1 and len(store.since(one, {})) == 2
    assert len(store.since(two, read)) == 1 and store.since(two, store.stamp()) == []
    store.undo()
    assert store.since(one, read) == []
    store.undo()
    store.undo()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 30}))
    assert store.since(one, read) is None           # that state was taken back
