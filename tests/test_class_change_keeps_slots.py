"""A class change, up or down, never closes a slot, never shrinks an inventory and never
changes the supercharged slots it has (the game's count for the new class is only said). A
ship, a freighter and a multi-tool, each S to C, through their windows' choices where they
have one. Made-up saves and game data in temp folders."""
from __future__ import annotations

import copy
import dataclasses

from nms_save_vault.core import api, testing

from nms_savecraft import freightereditor as fe
from nms_savecraft import shipeditor, upgrades, writer
from nms_savecraft.gui import editfreighter, editship

from . import test_upgrades as tu
from .test_freighter_editor import PSD as FPSD
from .test_freighter_editor import applied as f_applied
from .test_freighter_editor import bonus_of, node
from .test_freighter_editor_gui import _drive as f_drive
from .test_freighter_editor_gui import _freighter, window  # noqa: F401 - the fixture
from .test_gui import fire
from .test_ship_editor import PSD, applied
from .test_ship_editor_gui import _drive, editor  # noqa: F401 - the fixture
from .test_ship_editor_slots import charged_of, save, slotted, valid_of, wanted
from .test_ship_editor_slots import data  # noqa: F401 - the fixture

FOUR = ((0, 0), (1, 0), (2, 0), (3, 0))


def _caps(general, tech):
    return {"Inventory": {"max_width": 10, "max_height": 12, "max_slots": general},
            "Inventory_TechOnly": {"max_width": 10, "max_height": 6, "max_slots": tech}}


# --- a ship -----------------------------------------------------------------------------------

def test_a_ship_s_window_chosen_c_keeps_every_slot_and_its_spinboxes_never_go_below(
        editor, monkeypatch):
    """The window with class C chosen: no size asked, and no spinbox's top below what the
    ship has (a click on its arrow would close slots)."""
    page = editor.show("shipslots")
    page.save_box.current(next(i for i, x in enumerate(page.saves) if x.place.slot == 1))
    page._picked()
    data = editor.snapshot.data
    s = dataclasses.replace(shipeditor.read(page.root, "base", 0, data),
                            valid={"Inventory": tuple((i % 10, i // 10) for i in range(100)),
                                   "Inventory_TechOnly": tuple((i % 10, i // 10)
                                                               for i in range(60)),
                                   "Inventory_Cargo": ()}, charged=FOUR)
    monkeypatch.setattr(shipeditor, "grid_caps", lambda ship, cls, d: (
        _caps(25, 15) if cls == "C" else _caps(100, 60)))
    seen = {}

    def steps(win):
        box = win.parts["class"]
        box.current(upgrades.CLASSES.index("C"))
        fire(box, "<<ComboboxSelected>>")
        seen["shown"] = {f: (v.get(), int(float(spin.cget("to"))))
                         for f, (v, spin, _n) in win.parts["sizes"].items()}
        win.parts["change"].invoke()
        if win.winfo_exists():
            win.parts["cancel"].invoke()
    _drive(editor, steps)
    got = editship.dialog(editor, s, "Swift", data)
    assert seen["shown"]["Inventory"][0] == "100"
    assert seen["shown"]["Inventory_TechOnly"][0] == "60"
    assert seen["shown"]["Inventory"][1] >= 100, seen
    assert seen["shown"]["Inventory_TechOnly"][1] >= 60, seen
    assert got is not None and got.cls == "C"
    assert got.sizes == {} and got.charged is None


def test_a_ship_made_c_keeps_every_open_slot_and_every_supercharged_slot(data):  # noqa: F811
    root = save(slotted(general=100, tech=60, charged=FOUR))
    s = shipeditor.read(root, "base", 0, data)
    edit = shipeditor.edit(root, s, wanted(s, cls="C"), data=data)
    after = applied(root, edit)
    assert valid_of(after, "Inventory") == valid_of(root, "Inventory")
    assert valid_of(after, "Inventory_TechOnly") == valid_of(root, "Inventory_TechOnly")
    assert charged_of(after) == charged_of(root)
    assert node(after, *PSD, "ShipOwnership", 0, "Inventory_TechOnly",
                "Class", "InventoryClass") == "C"
    assert ("The game itself gives a C-class ship 1 supercharged slot; it keeps its 4."
            in edit.ask)


# --- a freighter ------------------------------------------------------------------------------

def test_a_freighter_s_window_chosen_c_keeps_every_slot_and_supercharged_slot(window):  # noqa: F811
    data = window.snapshot.data
    place = _freighter(window).place
    root = writer.root_now(window.held, place)
    fr = fe.read(root, "base", data)
    assert (fr.cls, fr.supercharged) == ("S", 4)

    def steps(win):
        win.parts["class"].current(upgrades.CLASSES.index("C"))
        fire(win.parts["class"], "<<ComboboxSelected>>")
        win.parts["change"].invoke()
    f_drive(window, steps)
    got = editfreighter.dialog(window, fr, "Ark", data)
    assert got is not None and got.cls == "C"
    after = f_applied(root, fe.edit(root, fr, got, data=data))
    for f in fe.FIELDS:
        assert (api.items(node(after, *FPSD, f), "ValidSlotIndices")
                == api.items(node(root, *FPSD, f), "ValidSlotIndices")), f
    assert bonus_of(after) == bonus_of(root) and len(bonus_of(after)) == 4


# --- a multi-tool -----------------------------------------------------------------------------

def test_a_multitool_set_to_c_keeps_every_open_slot_and_every_supercharged_slot(tmp_path):
    """A multi-tool has no editor window: Set class... is upgrades.set_class."""
    data = tu.data_root(tmp_path / "d")
    root = tu.save(tool_values=tu.rolled(0x7, tu.RIFLE, "S"))
    psd = ("BaseContext", "PlayerStateData")
    store = tu.node(root, *psd, "Multitools", 0, "Store")
    cells = [{"X": i % 10, "Y": i // 10} for i in range(30)]
    k = next(iter(testing.obfuscated({"ValidSlotIndices": 0})))
    store[k] = testing.obfuscated(cells)
    store[next(iter(testing.obfuscated({"SpecialSlots": 0})))] = testing.obfuscated(
        [{"Type": {"InventorySpecialSlotType": "TechBonus"}, "Index": {"X": x, "Y": y}}
         for x, y in ((0, 0), (1, 0), (2, 0))])
    store[next(iter(testing.obfuscated({"Class": 0})))] = testing.obfuscated(
        {"InventoryClass": "S"})
    old = copy.deepcopy(tu.node(root, *psd, "Multitools", 0, "Store"))
    after = tu.applied(root, upgrades.set_class(root, tu.asset(root, "multitool"), "C", data))
    now = tu.node(after, *psd, "Multitools", 0, "Store")
    assert api.items(now, "ValidSlotIndices") == api.items(old, "ValidSlotIndices")
    assert api.items(now, "SpecialSlots") == api.items(old, "SpecialSlots")
    assert api.get(now, "Class", "InventoryClass") == "C"
