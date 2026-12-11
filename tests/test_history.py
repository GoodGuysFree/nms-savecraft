"""A save's versions in the vault and what differs between two: assets that came, went or
changed, and item totals, from made-up saves in a fake vault."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import history
from nms_savecraft.saveindex import facts_of

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"


def slot(item, amount, x, kind="Substance"):
    return {"Type": {"InventoryType": kind}, "Id": f"^{item}", "Amount": amount,
            "MaxAmount": 9999, "Index": {"X": x, "Y": 0}}


def save(ships, oxygen, extra=()):
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "ShipOwnership": [{"Name": n, "Resource": {"Filename": SHIP, "Seed": [True, f"0x{s:X}"]}}
                          for n, s in ships],
        "Inventory": {"Slots": [slot("OXYGEN", oxygen, 0), *extra]}}}}


def data_of(tmp_path, root, n):
    where = tmp_path / f"v{n}" / "st_76561198000000001"
    testing.write_steam_save(where, 1, root, name="Main")
    return (where / "save.hg").read_bytes()


def member(vid, pid, ts, play=0, valid=True):
    return SimpleNamespace(valid=valid, pid=pid, vid=vid, meta_ts=ts, play_time=play, name="Main",
                           data=vid, size_decompressed=0, base_version=4233)


def test_the_versions_of_a_playthrough_newest_first_without_staged_edits(monkeypatch):
    entries = [SimpleNamespace(id="e1", origin=None, members=[member("a", "p", 100), member("b", "p", 300)]),
               SimpleNamespace(id="e2", origin=None, members=[member("a", "p", 100), member("c", "q", 200)]),
               SimpleNamespace(id="e3", origin={"edit_of": "a", "made_by": "nms-savecraft 0"},
                               members=[member("d", "p", 400)])]
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(entries=lambda: entries))
    found = history.versions("p")
    assert [(v.vid, v.saved_at, v.entry) for v in found] == [("b", 300, "e1"), ("a", 100, "e1")]
    assert {v.base_version for v in found} == {4233}       # the game version reaches the page


def test_no_vault_means_no_versions(monkeypatch):
    def gone(root=None, **kw):
        raise api.StoreUnavailable("no vault")
    monkeypatch.setattr(api, "open_vault", gone)
    assert history.versions("p") == []


def test_two_versions_compared_asset_by_asset_and_item_by_item(tmp_path):
    older = facts_of(data_of(tmp_path, save([("Swift", 0x51), ("Mule", 0x52)], 100), 0))
    newer = facts_of(data_of(tmp_path, save([("Swift II", 0x51), ("Heron", 0x60)], 250,
                                            [slot("CARBON", 7, 1)]), 1))
    changes = [(c.kind, c.asset.name) for c in history.compare(older, newer)]
    assert changes == [("added", "Heron"), ("removed", "Mule"), ("changed", "Swift II")]
    assert history.compare(older, older) == []
    assert history.item_changes(older, newer) == [("OXYGEN", "Substance", 100, 250),
                                                  ("CARBON", "Substance", 0, 7)]


def test_a_version_is_read_from_the_vault_and_cached(tmp_path, monkeypatch):
    data = data_of(tmp_path, save([("Swift", 0x51)], 100), 0)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        read_file=lambda entry, path: data))
    version = history.Version("x", 1, 2, "Main", "e1", "save.hg", 0)
    facts = history.read(version, cache_dir=tmp_path / "cache")
    assert [a.name for a, _s in facts.assets] == ["Swift"]
    assert len(list((tmp_path / "cache").glob("*.json"))) == 1



def test_an_edited_version_that_was_written_stays_in_the_history(monkeypatch):
    staged = SimpleNamespace(id="e3", origin={"edit_of": "a", "made_by": "nms-savecraft 0"},
                             members=[member("d", "p", 400), member("e", "p", 500)])
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(entries=lambda: [staged]))
    monkeypatch.setattr(api, "open_history", lambda root=None: SimpleNamespace(
        made_by=lambda app: {"d"} if app == "nms-savecraft" else set()))
    assert [v.vid for v in history.versions("p")] == ["d"]      # "e" was planned, never written


def test_a_version_gone_from_the_vault_is_a_store_error(monkeypatch):
    def gone(entry, path):
        raise KeyError(entry)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(read_file=gone))
    with pytest.raises(api.StoreError):
        history.read(history.Version("x", 1, 2, "Main", "e9", "save.hg", 0))


def test_a_change_keeps_what_the_older_version_held(tmp_path):
    older = facts_of(data_of(tmp_path, save([("Swift", 0x51), ("Mule", 0x52)], 100), 0))
    newer = facts_of(data_of(tmp_path, save([("Swift II", 0x51), ("Heron", 0x60)], 100), 1))
    held = {c.kind: (c.asset.name, c.before.name if c.before else None)
            for c in history.compare(older, newer)}
    assert held == {"added": ("Heron", None), "removed": ("Mule", "Mule"),
                    "changed": ("Swift II", "Swift")}


def test_a_version_s_whole_save_is_read_for_a_copy(tmp_path, monkeypatch):
    data = data_of(tmp_path, save([("Swift", 0x51), ("Mule", 0x52)], 100), 0)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        read_file=lambda entry, path: data))
    root = history.read_root(history.Version("x", 1, 2, "Main", "e1", "save.hg", 0, 4233))
    assert [a.name for a in api.assets_of(root) if a.kind == "ship"] == ["Swift", "Mule"]

    def gone(entry, path):
        raise KeyError(entry)
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(read_file=gone))
    with pytest.raises(api.StoreError):
        history.read_root(history.Version("x", 1, 2, "Main", "e9", "save.hg", 0, 4233))


def test_only_a_version_of_the_newest_game_is_taken_from(tmp_path):
    from nms_savecraft import writer

    from .test_gamedata import build_root
    data = build_root(tmp_path / "nmsdata")
    assert writer.version_readiness(4233, data) is None
    assert "7.13" in writer.version_readiness(4232, data)
    assert writer.version_readiness(0, data) is not None          # unknown: refused
    assert writer.version_readiness(4233, None) is not None       # no game data: refused


def test_copies_alike_are_paired_by_their_state_then_their_name(tmp_path):
    """They were paired in list order, so with Alpha gone the
    comparison said Beta was removed and Beta changed into Alpha."""
    from nms_save_vault.core import api as core_api

    from nms_savecraft.saveindex import Facts

    def ship_asset(name, index):
        return core_api.Asset("base", "ship", index, ("x", index), "k", name, "M", "C", False,
                              None, None, {})

    older = Facts((), ((ship_asset("Alpha", 1), "a"), (ship_asset("Beta", 2), "b")), {})
    newer = Facts((), ((ship_asset("Beta", 1), "b"),), {})
    found = history.compare(older, newer)
    assert [(c.kind, c.asset.name) for c in found] == [("removed", "Alpha")]


def test_copies_alike_without_names_are_paired_by_place(tmp_path):
    """"" matched "" by name, so nameless copies (pilots always) were still paired
    in list order: the pilot at 0 went, the one at 3 changed, and compare said the opposite."""
    from nms_save_vault.core import api as core_api

    from nms_savecraft.saveindex import Facts

    def pilot(index):
        return core_api.Asset("base", "pilot", index, ("x", index), "k", "", "M", None, None,
                              None, None, {})

    older = Facts((), ((pilot(0), "a"), (pilot(3), "b")), {})
    newer = Facts((), ((pilot(3), "b2"),), {})
    found = history.compare(older, newer)
    assert sorted((c.kind, c.asset.index, c.before.index) for c in found) == [
        ("changed", 3, 3), ("removed", 0, 0)]


def test_a_version_kept_again_says_the_latest_time(monkeypatch):
    """Nothing showed as kept at 15:30: the copy kept before the 15:30 write
    was the same as one kept at 14:07, and Kept showed 14:07."""
    entries = [SimpleNamespace(id="e1", origin=None, created_local="2026-11-28T14:07:10",
                               members=[member("a", "p", 100)]),
               SimpleNamespace(id="e2", origin=None, created_local="2026-11-28T15:30:20",
                               members=[member("a", "p", 100)])]
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(entries=lambda: entries))
    assert [v.kept for v in history.versions("p")] == ["2026-11-28T15:30:20"]
