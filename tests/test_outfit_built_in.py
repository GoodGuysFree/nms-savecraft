"""An outfit built into the game says why it offers no outfit slot (only
"Wear it now" was offered, though the save had 6 free slots)."""
from __future__ import annotations

from nms_savecraft import outfits
from nms_savecraft.gui import actions


def test_a_built_in_look_says_why_it_is_only_worn():
    built_in = outfits.Outfit(None, "", None, preset="^START_04", entry={})
    question = actions.outfit_question(built_in, False)
    assert actions.BUILT_IN_LOOK in question and "which outfit slot" not in question


def test_an_outfit_of_its_own_asks_which_slot():
    own = outfits.Outfit(None, "", {"DescriptorGroups": ["^HEAD_A"]})
    assert actions.outfit_question(own, True).startswith(
        "Wear it, or keep it in which outfit slot?")
