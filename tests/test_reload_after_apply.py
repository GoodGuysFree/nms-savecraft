"""After Apply All Changes the window read every vault version again, though only the versions
just written were new (3.5 s on a real vault, 85% of it the history). A version is
named by its data's SHA-256, so what an earlier read learned of it stays true: a read that
follows one folds in only the versions that read had not, and reads them all again only when
one it had is gone. The past changes scan each save folder once, and hash a save file only
when it changed. Made-up saves and vaults."""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from types import SimpleNamespace

from nms_save_vault.core import api, testing

from nms_savecraft import assets, visited, writer

from .test_assets import OTHER, save, ship, version
from .test_assets import folder  # noqa: F401 - the fixture


class _Vault:
    """``api.open_vault`` for a vault whose one entry holds ``versions`` ((vid, pid, data)),
    which a test changes between reads; ``failing`` vids cannot be read."""

    def __init__(self, monkeypatch):
        self.versions: list[tuple[str, str, bytes]] = []
        self.failing: set[str] = set()
        self.read: list[str] = []
        monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: self)
        monkeypatch.setattr(assets, "cached_facts", lambda vid, cache_dir: None)

    def entries(self):
        members = [SimpleNamespace(valid=True, pid=pid, vid=vid, data=vid, size_decompressed=0)
                   for vid, pid, _data in self.versions]
        return [SimpleNamespace(id="e1", members=members)]

    def read_file(self, entry_id, path):
        self.read.append(path)
        if path in self.failing:
            raise api.StoreError("cannot read it now")
        return next(data for vid, _pid, data in self.versions if vid == path)


def _pid(folder):
    return next(c for c in assets.scan([folder], history=False).copies
                if c.place.slot == 1).playthrough


def _renamed(tmp_path, *names):
    root = save("First", *(ship(n) for n in names), galaxy=2)
    root["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [    # its systems
        visited.encode((0x6E9, 1, 0x140, 0x22F), (2,))]
    return version(tmp_path / "versions", root)


def _same(a, b):
    """Two indexes hold the same history: the states of every asset and the systems seen."""
    assert {k: set(v) for k, v in a._states.items()} == {k: set(v) for k, v in b._states.items()}
    norm = lambda s: {p: sorted(map(repr, rows)) for p, rows in s.items()}  # noqa: E731
    assert norm(a.systems) == norm(b.systems)


def test_a_read_after_one_reads_only_the_vault_versions_that_one_had_not(folder, tmp_path,
                                                                         monkeypatch):
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old")), ("v2", pid, _renamed(tmp_path, "Older"))]
    first = assets.scan([folder])
    assert sorted(vault.read) == ["v1", "v2"] and first.vault == assets.VAULT_READ
    vault.read.clear()
    vault.versions.append(("v3", pid, _renamed(tmp_path, "Newest")))     # an Apply wrote it
    done = []
    after = assets.scan([folder], since=first, progress=lambda n, total: done.append((n, total)))
    assert vault.read == ["v3"] and done == [(1, 1)]                     # only the new one
    vault.read.clear()
    _same(after, assets.scan([folder]))                                 # as a read from scratch
    assert sorted(vault.read) == ["v1", "v2", "v3"]


def test_a_version_gone_from_the_vault_means_every_version_is_read_again(folder, tmp_path,
                                                                        monkeypatch):
    """Thinning the vault, or another vault: what the earlier read had may be gone."""
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old")), ("v2", pid, _renamed(tmp_path, "Older"))]
    first = assets.scan([folder])
    vault.versions = vault.versions[1:]
    vault.read.clear()
    after = assets.scan([folder], since=first)
    assert vault.read == ["v2"]
    _same(after, assets.scan([folder]))
    old = [k for k, v in first._states.items() if len(v) > len(after._states.get(k, ()))]
    assert old                                                          # "Old" is no state now


def test_the_earlier_read_is_never_changed(folder, tmp_path, monkeypatch):
    """The window still shows the earlier read while the next one runs."""
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old"))]
    first = assets.scan([folder])
    states = copy.deepcopy(first._states)
    systems = copy.deepcopy(first.systems)
    vault.versions.append(("v2", pid, _renamed(tmp_path, "Newer")))
    after = assets.scan([folder], since=first)
    assert first._states == states and first.systems == systems
    assert after._states != first._states


