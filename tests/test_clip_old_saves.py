"""A ship or a stack from a save of another game version, a save before 7.00 too, is pasted
after a quick comparison of its fields with the save it goes into, decided
at paste (it used to be refused at copy): it goes onto the clipboard, and where it is pasted it is
fitted to that save's shape as Import from a file fits a file (fields the save has filled from
the empty slot, ones it keeps nowhere dropped, after a question); a value of another kind, or
an item the game data does not know, refuses it. A design keeps the rule of the versions
Savecraft changes. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import clipboard, config, itemclip, share, writer
from nms_savecraft.edits import EditError
from nms_savecraft.gui import itemactions

from .test_corvettes import empty_ship
from .test_gui import applied, close, open_app, pump, save
from .test_play_unlocks import data_root

OLD = 4221                              # a save of a game before 7.00


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    new = save("New")
    new["BaseContext"]["PlayerStateData"]["ShipOwnership"] += [empty_ship() for _ in range(11)]
    testing.write_steam_save(live, 1, new, name="New", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, save("Old"), name="Old", saved_at=1_790_000_100,
                             base_version=OLD)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _ship_slots(window, slot):
    page = window.show("shipslots")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    window.update()
    page.select(0)
    return page


def _newest(window):
    return writer.newest_set(window.settings.game_data_dir())


def test_a_save_before_7_00_is_too_old_to_copy_a_design_from(window):
    newest = _newest(window)
    words = writer.too_old_to_copy(OLD, newest)
    # older than the oldest version Savecraft changes: 7.00 with the bundled game data (this
    # test's made-up data starts later)
    assert words.startswith("too old to copy: older than ")
    assert writer.too_old_to_copy(max(newest.base_versions), newest) == ""
    assert writer.too_old_to_copy(None, newest) == ""


def test_a_ship_of_a_save_before_7_00_goes_onto_the_clipboard(window):
    page = _ship_slots(window, 2)
    acts = page._slot_actions(page._card_of(0))
    assert acts["Copy to clipboard"].why == ""
    assert acts["Copy design only"].why == itemactions.CORVETTES     # a ship: corvettes only
    clip = page.copy_selected()
    assert clip is not None and clip.base_version == OLD


def test_it_is_fitted_and_pasted_into_an_empty_slot_of_a_newer_save(window):
    page = _ship_slots(window, 2)
    page.copy_selected()
    page = _ship_slots(window, 1)
    empty = next(c.slot for c in page.slots.cards if c.asset is None)
    page.select(empty)
    with testing.game_closed():
        page.paste(empty)
        assert len(window.held) == 1
        applied(window)
    place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
    member = api.read_member(api.scan_save_dir(place.folder).slots[place.slot].newest)
    ships = api.items(api.get(member.root, "BaseContext", "PlayerStateData"), "ShipOwnership")
    assert api.get(ships[empty], "Name") == "Swift"


def test_paste_fit_says_when_a_clip_is_fitted(window):
    newest = _newest(window)
    top = max(newest.base_versions)
    clip = clipboard.Clip("ship", b"", "Swift", "Old, live", base_version=OLD)
    assert clipboard.paste_fit(clip, window.settings.game_data_dir(), top) == (None, True, False)
    same = clipboard.Clip("ship", b"", "Swift", "New, live", base_version=top)
    assert clipboard.paste_fit(same, window.settings.game_data_dir(), top) == (None, False, False)
    unknown = clipboard.Clip("ship", b"", "Swift", "?", base_version=0)
    assert clipboard.paste_fit(unknown, window.settings.game_data_dir(), top)[0]
    design = clipboard.Clip("corvette-design", {}, "a design", "Old", base_version=OLD)
    assert clipboard.paste_fit(design, window.settings.game_data_dir(), top)[0]   # refused


def test_the_assets_page_copies_it_too(window):
    copy = next(c for c in window.snapshot.index.copies
                if c.place.slot == 2 and c.asset.kind == "ship")
    groups = itemactions.of_asset(window, copy, here="assets", kind="ship")
    entry = next(a for g in groups for a in g if a.text == "Copy to clipboard")
    assert entry.why == ""
    clip = itemactions.copy_to_clipboard(window, copy)
    assert clip is not None and window.clipboard.clip is clip


# --- stacks -------------------------------------------------------------------------------

def _root(slots):
    return json.loads(api.dumps_named({"BaseContext": {"PlayerStateData": {"Inventory": {
        "Slots": slots, "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)],
        "Width": 5, "Height": 1}}}}))


def _slot(item="^OXYGEN", amount=5, **more):
    return {"Type": {"InventoryType": "Substance"}, "Id": item, "Amount": amount,
            "MaxAmount": 9999, "Index": {"X": 0, "Y": 0}, **more}


def _stacks(node):
    keyed = json.loads(api.dumps_named(node))
    return itemclip.Stacks((itemclip.Stack(keyed, api.get(keyed, "Id").lstrip("^"),
                                           "Substance", 5, 9999, 0, 0),), "base", None, None)


class _Data:
    def __init__(self, known=("OXYGEN",)):
        self.known = known

    def item(self, raw, kind=None):
        return object() if raw in self.known else None


def test_a_stack_of_the_same_shape_is_pasted_as_it_is():
    root = _root([_slot()])
    stacks, ask = itemclip.fitted(root, _stacks(_slot()), _Data())
    assert ask == "" and stacks.stacks[0].node == _stacks(_slot()).stacks[0].node


def test_a_field_the_save_keeps_nowhere_is_left_out_after_a_question():
    root = _root([_slot()])
    stacks, ask = itemclip.fitted(root, _stacks(_slot(Gone=1)), _Data())
    assert f"Left out, as this save keeps it nowhere: {_k('Gone')}." in ask
    assert "Added" not in ask
    assert len(stacks.stacks[0].node) == len(_stacks(_slot()).stacks[0].node)


def _k(name):
    """A field as the question names it: the save's key (the window names it from the game
    data)."""
    return share.field_words(share._key(name))


def _without(node, *names):
    return {k: v for k, v in node.items() if k not in names}


def test_a_field_the_newer_game_added_is_filled_from_the_save_s_own_stacks():
    """A stack pasted from an older save used to only drop fields the newer save does not have;
    a field the newer game added was never filled in. Now it gets
    the value every stack of its kind in the save holds there, in the save's order, after the
    question that says so; its place and limit are the paste's own, so never asked about."""
    root = _root([_slot(Extra=7),
                  _slot(item="^CARBON", Extra=7, Index={"X": 1, "Y": 0}),
                  # a product holds another value there: only substances speak for a substance
                  {**_slot(item="^CASING", Extra=3, Index={"X": 2, "Y": 0}),
                   "Type": {"InventoryType": "Product"}}])
    old = _stacks(_without(_slot(Gone=1), "MaxAmount"))             # an older game's stack
    stacks, ask = itemclip.fitted(root, old, _Data())
    node = stacks.stacks[0].node
    assert api.get(node, "Extra") == 7
    assert list(node) == list(_stacks(_slot(Extra=7)).stacks[0].node)  # the save's order
    assert f"Added, as every stack of its kind here holds it: {_k('Extra')} (7)." in ask
    assert f"Left out, as this save keeps it nowhere: {_k('Gone')}." in ask
    assert _k("MaxAmount") not in ask and ask.endswith("Paste it?")
    # pasted, it lands with the field filled, its place and the limit there
    where = next(i.where for i in api.inventories_of(root) if i.field == "Inventory")
    edit = itemclip.paste(root, where, (3, 0), stacks, None, same_save=False,
                          most=lambda *_a: 500)
    (change,) = edit.changes
    new = json.loads(change.raw)[-1]
    assert (api.get(new, "Extra"), api.get(new, "Index", "X"), api.get(new, "MaxAmount")) == (
        7, 3, 500)


