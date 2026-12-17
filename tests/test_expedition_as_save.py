"""A save's expedition is shown as a save of its own (on the Assets page,
the Inventories list of saves, and every "into which save?" list of a copy, move or import)."""
from __future__ import annotations

from collections import namedtuple
from types import SimpleNamespace

from nms_savecraft.gui import actions, loader


_Place = namedtuple("_Place", "code platform")


def _snap(rows, with_expedition):
    def label(place, name, context=""):
        return loader.Snapshot.save_label(SimpleNamespace(place_code=lambda p: p.code),
                                          place, name, context)
    # a list to pick from shows the game release too: none here
    return SimpleNamespace(saves=rows, save_label=label,
                           picker_label=lambda place, name, _base, context="": label(
                               place, name, context),
                           has_expedition=lambda place: place in with_expedition,
                           games_of=lambda place: {"base", "expedition"}
                           if place in with_expedition else {"base"})


def _row(code, name, platform="steam"):
    place = _Place(code, platform)
    return SimpleNamespace(place=place, name=name, readable=True, base_version=4235)


def test_the_label_of_an_expedition():
    fake = SimpleNamespace(place_code=lambda p: "S13")
    assert loader.Snapshot.save_label(fake, None, "CreativeMain", "expedition") == \
        "CreativeMain - Expedition  [S13]"
    assert loader.Snapshot.save_label(fake, None, "CreativeMain", "base") == \
        "CreativeMain  [S13]"


def test_an_into_which_save_list_offers_each_expedition(monkeypatch):
    monkeypatch.setattr(actions.writer, "newest_set", lambda _d: None)
    monkeypatch.setattr(actions.writer, "version_words", lambda _v, _n: "")
    a, b = _row("S13", "Creative"), _row("S14", "Hatchery Run")
    app = SimpleNamespace(snapshot=_snap((a, b), {a.place}),
                          settings=SimpleNamespace(game_data_dir=lambda: None))
    got = [(c[1], c[3]) for c in actions.save_choices(app, games=True)]
    assert got == [("Creative  [S13]", "base"), ("Creative - Expedition  [S13]", "expedition"),
                   ("Hatchery Run  [S14]", "base")]
    # a copy from Creative's main game may go to its own expedition, not to its main game
    left = [c[1] for c in actions.save_choices(app, games=True, leave_out={(a.place, "base")})]
    assert left == ["Creative - Expedition  [S13]", "Hatchery Run  [S14]"]
    # without games: one entry each, as before
    assert [c[1] for c in actions.save_choices(app)] == ["Creative  [S13]", "Hatchery Run  [S14]"]


def test_ask_save_gives_the_game_picked(monkeypatch):
    monkeypatch.setattr(actions.writer, "newest_set", lambda _d: None)
    monkeypatch.setattr(actions.writer, "version_words", lambda _v, _n: "")
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 1)
    a = _row("S13", "Creative")
    app = SimpleNamespace(snapshot=_snap((a,), {a.place}),
                          settings=SimpleNamespace(game_data_dir=lambda: None))
    assert actions.ask_save(app, "Copy it into which save?", games=True,
                            title="Copy to another save") == (a.place, "expedition")
