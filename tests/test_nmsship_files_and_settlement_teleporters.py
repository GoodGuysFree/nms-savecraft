""".nmsship files, songs and settlements: each a test that failed before its fix. Made-up
files and saves only; no real dialog opens."""
from __future__ import annotations

import io
import json
import struct
import tracemalloc
import zipfile

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError

from .test_corvettes import ship
from .test_share_nmsship import nmsship


def _bomb(compression: int, size: int) -> bytes:
    """An .nmsship whose so.json says it is 100 bytes but unpacks to ``size`` zero bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=compression) as z:
        with z.open("so.json", "w") as member:
            chunk = b"\0" * (1 << 20)
            for _ in range(size >> 20):
                member.write(chunk)
        z.filelist[0].file_size = 100           # the central directory's size: a lie
    return out.getvalue()


@pytest.mark.parametrize("compression", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2],
                         ids=["deflate", "bzip2"])
def test_an_nmsship_part_that_lies_about_its_size_is_not_unpacked_whole(compression):
    """share._read_nmsship trusts ZipInfo.file_size and then calls archive.read(name), which
    (CPython 3.12 ZipExtFile.read -> _read1(MAX_N = 1 << 30)) inflates up to 1 GiB per call for
    deflate, and the whole member for bzip2/lzma, before cutting it to the declared size. A
    file under MAX_BYTES (4 MB) so makes Savecraft hold far more than a whole asset file."""
    size = 64 << 20
    data = _bomb(compression, size)
    assert len(data) <= share.MAX_BYTES
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        with pytest.raises(EditError):
            share.read_foreign(data, "bomb.nmsship")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 4 * share.MAX_BYTES, f"{peak >> 20} MB held to read a {len(data)}-byte file"


def _encrypted() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("so.json", json.dumps(ship("A")))
        z.filelist[0].flag_bits |= 0x1           # "encrypted" in the central directory
    return out.getvalue()


def _bad_deflate() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("so.json", json.dumps(ship("A")))
    data = bytearray(out.getvalue())
    name, extra = struct.unpack("<HH", data[26:30])
    data[30 + name + extra] = 0xFF               # deflate block type 3: reserved, invalid
    return bytes(data)


@pytest.mark.parametrize("data", [_encrypted(), _bad_deflate()], ids=["encrypted", "bad-deflate"])
def test_a_damaged_nmsship_file_is_refused_with_an_edit_error(data):
    """_read_nmsship catches BadZipFile, UnicodeDecodeError, ValueError, RecursionError,
    OSError, NotImplementedError and EOFError only: an encrypted member raises RuntimeError
    (zipfile.ZipFile.open, no password) and a corrupt deflate stream zlib.error (an lzma one
    lzma.LZMAError). import_from and _import_many catch EditError and OSError only."""
    with pytest.raises(EditError):
        share.read_foreign(data, "x.nmsship")


def test_import_from_says_why_a_damaged_nmsship_file_is_not_read(tmp_path, monkeypatch):
    """The GUI end of a damaged .nmsship file: Import from a file... with that file raises out
    of the action instead of telling the user (one such file among several aborts
    _import_many as well)."""
    from types import SimpleNamespace

    from nms_savecraft.gui import actions
    path = tmp_path / "x.nmsship"
    path.write_bytes(_encrypted())
    told = []
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda *a, **k: (str(path),))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    assert actions.import_from(SimpleNamespace()) is None
    assert told, "the user is told why the file is not read"


def test_a_zip_named_as_a_multitool_file_is_not_imported_as_a_ship():
    """read_foreign takes any file whose first bytes are PK\\x03\\x04 as NMS Model IO Tool's,
    whatever its extension: a NomNom multi-tool file name (.mlt; also .wp0, .sqd) yields a
    ship, which import_foreign puts into a ship slot; before an earlier fix it was refused."""
    try:
        foreign = share.read_foreign(nmsship(ship("A")), "A.mlt")
    except EditError:
        return
    assert foreign.kind == "multitool", (foreign.kind, foreign.made_by)


def test_an_nmsship_file_that_is_not_a_zip_is_not_read_as_another_editor_s():
    """The other way round: a .nmsship holding JSON is read as goatfungus's (or NomNom's)
    file, and the import question names that editor."""
    data = json.dumps(ship("A")).encode("utf-8")
    try:
        foreign = share.read_foreign(data, "A.nmsship")
    except EditError:
        return
    assert foreign.made_by == "NMS Model IO Tool", foreign.made_by


def test_a_left_over_teleporter_of_the_copied_settlement_is_not_doubled_by_a_neighbour():
    """settlements.copy_settlement (a second settlement on a planet):
    ``there = None if neighbours else ...`` so with an owned neighbour on the planet it always
    inserts a teleporter, even when the target still has the copied settlement's own one there
    (a history entry of the same seed: its history and teleporter stayed when its state was
    overwritten). The target then lists two "Haven" teleporters;
    without a neighbour the same left-over one is reused."""
    from nms_savecraft import settlements

    from .test_settlements import (HAVEN_UA, MINE, P, applied, endpoint, history, psd, save,
                                   source_save, state)
    source = source_save()                      # Haven on HAVEN_UA at (1, 2, 3), local data
    (haven,) = settlements.claimed(source)
    target = save(psd([state(2, "Here", HAVEN_UA, MINE, pos=(900.0, 2.0, 3.0))],
                      [history(2, 10.0), history(9, 20.0)],
                      local=[{"Seed": 2, "BuildingSeeds": [5]}],
                      ports=[endpoint(HAVEN_UA, (900.0, 2.0, 3.0), name="Here"),
                             endpoint(HAVEN_UA, (1.0, 2.0, 3.0), name="Haven")], ring=50))
    after = P(applied(target, settlements.copy_settlement(source, haven, target)))
    names = sorted(api.get(p, "Name") for p in api.items(after, "TeleportEndpoints"))
    assert names == ["Haven", "Here"], names


def test_an_unnamed_song_is_not_listed_as_an_empty_name(tmp_path, monkeypatch):
    """_copy_from (songs=True, the Saves page's one button) lists f"Song '{name}'" and
    f"Settlement '{name}'": a song with notes and no name (a song by songs.songs) shows as
    "Song ''", two of them alike; the settlement list it replaced said "Settlement N"."""
    from nms_savecraft import config
    from nms_savecraft.gui import actions

    from .test_gamedata import build_root
    from .test_gui import close, open_app, pump
    from .test_songs import slot
    live = tmp_path / "st_76561198000000001"
    for n in (1, 2):                    # S1 holds two songs with notes and no name
        mine = [slot(i) for i in range(8)]
        if n == 1:
            mine[2] = slot(2, "", [f"a{k}" for k in range(8)])
            mine[4] = slot(4, "", [f"b{k}" for k in range(8)])
        testing.write_steam_save(live, n, {"CommonStateData": {"SaveName": f"S{n}",
                                 "ByteBeatLibrary": {"MySongs": mine, "Playlist": [""] * 16,
                                                     "Shuffle": False}},
                                 "BaseContext": {"PlayerStateData": {}}},
                                 name=f"S{n}", saved_at=1_790_000_000 + n)
    api.create_vault(tmp_path / "vault")
    asked = []
    monkeypatch.setattr(actions, "choose", lambda *a, **k: asked.append((a[2], list(a[3]))))
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=str(build_root(tmp_path / "d"))),
                          folders=[live], cache_dir=tmp_path / "cache", history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            first = next(s.place for s in window.snapshot.live.saves if s.place.slot == 1)
            assert actions.copy_from_save(window, first) is None      # cancelled at the list
            (question, names), = asked
            assert question == "Copy what?" and len(names) == 2
            assert len(set(names)) == 2 and all("''" not in n for n in names), names
        finally:
            close(window)


def test_a_full_history_is_named_so_when_fewer_than_4_are_claimed():
    """Side note: a left-over history entry of another seed takes the 4th slot of a save that
    claims 3: it is not "4 settlements already"."""
    from nms_savecraft import settlements

    from .test_settlements import MINE, history, psd, save, source_save, state
    source = source_save()
    (haven,) = settlements.claimed(source)
    target = save(psd([state(s, f"S{s}", s, MINE) for s in (1, 2, 3)],
                      [history(s, 10.0) for s in (1, 2, 3, 8)]))
    with pytest.raises(EditError, match="history"):
        settlements.copy_settlement(source, haven, target)


def test_a_corvette_in_an_nmsship_file_is_asked_about_as_a_corvette():
    foreign = share.read_foreign(nmsship(ship("Hall"), objects=[{"Part": 1}]), "Hall.nmsship")
    assert share.foreign_kind_name(foreign) == "corvette"
    assert share.foreign_kind_name(share.read_foreign(nmsship(ship("A")), "A.nmsship")) == "ship"
