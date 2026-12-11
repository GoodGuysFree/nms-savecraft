"""ByteBeat songs copied to another save (from a read-only study of real saves).

The library is the save's (``CommonStateData.ByteBeatLibrary``, shared by the main game and
an expedition): 8 song slots (``MySongs``), each with its own id and the unlock it needs
(``RequiredSpecialId``; set on every slot of the real saves). A song is a slot with a name or
data. A copy goes into the target's first empty slot, which keeps its own id and unlock; the
song brings its name, its notes (``Data``) and who made it (``Author*``: the same user's saves,
so they stay as they are; Savecraft never shows them). No Tk here.
"""
from __future__ import annotations

import copy as _copy
from dataclasses import dataclass

from nms_save_vault.core import api

from .edits import Edit, EditError

LIBRARY = ("CommonStateData", "ByteBeatLibrary", "MySongs")
#: What a song is, besides the slot it is in.
SONG_FIELDS = ("Name", "LocID", "AuthorOnlineID", "AuthorUsername", "AuthorPlatform", "Data")


@dataclass(frozen=True)
class Song:
    index: int
    name: str


def _key(name: str) -> str:
    import json
    return next(iter(json.loads(api.dumps_named({name: 0}))))


def _filled(entry: object) -> bool:
    name, data = api.get(entry, "Name"), api.get(entry, "Data")
    return bool(name) or (isinstance(data, list) and any(data))


def songs(root: dict) -> list[Song]:
    """The songs of the save ``root``, in their slots' order."""
    out = []
    for i, entry in enumerate(api.items(root, *LIBRARY)):
        if isinstance(entry, dict) and _filled(entry):
            name = api.get(entry, "Name")
            out.append(Song(i, name if isinstance(name, str) else ""))
    return out


def _same(a: object, b: object) -> bool:
    return all(api.get(a, f) == api.get(b, f) for f in ("Name", "Data"))


def copy_song(source: dict, song: Song, target: dict, *,
              whence: str = "in from another save") -> Edit:
    """The edit that puts the song ``song`` of ``source`` into the first empty slot of
    ``target``'s library, the slot's id and unlock kept."""
    mine = api.items(source, *LIBRARY)
    entry = mine[song.index] if song.index < len(mine) else None
    if not (isinstance(entry, dict) and _filled(entry) and api.get(entry, "Name") == song.name):
        raise EditError("That save no longer has that song; the list was read again.")
    theirs = api.items(target, *LIBRARY)
    if any(isinstance(t, dict) and _filled(t) and _same(t, entry) for t in theirs):
        raise EditError("That save has that song already.")
    free = next((i for i, t in enumerate(theirs) if isinstance(t, dict) and not _filled(t)), None)
    if free is None:
        raise EditError("That save's song library is full (8 songs); clear a slot in the game "
                        "first.")
    if set(theirs[free]) != set(entry):
        raise EditError("That save keeps its songs with other fields; it was written by another "
                        "game version.")
    from . import share                 # every level as the save keeps it
    odd = share.odd_field(entry, _key(LIBRARY[-1]), share.kinds(target))
    if odd is not None:
        raise EditError(f"That song holds its {share.field_words(odd)} as another kind of value "
                        f"than this save keeps; it was written by another game version.")
    new = _copy.deepcopy(theirs[free])
    for field in SONG_FIELDS:
        new[_key(field)] = _copy.deepcopy(entry[_key(field)])
    label = f"'{song.name}'" if song.name else "a song"
    return Edit(f"copy song {label} {whence}", (api.Replace(LIBRARY + (free,), api.dumps(new)),))
