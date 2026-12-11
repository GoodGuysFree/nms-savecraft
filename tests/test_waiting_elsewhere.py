"""A write that stopped part-way and can be settled only elsewhere (in another vault,
the one Savecraft used while the chosen one could not be reached; or on another computer) is
told of once when the window opens; nothing is asked. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config, writer

from .test_gamedata import build_root
from .test_gui import close, open_app, pump, save


def test_a_write_waiting_in_another_vault_is_told_of_once_at_start(tmp_path, monkeypatch):
    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    chosen, other = tmp_path / "vault", tmp_path / "other"
    api.create_vault(chosen)
    api.create_vault(other)
    with testing.game_closed():
        session = writer.open_session(other, [live])
        slot = session.slot_at(live, 1)
        plan = session.plan_edit(slot, [api.AddMember((), "Units", b"9")], what="x")
        with testing.crash_during(session, "after_validated"):
            with pytest.raises(testing.SimulatedCrash):
                session.write(plan, plan.confirmations)
        told = []
        monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=chosen)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and told)
            assert len(told) == 1 and "another vault" in told[0]
            window._offered = False
            window._offer_stopped()                      # told once per window
            assert len(told) == 1
        finally:
            close(window)
