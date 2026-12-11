"""Copies of eggs and Export many, each a test that failed before its fix.
Made-up saves only; no real Tk dialog."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import copies

from .test_copies import egg, egg_item, empty_egg, hold, save as copies_save, ship, tool
from .test_gui import close, open_app, pump
from .test_gui import save as gui_save
from .test_gui import world  # noqa: F401 - the fixture
from .test_items import inventory, slot


def _product(item, x):
    return {"Type": {"InventoryType": "Product"}, "Id": f"^{item}", "Amount": 1,
            "MaxAmount": 10, "DamageFactor": 0.0, "FullyInstalled": True,
            "AddedAutomatically": False, "Index": {"X": x, "Y": 0}}


def _nest(eggs, items, **more):
    root = copies_save("S", [tool("Spark", 7)], [ship("Swift")], [False])
    psd = root["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = eggs
    psd["Inventory"] = dict(hold(), Slots=items)
    psd.update(more)
    return testing.obfuscated(root)


def _applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


# --- give_eggs_back counts only the first inventory of each owner -----------------------

def test_control_two_eggs_copied_one_after_the_other_take_two_slots_and_two_items():
    """copy_many builds each copy from the target as held: two eggs in a row get distinct
    slots and items (clean)."""
    source = _nest([egg("A", 1), egg("B", 2), empty_egg()], [egg_item(1, x=0), egg_item(2, x=1)])
    target = _nest([egg("Mine", 5), empty_egg(), empty_egg(), empty_egg()], [egg_item(1, x=0)])
    eggs = [a for a in api.assets_of(source) if a.kind == "egg"]
    for a in eggs:
        target = _applied(target, copies.copy_asset(source, a, target))
    assert sorted(copies._egg_items(target)) == [1, 2, 3]


# --- an egg past the game's 18 gets an item the game rejects ----------------------------

# --- export_many never offers to move an egg out first (S25) ----------------------------

def test_export_many_offers_the_egg_out_first(world, tmp_path, monkeypatch):
    """S25: a ship holding an egg's item is not shared: 'the window offers to do that first
    (...) then goes on with the copy, move, park or export'. export_to calls _egg_first;
    export_many does not: the ship is only listed as not saved."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world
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
    out = tmp_path / "files"
    out.mkdir()
    asked, told = [], []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            nest = next(c for c in window.snapshot.index.copies if c.asset.name == "Nest")
            swift = next(c for c in window.snapshot.index.copies
                         if c.asset.name == "Swift" and c.place.slot == 1)
            actions.export_many(window, [nest, swift])
            assert any("Move the egg" in q for q in asked), (asked, told)
        finally:
            close(window)


# --- several saves, eggs only: the question never says a save was left out --------------

def _two_saves(live, lost_in_other_version=False):
    for slot_no, base in ((1, None), (2, 4232)):
        root = gui_save(f"S{slot_no}")
        root["BaseContext"]["PlayerStateData"]["Eggs"] = [egg("Lost", slot_no), empty_egg()]
        extra = {"base_version": base} if base else {}
        testing.write_steam_save(live, slot_no, root, name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, **extra)


# --- a file refused when it is put in is not named ---------------------------------------

def test_a_file_that_cannot_go_in_is_named_with_why(world, tmp_path, monkeypatch):
    """docs/using.md: 'Pick several files ... a change for each, and a file that cannot go in
    is named with why.' A file refused while it is put in (here: no free companion slot left
    for the second) is said in its own box without its name, and the summary names only the
    files that could not be read."""
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft.gui import actions
    live, settings, cache = world

    def pet(name, seed=0):
        return {"CreatureID": "^QUAD_PET" if name else "^", "CustomName": name,
                "CreatureSeed": [bool(name), f"0x{seed:X}"],
                "BirthTime": 1_700_000_000 + seed if name else 0,
                "Biome": {"Biome": "Lush"}, "Descriptors": []}
    for slot_no, pets in ((1, [pet("Fang", 5), pet("Wolf", 7)]), (2, [pet("Mine", 6), pet("")])):
        root = gui_save("First" if slot_no == 1 else "Second")
        psd = root["BaseContext"]["PlayerStateData"]
        psd["Pets"], psd["UnlockedPetSlots"] = pets, [True] * len(pets)
        psd["PetAccessoryCustomisation"] = [{"Data": [{"SelectedCustomisation": "^"}]} for _ in pets]
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)
    out = tmp_path / "files"
    out.mkdir()
    said = []
    monkeypatch.setattr(actions.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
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
            said.clear()
            actions.import_from(window)
            assert len(window.held) == 1, said
            assert any("Wolf.scc" in m for m in said), said
        finally:
            close(window)


# --- one save that may not be changed is asked the egg question first -------------------