def test_a_version_that_could_not_be_read_is_tried_again(folder, tmp_path, monkeypatch):
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old")), ("v2", pid, _renamed(tmp_path, "Older"))]
    vault.failing = {"v2"}
    first = assets.scan([folder])
    vault.failing.clear()
    vault.read.clear()
    after = assets.scan([folder], since=first)
    assert vault.read == ["v2"]
    _same(after, assets.scan([folder]))


def test_an_earlier_read_without_the_vault_s_history_is_no_start(folder, tmp_path,
                                                                 monkeypatch):
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old"))]
    off = assets.scan([folder], history=False)
    assert assets.scan([folder], since=off).vault == assets.VAULT_READ and vault.read == ["v1"]
    vault.read.clear()
    unknown = assets.AssetIndex(off.copies, (), assets.VAULT_READ, {("x",): {"y"}})
    after = assets.scan([folder], since=unknown)            # it says not what it read
    assert vault.read == ["v1"] and ("x",) not in after._states


def test_the_systems_of_a_version_are_never_counted_twice(folder, tmp_path, monkeypatch):
    vault = _Vault(monkeypatch)
    pid = _pid(folder)
    vault.versions = [("v1", pid, _renamed(tmp_path, "Old"))]
    first = assets.scan([folder])
    again = assets.scan([folder], since=first)
    third = assets.scan([folder], since=again)
    assert first.systems and {p: len(r) for p, r in third.systems.items()} == \
        {p: len(r) for p, r in first.systems.items()}
    _same(third, first)


class _Entries(_Vault):
    """A vault of several entries: ``entries_`` [(entry id, [(vid, pid, data, meta time)])]."""

    def __init__(self, monkeypatch):
        super().__init__(monkeypatch)
        self.entries_: list = []

    def entries(self):
        return [SimpleNamespace(id=eid, members=[
            SimpleNamespace(valid=True, pid=pid, vid=vid, data=vid, size_decompressed=0,
                            meta_ts=ts) for vid, pid, _data, ts in members])
            for eid, members in self.entries_]

    def read_file(self, entry_id, path):
        self.read.append(path)
        if path in self.failing:
            raise api.StoreError("cannot read it now")
        return next(d for _e, ms in self.entries_ for vid, _p, d, _t in ms if vid == path)


def _rows(index, pid):
    return [(r["time"], tuple(r["visited"]["base"])) for r in index.systems.get(pid, [])]


def test_a_version_two_entries_hold_is_read_from_the_entry_a_full_read_takes(
        folder, tmp_path, monkeypatch):
    """One version in two entries with other save times (a move stamps a new
    time on unchanged data); the older entry thinned, a full read takes the newer one's time:
    so must the read that follows."""
    vault = _Entries(monkeypatch)
    pid = _pid(folder)
    x = _renamed(tmp_path, "Old")
    vault.entries_ = [("e1", [("X", pid, x, 100)]), ("e2", [("X", pid, x, 500)])]
    first = assets.scan([folder])
    vault.entries_ = vault.entries_[1:]
    assert _rows(assets.scan([folder], since=first), pid) == _rows(assets.scan([folder]), pid)


def test_the_systems_keep_the_vault_s_order_as_a_full_read_does(folder, tmp_path,
                                                                monkeypatch):
    """Rows of one time (0: a version that does not say when it was saved) are
    merged in the vault's order, the first naming the system; a version read late (it could
    not be read before) takes its place in that order, not the end."""
    vault = _Entries(monkeypatch)
    pid = _pid(folder)

    def at(system):
        root = save("First", ship("S"), galaxy=2)
        root["BaseContext"]["PlayerStateData"]["VisitedSystems"] = [visited.encode(system, (2,))]
        return version(tmp_path / "versions", root)
    vault.entries_ = [("e1", [("A", pid, at((0x111, 1, 0x10, 0x20)), None)]),
                      ("e2", [("B", pid, at((0x222, 1, 0x10, 0x20)), None)])]
    vault.failing = {"A"}
    first = assets.scan([folder])
    vault.failing = set()
    assert _rows(assets.scan([folder], since=first), pid) == _rows(assets.scan([folder]), pid)


