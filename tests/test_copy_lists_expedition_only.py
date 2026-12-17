"""A save with only an expedition (a new game started on one: no main game in it) is offered as
its expedition alone in every "into which save?" list (Copy to another save, Move to another
save, of one and of several, Paste, Import from a file, Fetch back from storage) and in the
"of which save?" one; its empty main game is not listed at all, not even greyed. A thing in it
has no Copy to the main game. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

import dataclasses

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import storage

from .test_gui import applied, close, open_app, pump, save, world  # noqa: F401 - the fixture
from .test_storage_page import _empty, _tool


def _expedition_only(name: str) -> dict:
    """A new game started on an expedition: its player only in ExpeditionContext."""
    root = save(name)
    psd = root.pop("BaseContext")
    psd["PlayerStateData"]["Multitools"] = [_tool("Exp tool", 3), _tool("Exp spare", 4),
                                            _empty()]
    psd["PlayerStateData"]["ActiveMultioolIndex"] = 0
    psd["PlayerStateData"]["ShipOwnership"].append(
        {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]}, "Inventory": {}})
    root["ExpeditionContext"] = psd
    root["ActiveContext"] = "Season"
    return root


@pytest.fixture
def two(world, tmp_path, monkeypatch):
    """First, a main game with a spare multi-tool, and Only, an expedition-only save; the
    window, and what each list was asked to offer."""
    pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions
    live, settings, cache = world
    first = save("First")
    first["BaseContext"]["PlayerStateData"]["Multitools"] = [_tool("Main tool", 1),
                                                             _tool("Spare", 2), _empty()]
    first["BaseContext"]["PlayerStateData"]["ActiveMultioolIndex"] = 0
    testing.write_steam_save(live, 1, first, name="First", saved_at=1_790_000_001)
    testing.write_steam_save(live, 2, _expedition_only("Only"), name="Only",
                             saved_at=1_790_000_002)
    vault = api.create_vault(tmp_path / "vault")
    asked = []

    def choose(_parent, _app, question, names, why=None, **_k):
        asked.append((question, list(names), list(why or [""] * len(names))))
        return None                                     # cancelled: nothing changes
    monkeypatch.setattr(actions, "choose", choose)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "asknotes", lambda *a, **k: "for later")
    with testing.game_closed():
        window = open_app(settings=dataclasses.replace(settings, told_other_load="1"),
                          folders=[live], cache_dir=cache, history=False, watch=False,
                          vault_root=vault)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and not window.stale)
            yield window, asked, vault
        finally:
            close(window)


def _names(asked) -> list[str]:
    """The saves the one list asked offered, by name ("Only - Expedition")."""
    (_question, names, _why), = asked
    return [n.split("  ")[0] for n in names]


def _copy(window, name):
    return next(c for c in window.snapshot.index.copies if c.asset.name == name)


def test_the_save_is_read_as_an_expedition_only(two):
    window, _asked, _vault = two
    only = next(s for s in window.snapshot.live.saves if s.member.save_name == "Only")
    assert set(only.facts.galaxy) == {"expedition"}
    assert _copy(window, "Exp spare").asset.context == "expedition"


def test_copy_to_another_save_lists_its_expedition_only(two):
    from nms_savecraft.gui import actions
    window, asked, _vault = two
    actions.copy_to(window, _copy(window, "Spare"))
    assert _names(asked) == ["Only - Expedition"]


def test_move_to_another_save_lists_its_expedition_only(two):
    from nms_savecraft.gui import actions
    window, asked, _vault = two
    actions.move_to(window, _copy(window, "Spare"))
    assert _names(asked) == ["Only - Expedition"]


def test_copy_and_move_of_several_list_its_expedition_only(two):
    from nms_savecraft.gui import actions
    window, asked, _vault = two
    actions.copy_many(window, [_copy(window, "Spare")])
    assert _names(asked) == ["Only - Expedition"]
    asked.clear()
    actions.move_many(window, [_copy(window, "Spare")])
    assert _names(asked) == ["Only - Expedition"]


def test_a_thing_in_it_goes_to_the_other_save_and_nowhere_in_its_own(two):
    """Its expedition is left out (the thing is there); its main game is not listed."""
    from nms_savecraft.gui import actions
    window, asked, _vault = two
    actions.copy_to(window, _copy(window, "Exp spare"))
    assert _names(asked) == ["First"]


def test_paste_lists_its_expedition_only(two):
    from nms_savecraft.gui import itemactions
    window, asked, _vault = two
    clip = itemactions.copy_to_clipboard(window, next(
        c for c in window.snapshot.index.copies
        if c.asset.kind == "ship" and c.save_name == "First"))
    assert clip is not None
    itemactions.paste_ship(window, clip)
    assert "Only" not in _names(asked) and "Only - Expedition" in _names(asked)


def test_import_from_a_file_lists_its_expedition_only(two, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    window, asked, _vault = two
    files = []
    for name in ("Spare", "Main tool"):
        file = tmp_path / f"{name.replace(' ', '_')}.scm"
        monkeypatch.setattr(actions.filedialog, "asksaveasfilename",
                            lambda file=file, **k: str(file))
        assert actions.export_to(window, _copy(window, name)) == file
        files.append(file)
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(files[0]),))
    actions.import_from(window)
    assert _names(asked) == ["First", "Only - Expedition"]
    asked.clear()
    monkeypatch.setattr(actions.filedialog, "askopenfilenames",
                        lambda **k: tuple(str(f) for f in files))
    actions.import_from(window)                         # several files: one list
    assert _names(asked) == ["First", "Only - Expedition"]


def test_fetch_back_lists_its_expedition_only(two):
    from nms_savecraft.gui import actions
    window, asked, vault = two
    assert actions.park(window, _copy(window, "Spare")) is not None
    applied(window)
    first = window.snapshot
    window.reload()
    assert pump(window, lambda: window.snapshot is not first and not window.stale
                and not window.working)
    (stored,) = storage.listed(storage.storage_dir(vault, create=False))[0]
    actions.fetch_stored(window, stored)
    assert sorted(_names(asked)) == ["First", "Only - Expedition"]


def test_an_of_which_save_list_lists_its_expedition_only(two):
    from nms_savecraft.gui import actions
    window, _asked, _vault = two
    offered = [(c[1].split("  ")[0], c[3])
               for c in actions.save_choices(window, source=True, games=True)]
    assert offered == [("First", "base"), ("Only - Expedition", "expedition")]


def test_a_thing_in_it_has_no_copy_to_the_main_game(two):
    from nms_savecraft.gui import itemactions
    window, _asked, _vault = two
    words = [a.text for group in itemactions.of_asset(window, _copy(window, "Exp spare"),
                                                      here="assets") for a in group]
    assert "Copy to another save..." in words
    assert not any("main game" in w.lower() for w in words)
    # one of the main game still has Copy to the expedition, greyed: its save has none
    act = itemactions._other_game(window, _copy(window, "Spare"), itemactions.Action)
    assert act.why == itemactions.NO_EXPEDITION
    # several of it: no Copy to the other game either
    page = window.show("assets")
    several = [a.text for group in page._many_actions(
        [_copy(window, "Exp spare"), _copy(window, "Exp tool")]) for a in group]
    assert "Copy the 2 selected to another save..." in several
    assert not any("main game" in w.lower() or "other game" in w for w in several)
