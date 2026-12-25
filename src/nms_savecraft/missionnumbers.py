"""Which missions a game update left numbered alike (patch day: refuse only the missions
that changed). Standard library only: the kit's game-data bundler uses it too.

A save's ``MissionProgress`` holds each mission's stage as an index into its stage list. When
the game's MissionVersion moves on, most missions keep their stage lists; a save of the older
version can still be changed for those, in its own numbering, with the newer game data. A
mission numbers alike when both sets give its stages (none withheld; a mission of no stages,
a marker the game finishes at once, counts) and the stages' kinds and names, and its finished
stage, are the same (a stage's rewards or messages may differ: the game
runs the newer ones whichever numbering the save has).
"""
from __future__ import annotations

import json

#: The file a kit's newest set holds (the older sets' tables are not bundled): MissionVersion
#: -> the mission ids that number alike in a save of it.
FILE = "missions_alike.json"


def numbering(record: object) -> str | None:
    """What a mission's stage numbers rest on, or None when the game data does not give them."""
    if not isinstance(record, dict) or record.get("stage_numbers") == "withheld":
        return None
    stages = record.get("stages")
    finished = record.get("finished")
    if not isinstance(stages, list) or not isinstance(finished, int) \
            or isinstance(finished, bool):
        return None
    kinds = [[s.get("type"), s.get("debug")] if isinstance(s, dict) else None for s in stages]
    return json.dumps([kinds, finished])


def alike(newer: dict, older: dict) -> frozenset[str]:
    """The ids of ``newer``'s missions numbered as in ``older`` (two ``missions`` tables)."""
    out = set()
    for mid, record in newer.items():
        here = numbering(record)
        if here is not None and here == numbering(older.get(mid)):
            out.add(mid)
    return frozenset(out)
