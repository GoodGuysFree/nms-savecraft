"""A ByteBeat song copied to another save: the library is the
save's (CommonStateData, both games), 8 song slots, each tied to its own unlock
(RequiredSpecialId) and id; a song goes into the first empty slot, which keeps its id and
unlock. Made-up saves only."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import songs
from nms_savecraft.edits import EditError


def slot(n, name="", data=None, author="7656", user="me"):
    return {"Id": f"^SONG_SLOT_{n}", "RequiredSpecialId": f"^BB_UNLOCK_{n}", "Name": name,
            "LocID": "", "AuthorOnlineID": author if name else "",
            "AuthorUsername": user if name else "", "AuthorPlatform": "ST" if name else "",
            "Data": data or [""] * 8}


def save(*filled):
    mine = [slot(n) for n in range(8)]
    for n, name in filled:
        mine[n] = slot(n, name, [f"{name}{i}" for i in range(8)])
    return testing.obfuscated({"CommonStateData": {"SaveName": "S", "ByteBeatLibrary": {
        "MySongs": mine, "Playlist": [""] * 16, "Shuffle": False}},
        "BaseContext": {"PlayerStateData": {}}})


def mysongs(root):
    return api.items(root, "CommonStateData", "ByteBeatLibrary", "MySongs")


def applied(root, edit):
    return api.parse_text(api.edit_text(api.dumps(root), list(edit.changes)))


def test_a_save_s_songs_are_the_filled_slots():
    assert [(s.index, s.name) for s in songs.songs(save((2, "Pulse"), (5, "Drift")))] == [
        (2, "Pulse"), (5, "Drift")]


def test_a_song_goes_into_the_first_empty_slot_which_keeps_its_id_and_unlock():
    source, target = save((5, "Drift")), save((0, "Mine"))
    (drift,) = songs.songs(source)
    edit = songs.copy_song(source, drift, target)
    assert edit.what == "copy song 'Drift' in from another save"
    after = mysongs(applied(target, edit))
    assert api.get(after[1], "Name") == "Drift"
    assert api.get(after[1], "Data") == [f"Drift{i}" for i in range(8)]
    assert api.get(after[1], "Id") == "^SONG_SLOT_1"                  # the slot's own
    assert api.get(after[1], "RequiredSpecialId") == "^BB_UNLOCK_1"
    assert api.get(after[1], "AuthorUsername") == "me"               # who made it stays
    assert api.get(after[0], "Name") == "Mine"


@pytest.mark.parametrize("target, match", [
    (save(*[(n, f"S{n}") for n in range(8)]), "full"),
    (save((3, "Drift")), "already"),
])
def test_a_full_library_or_the_same_song_is_refused(target, match):
    source = save((5, "Drift"))
    (drift,) = songs.songs(source)
    with pytest.raises(EditError, match=match):
        songs.copy_song(source, drift, target)


def test_a_song_the_source_no_longer_has_is_not_copied():
    (drift,) = songs.songs(save((5, "Drift")))
    with pytest.raises(EditError, match="no longer"):
        songs.copy_song(save((5, "Other")), drift, save())


def test_the_saves_page_copies_a_song_too(tmp_path, monkeypatch):
    """Copy a settlement or song...: one list of both; a song goes into the other save."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gamedata import build_root
    from .test_gui import applied as applied_all
    from .test_gui import close, open_app, pump
    live = tmp_path / "st_76561198000000001"
    for n in (1, 2):                    # S1 holds the song Drift; S2 none
        testing.write_steam_save(live, n, {"CommonStateData": {"SaveName": f"S{n}",
                                 "ByteBeatLibrary": {"MySongs": [
                                     slot(i, "Drift" if (n == 1 and i == 5) else "",
                                          [f"Drift{k}" for k in range(8)]
                                          if (n == 1 and i == 5) else None)
                                     for i in range(8)], "Playlist": [""] * 16,
                                     "Shuffle": False}},
                                 "BaseContext": {"PlayerStateData": {}}},
                                 name=f"S{n}", saved_at=1_790_000_000 + n)
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions, "choose",
                        lambda *a, **k: asked.append((a[2], list(a[3]))) or 0)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            assert actions.copy_from_save(window, first) is not None
            assert asked[0] == ("Copy what?", ["Song 'Drift'"])
            applied_all(window)
            root = api.read_member(api.scan_save_dir(live).slots[2].newest).root
            assert [s.name for s in songs.songs(root)] == ["Drift"]
        finally:
            close(window)


def test_a_song_holding_another_kind_of_value_than_the_save_keeps_is_refused():
    """Songs used to be copied without comparing them with the target save's own: every level is
    compared with what the target save keeps under each name."""
    source, target = save((5, "Drift")), save((0, "Mine"))
    entry = mysongs(source)[5]
    entry[next(k for k in entry if api.get({k: 1}, "Data") == 1)] = {"oops": 1}   # text list
    (drift,) = songs.songs(source)
    with pytest.raises(EditError, match="another kind of value"):
        songs.copy_song(source, drift, target)
