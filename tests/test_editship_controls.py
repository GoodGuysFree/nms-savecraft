"""Edit ship's controls follow what is chosen (one
function works every control out again on each change), a clash is told in the window before
Change closes it, and a hidden control's value is never written; the ship writes behind it (a
kind change's duplicates by their #number, a special model never made a Fabricator ship, a
swapped technology repaired, the number check with a type change, the texture option, the
words). Made-up saves and game data in temp folders."""
from __future__ import annotations

import dataclasses

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import fabparts, fabship, pictures, present, shipeditor, shipkind
from nms_savecraft.edits import EditError
from nms_savecraft.gui import editship, itemactions

from .test_fabparts import built
from .test_gui import fire
from .test_pictures import _picture_set
from .test_ship_editor import (FIGHTER, HAULER, PSD, add_palettes, applied, look, node,
                               plain_save, ship, wanted)
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture
from .test_ship_kind import BIOSHIP, fighter, slots_of, tech
from .test_ship_kind import game_data as kind_data
from .test_ship_type import game_data as type_data
from .test_shipslots_page import _page, window  # noqa: F401 - the fixture

RED = (1.0, 0.0, 0.0, 1.0)


@pytest.fixture
def data(tmp_path):
    """Fighter, Hauler, Shuttle and living types, the Fabricator's parts and a picture set."""
    root = tmp_path / "review"
    made = type_data(root)
    _picture_set(root / "pictures" / "200")
    add_palettes(root / "pictures" / "200")
    pictures.forget()
    yield made
    pictures.forget()


def seeded(model=FIGHTER, cls="S", colours=()):
    s = ship(model=model)
    for f in ("Inventory", "Inventory_Cargo", "Inventory_TechOnly"):
        s[f]["Class"] = {"InventoryClass": cls}
    return testing.obfuscated(plain_save([s], {3: look(colours=colours)}))


def pick_type(box, words):
    values = list(box.cget("values"))
    box.current(next(i for i, v in enumerate(values) if v.startswith(words)))
    fire(box, "<<ComboboxSelected>>")


def on(widget) -> bool:
    return widget.instate(["!disabled"])


def run(editor, ship_, data, steps):
    """The window driven by ``steps``; a step that fails closes it and fails the test (never
    a window left open)."""
    failed = []

    def guarded(win):
        try:
            steps(win)
            if win.winfo_exists():
                failed.append(AssertionError("the window stayed open: "
                                             + win.parts["status"].cget("text")))
        except Exception as exc:  # noqa: BLE001 - said below
            failed.append(exc)
        if win.winfo_exists():
            win.parts["cancel"].invoke()
    _drive(editor, guarded)
    got = editship.dialog(editor, ship_, "Swift", data)
    if failed:
        raise failed[0]
    return got


# --- the window -----------------------------------------------------------------------------------

def test_colours_chosen_then_another_type_are_dropped(editor, data, monkeypatch):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    monkeypatch.setattr(editship, "ask_colour", lambda *a, **k: RED)
    monkeypatch.setattr(shipeditor, "colour_slots", lambda ship_, w, data_: [
        ("Paint 1", "Paint", "Primary", w.colours.get(("Paint", "Primary"),
                                                      (0.5, 0.5, 0.5, 1.0)))])
    seen = {}

    def steps(win):
        p = win.parts
        seen["swatches"] = len(p["swatch_list"])
        fire(p["swatch_list"][0][3], "<Button-1>")
        pick_type(p["type"], "Dropship")
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen["swatches"] > 0
    assert got.model == HAULER and got.colours == {} and not got.seed_colours
    shipeditor.edit(root, s, got, data=data)        # the core takes it


