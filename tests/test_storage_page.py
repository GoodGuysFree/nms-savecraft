"""Storage kept in the vault, in the window: Park in storage
asks for notes and holds the asset's leaving with its file; the file is written only when the
change is applied (an undo, a discard or a write that writes nothing leaves no file and loses no
asset); the Storage page lists what is parked with where it came from; notes; Fetch back...
into another save (a file of another game version too); Delete from storage...; the one-time
offer to move what the storage save of before holds; Settings without the storage save.
Made-up saves and a temp vault only."""
from __future__ import annotations

import dataclasses
import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, storage

from .test_copies import tool
from .test_gui import applied, close, open_app, pump, save, world  # noqa: F401 - the fixture


def _tool(name, seed):
    """A multi-tool as a save keeps one (test_copies.tool, with a model of its own)."""
    entry = tool(name, seed)
    entry["Resource"]["Filename"] = f"MODELS/T{seed}.SCENE.MBIN"
    return entry


def _empty():
    """An empty multi-tool slot, with every field a filled one has."""
    entry = tool("", 0)
    entry["Resource"] = {"Filename": "", "Seed": [False, "0x0"]}
    entry["Seed"] = [False, "0x0"]
    entry["Store"]["Slots"] = []
    return entry


def tools_in(live):
    out = {}
    for n in (1, 2):
        root = api.read_member(api.scan_save_dir(live).slots[n].newest).root
        out[n] = [a.name for a in api.assets_of(root) if a.kind == "multitool"]
    return out


@pytest.fixture
def parking(world, tmp_path, monkeypatch):
    """The window over two saves Savecraft may change: First holds a spare multi-tool, Second
    room for one; a vault in tmp_path; Yes to every question unless a test says otherwise."""
    pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot_no, tools in ((1, [_tool("Main tool", 1), _tool("Spare", 2), _empty()]),
                           (2, [_tool("Main tool", 1), _empty(), _empty()])):
        name = "First" if slot_no == 1 else "Second"
        root = save(name)
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        testing.write_steam_save(live, slot_no, root, name=name, saved_at=1_790_000_000 + slot_no)
    vault = api.create_vault(tmp_path / "vault")            # the core's storage in it
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    notes = []
    monkeypatch.setattr(actions.messagebox, "asknotes",
                        lambda title, prompt, **k: notes.append(prompt) or "for later")
    with testing.game_closed():
        window = open_app(settings=dataclasses.replace(settings, told_other_load="1"),
                          folders=[live], cache_dir=cache, history=False, watch=False,
                          vault_root=vault)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and not window.stale)
            yield window, live, vault, notes
        finally:
            close(window)


def _copy(window, name):
    return next(c for c in window.snapshot.index.copies if c.asset.name == name)


def _stored(vault):
    return storage.listed(storage.storage_dir(vault, create=False))[0]


def _fresh(window):
    first = window.snapshot
    window.reload()
    assert pump(window, lambda: window.snapshot is not first and not window.stale
                and not window.working)


