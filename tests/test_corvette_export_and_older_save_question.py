"""A corvette's export and the older-save question, each a test that failed before its fix: a corvette's
Export to a file...; the older-save question asked once for several saves, and Cancel there
stopping the whole action. Made-up saves and game data only; every dialog is patched."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, share, writer

from .test_corvettes import source_save
from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


def _window(live, data, tmp_path):
    window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                      cache_dir=tmp_path / "cache", history=False, watch=False,
                      vault_root=tmp_path / "vault")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


# --- Export to a file... of a corvette -------------------------------------------------

def test_export_to_a_file_of_a_corvette_writes_its_scv(tmp_path, monkeypatch):
    """The asset card offers Export to a file... for a corvette (share.SHAREABLE has it), but
    export_to names the file type from _KIND_NAMES, which has no "corvette": KeyError after
    the save was read, and no file."""
    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, source_save(), name="Source", saved_at=1_790_000_001)
    out = tmp_path / "out" / "Hall.scv"
    out.parent.mkdir()
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(out))
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    window = _window(live, build_root(tmp_path / "nmsdata"), tmp_path)
    try:
        hall = next(c for c in window.snapshot.index.copies if c.asset.kind == "corvette")
        assert actions.export_to(window, hall) == out, said
        assert share.read_shared(out.read_bytes()).kind == "corvette"
    finally:
        close(window)


# --- the older-save question (S10) in actions on several saves or several assets ---------------

@pytest.fixture
def same(monkeypatch):
    """As tests/test_older_saves.py: the test data's 7.12 (4232) keeps 7.13's (4233) fields."""
    monkeypatch.setattr(writer, "SAME_FORMAT", {4232: frozenset({4233})})


def test_several_older_saves_are_asked_about_once_for_all(tmp_path, same, monkeypatch):
    """Currencies of three saves, two of them 7.12: S34 promises one question for all, and
    _older_asked has the words for several ("2 of these saves are..."), but no flow on several
    saves asks it so: each save's run_edit asks again, after the go-ahead, in words for one
    save that never say which save it is."""
    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    for slot_no, base in ((1, 4232), (2, 4232), (3, 4233)):
        testing.write_steam_save(live, slot_no, save(f"S{slot_no}"), name=f"S{slot_no}",
                                 saved_at=1_790_000_000 + slot_no, base_version=base)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        window = _window(live, build_root(tmp_path / "nmsdata"), tmp_path)
        try:
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            assert actions.currencies_for(window, places, {"Units": 5}) == 3
            assert len(asked) == 1, asked
            assert "S1" in asked[0] and "S2" in asked[0] and "were last saved" in asked[0]
        finally:
            close(window)


def _ships_save(name, names):
    from .test_corvettes import empty_ship, ship
    root = save(name)
    ships = [ship(n) if n else empty_ship() for n in names]
    psd = root["BaseContext"]["PlayerStateData"]
    psd["ShipOwnership"] = ships
    psd["ShipUsesLegacyColours"] = [False] * len(ships)
    return root


def test_cancel_on_the_older_question_stops_a_move_of_several(tmp_path, same, monkeypatch):
    """Move two ships of one 7.12 save into a 7.13 save: Cancel on the older question
    ("Cancel changes nothing") stops only the first ship; the same save is asked about again
    for the second, so Cancel does not cancel the action, and an OK then would move it."""
    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _ships_save("Old", ["Home", "Swift", "Heron"]), name="Old",
                             saved_at=1_790_000_001, base_version=4232)
    testing.write_steam_save(live, 2, _ships_save("New", ["Mine", "", ""]), name="New",
                             saved_at=1_790_000_002)
    asked = []
    monkeypatch.setattr(actions.messagebox, "askokcancel",
                        lambda *a, **k: asked.append(a[1]) or False)
    with testing.game_closed():
        window = _window(live, build_root(tmp_path / "nmsdata"), tmp_path)
        try:
            snap = window.snapshot
            target = next(i for i, s in enumerate(
                s for s in snap.live.saves if s.place.slot != 1) if s.place.slot == 2)
            monkeypatch.setattr(actions, "choose", lambda *a, **k: target)
            chosen = [c for c in snap.index.copies if c.place.slot == 1 and c.asset.kind == "ship"
                      and c.asset.name in ("Swift", "Heron")]
            assert len(chosen) == 2
            assert actions.move_many(window, chosen) == 0
            assert len(asked) == 1, asked          # Cancel once: nothing more asked or held
            assert not window.held
        finally:
            close(window)
