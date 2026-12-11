"""The Outfits page and its Copy to another save. Made-up saves in
temp folders; no real dialog opens (each choice and question is answered here)."""
from __future__ import annotations

from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import outfits
from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def look(*parts):
    return {"DescriptorGroups": [f"^{p}" for p in parts], "PaletteID": "^", "Colours": [],
            "TextureOptions": [], "BoneScales": [], "Scale": 1.0}


def a_save(name, wears=("HEAD_A",), stored=(("X",),) + ((),) * 5, names=None, known=()):
    ccd = [{"SelectedPreset": "^", "CustomData": look(*wears)}] + [
        {"SelectedPreset": "^", "CustomData": look()} for _ in range(25)]
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "CharacterCustomisationData": ccd,
        "Outfits": [look(*p) for p in stored], "OutfitNames": list(names or ["Best"] + [""] * 5),
        "KnownSpecials": [f"^{k}" for k in known]}}}


@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, a_save("First", stored=(("B", "X"),) + ((),) * 5),
                             name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, a_save("Second", stored=((),) * 6, names=[""] * 6),
                             name="Second", saved_at=1_790_000_100)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": [], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, data_root(tmp_path / "nmsdata"), tmp_path / "vault"


@pytest.fixture
def window(world, tmp_path):
    from nms_savecraft import config
    live, data, vault = world
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=vault)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _page(window, slot=1):
    page = window.show("outfits")
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page._picked()                  # as the user picks it: a new read keeps it
    return page


def _to_second(monkeypatch, picks):
    """Copy into the save Second, at the list's ``picks`` (0: Wear it now)."""
    monkeypatch.setattr(actions, "choose", lambda _p, _a, question, names, **_k: next(
        i for i, n in enumerate(names) if n.startswith("Second")))
    monkeypatch.setattr(actions, "choose_many", lambda _p, _a, question, names, allowed, **_k: (
        [names.index(p) if isinstance(p, str) else p for p in picks]))


def test_the_page_shows_what_a_save_wears_and_its_six_outfits(window):
    assert ("outfits", "Outfits") in [(k, label) for k, label, _cls in window.page_defs]
    page = _page(window)
    assert [o.title for o in page.found] == ["Wearing now"] + [f"Outfit {n}" for n in range(1, 7)]
    assert len(page.tiles) == 7
    assert [b.instate(["disabled"]) for b in page.buttons] == [False, False] + [True] * 5
    texts = [w.cget("text") for t in page.tiles for w in _labels(t)]
    assert "Best" in texts and "Empty" in texts and "Its own look" in texts


def test_copy_to_another_save_holds_the_outfit_in_the_slot_chosen(window, monkeypatch):
    page = _page(window)
    asked = []

    def choose(_parent, _app, question, names, **_k):
        asked.append((question, names))
        return next(i for i, n in enumerate(names) if n.startswith("Second"))

    def choose_many(_parent, _app, question, names, allowed, **_k):
        asked.append((question, names))
        return [names.index("Into Outfit 3  (empty)")]
    monkeypatch.setattr(actions, "choose", choose)
    monkeypatch.setattr(actions, "choose_many", choose_many)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)    # copy only
    with testing.game_closed():
        made = actions.copy_outfit(window, page.chosen(), page.found[1])
    assert made is not None and len(window.held) == 1
    assert "into outfit 3" in made.what and "First" in made.what
    assert asked[1][1][0] == "Wear it now" and len(asked[1][1]) == 7
    second = _page(window, slot=2)                          # as held
    assert outfits.parts(second.found[3].look) == ["B", "X"] and second.found[3].name == "Best"


def test_parts_the_other_save_lacks_are_unlocked_when_the_user_says_so(window, monkeypatch):
    page = _page(window)
    told = []
    _to_second(monkeypatch, [0])                                # wear it now
    monkeypatch.setattr(messagebox, "askyesnocancel",
                        lambda _t, text, **k: told.append(text) or True)    # unlock them too
    with testing.game_closed():
        made = actions.copy_outfit(window, page.chosen(), page.found[1])
    # the copy, then the unlock it needs, a change of its own (asked for any change)
    assert made is not None and made.what.startswith("wear the outfit")
    assert [c.what for c in window.held.changes][-1].startswith("unlock 1 item")
    assert any("Casing of the Hunt" in text for text in told)
    from nms_savecraft import writer
    root = writer.root_now(window.held, _page(window, slot=2).chosen())
    psd = api.get(root, "BaseContext", "PlayerStateData")
    assert "^BUI_HEAD_7" in api.items(psd, "KnownSpecials")
    assert outfits.parts(outfits.outfits_of(root)[0].look) == ["B", "X"]     # worn now


