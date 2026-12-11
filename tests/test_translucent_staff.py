"""A translucent Voltaic Staff (a "Make translucent" action with a note in its question that
it is untested in game): the staff's DescriptorGroups become the three hologram parts, one per
set, never an empty list; greyed with why for any other multi-tool and for one that is
translucent already. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import multitools
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, itemactions

from .test_copies import empty_tool, tool
from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root

ATLAS = "MODELS/COMMON/WEAPONS/MULTITOOL/STAFFMULTITOOLATLAS.SCENE.MBIN"
PARTS = ["^STAFF_HEAD_3", "^STAFF_CORE_2", "^STAFF_POLE_5"]


def _staff(name, seed, model=multitools.VOLTAIC, groups=PARTS):
    t = tool(name, seed)
    t["Resource"]["Filename"] = model
    t["CustomisationData"] = {"DescriptorGroups": list(groups), "Colours": [seed]}
    return t


def _psd(active=0):
    tools = [_staff("Volt", 1), tool("Blaster", 2), _staff("Sceptre", 3, model=ATLAS),
             empty_tool(), empty_tool(), empty_tool()]
    return {"ActiveMultioolIndex": active, "PrimaryShip": 0, "ShipOwnership": [],
            "ShipUsesLegacyColours": [], "Multitools": tools,
            "CharacterCustomisationData": [{"CustomData": "suit"}, {"CustomData": "ship"},
                                           {"CustomData": tools[active].get(
                                               "CustomisationData", {"Colours": []})}]}


def _root(active=0):
    return testing.obfuscated({"CommonStateData": {"SaveName": "Staves"},
                               "BaseContext": {"PlayerStateData": _psd(active)}})


def _asset(root, index):
    return next(a for a in api.assets_of(root) if a.kind == "multitool" and a.index == index)


def _made(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), edit.changes))


def _tools(root):
    return api.items(api.get(root, "BaseContext", "PlayerStateData"), "Multitools")


def test_a_voltaic_staff_gets_the_three_hologram_parts_and_nothing_else():
    root = _root(active=1)
    edit = multitools.make_translucent(root, _asset(root, 0))
    after = _made(root, edit)
    staff = _tools(after)[0]
    assert api.get(staff, "CustomisationData", "DescriptorGroups") == list(multitools.HOLOGRAM)
    assert api.get(staff, "CustomisationData", "Colours") == [1]        # its paint stays
    assert multitools.translucent(staff)
    assert len(edit.changes) == 1                       # not the one in use: no copy of its look
    assert "translucent" in edit.what and "'Volt'" in edit.what
    assert "Untested in game" in edit.ask               # the question says so
    assert _tools(after)[1] == _tools(root)[1]          # the others untouched


def test_the_staff_in_use_takes_its_look_s_copy_along():
    root = _root(active=0)
    edit = multitools.make_translucent(root, _asset(root, 0))
    after = _made(root, edit)
    psd = api.get(after, "BaseContext", "PlayerStateData")
    mirror = api.items(psd, "CharacterCustomisationData")[2]
    assert api.get(mirror, "CustomData", "DescriptorGroups") == list(multitools.HOLOGRAM)
    assert api.get(api.items(psd, "CharacterCustomisationData")[0], "CustomData") == "suit"


@pytest.mark.parametrize("index", [1, 2])               # a rifle, an Atlas Sceptre
def test_only_a_voltaic_staff_is_made_translucent(index):
    root = _root()
    with pytest.raises(EditError, match="Voltaic Staff"):
        multitools.make_translucent(root, _asset(root, index))


def test_a_staff_translucent_already_is_said_so():
    root = _root()
    once = _made(root, multitools.make_translucent(root, _asset(root, 0)))
    with pytest.raises(EditError, match="translucent already"):
        multitools.make_translucent(once, _asset(once, 0))


def test_the_menu_greys_it_by_what_the_multi_tool_is():
    assert itemactions._translucent_why(_asset(_root(), 0)) == ""
    assert itemactions._translucent_why(_asset(_root(), 1)) == itemactions.NOT_VOLTAIC
    assert itemactions._translucent_why(_asset(_root(), 2)) == itemactions.NOT_VOLTAIC


# --- on the Multi-tools page -------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    named = {"CommonStateData": {"SaveName": "Staves"},
             "BaseContext": {"PlayerStateData": _psd(active=1)}}
    testing.write_steam_save(live, 1, named, name="Staves", saved_at=1_790_000_000)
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


def _page(window):
    page = window.show("multitools")
    page.save_box.current(0)
    page._picked()
    pump(window, lambda: page.root is not None)
    return page


def _entry(page, slot):
    return next((label, cmd, on) for label, cmd, on in page.menu_entries(slot)
                if label.startswith(itemactions.TRANSLUCENT))


def test_the_page_offers_it_on_a_staff_and_greys_it_elsewhere(window, monkeypatch):
    page = _page(window)
    label, _cmd, on = _entry(page, 1)
    assert not on and label.endswith(itemactions.NOT_VOLTAIC)
    label, _cmd, on = _entry(page, 2)                   # the Atlas Sceptre has no such parts
    assert not on and label.endswith(itemactions.NOT_VOLTAIC)
    assert itemactions.TRANSLUCENT in [b.cget("text") for b in page.bar_buttons]
    _label, cmd, on = _entry(page, 0)
    assert on
    asked = []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda _t, text, **k: asked.append(text) or True)
    with testing.game_closed():
        cmd()
    assert asked and "Untested in game" in asked[0]
    assert window.held.changes[0].what == "make the multi-tool 'Volt' translucent"
    page.read()                                         # as on_held does while the page shows
    label, _cmd, on = _entry(page, 0)
    assert not on and label.endswith(itemactions.TRANSLUCENT_ALREADY)


def test_no_to_the_question_holds_nothing(window, monkeypatch):
    page = _page(window)
    page.choose(0)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *_a, **_k: False)
    with testing.game_closed():
        page._bar(itemactions.TRANSLUCENT)
    assert not window.held.changes


def test_an_unnamed_staff_is_said_by_its_place():
    """Once the window named it, "the multi-tool #2" read "'Gleaming Staff' #2";
    an unnamed one is "multi-tool #N", as making a tool the one in use says it."""
    psd = _psd(active=1)
    psd["Multitools"][0]["Name"] = ""
    root = testing.obfuscated({"CommonStateData": {"SaveName": "Staves"},
                               "BaseContext": {"PlayerStateData": psd}})
    edit = multitools.make_translucent(root, _asset(root, 0))
    assert edit.what == "make multi-tool #1 translucent"