def _left_to_the_game(root, clip=None):
    """The clip's stack fitted to ``root``: Extra is left out, for the game to read as its
    default, and the question says so; nothing is refused or guessed."""
    stacks, ask = itemclip.fitted(root, clip or _stacks(_slot()), _Data())
    assert api.get(stacks.stacks[0].node, "Extra") is None
    assert f"Left to the game's default: {_k('Extra')}." in ask and "Added" not in ask
    return stacks, ask


def test_a_field_with_no_value_of_its_kind_s_own_is_left_to_the_game_s_default():
    """A field the save's stacks of its kind hold with different values, or that
    only one of them holds (its own value, perhaps), or that only other kinds hold, is not
    filled and refuses nothing: the game reads it as its default."""
    _left_to_the_game(_root([_slot(Extra=1),
                             _slot(item="^CARBON", Extra=2, Index={"X": 1, "Y": 0})]))
    _left_to_the_game(_root([_slot(Extra=1)]))
    product = {**_slot(item="^CASING", Extra=1), "Type": {"InventoryType": "Product"}}
    _left_to_the_game(_root([product, {**product, "Index": {"X": 1, "Y": 0}}]))


def test_a_stack_s_own_fields_are_never_filled_from_other_stacks():
    """DamageFactor, FullyInstalled, AddedAutomatically: what one stack holds there says
    nothing of another, even when every stack of the save holds the same."""
    same = {"DamageFactor": 0.0, "FullyInstalled": True, "AddedAutomatically": False}
    root = _root([_slot(**same), _slot(item="^CARBON", Index={"X": 1, "Y": 0}, **same)])
    stacks, ask = itemclip.fitted(root, _stacks(_slot()), _Data())
    node = stacks.stacks[0].node
    assert all(api.get(node, name) is None for name in same)
    assert f"Left to the game's default: {', '.join(_k(n) for n in same)}." in ask