def test_cancel_at_the_unlock_question_copies_nothing(window, monkeypatch):
    page = _page(window)
    _to_second(monkeypatch, [0])
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: None)
    with testing.game_closed():
        assert actions.copy_outfit(window, page.chosen(), page.found[1]) is None
    assert not window.held


def test_a_text_id_name_shows_as_the_game_s_default_name():
    assert outfits.shown_name("CUST_PRESETS_NAME") == ""
    assert outfits.shown_name("Teal Keepsake") == "Teal Keepsake"
    assert outfits.shown_name("") == ""


def _labels(widget):
    for child in widget.winfo_children():
        if child.winfo_class() == "TLabel":
            yield child
        yield from _labels(child)


def test_an_empty_outfit_slot_is_drawn_as_big_as_a_full_one(window):
    """Every slot is drawn at the size it would have with something in it, an empty one
    showing 'empty' where an outfit would be."""
    page = _page(window)
    window.update()
    sizes = {(room.master.winfo_reqwidth(), room.master.winfo_reqheight()) for room in page.rooms}
    assert len(sizes) == 1
    (width, height), = sizes
    assert width >= 100 and height >= 100              # a picture's room, not a line of text
    empty = [room for room, outfit in zip(page.rooms, page.found) if outfit.empty]
    assert empty and all(room.cget("text") == "Empty" for room in empty)
    # said once, where the picture would be: not again under it
    for tile, outfit in zip(page.tiles, page.found):
        if outfit.empty:
            assert [w.cget("text") for w in _labels(tile)].count("Empty") == 1


# --- wearing it: what the save wore ----------------------------------------------------------

def test_worn_and_kept_in_a_slot_at_once_with_what_it_wore_kept_too(window, monkeypatch):
    """Ctrl+click picks Wear it now and another slot to keep it in and wear it at once; the
    user is asked whether to move the current outfit to an empty slot."""
    page = _page(window)
    _to_second(monkeypatch, [0, "Into Outfit 3  (empty)"])
    asked = []
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda _t, text, **k: asked.append(text)
                        or ("Outfit 1" in text if "wears now" in text else False))
    with testing.game_closed():
        made = actions.copy_outfit(window, page.chosen(), page.found[1])
    assert made is not None
    assert "into outfit 3 and wear it" in made.what
    assert "keeping what it wore in outfit 1" in made.what
    assert any("Keep it in Outfit 1" in text for text in asked)
    second = _page(window, slot=2)
    assert outfits.parts(second.found[0].look) == ["B", "X"]          # worn
    assert outfits.parts(second.found[3].look) == ["B", "X"]          # kept in outfit 3
    assert outfits.parts(second.found[1].look) == ["HEAD_A"]          # what it wore, kept


def test_only_wear_it_and_one_slot_go_together(window, monkeypatch):
    page = _page(window)
    seen = {}
    monkeypatch.setattr(actions, "choose", lambda _p, _a, question, names, **_k: next(
        i for i, n in enumerate(names) if n.startswith("Second")))

    def choose_many(_p, _a, question, names, allowed, **_k):
        seen["question"] = question
        seen["ok"] = [allowed([0]), allowed([2]), allowed([0, 2]), allowed([1, 2]),
                      allowed([0, 1, 2]), allowed([])]
        return None
    monkeypatch.setattr(actions, "choose_many", choose_many)
    with testing.game_closed():
        assert actions.copy_outfit(window, page.chosen(), page.found[1]) is None
    assert "Ctrl+click" in seen["question"]
    assert seen["ok"] == [True, True, True, False, False, False]


def test_with_no_empty_slot_it_asks_before_replacing_what_it_wears(window, monkeypatch):
    page = _page(window)
    _to_second(monkeypatch, [0])
    monkeypatch.setattr(outfits, "to_keep", lambda root, besides=None: ("lost", None))
    asked = []
    monkeypatch.setattr(messagebox, "askokcancel",
                        lambda _t, text, **k: asked.append(text) or False)
    with testing.game_closed():
        assert actions.copy_outfit(window, page.chosen(), page.found[1]) is None
    assert not window.held
    assert "no empty outfit slot" in asked[0]


