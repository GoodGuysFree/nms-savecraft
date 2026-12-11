"""Storage kept in the vault: the folder, what a parked asset's
file holds, files written only with the write that takes their asset out (never in neither),
the asset taken out of its save, and the storage save of before (read once, for the offer to
move what it holds). Made-up saves and a temp vault only; no Tk."""
from __future__ import annotations

import contextlib
import dataclasses
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, share, storage
from nms_savecraft.edits import EditError
from nms_savecraft.saveindex import Place

from .test_copies import empty_ship, empty_tool, save, ship, tool

FOLDER = Path("C:/saves/st_1")
ONE, TWO, XBOX = (Place(FOLDER, "steam", 1, "A"), Place(FOLDER, "steam", 2, "B"),
                  Place(Path("C:/x"), "xbox", 2, "A"))


@dataclass(frozen=True)
class Kept:
    place: Place
    asset: SimpleNamespace
    load: str = ""


def asset(kind, current=False):
    return SimpleNamespace(kind=kind, current=current)


# --- the storage save of before ---------------------------------------------------------------

def test_the_storage_save_of_before_is_named_by_its_folder_and_slot_whichever_member_loads():
    key = storage.key_of(TWO)
    assert storage.place_of([ONE, Place(FOLDER, "steam", 2, "A")], key) == Place(FOLDER, "steam", 2, "A")
    assert storage.place_of([ONE, TWO], "") is None
    assert storage.place_of([ONE], key) is None                     # that save is gone
    assert storage.place_of([XBOX], storage.key_of(XBOX)) == XBOX
    other = dataclasses.replace(XBOX, platform="ps")
    assert storage.place_of([other], storage.key_of(other)) is None


def test_what_the_storage_save_holds_that_storage_keeps_now():
    """Its ships, pilots, multi-tools, eggs and the rest storage keeps; never
    a freighter, the one in use, or a row of the slot's other save."""
    held = [Kept(TWO, asset("ship")), Kept(TWO, asset("freighter")), Kept(ONE, asset("ship")),
            Kept(TWO, asset("pilot")), Kept(TWO, asset("multitool")), Kept(TWO, asset("egg")),
            Kept(TWO, asset("ship", current=True)), Kept(TWO, asset("frigate"), load="other")]
    assert [k.asset.kind for k in storage.parked(held, TWO)] == ["ship", "pilot", "multitool",
                                                                 "egg"]
    assert storage.parked(held, None) == []


def test_a_save_is_the_same_place_whichever_member_the_game_loads():
    """The game turns between the auto-save and the restore point as
    it saves; pages lost the save they showed."""
    assert Place(FOLDER, "steam", 2, "A") == Place(FOLDER, "steam", 2, "B")
    assert len({Place(FOLDER, "steam", 2, "A"), Place(FOLDER, "steam", 2, "B")}) == 1
    assert Place(FOLDER, "steam", 2, "B").member == "B"


# --- the folder: the core's when it has one, else asset-storage in the vault ---------------------

def test_the_folder_falls_back_to_asset_storage_in_the_vault(tmp_path, monkeypatch):
    monkeypatch.delattr(api, "storage_dir", raising=False)
    monkeypatch.delattr(api, "storage_lock", raising=False)
    folder = storage.storage_dir(tmp_path / "vault", create=False)
    assert folder == tmp_path / "vault" / "asset-storage" and not folder.exists()
    assert storage.storage_dir(tmp_path / "vault") == folder and folder.is_dir()
    with storage.storage_lock(tmp_path / "vault"):         # no lock before the core has one
        pass


def test_the_core_s_folder_and_lock_are_used_when_it_has_them(tmp_path, monkeypatch):
    asked, locked = [], []

    def storage_dir(vault_root=None, *, create=True):
        asked.append((vault_root, create))
        return tmp_path / "theirs"

    @contextlib.contextmanager
    def storage_lock(vault_root=None):
        locked.append(vault_root)
        yield
    monkeypatch.setattr(api, "storage_dir", storage_dir, raising=False)
    monkeypatch.setattr(api, "storage_lock", storage_lock, raising=False)
    assert storage.storage_dir(tmp_path / "v", create=False) == tmp_path / "theirs"
    with storage.storage_lock(tmp_path / "v"):
        pass
    assert asked == [(tmp_path / "v", False)] and locked == [tmp_path / "v"]


