"""A duplicate is not offered for Undo: Savecraft never
empties a slot, so its Undo ended in the core's "see the steps to do it yourself", with no
steps. The Changes page greys it and says how to remove the copy. Made-up changes."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import writer
from nms_savecraft.gui import pages_other

DUPLICATE = {"op_id": "d1", "folder": r"C:\x\st_1", "platform": "steam", "slot": 5,
             "save": "First", "what": "duplicate save 'First' into slot 5 as a new playthrough",
             "undoes": "", "undone": False, "undoable": True, "also": []}


def test_a_duplicate_is_greyed_with_how_to_remove_the_copy():
    label, on = pages_other.undo_entry(DUPLICATE)
    assert not on and "load screen" in label
    with testing.game_closed():
        why = writer.undo_readiness(DUPLICATE)
    # the game shows no slot numbers; the copy looks like the original
    assert why and "load screen" in why and "'First'" in why and "slot 5" not in why


def test_another_change_is_still_offered():
    other = dict(DUPLICATE, what="rename ship 'Swift' to 'Heron'")
    assert pages_other.undo_entry(other) == ("Undo", True)
    with testing.game_closed():
        assert writer.undo_readiness(other) is None
