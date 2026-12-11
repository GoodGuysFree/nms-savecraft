"""Any change that brings in what the save has not unlocked asks first (a move or
copy into a save that misses an unlock asks whether to unlock it): Yes holds the unlock as a change of its
own after it, No the change only, Cancel nothing. Made-up saves; no real dialog."""
from __future__ import annotations

from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, writer
from nms_savecraft.edits import Edit
from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump, save
from .test_play_unlocks import data_root

TRAIL_SHIP = {"Name": "Comet", "Inventory_TechOnly": {"Slots": [{"Id": "^T_SHIP_RED",
                                                                 "Amount": 1}]}}


@pytest.fixture
def window(tmp_path):
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    root["BaseContext"]["PlayerStateData"].update({"KnownSpecials": [], "KnownTech": []})
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {"UnlockedSpecials": []}})
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _ship_in(root):
    ships = api.items(root, "BaseContext", "PlayerStateData", "ShipOwnership")
    raw = api.parse_text(api.dumps(testing.obfuscated(TRAIL_SHIP)))
    return Edit("copy the ship 'Comet' in", (api.Replace(
        ("BaseContext", "PlayerStateData", "ShipOwnership"), api.dumps(list(ships) + [raw])),))


def _psd(window):
    place = window.snapshot.live.saves[0].place
    return api.get(writer.root_now(window.held, place), "BaseContext", "PlayerStateData")


@pytest.mark.parametrize("answer, held", [(True, 2), (False, 1), (None, 0)])
def test_a_ship_with_a_trail_the_save_lacks_asks_to_unlock_it(window, monkeypatch, answer, held):
    told = []
    monkeypatch.setattr(messagebox, "askyesnocancel",
                        lambda _t, text, **k: told.append(text) or answer)
    place = window.snapshot.live.saves[0].place
    with testing.game_closed():
        actions.run_edit(window, place, _ship_in)
    assert len(told) == 1 and "Red Starship Trail" in told[0]
    assert len(window.held) == held
    if held == 2:
        assert window.held.changes[-1].what.startswith("unlock 1 item")
        psd = _psd(window)
        assert "^SHIP_RED" in api.items(psd, "KnownSpecials")
        assert "^T_SHIP_RED" in api.items(psd, "KnownTech")


def test_a_change_that_brings_nothing_gated_asks_nothing(window, monkeypatch):
    monkeypatch.setattr(messagebox, "askyesnocancel",
                        lambda *a, **k: pytest.fail("asked about unlocks"))
    place = window.snapshot.live.saves[0].place
    with testing.game_closed():
        made = actions.run_edit(window, place, lambda root: Edit("rename", (api.Replace(
            ("CommonStateData", "SaveName"), api.dumps("Other")),)))
    assert made is not None and len(window.held) == 1