# --- the files a held change carries --------------------------------------------------------------

@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.delattr(api, "storage_dir", raising=False)
    monkeypatch.delattr(api, "storage_lock", raising=False)
    return tmp_path / "vault"


def _shared_bytes(name="Spare", base=4236):
    root = testing.obfuscated(save("S", [tool("Main", 1), tool(name, 2), empty_tool()], [ship("X")],
                                   [False]))
    a = next(x for x in api.assets_of(root) if x.name == name)
    return share.export_asset(root, a, base)


DETAILS = {"kind": "multitool", "name": "Spare", "shown": "Spare", "type": "Pistol",
           "class": "B", "platform": "steam", "place_code": "S1", "save_name": "First",
           "game": "base", "base_version": 4236, "release": "7.16", "notes": "for later",
           "savecraft": "0.0.2"}


def _change(*stores):
    return SimpleNamespace(stores=stores)


def _result(status, op="op-1"):
    return SimpleNamespace(status=status, op_id=op)


def test_a_parked_file_is_written_before_the_saves_and_holds_every_detail(folder):
    seen = []

    def write():
        seen.extend(storage.listed(storage.storage_dir(folder))[0])     # there already
        return _result("done")
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))], write)
    (stored,) = storage.listed(storage.storage_dir(folder))[0]
    assert [s.id for s in seen] == [stored.id] and stored.path.suffix == ".json"
    assert stored.path.parent == folder / "asset-storage"
    assert stored.kind == "multitool" and stored.shown == "Spare" and stored.notes == "for later"
    d = stored.details
    assert {k: d[k] for k in DETAILS} == DETAILS
    assert d["format"] == storage.FORMAT and d["op"] == "op-1" and stored.parked_at
    assert stored.base_version == 4236
    # its asset file is the one Export to a file writes: Import from a file reads it as is
    assert share.read_shared(stored.path.read_bytes()).name == "Spare"
    assert json.loads(storage.share_bytes(stored)) == json.loads(_shared_bytes())
    assert not list(stored.path.parent.glob("*.part"))


@pytest.mark.parametrize("status", ["refused", "nothing"])
def test_a_write_that_writes_nothing_takes_its_files_back(folder, status):
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result(status))
    assert storage.listed(storage.storage_dir(folder)) == ([], [])


@pytest.mark.parametrize("refusal", [lambda: api.TargetError("busy", "not now"),
                                     lambda: api.ConfirmationRequired(["older"])],
                         ids=["TargetError", "ConfirmationRequired"])
def test_a_write_refused_before_it_wrote_takes_its_files_back(folder, refusal):
    def write():
        raise refusal()
    with pytest.raises((api.TargetError, api.ConfirmationRequired)):
        storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))], write)
    assert storage.listed(storage.storage_dir(folder)) == ([], [])


def test_a_write_that_raises_midway_keeps_its_files_and_says_so(folder):
    """Any other error may come after the save was written, so
    the asset may have left it; its file stays (in both at worst, never in neither) and the
    error carries what was kept."""
    def write():
        raise OSError("disk gone")
    with pytest.raises(OSError) as raised:
        storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))], write)
    (kept,) = _in_storage(folder)
    assert raised.value.storage_kept == ["Spare"] and kept.shown == "Spare"


def test_a_write_that_failed_part_way_keeps_its_files(folder):
    """Its asset may have left its save: in storage and in the save both, never in neither."""
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result("failed"))
    assert len(storage.listed(storage.storage_dir(folder))[0]) == 1


def test_no_save_is_written_when_a_file_cannot_be(folder, monkeypatch):
    written = []

    def broken(path, data):
        raise PermissionError(13, "Access is denied", str(path))
    monkeypatch.setattr(storage, "_put", broken)
    with pytest.raises(storage.StorageFailed, match="^Access is denied$"):    # no path said
        storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                             lambda: written.append(1))
    assert written == []


def test_two_parked_alike_get_two_files(folder):
    park = storage.Park(_shared_bytes(), DETAILS)
    storage.around_write(folder, [_change(park), _change(park)], lambda: _result("done"))
    found = storage.listed(storage.storage_dir(folder))[0]
    assert len({s.path for s in found}) == 2


def _parked(folder, op="op-1"):
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result("done", op))
    return storage.listed(storage.storage_dir(folder))[0][-1]


