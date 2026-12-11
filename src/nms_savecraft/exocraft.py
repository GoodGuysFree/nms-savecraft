"""Which exocraft a save can summon (from the game's own rules).

The save has no "owned" flag. An exocraft can be summoned when its Geobay stands in one of the
player's own planet bases (``HomePlanetBase``). Without one, it was built before when it has
been out in the world (``Location`` not 0) or its inventory holds something; else it was never
built. ``VehicleOwnership`` slot 4 is the cut Hovercraft: never available."""
from __future__ import annotations

from nms_save_vault.core import api

SUMMON, GONE, NEVER, CUT = "summon", "gone", "never", "cut"
#: How each is marked where Savecraft lists it ("" for one that can be summoned).
NOTE = {GONE: "built before, Geobay gone", NEVER: "never built", CUT: "never available"}
#: How the grid's title marks one: "(not owned)" or "(geobay gone)".
TITLE_NOTE = {GONE: "Geobay gone", NEVER: "not owned", CUT: "never available"}
#: The Geobays of each ``VehicleOwnership`` slot, as base parts (``ObjectID``).
GEOBAYS = {0: {"^GARAGE_M"}, 1: {"^GARAGE_S"}, 2: {"^GARAGE_L"}, 3: {"^GARAGE_B"},
           5: {"^GARAGE_SUB", "^GARAGE_FLOAT"}, 6: {"^GARAGE_MECH"}}
CUT_SLOT = 4


def never_owned(owner: str | None, index: int | None, data=None) -> bool:
    """Whether the exocraft at ``index`` of ``VehicleOwnership`` was never released, so no
    player owns one: Savecraft never lists, names or offers it (its entry stays in the save
    untouched). By the game data's ``assets.vehicles`` ``unreleased``/``ownable`` (nmsdata
    1.35.1) when ``data`` has them; else slot 4, the cut Hovercraft ("Dragonfly"), which
    no Geobay builds."""
    if owner != "exocraft":
        return False
    record = None
    if data is not None:
        try:
            record = next((r for r in data.table("assets.vehicles").values()
                           if isinstance(r, dict) and r.get("index") == index), None)
        except (ValueError, AttributeError):         # GameDataError: as if not there
            record = None
    if isinstance(record, dict) and isinstance(record.get("unreleased"), bool):
        return record["unreleased"] or record.get("ownable") is False
    if isinstance(record, dict) and isinstance(record.get("ownable"), bool):
        return not record["ownable"]
    return index == CUT_SLOT


def _contexts(root: dict) -> list[tuple[str, dict]]:
    if isinstance(api.get(root, "PlayerStateData"), dict):
        return [("base", api.get(root, "PlayerStateData"))]
    out = []
    for name, outer in (("base", "BaseContext"), ("expedition", "ExpeditionContext")):
        psd = api.get(root, outer, "PlayerStateData")
        if isinstance(psd, dict):
            out.append((name, psd))
    return out


def _location_set(value: object) -> bool:
    if isinstance(value, str):
        return value.strip() not in ("", "0", "0x0")
    return isinstance(value, int) and not isinstance(value, bool) and value != 0


def primary(root: dict) -> dict[str, int | None]:
    """The exocraft in use (``PrimaryVehicle``, the last summoned) by context;
    None where the save does not say or says something the game turns into 0."""
    out = {}
    for context, psd in _contexts(root):
        value = api.get(psd, "PrimaryVehicle")
        ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 6
        out[context] = value if ok else None
    return out


def states(root: dict) -> dict[tuple[str, int], str]:
    """Each exocraft slot's state, by (context, index): SUMMON, GONE, NEVER or CUT."""
    out = {}
    for context, psd in _contexts(root):
        parts = set()
        for base in api.items(psd, "PersistentPlayerBases"):
            if api.get(base, "BaseType", "PersistentBaseTypes") != "HomePlanetBase":
                continue
            parts.update(i for i in (api.get(o, "ObjectID") for o in api.items(base, "Objects"))
                         if isinstance(i, str))         # odd data is no part
        for index, vehicle in enumerate(api.items(psd, "VehicleOwnership")):
            if index == CUT_SLOT:
                out[(context, index)] = CUT
            elif GEOBAYS.get(index, set()) & parts:
                out[(context, index)] = SUMMON
            elif _location_set(api.get(vehicle, "Location")) or any(
                    api.get(s, "Id") for f in ("Inventory", "Inventory_Cargo")
                    for s in api.items(vehicle, f, "Slots")):
                out[(context, index)] = GONE
            else:
                out[(context, index)] = NEVER
    return out
