"""Eggs whose record and item do not match:
an egg record with no item in the player's inventories (the game shows no egg), an egg with
two or more items (a duplicate), and an egg item whose record is empty (its egg was hatched,
sent or discarded through a copy). Only the player's inventories count; a copy left in the
grave's inventory while the game has no grave, or in a machine (a refiner's or a maintenance
buffer), is said apart. Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import api, testing

from nms_savecraft import eggcheck

from .test_copies import egg, egg_item, hold, nest

EGGS = 18


def _root(live, eggs, items, **more):
    blank = dict(egg("", 0), CreatureID="^")          # an empty record keeps every field
    nest(live, 1, eggs + [dict(blank) for _ in range(EGGS - len(eggs))], items, **more)
    return api.read_member(api.scan_save_dir(live).slots[1].newest).root


def _kinds(found):
    return [(i.kind, i.egg, len(i.items), i.elsewhere) for i in found]


def test_a_save_whose_eggs_match_has_no_issue(tmp_path):
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2)], [egg_item(1, 0), egg_item(2, 1)])
    assert eggcheck.issues(root) == []


def test_an_egg_record_without_its_item(tmp_path):
    """Hatchery Run's Patrol Quad (Eggs[9]) lost its ^EGG10; the game shows no
    egg and nothing in it can hatch, send or discard the record."""
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2)], [egg_item(1, 0)])
    assert _kinds(eggcheck.issues(root)) == [(eggcheck.NO_ITEM, 2, 0, ())]


def test_one_egg_with_two_items(tmp_path):
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0), egg_item(1, 1)])
    (issue,) = eggcheck.issues(root)
    assert (issue.kind, issue.egg) == (eggcheck.DUPLICATE, 1)
    assert [(h.owner, h.field, h.number) for h in issue.items] == [
        ("exosuit", "Inventory", 0), ("exosuit", "Inventory", 1)]


def test_an_egg_item_whose_record_is_empty(tmp_path):
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0), egg_item(3, 1)])
    assert _kinds(eggcheck.issues(root)) == [(eggcheck.NO_RECORD, 3, 1, ())]


def test_a_copy_in_a_grave_the_game_does_not_show_is_said_apart(tmp_path):
    """A stale copy in GraveInventory while SpawnGrave is false (CONFIRMED)
    is no second egg the player holds; it is said, not counted."""
    grave = dict(hold(), Slots=[egg_item(1, 0)])
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0)], GraveInventory=grave,
                 SpawnGrave=False)
    assert _kinds(eggcheck.issues(root)) == [(eggcheck.STRAY, 1, 1, ("grave",))]


def test_a_real_grave_holds_the_player_s_egg(tmp_path):
    """While the game has a grave (SpawnGrave), the egg in it is the player's, to fetch."""
    grave = dict(hold(), Slots=[egg_item(1, 0)])
    root = _root(tmp_path / "st_1", [egg("A", 1)], [], GraveInventory=grave, SpawnGrave=True)
    assert eggcheck.issues(root) == []


def test_a_copy_in_a_machine_is_said_apart(tmp_path):
    buffer = [{"InventoryContainer": dict(hold(), Slots=[egg_item(1, 0)])}]
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0)],
                 RefinerBufferData=buffer)
    assert _kinds(eggcheck.issues(root)) == [(eggcheck.STRAY, 1, 1, ("machine",))]


def test_the_words_say_what_it_is_and_what_can_be_done():
    for kind in (eggcheck.NO_ITEM, eggcheck.DUPLICATE, eggcheck.NO_RECORD, "machine", "grave"):
        mark, words = eggcheck.MARKS[kind]
        assert mark and words and len(mark) <= 10


def test_a_save_s_facts_keep_its_egg_issues_through_the_cache(tmp_path):
    """The Assets page marks them from the read (saveindex.Facts.eggs), kept in the cache."""
    import json

    from nms_savecraft import saveindex
    live = tmp_path / "st_1"
    _root(live, [egg("A", 1), egg("B", 2)], [egg_item(1, 0), egg_item(1, 1)])
    data = api.scan_save_dir(live).slots[1].newest.data_path.read_bytes()
    cache = tmp_path / "cache"
    first = saveindex.facts_of(data, cache_dir=cache)
    want = [("base", eggcheck.DUPLICATE, 1), ("base", eggcheck.NO_ITEM, 2)]
    assert [(i.context, i.kind, i.egg) for i in eggcheck.of_facts(first)] == want
    again = saveindex.facts_of(data, cache_dir=cache)              # from the cache
    assert [(i.context, i.kind, i.egg) for i in eggcheck.of_facts(again)] == want
    assert eggcheck.of_facts(again)[0].items == eggcheck.of_facts(first)[0].items
    # a cache an older Savecraft wrote, without them, is read again once
    (path,) = cache.glob("*.json")
    held = json.loads(path.read_text(encoding="utf-8"))
    del held["eggs"]
    path.write_text(json.dumps(held), encoding="utf-8")
    assert [(i.kind, i.egg) for i in eggcheck.of_facts(saveindex.facts_of(data, cache_dir=cache))] \
        == [(eggcheck.DUPLICATE, 1), (eggcheck.NO_ITEM, 2)]


