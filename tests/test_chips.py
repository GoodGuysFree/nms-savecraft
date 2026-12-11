"""A save's platform and slot as NMS Save Vault shows them: a chip "S9" or
"X4" in the platform's colour on the card and in page headers; in tables and lists, the
save's name and the short "[S9]" after it. Made-up saves; no real dialog opens."""
from __future__ import annotations

from dataclasses import replace

from nms_savecraft import present
from nms_savecraft.gui import widgets

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_a_save_is_named_with_its_short_platform_and_slot(app):
    place = app.snapshot.live.saves[0].place
    code = f"S{place.slot}"
    assert present.place_code(place) == code
    assert app.snapshot.save_label(place, "Main") == f"Main  [{code}]"
    assert app.snapshot.save_label(place, "") == f"unnamed save  [{code}]"
    assert present.place_code(replace(place, platform="xbox")) == f"X{place.slot}"
    two = replace(app.snapshot, accounts={place.folder: 2})    # two Steam accounts
    assert two.save_label(place, "Main") == f"Main  [S2.{place.slot}]"   # as the Vault writes it


def test_the_card_says_where_it_lives_with_a_chip_in_the_platform_s_colour(app):
    page = app.show("assets")
    copy = next(iter(page.rows.values()))
    page._show_detail(copy)
    rows = [f.winfo_children() for f in page.detail.winfo_children() if f.winfo_class() == "TFrame"]
    (lives,) = [r for r in rows if r and r[0].cget("text") == "Lives in"]
    chip, name = lives[1], lives[2]
    assert chip.cget("text") == f"S{copy.place.slot}"
    assert str(chip.cget("background")) == app.p["steam"]
    assert str(chip.cget("foreground")) == widgets.text_on(app.p["steam"])
    assert name.cget("text") == copy.save_name


def test_text_on_a_chip_reads_on_its_colour():
    assert widgets.text_on("#1f5fa8") == "#ffffff"           # the light theme's Steam blue
    assert widgets.text_on("#6aa8f0") == "#1a1a1a"           # the dark theme's


def test_the_card_s_chip_sits_under_lives_in_and_the_words_have_room(app):
    """The card's "Lives in" text was cut at the right; the chip goes
    under the words "Lives in", and the labels' column is no wider than its widest label."""
    page = app.show("assets")
    copy = next(iter(page.rows.values()))
    page._show_detail(copy)
    app.update()
    rows = [f for f in page.detail.winfo_children()
            if f.winfo_class() == "TFrame" and len(f.winfo_children()) >= 2]
    (lives,) = [r for r in rows if r.winfo_children()[0].cget("text") == "Lives in"]
    label, tag, words = lives.winfo_children()
    assert tag.grid_info()["column"] == 0 and int(tag.grid_info()["row"]) == 1   # under it
    assert int(words.grid_info()["column"]) == 1
    starts = {r.winfo_children()[-1].winfo_x() for r in rows}
    assert len(starts) == 1                                     # every value in one column
    widest = max(max(w.winfo_reqwidth() for w in r.winfo_children()[:-1]) for r in rows)
    (start,) = starts
    assert start <= widest + widgets.px(page, 16)
    for r in rows:                                              # nothing past the card's edge
        value = r.winfo_children()[-1]
        assert value.winfo_x() + value.winfo_width() <= r.winfo_width()


def test_the_card_s_words_may_be_selected_and_copied(app):
    """The card's text can be selected and copied. Its name, its type and every value: read only,
    the mouse selects, Ctrl+C copies."""
    page = app.show("assets")
    copy = next(iter(page.rows.values()))
    page._show_detail(copy)
    app.update()
    texts = [w for w in page.detail.winfo_children() if isinstance(w, widgets.Selectable)]
    texts += [w for f in page.detail.winfo_children() if f.winfo_class() == "TFrame"
              for w in f.winfo_children() if isinstance(w, widgets.Selectable)]
    shown = [w.cget("text") for w in texts]
    assert copy.save_name in " ".join(shown) and len(texts) >= 4
    name = texts[0]
    assert str(name.cget("state")) == "disabled"            # nobody types into it
    name.tag_add("sel", "1.0", "end-1c")                    # the mouse may select it
    assert name.get("sel.first", "sel.last") == name.cget("text")
    assert app.bind_class("Text", "<<Copy>>")               # Ctrl+C copies the selection
    for w in texts:                                         # every line of it shows
        n = w.count("1.0", "end", "displaylines")
        assert int(w.cget("height")) >= (n[0] if isinstance(n, tuple) else n)
