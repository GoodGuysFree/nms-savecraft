"""Everything you own, in every save: each asset of each live save with its copies elsewhere and
its earlier states in the vault, from saves made up with the core's testing module."""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import assets

from . import real_saves

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
OTHER = "MODELS/COMMON/SPACECRAFT/SHUTTLE/SHUTTLE_PROC.SCENE.MBIN"


def ship(name, model=SHIP, seed=0x51):
    return {"Name": name, "Resource": {"Filename": model, "Seed": [True, f"0x{seed:016X}"]},
            "Inventory": {"Class": {"InventoryClass": "A"}, "Slots": []}}


def save(name, *ships, galaxy=0):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": galaxy}, "PrimaryShip": 0,
        "ShipOwnership": list(ships),
        "PersistentPlayerBases": [{
            "BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": "Farm",
            "GalacticAddress": "0x0040050903FF0ABC", "Position": [1.0, 2.0, 3.0], "Objects": []}],
    }}}


@pytest.fixture
def folder(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First", ship("Swift"), ship("Mule", OTHER, 7),
                                           galaxy=2), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 4, save("Second", ship("Swift")), member=1, name="Second",
                             playthrough=0x5678, saved_at=1_790_000_500)
    return live


def test_every_asset_of_every_save_with_its_place_and_galaxy(folder):
    index = assets.scan([folder], history=False)
    assert index.unreadable == () and index.vault == assets.VAULT_OFF
    rows = [(c.place.slot, c.save_name, c.asset.kind, c.asset.name, c.galaxy)
            for c in index.copies]
    assert rows == [(1, "First", "ship", "Swift", 2), (1, "First", "ship", "Mule", 2),
                    (1, "First", "base", "Farm", 9),
                    (4, "Second", "ship", "Swift", 0), (4, "Second", "base", "Farm", 9)]
    assert {c.place.platform for c in index.copies} == {"steam"}
    assert all(len(c.state) == 16 for c in index.copies)


def test_an_asset_in_two_saves_is_one_latest_copy_with_one_elsewhere(folder):
    index = assets.scan([folder], history=False)
    swift = [c for c in index.copies if c.asset.name == "Swift"]
    mule = next(c for c in index.copies if c.asset.name == "Mule")
    assert [index.elsewhere(c) for c in swift] == [1, 1] and index.elsewhere(mule) == 0
    latest = index.latest(index.copies)
    assert [(c.place.slot, c.asset.name) for c in latest] == [
        (1, "Mule"), (4, "Swift"), (4, "Farm")]
    in_first = index.latest(c for c in index.copies if c.place.slot == 1)
    assert [c.asset.name for c in in_first] == ["Swift", "Mule", "Farm"]
    assert [c.place.slot for c in index.everywhere(swift[0])] == [4, 1]


