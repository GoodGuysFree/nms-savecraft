"""Copy and paste of multi-tools: a carried or a stored multi-tool onto the clipboard (its share
file, as Export to a file... writes one), pasted into the first empty multi-tool slot of a save
with Import from a file's checks; on the Multi-tools page, Copy to clipboard and Paste... (and
Ctrl+C, Ctrl+V), and the clipboard line's green or red for the slot chosen. With the rack chosen,
the paste goes into the rack as Store in the rack puts one there. Made-up saves in
temp folders; no real dialog opens."""
from __future__ import annotations

import copy
import dataclasses
import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import clipboard, copies, multitools, share, toolrack, writer
from nms_savecraft.edits import EditError
from nms_savecraft.gui import pages_multitools
from nms_savecraft.saveindex import Place

from .test_copies import (  # noqa: F401
    asset, empty_ship, empty_tool, root_of, save, ship, tool, world)
from .test_gui import close, open_app, pump
from .test_multitools_page import _armoury, _stored
from .test_play_unlocks import data_root

BASE = 4233


# --- the clip and the paste --------------------------------------------------------------------

def _write(live, vault, slot, build):
    ready = writer.prepare(Place(live, "steam", slot, "A"), build, vault_root=vault,
                           live_dirs=[live])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    return ready.edit


def test_a_carried_multitool_is_pasted_into_another_save_exactly(world):
    live, vault = world
    source = root_of(live, 1)
    clip = clipboard.copy_multitool(source, 0, BASE, "Source, live", name="Spark")
    assert (clip.kind, clip.label, clip.name, clip.base_version) == (
        clipboard.MULTITOOL, "Spark", "Spark", BASE)
    assert json.loads(clip.payload)["kind"] == "multitool"     # a share file's bytes
    assert clipboard.describe(clip) == "a multi-tool: Spark, from Source, live"
    edit = _write(live, vault, 2, lambda t: clipboard.paste_multitool(clip, t))
    assert edit.what == "copy 'Spark' into the multi-tools, from Source, live"
    target = root_of(live, 2)
    assert [api.get(t, "Name") for t in api.get(target, "BaseContext", "PlayerStateData",
                                                "Multitools")] == ["Mine", "Spark"]
    assert copies.same_entry(source, asset(source, "multitool", "Spark"),
                             target, asset(target, "multitool", "Spark"))


def _hashed(value):
    return api.parse_text(api.dumps_named(value))


def _applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def _tools(root):
    return api.items(api.get(root, "BaseContext", "PlayerStateData"), "Multitools")


def test_a_stored_multitool_is_pasted_as_its_whole_entry_into_the_first_empty_slot():
    stored = _hashed(_stored("Relic", 10))[copies._key("MultitoolData")]
    clip = clipboard.copy_stored_multitool(stored, BASE, "Armoury, live", name="Relic")
    assert (clip.kind, clip.name) == (clipboard.MULTITOOL, "Relic")
    target = _hashed(save("T", [tool("Mine", 9), empty_tool(), empty_tool()], [], []))
    after = _applied(target, clipboard.paste_multitool(clip, target))
    tools = _tools(after)
    assert tools[1] == stored
    assert not multitools.filled(tools[2])


def test_the_paste_refuses_an_empty_slot_a_full_save_and_another_kind(world):
    live, _vault = world
    source = root_of(live, 1)
    with pytest.raises(EditError, match="empty"):
        clipboard.copy_multitool(source, 1, BASE, "Source, live")
    clip = clipboard.copy_multitool(source, 0, BASE, "Source, live")
    full = _applied(root_of(live, 2), clipboard.paste_multitool(clip, root_of(live, 2)))
    assert all(multitools.filled(t) for t in _tools(full))
    with pytest.raises(EditError, match="no free multi-tool slot"):
        clipboard.paste_multitool(clip, full)
    ship = clipboard.Clip("ship", b"", "Swift", "Source, live", base_version=BASE)
    with pytest.raises(EditError, match="cannot be pasted here"):
        clipboard.paste_multitool(ship, root_of(live, 2))