def test_a_file_fetched_back_leaves_storage_once_its_write_is_done(folder):
    stored = _parked(folder)
    fetch = storage.Fetch(stored.path.name, stored.shown)
    storage.around_write(folder, [_change(fetch)], lambda: _result("refused"))
    assert stored.path.exists()                         # nothing written: it stays
    storage.around_write(folder, [_change(fetch)], lambda: _result("done", "op-2"))
    assert not stored.path.exists()
    (kept,) = storage.kept_dir().glob("*.json")         # Savecraft's own folder keeps it
    assert kept.parent == config.app_dir() / storage.KEPT
    assert json.loads(kept.read_bytes())["fetched"]["op"] == "op-2"


def _in_storage(folder):
    return storage.listed(storage.storage_dir(folder))[0]


def _fetched(folder, op="op-fetch"):
    """A file parked, then fetched back by the write ``op``: kept in Savecraft's folder."""
    stored = _parked(folder, "op-park")
    storage.around_write(folder, [_change(storage.Fetch(stored.path.name, "Spare"))],
                         lambda: _result("done", op))
    assert _in_storage(folder) == []
    return stored


def test_an_undo_puts_what_it_fetched_back_into_storage_before_the_save_is_written(folder):
    """The save was written first, then the file moved back; a failure in
    between left the asset in neither. Now the file is back before the write: a duplicate at
    worst, never a loss."""
    _fetched(folder)
    seen = []

    def write():
        seen.extend(s.shown for s in _in_storage(folder))      # there before the save is
        return _result("done", "op-undo")
    result, left = storage.around_undo(folder, "op-fetch", write)
    assert result.status == "done" and seen == ["Spare"] and left == []
    (back,) = _in_storage(folder)
    assert "fetched" not in json.loads(back.path.read_bytes())
    assert storage._kept("fetched") == []               # Savecraft's own copy goes


@pytest.mark.parametrize("status", ["refused", "nothing"])
def test_an_undo_that_writes_nothing_takes_them_out_again(folder, status):
    _fetched(folder)
    storage.around_undo(folder, "op-fetch", lambda: _result(status))
    assert _in_storage(folder) == [] and len(storage._kept("fetched", "op-fetch")) == 1


def test_an_undo_whose_file_cannot_be_put_back_first_writes_nothing(folder, monkeypatch):
    _fetched(folder)
    written = []

    @contextlib.contextmanager
    def busy(vault_root=None, wait=None):
        raise api.StorageBusy("held by a backup")
        yield
    monkeypatch.setattr(storage, "storage_lock", busy)
    with pytest.raises(storage.StorageFailed, match="busy"):
        storage.around_undo(folder, "op-fetch", lambda: written.append(1))
    assert written == [] and len(storage._kept("fetched", "op-fetch")) == 1


def test_an_undo_of_a_park_takes_its_file_out_after_the_save_is_written(folder, monkeypatch):
    _parked(folder, "op-park")
    seen = []

    def write():
        seen.extend(s.shown for s in _in_storage(folder))      # still there while it writes
        return _result("done", "op-undo")
    assert storage.around_undo(folder, "op-park", write)[1] == []
    assert seen == ["Spare"] and _in_storage(folder) == []
    assert len(storage._kept("undone", "op-park")) == 1
    # the storage busy then: it stays, in its save and storage both, and the user is told
    _parked(folder, "op-park-2")

    @contextlib.contextmanager
    def busy(vault_root=None, wait=None):
        raise api.StorageBusy("held by a backup")
        yield
    monkeypatch.setattr(storage, "storage_lock", busy)
    assert storage.around_undo(folder, "op-park-2", lambda: _result("done"))[1] == ["Spare"]
    assert len(_in_storage(folder)) == 1


def _busy_after(n):
    """A storage lock that is busy after its first ``n`` holds."""
    held = []

    @contextlib.contextmanager
    def lock(vault_root=None, wait=None):
        held.append(1)
        if len(held) > n:
            raise api.StorageBusy("held by a backup")
        yield
    return lock


