"""Find items: a Search button right of the box, greyed while the box is empty, and Enter in the box
searches too (a tester found the box unresponsive). The search runs off the window's thread, the
status bar saying so. Made-up saves."""
from __future__ import annotations

import threading
import time

from nms_savecraft.gui import actions, pages_items

from .test_gui import app, fire, world  # noqa: F401 - the fixtures


def _off(button) -> bool:
    return button.instate(["disabled"])


def test_search_sits_right_of_the_box_and_is_greyed_while_it_is_empty(app):
    page = app.show("items")
    order = page.search_box.master.pack_slaves()
    at = order.index(page.search_box)
    assert order[at + 1] is page.search_btn and order[at + 2] is page.clear_btn
    assert page.search_btn.cget("text") == "Search"
    assert _off(page.search_btn)
    page.query.set("   ")                                   # spaces only: nothing to search
    assert _off(page.search_btn)
    page.query.set("oxygen")
    assert not _off(page.search_btn)
    page.search_btn.invoke()
    assert page.ran == "oxygen" and page.rows
    page.clear_btn.invoke()
    assert page.query.get() == "" and _off(page.search_btn)


def test_enter_in_the_box_searches_too(app):
    page = app.show("items")
    page.query.set("oxygen")
    fire(page.search_box, "<Return>")
    assert page.ran == "oxygen" and page.rows
    page.clear_search()
    page.query.set("oxygen")
    fire(page.search_box, "<KP_Enter>")                     # the number pad's Enter
    assert page.ran == "oxygen" and page.rows


def test_while_it_searches_the_status_bar_says_so(app, monkeypatch):
    page = app.show("items")
    real, said, seen, threads = actions.busy, [], [], []

    def slow(query, snap, known):
        threads.append(threading.current_thread().name)
        time.sleep(0.4)
        return real_search(query, snap, known)
    real_search = pages_items.search
    monkeypatch.setattr(pages_items, "search", slow)

    def busy(app_, text, work, **k):
        said.append(text)
        return real(app_, text, work, **k)
    monkeypatch.setattr(actions, "busy", busy)
    app.after(150, lambda: seen.append((app.status_text.get(),
                                        bool(int(app.tk.call("tk", "busy", "status", app._w))))))
    page.query.set("oxygen")
    page.search_btn.invoke()
    assert said == [pages_items.SEARCHING]
    assert seen == [(pages_items.SEARCHING, True)]          # the words; the window held
    assert threads and threads[0] != threading.main_thread().name
    assert page.rows and app.status_text.get() != pages_items.SEARCHING
    assert not int(app.tk.call("tk", "busy", "status", app._w)) and not app.work_box_shown()


def test_enter_again_while_it_searches_searches_once_more_after(app, monkeypatch):
    page = app.show("items")
    real_search, calls = pages_items.search, []

    def slow(query, snap, known):
        calls.append(query)
        time.sleep(0.3)
        return real_search(query, snap, known)
    monkeypatch.setattr(pages_items, "search", slow)

    def again() -> None:
        page.query.set("nothing of the sort")
        page._enter()                                       # while the first one runs
    app.after(100, again)
    page.query.set("oxygen")
    page._enter()
    assert calls == ["oxygen", "nothing of the sort"]       # one after the other, never nested
    assert page.ran == "nothing of the sort" and not page.rows


def test_the_unlocks_found_are_listed_as_before(app):
    page = app.show("items")
    page.search("oxygen")
    assert page.matching_unlocks("oxygen") == pages_items.named(page._unlocks, "oxygen")
    assert pages_items.named(None, "oxygen") == [] and pages_items.named(page._unlocks, " ") == []
