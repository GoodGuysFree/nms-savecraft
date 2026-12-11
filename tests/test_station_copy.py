"""A claimed space station (PlayerSpaceStationBase) copied to another save (safe with
conditions, matching the game's own behaviour): the record kept as it is,
its address exactly (the station is the system, planet 0), made the target player's in the
core, its Spacestation teleporter copied unchanged when the target has none for that station;
refused when the target has that station already (two would load and only one shows), or
when the game would drop it; asked first always (a copy is no claim on the game's server),
when another player's station is there, and at the 600 the game lets one claim. Made-up
saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api

from nms_savecraft import copies
from nms_savecraft.edits import EditError

from .test_base_copy import MINE, THEIRS, K, P, applied, base, endpoint, home, save, target
from .test_gui import editable, world  # noqa: F401 - the fixtures

STATION_GA = (2 << 40) | (3 << 32) | (4 << 24) | (5 << 12) | 6          # planet 0


def station(owner=THEIRS, name="Kostrak Station", ga=STATION_GA, pos=(5.0, 6.0, 7.0), parts=3,
            rid=""):
    record = base("PlayerSpaceStationBase", owner, name, ga=ga, pos=pos, flag="^STATION_CORE",
                  parts=parts)
    record["RID"] = rid
    return record


def source(*more, port=True):
    ports = [endpoint(STATION_GA, (1000.0, 0.0, 0.0), "Kostrak Station", kind="Spacestation")]
    return save([station(), *more], ports=ports if port else [])


def test_a_station_goes_in_owned_there_with_its_teleporter_after_saying_it_is_no_claim():
    src, dst = source(), target()
    edit = copies.copy_asset(src, home(src, "Kostrak Station"), dst)
    assert edit.what == "copy station 'Kostrak Station' in from another save"
    assert "server" in edit.ask and edit.ask.endswith("Put it in?")
    after = P(applied(dst, edit))
    bases = api.items(after, "PersistentPlayerBases")
    assert [api.get(b, "Name") for b in bases] == ["Mine", "Kostrak Station"]
    copied = bases[1]
    assert (copied[K("Owner")][K("UID")], copied[K("Owner")][K("LID")]) == ("2002", "L2")
    assert api.get(copied, "GalacticAddress") == STATION_GA
    assert len(api.items(copied, "Objects")) == 4
    (port,) = api.items(after, "TeleportEndpoints")
    assert api.get(port, "TeleporterType") == "Spacestation"
    assert api.get(port, "Position") == [1000.0, 0.0, 0.0]        # the source's, unchanged


def test_its_server_id_never_goes_with_it():
    src = save([station(rid="SERVER-ID")])
    dst = target()
    after = P(applied(dst, copies.copy_asset(src, home(src, "Kostrak Station"), dst)))
    assert api.items(after, "PersistentPlayerBases")[1][K("RID")] == ""


def test_a_station_the_target_has_already_is_refused():
    src = source()
    dst = target(station(MINE, "Ours", ga=STATION_GA | (1 << 52)))     # the same system
    with pytest.raises(EditError, match="already"):
        copies.copy_asset(src, home(src, "Kostrak Station"), dst)


def test_the_target_s_own_teleporter_to_that_station_is_kept():
    src = source()
    mine = endpoint(STATION_GA, (1200.0, 0.0, 0.0), "Kostrak Station", kind="Spacestation")
    dst = save([base("HomePlanetBase", MINE, "Mine", ga=99)], ports=[mine])
    after = P(applied(dst, copies.copy_asset(src, home(src, "Kostrak Station"), dst)))
    (port,) = api.items(after, "TeleportEndpoints")
    assert api.get(port, "Position") == [1200.0, 0.0, 0.0]


def test_another_player_s_station_there_and_the_claim_limit_ask_first(monkeypatch):
    src = source()
    theirs = base("ExternalSpaceStationBase", THEIRS, "Theirs", ga=STATION_GA,
                  flag="^STATION_CORE")
    edit = copies.copy_asset(src, home(src, "Kostrak Station"), target(theirs))
    # the save cannot tell whose (ids stay in the core): yours from another save, or not
    assert "already knows this station as claimed" in edit.ask
    monkeypatch.setattr(copies, "STATION_LIMIT", 1)
    elsewhere = station(MINE, "Elsewhere", ga=STATION_GA + 1)
    edit = copies.copy_asset(src, home(src, "Kostrak Station"), target(elsewhere))
    assert "most the game lets you claim" in edit.ask


def test_the_question_says_it_adds_nothing_to_the_alliance_and_what_not_to_press():
    """Nobody should be able to abuse this, in case it counts as two claims: a copy sends nothing,
    so it adds no station to the alliance; Upload Base, Reset and Claim Station in that save would
    each send it."""
    src, dst = source(), target()
    ask = copies.copy_asset(src, home(src, "Kostrak Station"), dst).ask
    assert "adds nothing to your alliance" in ask
    assert "Upload Base, Reset or Claim Station" in ask


def test_only_the_station_and_its_teleporter_are_written():
    """Never the claim record (DiscoveryManagerData), STATIONS_OWNED or a
    discovery queue: only the base list and the teleporters change."""
    src, dst = source(), target()
    edit = copies.copy_asset(src, home(src, "Kostrak Station"), dst)
    assert {c.where[2] for c in edit.changes} == {"PersistentPlayerBases", "TeleportEndpoints"}


@pytest.mark.parametrize("record, match", [
    (station(pos=(0.0, 0.0, 0.0)), "place"),
    (station(parts=0) | {"Objects": []}, "parts"),
    (station(ga=STATION_GA | (2 << 52)), "station"),
])
def test_a_station_the_game_would_drop_is_not_copied(record, match):
    src = save([record])
    with pytest.raises(EditError, match=match):
        copies.copy_asset(src, home(src, "Kostrak Station"), target())


def test_a_station_s_card_offers_a_copy_but_no_file_yet(editable):
    """Copied alone, as planet and space bases are; a station file is not made (yet)."""
    from dataclasses import replace


    app, _asked, _live = editable
    page = app.pages["assets"]
    some = next(iter(page.rows.values()))
    as_station = replace(some, asset=replace(some.asset, kind="base", model=copies.STATION,
                                             current=None))
    whys = {a.text: a.why for group in page.actions_of(as_station) for a in group}
    assert whys["Copy to another save..."] == ""
    # greyed, saying why, never left out
    assert whys["Export to a file..."] == "no file for a space station yet"