def test_what_a_busy_storage_left_is_finished_later_or_told(folder, monkeypatch):
    """A busy storage after the write was swallowed silently."""
    monkeypatch.setattr(storage, "storage_lock", _busy_after(1))   # the park's own write only
    left = storage.Left()
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result("done", "op-1"), left)
    (path,) = left.stamps
    assert left and "op" not in json.loads(path.read_bytes())["parked"]
    assert "'Spare' is parked" in storage.left_words(left)
    monkeypatch.setattr(storage, "storage_lock", _busy_after(0))   # still busy
    assert storage.finish(folder, left).stamps == [path]
    monkeypatch.setattr(storage, "storage_lock", lambda vault_root=None, wait=None: contextlib.nullcontext())
    assert not storage.finish(folder, left)
    assert json.loads(path.read_bytes())["parked"]["op"] == "op-1"


def test_a_fetch_left_in_a_busy_storage_is_moved_later_or_told(folder, monkeypatch):
    stored = _parked(folder)
    monkeypatch.setattr(storage, "storage_lock", _busy_after(1))   # its check before the write
    left = storage.Left()
    storage.around_write(folder, [_change(storage.Fetch(stored.path.name, "Spare"))],
                         lambda: _result("done", "op-2"), left)
    assert [f.name for f in left.fetched] == [stored.path.name] and stored.path.exists()
    assert "'Spare' went into its save, and is still in storage too" in storage.left_words(left)
    monkeypatch.setattr(storage, "storage_lock", lambda vault_root=None, wait=None: contextlib.nullcontext())
    assert not storage.finish(folder, left) and not stored.path.exists()
    assert len(storage._kept("fetched", "op-2")) == 1


def test_one_left_out_of_storage_is_listed_and_put_back(folder):
    """A save put back to before a fetch some other way (NMS Save Vault's undo, a restore):
    its asset is in no save; the Storage page lists it from the change's state."""
    _fetched(folder, "op-x")
    assert storage.stranded({"op-x": "same"}) == [] and storage.stranded(None) == []
    ((path, doc),) = storage.stranded({"op-x": "put_back"})
    assert doc["parked"]["shown"] == "Spare"
    storage.put_back(folder, path)
    assert [s.shown for s in _in_storage(folder)] == ["Spare"] and not path.exists()


def test_notes_never_bring_back_a_file_taken_out_meanwhile(folder, monkeypatch):
    """Read outside the lock, written inside it, a file deleted (or put
    back by a restore) while it waited was written back."""
    stored = _parked(folder)

    @contextlib.contextmanager
    def taken_meanwhile(vault_root=None, wait=None):
        stored.path.unlink(missing_ok=True)             # a delete got the lock first
        yield
    monkeypatch.setattr(storage, "storage_lock", taken_meanwhile)
    with pytest.raises(OSError):
        storage.set_notes(stored, "again", folder)
    assert not stored.path.exists()


def test_a_file_s_failure_is_said_without_its_path():
    said = storage.words(FileNotFoundError(2, "The system cannot find the file specified",
                                           "C:/Users/someone/vault/asset-storage/x.json"))
    assert said == "The system cannot find the file specified" and "asset-storage" not in said


def test_notes_are_kept_in_the_file_and_checked(folder):
    stored = _parked(folder)
    kept = storage.set_notes(stored, "  for the\r\nexpedition \x07 ", folder)
    assert kept.notes == "for the\nexpedition"
    assert storage.read_stored(stored.path).notes == "for the\nexpedition"
    with pytest.raises(EditError, match="at most"):
        storage.set_notes(stored, "x" * (storage.NOTES_LIMIT + 1), folder)


def test_delete_takes_it_out_for_good(folder):
    stored = _parked(folder)
    storage.delete(stored, folder)
    assert storage.listed(storage.storage_dir(folder)) == ([], [])


def test_what_cannot_be_read_is_said_and_the_rest_listed(folder):
    stored = _parked(folder)
    there = storage.storage_dir(folder)
    (there / "broken.json").write_text("{not json", encoding="utf-8")
    (there / "notes.txt").write_text("not one of ours", encoding="utf-8")
    (there / "plain.json").write_bytes(_shared_bytes("Other"))     # put there by hand
    newer = json.loads(stored.path.read_bytes())
    newer["parked"]["version"] = storage.VERSION + 1
    (there / "newer.json").write_text(json.dumps(newer), encoding="utf-8")
    found, bad = storage.listed(there)
    assert sorted(s.shown for s in found) == ["Other", "Spare"]
    assert sorted(name for name, _why in bad) == ["broken.json", "newer.json"]
    assert "newer Savecraft" in dict(bad)["newer.json"]


