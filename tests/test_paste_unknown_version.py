"""When the game version of the save a paste goes into is not known, the question says what is
known: the game version of what the clipboard holds, and that the save's cannot be told (the
wording was off: a newer clip was called "an older game version ... upgraded").
Made-up saves."""
from __future__ import annotations

import json

from nms_savecraft import clipboard, itemclip, shipslots, writer

from .test_clip_old_saves import _Data, _root, _slot, _stacks
from .test_copies import root_of, world  # noqa: F401 - the fixture
from .test_play_unlocks import data_root
from .test_share import exported

NEWER = max(writer.RELEASES) + 1
TOP = writer.RELEASES[max(writer.RELEASES)]
UNKNOWN = "and Savecraft cannot tell this save's game version"


def test_which_is_the_newer_is_not_known_when_the_save_s_version_is_not():
    assert writer.file_fit(4230, None, True) == (True, None)
    assert writer.file_fit(4230, 0, True) == (True, None)          # an unread save's 0
    assert writer.file_fit(4230, 4236, True) == (True, False)       # known: as before
    assert writer.release_words(4230) == "game 7.10"
    assert writer.release_words(4100) == "a game before 7.00"
    assert writer.release_words(NEWER) == f"a game newer than {TOP}"


def test_paste_fit_leaves_it_unknown(tmp_path):
    root = data_root(tmp_path / "nmsdata")
    clip = clipboard.Clip("ship", b"", "Swift", "Old, live", base_version=4100)
    assert clipboard.paste_fit(clip, root, None) == (None, True, None)
    assert clipboard.paste_fit(clip, root, 0) == (None, True, None)
    assert clipboard.paste_fit(clip, root, 4236) == (None, True, False)
    # one of the game data's own version is fitted too, so its checks run (a
    # value of another kind, an item the game does not know)
    own = clipboard.Clip("ship", b"", "Swift", "New, live", base_version=4233)
    assert clipboard.paste_fit(own, root, None) == (None, True, None)
    assert clipboard.paste_fit(own, root, 0) == (None, True, None)
    assert clipboard.paste_fit(own, root, 4233) == (None, False, False)


def test_a_stack_s_question_names_its_version_and_says_the_save_s_is_not_known():
    root = _root([_slot()])
    _stacks_, ask = itemclip.fitted(root, _stacks(_slot(Gone=1)), _Data(), base=4100,
                                    newer=None)
    assert ask.startswith(f"What the clipboard holds is from a game before 7.00, {UNKNOWN}, "
                          f"so it is fitted to this save's stacks first.\n")
    assert "older" not in ask and "newer" not in ask and "another" not in ask
    # with the save's version known, the question says which is the newer, as before
    _stacks_, ask = itemclip.fitted(root, _stacks(_slot(Gone=1)), _Data(), base=NEWER,
                                    newer=True)
    assert ask.startswith("What the clipboard holds is from a newer game version, so")


def test_a_ship_s_question_names_its_version_not_older(world):  # noqa: F811
    live, _vault = world
    doc = json.loads(exported(live, "ship", "Swift"))
    doc["game"]["base_version"] = NEWER                     # a newer game than Savecraft knows
    doc["entry"]["Zq1"] = 1                                 # a field that game added
    data = json.dumps(doc).encode()
    clip = clipboard.Clip("ship", data, "Swift", "Source, live", base_version=NEWER)
    target = root_of(live, 2)
    free = next(c.slot for c in shipslots.slots_of(target, "base").cards if c.asset is None)
    edit = clipboard.paste(clip, target, free, upgrade=True, newer=None)
    assert edit.ask.startswith(f"What the clipboard holds is from a game newer than {TOP}, "
                               f"{UNKNOWN}; it will be fitted to this save's shape (")
    assert "dropped)" in edit.ask and "older" not in edit.ask and "upgraded" not in edit.ask
