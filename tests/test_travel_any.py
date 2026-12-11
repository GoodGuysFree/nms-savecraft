"""Travel to any system (user need 38): the user enters a galaxy
and a system, as portal glyphs or as a signal booster's coordinates, and the player wakes up in
that system's space station, as Get unstuck does. Where the player is now shows as glyphs."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import present, travel, writer
from nms_savecraft.saveindex import Place

from .test_travel import lost, root_of, universe

#: glyphs.had.sh's example place: glyphs 00790156C220 are the coordinates 0A1F:0080:0D6B:0079.
SYSTEM = (0x220, 1, 0x56C, 0x79)


@pytest.mark.parametrize("text", ["00790156C220", "0079 0156 C220", "  00790156c220 ",
                                  "50790156C220",            # the planet glyph is not needed
                                  "0A1F:0080:0D6B:0079", "a1f:80:d6b:79", " 0A1F : 0080:0D6B:0079"])
def test_portal_glyphs_and_coordinates_name_the_same_system(text):
    assert travel.parse_place(text) == (None, SYSTEM)


@pytest.mark.parametrize("text, galaxy", [("3-00790156C220", 2), ("1-00790156C220", 0),
                                          ("https://glyphs.had.sh/256-00790156C220", 255),
                                          ("glyphs.had.sh/12-00790156C220", 11)])
def test_a_glyphs_had_sh_place_names_its_galaxy_too(text, galaxy):
    assert travel.parse_place(text) == (galaxy, SYSTEM)


def test_the_far_corners_read_signed():
    assert travel.parse_place("1079FF801801") == (None, (-2047, -1, -2047, 0x79))
    assert travel.parse_place("0000:007E:0000:0079") == (None, (-2047, -1, -2047, 0x79))
    assert travel.parse_place("0FFE:00FE:0FFE:0FFF") == (None, (2047, 127, 2047, 0xFFF))


@pytest.mark.parametrize("text, words", [
    ("", "Enter"), ("0079", "twelve"), ("00790156C22G", "0-9"), ("0079 0156 C220 1", "twelve"),
    ("0A1F:0080:0D6B", "four"), ("0A1F:0080:0D6B:0079:1", "four"), ("0A1F:0080:0D6B:XYZ", "0-9"),
    ("0FFF:0080:0D6B:0079", "edge"), ("0A1F:00FF:0D6B:0079", "edge"), ("0A1F:0080:0D6B:1000", "system"),
    ("00790156C800", "edge"), ("0079 80 56C220", "edge"),              # X -2048, Y -128: no region
    ("0-00790156C220", "galax"), ("257-00790156C220", "galax")])
def test_anything_else_is_refused_in_words_for_the_user(text, words):
    with pytest.raises(ValueError, match=words):
        travel.parse_place(text)


def test_where_the_player_is_now_reads_as_glyphs_and_coordinates():
    root = testing.obfuscated(lost())
    galaxy, system, planet = travel.here(root)
    assert (galaxy, system, planet) == (0, (-5, 3, 100, 0x12), 2)
    address = travel.address_of(galaxy, system, planet)
    assert present.portal_glyphs(f"{address:X}") == "201203064FFB"
    assert present.coordinates(f"{address:X}") == "07FA:0082:0863:0012"
    assert travel.here(testing.obfuscated({"BaseContext": {"PlayerStateData": {}}})) is None


@pytest.fixture
def live(tmp_path):
    folder = tmp_path / "st_76561198000000001"
    testing.write_steam_save(folder, 1, lost(), name="Lost")
    vault = api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        yield folder, vault


def test_the_player_wakes_up_in_the_station_of_the_system_entered(live):
    folder, vault = live
    before = root_of(folder)
    destination = travel.entered(2, SYSTEM)
    assert destination.label == ("The space station of the system at portal glyphs "
                                 "10790156C220 in galaxy 3")
    ready = writer.prepare(Place(folder, "steam", 1, "A"),
                           lambda target: travel.wake_in_station(target, destination),
                           vault_root=vault, live_dirs=[folder])
    assert not ready.plan.blocked, writer.notices(ready.plan)
    assert writer.write(ready, ready.plan.confirmations).status == "done"
    after = root_of(folder)
    psd = ("BaseContext", "PlayerStateData")
    assert api.get(after, *psd, "UniverseAddress") == testing.obfuscated(universe(2, *SYSTEM))
    assert api.get(after, *psd, "PreviousUniverseAddress") == api.get(before, *psd, "UniverseAddress")
    assert api.get(after, "BaseContext", "SpawnStateData", "LastKnownPlayerState") == "InStation"


def test_entering_the_system_the_player_is_in_only_wakes_them_in_its_station():
    root = testing.obfuscated(lost())
    edit = travel.wake_in_station(root, travel.entered(0, (-5, 3, 100, 0x12)))
    assert [c.where[-1] for c in edit.changes] == ["LastKnownPlayerState"]


# --- the window ----------------------------------------------------------------------------

def _widgets(win):
    out, todo = [], [win]
    while todo:
        w = todo.pop()
        out.append(w)
        todo.extend(w.winfo_children())
    return out


@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config

    from .test_gui import close, open_app, pump, save
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        win = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "cache",
                       history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _answer(window, monkeypatch, *texts, seen):
    """Stand in for the user: type each text and press Travel, then close the window."""
    from tkinter import ttk

    def wait(win):
        widgets = _widgets(win)
        seen.extend(w.cget("text") for w in widgets if isinstance(w, ttk.Label))
        entry = next(w for w in widgets if isinstance(w, ttk.Entry)
                     and not isinstance(w, ttk.Combobox))
        go = next(w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == "Travel")
        for text in texts:
            entry.delete(0, "end")
            entry.insert(0, text)
            go.invoke()
            if not win.winfo_exists():
                return
            seen.extend(w.cget("text") for w in _widgets(win) if isinstance(w, ttk.Label))
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr("tkinter.Toplevel.grab_set", lambda self: None)


def test_the_window_shows_where_the_player_is_and_reads_the_place_entered(window, monkeypatch):
    from nms_savecraft.gui import actions
    seen = []
    _answer(window, monkeypatch, "0079 0156 C220", seen=seen)
    assert actions.ask_system(window, (0, (-5, 3, 100, 0x12), 2)) == (0, SYSTEM)
    assert any("201203064FFB" in s and "07FA:0082:0863:0012" in s for s in seen), seen


def test_the_window_takes_the_galaxy_of_a_glyphs_had_sh_place(window, monkeypatch):
    from nms_savecraft.gui import actions
    _answer(window, monkeypatch, "https://glyphs.had.sh/3-00790156C220", seen=[])
    assert actions.ask_system(window, (0, (-5, 3, 100, 0x12), 2)) == (2, SYSTEM)


@pytest.mark.parametrize("text", ["see https://example.com/a/b/3-00790156C220/",
                                  "http://glyphs.had.sh/3-0079 0156 c220 ", "x 3-00790156C220"])
def test_anything_that_ends_in_a_galaxy_and_its_glyphs_names_them(text):
    """Anything that ends in a valid <galaxy>-<portal-addr> is accepted."""
    assert travel.parse_place(text) == (2, SYSTEM)
    assert travel.galaxy_named(text) == 2
    assert travel.with_galaxy(text, 6) == "7-00790156C220"


def test_a_place_with_no_galaxy_names_none_and_coordinates_take_none():
    assert travel.galaxy_named("0079 0156 C220") is None
    assert travel.with_galaxy("0079 0156 c220", 0) == "1-00790156C220"
    assert travel.with_galaxy("0A1F:0080:0D6B:0079", 2) is None
    assert travel.galaxy_named("257-00790156C220") is None      # no such galaxy
    assert travel.galaxy_named("3-0079") is None                # not twelve glyphs yet


def test_a_long_paste_is_no_place_and_is_quick():
    """The pattern used to take time growing with the square of the text
    (20,000 spaces: over a second on each key typed). Text longer than any place is none."""
    import time
    padded = "1-" + " " * 20_000 + "!"
    began = time.perf_counter()
    assert travel.galaxy_named(padded) is None and travel.with_galaxy(padded, 0) is None
    with pytest.raises(ValueError, match="too long"):
        travel.parse_place(padded)
    with pytest.raises(ValueError, match="too long"):
        travel.parse_planet(padded)
    assert time.perf_counter() - began < 0.2
    # a link with words before it is still read
    assert travel.galaxy_named("see https://glyphs.had.sh/3-00790156C220") == 2


def _boxes(win):
    from tkinter import ttk
    widgets = _widgets(win)
    entry = max((w for w in widgets if isinstance(w, ttk.Entry) and not isinstance(w, ttk.Combobox)),
                key=lambda w: int(str(w.cget("width"))))         # the place's, not a spot's
    return entry, next(w for w in widgets if isinstance(w, ttk.Combobox))


@pytest.mark.parametrize("ask", ["system", "planet"])
def test_a_pasted_place_chooses_its_galaxy_and_a_galaxy_chosen_is_written_into_it(
        window, monkeypatch, ask):
    """A pasted text that holds the galaxy number makes the selection box on top follow; a
    galaxy then chosen in the selection box is written into the text box."""
    from nms_savecraft.gui import actions
    seen = {}

    def wait(win):
        entry, box = _boxes(win)
        entry.delete(0, "end")
        entry.insert(0, "see https://glyphs.had.sh/3-1079 0156 C220/")
        seen["pasted"] = (box.current(), entry.get())
        box.current(6)
        box.event_generate("<<ComboboxSelected>>")
        seen["chosen"] = (box.current(), entry.get())
        entry.delete(0, "end")
        entry.insert(0, "12-10790156C220")
        seen["typed"] = (box.current(), entry.get())
        entry.delete(0, "end")
        entry.insert(0, "0A1F:0080:0D6B:0079")
        box.current(1)
        box.event_generate("<<ComboboxSelected>>")
        seen["coordinates"] = entry.get()
        win.destroy()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr("tkinter.Toplevel.grab_set", lambda self: None)
    if ask == "system":
        assert actions.ask_system(window, None) is None
    else:
        assert actions.ask_planet(window, None) is None
    assert seen["pasted"] == (2, "3-10790156C220")
    assert seen["chosen"] == (6, "7-10790156C220")
    assert seen["typed"] == (11, "12-10790156C220")              # typed: kept as typed
    assert seen["coordinates"] == "0A1F:0080:0D6B:0079"


def test_the_window_says_what_is_wrong_and_stays_open(window, monkeypatch):
    from nms_savecraft.gui import actions
    seen = []
    _answer(window, monkeypatch, "0079", seen=seen)
    assert actions.ask_system(window, None) is None
    assert any("twelve" in s for s in seen), seen


def test_get_unstuck_offers_another_system_as_a_button_and_wakes_the_player_there(window,
                                                                                    monkeypatch):
    """Another system is a button."""
    from nms_savecraft.gui import actions
    built = []
    monkeypatch.setattr(actions, "_working", lambda app: False)
    monkeypatch.setattr(actions, "_ready", lambda app, places, title="": True)
    monkeypatch.setattr(writer, "root_now", lambda store, place: testing.obfuscated(lost()))
    offered, buttons = [], []
    monkeypatch.setattr(actions, "choose", lambda parent, app, q, names, **k:
                        offered.extend(names) or buttons.append(k.get("extra")) or len(names))
    monkeypatch.setattr(actions, "ask_system", lambda app, here: (2, SYSTEM))
    monkeypatch.setattr(actions, "run_edit", lambda app, place, build, **k: built.append(build))
    actions.get_unstuck(window, "a place")
    assert buttons == ["Another system..."] and not any("Another" in n for n in offered)
    edit = built[0](testing.obfuscated(lost()))
    assert edit.what == ("wake up in the space station of the system at portal glyphs "
                         "10790156C220 in galaxy 3")


def test_the_choice_window_s_extra_button_and_its_width(window, monkeypatch):
    """The extra button answers past the list; the list is as wide as its longest line (the
    dialog used to be too small)."""
    import tkinter as tk
    from tkinter import ttk

    from nms_savecraft.gui import actions
    long = "The space station of the system of the saved location 'Outpost of the far rim'"
    seen = {}

    def wait(win):
        widgets = _widgets(win)
        seen["width"] = next(w for w in widgets if isinstance(w, tk.Listbox)).cget("width")
        next(w for w in widgets if isinstance(w, ttk.Button)
             and w.cget("text") == "Another system...").invoke()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr("tkinter.Toplevel.grab_set", lambda self: None)
    assert actions.choose(window, window, "Wake up where?", ["Here", long],
                          extra="Another system...", title="Get unstuck") == 2
    assert int(seen["width"]) >= len(long)


# --- which systems exist -------------------------------------------------------------------

@pytest.mark.parametrize("text, words", [
    ("00000156C220", "numbered 0"),                         # no region makes a system 0
    ("0079 00 000 000", "centre"), ("0079 03 004 FFB", "centre"),   # distance 7: the core
])
def test_no_system_0_and_nothing_in_the_galaxy_s_core(text, words):
    with pytest.raises(ValueError, match=words):
        travel.parse_place(text)


def test_the_core_ends_at_a_distance_of_8():
    assert travel.parse_place("0079 00 000 008") == (None, (8, 0, 0, 0x79))
    assert travel.parse_place("0079 04 004 FFA")[1] == (-6, 4, 4, 0x79)     # sqrt(68): 8.2
    with pytest.raises(ValueError, match="centre"):
        travel.parse_place("0079 04 004 FFB")                               # sqrt(57): 7.5


@pytest.mark.parametrize("system, words", [
    (1, None), (0x79, None), (0x7A, None),                  # every region has 1-122
    (0x7B, "may not exist"), (0x246, "may not exist"),
    (0x247, "very likely"), (0x3E8, "very likely"),
    (0x3E9, "purple"), (0x429, "purple"),                   # the purple block
    (0x42A, "No region"), (0xFFF, "No region")])
def test_a_system_that_may_not_exist_is_asked_about_first(system, words):
    note = travel.doubt((0x220, 1, 0x56C, system))
    if words is None:
        assert note == ""
    else:
        assert words in note
    edit = travel.wake_in_station(testing.obfuscated(lost()),
                                  travel.entered(2, (0x220, 1, 0x56C, system)))
    assert (edit.ask == "") == (words is None)
    if words:
        assert words in edit.ask and edit.ask.endswith("Go there anyway?")


def test_a_trip_from_an_expedition_is_asked_about_first():
    from .test_travel import on_expedition
    root = testing.obfuscated(on_expedition())
    edit = travel.wake_in_station(root, travel.entered(2, SYSTEM), "expedition")
    assert "expedition" in edit.ask
    stay = travel.wake_in_station(root, travel.destinations(root, "expedition")[0], "expedition")
    assert stay.ask == ""                       # its own station: as before