def test_a_multitool_is_fitted_where_it_is_pasted_as_a_file_is(tmp_path):
    root = data_root(tmp_path / "nmsdata")
    unknown = clipboard.Clip(clipboard.MULTITOOL, b"", "Spark", "S")
    assert clipboard.paste_fit(unknown, root, BASE)[0]           # no version: refused
    clip = clipboard.Clip(clipboard.MULTITOOL, b"", "Spark", "S", base_version=BASE)
    why, older = writer.file_readiness(BASE, root)     # as Import from a file asks it
    assert clipboard.paste_fit(clip, root, BASE) == (
        (why, False, False) if why else (None, *writer.file_fit(BASE, BASE, older)))
    assert clipboard.PAGES[clipboard.MULTITOOL] == "the Multi-tools page"


# --- the Multi-tools page ----------------------------------------------------------------------

def _hangar():
    psd = {"ActiveMultioolIndex": 0, "PrimaryShip": 0,
           "ShipOwnership": [ship("Home", seed=0x70), empty_ship()],
           "ShipUsesLegacyColours": [False, False], "Multitools": [tool("Only", 4)] + [
               empty_tool() for _ in range(5)]}
    return {"CommonStateData": {"SaveName": "Hangar"}, "BaseContext": {"PlayerStateData": psd}}


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _armoury(), name="Armoury", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _hangar(), name="Hangar", saved_at=1_790_000_100)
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


def _page(window, name="Armoury"):
    page = window.show("multitools")
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == (1 if name == "Armoury"
                                                                        else 2))
    page.save_box.current(at)
    page._picked()
    pump(window, lambda: page.root is not None and page.shown == page.saves[at].place)
    return page


def _bar(page):
    return {a.text: a for a in page._bar_actions()}


def _key(window):
    return SimpleNamespace(widget=window, state=0)


def test_copy_to_clipboard_and_paste_are_on_the_bar_and_the_menu(window):
    page = _page(window)
    assert _bar(page)[pages_multitools.COPY].why == pages_multitools.CHOOSE_TOOL
    assert _bar(page)[pages_multitools.PASTE].why == pages_multitools.CHOOSE_EMPTY
    entries = {label.split(": ")[0] for label, _cmd, _on in page.menu_entries(0)}
    assert {pages_multitools.COPY, pages_multitools.PASTE} <= entries
    page.choose(3)                              # an empty slot
    assert _bar(page)[pages_multitools.COPY].why == "the slot is empty"
    assert _bar(page)[pages_multitools.PASTE].why == "the clipboard is empty"
    page.choose(0)
    page._bar(pages_multitools.COPY)
    clip = window.clipboard.clip
    assert (clip.kind, clip.name, clip.source) == (clipboard.MULTITOOL, "Blaster",
                                                   "Armoury, live")
    assert _bar(page)[pages_multitools.PASTE].why == "only into an empty slot"


def test_paste_holds_a_change_into_the_first_empty_slot_of_another_save(window):
    page = _page(window)
    page.choose(1)
    page.copy_selected()
    assert window.clipboard.clip.name == "Lance"
    page = _page(window, "Hangar")
    page.choose(4)                              # an empty slot, after another empty one
    assert page.paste_check(window.clipboard.clip) == ""
    with testing.game_closed():
        page._bar(pages_multitools.PASTE)
    assert [c.what for c in window.held.changes] == [
        "copy 'Lance' into the multi-tools, from Armoury, live"]
    page.read()
    assert "2 of 6" in page.carried_title.cget("text")
    assert page.tool_name(1) == "Lance"


