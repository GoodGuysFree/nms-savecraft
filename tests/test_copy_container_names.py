"""Copy container names from another save, asking with a list. On the Inventories page,
a storage container's right-click menu has Copy container names...: the containers here with no
name get the other save's names, container by number, colours and all; those with a name of
their own are listed in a question: Yes gives them the other save's names too, No keeps theirs.
A name the game's naming box would not take (the rules of Rename container...) is left
out. One change; the other save is only read. Made-up saves."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import inventory_edits as ie
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions

from .test_gui import applied, close, open_app, pump
from .test_play_unlocks import data_root

COPY = "Copy container names..."


def _chest(name):
    return {"Name": name, "Slots": [], "Width": 5, "Height": 1,
            "ValidSlotIndices": [{"X": x, "Y": 0} for x in range(5)]}


def _psd(**names):
    """A player state with the containers ``names`` gives: Chest<N>Inventory=name."""
    psd = {"UniverseAddress": {"RealityIndex": 0}, "Inventory": _chest("")}
    psd.update({field: _chest(name) for field, name in names.items()})
    return psd


def _here():
    return {"CommonStateData": {"SaveName": "Main"}, "BaseContext": {"PlayerStateData": _psd(
        Chest1Inventory="BLD_STORAGE_NAME", Chest2Inventory="Miscellaneous",
        Chest3Inventory="", Chest4Inventory="<RED>REDS</>")}}


def _there():
    return {"CommonStateData": {"SaveName": "Second"}, "ActiveContext": "Main",
            "BaseContext": {"PlayerStateData": _psd(
                Chest1Inventory="<GREEN>Ores</>", Chest2Inventory="Fuel",
                Chest3Inventory="BLD_STORAGE_NAME", Chest4Inventory="<RED>REDS<>",
                Chest5Inventory="Extra")},
            "ExpeditionContext": {"PlayerStateData": _psd(Chest1Inventory="Trip")}}


def _root(save: dict) -> dict:
    """A root as a save holds it: the game's field keys (api.get looks them up so)."""
    return json.loads(api.dumps_named(save))


def _names(root, context="base") -> dict:
    return {n: raw for n, (_inv, raw) in ie.chests_of(root, context).items()}


# --- what is copied ---------------------------------------------------------------------------

def test_the_containers_with_no_name_get_the_other_save_s_and_named_ones_are_listed():
    plan = ie.chest_names_to_copy(_root(_there()), "base", _root(_here()), "base")
    assert plan.fill == ((0, "<GREEN>Ores</>"),)                  # colours and all
    assert plan.change == ((1, "Miscellaneous", "Fuel"),)
    # container 2 has no name there; 3 is the same (a colour closed either way); 4 is not here
    assert plan.refused == ()


def _written(edit) -> dict:
    """Each container's name ``edit`` writes, by the game's number."""
    return {int(c.where[-2].removeprefix("Chest").removesuffix("Inventory")) - 1:
            json.loads(c.raw) for c in edit.changes}


@pytest.mark.parametrize("overwrite, want", [
    (False, {0: "<GREEN>Ores</>"}),                               # No: their own names kept
    (True, {0: "<GREEN>Ores</>", 1: "Fuel"}),                     # Yes: the other save's too
])
def test_one_change_names_them(overwrite, want):
    edit = ie.copy_chest_names(_root(_there()), "base", _root(_here()), "base",
                               overwrite=overwrite, name="Second")
    assert _written(edit) == want
    n = len(want)
    assert edit.what == f"copy {n} container name{'s' if n != 1 else ''} from 'Second'"


def test_the_expedition_s_names_go_into_the_expedition_only():
    root = _root(_there())
    edit = ie.copy_chest_names(root, "base", root, "expedition", overwrite=True)
    assert _written(edit) == {0: "<GREEN>Ores</>"}
    assert {c.where[:2] for c in edit.changes} == {("ExpeditionContext", "PlayerStateData")}
    assert "into the expedition" in edit.what


@pytest.mark.parametrize("name, why", [
    ("<RED>" + "x" * 40 + "<>", "longer than 42"),
    ("a\tb", "control character"),
    ("a<b", "< or >"),
    ("a>b", "< or >"),
])
def test_a_name_the_game_would_not_take_is_left_out(name, why):
    there = _root({"BaseContext": {"PlayerStateData": _psd(Chest1Inventory=name,
                                                           Chest2Inventory="Fuel")}})
    plan = ie.chest_names_to_copy(there, "base", _root(_here()), "base")
    assert [n for n, _w in plan.refused] == [0] and why in plan.refused[0][1]
    assert plan.change == ((1, "Miscellaneous", "Fuel"),)


def test_a_name_with_its_colours_is_taken():
    assert ie.chest_name_refused("<RED>RE<><GREEN>DS</>") == ""
    assert ie.chest_name_refused("<RED>" + "x" * 35 + "<>") == ""          # 42 in all


def test_nothing_to_copy_is_refused():
    there = _root({"BaseContext": {"PlayerStateData": _psd(Chest2Inventory="Fuel")}})
    with pytest.raises(EditError, match="no container name to copy"):
        ie.copy_chest_names(there, "base", _root(_here()), "base", overwrite=False)


# --- on the Inventories page --------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _here(), name="Main", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _there(), name="Second", saved_at=1_790_000_100)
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


