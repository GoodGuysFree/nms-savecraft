"""A change held while the vault's history is still read in the background shows at once (on the
first start after an update, a vault of 514 versions was read and the red dot of a change appeared
only after all of them, some 30 seconds later). The saves are read again lightly beside the
history's read; when that read ends, what it shows keeps the change. Made-up saves; the history's
read is held back by the test."""
from __future__ import annotations

import threading

import pytest

from .test_gui import close, open_app, pump, world  # noqa: F401 - the fixture


def test_a_change_held_while_the_history_is_read_shows_at_once(world, monkeypatch):  # noqa: F811
    tk = pytest.importorskip("tkinter")
    from nms_save_vault.core import testing as core_testing

    from nms_savecraft import assets, edits
    from nms_savecraft.gui import actions
    live, settings, cache = world
    gate = threading.Event()

    def history(*a, **kw):                      # a vault of hundreds of versions, read anew
        gate.wait(60)
        return assets.VAULT_READ
    monkeypatch.setattr(assets, "_read_history", history)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    with core_testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=True,
                              watch=False)
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None and window._background)
            place = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            ship = next(c.asset for c in window.snapshot.index.copies
                        if c.place == place and c.asset.kind == "ship")
            assert actions.run_edit(window, place,
                                    lambda root: edits.rename(root, ship, "Heron")) is not None
            renamed = lambda: any(c.asset.name == "Heron" for c in window.snapshot.index.copies)  # noqa: E731
            assert pump(window, renamed, seconds=10)            # shown at once
            assert window._loading and window._background       # the history still read
            assert window.snapshot.held_stamp == window.held.stamp()
            gate.set()
            assert pump(window, lambda: not window._loading
                        and window.snapshot.index.vault == assets.VAULT_READ)
            assert renamed() and window.snapshot.held_stamp == window.held.stamp()
        finally:
            gate.set()
            close(window)
