"""The load screen's line after Savecraft moves the player (Go there used to leave the load
screen's line as it was): the save's own ``PlayerStateData.SaveSummary`` says the new place as
the game would, in the save's language. Made-up saves."""
from __future__ import annotations

import copy

from nms_save_vault.core import api

from nms_savecraft import goto, loadline, travel

from .test_goto import PSD, THERE, on_ground, packed, root_of, save

DISCOVERY = ("DiscoveryManagerData", "DiscoveryData-v1", "Store", "Record")


def _record(kind: str, ua: int, name: str = "", seed: str = "0x1234") -> dict:
    return {"DD": {"UA": f"0x{ua:X}", "DT": kind, "VP": [seed, 0]}, "DM": {"CN": name} if name else {}}


def _save(line: str = "On freighter (Ark)", records=()) -> dict:
    plain = save()
    plain["BaseContext"]["PlayerStateData"]["SaveSummary"] = line
    plain["DiscoveryManagerData"] = {"DiscoveryData-v1": {"Store": {"Record": list(records)}}}
    return plain


def _line(plain: dict, *where, context="base") -> str:
    root = root_of(plain)
    edit = goto.go_there(root, goto.place_at(root, PSD + where), context)
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    return api.get(api.parse_text(api.edit_text(text, edit.changes)), *PSD, "SaveSummary")


def test_a_base_says_within_it():
    assert _line(_save(), "PersistentPlayerBases", 0) == "Within Home"


def test_a_settlement_says_its_name():
    assert _line(_save(), "SettlementStatesV2", 0) == "Settlement of Town"


def test_a_beacon_far_from_the_bases_says_its_planet_by_the_name_given_it():
    planet = _record("Planet", packed(THERE, 1), "Rocky")
    assert _line(_save(records=[planet]), "BaseBuildingObjects", 0) == "On Planet (Rocky)"


def test_a_beacon_beside_a_base_says_within_the_base():
    plain = _save()
    psd = plain["BaseContext"]["PlayerStateData"]
    beside = on_ground(THERE, 1, (0.0, 1.0, 0.0005))        # ~49 m from 'Home'
    psd["BaseBuildingObjects"][0]["Position"] = beside
    assert _line(plain, "BaseBuildingObjects", 0) == "Within Home"


def test_an_unnamed_planet_says_its_system_or_nothing():
    system = _record("SolarSystem", travel.address_of(*THERE), "Sol")
    assert _line(_save(records=[system]), "BaseBuildingObjects", 0) == "In the Sol system"
    assert _line(_save(), "BaseBuildingObjects", 0) == ""   # better none than a wrong one


def test_a_station_wake_up_says_its_system_when_its_station_has_no_name_here():
    system = _record("SolarSystem", travel.address_of(*THERE), "Sol")
    root = root_of(_save(records=[system]))
    edit = travel.wake_in_station(root, travel.Destination("the system", *THERE))
    text = api.dumps(root)
    text = text if isinstance(text, bytes) else text.encode("utf-8")
    after = api.parse_text(api.edit_text(text, edit.changes))
    assert api.get(after, *PSD, "SaveSummary") == "In the Sol system"


def test_the_line_stays_in_a_language_savecraft_does_not_know_or_on_an_expedition():
    assert _line(_save("Dans le système Ark"), "PersistentPlayerBases", 0) == \
        "Dans le système Ark"
    plain = _save()
    plain["ExpeditionContext"] = copy.deepcopy(plain["BaseContext"])
    plain["ActiveContext"] = "Season"
    root = root_of(plain)
    edit = goto.go_there(root, goto.place_at(root, PSD + ("PersistentPlayerBases", 0)),
                         "expedition")
    assert not any("SaveSummary" in c.where for c in edit.changes)   # the expedition's line


def test_the_line_is_cut_as_the_game_cuts_it():
    assert len(loadline.cut("Within " + "é" * 100).encode("utf-8")) <= loadline.LIMIT
    assert loadline.cut("Within Home") == "Within Home"


def test_the_language_is_the_one_the_old_line_is_in():
    assert loadline.templates(None, "Aboard Hub Station")["UI_SAVE_SUMMARY_ON_BASE"] == \
        "Within %BASE%"
    assert loadline.templates(None, "Something else") is None
    assert loadline.templates(None, "") is loadline.ENGLISH      # none yet: the game data's



# --- regression tests ----------------------------------------------------------------------------

def test_a_saved_location_at_a_settlement_says_the_settlement():
    """No own base within 100 m, a settlement of that planet within 400 m:
    "Settlement of"; a saved location of kind Settlement said "On Planet"."""
    planet = _record("Planet", packed(THERE, 1), "Rocky")
    assert _line(_save(records=[planet]), "TeleportEndpoints", 2) == "Settlement of Town"


def test_an_own_base_comes_before_a_settlement():
    plain = _save()
    psd = plain["BaseContext"]["PlayerStateData"]
    psd["PersistentPlayerBases"].append(dict(
        psd["PersistentPlayerBases"][0], Name="Next door",
        Position=on_ground(THERE, 1, (1.0, 0.0, 0.0005), 40.0)))  # ~49 m from 'Town'
    assert _line(plain, "SettlementStatesV2", 0) == "Within Next door"


def test_a_wake_up_in_the_system_you_are_in_asks_nothing_new():
    """The line made a wake-up in the same system count as a trip: a purple system's
    question for a system the player is in already."""
    from .test_goto import HERE
    plain = _save()
    purple = (HERE[0], (*HERE[1][:3], 0x3E9))
    plain["BaseContext"]["PlayerStateData"]["UniverseAddress"]["GalacticAddress"][
        "SolarSystemIndex"] = 0x3E9
    root = root_of(plain)
    edit = travel.wake_in_station(root, travel.entered(*purple))
    assert edit.ask == "" and any("SaveSummary" in c.where for c in edit.changes)
