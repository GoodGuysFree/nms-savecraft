"""The Changes list names ships as the page does: an unnamed corvette
by the name the game gives it, never "corvette 'slot 2'"; a copy pasted or Ctrl-dragged says
"copy 'X' into slot N, from <where>", never "put 'X' in from the clipboard"."""
from __future__ import annotations

from nms_savecraft import clipboard, shipslots

from .test_clipboard import VERSION, source, target
from .test_shipslots import slot14


def _named(card):
    return {1: "Yookami's Winged Future", 2: "The Hammer of the Deep"}.get(
        card.slot, card.asset.name if card.asset else "")


def _at(root, parts):
    s = shipslots.slots_of(root)
    return next(d.at for d in s.orphans + tuple(d for c in s.cards for d in c.designs)
                if d.parts == parts)


def test_a_link_names_an_unnamed_corvette_as_the_game_does():
    root = slot14()
    edit = shipslots.link(root, _at(root, 48), 1, name_of=_named)
    assert "'Yookami's Winged Future'" in edit.what or '"Yookami\'s Winged Future"' in edit.what
    assert "slot 2" not in edit.what


def test_without_a_namer_an_unnamed_corvette_is_named_by_its_slot_in_words():
    root = slot14()
    edit = shipslots.link(root, _at(root, 48), 1)
    assert "the corvette in slot 2" in edit.what and "'slot 2'" not in edit.what


def test_a_move_names_both_ships():
    root = slot14()
    edit = shipslots.move(root, 2, 1, name_of=_named)
    assert "The Hammer of the Deep" in edit.what and "Yookami's Winged Future" in edit.what


def test_a_pasted_ship_says_copy_into_its_slot_and_where_from():
    clip = clipboard.copy_ship(source(), 0, VERSION, "Source, live")
    edit = clipboard.paste(clip, target(), 3)
    assert edit.what == "copy 'Swift' into slot 4, from Source, live"


def test_a_copied_unnamed_ship_carries_the_name_the_page_shows():
    root = slot14()
    clip = clipboard.copy_ship(root, 1, VERSION, "Hatchery Run, live", name_of=_named)
    assert clip.name == "Yookami's Winged Future"
    assert clipboard.describe(clip).startswith("a full corvette: Yookami's Winged Future (")