def test_a_stored_multitool_is_copied_from_the_rack(window):
    page = _page(window)
    rack = {a.text: a for a in page.rack_actions()}
    assert rack[pages_multitools.COPY].why == pages_multitools.CHOOSE_STORED
    page.choose_stored(1)
    assert page.key_copy(_key(window)) == "break"
    assert window.clipboard.clip.name == "Relic"
    page.choose(3)
    with testing.game_closed():
        assert page.key_paste(_key(window)) == "break"
    assert window.held.changes[0].what == "copy 'Relic' into the multi-tools, from Armoury, live"


def test_the_clipboard_line_says_whether_the_slot_chosen_takes_it(window):
    page = _page(window)
    page.choose(0)
    page.copy_selected()
    clip = window.clipboard.clip
    page.choose(None)
    assert page.paste_check(clip) is None               # nothing chosen: neutral
    page.choose_stored(0)
    assert page.paste_check(clip) == ""                 # the rack has room
    page.choose(2)
    assert page.paste_check(clip) == "only into an empty slot"
    page.choose(5)
    assert page.paste_check(clip) == ""
    ship = clipboard.Clip("ship", b"", "Swift", "S", base_version=BASE)
    assert page.paste_check(ship) == "the clipboard holds a regular ship"
    window._clip_check()
    assert window.clip_light == (clipboard.FITS, "")
    page.choose(2)
    window._clip_check()
    assert window.clip_light[0] == clipboard.REFUSED


def test_ctrl_v_says_why_nothing_is_pasted(window):
    page = _page(window)
    page.choose(0)
    page.copy_selected()
    said = []
    window.set_status = said.append
    assert page.key_paste(_key(window)) == "break"
    assert said == ["Nothing pasted: only into an empty slot."]
    window.clipboard.copy(clipboard.Clip("ship", b"", "Swift", "S", base_version=BASE))
    page.choose(3)
    page.key_paste(_key(window))
    assert said[-1] == ("Nothing pasted: the clipboard holds a regular ship: paste it on the "
                        "Ship slots page.")
    assert not window.held.changes


def test_while_the_game_runs_paste_is_greyed(window, monkeypatch):
    page = _page(window)
    page.choose(0)
    page.copy_selected()
    page.choose(3)
    paste = next(b for b in page.bar_buttons if b.cget("text") == pages_multitools.PASTE)
    assert paste.instate(["!disabled"])
    monkeypatch.setattr(type(window), "read_only", property(lambda _s: True), raising=False)
    page.on_read_only()
    assert paste.instate(["disabled"])


def test_show_me_goes_back_to_the_multitool_copied(window):
    page = _page(window)
    page.choose_stored(1)
    page.copy_stored()
    page = _page(window, "Hangar")
    window.show_clip_origin()
    pump(window, lambda: page.shown is not None and page.shown.slot == 1)
    assert (page.shown.slot, page.stored, page.selected) == (1, 1, None)


def test_ship_slots_points_a_multitool_to_the_multitools_page(window):
    window.clipboard.copy(clipboard.Clip(clipboard.MULTITOOL, b"", "Spark", "S",
                                         base_version=BASE))
    _page(window, "Hangar")                     # the save every page follows
    page = window.show("shipslots")
    pump(window, lambda: page.slots is not None and len(page.slots.cards) == 2)
    page.select(1, None)                        # its empty slot
    assert "the Multi-tools page" in (page.paste_check(window.clipboard.clip) or "")


def test_the_shortcuts_list_names_the_multitools_keys():
    from nms_savecraft.gui import shortcuts
    assert any(where == shortcuts.MULTI_TOOLS and keys == "Ctrl+C, Ctrl+V"
               for where, keys, _what, _seqs in shortcuts.SHORTCUTS)


def test_a_rack_record_is_not_changed_by_its_copy():
    record = _hashed(_stored("Relic", 10))[copies._key("MultitoolData")]
    before = copy.deepcopy(record)
    clipboard.copy_stored_multitool(record, BASE, "S")
    assert record == before
    assert share.read_shared(clipboard.copy_stored_multitool(record, BASE, "S").payload).name \
        == "Relic"


