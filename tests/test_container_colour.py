"""A storage container's colour on the Inventories page, a swatch by its name (a container's colour
and contents differ between saves). The game's containers all look alike; a player tells them apart
by the colour typed into a name ("<RED>REDS</>": the style's colour from specialstylesdata.mbin).
The list shows a small square of that colour by each such container, and the title over its grid
too, each save's and each game's own. Made-up saves."""
from __future__ import annotations

import json
import re

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft import present
from nms_savecraft.gui import actions, pages_inventory

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


@pytest.mark.parametrize("raw, colour", [
    ("<RED>REDS</>", "#FF776F"), ("<PET2>BLUES</>", "#2E87FF"), ("<GREEN>Ores<>", "#00FF00"),
    ("<NEU_AVG>WHITES</>", "#E7E7E7"), ("<PET4>PURPLES</>", "#6008A0"),
    ("<TITLE>GREYS</>", "#ACACAC"), ("<STAT>STAT</>", "#FFC323"),
    ("<red>lower</>", "#FF776F"),                   # the game's list upper-cases a name
    ("<FONT02>x<><GREEN>y<>", "#00FF00"),           # a style with no colour: the next one
    ("<RED>RE<><GREEN>DS<>", "#FF776F"),            # several: the first
    ("<NOSUCH>x<>", None), ("Miscellaneous", None), ("BLD_STORAGE_NAME", None), ("", None),
    (None, None),
])
def test_a_name_s_colour_is_its_first_colour_mark(raw, colour):
    assert present.container_colour(raw) == colour


def test_the_colours_are_the_game_s_72_styles_with_a_colour():
    assert len(present.NAME_COLOURS) == 72
    assert all(re.fullmatch(r"#[0-9A-F]{6}", c) for c in present.NAME_COLOURS.values())


def _chest(name):
    return {"Name": name, "Slots": [], "Width": 5, "Height": 1,
            "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)]}


def _save(name, base: dict, expedition: dict | None = None):
    def psd(chests):
        out = {"UniverseAddress": {"RealityIndex": 0}, "Inventory": _chest("")}
        out.update({f"Chest{n + 1}Inventory": _chest(raw) for n, raw in chests.items()})
        return out
    root = {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": psd(base)}}
    if expedition is not None:
        root["ActiveContext"] = "Main"
        root["ExpeditionContext"] = {"PlayerStateData": psd(expedition)}
    return root


def test_only_a_storage_container_has_a_colour():
    root = json.loads(api.dumps_named(_save("Main", {3: "<RED>REDS</>"})))
    found = {i.field: ie.chest_colour(root, i) for i in api.inventories_of(root)}
    assert found["Chest4Inventory"] == "#FF776F"
    assert found["Inventory"] is None


# --- on the Inventories page --------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save("Main", {0: "<RED>Ores</>", 1: "Miscellaneous",
                                                     3: "<PET2>BLUES</>"}),
                             name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _save("Second", {0: "<GREEN>Ores</>", 3: "Plain"},
                                            {3: "<STAT>Trip</>"}),
                             name="Second", saved_at=1_790_000_100)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _place(win, slot):
    return next(s.place for s in win.snapshot.live.saves if s.place.slot == slot)


def _show(win, slot, context="base", field="Chest1Inventory"):
    page = win.show("inventories")
    win.open_inventory(_place(win, slot), context, "storage", None, field, 0, 0)
    return page


def _row(page, field):
    return next(i for i in page.containers.get_children()
                if page.inventories[int(i)].field == field)


def _colour_of(page, image) -> tuple | None:
    """The colour inside a swatch named ``image`` (a Tk image name), as (r, g, b)."""
    names = image if isinstance(image, (tuple, list)) else (image,)
    name = next((str(n) for n in names if str(n)), "")
    if not name:
        return None
    side = pages_inventory.px(page, pages_inventory.LIST_SWATCH)
    got = page.tk.call(name, "get", side // 2, side // 2)
    return tuple(int(v) for v in (got.split() if isinstance(got, str) else got))


def test_the_list_shows_each_container_s_colour_by_its_name(window):
    page = _show(window, 1)
    assert _colour_of(page, page.containers.item(_row(page, "Chest1Inventory"), "image")) \
        == (255, 119, 111)                                          # <RED>
    assert _colour_of(page, page.containers.item(_row(page, "Chest4Inventory"), "image")) \
        == (46, 135, 255)                                           # <PET2>
    assert _colour_of(page, page.containers.item(_row(page, "Chest2Inventory"), "image")) \
        is None                                                     # a name with no colour
    assert _colour_of(page, page.containers.item(_row(page, "Inventory"), "image")) is None
    assert page.containers.set(_row(page, "Chest1Inventory"), "name") == "Container 0 - Ores"


def test_the_title_over_the_grid_shows_it_too(window):
    page = _show(window, 1)
    assert _colour_of(page, page.title.cget("image")) == (255, 119, 111)
    page = _show(window, 1, field="Chest2Inventory")
    assert _colour_of(page, page.title.cget("image")) is None


def test_each_save_and_each_game_shows_its_own_colour(window):
    """A container's colour and contents differ between saves."""
    for slot, context, field, want in ((2, "base", "Chest1Inventory", (0, 255, 0)),
                                       (1, "base", "Chest1Inventory", (255, 119, 111)),
                                       (2, "expedition", "Chest4Inventory", (255, 195, 35)),
                                       (2, "base", "Chest4Inventory", None)):
        page = _show(window, slot, context, field)
        assert _colour_of(page, page.title.cget("image")) == want, (slot, context, field)
        assert _colour_of(page, page.containers.item(_row(page, field), "image")) == want


def test_copying_names_says_when_only_the_colour_changes(window, monkeypatch):
    """Copy container names...: the same words in another colour are said so."""
    page = _show(window, 1)
    monkeypatch.setattr(actions, "choose", lambda parent, app, question, names, why=None, **k:
                        next(n for n, name in enumerate(names) if name.startswith("Second  [")))
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, message, **k: asked.append(message) or None)
    with testing.game_closed():
        page.copy_chest_names(page.container)
    assert asked and "Container 0: 'Ores' becomes 'Ores' in another colour" in asked[0]
    assert not window.held                                          # Cancel