def _place(win, slot):
    return next(s.place for s in win.snapshot.live.saves if s.place.slot == slot)


def _page(win, slot=1, context="base"):
    page = win.show("inventories")
    win.open_inventory(_place(win, slot), context, "storage", None, "Chest2Inventory", 0, 0)
    return page


def _chest_of(page, field="Chest2Inventory"):
    return next(i for i in page.inventories if i.field == field)


def _saved(win, slot, context="base"):
    place = _place(win, slot)
    root = api.read_member(api.scan_save_dir(place.folder).slots[place.slot].newest).root
    return _names(root, context)


def _pick(monkeypatch, wanted: str, shown: list):
    """The "which save?" list answered with the line holding ``wanted``; what it listed and
    greyed kept in ``shown``."""
    def choose(parent, app, question, names, why=None, **k):
        shown.append((question, list(names), list(why or [])))
        return next(n for n, name in enumerate(names) if wanted in name)
    monkeypatch.setattr(actions, "choose", choose)


def test_the_container_s_menu_copies_the_names_and_asks_about_named_ones(window, monkeypatch):
    page = _page(window)
    shown, asked = [], []
    _pick(monkeypatch, "Second  [", shown)
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda title, message, **k: asked.append((title, message)) or True)
    with testing.game_closed():
        acts = {a.text: a for a in page._list_actions(_chest_of(page))}
        assert acts[COPY].why == ""
        acts[COPY].command()
        # every other save and game, the expedition of Second too; never this one
        listed = shown[0][1]
        assert any("Second - Expedition" in n for n in listed)
        assert not any(n.startswith("Main") for n in listed)
        ((title, message),) = asked
        assert title == "Copy container names"
        assert "Container 0 'Ores'" in message                      # no name here: it gets one
        assert "Container 1: 'Miscellaneous' becomes 'Fuel'" in message
        assert "REDS" not in message                                # the same: not listed
        assert len(window.held) == 1                                # one change
        applied(window)
    assert _saved(window, 1) == {0: "<GREEN>Ores</>", 1: "Fuel", 2: "", 3: "<RED>REDS</>"}
    assert _saved(window, 2)[0] == "<GREEN>Ores</>"                 # the other only read


def test_no_keeps_the_names_of_their_own(window, monkeypatch):
    page = _page(window)
    _pick(monkeypatch, "Second  [", [])
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", lambda *a, **k: False)
    with testing.game_closed():
        page.copy_chest_names(_chest_of(page))
        assert len(window.held) == 1
        applied(window)
    saved = _saved(window, 1)
    assert (saved[0], saved[1]) == ("<GREEN>Ores</>", "Miscellaneous")


def test_cancel_changes_nothing(window, monkeypatch):
    page = _page(window)
    _pick(monkeypatch, "Second  [", [])
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", lambda *a, **k: None)
    with testing.game_closed():
        page.copy_chest_names(_chest_of(page))
    assert not window.held


def test_with_no_named_one_to_change_nothing_is_asked(window, monkeypatch):
    """From Second's expedition into Main: its one name goes to a container with none here."""
    page = _page(window)
    _pick(monkeypatch, "Second - Expedition", [])
    monkeypatch.setattr(actions.messagebox, "askyesnocancel",
                        lambda *a, **k: pytest.fail("nothing to ask"))
    with testing.game_closed():
        page.copy_chest_names(_chest_of(page))
        assert len(window.held) == 1
        applied(window)
    assert _saved(window, 1)[0] == "Trip"


def test_nothing_to_copy_is_said(window, monkeypatch):
    """Into Second's expedition from Main: Main's named containers are not in it."""
    page = _page(window, 2, "expedition")
    _pick(monkeypatch, "Main  [", [])
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo",
                        lambda title, message, **k: said.append(message))
    with testing.game_closed():
        page.copy_chest_names(_chest_of(page, "Chest1Inventory"))
    assert not window.held
    assert said and "no container name to copy from 'Main'" in said[0]


def test_from_this_save_s_other_game(window, monkeypatch):
    """A save with an expedition: its base's names into its expedition (each game has its own
    containers)."""
    page = _page(window, 2, "expedition")
    shown = []
    _pick(monkeypatch, "Second  [", shown)
    monkeypatch.setattr(actions.messagebox, "askyesnocancel", lambda *a, **k: True)
    with testing.game_closed():
        page.copy_chest_names(_chest_of(page, "Chest1Inventory"))
        assert any("(this save)" in n for n in shown[0][1])
        assert len(window.held) == 1
        applied(window)
    assert _saved(window, 2, "expedition") == {0: "<GREEN>Ores</>"}
    assert _saved(window, 2)[0] == "<GREEN>Ores</>"


def test_greyed_with_why_when_there_is_no_other_save(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _here(), name="Main", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        try:
            assert pump(win, lambda: win.snapshot is not None)
            page = _page(win)
            acts = {a.text: a for a in page._list_actions(_chest_of(page))}
            assert acts[COPY].why == "there is no other save"
            assert not acts[COPY].on(False)
        finally:
            close(win)


def test_another_inventory_has_no_copy_of_names(window):
    page = window.show("inventories")
    window.open_inventory(_place(window, 1), "base", "exosuit", None, "Inventory", 0, 0)
    texts = [a.text for a in page._list_actions(_chest_of(page, "Inventory"))]
    assert texts and COPY not in texts
