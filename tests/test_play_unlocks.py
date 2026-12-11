"""In-play unlocks on the Unlocks page (game data 1.9.0 ``rules.unlocks``; the same page,
new kinds): appearance and Autophage
parts, Colossus parts, fishing floats, banners and freighter colours earned in play, known per
save in the context the game plays, unlocked in that save as a held change. Made-up data."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import gamedata, rewards
from nms_savecraft.edits import EditError

from .test_gamedata import TABLES
from .test_gui import close, open_app, pump, save

PART = {"kind": "part", "places": ["Player"], "set": "BUILDER_HEAD", "group": "B", "hidden": False}
UNLOCKS = {
    "BUI_HEAD_7": {"list": "KnownSpecials", "item_table": "items.product", "unlocks": [PART],
                   "sources": [{"type": "shop", "id": "BuilderShop",
                                "list": "AlwaysPresentProducts"},
                               {"type": "reward", "table": "GenericTable", "id": "R_BUI_PARTS"}],
                   "rewards_page": False},
    "SPEC_FISH_HAT3": {"list": "KnownSpecials", "item_table": "items.product",
                       "unlocks": [dict(PART, set="ASTRO_HEAD")],
                       "sources": [{"type": "title", "id": "T_FISHCASH"}], "rewards_page": False},
    "SPEC_FISH_BOB3": {"list": "KnownSpecials", "item_table": "items.product",
                       "unlocks": [dict(PART, places=["FishingRod"], set="FISHING_FLOAT")],
                       "sources": [{"type": "title", "id": "T_FISHCASH"}], "rewards_page": False},
    "TRUCK_WHEELS02": {"list": "KnownSpecials", "item_table": "items.product",
                       "unlocks": [dict(PART, places=["Vehicle_Truck"], set="ROVERWHEELS")],
                       "sources": [{"type": "title", "id": "T_RECYCLE4"}], "rewards_page": False},
    "TRUCK_PAINT02": {"list": "KnownSpecials", "item_table": "items.product",
                      "unlocks": [{"kind": "texture", "texture_options": "VEHICLE_TRUCK",
                                   "option": 1}],
                      "sources": [{"type": "title", "id": "T_RECYCLE8"}], "rewards_page": False},
    "BANNER_SPOOKY": {"list": "KnownSpecials", "item_table": "items.product",
                      "unlocks": [{"kind": "banner", "banner": "SPOOKY"}],
                      "sources": [{"type": "shop", "id": "Scrap", "list": "AlwaysPresentProducts"}],
                      "rewards_page": False},
    "FREIGHT_RED": {"list": "KnownProducts", "item_table": "items.product",
                    "unlocks": [{"kind": "colour", "palette": "FREIGHTER", "index": 3}],
                    "sources": [{"type": "tree", "id": "FreighterTech"}], "rewards_page": False},
    "BANNER_NMSA": {"list": "KnownSpecials", "item_table": "items.product",
                    "unlocks": [{"kind": "banner", "banner": "NMSA"}], "sources": [],
                    "rewards_page": False, "never_write": True,
                    "never_write_reason": "no source in the game data"},
    "SHIP_RED": {"list": "KnownSpecials", "item_table": "items.product",
                 "unlocks": [{"kind": "ship-trail", "tech": "T_SHIP_RED", "tech_list": "KnownTech"}],
                 "sources": [{"type": "rewards.specials"}], "rewards_page": True},
}
NAMES = {"BUI_HEAD_7": "Casing of the Hunt", "SPEC_FISH_HAT3": "Shrimp Tank",
         "SPEC_FISH_BOB3": "Bobber-Gek", "TRUCK_WHEELS02": "Off-Road Wheels",
         "TRUCK_PAINT02": "Weathered Finish", "BANNER_SPOOKY": "Appalling Banner",
         "FREIGHT_RED": "Red", "BANNER_NMSA": "NMSA Banner", "SHIP_RED": "Red Starship Trail"}


def _tables() -> dict:
    tables = json.loads(json.dumps(TABLES))
    tables["items.product"].update({k: {"kind": "product", "icon": None, "retired": False,
                                        "game": {"NameLower": f"{k}_L"}} for k in NAMES})
    tables["text.english"].update({f"{k}_L": v for k, v in NAMES.items()})
    tables["items.product"]["BUI_HEAD_7"]["icon"] = "head7"        # an unlock's item icon
    tables["text.english"]["T_FISHCASH_NAME"] = "%NAME%, Fishmonger"     # the player's name
    tables["rewards.titles"]["T_FISHCASH"] = {"game": {"ID": "T_FISHCASH"}, "name_id": "T_FISHCASH_NAME"}
    tables["rules.unlocks"] = UNLOCKS
    # one record per bit, the plain glyph and the dial pad's tablet
    tables["assets.portal_glyphs"] = {str(i): {"bit": i, "hex": "0123456789ABCDEF"[i],
                                               "icon": f"glyph{i}", "alt_icon": f"tablet{i}"}
                                      for i in range(16)}
    return tables


def _png() -> bytes:
    """A 2x2 grey PNG, so Tk can read each tablet."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = (bytes([0]) + bytes([64, 64, 64, 255]) * 2) * 2
    return (bytes.fromhex("89504e470d0a1a0a")
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PNG = _png()


def data_root(root: Path) -> Path:
    """The test game data (test_gamedata's) with rules.unlocks and its items."""
    for build, release, bases in (("100", "7.12", [4232]), ("200", "7.13", [4233])):
        meta = {}
        for name, records in _tables().items():
            shard = f"tables/{name}/{build}{name.replace('.', '')[:8]}.json"
            (root / shard).parent.mkdir(parents=True, exist_ok=True)
            (root / shard).write_text(json.dumps({"format": 1, "table": name, "records": records}),
                                      encoding="utf-8")
            meta[name] = {"key": "id", "count": len(records), "status": "complete", "shards": [shard]}
        (root / "sets" / build).mkdir(parents=True)
        (root / "sets" / build / "set.json").write_text(json.dumps({
            "format": 1, "set": build, "game": {"release": release, "base_versions": bases},
            "tables": meta}), encoding="utf-8")
    (root / "icons" / "128").mkdir(parents=True)
    for name in [f"tablet{i}" for i in range(16)] + ["head7", "abc"]:
        (root / "icons" / "128" / f"{name}.png").write_bytes(PNG)
    return root


@pytest.fixture
def data(tmp_path):
    return gamedata.GameData(data_root(tmp_path / "nmsdata"), "200")


def _plain_psd(specials=(), products=()):
    return {"KnownSpecials": [f"^{s}" for s in specials],
            "KnownProducts": [f"^{p}" for p in products]}


def _psd(specials=(), products=()):
    """As a save holds it: its field names hashed."""
    return testing.obfuscated(_plain_psd(specials, products))


# --- the list ------------------------------------------------------------------------------------

def test_in_play_unlocks_are_listed_by_kind_with_where_they_come_from(data):
    found = {r.id: r for r in rewards.rewards_of(data, None, None, play_psd=_psd())
             if r.kind in rewards.PLAY_KINDS and r.kind != "glyphs"}
    assert {k: r.kind for k, r in found.items()} == {
        "BUI_HEAD_7": "autophage", "SPEC_FISH_HAT3": "appearance", "SPEC_FISH_BOB3": "floats",
        "TRUCK_WHEELS02": "colossus", "TRUCK_PAINT02": "colossus", "BANNER_SPOOKY": "banners",
        "FREIGHT_RED": "colours"}        # never one never to write, nor one the rewards list
    assert found["BUI_HEAD_7"].name == "Casing of the Hunt"
    assert found["BUI_HEAD_7"].source == "Autophage trader"
    assert found["SPEC_FISH_HAT3"].source == "Title: Fishmonger"
    assert found["FREIGHT_RED"].source == "The Anomaly"
    assert found["FREIGHT_RED"].list == "KnownProducts"


def test_an_in_play_unlock_is_known_in_the_save_or_not(data):
    play = _psd(specials=["BUI_HEAD_7"], products=["FREIGHT_RED"])
    found = {r.id: r for r in rewards.rewards_of(data, None, None, play_psd=play)
             if r.kind in rewards.PLAY_KINDS}
    assert found["BUI_HEAD_7"].status == rewards.KNOWN and found["BUI_HEAD_7"].unlocked
    assert found["FREIGHT_RED"].status == rewards.KNOWN
    assert found["SPEC_FISH_HAT3"].status == rewards.UNKNOWN
    assert not any(r.claimable for r in found.values())


def test_older_game_data_lists_no_in_play_unlocks(tmp_path):
    from .test_gamedata import build_root
    old = gamedata.GameData(build_root(tmp_path / "old"), "200")
    assert not [r for r in rewards.rewards_of(old, None, None, play_psd=_psd())
                if r.kind in rewards.PLAY_KINDS and r.kind != "glyphs"]   # glyphs: the save's


# --- the write -----------------------------------------------------------------------------------

def _root(active="base", specials=()):
    root = save("First")
    root["BaseContext"]["PlayerStateData"].update(_plain_psd(specials=specials))
    if active == "expedition":
        root["ActiveContext"] = "Season"
        root["ExpeditionContext"] = {"PlayerStateData": _plain_psd()}
    return testing.obfuscated(root)


def _after(root, edit):
    text = api.edit_text(json.dumps(root).encode("utf-8"), list(edit.changes))
    return api.parse_text(text)


def test_an_unlock_in_a_save_adds_each_id_once_to_its_list(data):
    root = _root(specials=["SPEC_FISH_HAT3"])
    chosen = [r for r in rewards.rewards_of(data, None, None, play_psd=_psd())
              if r.id in ("BUI_HEAD_7", "SPEC_FISH_HAT3", "FREIGHT_RED")]
    edit = rewards.learn(root, chosen)
    after = api.get(_after(root, edit), "BaseContext", "PlayerStateData")
    assert api.get(after, "KnownSpecials") == ["^SPEC_FISH_HAT3", "^BUI_HEAD_7"]
    assert api.get(after, "KnownProducts") == ["^FREIGHT_RED"]
    assert edit.what.startswith("unlock 2 items in this save")


def test_an_unlock_in_a_save_on_an_expedition_goes_to_the_expedition(data):
    root = _root(active="expedition")
    chosen = [r for r in rewards.rewards_of(data, None, None, play_psd=_psd())
              if r.id == "BUI_HEAD_7"]
    after = _after(root, rewards.learn(root, chosen))
    assert api.get(after, "ExpeditionContext", "PlayerStateData", "KnownSpecials") == ["^BUI_HEAD_7"]
    assert api.get(after, "BaseContext", "PlayerStateData", "KnownSpecials") == []


def test_nothing_new_or_a_never_write_id_is_refused(data):
    root = _root(specials=["BUI_HEAD_7"])
    known = [r for r in rewards.rewards_of(data, None, None, play_psd=_psd())
             if r.id == "BUI_HEAD_7"]
    with pytest.raises(EditError):
        rewards.learn(root, known)
    never = rewards.Reward("banners", "BANNER_NMSA", "NMSA Banner", False, None,
                           list="KnownSpecials")
    with pytest.raises(EditError):
        rewards.learn(root, [never], data)


# --- the page ------------------------------------------------------------------------------------

@pytest.fixture
def world(tmp_path):
    live = tmp_path / "st_76561198000000001"
    root = save("First")
    root["BaseContext"]["PlayerStateData"].update(_plain_psd(specials=["SPEC_FISH_HAT3"]))
    testing.write_steam_save(live, 1, root, name="First", saved_at=1_790_000_000)
    testing.write_account(live, {"UserSettingsData": {
        "UnlockedSeasonRewards": [], "UnlockedTitles": [], "UnlockedSpecials": [],
        "UnlockedTwitchRewards": []}})
    api.create_vault(tmp_path / "vault")
    return live, data_root(tmp_path / "nmsdata"), tmp_path / "vault"


def _window(live, data, vault, tmp_path):
    from nms_savecraft import config
    window = open_app(settings=config.Settings(game_data=str(data)), folders=[live],
                      cache_dir=tmp_path / "cache", history=False, watch=False, vault_root=vault)
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None)
    return window


