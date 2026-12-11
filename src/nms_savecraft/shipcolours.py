"""Which colour slots a ship's model reads, and the parts that keep their colour whatever is
set: the game data's ``rules.ship_colour_slots`` (nmsdata 1.33.0), per player ship model.

A slot is read when its largest share of the visible hull, over the model's options, is at least
the table's ``globals.drop_below``. A recipe's Alternative4 is read from the save's Alternative3,
so the table names Alternative3, the slot Savecraft writes. A corvette has no measurement (its
colours come from its modules). Without the table (game data before 1.33.0) or a record for the
model, there is no answer: every slot stays offered. No Tk here.
"""
from __future__ import annotations

from dataclasses import dataclass

from .gamedata import GameDataError

TABLE = "rules.ship_colour_slots"
#: The table's own threshold when its globals do not say.
DROP_BELOW = 0.01
#: The fixed share of the hull from which the note says most of it keeps its colour.
MOSTLY = 0.75
#: The table's part words, in the order the note names them.
ORDER = ("cockpit", "canopy glass", "body", "wings", "engines", "sails", "landing gear",
         "lights")
_PLURAL = frozenset({"wings", "engines", "sails", "lights"})


@dataclass(frozen=True)
class Reach:
    model: str
    kind: str                   # fabricator, seeded, special
    shown: frozenset            # (palette, ColourAlt) the model reads
    fixed: float                # the share of its hull no slot reaches
    fixed_parts: tuple          # part words, in :data:`ORDER`


def _table(data) -> dict:
    if data is None:
        return {}
    try:
        return data.table(TABLE) or {}
    except (GameDataError, AttributeError, OSError, ValueError):
        return {}


def _number(value: object, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def reach_of(data, model: str | None) -> Reach | None:
    """What ``model`` reads (matched by its spelling or upper-cased); None when the game data has
    no table, no record for it, or one without a measurement (a corvette)."""
    table = _table(data)
    if not table or not model:
        return None
    rec = table.get(model)
    if rec is None:
        rec = next((v for k, v in table.items()
                    if isinstance(k, str) and k.upper() == model.upper()), None)
    if not isinstance(rec, dict) or rec.get("kind") == "corvette" \
            or not isinstance(rec.get("slots"), list):
        return None
    drop = _number((table.get("globals") or {}).get("drop_below"), DROP_BELOW)
    shown = set()
    for s in rec["slots"]:
        if isinstance(s, dict) and isinstance(s.get("palette"), str) \
                and isinstance(s.get("colour_alt"), str) \
                and _number(s.get("max"), 0.0) >= drop:
            shown.add((s["palette"], _alt(s["colour_alt"])))
    parts = {str(p).split(":", 1)[0].strip() for p in rec.get("fixed_parts") or ()
             if isinstance(p, str)}
    fixed = _number((rec.get("fixed") or {}).get("share"), 0.0)
    return Reach(model, str(rec.get("kind") or ""), frozenset(shown), fixed,
                 tuple(_ordered(parts)))


def fabricator_writes(data, kind_type: str | None, option: str) -> tuple | None:
    """The save slots (palette, ColourAlt) the Fabricator's colour groups go to on a ship of
    the type ``kind_type`` with the texture option ``option``, in group order (Primary,
    Secondary, Accent): the type's model record's ``fabricator`` (nmsdata 1.34.1). A type the
    game never fabricates (``fabricator`` null: the Shuttle) takes the slots its model reads,
    largest share first. None when the table does not say (older data, or an option it lacks)."""
    table = _table(data)
    rec = next((v for v in table.values() if isinstance(v, dict) and kind_type
                and v.get("ship_class") == kind_type and v.get("kind") == "fabricator"), None)
    if rec is None or "fabricator" not in rec:
        return None
    fab = rec.get("fabricator")
    if fab is None:
        drop = _number((table.get("globals") or {}).get("drop_below"), DROP_BELOW)
        rows = [s for s in rec.get("slots") or () if isinstance(s, dict)
                and _number(s.get("max"), 0.0) >= drop]
    else:
        rows = ((fab.get(option) if isinstance(fab, dict) else None) or {}).get("writes")
    out = tuple((s["palette"], _alt(s["colour_alt"])) for s in rows or ()
                if isinstance(s, dict) and isinstance(s.get("palette"), str)
                and isinstance(s.get("colour_alt"), str))
    return out or None


def _ordered(parts: set) -> list:
    return [p for p in ORDER if p in parts] + sorted(parts - set(ORDER))


def _alt(alt: str) -> str:
    return "Alternative3" if alt == "Alternative4" else alt


def shows(reach: Reach | None, palette: str, alt: str) -> bool:
    """Whether a box for (``palette``, ``alt``) is shown: always without an answer."""
    return reach is None or (palette, _alt(alt)) in reach.shown


def note(reach: Reach | None) -> str:
    """The parts that keep their colour whatever is set, in plain words ("" for none)."""
    if reach is None:
        return ""
    out = []
    if reach.fixed >= MOSTLY:
        out.append("Most of its hull keeps its colour.")
    parts = _ordered(set(reach.fixed_parts))
    if parts:
        named = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
        one = len(parts) == 1 and parts[0] not in _PLURAL
        out.append(f"Its {named} " + ("keeps its colour." if one else "keep their colour."))
    return " ".join(out)
