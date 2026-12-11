"""An outfit to a file and back: right-click an outfit on the Outfits page for Export to a
file... and Import from a file..., side by side. The file is an asset's file of the kind
"outfit" (.sco); one is checked as an asset's file is (a value of a kind the save never holds there, a part the game data does
not know; a file of another game version fitted after a question). Made-up saves in temp
folders; no real dialog opens."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import outfits, share
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions, finder, messagebox

from .test_gui import close, open_app, pump
from .test_play_unlocks import data_root


def look(*parts):
    """A look as the game keeps one, with a colour, a texture option and a bone scale (an empty
    slot's lists are empty)."""
    full = bool(parts)
    return {"DescriptorGroups": [f"^{p}" for p in parts], "PaletteID": "^",
            "Colours": [{"Palette": {"Palette": "^Custom_Head", "ColourAlt": "^Primary"},
                         "Colour": [1.0, 0.5, 0.0, 1.0]}] if full else [],
            "TextureOptions": [{"TextureOptionGroupName": "^HEAD_ASTRO",
                                "TextureOptionName": "^HELMET_0"}] if full else [],
            "BoneScales": [{"BoneName": "^HEADPOSE", "Scale": 0.0}] if full else [],
            "Scale": 1.0}


def a_save(name, wears=("HEAD_A",), stored=(("HEAD_B", "TORSO_B"),) + ((),) * 5, names=None):
    ccd = [{"SelectedPreset": "^", "CustomData": look(*wears)}] + [
        {"SelectedPreset": "^", "CustomData": look()} for _ in range(25)]
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "Units": 5, "CharacterCustomisationData": ccd,
        "Outfits": [look(*p) for p in stored], "OutfitNames": list(names or ["Best"] + [""] * 5),
        "KnownSpecials": []}}}


def _root(save):
    return json.loads(api.dumps_named(save))


# --- the file --------------------------------------------------------------------------------

def _file(name="Best", base=4233, entry=None):
    return share.export_outfit(_root(look("HEAD_B", "TORSO_B")) if entry is None else entry,
                               name, base)


def test_an_outfit_file_holds_its_look_and_name_and_reads_back():
    data = _file()
    doc = json.loads(data)
    assert doc["kind"] == "outfit" and doc["version"] == share.VERSION
    shared = share.read_outfit(data)
    assert shared.name == "Best" and shared.base_version == 4233
    assert outfits.parts(shared.look) == ["HEAD_B", "TORSO_B"]
    assert share.outfit_file_name("Teal Keepsake") == "outfit-Teal-Keepsake.sco"
    assert share.outfit_file_name("") == "outfit.sco"
    assert share.own_file("outfit-Best.sco")


def test_an_outfit_file_and_an_asset_file_each_say_where_they_go():
    with pytest.raises(EditError, match="Outfits page"):
        share.read_shared(_file())
    ship = json.dumps({"format": share.FORMAT, "version": 1, "kind": "ship", "name": "",
                       "game": {"base_version": 4233}, "entry": {}}).encode()
    with pytest.raises(EditError, match="holds a ship, not an outfit"):
        share.read_outfit(ship)


@pytest.mark.parametrize("change,words", [
    (lambda d: d.update(version=share.VERSION + 1), "newer Savecraft"),
    (lambda d: d.update(entry=_root(look())), "damaged"),               # an empty slot
    (lambda d: d["entry"].update({next(iter(json.loads(api.dumps_named(
        {"DescriptorGroups": 0})))): "^HEAD_B"}), "damaged"),           # parts not a list
    (lambda d: d["entry"].update({"UID": "123"}), "ownership"),
    (lambda d: d.update(name="bad\x07name"), "name"),
    (lambda d: d.update(format="other"), "not an outfit file"),
])
def test_a_damaged_or_foreign_outfit_file_is_refused_saying_why(change, words):
    doc = json.loads(_file())
    change(doc)
    with pytest.raises(EditError, match=words):
        share.read_outfit(json.dumps(doc).encode())


# --- putting it in ---------------------------------------------------------------------------

def test_a_file_s_outfit_goes_into_the_slot_with_its_name():
    target = _root(a_save("Second", stored=((),) * 6, names=[""] * 6))
    edit = share.import_outfit(share.read_outfit(_file()), target, slot=2)
    assert edit.what == "put the outfit 'Best' in from a file, into outfit 3" and not edit.ask
    after = api.parse_text(api.edit_text(api.dumps(target), list(edit.changes)))
    found = outfits.outfits_of(after)[3]
    assert outfits.parts(found.look) == ["HEAD_B", "TORSO_B"] and found.name == "Best"


def test_a_value_of_another_kind_than_the_save_keeps_is_refused():
    """Compared at every level with what the save keeps under each name (a bone's scale as
    text, where the save keeps a number)."""
    odd = look("HEAD_B")
    odd["BoneScales"][0]["Scale"] = "big"
    odd = _root(odd)
    target = _root(a_save("Second"))
    shared = share.read_outfit(_file(entry=odd))
    with pytest.raises(EditError, match="Scale|shape"):
        share.import_outfit(shared, target, slot=2)


