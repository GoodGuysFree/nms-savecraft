"""Several assets at once on the Assets page: grey out what can't go; Ctrl+C/V of several
assets. With several selected, the row's
menu lists only what works on several (export, the clipboard, copy, park, move, delete), each
greyed when one of them cannot, naming that one and why; a copy or a move asks for one save,
the saves that cannot take them all greyed with why; park and delete ask one question for all;
Ctrl+C puts them on the clipboard and Ctrl+V pastes them into the save of the row selected. One
selected still behaves as before. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import clipboard, config
from nms_savecraft.gui import actions, itemactions

from .test_copies import empty_ship, ship
from .test_gamedata import build_root
from .test_gui import applied, close, open_app, pump


def _tool(name, seed):
    return {"Name": name, "Resource": {"Filename": f"MODELS/T{seed}.SCENE.MBIN",
                                       "Seed": [True, f"0x{seed}"]},
            "Seed": [True, f"0x{seed}"], "Store": {"Slots": [], "ValidSlotIndices": [],
                                                    "Width": 3, "Height": 1}}


EMPTY_TOOL = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}


def _root(name, tools, ships):
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "PrimaryShip": 0, "ActiveMultioolIndex": 0,
        "Multitools": tools, "ShipOwnership": ships}}}


#: Alpha holds what is selected; Bravo has room for it; Crowded has no free multi-tool slot
#: and no empty ship slot; Delta has room for one multi-tool only.
SAVES = {1: ("Alpha", [_tool("Main tool", 1), _tool("Spare A", 2), _tool("Spare B", 3)],
             [ship("Swift"), ship("Hawk", seed=0x61), ship("Kite", seed=0x62), empty_ship()]),
         2: ("Bravo", [_tool("Main tool", 1), EMPTY_TOOL, EMPTY_TOOL],
             [ship("Home", seed=0x70), empty_ship()]),
         3: ("Crowded", [_tool("Main tool", 1), _tool("Other", 4), _tool("Third", 5)],
             [ship("Crow", seed=0x71)]),
         4: ("Delta", [_tool("Main tool", 1), EMPTY_TOOL],
             [ship("Dove", seed=0x72), empty_ship()])}


@pytest.fixture
def world(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    live = tmp_path / "st_76561198000000001"
    for slot, (name, tools, ships) in SAVES.items():
        testing.write_steam_save(live, slot, _root(name, tools, ships), name=name,
                                 saved_at=1_790_000_000 + slot)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    asked, told = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            yield SimpleNamespace(window=window, live=live, asked=asked, told=told)
        finally:
            close(window)


def _page(w):
    page = w.show("assets")
    page.refresh()
    return page


def _rows(page, *names, save="Alpha"):
    """The rows of ``names`` in the save ``save``, in that order."""
    out = []
    for name in names:
        out.append(next(i for i, c in page.rows.items() if c.asset.name == name
                        and c.save_name == save))
    return out


def _select(page, *names, save="Alpha"):
    rows = _rows(page, *names, save=save)
    page.tree.selection_set(rows)
    page.update_idletasks()
    return [page.rows[i] for i in rows]


def _labels(menu) -> dict[str, str]:
    return {menu.entrycget(i, "label"): menu.entrycget(i, "state")
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"}


def _choose(monkeypatch, pick: str, seen: list):
    """Every list to pick from answered with the entry naming ``pick``; what each offered, with
    why each is greyed, kept in ``seen``."""
    def choose(parent, app_, question, names, why=None, **_k):
        seen.append((question, list(names), list(why or [""] * len(names))))
        return next(i for i, n in enumerate(names) if pick in n)
    monkeypatch.setattr(actions, "choose", choose)


def _names(live, slot, kind):
    root = api.read_member(api.scan_save_dir(live).slots[slot].newest).root
    return sorted(a.name for a in api.assets_of(root) if a.kind == kind)


def _key(page):
    return SimpleNamespace(widget=page.tree, state=0)


# --- the menu ---------------------------------------------------------------------------------

def test_the_menu_of_several_lists_only_what_works_on_several(world):
    page = _page(world.window)
    rows = _rows(page, "Spare A", "Spare B")
    page.tree.selection_set(rows)
    labels = _labels(page.row_menu(rows[0], ""))
    mine = {label.split(": ")[0] for label in labels} - {"Import from a file..."}
    assert mine == {"Export the 2 selected to files...", "Copy the 2 selected to clipboard",
                    "Copy the 2 selected to another save...", "Park the 2 selected in storage",
                    "Move the 2 selected to another save...", "Delete the 2 selected...",
                    # a multi-tool's own
                    "Copy the 2 selected to the expedition",
                    "Set the class of the 2 selected..."}
    assert labels["Copy the 2 selected to the expedition: 'Spare A': "
                  + itemactions.NO_EXPEDITION] == "disabled"     # Alpha has none
    assert labels["Copy the 2 selected to another save..."] == "normal"
    assert labels["Move the 2 selected to another save..."] == "normal"
    assert labels["Copy the 2 selected to clipboard"] == "normal"
    # what one of them has not, named: a multi-tool is no ship to delete
    assert labels["Delete the 2 selected...: 'Spare A': only a ship or a corvette is "
                  "deleted"] == "disabled"
    assert set(page.tree.selection()) == set(rows)          # the selection stays


def test_one_that_cannot_greys_the_action_naming_it_and_why(world):
    page = _page(world.window)
    chosen = _select(page, "Spare A", "Main tool")
    whys = {a.text: a.why for g in page._many_actions(chosen) for a in g}
    # the one in use stays, as its own card says
    assert whys["Move the 2 selected to another save..."] == \
        "'Main tool': the multi-tool in use stays"
    # parked in the vault's storage: the one in use stays, as its own card says
    assert whys["Park the 2 selected in storage"] == "'Main tool': the multi-tool in use stays"
    assert whys["Copy the 2 selected to another save..."] == ""      # copied, in use or not


def test_a_ship_that_is_flown_greys_delete_naming_it(world):
    page = _page(world.window)
    chosen = _select(page, "Hawk", "Swift")
    whys = {a.text: a.why for g in page._many_actions(chosen) for a in g}
    assert whys["Delete the 2 selected..."] == f"'Swift': {itemactions.IN_USE}"
    chosen = _select(page, "Hawk", "Kite")
    whys = {a.text: a.why for g in page._many_actions(chosen) for a in g}
    assert whys["Delete the 2 selected..."] == ""


# --- copy and move: one save for all ----------------------------------------------------------

def test_a_save_that_cannot_take_them_all_is_greyed_naming_which(world, monkeypatch):
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A", "Spare B")
    seen = []
    _choose(monkeypatch, "Bravo", seen)
    assert actions.copy_many(w, chosen) == 2
    ((question, names, whys),) = seen
    assert question == "Copy the 2 selected into which save?"
    offered = dict(zip(names, whys))
    crowded = next(n for n in names if "Crowded" in n)
    assert offered[crowded] == "'Spare A': it has no free multi-tool slot"
    assert offered[next(n for n in names if "Bravo" in n)] == ""
    assert not any("Alpha" in n for n in names)            # their own save's game: left out
    assert len(w.held.changes) == 2                        # one held change for each asset
    applied(w)
    assert _names(world.live, 2, "multitool") == ["Main tool", "Spare A", "Spare B"]
    assert _names(world.live, 1, "multitool") == ["Main tool", "Spare A", "Spare B"]


def test_several_move_to_one_save_the_others_greyed_with_why(world, monkeypatch):
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A", "Spare B")
    seen = []
    _choose(monkeypatch, "Bravo", seen)
    assert actions.move_many(w, chosen) == 2
    ((question, names, whys),) = seen
    assert question == "Move the 2 selected into which save?"
    offered = dict(zip(names, whys))
    assert offered[next(n for n in names if "Crowded" in n)] == \
        "'Spare A': it has no free multi-tool slot"
    applied(w)
    assert _names(world.live, 1, "multitool") == ["Main tool"]
    assert _names(world.live, 2, "multitool") == ["Main tool", "Spare A", "Spare B"]


# --- park and delete: one question for all ----------------------------------------------------

def test_park_several_asks_once_for_all(world, monkeypatch):
    """One question for all, its notes kept with each (storage kept in the vault)."""
    w = world.window
    asked = []
    monkeypatch.setattr(actions.messagebox, "asknotes",
                        lambda title, prompt, **k: asked.append(prompt) or "spares")
    page = _page(w)
    chosen = _select(page, "Spare A", "Spare B")
    assert actions.park_many(w, chosen) == 2
    assert len(asked) == 1 and asked[0].startswith("The 2 selected leave their saves"), asked
    assert len(w.held.changes) == 2
    from nms_savecraft import storage
    assert [p.details["notes"] for p in storage.parks(w.held.changes)] == ["spares", "spares"]


def test_park_several_does_nothing_when_the_question_is_cancelled(world, monkeypatch):
    w = world.window
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: None)
    page = _page(w)
    assert actions.park_many(w, _select(page, "Spare A", "Spare B")) == 0
    assert not w.held


def test_delete_several_ships_asks_once_and_deletes_each(world):
    w = world.window
    page = _page(w)
    chosen = _select(page, "Hawk", "Kite")
    assert actions.delete_many(w, chosen) == 2
    assert len(world.asked) == 1 and world.asked[0].startswith("Delete the 2 selected"), \
        world.asked
    assert len(w.held.changes) == 2
    applied(w)
    assert _names(world.live, 1, "ship") == ["Swift"]


def test_delete_several_answered_no_deletes_nothing(world, monkeypatch):
    w = world.window
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: False)
    page = _page(w)
    assert actions.delete_many(w, _select(page, "Hawk", "Kite")) == 0
    assert not w.held


# --- export -----------------------------------------------------------------------------------

def test_export_is_greyed_naming_one_that_goes_to_no_file(world):
    from dataclasses import replace
    page = _page(world.window)
    spare = _select(page, "Spare A")[0]
    location = replace(spare, asset=replace(spare.asset, kind="location", model="Spacestation",
                                            name="Dock", current=None))
    whys = {a.text: a.why for g in page._many_actions([spare, location]) for a in g}
    assert whys["Export the 2 selected to files..."] == \
        "'Dock': a saved location does not go to a file"
    spares = _select(page, "Spare A", "Spare B")
    whys = {a.text: a.why for g in page._many_actions(spares) for a in g}
    assert whys["Export the 2 selected to files..."] == ""


# --- Ctrl+C and Ctrl+V ------------------------------------------------------------------------

def test_ctrl_c_puts_several_on_the_clipboard_and_ctrl_v_pastes_them_into_the_save_selected(
        world, monkeypatch):
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A", "Spare B")
    assert page.key_copy(_key(page)) == "break"
    clip = w.clipboard.clip
    assert clip.kind == clipboard.ASSETS and list(clip.payload) == chosen
    assert w.clipboard.describe().startswith("Clipboard: assets: 'Spare A', 'Spare B', from ")
    monkeypatch.setattr(actions, "choose", lambda *a, **k: pytest.fail("asked which save"))
    _select(page, "Home", save="Bravo")                    # a row of the save to paste into
    assert page.key_paste(_key(page)) == "break"
    assert len(w.held.changes) == 2, world.told
    assert "2 of the 2 pasted into" in w.status_text.get()
    applied(w)
    assert _names(world.live, 2, "multitool") == ["Main tool", "Spare A", "Spare B"]


def test_ctrl_v_into_a_save_that_cannot_take_them_all_pastes_nothing_and_says_which(world):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    _select(page, "Crow", save="Crowded")
    page.key_paste(_key(page))
    assert not w.held
    assert world.told and "'Spare A': it has no free multi-tool slot" in world.told[-1]


def test_ctrl_v_into_the_save_they_are_in_pastes_nothing(world):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    page.key_paste(_key(page))                             # the rows copied still selected
    assert not w.held
    assert "'Spare A' is in it already" in world.told[-1]


def test_ctrl_v_with_no_save_selected_asks_which(world, monkeypatch):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    page.tree.selection_remove(*page.tree.selection())
    seen = []
    _choose(monkeypatch, "Bravo", seen)
    page.key_paste(_key(page))
    assert seen[0][0] == "Paste the 2 on the clipboard into which save?"
    assert len(w.held.changes) == 2


def test_ctrl_v_while_the_game_runs_pastes_nothing(world, monkeypatch):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    monkeypatch.setattr(w, "_running", True)
    assert w.read_only
    _select(page, "Home", save="Bravo")
    page.key_paste(_key(page))
    assert not w.held and "Close No Man's Sky" in w.status_text.get()


def test_ctrl_c_of_one_that_cannot_be_copied_says_which_and_copies_nothing(world):
    from dataclasses import replace
    w = world.window
    page = _page(w)
    spare = _select(page, "Spare A")[0]
    beacon = replace(spare, asset=replace(spare.asset, kind="beacon", name="Beacon",
                                          current=None))
    assert page.copy_to_clipboard([spare, beacon]) is None
    assert w.clipboard.clip is None
    assert "Not copied: 'Beacon': a save beacon is not copied to another save" in \
        w.status_text.get()


# --- one selected: as before ------------------------------------------------------------------

def test_ctrl_c_of_one_ship_is_its_card_s_copy_to_clipboard_and_ctrl_v_pastes_it(world):
    w = world.window
    page = _page(w)
    (hawk,) = _select(page, "Hawk")
    assert page.key_copy(_key(page)) == "break"
    clip = w.clipboard.clip
    alone = itemactions.copy_to_clipboard(w, hawk)              # the card's own, as before
    assert (clip.kind, clip.label, clip.source, clip.payload) == (
        alone.kind, alone.label, alone.source, alone.payload) and clip.kind == "ship"
    _select(page, "Home", save="Bravo")
    page.key_paste(_key(page))
    assert len(w.held.changes) == 1, world.told
    applied(w)
    assert _names(world.live, 2, "ship") == ["Hawk", "Home"]


def test_one_selected_keeps_its_own_menu(world):
    page = _page(world.window)
    (spare,) = _select(page, "Spare A")
    row = _rows(page, "Spare A")[0]
    labels = _labels(page.row_menu(row, ""))
    assert not any("selected" in label for label in labels)
    expected = {a.label for g in page.actions_of(spare) for a in g}
    assert expected <= set(labels)


def test_ship_slots_points_a_clip_of_assets_to_the_assets_page(world):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    slots = w.show("shipslots")
    w.update_idletasks()
    slots.key_paste(SimpleNamespace(widget=slots, state=0))
    assert "paste them on the Assets page" in w.status_text.get()


def test_a_clip_of_assets_names_them_and_their_saves():
    one = SimpleNamespace(place="P1")
    two = SimpleNamespace(place="P2")
    clip = clipboard.assets_clip([one, two, one, two], ["A", "B", "C", "D"],
                                 ["Alpha", "Bravo", "Alpha", "Bravo"])
    assert clipboard.describe(clip) == "assets: 'A', 'B', 'C' and 1 more, from Alpha, Bravo"
    assert clip.place is None
    assert clipboard.assets_clip([one], ["A"], ["Alpha"]).place == "P1"


# --- room for them all, one platform, a ship's paste greyed ----------------------------------

def _delta(w):
    return next(s.place for s in w.snapshot.live.saves if s.place.slot == 4)


def test_a_save_with_room_for_fewer_than_all_refuses_them_all_in_one_message(world,
                                                                             monkeypatch):
    """Its read says one more fits, so the list does not grey it; picked, it is counted as held
    now, and nothing goes: one message names the one that does not fit."""
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A", "Spare B")
    seen = []
    _choose(monkeypatch, "Delta", seen)
    assert actions.copy_many(w, chosen) == 0
    assert dict(zip(seen[0][1], seen[0][2]))[next(n for n in seen[0][1] if "Delta" in n)] == ""
    assert not w.held
    assert len(world.told) == 1, world.told
    assert world.told[0].startswith("Nothing was copied: Delta")
    assert "has room for 1 more multi-tool slot, so 'Spare B' does not fit" in world.told[0]
    seen.clear()
    assert actions.move_many(w, chosen) == 0
    assert not w.held and len(world.told) == 2 and world.told[1].startswith("Nothing was moved")


def test_ctrl_v_into_a_save_with_room_for_fewer_pastes_nothing(world):
    w = world.window
    page = _page(w)
    _select(page, "Spare A", "Spare B")
    page.key_copy(_key(page))
    _select(page, "Dove", save="Delta")
    page.key_paste(_key(page))
    assert not w.held
    assert world.told == [world.told[0]] and world.told[0].startswith("Nothing was pasted")
    assert "'Spare B' does not fit" in world.told[0]


def _xbox(c):
    """``c`` as if it were in an Xbox save."""
    from dataclasses import replace
    from pathlib import Path

    from nms_savecraft.saveindex import Place
    return replace(c, place=Place(Path("wgs"), "xbox", 1, "A"))


def test_delete_and_park_of_saves_of_two_platforms_are_greyed_and_refused_once(world):
    w = world.window
    page = _page(w)
    hawk, kite = _select(page, "Hawk", "Kite")
    chosen = [hawk, _xbox(kite)]
    whys = {a.text: a.why for g in page._many_actions(chosen) for a in g}
    assert whys["Delete the 2 selected..."] == "'Hawk' and 'Kite': one platform at a time"
    assert whys["Park the 2 selected in storage"] == "'Hawk' and 'Kite': one platform at a time"
    assert whys["Move the 2 selected to another save..."] == \
        f"'Hawk' and 'Kite': {actions.MOVE_PLATFORM}"
    assert actions.delete_many(w, chosen) == 0
    assert world.asked == [] and world.told == [actions.MIXED_PLATFORMS] and not w.held
    assert actions.park_many(w, chosen) == 0
    assert world.told == [actions.MIXED_PLATFORMS] * 2 and not w.held


def test_a_ship_s_paste_greys_a_save_with_no_empty_ship_slot(world, monkeypatch):
    w = world.window
    page = _page(w)
    _select(page, "Hawk")
    page.key_copy(_key(page))
    assert w.clipboard.clip.kind == "ship"
    page.tree.selection_remove(*page.tree.selection())
    seen = []
    _choose(monkeypatch, "Bravo", seen)
    page.key_paste(_key(page))
    offered = dict(zip(seen[0][1], seen[0][2]))
    assert offered[next(n for n in offered if "Crowded" in n)] == "it has no free ship slot"
    assert offered[next(n for n in offered if "Bravo" in n)] == ""
    assert len(w.held.changes) == 1
    assert pump(w, lambda: not w.stale and not w.working)  # read again after the change
    _select(_page(w), "Crow", save="Crowded")               # selected: refused, said once
    page.key_paste(_key(page))
    assert len(w.held.changes) == 1
    assert world.told[-1].startswith("Nothing was pasted into Crowded")
    assert world.told[-1].endswith("it has no free ship slot.")


def test_a_ship_s_paste_greys_the_main_game_of_a_save_with_only_an_expedition():
    from pathlib import Path

    from nms_savecraft.saveindex import Place
    only = Place(Path("st_1"), "steam", 1, "A")
    both = Place(Path("st_1"), "steam", 2, "A")
    saves = [SimpleNamespace(place=only, facts=SimpleNamespace(
                 galaxy={"expedition": 0}, room={"expedition": {"ship": True}})),
             SimpleNamespace(place=both, facts=SimpleNamespace(
                 galaxy={"base": 0, "expedition": 0},
                 room={"base": {"ship": True}, "expedition": {"ship": False}}))]
    why = itemactions.ship_target_why(SimpleNamespace(
        snapshot=SimpleNamespace(live=SimpleNamespace(saves=saves))))
    assert why(only, "base") == itemactions.NO_MAIN_GAME
    assert why(only, "expedition") == ""
    assert why(both, "base") == ""
    assert why(both, "expedition") == "it has no free ship slot"


def test_room_is_counted_as_a_copy_finds_its_places():
    from nms_savecraft import copies

    def pilot(name):
        return {"NPCResource": {"Filename": f"MODELS/{name}.SCENE.MBIN" if name else ""}}

    psd = {"Multitools": [_tool("A", 1), EMPTY_TOOL, EMPTY_TOOL],
           "ShipOwnership": [ship("S"), empty_ship()],
           # an empty pilot slot unlocked, one locked (unlocked for it), one held, one unknown
           "SquadronPilots": [pilot(""), pilot(""), pilot("P"), pilot("")],
           "SquadronUnlockedPilotSlots": [True, False, True],
           "Pets": [{"CreatureID": "^CAT"}, {"CreatureID": ""}, {"CreatureID": "^"}],
           "UnlockedPetSlots": [True, True, False]}
    root = json.loads(api.dumps_named({"BaseContext": {"PlayerStateData": psd}}))
    assert copies.room_count(root, "base", "multitool") == 2
    assert copies.room_count(root, "base", "ship") == 1
    assert copies.room_count(root, "base", "corvette") == 1
    assert copies.room_count(root, "base", "pilot") == 2
    assert copies.room_count(root, "base", "companion") == 2


# --- pasted into several saves from the Saves page ----------------------------------------------

def test_assets_on_the_clipboard_go_into_every_save_selected_on_the_saves_page(world):
    """Ctrl+V on the Saves page with several saves selected: the assets copied on the Assets
    page into each, one held change an asset; a save without room for them is left out and
    named."""
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A")
    assert page.copy_to_clipboard(chosen) is not None
    saves = w.show("saves")
    saves.tree.selection_set([i for i, r in saves.rows.items()
                              if r.name in ("Bravo", "Crowded", "Delta")])
    saves._buttons()
    assert saves.clip_paste_btn.instate(["disabled"])        # the title and banner's button
    assert saves.paste_check(w.clipboard.clip) == ""
    n = saves.paste_clip()
    assert n == 2, (world.told, world.asked, w.status_text.get() if hasattr(w, "status_text") else "", [c.what for c in w.held.changes])
    assert len(w.held.changes) == 2
    assert any("Crowded" in t and "Left out" in t for t in world.told)
    applied(w)
    names = {n: sorted(a.name for a in api.assets_of(api.read_member(
        api.scan_save_dir(world.live).slots[n].newest).root) if a.kind == "multitool")
        for n in (2, 3, 4)}
    assert names == {2: ["Main tool", "Spare A"], 3: ["Main tool", "Other", "Third"],
                     4: ["Main tool", "Spare A"]}


def test_the_status_counts_only_the_saves_that_took_the_paste(world, monkeypatch):
    """Review 2 C1: a save copy_many refuses on its own (no room for all) is not counted."""
    from nms_savecraft.gui import actions
    w = world.window
    page = _page(w)
    chosen = _select(page, "Spare A")
    places = [s.place for s in w.snapshot.live.saves][:2]
    took = iter([1, 0])
    monkeypatch.setattr(actions, "copy_many", lambda *a, **k: next(took))
    monkeypatch.setattr(actions, "several_why", lambda *a, **k: (lambda *x: ""))
    monkeypatch.setattr(actions, "target_why", lambda *a, **k: "")
    said: list = []
    monkeypatch.setattr(w, "set_status", lambda text: said.append(text))
    assert actions.paste_many_saves(w, chosen, places) == 1
    assert said[-1].startswith("1 pasted into 1 save ")
