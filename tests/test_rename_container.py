"""Rename a storage container: on
the Inventories page, a container's right-click menu has Rename container... A name keeps the
container's colour ("Keep its colour"), is at most 42 characters with that colour's marks, as the
game's box takes, and holds no tab, line break or < >; an empty one gives the container back its
number. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions

from .test_container_names import _place
from .test_container_names import window  # noqa: F401 - the fixture
from .test_gui import applied


def _save(psd: dict) -> dict:
    """A root as a save holds it: the game's field keys (api.get looks them up so)."""
    return json.loads(api.dumps_named({"BaseContext": {"PlayerStateData": psd}}))


def _inv(field="Chest4Inventory", owner="storage"):
    return api.Inventory(context="base", owner=owner, index=None, field=field,
                         where=("BaseContext", "PlayerStateData", field), width=5, height=1,
                         valid=(), special=(), inventory_class=None, stack_group=None, slots=())


def _chest(page, field):
    return next(i for i in page.inventories if i.field == field)


def _raw_name(root, inv):
    return api.get(ie._node(root, inv.where), "Name")


def _root(window, slot):
    place = _place(window, slot)
    return api.read_member(api.scan_save_dir(place.folder).slots[place.slot].newest).root


def _page(window, field="Chest2Inventory"):
    page = window.show("inventories")
    window.open_inventory(_place(window, 1), "base", "storage", None, field, 0, 0)
    return page


@pytest.mark.parametrize("old,new,raw", [
    ("Miscellaneous", "Ores", "Ores"),
    ("<RED>REDS</>", "Fuel", "<RED>Fuel<>"),            # its colour kept, closed as the game does
    ("<GREEN>Ores<>", "Metals", "<GREEN>Metals<>"),
    ("BLD_STORAGE_NAME", "First", "First"),
    ("<RED>REDS</>", "", "BLD_STORAGE_NAME"),           # empty: its number again, no colour
])
def test_the_name_written(old, new, raw):
    root = _save({"Chest4Inventory": {"Name": old, "Slots": []}})
    inv = _inv()
    edit = ie.rename_chest(root, inv, new)
    assert [json.loads(c.raw) for c in edit.changes] == [raw]
    assert "container 3" in edit.what


@pytest.mark.parametrize("name,why", [
    ("x" * 43, "at most 42"),
    ("a\tb", "tab"),
    ("a\nb", "line break"),
    ("<BLUE>x", "< or >"),
])
def test_a_name_the_game_would_not_take_is_refused(name, why):
    root = _save({"Chest4Inventory": {"Name": "", "Slots": []}})
    inv = _inv()
    with pytest.raises(EditError, match=why):
        ie.rename_chest(root, inv, name)


def test_with_a_colour_the_room_left_is_said():
    root = _save({"Chest4Inventory": {"Name": "<RED>R</>", "Slots": []}})
    inv = _inv()
    ie.rename_chest(root, inv, "x" * 35)                # 5 + 35 + 2 = 42
    with pytest.raises(EditError, match="at most 35"):
        ie.rename_chest(root, inv, "x" * 36)


def test_only_a_storage_container_is_renamed():
    root = _save({"Inventory": {"Name": "", "Slots": []}})
    inv = _inv("Inventory", "exosuit")
    with pytest.raises(EditError):
        ie.rename_chest(root, inv, "x")


def test_the_container_s_menu_renames_it(window, monkeypatch):
    page = _page(window)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askstring",
                        lambda title, prompt, **k: asked.append((title, k.get("initialvalue")))
                        or "Ores")
    with testing.game_closed():
        acts = {a.text: a for a in page._list_actions(_chest(page, "Chest2Inventory"))}
        assert acts["Rename container..."].why == ""
        acts["Rename container..."].command()
        assert asked == [("Rename container", "Miscellaneous")]
        assert len(window.held) == 1
        applied(window)
    inv = _chest(_page(window), "Chest2Inventory")
    assert _raw_name(_root(window, 1), inv) == "Ores"


def test_another_inventory_has_no_rename(window):
    page = window.show("inventories")
    window.open_inventory(_place(window, 1), "base", "exosuit", None, "Inventory", 0, 0)
    texts = [a.text for a in page._list_actions(_chest(page, "Inventory"))]
    assert texts and "Rename container..." not in texts


def test_the_rename_goes_into_the_save_it_began_on(window, monkeypatch):
    """A re-read while the name is asked may show another save."""
    page = _page(window)
    began = page._place()
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: "Ores")
    made = []
    monkeypatch.setattr(page, "_edit", lambda build, place=None, **k: made.append(place))
    page.rename_chest(_chest(page, "Chest2Inventory"))
    assert made == [began]
