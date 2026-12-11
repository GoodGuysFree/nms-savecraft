"""Copy location, on the right-click menu of anything that has a location: a place's page on
glyphs.had.sh, its galaxy counted from 1 and its twelve glyphs, put on the clipboard; for every
asset with a place, wherever its menu is, and for where a save's player is (the Saves page). Made-up
saves."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import testing

from nms_savecraft import goto, present, travel
from nms_savecraft.gui import itemactions

from .test_gone_rows import ports_app  # noqa: F401 - the fixture


class _Clipboard:
    def __init__(self):
        self.text, self.said = None, None

    def clipboard_clear(self):
        self.text = ""

    def clipboard_append(self, text):
        self.text += text

    def set_status(self, text=""):
        self.said = text


def test_a_place_s_location_goes_on_the_clipboard_as_its_glyphs_had_sh_page():
    app = _Clipboard()
    base = SimpleNamespace(galaxy=2, load="", asset=SimpleNamespace(
        kind="base", address=f"{travel.address_of(2, (0x56C, 1, 0x220, 0x79), 2):X}"))
    action = itemactions.copy_location(app, base)
    assert action.text == itemactions.COPY_LOCATION == "Copy location" and action.on(True)
    action.command()
    assert app.text == "https://glyphs.had.sh/3-207901220" + "56C"
    assert "Copied" in app.said


def test_a_place_whose_galaxy_is_not_known_is_greyed():
    nowhere = SimpleNamespace(galaxy=None, load="", asset=SimpleNamespace(
        kind="system", address=f"{travel.address_of(0, (5, 1, 5, 0x10)):X}"))
    action = itemactions.copy_location(_Clipboard(), nowhere)
    assert action.why and not action.on(False)


def test_where_the_player_is_as_its_glyphs_had_sh_page():
    player = {"galaxy": 0, "system": [-5, 3, 100, 0x12], "planet": 2, "state": "OnFoot"}
    assert goto.where_url(player) == "https://glyphs.had.sh/1-201203064FFB"
    in_space = dict(player, planet=0, state="InStation")
    assert goto.where_url(in_space) == "https://glyphs.had.sh/1-101203064FFB"
    assert goto.where_url({}) == "" and goto.where_url(None) == ""


def test_a_saved_location_s_menu_has_it(ports_app, monkeypatch):  # noqa: F811
    app = ports_app
    copied = []
    monkeypatch.setattr(itemactions, "put_on_clipboard", lambda app_, text: copied.append(text))
    alpha = next(c for c in app.snapshot.index.copies if c.asset.name == "Alpha")
    page = app.show("assets")
    groups = page.actions_of(alpha)
    entry = next(a for g in groups for a in g if a.text == itemactions.COPY_LOCATION)
    entry.command()
    assert copied == [present.glyphs_url(alpha)] and copied[0].startswith("https://glyphs.had.sh/")


def test_every_kind_with_a_place_has_it_first_among_what_only_reads(ports_app):  # noqa: F811
    app = ports_app
    page = app.show("assets")
    for c in app.snapshot.index.copies:
        groups = page.actions_of(c)
        texts = [a.text for g in groups for a in g]
        if c.asset.kind in itemactions.PLACES or c.asset.kind == "system":
            assert itemactions.COPY_LOCATION in texts, (c.asset.kind, texts)
        elif c.asset.kind in ("ship", "multitool", "companion"):
            assert itemactions.COPY_LOCATION not in texts, c.asset.kind


def test_the_saves_page_menu_copies_where_the_player_is(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")

    from nms_savecraft import config

    from .test_goto import save as goto_save
    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, goto_save(), name="Far", saved_at=1_790_000_000)
    copied = []
    monkeypatch.setattr(itemactions, "put_on_clipboard", lambda app_, text: copied.append(text))
    try:
        window = open_app(settings=config.Settings(), folders=[live],
                          cache_dir=tmp_path / "cache", history=False, watch=False,
                          vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert pump(window, lambda: window.snapshot is not None)
        page = window.show("saves")
        window.update()
        iid = next(iter(page.rows))
        menu = page.row_menu(iid)
        labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                  if menu.type(i) == "command"]
        assert itemactions.COPY_LOCATION in labels
        menu.invoke(next(i for i in range(menu.index("end") + 1) if menu.type(i) == "command"
                         and menu.entrycget(i, "label") == itemactions.COPY_LOCATION))
        assert copied == ["https://glyphs.had.sh/1-201203064FFB"]
    finally:
        close(window)
