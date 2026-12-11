"""A read of the saves that lands while a change is written (or the start's look for a write
that stopped part-way runs) is not shown then: the pages would fill, and a page filling reads
a save and waits inside the write's own wait. Its words are shown at once; the read itself
when the write ends (before a read asked meanwhile starts), in the order the reads came.
Made-up saves in temp folders."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from nms_savecraft.gui import actions
from nms_savecraft.gui.app import POLL_MS

from .test_gui import app, pump, world  # noqa: F401 - the fixtures


@pytest.mark.parametrize("wait", [actions.busy, actions._looking])
def test_a_read_that_lands_meanwhile_is_shown_after_the_write(app, monkeypatch, wait):
    shown = []
    monkeypatch.setattr(app, "_show_read",
                        lambda what, value: shown.append((what, value.n, app.working,
                                                          app.checking)))
    stamp = app.held.stamp()
    words = []

    def work():
        app._results.put(("progress", "reading the saves"))
        app._results.put(("partial", SimpleNamespace(n=1, held_stamp=stamp)))
        app._results.put(("done", SimpleNamespace(n=2, held_stamp=stamp)))
        deadline = time.time() + 10
        while not words and time.time() < deadline:      # its words shown meanwhile
            time.sleep(0.01)
        time.sleep(5 * POLL_MS / 1000)                       # the reads polled meanwhile
        return "written"
    monkeypatch.setattr(app.status_text, "set",
                        lambda text, _set=app.status_text.set: (words.append(text), _set(text)))
    assert wait(app, "Writing...", work) == "written"
    assert "Reading the saves..." in words
    assert pump(app, lambda: len(shown) == 2)       # as the write ends, never during it
    assert shown == [("partial", 1, False, False), ("done", 2, False, False)]