def test_values_are_compared_as_values_and_a_dict_is_shown_with_its_value():
    """0 and 0.0 are one value; a dict filled in is named with its value."""
    root = _root([_slot(Extra=0, More={"A": 1}),
                  _slot(item="^CARBON", Extra=0.0, More={"A": 1.0}, Index={"X": 1, "Y": 0})])
    stacks, ask = itemclip.fitted(root, _stacks(_slot()), _Data())
    node = stacks.stacks[0].node
    assert api.get(node, "Extra") == 0 and api.get(node, "More", "A") == 1
    assert f"{_k('Extra')} (0), {_k('More')} ({{{_k('A')}: 1}})." in ask
    # true and 1 are not one value
    root = _root([_slot(Extra=True), _slot(item="^CARBON", Extra=1, Index={"X": 1, "Y": 0})])
    _left_to_the_game(root)


def test_technology_packed_into_cargo_is_not_fitted():
    """A technology pasted into an inventory that does not install it goes as
    the package the game makes anew, none of the clip's fields in it: nothing to fit or ask."""
    tech = {**_slot(item="^HYPERDRIVE", Extra=1), "Type": {"InventoryType": "Technology"}}
    root = _root([tech, {**tech, "Index": {"X": 1, "Y": 0}, "Extra": 2}])
    keyed = json.loads(api.dumps_named(_without(tech, "Extra")))
    clip = itemclip.Stacks((itemclip.Stack(keyed, "HYPERDRIVE", "Technology", 1, 1, 0, 0),),
                           "base", None, None)
    where = next(i.where for i in api.inventories_of(root) if i.field == "Inventory")
    stacks, ask = itemclip.fitted(root, clip, _Data(("HYPERDRIVE",)), where=where)
    assert ask == "" and stacks.stacks[0].node == keyed
    # not told where it goes, it is fitted as any stack
    assert "Left to the game's default" in itemclip.fitted(root, clip, _Data(("HYPERDRIVE",)))[1]


def test_a_field_only_some_of_the_save_s_stacks_hold_is_not_filled():
    root = _root([_slot(Extra=1), _slot(item="^CARBON", Index={"X": 1, "Y": 0})])
    stacks, ask = itemclip.fitted(root, _stacks(_slot()), _Data())
    assert ask == "" and api.get(stacks.stacks[0].node, "Extra") is None


def test_a_value_of_another_kind_or_an_unknown_item_refuses_it():
    root = _root([_slot()])
    with pytest.raises(EditError, match="another kind of value"):
        itemclip.fitted(root, _stacks(_slot(amount="lots")), _Data())
    with pytest.raises(EditError, match="does not know .GONE_ITEM."):
        itemclip.fitted(root, _stacks(_slot(item="^GONE_ITEM")), _Data())
