"""Changes written to Xbox (Game Pass) saves end to end, the way the app writes them (changes
held, then Apply All Changes: writer.prepare_apply), through the core's Xbox edits (0.6.5.3), on
made-up Xbox saves (core testing.write_xbox_save, after 0.6.5.3) whose second copy (``xgs``)
the game keeps: a rename, two saves' changes applied together, a move between two Xbox saves
and a copy from a Steam save, each undone to the bytes it started from, every other save and
member left as it was; nothing applied over a save the game saved since, or while the Xbox app
is still syncing."""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, edits, held, writer
from nms_savecraft.saveindex import Place

from .test_gamedata import build_root
from .test_held import hold, on_disk, psd, save, ship


@pytest.fixture
def xbox(tmp_path):
    """An Xbox account with its second copy: slot 1 with both members (Manual the newer, the
    one the slot loads), slot 2 with its Auto member only."""
    apps = tmp_path / "SystemAppData"
    testing.write_xbox_save(apps, 1, save(), name="Main", saved_at=1_790_000_000, xgs=True)
    testing.write_xbox_save(apps, 1, save(), member=1, name="Main", saved_at=1_790_000_050,
                            xgs=True)
    acct = testing.write_xbox_save(apps, 2, save("Other", "Heron", tools=0), name="Other",
                                   saved_at=1_790_000_100, xgs=True)
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield acct, vault, Place(acct, "xbox", 1, "A"), Place(acct, "xbox", 2, "A")


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _twin(member) -> Path:
    """The game's second copy of an Xbox save ``member`` (its folder)."""
    acct = Path(member.data_path).parents[1]
    return acct.parent.parent / "xgs" / acct.name / member.xbox.identifier


def _members(place: Place) -> dict[str, tuple[str, str, str, str]]:
    """Each member of the slot at ``place`` by its Xbox name: its data and meta, then its
    second copy's (blob files take new names at each write: their contents are compared)."""
    slot = api.scan_save_dir(place.folder).slots[place.slot]
    out = {}
    for member in slot.present_members:
        twin = _twin(member)
        out[member.xbox.identifier] = (_sha(member.data_path), _sha(member.meta_path),
                                       _sha(twin / "data"), _sha(twin / "meta"))
    return out


def _data(place: Place) -> dict[str, tuple[str, str]]:
    """:func:`_members` without the metas: a write to a slot stamps both its members' metas
    with the time of the write (the one written the newer), so only their data is as it was."""
    return {name: (d, td) for name, (d, _m, td, _tm) in _members(place).items()}


def _back(place: Place, before: dict[str, tuple[str, str]], loaded: str) -> bool:
    """The slot at ``place`` loads the save ``loaded`` (its data's sha) again and every member
    it had (``before``: :func:`_data`) holds its data again. A write may fill the slot's empty
    member (the core does so on Steam too): that one is not asked after."""
    now = _data(place)
    return (_sha(writer.current_member(place).data_path) == loaded
            and all(now.get(name) == kept for name, kept in before.items()))


def _loaded(place: Place) -> str:
    return _sha(writer.current_member(place).data_path)


def _second_copy_in_step(place: Place) -> bool:
    """Every member of the slot at ``place`` and its second copy hold the same bytes."""
    return all(d == td and m == tm for d, m, td, tm in _members(place).values())


def _files(acct: Path) -> dict[str, str]:
    """Every file of the account folder and of its second copy, with its contents."""
    out = {}
    for top in (acct, acct.parent.parent / "xgs" / acct.name):
        for path in sorted(top.rglob("*")):
            if path.is_file():
                out[str(path.relative_to(top.parent.parent))] = _sha(path)
    return out


def _apply(store: held.Held, vault, acct) -> None:
    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[acct])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    store.clear()


def _undo_the_change(vault, acct) -> None:
    (change, *older) = writer.changes()         # newest first
    assert not older, "one change made: that one is undone"
    session, plan = writer.prepare_undo(change, vault_root=vault, live_dirs=[acct])
    assert not plan.blocked, writer.notices(plan)
    assert writer.undo(session, plan, change, plan.confirmations).status == "done"


def _tools(place) -> list[str]:
    return [a.name for a in api.assets_of(on_disk(place)) if a.kind == "multitool"]


def test_an_xbox_save_may_be_changed_now(xbox, tmp_path):
    _acct, _vault, one, _two = xbox
    data = build_root(tmp_path / "nmsdata")
    assert writer.readiness(one, writer.current_member(one), data) is None