def test_park_writes_a_file_with_every_detail_and_takes_the_asset_out(parking):
    from nms_savecraft.gui import actions
    window, live, vault, notes = parking
    spare = _copy(window, "Spare")
    assets = window.show("assets")
    assets._show_detail(spare)
    texts = [w.cget("text") for w in assets.detail.winfo_children() if w.winfo_class() == "TButton"]
    assert "Park in storage" in texts
    change = actions.park(window, spare)
    assert change is not None and "'Spare'" in notes[0] and "Notes (optional)" in notes[0]
    assert change.what == "park 'Spare' in storage"
    (held,) = storage.parks(window.held.changes)
    assert held.details["notes"] == "for later"
    assert _stored(vault) == []                         # nothing written before Apply
    pump(window, lambda: not window.stale)
    page = window.show("storage")
    (row,) = page.rows.values()                         # listed, waiting
    assert row.stored is None and page.cells(row)["parked"] == "waits for Apply"
    result = applied(window)
    (stored,) = _stored(vault)
    assert tools_in(live) == {1: ["Main tool"], 2: ["Main tool"]}
    d = stored.details
    base = d["base_version"]
    assert (stored.kind, stored.shown, stored.notes) == ("multitool", "Spare", "for later")
    assert (d["platform"], d["save_name"], d["game"], d["place_code"]) == (
        "steam", "First", "base", "S1")
    assert base == next(s.member.info.base_version for s in window.snapshot.live.saves
                        if s.place.slot == 1)
    assert d["release"] == window.snapshot.game_release(base)
    assert d["op"] == result.op_id and stored.parked_at
    _fresh(window)
    page = window.show("storage")
    (row,) = page.rows.values()
    cells = page.cells(row)
    assert (cells["name"], cells["kind"], cells["notes"]) == ("Spare", "Multi-tool", "for later")
    assert "First" in cells["save"] and "[S1]" in cells["save"] and cells["platform"] == "Steam"
    page.tree.selection_set(next(iter(page.rows)))
    page._show_card()
    assert set(page.buttons) == {"Fetch back...", "Notes...", "Export to a file...",
                                 "Delete from storage..."}
    assert "1 in storage" in page.count.cget("text")


def test_undo_discard_and_a_write_that_writes_nothing_leave_no_file_and_lose_no_asset(
        parking, monkeypatch):
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    window, live, vault, _notes = parking
    assert actions.park(window, _copy(window, "Spare")) is not None
    assert actions.undo_held(window) is not None and not window.held
    _fresh(window)
    assert actions.park(window, _copy(window, "Spare")) is not None
    assert actions.discard_held(window) == 1 and not window.held
    _fresh(window)
    assert actions.park(window, _copy(window, "Spare")) is not None
    said = []
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(writer, "write", lambda prepared, confirmed=(): api.WriteResult(
        None, "refused", "The save changed.", None, (), None))
    assert actions.apply_all(window).status == "refused" and window.held
    assert _stored(vault) == [] and "still wait" in said[-1]

    def refused(prepared, confirmed=()):
        raise api.TargetError("busy", "the save is in use")
    monkeypatch.setattr(writer, "write", refused)
    assert actions.apply_all(window) is None and window.held
    assert _stored(vault) == [] and "Nothing was written" in said[-1]
    assert tools_in(live) == {1: ["Main tool", "Spare"], 2: ["Main tool"]}


def _park_and_apply(window):
    from nms_savecraft.gui import actions
    assert actions.park(window, _copy(window, "Spare")) is not None
    applied(window)
    _fresh(window)


