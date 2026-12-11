"""On copies of this machine's live saves (slow): the window shows every page and an asset's
card without an error. Nothing is written: the vault given is an empty temporary folder (so
no write could be settled or made), the cache is a temporary folder, the window is closed
with no change held (2026-11-10)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import testing

from nms_savecraft import config

from .gamedata_env import GAMEDATA, needs_gamedata
from .test_gui import close, open_app, pump

REAL = GAMEDATA


@pytest.mark.slow
@needs_gamedata
def test_the_window_shows_every_page_on_the_live_saves(tmp_path, real_live_copy):
    folders = real_live_copy
    errors = []
    settings = config.Settings(game_data=str(REAL))
    with testing.game_closed():                # as if the game were closed: buttons on
        window = open_app(settings=settings, folders=folders, cache_dir=tmp_path / "cache",
                          history=False, watch=False, vault_root=tmp_path / "no vault")
        window.report_callback_exception = lambda *a: errors.append(a[1])
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None, seconds=300)
            for key in window.pages:
                window.show(key)
                window.update()
            assets = window.show("assets")
            assets.refresh()
            for iid in list(assets.rows)[:25]:  # a card each: what it can do
                assets._show_detail(assets.rows[iid])
                window.update()
            from nms_savecraft.gui.pages_assets import INVENTORY_OWNERS
            opened = 0
            for c in window.snapshot.index.copies:  # inventories as the game lays them out
                if c.asset.kind in INVENTORY_OWNERS and opened < 12:
                    assets._open(c)
                    window.update()
                    opened += 1
            items = window.show("items")            # find an item everywhere
            items.query.set("Carbon")
            items.run()
            window.update()
            rewards = window.show("rewards")        # each save's rewards
            for i in range(min(3, len(rewards.save_box.cget("values") or ()))):
                rewards.save_box.current(i)
                rewards.read()
                window.update()
            from nms_savecraft.gui import rawview
            first = window.snapshot.live.saves[0]   # the raw view of one save, closed again
            view = rawview.open_view(window, first.place, "probe")
            window.update()
            if view is not None and getattr(view, "win", None) is not None:
                view.win.destroy()
            assert not window.held
            assert errors == [], errors
        finally:
            close(window)
