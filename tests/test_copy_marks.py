"""A saved location copied into a save marks only itself (G74: every other space station in the
target save used to get a red dot). Made-up saves."""
from __future__ import annotations

from nms_save_vault.core import api

from nms_savecraft import copies, held

from .test_copy_locations import SOURCE, _location, _root, port

PORTS = ("BaseContext", "PlayerStateData", "TeleportEndpoints")


def test_the_new_entry_alone_is_marked():
    source = _root(SOURCE)
    target = _root([port("Spacestation", "Mine", x=40), port("ExternalBase", "Yours", x=41)])
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    assert list(held._marks(edit.changes)) == [PORTS + (2,)]


def test_at_the_cap_the_one_that_goes_and_the_new_one_are_marked():
    mine = [port("ExternalBase", "First other", x=60)] + [
        port("Spacestation", f"S{n}", x=100 + n) for n in range(copies.LOCATION_CAPS["Spacestation"])]
    source, target = _root(SOURCE), _root(mine)
    edit = copies.copy_asset(source, _location(source, "Hub"), target)
    # the oldest station goes (struck through); the new one is last, a place before the end
    assert set(held._marks(edit.changes)) == {(held.GONE, *PORTS, 1), PORTS + (len(mine) - 1,)}
    after = api.parse_text(api.edit_text(api.dumps(target), edit.changes))
    names = [api.get(p, "Name") for p in api.items(after, *PORTS)]
    assert names[-1] == "Hub" and "S0" not in names and len(names) == len(mine)


def test_an_insert_after_a_removal_in_one_batch_is_marked_where_it_ends_up():
    edits = [api.Remove(("A", 2)), api.Insert(("A",), 5, b"0")]
    assert set(held._marks(edits)) == {(held.GONE, "A", 2), ("A", 4)}