def _row(page, name):
    return next(i for i in page.tree.get_children() if page.tree.set(i, "name") == name)


def test_the_page_lists_in_play_unlocks_with_their_kind_source_and_state(world, tmp_path):
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            assert page.kinds.item("autophage", "values")[0].strip() == "Autophage parts"
            row = _row(page, "Casing of the Hunt")
            assert (page.tree.set(row, "kind"), page.tree.set(row, "source"),
                    page.tree.set(row, "status")) == ("Autophage parts", "Autophage trader",
                                                      rewards.UNKNOWN)
            assert page.tree.set(_row(page, "Shrimp Tank"), "status") == rewards.KNOWN
        finally:
            close(window)


def test_unlocking_in_a_save_is_offered_now_the_game_takes_it(world, tmp_path):
    """The in-game check passed (2026-11-20: Casing of the Hunt, added to KnownSpecials, was
    offered in the appearance modifier; the game kept it on saving)."""
    live, data, vault = world
    assert rewards.IN_PLAY_WRITES is True
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            row = _row(page, "Casing of the Hunt")
            page.tree.selection_set([row])
            assert page._unlock_entry(page._chosen_rewards()) == ("Unlock in this save", True)
        finally:
            close(window)


def test_unlocking_in_a_save_waits_for_the_in_game_check(world, tmp_path, monkeypatch):
    """The in-game check comes first: until then it is not offered."""
    live, data, vault = world
    monkeypatch.setattr(rewards, "IN_PLAY_WRITES", False)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.selection_set([_row(page, "Casing of the Hunt")])
            assert page._unlock() is None and not window.held
        finally:
            close(window)