def test_a_held_fetch_is_known_by_its_file():
    changes = [_change(storage.Fetch("a.json")), _change()]
    assert storage.waiting_fetch(changes, "a.json") and not storage.waiting_fetch(changes, "b.json")
    assert storage.fetches(changes) == [storage.Fetch("a.json")] and storage.parks(changes) == []


def test_its_file_name_is_when_then_its_kind_and_name():
    stem = storage._stem("ship", "Talvenor of Perfection")
    assert stem.endswith("-ship-Talvenor-of-Perfection") and stem[:8].isdigit()


# --- taking an asset out of its save ------------------------------------------------------

def _root(**psd):
    base = {"ActiveMultioolIndex": 0, "PrimaryShip": 0,
            "Multitools": [tool("Main", 1), tool("Spare", 2), empty_tool()],
            "ShipOwnership": [ship("Swift"), ship("Old", seed=0x60), empty_ship()],
            "ShipUsesLegacyColours": [False, True, False]}
    base.update(psd)
    return testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": base}})


def _taken(root, kind, name):
    a = next(x for x in api.assets_of(root) if x.kind == kind and x.name == name)
    edit = storage.take_out(root, a, f"'{name}'")
    return edit, api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def test_a_multi_tool_is_taken_out_and_the_list_closes_up():
    edit, after = _taken(_root(ActiveMultioolIndex=2,
                               Multitools=[tool("Spare", 2), empty_tool(), tool("Main", 1)]),
                         "multitool", "Spare")
    assert edit.what == "park 'Spare' in storage" and not edit.ask
    psd = api.get(after, "BaseContext", "PlayerStateData")
    assert [api.get(t, "Name") for t in api.items(psd, "Multitools")] == ["", "Main", ""]
    assert api.get(psd, "ActiveMultioolIndex") == 1     # the one in use moved down with it


def test_a_ship_is_taken_out_and_its_slot_left_empty():
    _edit, after = _taken(_root(), "ship", "Old")
    assert [a.name for a in api.assets_of(after) if a.kind == "ship"] == ["Swift"]


def test_the_one_in_use_and_what_storage_does_not_keep_are_refused():
    root = _root()
    with pytest.raises(EditError, match="in use"):
        _taken(root, "multitool", "Main")
    with pytest.raises(EditError, match="ship you fly"):
        _taken(root, "ship", "Swift")
    one = next(x for x in api.assets_of(root) if x.kind == "ship")
    with pytest.raises(EditError, match="Only ships"):
        storage.take_out(root, dataclasses.replace(one, kind="base"), "a base")


def test_a_backup_call_is_told_about_the_storage_only_by_a_core_that_takes_it():
    def new(vault_root, folders, *, include_storage=True):
        return None

    def old(vault_root, folders):
        return None
    assert storage.backup_options(new, False) == {"include_storage": False}
    assert storage.backup_options(old, False) == {}


def test_the_storage_s_failures_are_said_plainly():
    assert "NMS Save Vault 0.4" in storage.words(api.StoreNotUpgraded("x"))
    assert "cannot be found" in storage.words(api.StoreUnavailable("x"))
    assert "busy" in storage.words(api.StorageBusy("x"))


def test_the_core_s_own_storage_takes_a_parked_file(tmp_path):
    """With the released core (0.6.9.1): its folder in a real vault, under its lock."""
    vault = api.create_vault(tmp_path / "vault")
    storage.around_write(vault, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result("done"))
    (stored,) = storage.listed(api.storage_dir(vault))[0]
    assert stored.path.parent == vault / "asset-storage"
    assert api.storage_summary(vault).count == 1


def test_a_multi_tool_of_a_full_save_leaves_the_game_s_empty_one():
    """Every slot full (the case storage is for: making room): its place takes the game's own
    empty multi-tool, as Store in the rack leaves one."""
    _edit, after = _taken(_root(Multitools=[tool("Main", 1), tool("Spare", 2)]), "multitool",
                          "Spare")
    tools = api.items(after, "BaseContext", "PlayerStateData", "Multitools")
    assert [api.get(t, "Name") for t in tools] == ["Main", ""]
    assert set(tools[1]) <= set(tools[0]) and not api.get(tools[1], "Resource", "Filename")


# --- storage and parking: integrity, security and concurrency -------------------------------------

