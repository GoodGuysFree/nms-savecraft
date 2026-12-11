"""The card's Location, not the galaxy alone: an egg says the inventory holding its item
("ship: <name>"). Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import present

from .test_gui import close, inventory, open_app, pump, save, slot, world  # noqa: F401


def test_an_egg_s_card_names_the_ship_holding_it(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    egg_item = slot("EGG1", 1, 0, kind="Product")
    egg_item["MaxAmount"] = 1
    first = save("First")
    psd = first["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"].append({"Name": "Nest", "Resource": {
        "Filename": "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN",
        "Seed": [True, "0x61"]}, "Inventory": inventory(egg_item)})
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled",
                    "CreatureSeed": [True, "0x4"]}]
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            page = window.show("assets")
            egg = next(c for c in window.snapshot.index.copies if c.asset.kind == "egg")
            assert page._egg_place(egg) == "Ship: Nest"
            rows = dict(present.facts(egg, window.snapshot.data, location=page._egg_place(egg)))
            assert rows["Location"] == "Ship: Nest" and "Galaxy" not in rows
        finally:
            close(window)
