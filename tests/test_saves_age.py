"""The Saves page says when each save was last saved and how long ago (a tester's note:
"show each save's date (how old a save is) in the save lists"; on the Saves page only). Made-up saves only."""
from __future__ import annotations

import re
import time

from nms_savecraft import present

from .test_gui import app, world  # noqa: F401 - the fixtures

DAY = 86400


def test_how_long_ago_in_words():
    assert present.ago_text(5) == "just now"
    assert present.ago_text(60) == "1 minute ago"
    assert present.ago_text(59 * 60) == "59 minutes ago"
    assert present.ago_text(3600) == "1 hour ago"
    assert present.ago_text(23 * 3600) == "23 hours ago"
    assert present.ago_text(DAY) == "1 day ago"
    assert present.ago_text(2.5 * DAY) == "2 days ago"
    assert present.ago_text(59 * DAY) == "59 days ago"
    assert present.ago_text(60 * DAY) == "2 months ago"
    assert present.ago_text(364 * DAY) == "12 months ago"
    assert present.ago_text(365 * DAY) == "1 year ago"
    assert present.ago_text(3 * 365 * DAY) == "3 years ago"


def test_the_date_and_time_then_how_long_ago():
    saved = time.mktime((2026, 12, 5, 14, 30, 0, 0, 0, -1))
    assert present.saved_text(saved, now=saved + 2 * DAY + 3600) == "2026-12-05 14:30 (2 days ago)"
    assert present.saved_text(saved, now=saved - 30) == "2026-12-05 14:30 (just now)"   # a clock
    assert present.saved_text(None) == present.saved_text(0) == ""


def test_dates_sort_as_they_read():
    older = present.saved_text(time.mktime((2025, 3, 1, 9, 5, 0, 0, 0, -1)))
    newer = present.saved_text(time.mktime((2026, 11, 30, 23, 59, 0, 0, 0, -1)))
    assert sorted([newer, older]) == [older, newer]


FORM = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d \((just now|\d+ (minute|hour|day|month|year)s? ago)\)$")


def test_the_saves_page_shows_it_and_says_it_again_as_time_passes(app, monkeypatch):  # noqa: F811
    page = app.show("saves")
    app.update()
    shown = {iid: page.tree.set(iid, "saved") for iid in page.rows}
    assert shown and all(FORM.match(text) for text in shown.values()), shown
    iid, row = next((i, r) for i, r in page.rows.items() if r.saved_at)
    assert shown[iid].startswith(time.strftime("%Y-%m-%d %H:%M", time.localtime(row.saved_at)))
    later = row.saved_at + 3 * DAY + 60
    monkeypatch.setattr(time, "time", lambda: later)
    page._ages()
    assert page.tree.set(iid, "saved").endswith("(3 days ago)")
    page.sorter.by("saved")                             # sortable, as every column
    assert page.sorter.state()[0] == "saved"