def test_a_paste_speaks_of_the_clipboard_not_of_a_file():
    from nms_savecraft import clipboard
    assert clipboard._clip_words("That file's multi-tool holds an egg's item.") == \
        "The copied multi-tool holds an egg's item."
    assert clipboard._clip_words("That file is of an older game version.") == \
        "What the clipboard holds is of an older game version."


# --- pasting into the rack ---------------------------------------------------------------------

def _rack_save(stored, *, carried=None, empty=None):
    psd = {"ActiveMultioolIndex": 0, "PrimaryShip": 0, "ShipOwnership": [],
           "ShipUsesLegacyColours": [],
           "Multitools": carried or [tool("Mine", 9), empty_tool()]}
    if stored is not None:
        blank = empty if empty is not None else toolrack.EMPTY_RECORD
        psd[toolrack.LIST] = [_stored(f"Kept {i}", 20 + i) for i in range(stored)] + [
            copy.deepcopy(blank) for _ in range(toolrack.SIZE - stored)]
    return _hashed({"CommonStateData": {"SaveName": "R"}, "BaseContext": {"PlayerStateData": psd}})


def _spark():
    source = _hashed(save("S", [tool("Spark", 7), empty_tool()], [], []))
    return source, clipboard.copy_multitool(source, 0, BASE, "Source, live", name="Spark")


def test_a_multitool_is_pasted_into_the_first_free_place_of_the_rack_whole():
    source, clip = _spark()
    target = _rack_save(2)
    edit = clipboard.paste_multitool_rack(clip, target, name_of=lambda a: f"{a.name} (named)",
                                          type_of=lambda model, seed: "Rifle")
    assert edit.what == "copy 'Spark' into the multi-tool rack, from Source, live"
    assert not edit.ask
    after = _applied(target, edit)
    rack = toolrack.rack_of(after)
    assert [r.name for r in rack.records] == ["Kept 0", "Kept 1", "Spark (named)"]
    assert (rack.records[2].at, rack.records[2].weapon_class) == (2, "Rifle")
    assert rack.records[2].tool == _tools(source)[0]       # unchanged, its Store and all
    assert _tools(after) == _tools(target)                  # the carried ones stay as they were


def test_the_rack_paste_writes_its_record_as_store_in_the_rack_does():
    _source, clip = _spark()
    target = _rack_save(0, carried=[tool("Mine", 9), tool("Spark", 7), empty_tool()])
    pasted = _applied(target, clipboard.paste_multitool_rack(clip, target))
    stored = _applied(target, toolrack.store(target, 1, shown_name="Spark"))
    path = ("BaseContext", "PlayerStateData", toolrack.LIST, 0)
    assert api.get(pasted, *path) == api.get(stored, *path)


def test_the_rack_paste_follows_the_racks_rules():
    _source, clip = _spark()
    with pytest.raises(EditError, match="no multi-tool rack storage"):
        clipboard.paste_multitool_rack(clip, _rack_save(None))
    with pytest.raises(EditError, match="full"):
        clipboard.paste_multitool_rack(clip, _rack_save(toolrack.SIZE))
    gap = _rack_save(2)
    records = api.items(api.get(gap, "BaseContext", "PlayerStateData"), toolrack.LIST)
    records[0], records[2] = records[2], records[0]
    with pytest.raises(EditError, match="empty place between"):
        clipboard.paste_multitool_rack(clip, gap)
    bare = tool("Bare", 5)
    bare["Store"]["Slots"] = []
    source = _hashed(save("S", [bare], [], []))
    empty_store = clipboard.copy_multitool(source, 0, BASE, "S")
    with pytest.raises(EditError, match="nothing in its Store"):
        clipboard.paste_multitool_rack(empty_store, _rack_save(0))
    with pytest.raises(EditError, match="cannot be pasted here"):
        clipboard.paste_multitool_rack(clipboard.Clip("ship", b"", "Swift", "S"), _rack_save(0))


