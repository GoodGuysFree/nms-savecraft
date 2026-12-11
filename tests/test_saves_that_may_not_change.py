"""A save that may not change, in the several-at-once flows: each a test that failed before
its fix, and a control (a mix of those flows applies as one write). Made-up saves only;
every dialog is patched."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from .test_gui import SHIP, close, open_app, pump, save, world  # noqa: F401 (world: a fixture)
from .test_items import inventory, slot

OTHER_VERSION = 4232            # the test game data (7.13) is for 4233: this save may not change


def _window(world_, tmp_path):
    from nms_save_vault.core import api
    live, settings, cache = world_
    api.create_vault(tmp_path / "vault")
    window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                      watch=False, vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def _tool(name, seed):
    return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                       "Seed": [True, f"0x{seed}"]},
            "Seed": [True, f"0x{seed}"], "Store": inventory()}


_EMPTY_TOOL = {"Name": "", "Resource": {"Filename": ""}, "Store": inventory()}


# --- several at once: the egg is moved out for a move the target then refuses -----------

def test_move_many_moves_no_egg_out_for_a_target_that_may_not_change(world, tmp_path,
                                                                            monkeypatch):
    """move_many offers every Steam save as the target (any game version). For a ship holding
    an egg's item, _egg_first checks only the SOURCE may change, asks, and holds the
    egg-out; only then run_move's _ready refuses the target ('another game version'). The
    ship stays, and a change the user never wanted (the egg moved into the exosuit) is held.
    The several-saves flows say a target that may not change before any question."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    egg_item = slot("EGG1", 1, 0, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {"Filename": SHIP,
                                                              "Seed": [True, "0x61"]},
                                 "Inventory": inventory(egg_item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    psd["FreighterInventory"] = inventory()
    second = save("Second")
    second["BaseContext"]["PlayerStateData"]["ShipOwnership"].append(
        {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": inventory()})
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, second, name="Second", saved_at=1_790_000_100,
                             base_version=OTHER_VERSION)
    told, asked = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: 0)
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            nest = next(c for c in window.snapshot.index.copies if c.asset.name == "Nest")
            assert actions.move_many(window, [nest]) == 0
            assert any("game version" in t for t in told), told
            # nothing may be moved, so nothing should be held: the egg stays in the ship
            assert not window.held, ([c.what for c in window.held.changes], asked)
        finally:
            close(window)


# --- several at once: a target that may not change is said once per asset --------------

def test_copy_many_says_once_that_the_target_may_not_change(world, tmp_path, monkeypatch):
    """copy_many (and move_many, park_many, _import_many) never checks the target before its
    loop: each asset's run_edit refuses it with its own box, three identical boxes for three
    multi-tools. The several-saves flows (_none_changeable) say it once."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    tools = {1: [_tool("Main tool", 1), _tool("Spare A", 2), _tool("Spare B", 3),
                 _tool("Spare C", 4)],
             2: [_tool("Main tool", 1), _EMPTY_TOOL, _EMPTY_TOOL, _EMPTY_TOOL]}
    for slot_no in (1, 2):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools[slot_no]
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        extra = {"base_version": OTHER_VERSION} if slot_no == 2 else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: 0)
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            spares = [c for c in window.snapshot.index.copies if c.asset.name.startswith("Spare")]
            assert len(spares) == 3
            assert actions.copy_many(window, spares) == 0
            refusals = [t for t in told if "another game version" in t]
            assert len(refusals) <= 1, told
        finally:
            close(window)


# --- one save, a look or learning: the questions come before 'this save may not change' -

@pytest.mark.parametrize("action", ["take_player_look", "learn_from", "take_look"])
def test_a_save_that_may_not_change_is_told_so_before_any_question(world, tmp_path,
                                                                          monkeypatch, action):
    """Rename and Optimize say a save that may not change before any
    question. 'Take a look from another save...' on such a save asks which save and what to
    take (two questions), 'Learn from another save...' asks which save, and only then is the
    save refused."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    for slot_no in (1, 2):
        extra = {"base_version": OTHER_VERSION} if slot_no == 2 else {}
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["KnownTech"] = ["^A"] if slot_no == 1 else []
        psd["CharacterCustomisationData"] = [{"SelectedPreset": f"^P{slot_no}"}]
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    asked, told = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: asked.append(q) or 0)
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            if action == "take_look":           # a ship's card: 'Swift' of slot 2, model in slot 1
                swift = next(c for c in window.snapshot.index.copies
                             if c.place == by_slot[2] and c.asset.name == "Swift")
                actions.take_look(window, swift)
            else:
                getattr(actions, action)(window, by_slot[2])
            assert not window.held
            assert any("game version" in t for t in told), told
            assert asked == [], f"asked {asked} before saying the save may not change"
        finally:
            close(window)


# --- several files into a save that may not change: one box per file -------------------