def test_a_rename_is_written_to_the_save_the_slot_loads_and_its_second_copy_and_undone(xbox):
    acct, vault, one, two = xbox
    first, other = _data(one), _members(two)
    store = held.Held()
    hold(store, one, lambda root: edits.rename(root, ship(root), "Kestrel"))
    _apply(store, vault, acct)
    assert writer.current_member(one).xbox.identifier == "Slot1Manual"     # still the one loaded
    assert ship(on_disk(one)).name == "Kestrel" and _second_copy_in_step(one)
    after = _data(one)
    assert after["Slot1Auto"] == first["Slot1Auto"]             # the member not loaded: as was
    assert after["Slot1Manual"] != first["Slot1Manual"]
    assert _members(two) == other                               # another slot: untouched
    (change,) = writer.changes()
    assert (change["platform"], change["slot"], change["save"]) == ("xbox", 1, "Main")

    _undo_the_change(vault, acct)
    assert ship(on_disk(one)).name == "Swift"
    assert _data(one) == first and _second_copy_in_step(one) and _members(two) == other


def test_changes_held_for_two_xbox_saves_are_applied_as_one_write_and_undone(xbox):
    acct, vault, one, two = xbox
    first, other = _data(one), _data(two)
    loads = _loaded(one), _loaded(two)
    store = held.Held()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 900}))
    hold(store, two, lambda root: edits.rename_save(root, "Renamed"))
    _apply(store, vault, acct)
    assert api.get(psd(on_disk(one)), "Units") == 900
    assert writer.current_member(two).save_name == "Renamed"
    assert api.get(on_disk(two), "CommonStateData", "SaveName") == "Renamed"
    assert _second_copy_in_step(one) and _second_copy_in_step(two)

    _undo_the_change(vault, acct)
    assert _back(one, first, loads[0]) and _back(two, other, loads[1])
    assert _second_copy_in_step(one) and _second_copy_in_step(two)


def test_a_multitool_moves_between_two_xbox_saves_as_one_write_and_back(xbox):
    acct, vault, one, two = xbox
    first, other = _data(one), _data(two)
    loads = _loaded(one), _loaded(two)
    store = held.Held()
    tool = next(a for a in api.assets_of(on_disk(one)) if a.kind == "multitool" and a.index == 0)
    _arrive, made = writer.make_held_move(
        store, one, two, lambda s, t: copies.move_asset(s, tool, t, "base"), carries=tool)
    store.hold(made)
    _apply(store, vault, acct)
    assert "Tool 0" in _tools(two) and "Tool 0" not in _tools(one)
    assert _second_copy_in_step(one) and _second_copy_in_step(two)

    _undo_the_change(vault, acct)
    assert _back(one, first, loads[0]) and _back(two, other, loads[1])
    assert _second_copy_in_step(one) and _second_copy_in_step(two)


def test_a_multitool_copied_from_a_steam_save_lands_in_an_xbox_save(xbox, tmp_path):
    acct, vault, one, two = xbox
    first, other = _data(one), _data(two)
    loads = _loaded(one), _loaded(two)
    steam = tmp_path / "st_76561198000000001"
    testing.write_steam_save(steam, 1, save("Steam"), name="Steam")
    source = Place(steam, "steam", 1, "A")
    before = _sha(writer.current_member(source).data_path)
    tool = next(a for a in api.assets_of(on_disk(source)) if a.kind == "multitool")
    store = held.Held()
    hold(store, one, lambda root: copies.copy_asset(on_disk(source), tool, root, "base"),
         reads=[source])
    _apply(store, vault, acct)
    assert _tools(one) == ["Tool 0", "Tool 0"] and _second_copy_in_step(one)
    assert _sha(writer.current_member(source).data_path) == before     # the Steam save only read

    _undo_the_change(vault, acct)
    assert _back(one, first, loads[0]) and _back(two, other, loads[1])
    assert _second_copy_in_step(one) and _second_copy_in_step(two)


def test_changes_to_an_xbox_save_the_game_saved_since_are_not_applied(xbox):
    acct, vault, one, _two = xbox
    store = held.Held()
    hold(store, one, lambda root: edits.set_currencies(root, "base", {"Units": 10}))
    testing.write_xbox_save(acct.parent.parent, 1, save(), member=1, name="Main",
                            saved_at=1_790_000_500, xgs=True)       # the game saved it
    before = _files(acct)
    assert store.changed_on_disk() == [one]
    with pytest.raises(writer.HeldChanged):
        writer.prepare_apply(store, vault_root=vault, live_dirs=[acct])
    assert _files(acct) == before


def test_nothing_is_applied_while_the_xbox_app_is_still_syncing(xbox):
    acct, vault, one, _two = xbox
    store = held.Held()
    hold(store, one, lambda root: edits.rename(root, ship(root), "Kestrel"))
    now = time.time()
    os.utime(acct / "containers.index", (now, now))     # as the Xbox app writes it
    before = _files(acct)
    ready = writer.prepare_apply(store, vault_root=vault, live_dirs=[acct])
    assert ready.plan.blocked
    assert any("sync" in n.lower() for n in writer.notices(ready.plan))
    assert writer.write(ready, ready.plan.confirmations).status != "done"
    assert _files(acct) == before