def test_a_file_fetch_back_could_not_read_is_refused_before_its_asset_leaves():
    """A park checks its file as Fetch back reads it, before it is held."""
    storage.check_readable(_shared_bytes())                     # a sound one
    with pytest.raises(EditError, match="^It is not parked: Fetch back could not read its file "
                                        "back"):
        storage.check_readable(_shared_bytes("x" * 32))        # a name Import refuses
    with pytest.raises(EditError, match="damaged"):
        storage.check_readable(b"\xff{")
    with pytest.raises(EditError, match="larger than an asset file may be"):
        storage.check_readable(b" " * (share.MAX_BYTES + 1))
    with pytest.raises(EditError, match="damaged or incomplete"):
        storage.check_readable(json.dumps({"format": storage.ENTRY_FORMAT,
                                           "kind": "egg"}).encode())


def test_an_account_is_named_with_a_secret_and_the_old_name_still_matches():
    """The plain digest of a save folder's name could be reversed to the
    Steam id; a keyed one cannot without the secret. A base parked before still matches."""
    keyed = storage.account_of(ONE, "s3cret")
    assert keyed.startswith("k") and len(keyed) == 17
    assert keyed not in (storage.account_of(ONE), storage.account_of(ONE, "other"))
    assert keyed == storage.account_of(TWO, "s3cret")           # one folder: one account
    for token in (keyed, storage.account_of(ONE)):              # the old form too
        assert storage.same_account(token, TWO, "s3cret")
        assert not storage.same_account(token, XBOX, "s3cret")
    assert not storage.same_account(storage.account_of(ONE, "other"), ONE, "s3cret")
    assert "st_1" not in keyed


def _with_owner(stored):
    """``stored``'s file as a base parked by an older Savecraft left it: its owner's fields in
    it."""
    doc = json.loads(stored.path.read_bytes())
    doc["parked"]["own"] = {"UID": "2002", "USN": "Someone"}
    doc["parked"]["fields"] = ["Owner", "RID"]
    stored.path.write_bytes(json.dumps(doc).encode())


def test_an_older_file_s_owner_fields_are_never_used_and_go_when_it_is_written(folder):
    stored = _parked(folder)
    _with_owner(stored)
    old = storage.read_stored(stored.path)
    assert "own" not in old.details and "fields" not in old.details
    storage.set_notes(old, "again", folder)
    for words in (b'"own"', b'"fields"', b"2002", b"Someone"):
        assert words not in stored.path.read_bytes()


def test_savecraft_s_own_copy_of_an_older_file_holds_no_owner_fields(folder):
    stored = _parked(folder)
    _with_owner(stored)
    storage.around_write(folder, [_change(storage.Fetch(stored.path.name, "Spare"))],
                         lambda: _result("done", "op-2"))
    ((kept, doc),) = storage._kept("fetched", "op-2")
    assert "own" not in doc["parked"] and b"2002" not in kept.read_bytes()


def test_a_fetch_whose_file_is_gone_meanwhile_writes_nothing(folder):
    """Another window, or a restore, took it since it was held; the asset
    would go into a second save."""
    written = []
    with pytest.raises(storage.StorageFailed, match="'Spare' is no longer in storage"):
        storage.around_write(folder, [_change(storage.Fetch("gone.json", "Spare"))],
                             lambda: written.append(1))
    assert written == []


def test_a_half_written_file_left_by_a_stop_is_tidied_at_the_next_write(folder):
    stored = _parked(folder)
    there = stored.path.parent
    data = stored.path.read_bytes()
    (there / (stored.path.name + storage.PART)).write_bytes(data)      # its file is there
    (there / "whole.json.part").write_bytes(data)                       # the only copy
    (there / "broken.json.part").write_bytes(b"{half")
    storage.around_write(folder, [_change(storage.Park(_shared_bytes(), DETAILS))],
                         lambda: _result("done", "op-3"))
    names = sorted(p.name for p in there.iterdir())
    assert stored.path.name + storage.PART not in names
    assert "whole.json" in names and "whole.json.part" not in names
    assert "broken.json.part" in names                                  # left as it is
    assert len(_in_storage(folder)) == 3


def _failing_unlink(monkeypatch, parent_name):
    """Path.unlink failing for each file of the folder named ``parent_name`` (held open)."""
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent.name == parent_name and self.suffix == ".json":
            raise PermissionError(13, "The file is in use")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    return real