def test_a_type_and_a_class_together_in_the_window(editor, data):
    """A type and a class at once, neither greys the other."""
    s = shipeditor.read(seeded(cls="A"), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        p["class"].current(3)                       # S
        fire(p["class"], "<<ComboboxSelected>>")
        seen["type_on"] = on(p["type"])
        pick_type(p["type"], "Dropship")
        seen["class_on"] = on(p["class"])
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen == {"type_on": True, "class_on": True}
    assert got.model == HAULER and got.cls == "S"


def test_seed_s_own_colours_then_a_new_type(editor, data):
    """Seed's own colours, then another type: the choice is dropped, never written unseen."""
    root = seeded(colours=[("Paint", "Primary", RED)])
    s = shipeditor.read(root, "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        p["reset"].invoke()
        pick_type(p["type"], "Dropship")
        seen["reset_on"] = on(p["reset"])
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert seen["reset_on"] is False
    assert got.model == HAULER and not got.seed_colours and not got.colours
    shipeditor.edit(root, s, got, data=data)


def test_typed_stats_are_dropped_with_a_new_type(editor, data):
    s = shipeditor.read(seeded(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        p["best"].invoke()
        pick_type(p["type"], "Dropship")
        seen["shown"] = {k: v[0].get() for k, v in p["stats"].items()}
        seen["warned"] = [v[1].cget("text") for v in p["stats"].values() if v[1].cget("text")]
        p["change"].invoke()
    got = run(editor, s, data, steps)
    roll = dict(shipeditor.full_roll(s, HAULER, s.seed, data))
    assert seen["shown"] == {k: editship._shown(v) for k, v in roll.items()}
    assert seen["warned"] == [] and got.stats == {}


def test_a_bad_seed_is_told_and_the_window_stays(editor, data):
    s = shipeditor.read(seeded(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        p["seed"].delete(0, "end")
        p["seed"].insert(0, "zz")
        p["change"].invoke()
        seen["open"], seen["status"] = bool(win.winfo_exists()), p["status"].cget("text")
        p["seed"].delete(0, "end")
        p["seed"].insert(0, shipeditor.seed_text(s.seed))
        p["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen["open"] and seen["status"]


def test_a_fabricator_ship_is_offered_fabricator_types_only(editor, data):
    """A ship being edited cannot be switched to or from a Fabricator type."""
    s = shipeditor.read(built(), "base", 0, data)
    seen = {}

    def steps(win):
        seen["values"] = list(win.parts["type"].cget("values"))
        win.parts["cancel"].invoke()
    run(editor, s, data, steps)
    # only its types, no greyed rows
    assert sorted(seen["values"]) == ["Dropship", "Fighter"]


def test_slots_over_the_cap_are_told_and_the_window_stays(editor, data):
    s = shipeditor.read(seeded(model=HAULER), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        var, _spin, note = p["sizes"]["Inventory"]
        var.set("9")                                # the Hauler's S cap is 8
        seen["note"] = note.cget("text")
        p["change"].invoke()
        seen["open"], seen["status"] = bool(win.winfo_exists()), p["status"].cget("text")
        var.set("8")
        p["change"].invoke()
    got = run(editor, s, data, steps)
    assert "at most 8" in seen["note"]
    assert seen["open"] and seen["status"].startswith("General slots:")
    assert got.sizes == {"Inventory": 8}


def test_a_fabricator_ship_s_class_box_follows_its_core(editor, data):
    s = shipeditor.read(built(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        box = p["parts"]["FIGHTER_CORE"][0]
        box.current(2)                              # an A core
        fire(box, "<<ComboboxSelected>>")
        seen["class"], seen["on"] = p["class"].get(), on(p["class"])
        seen["button"] = "part_class" in p
        p["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen == {"class": "A class", "on": False, "button": False}


def test_a_new_type_drops_its_colours_and_frees_use_old_colours(editor, data):
    s = shipeditor.read(seeded(colours=[("Paint", "Primary", RED)]), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen["legacy_before"] = on(p["legacy"])
        pick_type(p["type"], "Dropship")
        seen["note"] = p["seed_note"].cget("text")
        seen["legacy_after"] = on(p["legacy"])
        p["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen["legacy_before"] is False and seen["legacy_after"] is True
    assert "chosen colours" not in seen["note"] and "colours and handling" in seen["note"]


def test_a_fabricator_ship_shows_no_old_colours_and_its_name_seed(editor, data):
    """What never applies in Fabricator mode is not shown; its seed is, as its Name seed."""
    s = shipeditor.read(built(), "base", 0, data)
    seen = {}

    def steps(win):
        p = win.parts
        seen.update({k: bool(p[k].winfo_manager()) for k in ("legacy", "seed", "new_seed")})
        seen["head"] = p["seed_head"].cget("text")
        p["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen == {"legacy": False, "seed": True, "new_seed": True,
                    "head": editship.NAME_SEED}


def test_a_fabricator_ship_s_picture_never_follows_its_name_seed(editor, data, monkeypatch):
    """New seed by Name seed changes only its name and title: the picture is drawn from its
    parts, as the game draws a Fabricator ship (no seed in its parts or colours)."""
    drawn = []
    real = pictures.picture

    def record(data_, scene, seed, **kw):
        drawn.append((scene, seed, kw.get("custom")))
        return real(data_, scene, seed, **kw)
    monkeypatch.setattr(pictures, "picture", record)
    monkeypatch.setattr(shipeditor, "seed_name", lambda ship_, seed, data_: (
        f"Name {seed:X}" if seed is not None else ""))
    s = dataclasses.replace(shipeditor.read(built(), "base", 0, data), name="")
    seen = {}

    def steps(win):
        p = win.parts
        seen["name"] = p["name"].cget("text")

        def after():
            seen["new"] = p["name"].cget("text")
            seen["drawn"] = list(drawn)
            p["cancel"].invoke()

        def pressed():
            drawn.clear()
            p["new_seed"].invoke()
            seen["seed"] = shipeditor.parse_seed(p["seed"].get())
            editor.after(editship.TYPED_PAUSE + 300, after)
        editor.after(300, pressed)              # the first picture drawn
    _drive(editor, steps)
    editship.dialog(editor, s, "Swift", data)
    assert seen["seed"] != s.seed and seen["new"] == f"Name {seen['seed']:X}" != seen["name"]
    assert seen["drawn"], "the picture was not drawn again"
    for scene, seed, custom in seen["drawn"]:
        assert scene == s.model and seed in (None, s.seed)
        assert [g.lstrip("^") for g in custom["DescriptorGroups"]] == [
            g.lstrip("^") for g in s.groups]


def test_a_fabricator_ship_given_another_fabricator_type_is_drawn_from_its_new_parts(
        data, monkeypatch):
    """It stays a Fabricator ship (the new type's parts are written): its picture is those
    parts, whatever seed is typed, never the new model's seed look."""
    drawn = []
    monkeypatch.setattr(pictures, "picture", lambda data_, scene, seed, **kw: drawn.append(
        (scene, seed, kw.get("custom"))))
    s = shipeditor.read(built(), "base", 0, data)
    chosen = fabparts.random_parts(fabparts.slots_of(data, "Dropship"), "S")
    for seed in (s.seed, 0xDEADBEEF):
        shipeditor.picture(s, wanted(s, seed=seed, model=HAULER, parts=chosen), data)
    groups = fabparts.written(fabparts.slots_of(data, "Dropship"), chosen)
    assert [(scene, seed, c["DescriptorGroups"]) for scene, seed, c in drawn] == [
        (HAULER, s.seed, groups)] * 2
    drawn.clear()                       # a seed type: its seed's look, as before
    shipeditor.picture(s, wanted(s, seed=0xDEADBEEF, model=HAULER), data)
    assert drawn == [(HAULER, 0xDEADBEEF, None)]


def test_a_coloured_built_ship_is_not_given_a_seed_type(editor, data):
    s = dataclasses.replace(shipeditor.read(built(), "base", 0, data),
                            colours=(("Paint", "Primary", RED),))
    seen = {}

    def steps(win):
        seen["values"] = list(win.parts["type"].cget("values"))
        seen["type"] = win.parts["type"].get()
        win.parts["cancel"].invoke()
    run(editor, s, data, steps)
    assert seen["type"].startswith("Fighter")
    assert not any(v.startswith("Shuttle") for v in seen["values"])


def test_the_living_row_says_to_choose_s_class(tmp_path):
    kd = kind_data(tmp_path / "kinds")
    s = shipeditor.read(seeded(cls="A"), "base", 0, kd)
    assert "choose S in Class" in shipeditor.type_why(s, "Alien", kd)
    assert shipeditor.type_why(shipeditor.replace(s, cls="S"), "Alien", kd) == ""


# --- the ship writes ------------------------------------------------------------------------------

def test_modules_with_their_own_numbers_are_not_duplicates(tmp_path, monkeypatch):
    from . import test_ship_kind as tk
    monkeypatch.setitem(tk.KIND_TECH, "UP_HYP4", tk._rec(
        tk._to("keep:UP_HYP4", "swap:UA_HYP4", "keep:UP_HYP4"), 100, True))
    monkeypatch.setitem(tk.KIND_TECH, "UA_HYP4", tk._rec(
        tk._to("swap:UP_HYP4", "keep:UA_HYP4", "swap:UP_HYP4"), 100, True))
    kd = kind_data(tmp_path / "kinds")
    s = ship()
    s["Inventory_TechOnly"]["Slots"] = [tech("UP_HYP4#a", 0), tech("UP_HYP4#b", 1),
                                        tech("UP_HYP4#c", 2)]
    root = testing.obfuscated(plain_save([s]))
    where = PSD + ("ShipOwnership", 0)
    # three modules, each an item of its own: to a Sentinel ship all kept
    assert shipkind.plan(root, where, "robot", kd) == []
    # to a living ship each swapped, its #number kept, none removed
    assert {(x.item, x.rule, x.to) for x in shipkind.plan(root, where, "living", kd)} == {
        ("UP_HYP4#a", "swap", "UA_HYP4#a"), ("UP_HYP4#b", "swap", "UA_HYP4#b"),
        ("UP_HYP4#c", "swap", "UA_HYP4#c")}
    # a swap meeting an item kept as it is: the swapped one goes, never the kept one
    s["Inventory_TechOnly"]["Slots"] = [tech("UP_HYP4#a", 0), tech("UA_HYP4#a", 1)]
    root = testing.obfuscated(plain_save([s]))
    assert [(x.item, x.rule) for x in shipkind.plan(root, where, "living", kd)] == [
        ("UP_HYP4#a", "remove")]


def test_a_special_model_is_not_made_a_fabricator_ship(data):
    gold = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTERCLASSICGOLD.SCENE.MBIN"
    table = data.table("assets.ships")
    table[gold] = {"ship_class": "Fighter"}
    s = shipeditor.read(seeded(model=gold), "base", 0, data)
    assert shipeditor.fabricate_why(s, data) == shipeditor.SPECIAL_WAIT


def test_a_swapped_technology_is_written_repaired_and_installed(tmp_path):
    kd = kind_data(tmp_path / "kinds")
    root = fighter(broken=True)
    s = shipeditor.read(root, "base", 0, kd)
    after = applied(root, shipeditor.edit(root, s, wanted(s, model=BIOSHIP), data=kd))
    first = api.items(node(after, *PSD, "ShipOwnership", 0, "Inventory_TechOnly"), "Slots")[0]
    assert api.get(first, "Id") == "^SHIPJUMP_ALIEN"
    assert api.get(first, "DamageFactor") == 0.0 and api.get(first, "FullyInstalled") is True
    assert slots_of(after)[0][0] == "^SHIPJUMP_ALIEN"


def test_the_number_check_applies_with_a_type_change(data):
    root = seeded()
    s = shipeditor.read(root, "base", 0, data)
    with pytest.raises(EditError, match="16 digits"):
        shipeditor.edit(root, s, wanted(s, model=HAULER, stats={"SHIP_DAMAGE": 1e39}),
                        data=data)
    # a tiny one is below the new type's roll: written as the roll (never lowered)
    roll = dict(shipeditor.full_roll(s, HAULER, s.seed, data))
    w = shipeditor.floored(s, wanted(s, model=HAULER, stats={"SHIP_DAMAGE": 0.00001}), data)
    assert w.stats["SHIP_DAMAGE"] == pytest.approx(roll["SHIP_DAMAGE"], abs=1e-3)


def test_made_a_fabricator_ship_it_gets_a_texture_option(tmp_path):
    from .test_fabship import fab_data
    fd = fab_data(tmp_path / "fab")
    root = seeded()
    s = shipeditor.read(root, "base", 0, fd)
    chosen = fabparts.random_parts(fabparts.slots_of(fd, "Fighter"), "S")
    after = applied(root, shipeditor.edit(root, s, wanted(s, parts=chosen), data=fd))
    custom = node(after, *PSD, "CharacterCustomisationData", 3, "CustomData")
    assert [(api.get(t, "TextureOptionGroupName"), api.get(t, "TextureOptionName"))
            for t in api.items(custom, "TextureOptions")] == [("^SHIP_FIGHT", "^PANELS")]
    assert shipeditor.fabricator_slots(shipeditor.read(after, "base", 0, fd), fd)


def test_words_name_the_type_as_the_game_does(tmp_path, monkeypatch):
    from .test_fabship import PARTS, SEED, fab_data, two_ships
    fd = fab_data(tmp_path / "fab")
    monkeypatch.setattr(present, "ship_class_name",
                        lambda data, kind: "Starfighter" if kind == "Fighter" else "")
    edit = fabship.make(two_ships(), 7, "Fighter", PARTS, fd, seed=SEED, option="PANELS")
    assert edit.what == "create a new Fabricator Starfighter (A class) in slot 8"


# --- Fabricate on a ship card ---------------------------------------------------------------------

def test_fabricate_on_a_ship_card_says_only_into_an_empty_slot(window):
    page = _page(window)
    page.select(3)                                  # a ship
    found = next(a for a in page._card_buttons() if a.text == itemactions.FABRICATE)
    assert found.why == itemactions.ONLY_EMPTY
