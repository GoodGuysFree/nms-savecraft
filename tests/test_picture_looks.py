"""How each ship and multi-tool is coloured, read with the save's facts for its picture
(checked against the game): a ship's ShipUsesLegacyColours[i] and its
fabricator customisation (CharacterCustomisationData 3-8 for ships 0-5, 17-22 for ships
6-11), a multi-tool's UseLegacyColours. Kept in the cache with the save's facts. Made-up
saves."""
from __future__ import annotations

import json

from nms_save_vault.core import api, testing

from nms_savecraft import saveindex

from .test_held import SHIP, TOOL, save

NOTHING = {"DescriptorGroups": [], "PaletteID": "^", "Colours": [], "TextureOptions": [],
           "BoneScales": [], "Scale": 1.0}
BUILT = {"DescriptorGroups": ["^DROPS_COCKS13"], "PaletteID": "^SHIP_METALLIC",
         "Colours": [{"Palette": {"Palette": "Paint", "ColourAlt": "Primary", "Index": -1},
                      "Colour": [0.5, 0.5, 0.5, 1.0]}], "TextureOptions": [],
         "BoneScales": [], "Scale": 1.0}


def _coloured():
    root = save(tools=2)
    psd = root["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"] = [
        {"Name": f"Ship {i}", "Resource": {"Filename": SHIP, "Seed": [True, f"0x{i + 0x51:X}"]}}
        for i in range(8)]
    psd["ShipUsesLegacyColours"] = [i == 2 for i in range(12)]
    looks = [{"SelectedPreset": "^", "CustomData": dict(NOTHING)} for _ in range(23)]
    looks[1 + 3]["CustomData"] = dict(BUILT)                # ship 1
    looks[7 + 11]["CustomData"] = dict(BUILT)               # ship 7
    psd["CharacterCustomisationData"] = looks
    psd["Multitools"][1]["UseLegacyColours"] = True
    psd["Multitools"][0]["UseLegacyColours"] = False
    assert psd["Multitools"][1]["Resource"]["Filename"] == TOOL
    return root


def test_a_save_s_facts_say_how_each_ship_and_multi_tool_is_coloured():
    root = testing.obfuscated(_coloured())
    looks = saveindex.root_facts(root).looks
    assert set(looks) == {"base|ship|1", "base|ship|2", "base|ship|7", "base|multitool|1"}
    assert looks["base|ship|2"] == {"legacy": True}
    assert looks["base|multitool|1"] == {"legacy": True}
    assert set(looks["base|ship|1"]) == {"custom"}
    assert api.items(looks["base|ship|1"]["custom"], "DescriptorGroups") == ["^DROPS_COCKS13"]
    assert api.get(looks["base|ship|7"]["custom"], "PaletteID") == "^SHIP_METALLIC"


def test_the_cache_keeps_them_and_a_file_without_them_is_read_again(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _coloured(), name="Main")
    cache = tmp_path / "cache"
    first = saveindex.read_live([live], cache_dir=cache)
    assert first.saves[0].facts.looks["base|ship|2"] == {"legacy": True}
    (cached,) = cache.glob("*.json")
    held = json.loads(cached.read_text(encoding="utf-8"))
    # as the save keeps it (its keys obfuscated): read by name when it is drawn
    assert api.items(held["looks"]["base|ship|1"]["custom"], "DescriptorGroups") == [
        "^DROPS_COCKS13"]
    held.pop("looks")                       # as an older Savecraft wrote it
    cached.write_text(json.dumps(held), encoding="utf-8")
    again = saveindex.read_live([live], cache_dir=cache)
    assert again.saves[0].facts.looks == first.saves[0].facts.looks
    held["looks"] = {"base|ship|1": [True, None]}       # an older shape: read again too
    cached.write_text(json.dumps(held), encoding="utf-8")
    assert saveindex.read_live([live], cache_dir=cache).saves[0].facts.looks == \
        first.saves[0].facts.looks


def test_the_card_draws_a_ship_with_its_save_s_look(tmp_path, monkeypatch):
    import time

    import pytest
    tk = pytest.importorskip("tkinter")
    from nms_savecraft.gui import pages_assets

    from .test_gui import close, open_app
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _coloured(), name="Main", saved_at=1_790_000_000)
    asked = []
    monkeypatch.setattr(pages_assets.pictures, "of_asset",
                        lambda data, asset, look=None: asked.append((asset.index, look)))
    with testing.game_closed():
        try:
            app = open_app(folders=[live], cache_dir=tmp_path / "cache", history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            app.withdraw()
            deadline = time.time() + 30
            while app.snapshot is None and time.time() < deadline:
                app.update()
                time.sleep(0.02)
            page = app.show("assets")
            app.update()
            rows = {page.rows[i].asset.index: i for i in page.tree.get_children()
                    if page.rows.get(i) is not None and page.rows[i].asset.kind == "ship"}
            for index in (2, 3):
                page.tree.selection_set([rows[index]])
                app.update()
            assert asked[-2:] == [(2, {"legacy": True}), (3, None)]
        finally:
            close(app)
