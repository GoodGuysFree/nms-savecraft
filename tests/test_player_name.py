"""The player's name in a title's %NAME% (the titles of a GOG save stopped showing the
character's name): a save where nothing carries the player's name yet takes it
from another save of the same player in its folder; GOG's saves are asked as GOG's."""
from __future__ import annotations

import json
from types import SimpleNamespace

from nms_save_vault.core import api

from nms_savecraft import rewards


def _root(uid: str, ptk: str = "GX", named: str | None = None) -> dict:
    """A save whose player is ``uid``; ``named``: a discovery of theirs carries that name, else
    only someone else's does."""
    owner = {"UID": uid, "USN": named, "PTK": ptk, "TS": 100} if named else \
        {"UID": "someone-else", "USN": "Stranger", "PTK": "ST", "TS": 100}
    return json.loads(api.dumps_named({
        "CommonStateData": {"UsedDiscoveryOwnersV2": [{"UID": uid, "USN": "", "PTK": ptk}]},
        "DiscoveryManagerData": {"DiscoveryData-v1": {"Store": {"Record": [{"OWS": owner}]}}}}))


def _folder(monkeypatch, roots: dict[int, dict]) -> None:
    """The save folder's slots, each loading ``roots[slot]``."""
    slots = {n: SimpleNamespace(newest=SimpleNamespace(root=r)) for n, r in roots.items()}
    monkeypatch.setattr(rewards.api, "scan_save_dir", lambda folder: SimpleNamespace(slots=slots))
    monkeypatch.setattr(rewards.api, "read_member", lambda member: member)


def test_a_save_that_names_its_player_shows_its_own_name(monkeypatch):
    _folder(monkeypatch, {})
    place = SimpleNamespace(folder="f", slot=2)
    assert rewards.player_name(_root("me", named="Nova"), place, "gog") == "Nova"


def test_a_save_that_names_nobody_takes_the_name_another_save_of_its_folder_carries(monkeypatch):
    _folder(monkeypatch, {1: _root("me"), 2: _root("me"), 3: _root("me", named="Nova")})
    assert rewards.player_name(_root("me"), SimpleNamespace(folder="f", slot=2), "gog") == "Nova"


def test_no_save_of_the_folder_names_the_player_none(monkeypatch):
    _folder(monkeypatch, {1: _root("me"), 2: _root("me")})
    assert rewards.player_name(_root("me"), SimpleNamespace(folder="f", slot=2), "gog") is None


def test_a_gog_save_is_asked_as_gog_s(monkeypatch):
    """Two players on one save (cross-play): GOG's is the GX one, not Steam's."""
    root = json.loads(api.dumps_named({
        "CommonStateData": {"UsedDiscoveryOwnersV2": [{"UID": "st", "USN": "", "PTK": "ST"},
                                                      {"UID": "gx", "USN": "", "PTK": "GX"}]},
        "DiscoveryManagerData": {"DiscoveryData-v1": {"Store": {"Record": [
            {"OWS": {"UID": "st", "USN": "Steamer", "PTK": "ST", "TS": 5}},
            {"OWS": {"UID": "gx", "USN": "Galaxian", "PTK": "GX", "TS": 5}}]}}}}))
    _folder(monkeypatch, {})
    place = SimpleNamespace(folder="f", slot=1)
    assert rewards.player_name(root, place, "gog") == "Galaxian"
    assert rewards.player_name(root, place, "steam") == "Steamer"
