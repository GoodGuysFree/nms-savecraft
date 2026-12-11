"""Two features:

- user need 42: unlock a squadron pilot slot on its own, without copying or moving a pilot into
  it: the next locked slot, as the game sells them; the Saves page's Unlock a pilot slot.
- user need 33: a companion egg's asset card names its ancestor: the companion of the same save
  whose creature the egg carries, all its seeds alike; with several of its line, the
  earliest-born, as likely.
Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import copies, saveindex
from nms_savecraft.edits import EditError

from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixtures

PSD = ("BaseContext", "PlayerStateData")


# --- a squadron pilot slot unlocked on its own ----------------------------------------------

def _squadron(flags):
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"]["SquadronUnlockedPilotSlots"] = list(flags)
    return testing.obfuscated(raw)


def _after(root, edit):
    import json
    return api.parse_text(api.edit_text(json.dumps(root, ensure_ascii=False).encode(
        "utf-8", "surrogateescape"), list(edit.changes)))


def test_the_next_locked_pilot_slot_is_unlocked():
    root = _squadron([True, True, False, False])
    edit = copies.unlock_pilot_slot(root)
    assert edit.what == "unlock squadron pilot slot 3"
    after = _after(root, edit)
    assert api.items(api.get(after, "BaseContext", "PlayerStateData"),
                     "SquadronUnlockedPilotSlots") == [True, True, True, False]


def test_with_every_pilot_slot_unlocked_it_says_so():
    with pytest.raises(EditError, match="unlocked already"):
        copies.unlock_pilot_slot(_squadron([True, True]))


def test_the_saves_page_unlocks_a_pilot_slot(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    raw = save("First")
    raw["BaseContext"]["PlayerStateData"]["SquadronUnlockedPilotSlots"] = [True, False]
    testing.write_steam_save(live, 1, raw, name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            app = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        app.withdraw()
        try:
            assert pump(app, lambda: app.snapshot is not None)
            page = app.show("saves")
            app.update()
            iid = next(i for i, r in page.rows.items() if r.place.slot == 1)
            page.tree.selection_set(iid)
            page._buttons()
            assert page.pilot_btn.instate(["!disabled"])
            assert page.pilot_btn.cget("text") == "Unlock a pilot slot"
            first = app.snapshot
            page.pilot_btn.invoke()
            assert pump(app, lambda: app.snapshot is not first and not app._loading)
            assert app.held.changes[-1].what == "unlock squadron pilot slot 2"
        finally:
            close(app)


# --- an egg's card names its ancestor ---------------------------------------------------------

SEEDS = {"CreatureSeed": [True, "0x11"], "CreatureSecondarySeed": [True, "0x22"],
         "SpeciesSeed": "0x33", "GenusSeed": "0x44", "ColourBaseSeed": [True, "0x55"],
         "BoneScaleSeed": [True, "0x66"], "UA": 1234}


def _pet(name, born, **seeds):
    return {"CreatureID": "^QUAD_PET", "CustomName": name, "BirthTime": born,
            **{**SEEDS, **seeds}}


def _family():
    raw = save("First")
    psd = raw["BaseContext"]["PlayerStateData"]
    psd["Pets"] = [_pet("Younger", 200), _pet("Elder", 100),
                   _pet("Stranger", 50, CreatureSeed=[True, "0x99"])]
    psd["Eggs"] = [{"CreatureID": "^QUAD_PET", "CustomName": "Speckled", "LastEggTime": 300,
                    **SEEDS}]
    return raw


def test_the_index_keeps_a_companion_s_and_an_egg_s_line():
    root = testing.obfuscated(_family())
    assets = list(api.assets_of(root)) if hasattr(api, "assets_of") else None
    if assets is None:
        pytest.skip("the core lists assets otherwise")
    kept = saveindex.stats_of(root, assets)
    egg = next(a for a in assets if a.kind == "egg")
    line = dict(kept[saveindex.name_key(egg) + saveindex.LINEAGE])
    assert line["CreatureSeed"] == 0x11 and line["UA"] == 1234
    elder = next(a for a in assets if a.kind == "companion" and a.name == "Elder")
    assert dict(kept[saveindex.name_key(elder) + saveindex.LINEAGE])["BirthTime"] == 100


def test_an_egg_s_card_names_the_earliest_born_of_its_line(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    testing.write_steam_save(live, 1, _family(), name="First", saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            app = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        app.withdraw()
        try:
            assert pump(app, lambda: app.snapshot is not None)
            page = app.show("assets")
            egg = next(c for c in app.snapshot.index.copies
                       if c.asset.kind == "egg" and c.place.slot == 1)
            page.show_copy(egg)
            app.update()
            words = _texts(page.detail)
            assert "Ancestor" in words
            assert "Elder" in words and "2 companions of its line" in words
            assert "Stranger" not in words and "Younger" not in words
        finally:
            close(app)


def _texts(widget) -> str:
    out, todo = [], [widget]
    while todo:
        w = todo.pop()
        todo.extend(w.winfo_children())
        try:
            out.append(str(w.cget("text")))
        except Exception:               # a widget without text
            pass
        if w.winfo_class() == "Text":
            out.append(w.get("1.0", "end"))
    return "\n".join(out)
