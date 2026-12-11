"""A save's multi-tools stay as the game reads them after every change Savecraft holds: the
others shift to fill a gap (this matches the game's own behaviour).

The game counts its multi-tools from the first entry while each one loads and holds at least one
item in its Store, and its next save keeps only those. A tool whose Store a change empties, in
the middle of the list, would take every tool after it with it. So the tools after it move down
a place, the one in use with them, and it goes after them (the game drops it: asked first). The
tool in use is never left empty: refused. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import edits, held, multitools, writer
from nms_savecraft.saveindex import Place

from .test_copies import empty_tool, tool
from .test_multitool_gap import names

BASE = ("BaseContext", "PlayerStateData")


def psd(tools, active=0):
    """A player state as a save keeps it (its keys hashed)."""
    return testing.obfuscated({"ActiveMultioolIndex": active, "Multitools": tools})


def emptied(name, seed):
    """A multi-tool whose Store holds nothing any more."""
    t = tool(name, seed)
    t["Store"] = dict(t["Store"], Slots=[])
    return t


def order(kept):
    return [api.get(t, "Name") or "-" for t in kept.tools]


def test_a_tool_emptied_in_the_middle_goes_after_the_others():
    before = psd([tool("A", 1), tool("B", 2), tool("C", 3), tool("D", 4), empty_tool()], active=2)
    after = psd([tool("A", 1), emptied("B", 2), tool("C", 3), tool("D", 4), empty_tool()], active=2)
    kept = multitools.keep_together(after, before)
    assert order(kept) == ["A", "C", "D", "B", "-"]
    assert kept.active == 1                         # C, the one in use, followed
    assert kept.dropped == ("B",)                   # the game drops it: asked first
    assert kept.dropped_at == (1,)                  # where it was in the list made
    assert kept.moves == {1: 3, 2: 1, 3: 2}         # each tool that moved: from, to


def test_tools_already_together_are_left_as_they_are():
    tools = [tool("A", 1), tool("B", 2), empty_tool(), empty_tool()]
    assert multitools.keep_together(psd(tools), psd(tools)) is None


def test_the_last_tool_emptied_stays_but_is_said_to_be_dropped():
    before = psd([tool("A", 1), tool("B", 2), empty_tool()])
    after = psd([tool("A", 1), emptied("B", 2), empty_tool()])
    kept = multitools.keep_together(after, before)
    assert order(kept) == ["A", "B", "-"] and kept.active is None
    assert kept.dropped == ("B",)


def test_an_empty_entry_before_filled_ones_closes_up():
    tools = [tool("A", 1), empty_tool(), tool("C", 3), empty_tool()]
    kept = multitools.keep_together(psd(tools, active=2), psd(tools, active=2))
    assert order(kept) == ["A", "C", "-", "-"] and kept.active == 1 and kept.dropped == ()


def test_the_tool_in_use_is_never_left_with_an_empty_store():
    before = psd([tool("A", 1), tool("B", 2), tool("C", 3)], active=1)
    after = psd([tool("A", 1), emptied("B", 2), tool("C", 3)], active=1)
    with pytest.raises(edits.EditError, match="in use"):
        multitools.keep_together(after, before)


def test_a_tool_dropped_before_the_change_is_not_asked_about_again():
    before = psd([tool("A", 1), emptied("B", 2), tool("C", 3)])
    kept = multitools.keep_together(before, before)
    assert order(kept) == ["A", "C", "B"] and kept.dropped == ()


def test_a_tool_the_game_does_not_load_counts_as_a_gap():
    """No valid seed, no filename, or an NPC's staff: the loader skips it."""
    npc = tool("Npc", 5)
    npc["Resource"] = dict(npc["Resource"], Filename="MODELS/X/STAFFNPCMULTITOOL.SCENE.MBIN")
    bad_seed = tool("Unseeded", 6)
    bad_seed["Seed"] = [False, "0x6"]
    tools = [npc, tool("A", 1), bad_seed, tool("B", 2)]
    kept = multitools.keep_together(psd(tools, active=1), psd(tools, active=1))
    assert order(kept) == ["A", "B", "Npc", "Unseeded"] and kept.active == 0


