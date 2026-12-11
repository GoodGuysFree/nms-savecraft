"""The game names an upgrade module one of three ways (as the game itself does; nmsdata 1.12.0
``rules.proctech_names``: ``rules``, ``parts``, ``freighter_formats``):

- generated: an adjective and a component from its seed, as before;
- part: a corvette part's upgrade (CV_*) is named as the part that installs it. A slot does not
  say which part, so with several the words their names share are shown ("Cockpit"), and with
  none the template technology's name;
- freighter: a freighter module (UP_FR*) is "<module> from <a ghost ship's name>".

On the History page, raw ids such as "UT_CR_FIGHT_NAME_COMMON_ADJ_2 UT_CR_FIGHT_NAME_COMP_5"
meant nothing to a user.
"""
from __future__ import annotations

import pytest

from nms_savecraft import gamedata

from .test_gamedata import _one_set

FIGHT = "UT_CR_FIGHT_NAME"


def _data(tmp_path, rules=True):
    stem = {"proctech": ["CV_FIT1", "CV_SOLO", "CV_NONE", "CV_MUTE"],
            "components": [], "adjectives": {}, "nouns": [], "freighter_formats": []}
    if rules:
        stem |= {"rules": {k: "part" for k in stem["proctech"]},
                 "parts": {"CV_FIT1": ["B_COK_A", "B_COK_B"], "CV_SOLO": ["B_THR_A"],
                           "CV_NONE": [], "CV_MUTE": ["B_HOP_A"]}}
    module = {"Name": FIGHT, "NameLower": f"{FIGHT}_L", "Quality": "Normal",
              "Template": "T_CR_FIGHT"}
    modules = {k: {"game": dict(module), "icon": None} for k in stem["proctech"]}
    modules["CV_NONE"]["game"]["Group"] = "GRP_ENGINES_L"     # its group's words: "main engines"
    return _one_set(tmp_path, {
        "items.technology": {"T_CR_FIGHT": {"game": {"NameLower": "TEMPLATE_NAME_L",
                                                      "Category": "Ship"}, "icon": None}},
        "items.proctech": modules,
        "items.basepart": {
            "B_COK_A": {"game": {"NameLower": "COK_A_L"}, "icon": None},
            "B_COK_B": {"game": {"NameLower": "COK_B_L"}, "icon": None},
            "B_THR_A": {"game": {"NameLower": "THR_A_L"}, "icon": None},
            "B_HOP_A": {"game": {"NameLower": "BLD_BIG_HOP1X2_A_NAME_L"}, "icon": None}},
        "rules.proctech_names": {FIGHT: stem, "_formats": {"name": "UP_NAME_FORMAT"}},
        "text.english": {"TEMPLATE_NAME_L": "Upgrade Module", "COK_A_L": "Titan-Class Cockpit",
                         "COK_B_L": "Viper Cockpit", "THR_A_L": "Ion Thruster",
                         "UP_NAME_FORMAT": "%ADJECTIVE% %COMPONENT%",
                         "GRP_ENGINES_L": "main engines"}})


def test_a_corvette_part_s_upgrade_is_named_as_its_part(tmp_path):
    data = _data(tmp_path)
    assert data.item("CV_SOLO#6271", "Technology").name == "Ion Thruster"


def test_one_several_parts_install_is_named_by_the_words_their_names_share(tmp_path):
    data = _data(tmp_path)
    assert data.item("CV_FIT1#6271", "Technology").name == "Cockpit"


def test_one_no_part_installs_is_named_by_its_group_else_its_template(tmp_path):
    """No part names it (none installs it, or its part has no words): the words of the
    module's group ("main engines", "cargo systems", as the game data has them for every CV_
    module), else the template technology's name ("Upgrade Module")."""
    data = _data(tmp_path)
    assert data.item("CV_NONE#6271", "Technology").name == "Main engines"
    assert data.item("CV_MUTE#6271", "Technology").name == "Upgrade Module"


def test_never_the_bare_ids_of_the_generated_rule(tmp_path):
    data = _data(tmp_path)
    for k in ("CV_FIT1", "CV_SOLO", "CV_NONE", "CV_MUTE"):
        assert "UT_CR" not in data.item(f"{k}#6271", "Technology").name


def test_older_game_data_without_the_rules_names_as_before(tmp_path):
    """nmsdata before 1.12.0 says no rule: the module keeps the name the data gives it."""
    data = _data(tmp_path, rules=False)
    assert data.item("CV_SOLO#6271", "Technology").name != "Ion Thruster"


from .conftest import newest_build  # noqa: E402

from .gamedata_env import GAMEDATA  # noqa: E402

REAL = GAMEDATA
BUILD = newest_build(REAL)


def _real():
    if not BUILD or not (REAL / "sets" / BUILD).is_dir():
        pytest.skip("no game data here")
    data = gamedata.GameData(REAL, BUILD)
    stem = data.table("rules.proctech_names").get("UT_FR_HYP_NAME") or {}
    if "rules" not in stem:
        pytest.skip("game data older than 1.12.0")
    return data


@pytest.mark.parametrize("raw, expected", [  # known vectors, from real saves
    ("UP_FRHYP3#66937", "Engine Core from MV Glory of Wanana"),
    ("UP_FRHYP4#54131", "Antimatter Drive from The Sea of Zuhotep"),
    ("UP_FRHYP4#66905", "Antimatter Drive from SS Sakaido XIX"),
    ("UP_FRFUE4#74116", "Wormhole Generator from MV Yazunat's Pride"),
    ("UP_FRSPE4#59115", "Fleet Communicator from The Degawa Hauler"),
])
def test_a_freighter_module_is_named_from_a_ghost_ship_s_name(raw, expected):
    assert _real().item(raw, "Technology").name == expected


def test_a_corvette_cockpit_upgrade_has_words():
    name = _real().item("CV_FIT1#6271", "Technology").name
    assert "UT_CR" not in name and "_" not in name, name