def test_a_part_the_game_data_does_not_know_is_refused(monkeypatch):
    from nms_savecraft import pictures
    monkeypatch.setattr(pictures, "known_parts", lambda data: frozenset({"HEAD_B"}))
    shared = share.read_outfit(_file())
    with pytest.raises(EditError, match=r"does not know \(TORSO_B\)"):
        share.import_outfit(shared, _root(a_save("Second")), slot=2, data=object())
    monkeypatch.setattr(pictures, "known_parts", lambda data: frozenset())   # it cannot tell
    assert share.import_outfit(shared, _root(a_save("Second")), slot=2).changes


def test_a_file_of_another_game_version_is_fitted_and_asks_first():
    """As Import from a file fits an asset's: a field the save keeps and the file lacks comes
    from an empty slot, one the save keeps nowhere is left out; the question says so."""
    older = _root(look("HEAD_B", "TORSO_B"))
    older.pop(next(iter(json.loads(api.dumps_named({"BoneScales": 0})))))
    older[next(iter(json.loads(api.dumps_named({"LongGoneField": 0}))))] = 7
    shared = share.read_outfit(_file(entry=older, base=4232))
    target = _root(a_save("Second", stored=((),) * 6, names=[""] * 6))
    with pytest.raises(EditError):              # not fitted: not the shape this save keeps
        share.import_outfit(shared, target, slot=2)
    edit = share.import_outfit(shared, target, slot=2, upgrade=True)
    assert edit.ask.startswith("That file is from an older game version")
    assert "(1 field added, 1 dropped)" in edit.ask
    after = api.parse_text(api.edit_text(api.dumps(target), list(edit.changes)))
    assert set(outfits.outfits_of(after)[3].look) == set(_root(look()))


# --- the Outfits page ------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from nms_savecraft import config
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, a_save("First"), name="First", saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, a_save("Second", stored=((),) * 6, names=[""] * 6),
                             name="Second", saved_at=1_790_000_100)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": [], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data_root(tmp_path / "nmsdata"))),
                       folders=[live], cache_dir=tmp_path / "cache", history=False,
                       watch=False, vault_root=tmp_path / "vault")
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        try:
            yield win
        finally:
            close(win)


def _page(window, slot):
    page = window.show("outfits")
    page.save_box.current(next(i for i, s in enumerate(page.saves) if s.place.slot == slot))
    page._picked()
    return page


def _entries(menu):
    return [(menu.entrycget(i, "label"), menu.entrycget(i, "state"))
            for i in range(menu.index("end") + 1) if menu.type(i) == "command"]


def test_the_menu_has_export_and_import_together_an_empty_slot_greys_export(window):
    page = _page(window, 1)
    labels = [label for label, _s in _entries(page.tile_menu(1))]
    assert labels == ["Copy to another save...", "Export to a file...", "Import from a file...",
                      "Clear outfit..."]
    empty = dict(_entries(page.tile_menu(2)))
    assert empty["Export to a file...: the slot is empty"] == "disabled"
    assert empty["Import from a file..."] == "normal"


def _export(window, monkeypatch, tmp_path, n=1):
    path = tmp_path / "out" / "mine.sco"
    path.parent.mkdir()
    asked = {}
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename",
                        lambda **k: asked.update(k) or str(path))
    page = _page(window, 1)
    page.export(n)
    return path, asked


def test_an_outfit_goes_to_a_file_and_into_another_save_s_slot(window, monkeypatch, tmp_path):
    path, asked = _export(window, monkeypatch, tmp_path)
    assert asked["initialfile"] == "outfit-Best.sco" and path.exists()
    assert share.read_outfit(path.read_bytes()).name == "Best"
    monkeypatch.setattr(actions.filedialog, "askopenfilename", lambda **k: str(path))
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)   # no unlocks
    page = _page(window, 2)
    with testing.game_closed():
        page.import_into(3)                                 # Outfit 3
    assert len(window.held) == 1
    assert window.held.changes[0].what == "put the outfit 'Best' in from a file, into outfit 3"
    page.read()                                             # as held
    assert outfits.parts(page.found[3].look) == ["HEAD_B", "TORSO_B"]
    assert page.found[3].name == "Best"


def test_import_on_wearing_now_wears_it_and_keeps_what_it_wore(window, monkeypatch, tmp_path):
    path, _asked = _export(window, monkeypatch, tmp_path)
    monkeypatch.setattr(actions.filedialog, "askopenfilename", lambda **k: str(path))
    asked = []
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda _t, text, **k: asked.append(text)
                        or "wears now" in text)            # keep it; no unlocks
    page = _page(window, 2)
    with testing.game_closed():
        page.import_into(0)                                 # Wearing now
    (change,) = window.held.changes
    assert change.what == ("wear the outfit 'Best', put in from a file, keeping what it wore "
                           "in outfit 1")
    page.read()
    assert outfits.parts(page.found[0].look) == ["HEAD_B", "TORSO_B"]
    assert outfits.parts(page.found[1].look) == ["HEAD_A"]