# --- the window: a full read starts from the last one -----------------------------------------

def test_the_loader_hands_the_last_index_on_and_a_light_read_keeps_what_it_read(
        world, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import loader
    live, settings, cache = world
    given = []
    real = assets.scan

    def scan(*a, **kw):
        given.append(kw.get("since"))
        return real(*a, **kw)
    monkeypatch.setattr(assets, "scan", scan)
    monkeypatch.setattr(assets, "_read_history", lambda *a, **kw: assets.VAULT_READ)
    first = loader.load(settings, cache, folders=[live], history=True)
    light = loader.load(settings, cache, folders=[live], history=True, earlier=first)
    assert light.index._seen == first.index._seen                # still says what was read
    loader.load(settings, cache, folders=[live], history=True, since=light.index)
    assert given[-1] is light.index


def test_the_window_hands_its_last_index_to_a_full_read(app, monkeypatch):  # noqa: F811
    from nms_savecraft.gui import loader

    from .test_gui import pump
    seen = []
    real = loader.load

    def load(*a, **kw):
        seen.append(kw.get("since"))
        return real(*a, **kw)
    monkeypatch.setattr(loader, "load", load)
    before = app.snapshot
    app.reload()
    assert pump(app, lambda: not app._loading)
    assert seen and seen[-1] is before.index


# --- the past changes ---------------------------------------------------------------------------

def _three_slots(tmp_path):
    live = tmp_path / "st_76561198000000001"
    for slot in (1, 2, 3):
        testing.write_steam_save(live, slot, save(f"S{slot}", ship(f"Ship{slot}")), name=f"S{slot}")
    return live


def _pair(live, slot):
    view = api.scan_save_dir(live).slots[slot]
    return tuple(hashlib.sha256(Path(m.data_path).read_bytes()).hexdigest()
                 if m is not None and m.exists else None for m in (view.a, view.b))


def _changes(monkeypatch, live):
    target = lambda slot: SimpleNamespace(platform="steam", account_key=live.name, slot=slot)  # noqa: E731
    done = [SimpleNamespace(op_id=f"c{slot}", target=target(slot), placed=_pair(live, slot),
                            evicted=(None, None)) for slot in (1, 2, 3)]
    monkeypatch.setattr(writer.api, "open_history",
                        lambda root: SimpleNamespace(changes_by=lambda app: done))
    monkeypatch.setattr(writer, "_version_facts", lambda root: {})
    return [dict(op_id=f"c{slot}", folder=str(live), platform="steam", slot=slot, what="x",
                 undoes="", undone=False, also=[]) for slot in (1, 2, 3)]


def test_the_past_changes_scan_each_save_folder_once(tmp_path, monkeypatch):
    live = _three_slots(tmp_path)
    listed = _changes(monkeypatch, live)
    scans = []
    real = writer.api.scan_save_dir
    monkeypatch.setattr(writer.api, "scan_save_dir",
                        lambda folder, *a, **kw: scans.append(folder) or real(folder, *a, **kw))
    states = writer.read_states(listed, tmp_path)
    assert states == {"c1": "same", "c2": "same", "c3": "same"}
    assert len(scans) == 1                                  # one folder, three slots


def test_a_save_file_is_hashed_again_only_when_it_changed(tmp_path, monkeypatch):
    live = _three_slots(tmp_path)
    listed = _changes(monkeypatch, live)
    writer.read_states(listed, tmp_path)
    hashed = []
    real = writer._read_digest
    monkeypatch.setattr(writer, "_read_digest", lambda path: hashed.append(path) or real(path))
    assert writer.read_states(listed, tmp_path)["c2"] == "same"
    assert hashed == []                                     # nothing changed: none hashed
    testing.write_steam_save(live, 2, save("S2", ship("Renamed", OTHER, 9)), name="S2")
    assert writer.read_states(listed, tmp_path)["c2"] == "replaced"
    assert 1 <= len(hashed) <= 2                            # slot 2's files only


from .test_gui import app, world  # noqa: E402, F401 - the fixtures
