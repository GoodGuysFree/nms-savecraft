"""The clipboard (docs/ship-slots-design.md §5 and §8): a general facility for copy and
paste; the line below says what it holds (a regular ship, a full corvette, or just a corvette's
design).

One clip at a time, for the session. A ship or a corvette is held as its share file holds it
(share.py: a corvette with its design, colours and look), so the file and the clipboard are one
format; a corvette's design alone as its base record without ownership data. Pasted into a
chosen slot of a save as held: a ship or a corvette into an empty slot, a design onto a
corvette (its ship keeps its technology and cargo until the workshop)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import clipboard, shipslots
from nms_savecraft.edits import EditError

from .test_corvettes import CORVETTE, MINE, THEIRS, applied, base, empty_ship, save, ship
from .test_shipslots import FIGHTER, T1, T2, slot14

VERSION = 4234


def source():
    return testing.obfuscated(save("Source", [ship("Swift", FIGHTER), ship("Hall", CORVETTE, T1),
                                              empty_ship()], [
        base("HomePlanetBase", THEIRS), base("PlayerShipBase", THEIRS, 1, parts=7, ts=T1),
        base("PlayerShipBase", THEIRS, 2, parts=5, ts=T2)]))


def target():
    return testing.obfuscated(save("Target", [ship("Home", FIGHTER, 0x70), ship("Keel", CORVETTE, T2),
                                              empty_ship(), empty_ship()], [
        base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 1, parts=3, ts=T2),
        base("PlayerShipBase", MINE, 3, parts=4, ts=T1)]))


def test_a_regular_ship_is_copied_and_said_so():
    clip = clipboard.copy_ship(source(), 0, VERSION, "Source, live")
    assert clip.kind == "ship"
    assert clipboard.describe(clip) == "a regular ship: Swift, from Source, live"


def test_a_corvette_is_copied_whole_and_said_so():
    clip = clipboard.copy_ship(source(), 1, VERSION, "Source, live")
    assert clip.kind == "corvette"
    assert clipboard.describe(clip) == ("a full corvette: Hall (7 parts, its ship, colours and "
                                        "inventories), from Source, live")


def test_a_corvette_s_design_alone_is_copied_and_said_so():
    root = source()
    at = shipslots.slots_of(root).cards[1].designs[0].at
    clip = clipboard.copy_design(root, at, "Source, live")
    assert clip.kind == "corvette-design"
    assert clipboard.describe(clip) == "a corvette's design only: 7 parts, of Hall, from Source, live"
    assert "1001" not in repr(clip.payload)            # no ownership data


def test_an_empty_slot_or_an_unlinked_corvette_is_not_copied():
    with pytest.raises(EditError):
        clipboard.copy_ship(source(), 2, VERSION, "Source, live")
    with pytest.raises(EditError):                      # the Hammer: its design is not linked
        clipboard.copy_ship(slot14(), 2, VERSION, "Hatchery Run, live")


def test_a_ship_is_pasted_into_the_empty_slot_chosen():
    clip = clipboard.copy_ship(source(), 0, VERSION, "Source, live")
    root = target()
    after = applied(root, clipboard.paste(clip, root, 3))
    s = shipslots.slots_of(after)
    assert s.cards[3].asset.name == "Swift" and s.cards[2].asset is None


def test_a_full_corvette_is_pasted_with_its_design_on_the_slot_chosen():
    clip = clipboard.copy_ship(source(), 1, VERSION, "Source, live")
    root = target()
    after = applied(root, clipboard.paste(clip, root, 2))
    s = shipslots.slots_of(after)
    assert s.cards[2].corvette and [d.parts for d in s.cards[2].designs] == [7]


def test_a_design_left_on_the_empty_slot_is_kept_aside_when_a_corvette_is_pasted_there():
    clip = clipboard.copy_ship(source(), 1, VERSION, "Source, live")
    root = target()
    after = applied(root, clipboard.paste(clip, root, 3))
    s = shipslots.slots_of(after)
    assert [d.parts for d in s.cards[3].designs] == [7]
    assert [(d.parts, d.aside) for d in s.orphans] == [(4, True)]


def test_pasting_onto_a_ship_is_refused_for_now():
    clip = clipboard.copy_ship(source(), 0, VERSION, "Source, live")
    root = target()
    with pytest.raises(EditError):
        clipboard.paste(clip, root, 0)


def test_a_design_is_pasted_onto_a_corvette_keeping_its_ship():
    src = source()
    clip = clipboard.copy_design(src, shipslots.slots_of(src).cards[1].designs[0].at, "Source")
    root = target()
    edit = clipboard.paste(clip, root, 1)
    after = applied(root, edit)
    s = shipslots.slots_of(after)
    assert s.cards[1].asset.name == "Keel" and [d.parts for d in s.cards[1].designs] == [7]
    assert "technology" in edit.ask


def test_a_design_is_pasted_onto_a_corvette_whose_design_is_not_linked():
    src = source()
    clip = clipboard.copy_design(src, shipslots.slots_of(src).cards[1].designs[0].at, "Source")
    root = slot14()
    after = applied(root, clipboard.paste(clip, root, 2))
    assert [d.parts for d in shipslots.slots_of(after).cards[2].designs] == [7]


def test_a_design_is_not_pasted_onto_a_ship_or_an_empty_slot():
    src = source()
    clip = clipboard.copy_design(src, shipslots.slots_of(src).cards[1].designs[0].at, "Source")
    root = target()
    for slot in (0, 2):
        with pytest.raises(EditError):
            clipboard.paste(clip, root, slot)


def test_pasting_respects_the_workshop_draft_and_the_ship_the_player_is_aboard():
    plain = save("Target", [ship("Keel", CORVETTE, T2), empty_ship()],
                 [base("HomePlanetBase", MINE), base("PlayerShipBase", MINE, 0, parts=3),
                  base("UITempShipBase", MINE)])                  # the workshop's draft
    plain["BaseContext"]["PlayerStateData"]["CorvetteEditAssociatedShipIndex"] = 0
    root = testing.obfuscated(plain)
    src = source()
    clip = clipboard.copy_design(src, shipslots.slots_of(src).cards[1].designs[0].at, "Source")
    with pytest.raises(EditError, match="workshop"):
        clipboard.paste(clip, root, 0)


def test_the_clipboard_holds_one_clip_and_tells_who_listens():
    board = clipboard.Clipboard()
    heard = []
    board.listen(lambda: heard.append(board.clip))
    clip = clipboard.copy_ship(source(), 0, VERSION, "Source, live")
    board.copy(clip)
    assert board.clip is clip and heard == [clip]
    assert board.describe() == "Clipboard: a regular ship: Swift, from Source, live"
    board.clear()
    assert board.clip is None and heard == [clip, None]
    assert board.describe() == "Clipboard: empty"


def test_a_page_says_which_kinds_it_takes():
    board = clipboard.Clipboard()
    board.copy(clipboard.copy_ship(source(), 0, VERSION, "Source, live"))
    assert board.holds({"ship", "corvette"}) and not board.holds({"corvette-design"})