def test_identical_copies_inside_one_save_are_separate_things(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First", ship("Gold"), ship("Gold")), name="First")
    index = assets.scan([live], history=False)
    ships = [c for c in index.latest(index.copies) if c.asset.kind == "ship"]
    assert [c.asset.index for c in ships] == [0, 1] and index.elsewhere(ships[0]) == 0


def test_an_exocraft_has_copies_only_in_saves_of_its_own_playthrough(tmp_path):
    live = tmp_path / "st_76561198000000001"
    roamer = {"VehicleOwnership": [{"Name": "", "Location": "0x3227000093BE63"}]}
    for slot, playthrough in ((1, 0x1234), (2, 0x1234), (3, 0x9999)):
        root = save(f"S{slot}")
        root["BaseContext"]["PlayerStateData"].update(copy.deepcopy(roamer))
        testing.write_steam_save(live, slot, root, name=f"S{slot}", playthrough=playthrough,
                                 saved_at=1_790_000_000 + slot)
    index = assets.scan([live], history=False)
    roamers = [c for c in index.copies if c.asset.kind == "exocraft"]
    assert [index.elsewhere(c) for c in roamers] == [1, 1, 0]
    assert [c.place.slot for c in index.latest(roamers)] == [2, 3]


def test_a_base_whose_id_is_only_unique_in_its_save_has_no_copies_elsewhere(tmp_path):
    """A base without a position (keyed by its list place) and a freighter base without a
    current freighter are keyed the same in every save: they are not copies of each other."""
    live = tmp_path / "st_76561198000000001"
    for slot, playthrough in ((1, 0x1234), (2, 0x9999)):
        root = save(f"S{slot}")
        root["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"] = [
            {"BaseType": {"PersistentBaseTypes": "HomePlanetBase"}, "Name": f"Odd {slot}",
             "GalacticAddress": "0x1", "Objects": []},
            {"BaseType": {"PersistentBaseTypes": "FreighterBase"}, "Name": "", "Objects": []}]
        testing.write_steam_save(live, slot, root, name=f"S{slot}", playthrough=playthrough,
                                 saved_at=1_790_000_000 + slot)
    index = assets.scan([live], history=False)
    bases = [c for c in index.copies if c.asset.kind == "base"]
    assert len(bases) == 4 and {index.elsewhere(c) for c in bases} == {0}
    assert len(index.latest(bases)) == 4


def test_identical_copies_in_one_save_are_not_each_other_s_earlier_state(tmp_path, monkeypatch):
    live = tmp_path / "st_76561198000000001"
    root = save("First", ship("Gold"), ship("Gold"))
    root["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]["Inventory"]["Slots"] = [
        {"Type": {"InventoryType": "Product"}, "Id": "^CASING", "Amount": 3}]
    testing.write_steam_save(live, 1, root, name="First")
    pid = assets.scan([live], history=False).copies[0].playthrough
    fake_vault(monkeypatch, [(pid, (live / "save.hg").read_bytes())])   # only this version
    index = assets.scan([live])
    gold = [c for c in index.copies if c.asset.kind == "ship"]
    assert len(gold) == 2 and gold[0].state != gold[1].state
    assert [index.earlier_states(c) for c in gold] == [0, 0]


def version(tmp_path, root, playthrough=0x1234):
    """A save's data bytes as the game wrote them, as the vault stores a version."""
    where = tmp_path / f"v{len(list(tmp_path.glob('v*')))}" / "st_76561198000000009"
    testing.write_steam_save(where, 1, root, name="x", playthrough=playthrough)
    return (where / "save.hg").read_bytes()


def fake_vault(monkeypatch, versions, opened=None):
    """``api.open_vault`` giving a vault whose one entry holds ``versions`` ((pid, data), ...)."""
    files = {f"v{n}": data for n, (_pid, data) in enumerate(versions)}
    members = [SimpleNamespace(valid=True, pid=pid, vid=f"vid{n}", data=f"v{n}",
                               size_decompressed=0) for n, (pid, _data) in enumerate(versions)]
    reader = SimpleNamespace(entries=lambda: [SimpleNamespace(id="e1", members=members)],
                             read_file=lambda entry_id, path: files[path])

    def open_vault(root=None, **kw):
        if opened is not None:
            opened.append(root)
        return reader
    monkeypatch.setattr(api, "open_vault", open_vault)


def test_earlier_states_count_the_vault_s_other_states_of_that_playthrough(folder, tmp_path,
                                                                            monkeypatch):
    live = assets.scan([folder], history=False)
    first = next(c for c in live.copies if c.place.slot == 1 and c.asset.name == "Swift")
    pid = first.playthrough
    assert pid is not None
    renamed = save("First", ship("Swift"), ship("Mule", OTHER, 7), galaxy=2)
    older = copy.deepcopy(renamed)
    older["BaseContext"]["PlayerStateData"]["ShipOwnership"][1]["Name"] = "Old mule"
    other = copy.deepcopy(older)
    other["BaseContext"]["PlayerStateData"]["ShipOwnership"][0]["Name"] = "Elsewhere"
    vault = tmp_path / "versions"
    fake_vault(monkeypatch, [(pid, version(vault, renamed)), (pid, version(vault, older)),
                             (pid, version(vault, older)), ("0000000000000001", version(vault, other))])
    done = []
    index = assets.scan([folder], progress=lambda n, total: done.append((n, total)))
    assert index.vault == assets.VAULT_READ and done[-1] == (3, 3)     # not the other playthrough
    by_name = {(c.place.slot, c.asset.name): c for c in index.copies}
    assert index.earlier_states(by_name[(1, "Mule")]) == 1      # "Old mule"
    assert index.earlier_states(by_name[(1, "Swift")]) == 0     # the other playthrough's rename
    assert index.earlier_states(by_name[(4, "Swift")]) == 0     # no version of its playthrough


def test_an_edit_that_was_never_written_is_no_earlier_state(folder, tmp_path, monkeypatch):
    """Planning an edit keeps the edited version in the vault; when the user cancels, that
    version was never in the save."""
    from types import SimpleNamespace
    live = assets.scan([folder], history=False)
    pid = next(c for c in live.copies if c.place.slot == 1).playthrough
    renamed = save("First", ship("Never"), ship("Mule", OTHER, 7), galaxy=2)
    data = version(tmp_path / "versions", renamed)
    member = SimpleNamespace(valid=True, pid=pid, vid="staged", data="v0", size_decompressed=0)
    staged = SimpleNamespace(id="e1", members=[member],
                             origin={"made_by": "nms-savecraft 0.0.0", "edit_of": "x", "what": "y"})
    monkeypatch.setattr(api, "open_vault", lambda root=None, **kw: SimpleNamespace(
        entries=lambda: [staged], read_file=lambda entry_id, path: data))
    written = set()
    monkeypatch.setattr(api, "open_history", lambda root=None: SimpleNamespace(
        made_by=lambda app: written))
    swift = lambda index: next(c for c in index.copies if c.place.slot == 1 and c.asset.index == 0)
    assert assets.scan([folder]).earlier_states(swift(assets.scan([folder]))) == 0
    written.add("staged")                               # it was written after all
    index = assets.scan([folder])
    assert index.earlier_states(swift(index)) == 1


def test_without_a_vault_there_are_no_earlier_states_and_it_says_why(folder, tmp_path,
                                                                    monkeypatch):
    def unavailable(root=None, **kw):
        raise api.StoreUnavailable("no vault has been set up")
    monkeypatch.setattr(api, "open_vault", unavailable)
    there = tmp_path / "vault"
    there.mkdir()
    (there / "FORMAT").write_text("?", encoding="utf-8")    # a vault that cannot be read
    index = assets.scan([folder], vault_root=there)
    assert index.vault == "no vault has been set up"
    assert {index.earlier_states(c) for c in index.copies} == {0}
    # no vault at all yet (test_no_vault_yet.py): said so
    assert assets.scan([folder], vault_root=tmp_path / "none").vault == assets.VAULT_NONE


def test_history_off_never_opens_the_vault(folder, monkeypatch):
    opened = []
    fake_vault(monkeypatch, [], opened)
    assert assets.scan([folder], history=False).vault == assets.VAULT_OFF and opened == []
    assets.scan([folder], vault_root=Path("elsewhere"))
    assert opened == [Path("elsewhere")]


def test_every_version_live_or_in_the_vault_is_decoded_once(folder, tmp_path, monkeypatch):
    pid = assets.scan([folder], history=False).copies[0].playthrough
    fake_vault(monkeypatch, [(pid, version(tmp_path / "versions",
                                           save("First", ship("Swift"))))])
    cache = tmp_path / "cache"
    first = assets.scan([folder], cache_dir=cache)
    assert len(list(cache.glob("*.json"))) == 3
    decoded = []
    real = api.decode_save
    monkeypatch.setattr(api, "decode_save", lambda data, **kw: decoded.append(1) or real(data, **kw))
    again = assets.scan([folder], cache_dir=cache)
    assert decoded == [] and again.copies == first.copies
    assert [again.earlier_states(c) for c in again.copies] == [
        first.earlier_states(c) for c in first.copies]


def test_a_save_that_cannot_be_read_never_stops_the_others(folder):
    (folder / "save.hg").write_bytes(b"damaged")
    index = assets.scan([folder], history=False)
    assert [p.slot for p in index.unreadable] == [1]
    assert {c.place.slot for c in index.copies} == {4}


@pytest.fixture(scope="session")
def real_facts_cache(tmp_path_factory) -> Path:
    """One cache of save facts for a worker's slow tests: each save is read once (a cached
    fact is known by its data's SHA-256, so the tests cannot see each other's). One shared by
    the workers was slower: the parts of one save then all read it at once."""
    return tmp_path_factory.mktemp("real-facts")


#: each save's vault versions are read in this many parts, one a test (one save's history alone
#: took two minutes)
HISTORY_PARTS = 3


class _PartOfTheVault:
    """The vault as ``api.open_vault`` reads it, but only every HISTORY_PARTS-th entry from
    ``part`` on: the parts together read every version once."""

    def __init__(self, reader, part: int):
        self._reader, self._part = reader, part

    def entries(self):
        return [e for n, e in enumerate(self._reader.entries())
                if n % HISTORY_PARTS == self._part]

    def __getattr__(self, name):
        return getattr(self._reader, name)


@pytest.mark.slow
@pytest.mark.parametrize("save,part", real_saves.params(real_saves.live_saves(),
                                                        tuple(range(HISTORY_PARTS))))
def test_every_live_save_and_the_real_vault_read(save, part, real_live_folder, real_vault_copy,
                                                 real_facts_cache, monkeypatch):
    """Copies of the live saves and the vault on this machine: every copy of an asset has a
    state and a count of earlier states, whatever the saves hold. One test per save and part
    of its playthrough's versions in the vault, so the workers share them."""
    from nms_savecraft import saveindex
    folder, slot = save
    live = saveindex.read_live([real_live_folder(folder)], cache_dir=real_facts_cache)
    live = saveindex.Live(tuple(s for s in live.saves if s.place.slot == slot),
                          tuple(p for p in live.unreadable if p.slot == slot),
                          tuple(s for s in live.others if s.place.slot == slot))
    assert not live.unreadable
    whole = api.open_vault
    monkeypatch.setattr(api, "open_vault",
                        lambda *a, **k: _PartOfTheVault(whole(*a, **k), part))
    index = assets.scan(live=live, cache_dir=real_facts_cache, vault_root=real_vault_copy)
    if not index.copies:
        pytest.skip("no assets in this live save")
    assert index.vault == assets.VAULT_READ or real_vault_copy is None
    assert all(len(c.state) == 16 for c in index.copies)
    assert all(index.earlier_states(c) >= 0 and index.elsewhere(c) >= 0 for c in index.copies)


def test_why_the_vault_is_not_read_names_no_folder(tmp_path, monkeypatch):
    """The note goes to the status bar; a store error's text can hold
    the vault's path, and a save folder's name the account id."""
    from nms_savecraft import assets as assets_mod

    def gone(root=None, **kw):
        raise api.StoreUnavailable(r"cannot read C:\Users\me\vault\st_76561198000000001\x")
    monkeypatch.setattr(api, "open_vault", gone)
    note = assets_mod._read_history(None, set(), None, {}, None)
    assert "Users" not in note and "7656" not in note and note


def test_a_vault_version_read_before_is_known_by_its_hash_without_reading_it(tmp_path):
    """Every reread used to read and hashed every vault version again."""
    import hashlib

    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import saveindex
    live = tmp_path / "st_76561198000000001"
    core_testing.write_steam_save(live, 1, {"CommonStateData": {"SaveName": "X"}, "BaseContext": {
        "PlayerStateData": {"Multitools": [], "ShipOwnership": []}}}, name="X")
    from nms_save_vault.core import api
    member = api.scan_save_dir(live).slots[1].newest
    data = Path(member.data_path).read_bytes()
    cache = tmp_path / "cache"
    first = saveindex.facts_of(data, cache_dir=cache)
    vid = hashlib.sha256(data).hexdigest()
    assert saveindex.cached_facts(vid, cache) == first
    assert saveindex.cached_facts("0" * 64, cache) is None
    assert saveindex.cached_facts("../escape", cache) is None


def test_a_save_s_facts_name_the_context_the_game_loads(tmp_path):
    """Both contexts' assets are listed, and the facts say which one the game loads. A cache
    kept before that was known is read again for a live save only (a vault version is not
    decoded again for it)."""
    import hashlib
    import json

    from nms_savecraft import saveindex
    live = tmp_path / "st_76561198000000001"
    psd = {"PrimaryShip": 0, "ShipOwnership": [ship("Ark")]}
    testing.write_steam_save(live, 1, {
        "CommonStateData": {"SaveName": "X"}, "ActiveContext": "Season",
        "BaseContext": {"PlayerStateData": psd}, "ExpeditionContext": {"PlayerStateData": psd}},
        name="X")
    member = api.scan_save_dir(live).slots[1].newest
    cache = tmp_path / "cache"
    facts = saveindex.member_facts(member, cache)
    assert facts.active == "expedition"
    assert sorted(a.context for a, _state in facts.assets if a.kind == "ship") == [
        "base", "expedition"]
    vid = hashlib.sha256(Path(member.data_path).read_bytes()).hexdigest()
    kept = cache / f"{vid}.json"
    held = json.loads(kept.read_text(encoding="utf-8"))
    del held["active"]                                  # as an older Savecraft kept it
    kept.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.cached_facts(vid, cache).active is None
    assert saveindex.member_facts(member, cache).active == "expedition"
    assert saveindex.cached_facts(vid, cache).active == "expedition"