def test_notes_are_edited_on_the_storage_page(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    page = window.show("storage")
    iid = next(iter(page.rows))
    page.tree.selection_set(iid)
    page._show_card()
    monkeypatch.setattr(actions.messagebox, "asknotes",
                        lambda title, prompt, initialvalue="", **k: f"{initialvalue}, then trade")
    page.buttons["Notes..."].invoke()
    (stored,) = _stored(vault)
    assert stored.notes == "for later, then trade" and not window.held     # no save changes
    (row,) = page.rows.values()
    assert page.cells(row)["notes"] == "for later, then trade"


def test_it_is_fetched_back_into_another_save(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, live, vault, _notes = parking
    _park_and_apply(window)
    asked = []

    def pick(parent, app_, question, names, **_k):
        asked.append((question, names))
        return next(i for i, n in enumerate(names) if "Second" in n)
    monkeypatch.setattr(actions, "choose", pick)
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    page = window.show("storage")
    (row,) = page.rows.values()
    change = actions.fetch_stored(window, row.stored)
    assert change is not None and change.what == "fetch 'Spare' back from storage"
    assert asked[0][0] == "Fetch 'Spare' back into which save?"
    assert storage.waiting_fetch(window.held.changes, row.stored.path.name)
    assert pump(window, lambda: not window.stale)
    assert actions.fetch_stored(window, row.stored) is None             # once only
    assert actions.delete_stored(window, row.stored) is False           # not while it waits
    assert len(told) == 2 and all("waits to go into a save" in t for t in told)
    page.refresh()
    (iid,) = page.rows
    assert "gone" in page.tree.item(iid, "tags")                        # struck through
    applied(window)
    assert tools_in(live) == {1: ["Main tool"], 2: ["Main tool", "Spare"]}
    assert _stored(vault) == [] and list(storage.kept_dir().glob("*.json"))


def test_a_file_of_another_game_version_is_fitted_as_it_is_fetched_back(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    doc = json.loads(stored.path.read_bytes())
    doc["game"]["base_version"] = 4233                   # parked from a save of game 7.13
    doc["parked"]["base_version"] = 4233
    stored.path.write_text(json.dumps(doc), encoding="utf-8")
    (older,) = _stored(vault)
    assert older.base_version == 4233
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: next(
        i for i, n in enumerate(names) if "Second" in n))
    assert actions.fetch_stored(window, older) is not None
    applied(window)
    assert tools_in(live)[2] == ["Main tool", "Spare"] and _stored(vault) == []


def test_delete_from_storage_asks_first(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append((text, k.get("default"))) or False)
    assert actions.delete_stored(window, stored) is False and stored.path.exists()
    # the storage is copied into the vault first, so it can be put back; Enter answers No
    assert asked[0][0] == actions.DELETE_KEPT.format(name="'Spare'")
    assert "gone for good" not in asked[0][0]
    assert asked[0][1] == actions.messagebox.NO
    before = {c.id for c in api.storage_copies(vault)}
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    assert actions.delete_stored(window, stored) is True and _stored(vault) == []
    (copy,) = [c for c in api.storage_copies(vault) if c.id not in before]
    api.restore_storage(vault, copy.id)
    assert [s.shown for s in _stored(vault)] == ["Spare"]


def test_delete_says_gone_for_good_with_a_core_that_cannot_copy(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    monkeypatch.delattr(api, "copy_storage", raising=False)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or True)
    assert actions.delete_stored(window, stored) is True and _stored(vault) == []
    assert asked == [actions.DELETE_GONE.format(name="'Spare'")]


def test_the_storage_save_of_before_is_offered_once(parking, monkeypatch):
    """An offer, once, to move what the storage save holds into the folder: each a held change,
    nothing written until Apply; asked once ever."""
    from nms_savecraft.gui import actions
    window, live, vault, _notes = parking
    first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.settings = dataclasses.replace(window.settings, storage=storage.key_of(first))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, text, **k: asked.append(text) or True)
    assert actions.offer_storage_move(window) == 1
    assert len(asked) == 1 and "First" in asked[0] and "1 thing" in asked[0]
    assert window.settings.storage_offered == "1" and config.load().storage_offered == "1"
    (park,) = storage.parks(window.held.changes)
    assert park.details["save_name"] == "First" and _stored(vault) == []
    assert actions.offer_storage_move(window) == 0 and len(asked) == 1     # once only
    applied(window)
    assert [s.shown for s in _stored(vault)] == ["Spare"]
    assert tools_in(live)[1] == ["Main tool"]


def test_the_offer_said_no_to_is_not_asked_again(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes = parking
    first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.settings = dataclasses.replace(window.settings, storage=storage.key_of(first))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, text, **k: asked.append(text) or False)
    assert actions.offer_storage_move(window) == 0 and not window.held
    assert actions.offer_storage_move(window) == 0 and len(asked) == 1


def test_the_offer_cancelled_is_asked_again(parking, monkeypatch):
    """It was marked as made before its question, so a Cancel lost it."""
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes = parking
    first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    window.settings = dataclasses.replace(window.settings, storage=storage.key_of(first))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, text, **k: asked.append(k) or None)
    assert actions.offer_storage_move(window) == 0 and not window.held
    # its buttons say what each does
    assert window.settings.storage_offered == "" and asked[0]["cancel"] == "Ask me next time"
    assert asked[0]["yes"].startswith("Park ") and asked[0]["no"].startswith("Leave ")
    assert actions.offer_storage_move(window) == 0 and len(asked) == 2


