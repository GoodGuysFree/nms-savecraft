"""The How-To videos (GGF 2026-12-31): the data loaded (a bad or missing file is no videos, never
a crash), the links built, the How To page's search, page filter and Watch, How To... on a page,
the search box at the top landing on a row, and Watch how on the Problems page and in a box."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from nms_savecraft import howto, problems
from nms_savecraft.gui import finder, messagebox, pages_howto

from .test_gui import app, world  # noqa: F401 - the fixtures

URL = "https://www.youtube.com/watch?v=MADEUP"


@pytest.fixture
def opened(monkeypatch):
    """Every link a test would open in the browser: none really opens."""
    got: list[str] = []
    monkeypatch.setattr(pages_howto.webbrowser, "open", lambda link, *a, **k: got.append(link)
                        or True)
    return got


def _data(tmp_path, url=URL, starts=(5, None)):
    path = tmp_path / "videos.json"
    path.write_text(json.dumps({"video_url": url, "videos": [
        {"id": "H01", "question": "How to make your first edit and undo it",
         "pages": ["Saves", "Changes"], "keywords": "", "start": starts[0]},
        {"id": "H02", "question": "How to add units, nanites and quicksilver",
         "pages": ["Saves"], "keywords": "money credits", "start": starts[1]}]}),
        encoding="utf-8")
    return howto.load(path)


# --- the data ----------------------------------------------------------------------------------

def test_the_shipped_list_has_every_question_with_its_place_in_the_video():
    data = howto.load()
    assert len(data.rows) == 65 and data.url and data.url.startswith("https://")
    assert all(v.start is not None and v.question.startswith("How to") for v in data.rows)
    assert {"Saves", "Inventories", "Problems"} <= set(data.pages())
    # the tables name questions the list has
    for vid in [*howto.PROBLEM_VIDEOS.values(), *howto.MESSAGE_VIDEOS.values(),
                *(v for v, _w in howto.WELCOME_VIDEOS)]:
        assert data.by_id(vid) is not None, vid


@pytest.mark.parametrize("text", ["", "not json", json.dumps([1, 2]),
                                  json.dumps({"videos": "no"})])
def test_a_bad_file_is_no_videos_never_a_crash(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text, encoding="utf-8")
    assert howto.load(path).rows == ()
    assert howto.load(tmp_path / "missing.json") == howto.EMPTY


def test_a_link_opens_the_video_at_its_answer_or_none_until_both_are_known(tmp_path):
    data = _data(tmp_path)
    one, two = data.rows
    assert data.link(one) == URL + "&t=5"
    assert data.link(two) is None                       # no start yet
    assert _data(tmp_path, url=None).link(one) is None  # no video yet
    assert howto.Videos("https://youtu.be/X", ()).link(one) == "https://youtu.be/X?t=5"


def test_search_needs_every_word_in_any_order_in_the_question_or_its_keywords(tmp_path):
    rows = _data(tmp_path).rows
    assert [v.id for v in howto.matches(rows, "units ADD")] == ["H02"]
    assert [v.id for v in howto.matches(rows, "credits")] == ["H02"]     # a keyword
    assert [v.id for v in howto.matches(rows, "undo")] == ["H01"]
    assert howto.matches(rows, "units xyzzy") == []
    assert len(howto.matches(rows, "")) == 2


# --- the page ----------------------------------------------------------------------------------

def test_the_page_lists_every_question_filters_and_watches(app, opened):  # noqa: F811
    page = app.show("howto")
    app.update()
    assert len(page.tree.get_children()) == 65
    assert page.watch_btn.instate(["disabled"])         # nothing selected
    page.search_var.set("stuck mission")
    assert page.tree.get_children() and all(
        "mission" in page.shown[i].question.lower() for i in page.tree.get_children())
    assert not page.clear_filter_btn.instate(["disabled"])
    page.clear_filter()
    page.page_box.set("Inventories")
    page.fill()
    assert all("Inventories" in page.shown[i].pages for i in page.tree.get_children())
    first = page.tree.get_children()[0]
    page.tree.selection_set(first)
    app.update()
    assert not page.watch_btn.instate(["disabled"])
    link = page.watch()
    assert opened == [link] and link.startswith(howto.videos().url + "&t=")


def test_without_a_video_watch_is_greyed_coming_soon_and_no_data_says_so(app, tmp_path,
                                                                        opened):  # noqa: F811
    page = app.show("howto")
    page.data = _data(tmp_path, url=None)
    page.page_box.configure(values=[pages_howto.ALL_PAGES, *page.data.pages()])
    page.clear_filter()
    page.tree.selection_set(page.tree.get_children()[0])
    app.update()
    assert page.watch_btn.instate(["disabled"])
    assert page.why_not(page.chosen()) == howto.COMING_SOON
    assert page.watch() is None and opened == []
    page.data = howto.EMPTY
    page.fill()
    assert page.note.cget("text") == pages_howto.NO_VIDEOS


def test_how_to_is_on_a_page_with_videos_and_opens_its_questions(app):  # noqa: F811
    app.show("saves")
    app.update()
    assert app.howto_btn.winfo_manager()
    page = app.open_howto()
    assert page.page_box.get() == "Saves"
    assert all("Saves" in page.shown[i].pages for i in page.tree.get_children())
    assert not app.howto_btn.winfo_manager()            # never on How To itself


def test_the_search_box_offers_videos_after_controls_and_lands_on_the_row(app):  # noqa: F811
    spots = finder.offered("stuck mission")
    videos = [s for s in spots if s.video]
    assert videos and spots.index(videos[0]) >= len(finder.matches("stuck mission"))
    assert videos[0].name.endswith("(video)")
    finder.go(app, videos[0], "stuck mission")
    page = app.page("howto")
    assert app.current == "howto" and page.tree.selection() == (videos[0].video,)
    assert page.search_var.get() == "stuck mission"


def test_the_how_to_spots_say_what_they_do():
    for spot in finder.SPOTS:
        if spot.page == "howto" or spot.name == "How To...":
            assert spot.what and len(spot.what) <= 80


# --- Watch how where the problem is ------------------------------------------------------------

def test_problems_has_watch_how_for_the_kinds_a_video_shows(app, opened):  # noqa: F811
    page = app.page("problems")
    orb = (None, problems.Problem("orb", "An orb.", warning=True))
    other = (None, problems.Problem("unknown", "x", warning=True))
    assert page._watch_why(orb) == ""
    assert page._watch_why(other) and page._watch_why(None)
    page.chosen = lambda: orb
    link = page.watch_selected()
    assert opened == [link] and link.endswith(f"&t={howto.videos().by_id('H64').start}")


def test_a_box_with_a_video_has_watch_how_beside_ok(monkeypatch, opened):
    seen = {}

    def box(title, message, kind, answers, options, **k):
        seen.update(answers=answers, labels=k.get("labels"))
        return messagebox.YES                           # Watch how pressed
    monkeypatch.setattr(messagebox, "_box", box)
    assert messagebox.watch_box("One platform at a time", "x", URL + "&t=9", {}) == "ok"
    assert seen["answers"] == (messagebox.OK, messagebox.YES)
    assert seen["labels"][messagebox.YES] == messagebox.WATCH_HOW and opened == [URL + "&t=9"]
    assert howto.message_link("one platform").startswith(howto.videos().url)


def test_the_welcome_window_offers_two_videos(app, opened):  # noqa: F811
    from nms_savecraft.gui import welcome
    win = welcome.WelcomeWindow(app)
    try:
        texts = [b.cget("text") for b in win.watch_btns]
        assert texts == [w for _v, w in howto.WELCOME_VIDEOS]
        win.watch_btns[0].invoke()
        assert opened and opened[0].startswith(howto.videos().url)
    finally:
        win.destroy()