def test_an_unlock_in_a_save_is_held_then_written_by_apply(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions, dots
    live, data, vault = world
    monkeypatch.setattr(rewards, "IN_PLAY_WRITES", True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            page.tree.selection_set([_row(page, "Casing of the Hunt")])
            made = page._unlock()
            assert made is not None and len(window.held) == 1
            row = _row(page, "Casing of the Hunt")
            assert page.tree.set(row, "status") == rewards.PENDING
            # its icon with the dot on it (a tiny icon for every unlock)
            dotted = str(page.row_image(data / "icons" / "128" / "head7.png", dots.NEW))
            assert pump(window, lambda: str(page.tree.item(_row(page, "Casing of the Hunt"),
                                                           "image")[0]) == dotted)
            assert actions.apply_all(window).status == "done"
            member = api.scan_save_dir(live).slots[1].newest
            psd = api.get(api.read_member(member).root, "BaseContext", "PlayerStateData")
            assert api.get(psd, "KnownSpecials") == ["^SPEC_FISH_HAT3", "^BUI_HEAD_7"]
        finally:
            close(window)


# --- the 16 portal glyphs ------------------------------------------------------------------

def _glyphs(found):
    return [r for r in found if r.kind == "glyphs"]


def test_the_16_glyphs_are_listed_each_known_by_its_bit(data):
    play = testing.obfuscated({"KnownPortalRunes": 0b1000_0000_0000_0101})
    glyphs = _glyphs(rewards.rewards_of(data, None, None, play_psd=play))
    assert [r.name for r in glyphs] == [f"Glyph {n}" for n in range(1, 17)]
    assert [n for n, r in enumerate(glyphs, 1) if r.unlocked] == [1, 3, 16]
    assert {r.status for r in glyphs} == {rewards.KNOWN, rewards.UNKNOWN}
    assert rewards.kind_title("glyphs") == "Portal glyphs"
    assert not any(r.claimable for r in glyphs)


def test_glyphs_are_listed_with_any_game_data(tmp_path):
    """They come from the save, not the game data: an older set lists them too."""
    from .test_gamedata import build_root
    old = gamedata.GameData(build_root(tmp_path / "old"), "200")
    assert len(_glyphs(rewards.rewards_of(old, None, None, play_psd=_psd()))) == 16


def test_a_glyph_is_unlocked_by_setting_its_bit_in_the_context_played(data):
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["KnownPortalRunes"] = 0b1
    root["ActiveContext"] = "Season"
    root["ExpeditionContext"] = {"PlayerStateData": {"KnownPortalRunes": 0b10}}
    root = testing.obfuscated(root)
    glyphs = _glyphs(rewards.rewards_of(data, None, None, play_psd=testing.obfuscated(
        {"KnownPortalRunes": 0b10})))
    edit = rewards.learn(root, [glyphs[2], glyphs[15], glyphs[1]])   # 3 and 16; 2 known
    after = _after(root, edit)
    assert api.get(after, "ExpeditionContext", "PlayerStateData", "KnownPortalRunes") == \
        0b1000_0000_0000_0110
    assert api.get(after, "BaseContext", "PlayerStateData", "KnownPortalRunes") == 0b1
    assert edit.what.startswith("unlock 2 items in this save (Glyph 3, Glyph 16)")


def test_a_save_without_glyphs_yet_gets_its_first(data):
    root = testing.obfuscated(save("First"))
    glyph = _glyphs(rewards.rewards_of(data, None, None, play_psd=_psd()))[0]
    after = _after(root, rewards.learn(root, [glyph]))
    assert api.get(after, "BaseContext", "PlayerStateData", "KnownPortalRunes") == 0b1


def test_glyphs_the_save_knows_are_refused(data):
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["KnownPortalRunes"] = 0b1
    root = testing.obfuscated(root)
    glyph = _glyphs(rewards.rewards_of(data, None, None, play_psd=_psd()))[0]
    with pytest.raises(EditError, match="knows those already"):
        rewards.learn(root, [glyph])


# --- the glyphs' icons (assets.portal_glyphs; the stone tablet the
# game's dial pad shows, as the plain glyph is white lines on nothing) ---------------------

def test_each_glyph_has_the_game_s_tablet_icon_by_its_bit(data):
    icons = data.root / "icons" / "128"
    assert rewards.glyph_icon(data, "GLYPH1") == icons / "tablet0.png"
    assert rewards.glyph_icon(data, "GLYPH16") == icons / "tablet15.png"
    assert rewards.glyph_icon(data, "GLYPH17") is None and rewards.glyph_icon(data, "X") is None
    assert rewards.glyph_icon(None, "GLYPH1") is None


def test_older_game_data_has_no_glyph_icons(tmp_path):
    from .test_gamedata import build_root
    old = gamedata.GameData(build_root(tmp_path / "old"), "200")
    assert rewards.glyph_icon(old, "GLYPH1") is None


def test_each_unlock_carries_its_item_s_icon(data):
    found = {r.name: r for r in rewards.rewards_of(data, None, None, play_psd=_psd())}
    icons = data.root / "icons" / "128"
    assert found["Casing of the Hunt"].icon == icons / "head7.png"      # earned in play
    assert found["Metal Plating"].icon == icons / "abc.png"             # a reward: its item's
    assert found["Glyph 1"].icon == icons / "tablet0.png"
    assert found["the First"].icon is None                              # a title has none
    assert found["Shrimp Tank"].icon is None                            # no icon in the data


def test_every_row_shows_its_icon_in_taller_rows_with_room_before_its_name(world, tmp_path):
    from tkinter import ttk

    from nms_savecraft.gui import pages_rewards
    from nms_savecraft.gui.widgets import px
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            style = str(page.tree.cget("style"))    # "Sort.Unlock.Treeview": it sorts
            assert style.endswith(pages_rewards.UNLOCK_STYLE)
            row_px = int(ttk.Style(page.tree).lookup(style, "rowheight"))
            size = px(page.tree, pages_rewards.ICON_PX)
            assert size >= px(page.tree, 28) and row_px >= size + px(page.tree, 4)
            want = [_row(page, n) for n in ("Glyph 1", "Glyph 16", "Casing of the Hunt",
                                            "Metal Plating")]
            window.deiconify()                  # shown (on the hidden desktop): it scrolls
            window.update()
            for i in want:                      # each once in view
                page.tree.see(i)
                assert pump(window, lambda: page.tree.item(i, "image"))
            image = window.nametowidget(".").tk.call("image", "width",
                                                     page.tree.item(want[0], "image")[0])
            # room for a dot before it, and after it
            assert int(image) == px(page.tree, pages_rewards.DOT_PX + pages_rewards.DOT_GAP_PX)                 + size + px(page.tree, pages_rewards.GAP_PX)
            assert not page.tree.item(_row(page, "the First"), "image")      # none to show
            assert page.tree.column("#0", "width") >= int(image)
        finally:
            close(window)


def test_a_held_glyph_shows_its_dot_on_its_tablet(world, tmp_path, monkeypatch):
    from nms_savecraft.gui import actions, dots
    live, data, vault = world
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            assert pump(window, lambda: page.tree.item(_row(page, "Glyph 2"), "image"))
            before = str(page.tree.item(_row(page, "Glyph 2"), "image")[0])
            page.tree.selection_set([_row(page, "Glyph 2")])
            assert page._unlock() is not None
            row = _row(page, "Glyph 2")
            assert page.tree.set(row, "status") == rewards.PENDING
            tablet = rewards.glyph_icon(window.snapshot.data, "GLYPH2")
            dotted = str(page.row_image(tablet, dots.NEW))
            assert dotted != before                                  # the dot on its tablet
            assert pump(window, lambda: str(page.tree.item(_row(page, "Glyph 2"), "image")[0])
                        == dotted)
        finally:
            close(window)


def test_only_the_rows_in_view_get_their_icons_the_others_once_scrolled_to(world,
                                                                                  tmp_path):
    """With the recipes every kind lists 8,558 rows, 4,368 with icons: giving all of
    them their icons took 15 s and 130 MB at every show; the rows in view get theirs, the
    others when they come into view."""
    from nms_savecraft import rewards as rw
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            tablet = Path(window.snapshot.data.root) / "icons" / "128" / "tablet0.png"
            page.found = [rw.Reward("glyphs", f"G{n}", f"Row {n:03}", False, None,
                                    list=rw.GLYPH_LIST, icon=tablet) for n in range(200)]
            page.fill()
            rows = page.tree.get_children()
            assert pump(window, lambda: page.tree.item(rows[0], "image"))
            # nothing more to come for now: the loader is idle
            assert pump(window, lambda: getattr(page, "_icon_job", None) is None)
            assert not page.tree.item(rows[-1], "image")
            assert sum(1 for i in rows if page.tree.item(i, "image")) < 50
            window.deiconify()                  # shown (on the hidden desktop): it scrolls
            window.update()
            page.tree.see(rows[-1])
            assert pump(window, lambda: page.tree.item(rows[-1], "image"))
        finally:
            close(window)


def test_one_icon_loader_runs_at_a_time(world, tmp_path):
    """The loader made the list lay itself out, whose view callback started a second
    loader nothing tracked; two ran after each fill."""
    from nms_savecraft import rewards as rw
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            window.deiconify()                  # shown (on the hidden desktop): it scrolls
            page = window.show("rewards")
            window.update()
            assert pump(window, lambda: page._icon_job is None)
            tablet = Path(window.snapshot.data.root) / "icons" / "128" / "tablet0.png"
            page.found = [rw.Reward("glyphs", f"G{n}", f"Row {n:03}", False, None,
                                    list=rw.GLYPH_LIST, icon=tablet) for n in range(200)]
            running, most = [0], [0]
            real_next, real_after = page._next_icons, window.after

            def next_icons(gen):
                running[0] -= 1
                real_next(gen)

            def after(ms, func=None, *args):
                if func is next_icons:
                    running[0] += 1
                    most[0] = max(most[0], running[0])
                return real_after(ms, func, *args)
            page._next_icons = next_icons
            window.after = after
            page.fill()
            assert pump(window, lambda: running[0] == 0 and page._icon_job is None)
            assert most[0] == 1
        finally:
            close(window)


def test_a_held_change_s_dot_has_its_own_room_beside_the_icon(world, tmp_path):
    """The red dot has room of its own, not over the icons (for every unlock): with its dot, an
    unlock's picture is the same where its icon is; the dot sits in its own room before it."""
    from nms_savecraft.gui import dots, pages_rewards
    from nms_savecraft.gui.widgets import px
    live, data, vault = world
    with testing.game_closed():
        window = _window(live, data, vault, tmp_path)
        try:
            page = window.show("rewards")
            # an icon that fills its square, as the game's do
            import tkinter as tk
            full = tk.PhotoImage(master=window, width=64, height=64)
            full.put("#3080c0", to=(0, 0, 64, 64))
            tablet = tmp_path / "full.png"
            full.write(str(tablet), format="png")
            plain, dotted = page.row_image(tablet, None), page.row_image(tablet, dots.NEW)
            assert plain.width() == dotted.width() and plain.height() == dotted.height()
            room = px(page.tree, pages_rewards.DOT_PX + pages_rewards.DOT_GAP_PX)
            # no icon in the dot's room
            assert all(plain.transparency_get(x, y)
                       for x in range(room) for y in range(plain.height()))
            assert all(plain.get(x, y) == dotted.get(x, y)
                       for x in range(room, plain.width()) for y in range(plain.height()))
            assert any(plain.get(x, y) != dotted.get(x, y)
                       for x in range(room) for y in range(plain.height()))
        finally:
            close(window)
