"""Export many and eggs, and the unlock question for one of several files, each a test that
failed before its fix. Made-up saves only; no real Tk dialog. The known-creatures test reads
the unpacked game data folder (set NMS_SAVECRAFT_TEST_GAMEDATA; read only) and is skipped where
it is not."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata

from .test_gui import close, open_app, pump
from .test_gui import save as gui_save
from .test_gui import world  # noqa: F401 - the fixture
from .gamedata_env import GAMEDATA
from .test_items import inventory, slot

NMSDATA = GAMEDATA


def _real_known():
    """The creature ids actions._creatures gives with the real newest game-data set."""
    if NMSDATA is None or not (NMSDATA / "sets").is_dir():
        pytest.skip("no game-data export here")
    from nms_savecraft.gui import actions
    newest = gamedata.sets(NMSDATA)[-1]
    data = gamedata.GameData(NMSDATA, newest.build)
    return actions._creatures(SimpleNamespace(snapshot=SimpleNamespace(data=data))), data


# --- ids only the model-file table names count as known creatures ----------------------

# --- export_many offers the egg-out for a save it may not change ------------------------

def _egg_ship_world(live):
    item = slot("EGG1", 1, 0, kind="Product")
    item["MaxAmount"] = 1
    first = gui_save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {
        "Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
        "Seed": [True, "0x61"]}, "Inventory": inventory(item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    psd["FreighterInventory"] = inventory()
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)


def test_export_many_does_not_offer_an_egg_out_it_cannot_make(world, tmp_path, monkeypatch):
    """export_many now calls _egg_first after source_readiness (any platform, game running
    or not). For a save Savecraft may read but not change (an Xbox save: readiness says
    'Steam saves only'; simulated here by patching writer.readiness), _egg_first asks 'Move
    the egg ... first?' and only then run_edit's _ready refuses: the pattern fixed for one save before."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import writer
    from nms_savecraft.gui import actions
    live, settings, cache = world
    _egg_ship_world(live)
    out = tmp_path / "files"
    out.mkdir()
    asked, told = [], []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            nest_ = next(c for c in window.snapshot.index.copies if c.asset.name == "Nest")
            monkeypatch.setattr(writer, "readiness",
                                lambda *a, **k: "Savecraft changes Steam saves only, for now.")
            actions.export_many(window, [nest_])
            assert not window.held
            assert any("Steam saves only" in t for t in told), (asked, told)
            assert not any("Move the egg" in q for q in asked), (asked, told)
        finally:
            close(window)


# --- several files: the unlock question does not say which file it is for ---------------

def test_the_unlock_question_for_one_of_several_files_names_it(world, tmp_path, monkeypatch):
    """A file refused while it is put in (an EditError) is named, but a file's own question
    (Edit.ask: unlock a companion slot; an older file's upgrade) is asked as 'That save has no
    free companion slot. Unlock one there...?' with no file name, so with several files the
    user cannot tell which companion a slot is unlocked for."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def pet(name, seed=0):
        return {"CreatureID": "^QUAD_PET" if name else "^", "CustomName": name,
                "CreatureSeed": [bool(name), f"0x{seed:X}"],
                "BirthTime": 1_700_000_000 + seed if name else 0,
                "Biome": {"Biome": "Lush"}, "Descriptors": []}
    for slot_no, pets, unlocked in ((1, [pet("Fang", 5), pet("Wolf", 7)], [True, True]),
                                    (2, [pet("Mine", 6), pet(""), pet("")], [True, True, False])):
        root = gui_save("First" if slot_no == 1 else "Second")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Pets"], psd["UnlockedPetSlots"] = pets, unlocked
        psd["PetAccessoryCustomisation"] = [{"Data": [{"SelectedCustomisation": "^"}]} for _ in pets]
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    out = tmp_path / "files"
    out.mkdir()
    asked, said = [], []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            pets = sorted((c for c in window.snapshot.index.copies
                           if c.asset.kind == "companion" and c.asset.name in ("Fang", "Wolf")),
                          key=lambda c: c.asset.name)
            files = actions.export_many(window, pets)
            assert sorted(f.name for f in files) == ["companion-Fang.scc", "companion-Wolf.scc"]
            monkeypatch.setattr(actions.filedialog, "askopenfilenames",
                                lambda **k: tuple(str(f) for f in sorted(files)))
            monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: next(
                i for i, s in enumerate(window.snapshot.live.saves) if s.place.slot == 2))
            asked.clear()
            said.clear()
            actions.import_from(window)
            assert len(window.held) == 2, (asked, said)
            unlock = [q for q in asked if "Unlock one there" in q]
            assert unlock, (asked, said)
            assert all("Wolf.scc" in q for q in unlock), (asked, said)
        finally:
            close(window)
