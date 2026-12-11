"""Errors not hidden: a broad except
that hid any error without a word now catches only what it is for, and says so in the log; and
one table says which exocraft each Geobay is for (exocraft.GEOBAYS), not two."""
from __future__ import annotations

import logging

import pytest

from nms_savecraft import edits, eggcheck, exocraft, goto, outfits
from nms_savecraft.gamedata import GameDataError


class _Broken:
    def __init__(self, exc):
        self.exc = exc

    def table(self, name):
        raise self.exc


def test_unreadable_game_data_gives_no_size_range_and_says_so(caplog):
    with caplog.at_level(logging.WARNING):
        assert edits.normal_size(_Broken(GameDataError("cannot be read")), "^QUAD_PET") is None
    assert any("assets.creatures" in r.getMessage() for r in caplog.records)


def test_unreadable_game_data_gives_no_built_in_look_and_says_so(caplog):
    with caplog.at_level(logging.WARNING):
        assert outfits.preset_look(_Broken(GameDataError("cannot be read")), "START_04") is None
    assert any("rules.look_presets" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("call", [
    lambda d: edits.normal_size(d, "^QUAD_PET"),
    lambda d: outfits.preset_look(d, "START_04"),
])
def test_a_bug_is_not_hidden(call):
    with pytest.raises(ZeroDivisionError):
        call(_Broken(ZeroDivisionError()))


def test_an_egg_record_looked_for_in_a_save_with_no_expedition_is_none():
    from nms_save_vault.core import testing
    root = testing.obfuscated({"CommonStateData": {"SaveName": "S"},
                               "BaseContext": {"PlayerStateData": {"Eggs": []}}})
    assert eggcheck.record_in([root], "expedition", 1) is None


def test_a_bug_in_looking_for_an_egg_record_is_not_hidden(monkeypatch):
    from nms_savecraft import edits as edits_module

    def broken(root, context):
        raise ZeroDivisionError()
    monkeypatch.setattr(edits_module, "psd_path", broken)
    with pytest.raises(ZeroDivisionError):
        eggcheck.record_in([{}], "base", 1)


def test_one_table_says_which_exocraft_each_geobay_is_for():
    assert goto.GEOBAY_EXOCRAFT == {oid: i for i, ids in exocraft.GEOBAYS.items() for oid in ids}
    assert set(goto.GEOBAY_EXOCRAFT) == {"^GARAGE_M", "^GARAGE_S", "^GARAGE_L", "^GARAGE_B",
                                         "^GARAGE_SUB", "^GARAGE_FLOAT", "^GARAGE_MECH"}
    src = open(goto.__file__, encoding="utf-8").read()
    assert '"^GARAGE_M": 0' not in src                    # derived, not a second table
