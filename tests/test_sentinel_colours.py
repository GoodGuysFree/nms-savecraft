"""A seed-built Sentinel's colours: after New seed the
swatches showed the old seed's, a colour picked did not show, Seed's own colours did not match,
and after a save the count of swatches changed. The swatches follow the seed chosen, live; the
count is the seed's own (its look's palette-tinted layers), the same before and after a save.
With the unpacked game data folder (set NMS_SAVECRAFT_TEST_GAMEDATA) when it is here (read only)."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import testing

from nms_savecraft import gamedata, pictures, shipeditor
from nms_savecraft.gui import editship

from .gamedata_env import GAMEDATA
from .test_gui import fire
from .test_ship_editor import applied, plain_save, ship, wanted
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture

REAL = GAMEDATA
SENTINEL = "MODELS/COMMON/SPACECRAFT/SENTINELSHIP/SENTINELSHIP_PROC.SCENE.MBIN"
ONE, TWO = 0x1234567890ABCDEF, 0x51          # seeds whose looks tint 1 and 2 palette slots


def real_data():
    sets = sorted((REAL / "sets").glob("*/set.json")) if REAL and REAL.exists() else []
    for found in reversed(sets):
        build = found.parent.name
        if (REAL / "pictures" / build / "index.json").exists():
            pictures.forget()
            return gamedata.GameData(REAL, build)
    pytest.skip("no game data with ship pictures here")


def test_the_swatches_follow_a_new_seed_live(editor):
    data = real_data()
    root = testing.obfuscated(plain_save([ship(model=SENTINEL, seed=ONE)]))
    s = shipeditor.read(root, "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["one"] = [w for w, *_ in p["swatch_list"]]
        p["seed"].delete(0, "end")
        p["seed"].insert(0, shipeditor.seed_text(TWO))
        win.after(800, lambda: finish(win))

    def finish(win):
        p = win.parts
        seen["two"] = [w for w, *_ in p["swatch_list"]]
        seen["slots"] = [(pal, alt) for _w, pal, alt, _s in p["swatch_list"]]
        p["change"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Keel", data)
    assert seen["one"] == ["Paint 1"] and seen["two"] == ["Paint 1", "Paint 2"]
    # after the save, the same count as the window showed for that seed
    after = applied(root, shipeditor.edit(root, s, got, data=data))
    saved = shipeditor.read(after, "base", 0, data)
    assert [(p_, a) for _w, p_, a, _c in shipeditor.colour_slots(
        saved, wanted(saved), data)] == seen["slots"]


def test_its_body_colour_is_in_its_textures_and_a_colour_tints_its_other_parts():
    """Why the picture stayed orange: the Sentinel's look colours its FIXED (and some OVERLAY)
    layers from their own textures (ColourAlt None), which no palette colour changes; a colour
    chosen tints the parts that read it, in the picture too, and the window says so."""
    data = real_data()
    root = testing.obfuscated(plain_save([ship(model=SENTINEL, seed=ONE)]))
    s = shipeditor.read(root, "base", 0, data)
    assert shipeditor.textured(s, wanted(s), data)
    (_w, pal, alt, _c), = shipeditor.colour_slots(s, wanted(s), data)
    pics = shipeditor._pictures(data)

    def pixels(w):
        buf, _size = pics.render(SENTINEL, ONE, legacy=False,
                                 custom=shipeditor.custom_of(s, w, data))
        return bytes(buf)
    plain, green = pixels(wanted(s)), pixels(wanted(s, colours={(pal, alt): (0, 1, 0, 1)}))
    changed = sum(1 for i in range(0, len(plain), 4) if plain[i:i + 4] != green[i:i + 4])
    assert 0 < changed < len(plain) // 4 // 2           # some parts, never the whole body


HIDDEN = 0x91B7584A2265B1F5     # a seed whose OVERLAY option 1 (opaque everywhere) covers BASE


def test_a_slot_its_seed_covers_with_an_opaque_layer_gets_no_box():
    """Its Paint 1 swatch showed blue on an orange ship: the seed's OVERLAY option 1 is a
    texture opaque everywhere over the BASE layer that reads Paint/Primary, so that colour
    shows nowhere (in the picture: no pixel changes). No box for it, and the window says no
    colour changes how it looks."""
    data = real_data()
    root = testing.obfuscated(plain_save([ship(model=SENTINEL, seed=HIDDEN)]))
    s = shipeditor.read(root, "base", 0, data)
    pics = shipeditor._pictures(data)
    picked = {(e["option"], e["layer"]) for e in pics.colours(SENTINEL, HIDDEN)["picks"]
              if e["on"]}
    assert ("1", "OVERLAY") in picked
    plain, _ = pics.render(SENTINEL, HIDDEN, custom=shipeditor.custom_of(s, wanted(s), data))
    green, _ = pics.render(SENTINEL, HIDDEN, custom=shipeditor.custom_of(
        s, wanted(s, colours={("Paint", "Primary"): (0, 1, 0, 1)}), data))
    assert bytes(plain) == bytes(green)
    assert shipeditor.colour_slots(s, wanted(s), data) == []
    assert shipeditor.keeps_colours(s, wanted(s), data)


def test_each_swatch_is_the_colour_the_picture_reads_for_its_slot():
    """The swatch and the picture take the slot's colour from the same palette table: the
    seed's, as the game's colour task builds it."""
    data = real_data()
    root = testing.obfuscated(plain_save([ship(model=SENTINEL, seed=TWO)]))
    s = shipeditor.read(root, "base", 0, data)
    picks = shipeditor._pictures(data).colours(SENTINEL, TWO)["picks"]
    read = {("Paint", shipeditor.ALTS[e["alt"]]): tuple(e["colour"]) for e in picks
            if e["on"] and e["alt"] in (0, 1)}
    got = {(p, a): rgba for _w, p, a, rgba in shipeditor.colour_slots(s, wanted(s), data)}
    assert got == read and len(got) == 2


def test_new_seed_drops_a_box_its_seed_covers(editor):
    data = real_data()
    root = testing.obfuscated(plain_save([ship(model=SENTINEL, seed=ONE)]))
    s = shipeditor.read(root, "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["one"] = [w for w, *_ in p["swatch_list"]]
        p["seed"].delete(0, "end")
        p["seed"].insert(0, shipeditor.seed_text(HIDDEN))
        win.after(800, lambda: finish(win))

    def finish(win):
        seen["hidden"] = [w for w, *_ in win.parts["swatch_list"]]
        seen["note"] = win.parts["colour_note"].cget("text")
        win.parts["cancel"].invoke()
    _drive(editor, steps)
    editship.dialog(editor, s, "Keel", data)
    assert seen["one"] == ["Paint 1"] and seen["hidden"] == []
    assert seen["note"].startswith("Not here: no colour changes how this ship looks")