def test_settings_have_no_storage_save_and_older_settings_still_read(parking):
    window, _live, _vault, _notes = parking
    page = window.show("settings")
    assert not hasattr(page, "storages")
    frames = [w.cget("text") for w in page.scroller.inner.winfo_children()
              if w.winfo_class() == "TLabelframe"]
    assert "Storage save" not in frames and "Vault" in frames
    config.app_dir().mkdir(parents=True, exist_ok=True)
    (config.app_dir() / "settings.json").write_text(
        json.dumps({"theme": "dark", "storage": "C:/somewhere|3"}), encoding="utf-8")
    kept = config.load()
    assert (kept.theme, kept.storage, kept.storage_offered) == ("dark", "C:/somewhere|3", "")


def test_what_storage_does_not_keep_is_greyed_with_why(parking):
    """An egg is parked now, with its item; a kind storage keeps not (an
    exocraft) is greyed, saying what it keeps."""
    from nms_savecraft.gui import itemactions
    window, _live, _vault, _notes = parking
    spare = _copy(window, "Spare")
    egg = dataclasses.replace(spare, asset=dataclasses.replace(spare.asset, kind="egg"))
    assert itemactions._park(window, egg, itemactions.Action).why == ""
    car = dataclasses.replace(spare, asset=dataclasses.replace(spare.asset, kind="exocraft"))
    assert itemactions._park(window, car, itemactions.Action).why == itemactions.NOT_PARKED


def test_an_older_storage_is_put_back_after_a_question(parking, monkeypatch):
    """Each full backup keeps a dated copy of the storage (core 0.6.9.1); one is put back."""
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    assert actions.park(window, _copy(window, "Spare")) is not None
    assert actions.restore_older_storage(window) is False           # not while one waits
    assert told == [actions.STORAGE_WAITS]
    applied(window)
    assert api.copy_storage(vault, label="Full backup (Savecraft)") is not None
    (stored,) = _stored(vault)
    assert actions.delete_stored(window, stored) and _stored(vault) == []
    offered = []
    monkeypatch.setattr(actions, "choose",
                        lambda parent, app_, q, names, **k: offered.append(names) or 0)
    assert actions.restore_older_storage(window) is True
    assert "1 item" in offered[0][0] and "Full backup (Savecraft)" in offered[0][0]
    assert [s.shown for s in _stored(vault)] == ["Spare"]


def test_full_backups_take_the_storage_along_unless_turned_off(parking, monkeypatch):
    from nms_savecraft.gui import actions, backups
    window, _live, _vault, _notes = parking
    calls = []

    def back_up_live(vault_root, folders, *, label="", warnings=None, include_storage=True):
        calls.append(include_storage)
        return [api.LiveBackup(folders[0], "e1", "", ""),
                api.LiveBackup(vault_root, "c1", "", "", storage=True)]
    monkeypatch.setattr(api, "back_up_live", back_up_live)
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    backups.full_backup(window)
    assert calls == [True] and "1 of the 1 save folders" in said[-1]
    assert "parked in storage is copied" in said[-1]
    page = window.show("settings")
    assert page.backup_storage.get() is True
    page.backup_storage.set(False)
    page._toggle_storage_backup()
    assert window.settings.backup_storage == "0" and not backups.with_storage(window)
    backups.full_backup(window)
    assert calls == [True, False]