def test_a_fetched_file_that_cannot_leave_storage_leaves_no_second_copy(folder, monkeypatch):
    """The copy kept, then the file held open: tried again later, it made a
    second copy (moved = copied, then deleted)."""
    stored = _parked(folder)
    real = _failing_unlink(monkeypatch, "asset-storage")
    left = storage.Left()
    storage.around_write(folder, [_change(storage.Fetch(stored.path.name, "Spare"))],
                         lambda: _result("done", "op-2"), left)
    assert [f.name for f in left.fetched] == [stored.path.name] and stored.path.exists()
    assert storage._kept("fetched") == []
    monkeypatch.setattr(Path, "unlink", real)             # the file let go
    assert not storage.finish(folder, left) and not stored.path.exists()
    assert len(storage._kept("fetched", "op-2")) == 1


def test_one_put_back_into_storage_is_put_back_though_its_own_copy_stays(folder, monkeypatch):
    _fetched(folder, "op-x")
    ((path, _doc),) = storage.stranded({"op-x": "put_back"})
    _failing_unlink(monkeypatch, storage.KEPT)
    storage.put_back(folder, path)
    assert [s.shown for s in _in_storage(folder)] == ["Spare"]
    assert path.exists() and storage.stranded({"op-x": "put_back"}) == []   # not listed again


def test_a_park_put_back_since_is_known(folder):
    stored = _parked(folder, "op-p")
    assert storage.back_in_save(stored, {"op-p": "put_back"})
    assert storage.back_in_save(stored, {"op-p": "emptied"})
    assert not storage.back_in_save(stored, {"op-p": "same"})
    assert not storage.back_in_save(stored, None)


def test_what_came_back_into_storage_after_it_was_fetched_is_named(folder):
    stored = _parked(folder, "op-p")
    data = stored.path.read_bytes()
    storage.around_write(folder, [_change(storage.Fetch(stored.path.name, "Spare"))],
                         lambda: _result("done", "op-f"))
    assert storage.fetched_again(folder) == []
    stored.path.write_bytes(data)                       # an older storage put back
    assert storage.fetched_again(folder) == ["Spare"]


def test_a_file_held_a_moment_is_put_in_place_on_a_later_try(tmp_path, monkeypatch):
    """An antivirus or the indexer holding the file failed the write."""
    import os
    real, tries = os.replace, []

    def replace(src, dst):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(13, "Access is denied")
        return real(src, dst)
    monkeypatch.setattr(storage.os, "replace", replace)
    monkeypatch.setattr(storage.time, "sleep", lambda s: None)
    storage._put(tmp_path / "a.json", b"{}")
    assert (tmp_path / "a.json").read_bytes() == b"{}" and len(tries) == 3
    tries.clear()
    monkeypatch.setattr(storage.os, "replace", lambda src, dst: (_ for _ in ()).throw(
        PermissionError(13, "Access is denied")))
    with pytest.raises(PermissionError):
        storage._put(tmp_path / "b.json", b"{}")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json"]     # no .part left


def test_delete_copies_the_storage_into_the_vault_first(folder, monkeypatch):
    stored = _parked(folder)
    copied = []

    def copy_storage(vault_root=None, *, label=""):
        copied.append((vault_root, label, stored.path.exists()))
        return None
    monkeypatch.setattr(api, "copy_storage", copy_storage, raising=False)
    monkeypatch.setattr(storage, "can_copy", lambda: True)
    storage.delete(stored, folder)
    assert copied == [(folder, "before deleting Spare", True)] and not stored.path.exists()
    # a copy that cannot be made: nothing is deleted
    stored = _parked(folder)

    def busy(vault_root=None, *, label=""):
        raise api.StorageBusy("held by a backup")
    monkeypatch.setattr(api, "copy_storage", busy, raising=False)
    with pytest.raises(api.StorageBusy):
        storage.delete(stored, folder)
    assert stored.path.exists()


def test_what_a_closed_window_left_is_kept_for_the_next_start():
    left = storage.Left("op-1", [Path("C:/v/asset-storage/a.json")],
                        [storage.Fetch("b.json", "B")], {Path("C:/v/asset-storage/a.json"): "A"})
    storage.save_left([(Path("C:/v"), left), (None, storage.Left("op-2", [], [
        storage.Fetch("c.json", "C")]))])
    assert storage.load_left() == [(Path("C:/v"), left),
                                   (None, storage.Left("op-2", [], [storage.Fetch("c.json",
                                                                                  "C")]))]
    assert storage.load_left() == []                    # taken out of its file