def test_the_rack_paste_makes_the_imports_checks_in_the_clipboards_words(monkeypatch):
    _source, clip = _spark()
    monkeypatch.setattr(copies, "holds_egg", lambda entry: True)
    with pytest.raises(EditError, match="^The copied multi-tool holds an egg's item"):
        clipboard.paste_multitool_rack(clip, _rack_save(0))


def test_a_multitool_of_another_version_is_fitted_from_the_racks_empty_record():
    lean = tool("Spark", 7)
    del lean["IsLarge"]                         # an older game kept no such field
    source = _hashed(save("S", [lean], [], []))
    clip = clipboard.copy_multitool(source, 0, BASE - 1, "Source, live")
    blank = copy.deepcopy(toolrack.EMPTY_RECORD)
    blank["MultitoolData"] = {**empty_tool(), "Layout": {"Slots": 10}, "IsLarge": False}
    target = _rack_save(1, empty=blank)
    edit = clipboard.paste_multitool_rack(clip, target, upgrade=True, newer=False)
    assert "1 field added, 0 dropped" in edit.ask
    stored = toolrack.rack_of(_applied(target, edit)).records[1].tool
    assert stored[copies._key("IsLarge")] is False
    assert stored[copies._key("Name")] == "Spark"


def test_paste_with_the_racks_empty_place_chosen_holds_a_change(window):
    page = _page(window, "Hangar")
    page.choose(0)
    page.copy_selected()
    page = _page(window)
    assert {a.text: a for a in page.rack_actions()}[pages_multitools.PASTE].why == \
        pages_multitools.CHOOSE_RACK
    page.choose_drop()
    assert (page.drop_chosen, page.selected, page.stored) == (True, None, None)
    assert page.paste_check(window.clipboard.clip) == ""
    window._clip_check()
    assert window.clip_light == (clipboard.FITS, "")
    with testing.game_closed():
        page.rack_buttons[pages_multitools.PASTE].invoke()
    assert [c.what for c in window.held.changes] == [
        "copy 'Only' into the multi-tool rack, from Hangar, live"]
    page.read()
    assert [r.name for r in page.rack.records] == ["Old Faithful", "Relic", "Only"]
    assert len([e for e in page.entries if multitools.filled(e)]) == 3


def test_ctrl_v_with_a_stored_multitool_chosen_pastes_into_the_rack(window):
    page = _page(window)
    page.choose(0)
    page.copy_selected()
    page.choose_stored(1)
    with testing.game_closed():
        assert page.key_paste(_key(window)) == "break"
    assert window.held.changes[0].what == \
        "copy 'Blaster' into the multi-tool rack, from Armoury, live"


def test_the_clipboard_line_is_red_for_a_full_rack(window):
    page = _page(window)
    page.choose(0)
    page.copy_selected()
    page.rack = dataclasses.replace(page.rack, size=len(page.rack.records))
    page.choose_stored(0)
    assert page.paste_check(window.clipboard.clip) == "the rack storage is full"
    window._clip_check()
    assert window.clip_light == (clipboard.REFUSED, "the rack storage is full")
    said = []
    window.set_status = said.append
    page.key_paste(_key(window))
    assert said == ["Nothing pasted: the rack storage is full."]
    page.rack = dataclasses.replace(page.rack, size=0)
    assert page.paste_check(window.clipboard.clip) == "this save has no rack storage"


def test_an_npc_s_staff_does_not_go_into_the_rack():
    """Take out leaves one alone, so one put in could not come back out."""
    target = _rack_save(2)
    plain = tool("Staff", 3)
    plain["Resource"]["Filename"] = f"MODELS/{multitools.NPC_STAFF}.SCENE.MBIN"
    staff = testing.obfuscated(plain)                       # as a save holds it
    assert multitools.filled(staff)
    with pytest.raises(EditError, match="NPC's staff"):
        toolrack.put(target, staff)