# --- through a held change ---------------------------------------------------------------

def _save():
    root = {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "PrimaryShip": 0, "ShipOwnership": [], "ShipUsesLegacyColours": [],
        "ActiveMultioolIndex": 2,
        "Multitools": [tool("A", 1), tool("B", 2), tool("C", 3), tool("D", 4), empty_tool(),
                       empty_tool()]}}}
    return root


@pytest.fixture
def one(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save(), name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield Place(live, "steam", 1, "A")


def _empty_store_of(index):
    return lambda root: edits.Edit(f"empty tool {index}", (api.Replace(
        BASE + ("Multitools", index, "Store", "Slots"), b"[]"),))


def test_a_change_that_empties_a_tool_in_the_middle_keeps_the_others(one):
    store = held.Held()
    edit, made = writer.make_held(store, one, _empty_store_of(1))
    assert names(made.roots[one]) == (["A", "C", "D", "B", "-", "-"], 1)
    # the window asks before it is held, naming each as it shows it (it has the game data)
    assert [(p, a.name) for p, a, _names in edit.drops] == [(one, "B")]
    assert set(edit.moved) == {(one, "base", 1, 3), (one, "base", 2, 1), (one, "base", 3, 2)}
    store.hold(made)
    root = api.parse_text(store.text(one))
    assert names(root) == (["A", "C", "D", "B", "-", "-"], 1)


def test_a_change_that_leaves_the_tools_together_asks_nothing(one):
    store = held.Held()
    edit, made = writer.make_held(store, one, lambda root: edits.Edit("units", (
        api.Replace(BASE + ("Units",), b"7"),)))
    assert edit.ask == "" and edit.drops == () and edit.moved == ()
    assert names(made.roots[one]) == (["A", "B", "C", "D", "-", "-"], 2)


def test_a_change_that_empties_the_tool_in_use_is_refused(one):
    store = held.Held()
    with pytest.raises(edits.EditError, match="in use"):
        writer.make_held(store, one, _empty_store_of(2))


# --- in the window ---------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gui import build_root, close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    root = _save()
    root["BaseContext"]["PlayerStateData"]["Multitools"][1]["Name"] = ""     # unnamed, as real
    testing.write_steam_save(live, 1, root, name="Main", saved_at=1_790_000_000)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    with testing.game_closed():
        try:
            win = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "data"))),
                           folders=[live], cache_dir=tmp_path / "cache", history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None and not win._loading)
        try:
            yield win, asked, Place(live, "steam", 1, "A")
        finally:
            close(win)


def _emptied_in_the_window(win, place):
    from .test_gui import pump
    win.open_inventory(place, "base", "multitool", 1, "Store")
    page = win.pages["inventories"]
    assert page.container.index == 1
    page._edit(_empty_store_of(1), place)
    assert pump(win, lambda: not win._loading and not win.stale)
    return page


def test_the_question_names_the_tool_as_the_window_shows_it(window, monkeypatch):
    """It used to ask about "a multi-tool with no name" (Quilmora's Loop Clarifier,
    the name the game made up for it, shown everywhere else)."""
    from nms_savecraft import present
    win, asked, place = window
    real = present.version_name
    monkeypatch.setattr(present, "version_name", lambda asset, names, data: (
        "Quilmora's Loop Clarifier" if asset.kind == "multitool" and asset.index == 1
        else real(asset, names, data)))
    _emptied_in_the_window(win, place)
    question = next(q for q in asked if "Store" in q)
    assert "Quilmora's Loop Clarifier" in question and "no name" not in question


def test_the_inventories_page_follows_the_tool_it_shows_when_it_moves(window):
    """After the change the page used to switch to the Heavy Ozniyk MT, the one that
    moved into the emptied one's place in the list."""
    win, _asked, place = window
    page = _emptied_in_the_window(win, place)
    assert (page.container.owner, page.container.index) == ("multitool", 3)
    assert page.container.slots == ()               # the one emptied, now after the others