def test_import_many_says_once_that_the_save_may_not_change(world, tmp_path, monkeypatch):
    """_import_many never checks the save picked: each file's run_edit refuses it with its own
    box (two files, two identical boxes), and the summary then lists each file as 'not put in
    (said above)'."""
    from nms_save_vault.core import api

    from nms_savecraft import share
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    tools = {1: [_tool("Main tool", 1), _tool("Spare A", 2), _tool("Spare B", 3)],
             2: [_tool("Main tool", 1), _EMPTY_TOOL, _EMPTY_TOOL]}
    for slot_no in (1, 2):
        root = save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools[slot_no]
        root["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
        extra = {"base_version": OTHER_VERSION} if slot_no == 2 else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)
    member = api.scan_save_dir(live).slots[1].newest
    source = api.read_member(member).root
    files = []
    for a in api.assets_of(source):
        if a.kind == "multitool" and a.name.startswith("Spare"):
            path = tmp_path / share.file_name(a)
            path.write_bytes(share.export_asset(source, a, member.info.base_version))
            files.append(path)
    assert len(files) == 2
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}
            targets = [s.place for s in window.snapshot.live.saves if s.place.platform == "steam"]
            monkeypatch.setattr(actions, "choose",
                                lambda parent, app_, q, names, **_k: targets.index(by_slot[2]))
            assert actions._import_many(window, files) is None
            refusals = [t for t in told if t.startswith("This save is from another game version")]
            assert len(refusals) <= 1, told
        finally:
            close(window)


# --- Export the N selected while a change is being written -------------------------------

def test_export_many_waits_while_a_change_is_written(world, tmp_path, monkeypatch):
    """export_many (new) checks neither _working nor _shown_old, as every other several-at-once
    flow does. While a change is written (busy keeps the window live) it asks the folder and
    the egg question, the user says yes, the egg-out is dropped by run_edit ('A change is being
    written', status bar only), and the summary says the ship 'holds an egg's item'."""
    from nms_savecraft.gui import actions
    live, _settings, _cache = world
    egg_item = slot("EGG1", 1, 0, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {"Filename": SHIP,
                                                              "Seed": [True, "0x61"]},
                                 "Inventory": inventory(egg_item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    psd["FreighterInventory"] = inventory()
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    out = tmp_path / "files"
    out.mkdir()
    asked, told = [], []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: asked.append("folder")
                        or str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: 0)
    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            nest = next(c for c in window.snapshot.index.copies if c.asset.name == "Nest")
            window.working = True                   # as during busy(): a write under way
            try:
                actions.export_many(window, [nest])
            finally:
                window.working = False
            assert asked == [], (asked, told)
        finally:
            close(window)


# --- control: a mix of several flows applies as one write -----------------------------------

def test_a_mix_of_several_at_once_copies_looks_and_learning_applies(world, tmp_path,
                                                                          monkeypatch):
    """Park two of A's spares in the vault's storage at once, rename S, give A B's look,
    teach B what A knows; Apply writes all of it, the parked files with it."""
    from dataclasses import replace

    from nms_save_vault.core import api

    from nms_savecraft import storage
    from nms_savecraft.gui import actions
    from .test_gui import applied
    live, _settings, _cache = world
    tools = {1: [_tool("Main tool", 1), _tool("Spare A", 2), _tool("Spare B", 3)],
             2: [_tool("Main tool", 1), _EMPTY_TOOL, _EMPTY_TOOL],
             3: [_tool("Main tool", 1), _EMPTY_TOOL, _EMPTY_TOOL]}
    for slot_no in (1, 2, 3):
        root = save(f"S{slot_no}")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Multitools"] = tools[slot_no]
        psd["ActiveMultioolIndex"] = 0
        psd["KnownTech"] = ["^A"] if slot_no == 1 else []
        psd["CharacterCustomisationData"] = [{"SelectedPreset": f"^P{slot_no}"}]
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no)
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: "Store renamed")
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "")
    picks, offered_kinds = [], []
    monkeypatch.setattr(actions, "choose", lambda parent, app_, q, names, **_k: picks.pop(0)(names))
    monkeypatch.setattr(actions, "choose_kinds", lambda app, counts, **k: offered_kinds.append(
        (counts, k)) or {kind for c in counts for kind in c})     # every kind offered

    def label(part):
        return lambda names: next(i for i, n in enumerate(names) if part in n)

    with testing.game_closed():
        window = _window(world, tmp_path)
        try:
            by_slot = {s.place.slot: s.place for s in window.snapshot.live.saves}

            def fresh():
                first = window.snapshot
                window.reload()
                assert pump(window, lambda: window.snapshot is not first and not window.working
                            and not window.stale)

            def copy_of(name, slot_no):
                return next(c for c in window.snapshot.index.copies
                            if c.asset.name == name and c.place == by_slot[slot_no])
            assert actions.park_many(window, [copy_of("Spare A", 1), copy_of("Spare B", 1)]) == 2
            fresh()
            actions.rename_save(window, by_slot[3], "S3")
            fresh()
            picks[:] = [label("S2"), lambda names: 0]
            assert actions.take_player_look(window, by_slot[1]) is not None
            fresh()
            picks[:] = [label("S1")]
            assert actions.learn_from(window, by_slot[2]) is not None
            fresh()
            assert len(window.held) == 5, [c.what for c in window.held.changes]
            applied(window)
            assert not window.held, told
            names = {n: sorted(a.name for a in api.assets_of(api.read_member(
                api.scan_save_dir(live).slots[n].newest).root) if a.kind == "multitool")
                for n in (1, 2, 3)}
            assert names == {1: ["Main tool"], 2: ["Main tool"], 3: ["Main tool"]}, (names, told)
            kept = storage.listed(storage.storage_dir(window.vault_root))
            assert len(kept[0]) + len(kept[1]) == 2
        finally:
            close(window)
