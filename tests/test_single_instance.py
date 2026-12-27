"""One Savecraft at a time: starting it while it runs brings the window
that is open to the front, and the second one ends. No real window, mutex or Win32 call."""
from __future__ import annotations

import sys

import pytest
from nms_savecraft.gui import app as app_module
from nms_savecraft.gui import single


@pytest.mark.skipif(sys.platform == "darwin",
                    reason='the one-at-a-time claim is a Windows mutex; elsewhere first() always'
                           ' lets it start')
def test_the_first_start_holds_the_claim_and_a_second_does_not(monkeypatch):
    monkeypatch.setattr(single, "_held", None)
    monkeypatch.setattr(single, "_create_mutex", lambda name: (101, False))
    assert single.first() is True and single._held == 101
    closed = []
    monkeypatch.setattr(single, "_close", closed.append)
    monkeypatch.setattr(single, "_create_mutex", lambda name: (102, True))
    assert single.first() is False and closed == [102]


def test_where_it_cannot_be_told_savecraft_starts(monkeypatch):
    def refused(name):
        raise OSError("refused")
    monkeypatch.setattr(single, "_create_mutex", refused)
    assert single.first() is True
    monkeypatch.setattr(single, "_create_mutex", lambda name: (0, False))      # no handle
    assert single.first() is True


def test_a_second_start_brings_the_open_window_forward_and_opens_none(monkeypatch):
    made, forward = [], []
    monkeypatch.setattr(single, "first", lambda: False)
    monkeypatch.setattr(single, "bring_forward", lambda: forward.append(True) or True)
    monkeypatch.setattr(app_module, "App", lambda *a, **k: made.append(True))
    monkeypatch.setattr(app_module, "dpi_aware", lambda: False)
    app_module.main()
    assert forward == [True] and made == []