def test_the_changes_page_s_undo_of_a_fetch_puts_it_back_into_storage_first(parking,
                                                                           monkeypatch):
    """The save was written first and the file moved back after; now the
    file is back in storage before the save is written (a duplicate at worst, never a loss)."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    window, live, vault, _notes = parking
    _park_and_apply(window)
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: next(
        i for i, n in enumerate(names) if "Second" in n))
    (stored,) = _stored(vault)
    assert actions.fetch_stored(window, stored) is not None
    applied(window)
    _fresh(window)
    assert _stored(vault) == [] and tools_in(live)[2] == ["Main tool", "Spare"]
    seen = []
    real = writer.undo

    def undo(*a, **k):
        seen.extend(s.shown for s in _stored(vault))   # back in storage before the write
        return real(*a, **k)
    monkeypatch.setattr(writer, "undo", undo)
    change = writer.changes(vault)[0]
    assert change["what"] == "fetch 'Spare' back from storage", change["what"]
    result = actions.undo_change(window, change)
    assert result is not None and result.status == "done"
    assert seen == ["Spare"] and [s.shown for s in _stored(vault)] == ["Spare"]
    assert tools_in(live)[2] == ["Main tool"] and storage._kept("fetched") == []


def test_what_a_busy_storage_left_is_tried_again_then_told(parking, monkeypatch):
    """Tried again in the background a few times; what stays is said."""
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes = parking
    calls, told = [], []
    left = storage.Left("op", [], [storage.Fetch("x.json", "Spare")])
    monkeypatch.setattr(storage, "finish", lambda vault, l: calls.append(1) or l)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "STORAGE_PAUSE_MS", 10)
    actions.finish_storage_later(window, None, left, tries=2)
    assert pump(window, lambda: told, seconds=10)
    assert len(calls) == 2 and "'Spare' went into its save" in told[0]
    calls.clear()
    told.clear()
    answers = [left, storage.Left("op")]
    monkeypatch.setattr(storage, "finish", lambda vault, l: calls.append(1) or answers.pop(0))
    actions.finish_storage_later(window, None, left, tries=3)
    assert pump(window, lambda: len(calls) == 2, seconds=10)
    pump(window, lambda: False, seconds=0.3)
    assert told == []                                   # finished the second time: nothing said


def test_one_left_out_of_storage_is_listed_and_put_back(parking):
    """A save put back to before a fetch some other way (NMS Save Vault's undo, a restore):
    the Storage page lists its file from the change's state, to put back into storage."""
    from types import SimpleNamespace
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    storage.around_write(vault, [SimpleNamespace(stores=(storage.Fetch(stored.path.name,
                                                                       "Spare"),))],
                         lambda: SimpleNamespace(status="done", op_id="op-x"))
    page = window.show("storage")
    page.snap = dataclasses.replace(window.snapshot, change_states={"op-x": "put_back"})
    page.refresh()
    ((iid, row),) = page.rows.items()
    assert row.kept is not None and page.cells(row)["parked"] == "left out of storage"
    page.tree.selection_set(iid)
    page._show_card()
    assert set(page.buttons) == {"Put back into storage"}
    page.buttons["Put back into storage"].invoke()
    assert [s.shown for s in _stored(vault)] == ["Spare"] and storage._kept("fetched") == []


# --- storage and parking: integrity and concurrency ----------------------------------------------

def test_a_park_whose_file_could_not_be_read_back_is_not_held(parking, monkeypatch):
    """A file Fetch back cannot read was parked, its asset out of its save."""
    from nms_savecraft import share
    from nms_savecraft.gui import actions
    window, live, _vault, _notes = parking
    monkeypatch.setattr(share, "export_asset", lambda root, a, base: b'{"format": "x"}')
    said = []
    for name in ("showinfo", "showerror"):
        monkeypatch.setattr(actions.messagebox, name, lambda *a, **k: said.append(a[1]))
    assert actions.park(window, _copy(window, "Spare")) is None
    assert not window.held and tools_in(live)[1] == ["Main tool", "Spare"]
    assert any("Fetch back could not read its file back" in s for s in said), said


def test_a_write_that_stops_with_an_error_keeps_what_it_parks_and_says_so(parking,
                                                                          monkeypatch):
    """Any error took the parked files back, though it may have come after
    the save was written (the asset then in neither)."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    assert actions.park(window, _copy(window, "Spare")) is not None
    assert pump(window, lambda: not window.stale)

    def broken(*a, **k):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(writer, "write", broken)
    said = []
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    assert actions.apply_all(window) is None and window.held
    assert [s.shown for s in _stored(vault)] == ["Spare"]
    (text,) = said
    assert text.startswith("The write stopped: ") and "kept in storage ('Spare')" in text


def test_a_storage_part_still_waiting_stops_what_could_lose_an_asset(parking, monkeypatch):
    """A write's storage part tried again later raced an undo, a fetch, a
    delete or a restore; and a window closed meanwhile dropped it. Now each waits for it (one
    try, else said), and the close keeps it for the next start, saying so."""
    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    left = storage.Left("op-z", [stored.path], [], {stored.path: "Spare"})
    real = storage.finish
    tries = []
    monkeypatch.setattr(storage, "finish", lambda v, lf: tries.append(1) or lf)    # busy
    told = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    actions._pending(window)[0] = (vault, left)
    change = writer.changes(vault)[0]
    assert actions.undo_change(window, change) is None
    assert actions.fetch_stored(window, stored) is None
    assert actions.delete_stored(window, stored) is False and stored.path.exists()
    assert actions.restore_older_storage(window) is False
    assert told == [actions.STORAGE_PENDING] * 4 and len(tries) == 4
    actions.storage_on_close(window)
    assert told[-1] == actions.STORAGE_AT_CLOSE and actions._pending(window) == {}
    assert (config.app_dir() / storage.LEFT_FILE).exists()
    # the next start finishes it
    monkeypatch.setattr(storage, "finish", real)
    assert actions.finish_left_at_start(window) == 1
    assert pump(window, lambda: not actions._pending(window), seconds=10)
    assert json.loads(stored.path.read_bytes())["parked"]["op"] == "op-z"
    assert not (config.app_dir() / storage.LEFT_FILE).exists()


def test_a_park_put_back_since_is_shown_and_asked_before_fetching(parking, monkeypatch):
    """An undo or a restore put its asset back in its save; fetched too,
    it was there twice."""
    from nms_savecraft.gui import actions, pages_storage
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    (stored,) = _stored(vault)
    states = {stored.details["op"]: "put_back"}
    monkeypatch.setattr(window, "snapshot", dataclasses.replace(window.snapshot,
                                                                change_states=states))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda title, text, **k: asked.append(text) or False)
    assert actions.fetch_stored(window, stored) is None
    assert asked == [actions.BACK_IN_SAVE.format(name="'Spare'")]
    page = window.show("storage")
    page.snap = window.snapshot
    page.refresh()
    (row,) = page.rows.values()
    assert page.cells(row)["parked"] == pages_storage.BACK


def test_typing_in_the_filter_reads_no_file_again(parking, monkeypatch):
    """Every key typed re-read every file on the window's thread."""
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes = parking
    _park_and_apply(window)
    page = window.show("storage")
    page.refresh()
    reads = []
    real, kept = actions.stored_items, storage.stranded
    monkeypatch.setattr(actions, "stored_items", lambda app: reads.append(1) or real(app))
    monkeypatch.setattr(storage, "stranded", lambda states: reads.append(2) or kept(states))
    for typed in ("S", "Sp", "Spx"):
        page.filter_text.set(typed)
    assert page.rows == {} and reads == []
    page.filter_text.set("")
    assert len(page.rows) == 1 and reads == []
    page.refresh()
    assert reads == [1, 2]


def test_an_older_storage_waits_for_a_write_and_names_what_is_there_twice(parking,
                                                                          monkeypatch):
    """It could start while a change was written; and what it brought back
    though it was fetched since was not said."""
    from types import SimpleNamespace
    from nms_savecraft.gui import actions
    window, _live, vault, _notes = parking
    _park_and_apply(window)
    assert api.copy_storage(vault, label="Full backup (Savecraft)") is not None
    (stored,) = _stored(vault)
    storage.around_write(vault, [SimpleNamespace(stores=(storage.Fetch(stored.path.name,
                                                                       "Spare"),))],
                         lambda: SimpleNamespace(status="done", op_id="op-x"))
    offered, told = [], []
    monkeypatch.setattr(actions, "choose",
                        lambda parent, app_, q, names, **k: offered.append(names) or 0)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(window, "working", True)
    assert actions.restore_older_storage(window) is False and offered == []
    monkeypatch.setattr(window, "working", False)
    assert actions.restore_older_storage(window) is True
    assert [s.shown for s in _stored(vault)] == ["Spare"]
    assert told == [actions.REFETCHED.format(names="'Spare'")]