def test_nothing_is_asked_when_a_slot_holds_what_it_wears_already(window, monkeypatch):
    page = _page(window)
    _to_second(monkeypatch, [0])
    monkeypatch.setattr(outfits, "to_keep", lambda root, besides=None: ("kept", None))
    asked = []
    monkeypatch.setattr(messagebox, "askyesnocancel",
                        lambda _t, text, **k: asked.append(text) or False)
    monkeypatch.setattr(messagebox, "askokcancel", lambda *a, **k: pytest.fail("asked"))
    with testing.game_closed():
        made = actions.copy_outfit(window, page.chosen(), page.found[1])
    assert made is not None and "keeping" not in made.what
    assert not any("wears now" in text for text in asked)


def test_the_list_says_when_a_pick_cannot_be_done_together(window, monkeypatch):
    import tkinter as tk
    from tkinter import ttk
    got = {}

    def wait(win):
        frame = win.winfo_children()[0]
        box = next(w for w in frame.winfo_children() if isinstance(w, tk.Listbox))
        note = next(w for w in frame.winfo_children()
                    if isinstance(w, ttk.Label) and str(w.cget("style")) == "Danger.TLabel")
        ok = next(w for w in frame.winfo_children()
                  if isinstance(w, ttk.Button) and str(w.cget("style")) == "Accent.TButton")
        box.selection_clear(0, "end")
        box.selection_set(1)
        box.selection_set(2)                            # two slots: not together
        ok.invoke()
        got["note"] = str(note.cget("text"))
        got["open"] = bool(win.winfo_exists())
        box.selection_clear(0, "end")
        box.selection_set(0)
        box.selection_set(2)                            # wear it and a slot
        ok.invoke()
    monkeypatch.setattr(window, "wait_window", wait)
    monkeypatch.setattr(tk.Toplevel, "grab_set", lambda self: None)
    picked = actions.choose_many(window, window, "Wear it?", ["Wear it now", "Into 1", "Into 2"],
                                 lambda p: len(p) == 1 or (len(p) == 2 and p[0] == 0),
                                 title="Copy outfit")
    assert picked == [0, 2]
    assert got["open"] and "cannot be done together" in got["note"]


def test_back_returns_to_the_save_shown_before(window):
    """After switching saves on the Outfits page, Back goes to the save shown before. Forward goes
    to the later one again."""
    page = _page(window, slot=1)
    window.update()
    _page(window, slot=2)
    assert page.chosen().slot == 2
    window.go_back()
    assert window.current == "outfits" and page.chosen().slot == 1
    assert "Best" in [w.cget("text") for t in page.tiles for w in _labels(t)]   # First's
    window.go_forward()
    assert page.chosen().slot == 2


def test_picking_the_save_shown_again_is_no_step(window):
    page = _page(window, slot=1)
    before = list(window.backward)
    _page(window, slot=1)
    assert window.backward == before


def _menu_entries(menu):
    return [(menu.entrycget(i, "label"), menu.entrycget(i, "state"))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"]


def test_a_stored_outfit_s_menu_clears_it_after_asking(window, monkeypatch):
    """Clear an outfit: its own question; Undo takes it back."""
    page = _page(window, slot=1)
    entries = dict(_menu_entries(page.tile_menu(1)))                # Outfit 1: "Best"
    assert entries["Clear outfit..."] == "normal"
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(messagebox, "askokcancel", lambda *a, **k: asked.append(a[1]) or True)
    with testing.game_closed():
        page.clear(1)
    assert len(window.held) == 1 and "clear outfit 1" in window.held.changes[-1].what
    assert asked and "outfit slot 1" in asked[-1]
    page.read()                                             # as held
    assert page.found[1].empty


def test_wearing_now_has_no_clear_and_an_empty_slot_is_greyed(window):
    page = _page(window, slot=1)
    labels = [label for label, _s in _menu_entries(page.tile_menu(0))]
    assert not any(label.startswith("Clear outfit") for label in labels)
    entries = _menu_entries(page.tile_menu(2))                       # Outfit 2: empty
    (clear,) = [e for e in entries if e[0].startswith("Clear outfit")]
    assert clear == ("Clear outfit...: the slot is empty", "disabled")
