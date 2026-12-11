"""Jump to egg (user need 53): an egg's card has a button, and its right-click menu the same entry,
that opens the inventory holding its item with that slot selected; greyed, saying why, when
no inventory holds it. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft.gui import itemactions

from .test_gui import close, inventory, open_app, pump, save, slot, world  # noqa: F401


def _open(world, tmp_path, *, with_item=True):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    egg_item = slot("EGG1", 1, 3, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {
        "Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
        "Seed": [True, "0x61"]}, "Inventory": inventory(*([egg_item] if with_item else []))})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    try:
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def _jump(window, egg):
    return next(a for group in itemactions.of_asset(window, egg, here="assets") for a in group
                if a.text == itemactions.JUMP_TO_EGG)


def test_jump_to_egg_opens_the_inventory_holding_it_with_its_slot_selected(world, tmp_path):
    with testing.game_closed():
        window = _open(world, tmp_path)
        try:
            egg = next(c for c in window.snapshot.index.copies if c.asset.kind == "egg")
            action = _jump(window, egg)
            assert action.command is not None and not action.why
            action.command()
            window.update()
            assert window.current == "inventories"
            page = window.pages["inventories"]
            assert page.container is not None and page.container.owner == "ship"
            assert page.sel is not None and page.sel.item.lstrip("^") == "EGG1"
            assert (page.sel.x, page.sel.y) == (3, 0)
        finally:
            close(window)


def test_the_egg_s_card_has_the_button(world, tmp_path):
    from tkinter import ttk
    with testing.game_closed():
        window = _open(world, tmp_path)
        try:
            page = window.show("assets")
            egg = next(c for c in window.snapshot.index.copies if c.asset.kind == "egg")
            page.show_copy(egg)
            window.update()
            todo, buttons = [page.detail], []
            while todo:
                w = todo.pop()
                todo.extend(w.winfo_children())
                if isinstance(w, ttk.Button):
                    buttons.append(w.cget("text"))
            assert itemactions.JUMP_TO_EGG in buttons
        finally:
            close(window)


def test_an_egg_no_inventory_holds_is_greyed_with_why(world, tmp_path):
    with testing.game_closed():
        window = _open(world, tmp_path, with_item=False)
        try:
            eggs = [c for c in window.snapshot.index.copies if c.asset.kind == "egg"]
            if not eggs:
                pytest.skip("the core lists no egg without its item")
            action = _jump(window, eggs[0])
            assert action.why == itemactions.NO_EGG_ITEM
        finally:
            close(window)


def test_other_kinds_have_no_jump_to_egg(world, tmp_path):
    with testing.game_closed():
        window = _open(world, tmp_path)
        try:
            ship = next(c for c in window.snapshot.index.copies if c.asset.kind == "ship")
            texts = [a.text for g in itemactions.of_asset(window, ship, here="assets") for a in g]
            assert itemactions.JUMP_TO_EGG not in texts
        finally:
            close(window)


# --- regression tests -----------------------------------------------------------------------

def _snap(tmp_path, first):
    from nms_savecraft import config
    from nms_savecraft.gui import loader

    from .test_gamedata import build_root
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    return loader.load(settings, tmp_path / "cache", folders=[live], history=False)


def _egg_slot(item="EGG1"):
    s = slot(item, 1, 3, kind="Product")
    s["MaxAmount"] = 1
    return s


def _first_egg(snap):
    return next(c for c in snap.index.copies if c.asset.kind == "egg" and c.asset.index == 0)


EGG = {"CreatureID": "^QUAD_PET", "CustomName": "Speckled", "CreatureSeed": [True, "0x4"]}


def test_r38_1_an_egg_whose_only_item_is_in_a_grave_the_game_does_not_show_has_no_jump(tmp_path):
    """Egg check says NO ITEM (the grave's copy does not count while the game
    shows no grave), so Jump to egg is greyed too, never opening the grave."""
    from types import SimpleNamespace

    from nms_savecraft import eggcheck
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [dict(EGG)]
    psd["SpawnGrave"] = False
    psd["GraveInventory"] = inventory(_egg_slot())
    snap = _snap(tmp_path, first)
    (live_save,) = snap.live.saves
    kinds = {(i.context, i.egg): i.kind for i in eggcheck.of_facts(live_save.facts)}
    assert kinds.get(("base", 1)) == eggcheck.NO_ITEM
    app = SimpleNamespace(snapshot=snap, storage_place=lambda: None)
    assert itemactions.egg_stack(app, _first_egg(snap)) is None
    action = next(a for g in itemactions.of_asset(app, _first_egg(snap), here="assets")
                  for a in g if a.text == itemactions.JUMP_TO_EGG)
    assert action.why == itemactions.NO_EGG_ITEM


def test_r38_2_an_egg_item_spelled_with_a_leading_zero_is_found_as_location_finds_it(tmp_path):
    """^EGG01 is egg 1 to Location and Egg check (copies.egg_number); Jump to
    egg finds it too."""
    from types import SimpleNamespace

    from nms_savecraft import present
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["Eggs"] = [dict(EGG)]
    psd["Inventory"]["Slots"].append(_egg_slot("EGG01"))
    snap = _snap(tmp_path, first)
    (live_save,) = snap.live.saves
    assert (live_save.place, "base", 1) in present.egg_places(snap.found.stacks, {})
    found = itemactions.egg_stack(SimpleNamespace(snapshot=snap), _first_egg(snap))
    assert found is not None and found.item.lstrip("^") == "EGG01"
