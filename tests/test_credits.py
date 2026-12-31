"""The Credits page: last in the list, under Settings; thanks to Hello Games, NomNom (the app and
its developer), Goatfungus's save editor (the app and its developer), Had (glyphs.had.sh), the
people who gave ideas for the first version, and at the very end the YouTube channel's viewers and
Discord staff and volunteers; NomNom's and Goatfungus's real download pages linked. The top row says
Savecraft is free (always free, GPLv3). A link opens the browser only when clicked: Savecraft itself
never goes online for it."""
from __future__ import annotations

import webbrowser

from nms_savecraft.gui import pages_credits

from .test_gui import app, world  # noqa: F401 - the fixtures


def _texts(page):
    out, todo = [], list(page.winfo_children())
    while todo:
        w = todo.pop(0)
        todo.extend(w.winfo_children())
        try:
            out.append(str(w.cget("text")))
        except Exception:               # a frame has no text
            pass
    return out


def test_credits_is_under_settings_and_the_changelog_under_it(app):
    """The Changelog page is below the Credits."""
    keys = [k for k, _label, _cls in app.page_defs]
    assert keys[-4:] == ["settings", "howto", "credits", "changelog"]    # How To after Settings
    assert dict((k, label) for k, label, _c in app.page_defs)["credits"] == "Credits"


def test_the_credits_thank_everyone_asked_for_in_order(app):
    page = app.show("credits")
    text = "\n".join(_texts(page))
    order = ["Hello Games", "NomNom", "zencq", "goatfungus", "glyphs.had.sh",
             "Ninja13268", "B_McLargeHuge", "Dimbulb",     # beta testers
             "Rubberduck traveler",                         # a tester's reports
             "FoFE-GrumpyOldSloth",                         # another tester
             "Sapper82nd",                                  # a tester's notes
             "YouTube viewers", "Discord staff and volunteers"]
    places = [text.find(word) for word in order]
    assert all(p >= 0 for p in places), dict(zip(order, places))
    assert places == sorted(places)                     # the viewers and Discord at the very end
    # "Beta testers & ideas" instead of "Ideas for this first version"
    assert "Beta testers & ideas" in text and "Ideas for this first version" not in text


def test_the_download_links_are_the_real_pages():
    links = dict(pages_credits.LINKS)
    assert links["Download NomNom"] == "https://github.com/zencq/nomnom/releases"
    assert links["Download the NMS Save Editor"] == "https://github.com/goatfungus/NMSSaveEditor"
    assert links["glyphs.had.sh"] == "https://glyphs.had.sh"


def test_a_link_opens_the_browser_only_when_clicked(app, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    page = app.show("credits")
    assert opened == []                                 # showing the page opens nothing
    link = next(w for w in page.links if w.cget("text") == "Download NomNom")
    link.open()                                         # as its click does
    assert opened == ["https://github.com/zencq/nomnom/releases"]


def test_the_very_end_links_the_youtube_channel_and_the_discord(app):
    page = app.show("credits")
    assert [(w.cget("text"), w.url) for w in page.links[-2:]] == [
        ("YouTube", "https://www.youtube.com/@goodguysfree"),
        ("Discord", "https://discord.gg/goodguysfree")]


def test_the_top_row_says_savecraft_is_always_free(app):
    texts = _texts(app)
    assert any("everything you own, in every save (always free, GPLv3)" in t for t in texts)


def test_the_contributors_are_thanked_by_the_names_they_go_by(app):
    """GGF 2026-12-29: a Contributors section, after the beta testers, before the viewers;
    each by the name he goes by (the tester's as in the beta testers line)."""
    page = app.show("credits")
    text = "\n".join(_texts(page))
    assert "Contributors" in text
    for who, _what in pages_credits.CONTRIBUTORS:
        assert who in text
    assert text.find("Beta testers & ideas") < text.find("Contributors") < text.find(
        "YouTube viewers")
    names = [who for who, _what in pages_credits.CONTRIBUTORS]
    assert names == ["Rubberduck traveler", "GDubAZ"]
    assert "Rubberduck traveler" in pages_credits.IDEAS       # one spelling everywhere