def test_a_file_of_an_older_game_version_asks_before_it_goes_in(window, monkeypatch, tmp_path):
    path, _asked = _export(window, monkeypatch, tmp_path)
    doc = json.loads(path.read_bytes())
    doc["game"]["base_version"] = 4232                     # 7.12: the save is 7.13's
    doc["entry"].pop(next(iter(json.loads(api.dumps_named({"BoneScales": 0})))))
    path.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(actions.filedialog, "askopenfilename", lambda **k: str(path))
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or True)
    page = _page(window, 2)
    with testing.game_closed():
        page.import_into(3)
    assert any("older game version" in t and "1 field added" in t for t in asked)
    assert len(window.held) == 1


def test_an_asset_file_on_the_outfits_page_says_where_it_goes(window, monkeypatch, tmp_path):
    path = tmp_path / "ship.sco"
    path.write_text(json.dumps({"format": share.FORMAT, "version": 1, "kind": "ship",
                                "name": "", "game": {"base_version": 4233}, "entry": {}}),
                    encoding="utf-8")
    monkeypatch.setattr(actions.filedialog, "askopenfilename", lambda **k: str(path))
    told = []
    monkeypatch.setattr(messagebox, "showinfo", lambda _t, text, **k: told.append(text))
    page = _page(window, 2)
    with testing.game_closed():
        page.import_into(3)
    assert not window.held and "Assets page" in told[0]


def test_the_search_box_finds_both():
    names = [s.name for s in finder.matches("export outfit")]
    assert names[0] == "Export outfit to a file..."
    assert [s.name for s in finder.matches("import outfit")][0] == "Import outfit from a file..."


# --- names and empty slots --------------------------------------------------------------------

@pytest.mark.parametrize("name,ok", [("x" * 31, True), ("x" * 32, False), ("é" * 15, True),
                                     ("é" * 16, False), ("  ", False)])
def test_an_outfit_s_name_follows_the_rules_of_a_rename(name, ok):
    """OutfitNames keeps at most 31 bytes: a longer name is refused, as an
    asset's in a file is."""
    doc = json.loads(_file())
    doc["name"] = name
    data = json.dumps(doc).encode()
    if ok:
        assert share.read_outfit(data).name == name
    else:
        with pytest.raises(EditError, match="not one the game takes"):
            share.read_outfit(data)


def _without(entry, field):
    entry.pop(next(iter(json.loads(api.dumps_named({field: 0})))))
    return entry


def test_with_no_empty_slot_a_field_comes_as_an_empty_slot_never_from_another_outfit():
    """The bone scales of Outfit 1 came along. Every slot holds an outfit with
    a bone scale; the file's lacks them and gets an empty slot's (none)."""
    shared = share.read_outfit(_file(entry=_without(_root(look("HEAD_B")), "BoneScales"),
                                      base=4232))
    full = _root(a_save("Full", stored=(("HEAD_C",),) * 6, names=["A"] * 6))
    edit = share.import_outfit(shared, full, slot=2, upgrade=True)
    after = api.parse_text(api.edit_text(api.dumps(full), list(edit.changes)))
    assert api.items(outfits.outfits_of(after)[3].look, "BoneScales") == []
    assert "(1 field added, 0 dropped)" in edit.ask


def test_a_field_no_empty_slot_can_give_is_refused_naming_it():
    raw = a_save("Full", stored=(("HEAD_C",),) * 6, names=["A"] * 6)
    psd = raw["BaseContext"]["PlayerStateData"]
    for held in [*psd["Outfits"], *(e["CustomData"] for e in psd["CharacterCustomisationData"])]:
        held["NewField"] = 1                            # a field of a newer game version
    shared = share.read_outfit(_file(base=4232))
    key = next(iter(json.loads(api.dumps_named({"NewField": 0}))))
    with pytest.raises(EditError, match=f"lacks its {key}"):
        share.import_outfit(shared, _root(raw), slot=2, upgrade=True)


def test_a_filled_slot_is_asked_about_first_naming_the_outfit_it_replaces():
    target = _root(a_save("First"))                     # Outfit 1: "Best"
    other = share.read_outfit(_file(name="Other", entry=_root(look("HEAD_C"))))
    edit = share.import_outfit(other, target, slot=0)
    assert edit.ask.startswith("Outfit 1 holds the outfit 'Best', which the file's outfit "
                               "replaces.") and edit.ask.endswith("Put it in?")
    assert not share.import_outfit(other, target, slot=2).ask      # an empty one: none


def test_import_onto_a_filled_slot_asks_and_no_keeps_it(window, monkeypatch, tmp_path):
    path, _asked = _export(window, monkeypatch, tmp_path)
    doc = json.loads(path.read_bytes())
    doc["name"] = "Other"
    path.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(actions.filedialog, "askopenfilename", lambda **k: str(path))
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda _t, text, **k: asked.append(text) or False)
    page = _page(window, 1)
    with testing.game_closed():
        page.import_into(1)                                 # Outfit 1: "Best"
    assert any("Outfit 1 holds the outfit 'Best'" in t for t in asked)
    assert not window.held