def _applied(root, edit):
    import json
    text = api.edit_text(json.dumps(root, ensure_ascii=False).encode("utf-8", "surrogateescape"),
                         list(edit.changes))
    return api.parse_text(text)


def test_an_egg_record_gets_its_item_back(tmp_path):
    """A right-click adds the missing item: one ^EGG<n>, Product, 1 of 1, as the game writes one
    (its 8 fields)."""
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2)], [egg_item(1, 0)])
    edit = eggcheck.add_item(root, "base", 2)
    after = _applied(root, edit)
    assert eggcheck.issues(after) == []
    slots = api.items(after, "BaseContext", "PlayerStateData", "Inventory", "Slots")
    new = next(s for s in slots if api.get(s, "Id") == "^EGG2")
    assert (api.get(new, "Amount"), api.get(new, "MaxAmount")) == (1, 1)
    assert api.get(new, "Type", "InventoryType") == "Product" and len(new) == 8
    assert (api.get(new, "Index", "X"), api.get(new, "Index", "Y")) == (1, 0)   # first free
    assert "B" in edit.what and "Exosuit" in edit.what


def test_no_item_is_added_while_a_copy_of_it_is_anywhere(tmp_path):
    """Before adding ^EGG<n>, no copy of it anywhere, a machine's included."""
    import pytest

    from nms_savecraft.edits import EditError
    buffer = [{"InventoryContainer": dict(hold(), Slots=[egg_item(2, 0)])}]
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2)], [egg_item(1, 0)],
                 RefinerBufferData=buffer)
    with pytest.raises(EditError, match="machine"):
        eggcheck.add_item(root, "base", 2)


def test_an_empty_record_gets_no_item(tmp_path):
    import pytest

    from nms_savecraft.edits import EditError
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0)])
    with pytest.raises(EditError):
        eggcheck.add_item(root, "base", 2)


def test_no_room_says_where_it_looked(tmp_path):
    import pytest

    from nms_savecraft.edits import EditError
    full = [egg_item(1, x) if x == 0 else dict(egg_item(1, x), Id="^CASING") for x in range(4)]
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2)], full)
    with pytest.raises(EditError, match="free slot"):
        eggcheck.add_item(root, "base", 2)


# --- an egg item whose record is empty: its record rebuilt from the vault (both are offered):
# the newest version of the save that still held that record

def test_the_newest_version_holding_the_record_gives_it(tmp_path):
    older = _root(tmp_path / "st_1", [egg("A", 1), egg("Old", 2), egg("Gone", 3)], [egg_item(3, 0)])
    newer = _root(tmp_path / "st_2", [egg("A", 1), egg("B", 2), egg("Gone", 3)], [egg_item(3, 0)])
    empty = _root(tmp_path / "st_3", [egg("A", 1)], [egg_item(3, 0)])
    found = eggcheck.record_in([empty, newer, older], "base", 3)      # newest first
    assert found is not None and found[0] == 2 and api.get(found[1], "CustomName") == "Gone"
    assert eggcheck.record_in([empty], "base", 3) is None


def test_an_egg_item_s_record_is_rebuilt(tmp_path):
    root = _root(tmp_path / "st_1", [egg("A", 1)], [egg_item(1, 0), egg_item(3, 1)])
    older = _root(tmp_path / "st_2", [egg("A", 1), egg("B", 2), egg("Gone", 3)], [egg_item(3, 0)])
    was = api.items(older, "BaseContext", "PlayerStateData", "Eggs")[2]    # as a version keeps it
    edit = eggcheck.rebuild_record(root, "base", 3, was)
    after = _applied(root, edit)
    assert eggcheck.issues(after) == []
    assert api.get(api.items(after, "BaseContext", "PlayerStateData", "Eggs")[2], "CustomName") == "Gone"
    assert "Gone" in edit.what


def test_a_filled_record_is_never_replaced(tmp_path):
    import pytest

    from nms_savecraft.edits import EditError
    root = _root(tmp_path / "st_1", [egg("A", 1), egg("B", 2), egg("C", 3)], [egg_item(3, 0)])
    older = _root(tmp_path / "st_2", [egg("A", 1), egg("B", 2), egg("Gone", 3)], [egg_item(3, 0)])
    was = api.items(older, "BaseContext", "PlayerStateData", "Eggs")[2]
    with pytest.raises(EditError):
        eggcheck.rebuild_record(root, "base", 3, was)


def test_no_item_says_it_as_it_was_put():
    """The words for an egg record with no item."""
    assert eggcheck.MARKS[eggcheck.NO_ITEM][1].startswith(
        "Not visible in game. This is an egg record with no item in any inventory pointing to it.")


def test_the_approved_words(tmp_path):
    """The marks' words."""
    assert eggcheck.MARKS["machine"] == (
        "IN MACHINE", "Another item of this egg is in a refiner or other machine.")
    assert eggcheck.MARKS["grave"] == (
        "IN GRAVE", "Another item of this egg is in the grave's inventory, though the game "
                    "shows no grave.")
