"""The Multi-tools page and the Companions & Eggs page, each finding proven by a failing test
first. Made-up saves."""
from __future__ import annotations

import copy as _copy
import time
from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import companions, toolrack
from nms_savecraft.edits import EditError
from nms_savecraft.gui import pages_companions, pages_multitools

from .test_companions import accessories, pet
from .test_companions_page import _page as _pets_page
from .test_companions_page import window as pets_window  # noqa: F401 - the fixture
from .test_copies import empty_tool, tool
from .test_corvettes import K, applied
from .test_multitools_page import _page as _tools_page
from .test_multitools_page import window  # noqa: F401 - the fixture


# --- the Multi-tools page ---------------------------------------------------------------------

def test_what_was_chosen_goes_when_the_lists_shift(window):  # noqa: F811
    page = _tools_page(window)
    page.choose_stored(0)
    with testing.game_closed():
        page.take_out()
    page.read()
    assert page.stored is None                  # not the next stored tool, now at 0
    page.choose(0)
    with testing.game_closed():
        page.store(0)
    page.read()
    assert page.selected is None


def test_no_save_leaves_no_hourglass(window):  # noqa: F811
    page = _tools_page(window)
    page._left = 3                              # pictures still to draw
    page.root = None
    page.fill("No save is here.")
    assert not page.reading()


def test_a_tool_with_nothing_in_its_store_is_not_stored():
    bare = tool("Bare", 3)
    bare["Store"] = dict(bare["Store"], Slots=[])
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "Multitools": [tool("A", 1), bare, empty_tool()],
        toolrack.LIST: [_copy.deepcopy(toolrack.EMPTY_RECORD) for _ in range(18)]}}})
    with pytest.raises(EditError, match="nothing in its Store"):
        toolrack.store(root, 1)


def test_a_picture_drawn_before_layout_is_not_shrunk():
    for module in (pages_multitools, pages_companions):
        assert module.room_width(SimpleNamespace(winfo_width=lambda: 1), 160) == 160
        assert module.room_width(SimpleNamespace(winfo_width=lambda: 300), 160) == 300


def test_a_stored_tool_s_type_is_said_as_savecraft_says_it():
    assert pages_multitools.tool_type_words("Robot") == "Sentinel"
    assert pages_multitools.tool_type_words("Royal") == "Exotic"
    assert pages_multitools.tool_type_words("Rifle") == "Rifle"


def test_six_carried_says_to_store_one_not_to_delete_one():
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "ActiveMultioolIndex": 0, "Multitools": [tool(n, i + 1) for i, n in enumerate("ABCDEF")],
        toolrack.LIST: [{**_copy.deepcopy(toolrack.EMPTY_RECORD),
                         "MultitoolData": tool("X", 9)}] + [
            _copy.deepcopy(toolrack.EMPTY_RECORD) for _ in range(17)]}}})
    with pytest.raises(EditError) as found:
        toolrack.take_out(root, 0)
    assert "delete" not in str(found.value)


def test_the_rack_is_said_to_be_the_main_game_s(window):  # noqa: F811
    page = _tools_page(window)
    assert "main game" in page.rack_note.cget("text")


def test_coming_back_to_the_page_draws_nothing_again(window, monkeypatch):  # noqa: F811
    page = _tools_page(window)
    filled = []
    monkeypatch.setattr(page, "fill", lambda note="": filled.append(note))
    page.on_show()
    assert filled == []


# --- the Companions & Eggs page ---------------------------------------------------------------

def _psd(root):
    return root[K("BaseContext")][K("PlayerStateData")]


def test_an_egg_with_no_item_offers_its_fix_on_its_tile(pets_window):  # noqa: F811
    page = _pets_page(pets_window)
    labels = [label for label, _cmd, _on in page.menu_entries(("egg", 0))]
    assert "Add its missing egg item" in labels


def test_a_companion_in_a_locked_slot_shows_the_lock_and_can_unlock_it():
    pets = [pet("CAT", "Tom"), pet(), pet(), pet("DOG", "Rex")] + [pet() for _ in range(26)]
    flags = [True, True, False, False] + [False] * 26
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(30)],
        "UnlockedPetSlots": flags, "Eggs": [pet() for _ in range(18)]}}})
    s = companions.slots_of(root)[3]
    assert s.filled and s.locked
    after = applied(root, companions.unlock(root, 3))
    assert not companions.slots_of(after)[3].locked


def test_slots_past_the_lock_list_are_not_said_locked():
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "Pets": [pet("CAT", "Tom")] + [pet() for _ in range(29)],
        "PetAccessoryCustomisation": [accessories() for _ in range(30)],
        "Eggs": [pet() for _ in range(18)]}}})
    assert not any(s.locked for s in companions.slots_of(root))
    with pytest.raises(EditError, match="keeps no lock"):
        companions.unlock(root, 5)


def test_hatching_words():
    now = 1_800_000_000
    future = companions.Egg(0, True, "", "CAT", now + 3600)
    assert future.ready_in(now) == 0            # the game's unsigned compare: at once
    assert pages_companions.hatch_words(companions.Egg(0, True, "", "CAT", None), now, True) \
        == "Will not hatch: no time laid"
    assert "free companion slot" in pages_companions.hatch_words(
        companions.Egg(0, True, "", "CAT", now - 90_000), now, False)


def test_an_egg_with_no_item_is_not_made_ready(pets_window):  # noqa: F811
    page = _pets_page(pets_window)
    on = {label.split(": ")[0]: (on, label) for label, _c, on in page.menu_entries(("egg", 0))}
    assert on[pages_companions.HATCH][0] is False and "item" in on[pages_companions.HATCH][1]


def test_release_is_offered_when_every_slot_is_full(pets_window):  # noqa: F811
    """It was greyed (its empty shape came from another slot); the game's released record
    needs none."""
    page = _pets_page(pets_window)
    page.slots = [companions.Slot(i, True, False, None, f"P{i}", "CAT") for i in range(30)]
    on = {label.split(": ")[0]: on for label, _c, on in page.menu_entries(("pet", 0))}
    assert on[pages_companions.RELEASE] is not False


def test_the_choice_follows_the_companion_moved(pets_window):  # noqa: F811
    page = _pets_page(pets_window)
    page.choose(("pet", 0))
    with testing.game_closed():
        page.move(0, 4)
    assert page.chosen_tile == ("pet", 4)


def test_two_locked_slots_swapped_are_both_named():
    pets = [pet(), pet(), pet(), pet("CAT", "Tom"), pet("DOG", "Rex")] + [pet() for _ in range(25)]
    flags = [True, True, False, False, False] + [False] * 25
    root = testing.obfuscated({"BaseContext": {"PlayerStateData": {
        "Pets": pets, "PetAccessoryCustomisation": [accessories() for _ in range(30)],
        "UnlockedPetSlots": flags, "Eggs": [pet() for _ in range(18)]}}})
    edit = companions.move(root, 3, 4)
    assert "4" in edit.ask and "5" in edit.ask
    assert time
