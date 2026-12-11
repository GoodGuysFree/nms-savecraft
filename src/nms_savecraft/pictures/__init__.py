"""Pictures of a save's assets in the game's colours: ships, multi-tools, the freighter,
exocraft, companions, corvettes, frigates and squadron pilots. The parts a model shows for
its seed (:mod:`.descriptor`), the colours the seed, the save's legacy-colour flag or
customisation give it (:mod:`.colour`), drawn from pre-rendered part layers (:mod:`.compose`);
a corvette put together from its parts (:mod:`.corvette`). All are
ports of the game's code, checked against the game. Standard library only; Tk shows the PNG
(``PhotoImage(data=...)``).

The game data carries them in ``pictures/<set>/`` beside ``icons/`` and ``sets/``, format 2
or 3: ``index.json`` (``format``, ``codec``, ``set``, ``colours``, ``descriptors``,
``palettes``, ``recipes``, ``textures``, ``custom``, ``pets``, ``corvettes``, ``models``:
scene path -> ``parts`` file, ``kind``, ``fixed``, ``name``) and the files it names.

A picture is drawn only where the data says its colours are right (``"colours": true``) and
knows the model, so that every picture drawn is accurate; else there is none. Pictures drawn
are kept for the session: a card shown again costs nothing."""
from __future__ import annotations

import hashlib
import json
import logging
import lzma
import math
import struct
import threading
import zlib
from collections import OrderedDict
from pathlib import Path

from ..saveindex import EXOCRAFT_PLACES, FREIGHTER_PLACE
from . import compose

log = logging.getLogger(__name__)

#: The kinds a picture is drawn for.
KINDS = frozenset({"ship", "corvette", "multitool", "freighter", "exocraft", "companion",
                   "frigate", "pilot"})
#: Each exocraft's model, by its index in VehicleOwnership: .../<X>/<X>.SCENE.MBIN;
#: only for a set whose index.json does not say (newer sets do)
EXOCRAFT_SCENES = {0: "BUGGY", 1: "BIKE", 2: "ROVER", 3: "WHEELEDBIKE", 5: "SUBMARINE",
                   6: "MECH_SUIT"}
#: A corvette's picture, across (as the set's other pictures).
CORVETTE_SIZE = 420
#: The picture set formats this reader draws (NMSP2 parts, colours at run time;
#: NMSP3, the same lzma-packed and coarser: extreme quality is not needed).
FORMATS = frozenset({2, 3})
#: Pictures kept: (data root, set, scene, what else drew it) -> PNG bytes or None.
_KEPT: OrderedDict = OrderedDict()
_KEEP = 256
#: Held while ``_KEPT`` is looked in or changed: the window, the Ship slots pictures and the
#: editors' drawing threads share it (a picture let go between a look and its move
#: to the end raised KeyError). Never held while a picture is drawn.
_KEPT_LOCK = threading.Lock()
#: Each set's pictures, read once: (root, set) -> (PictureSet, the save's readable names) or
#: None when the data has none it can draw.
_SETS: dict = {}


def forget() -> None:
    """Drop every picture and the data read for them (the game data changed)."""
    with _KEPT_LOCK:
        _KEPT.clear()
    _SETS.clear()


def seed_of(text: object) -> int | None:
    """A seed as the core's facts write it ("0x%016X") as a number; None when there is none."""
    if not isinstance(text, str):
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def _set(data) -> tuple[compose.PictureSet, dict] | None:
    if data is None:
        return None
    key = (str(data.root), data.build)
    if key not in _SETS:
        folder = Path(data.root) / "pictures" / data.build
        held = None
        try:
            index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
            if isinstance(index, dict) and index.get("format") in FORMATS \
                    and index.get("colours") is True:
                pics = compose.PictureSet(folder)
                pics.index["models"] = {str(k).upper(): v for k, v in
                                        (pics.index.get("models") or {}).items()
                                        if isinstance(v, dict)}
                held = (pics, _names(data))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.info("the game data's pictures cannot be read", exc_info=True)
        _SETS[key] = held
    return _SETS[key]


def _names(data) -> dict[str, str]:
    """The save's keys to their readable names (the game data's ``save.keys``): a
    customisation is read by its fields' names."""
    out = {}
    try:
        table = data.table("save.keys") or {}
    except ValueError:
        return out
    for k, record in table.items():
        names = record.get("names") if isinstance(record, dict) else None
        if isinstance(names, list) and names and isinstance(names[0], str):
            out[k] = names[0]
    return out


def _readable(value: object, names: dict[str, str]) -> object:
    if isinstance(value, dict):
        return {names.get(k, k): _readable(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_readable(v, names) for v in value]
    return value



def _keep(key: tuple, draw) -> bytes | None:
    """The picture kept under ``key``, else ``draw()``'s (kept, None too)."""
    with _KEPT_LOCK:
        if key in _KEPT:
            _KEPT.move_to_end(key)
            return _KEPT[key]
    png = None
    try:
        png = draw()
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, ZeroDivisionError,
            OverflowError, MemoryError, struct.error, zlib.error, lzma.LZMAError):
        # odd numbers in a save (1e999 reads as infinity) or a damaged picture set: no
        # picture, never an error in the window
        log.info("no picture of %s", key[2], exc_info=True)
    with _KEPT_LOCK:
        _KEPT[key] = png
        while len(_KEPT) > _KEEP:
            _KEPT.popitem(last=False)
    return png


def _png(rgba, size: int) -> bytes:
    rgba, width, height = compose.crop(rgba, size)
    return compose.png_bytes(rgba, width, height)


def fitted_png(png: bytes, box_w: int, box_h: int) -> bytes:
    """A cropped picture scaled to fit ``box_w`` x ``box_h``, shape kept (as the game
    does): any ratio, never a whole-number shrink that halves some pictures and not others."""
    w, h, rgba = compose.read_png_rgba(png)
    rgba, tw, th = compose.fit_box(rgba, w, h, max(1, box_w), max(1, box_h))
    return compose.png_bytes(rgba, tw, th)


def _text(value: object) -> str:
    return json.dumps(value, sort_keys=True) if value else ""


def picture(data, scene: str | None, seed: int | None, *, legacy: bool = False,
            custom: dict | None = None, entry: dict | None = None, place: int | None = None,
            ids: list | None = None, table_seed: int | None = None) -> bytes | None:
    """The PNG of the model ``scene`` (its path in the save, any case) with ``seed``; None when
    the data draws no picture of it or its colours are not right yet. The save's parts as it
    keeps them (obfuscated keys):

    - ``legacy``: a ship's or a multi-tool's legacy-colour flag;
    - ``custom``: a fabricator-built ship's ``CustomData``;
    - ``entry``, ``place``: a ``CharacterCustomisationData`` entry and its place (the
      freighter's, an exocraft's: its preset when nothing was chosen);
    - ``ids``: a companion's ``Descriptors``; ``table_seed``: the seed of the colours when it
      is not ``seed`` (the freighter's home system, a companion's ``ColourBaseSeed``)."""
    held = _set(data)
    if held is None or not scene:
        return None
    pics, names = held
    scene = scene.upper()
    if scene not in pics.index["models"]:
        return None
    key = (str(data.root), data.build, scene, seed, bool(legacy), _text(custom), _text(entry),
           place, tuple(ids or ()), table_seed)

    def draw() -> bytes:
        made = _readable(custom, names) if custom else None
        if entry is not None:
            made = pics.customisation(_readable(entry, names), place)
        parts = [str(i).lstrip("^") for i in ids] if ids else None
        rgba, size = pics.render(scene, seed, ids=parts, legacy=bool(legacy), custom=made,
                                 table_seed=table_seed)
        return _png(rgba, size)
    return _keep(key, draw)


def _corvettes(data):
    """The set's corvette drawer (corvette.py), made once; None when it has none."""
    held = _set(data)
    if held is None:
        return None
    key = (str(data.root), data.build, "corvettes")
    if key not in _SETS:
        made = None
        if held[0].index.get("corvettes"):
            try:
                from .corvette import CorvetteSet
                made = CorvetteSet(Path(data.root) / "pictures" / data.build)
            except (OSError, ValueError, KeyError, TypeError):
                log.info("the game data's corvettes cannot be read", exc_info=True)
        _SETS[key] = made
    return _SETS[key]


#: A corvette's parts are drawn only within these: real ones sit within 33 m of the middle,
#: 60 m across, scaled up to 3 times. The drawing sizes its canvas by
#: them before it shrinks it: parts 1 km apart froze the window, 1000 km asked for 2e13 cells.
CORVETTE_REACH, CORVETTE_SPAN, CORVETTE_SCALE = 1000.0, 300.0, 10.0


def _vector(value: object, most: float) -> list | None:
    if not (isinstance(value, list) and len(value) == 3 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            and abs(v) <= most for v in value)):
        return None
    return value


def _corvette_ok(objects: list) -> bool:
    """Every part of a corvette within reason: a place, an Up and an At of three finite numbers
    within CORVETTE_REACH and CORVETTE_SCALE, UserData a whole number of 64 bits, and the whole
    within CORVETTE_SPAN across."""
    places = []
    for o in objects:
        if not isinstance(o, dict) or not isinstance(o.get("ObjectID"), str):
            return False
        at = _vector(o.get("Position"), CORVETTE_REACH)
        if at is None or _vector(o.get("Up"), CORVETTE_SCALE) is None or (
                _vector(o.get("At"), CORVETTE_SCALE) is None):
            return False
        user = o.get("UserData", 0)
        if not (isinstance(user, int) and not isinstance(user, bool) and 0 <= user < 1 << 64):
            return False
        places.append(at)
    return all(max(p[i] for p in places) - min(p[i] for p in places) <= CORVETTE_SPAN
               for i in range(3))


def corvette_picture(data, objects: list | None) -> bytes | None:
    """The PNG of a corvette made of ``objects`` (its ``PlayerShipBase``'s parts: ObjectID,
    Position, Up, At, UserData); None when there is none to draw. Shown with
    "May be inaccurate"."""
    cs = _corvettes(data)
    if cs is None or not objects or not _corvette_ok(objects):
        return None
    text = json.dumps(objects, sort_keys=True)
    key = (str(data.root), data.build, "corvette", hashlib.sha1(text.encode()).hexdigest())

    def draw() -> bytes:
        rgba, size = cs.render(_readable(objects, _set(data)[1]), size=CORVETTE_SIZE)
        return _png(rgba, size)
    return _keep(key, draw)


def _pets(data) -> dict:
    """A companion's creature id (without ``^``) to its model (the set's ``pets`` file)."""
    held = _set(data)
    key = (str(data.root), data.build, "pets")
    if held is None:
        return {}
    if key not in _SETS:
        table = {}
        name = held[0].index.get("pets")
        if name:
            try:
                table = json.loads((Path(data.root) / "pictures" / data.build / str(name))
                                   .read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.info("the game data's companion models cannot be read", exc_info=True)
        _SETS[key] = {str(k).lstrip("^").upper(): v for k, v in table.items()} \
            if isinstance(table, dict) else {}
    return _SETS[key]


def _vehicles(data) -> tuple[dict[int, tuple[str, int]], int | None]:
    """Each exocraft's (model, customisation place) by its index, and the freighter's place:
    as the set says (index.json "exocraft", "freighter_place"), else as
    Savecraft knows them. A place that differs from the one the save's facts were read at
    draws no picture."""
    held = _set(data)
    index = held[0].index if held is not None else {}
    given = index.get("exocraft")
    out: dict[int, tuple[str, int]] = {}
    if isinstance(given, dict):
        for k, v in given.items():
            try:
                out[int(k)] = (str(v["scene"]), int(v["place"]))
            except (KeyError, TypeError, ValueError):
                continue
    else:
        out = {i: (f"MODELS/COMMON/VEHICLES/{n}/{n}.SCENE.MBIN", EXOCRAFT_PLACES[i])
               for i, n in EXOCRAFT_SCENES.items()}
    place = index.get("freighter_place", FREIGHTER_PLACE)
    return out, place if isinstance(place, int) and not isinstance(place, bool) else None


def of_asset(data, asset, look: dict | None = None) -> bytes | None:
    """The picture of an asset the set draws: a ship, a corvette, a multi-tool, the freighter,
    an exocraft or a companion, with ``look``: what its save keeps for its picture
    (:attr:`saveindex.Facts.looks`); None for any other kind, or none to draw."""
    kind = getattr(asset, "kind", None)
    if kind not in KINDS:
        return None
    look = look if isinstance(look, dict) else {}
    facts = getattr(asset, "facts", None) or {}
    model, index = getattr(asset, "model", None), getattr(asset, "index", None)
    seed = seed_of(facts.get("seed"))
    if kind == "corvette":
        return corvette_picture(data, look.get("objects"))
    if kind in ("ship", "multitool"):
        custom = look.get("custom")
        return picture(data, model, seed, legacy=bool(look.get("legacy")),
                       custom=custom if isinstance(custom, dict) else None)
    if kind in ("freighter", "exocraft"):
        exocraft, freighter_place = _vehicles(data)
        if kind == "freighter":
            if freighter_place != FREIGHTER_PLACE:  # the facts kept another place's look
                return None
            return picture(data, model, seed, entry=look.get("entry") or {},
                           place=freighter_place, table_seed=seed_of(facts.get("home_seed")))
        scene, place = exocraft.get(index, (None, None))
        if scene is None or place != EXOCRAFT_PLACES.get(index):
            return None
        return picture(data, scene, None, entry=look.get("entry") or {}, place=place)
    if kind == "frigate":                  # its class's model (the save names none), its
        held = _set(data)                   # shape from ResourceSeed
        table = held[0].index.get("frigates") if held is not None else None
        drawn = table.get(str(model or "")) if isinstance(table, dict) else None
        scene = drawn.get("scene") if isinstance(drawn, dict) else None
        seed = seed_of(look.get("seed"))
        return picture(data, scene, seed) if scene and seed is not None else None
    if kind == "pilot":                    # its body (NPCResource), parts and colours from
        scene, seed = facts.get("npc"), seed_of(look.get("seed"))   # its seed
        return picture(data, scene, seed) if scene and seed is not None else None
    if kind == "companion":                # its creature's model; its seeds from its save
        scene = _pets(data).get(str(model or "").lstrip("^").upper())
        if not scene or not look.get("seed"):
            return None
        ids = look.get("ids")
        parts = [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []
        return picture(data, scene, seed_of(look["seed"]), ids=parts,
                       table_seed=seed_of(look.get("table")))
    return None


def player_scene(data) -> tuple[str, int] | None:
    """The player's model and its place in CharacterCustomisationData, as the set names them;
    None when the set draws no player."""
    held = _set(data)
    player = held[0].index.get("player") if held is not None else None
    scene = player.get("scene") if isinstance(player, dict) else None
    place = player.get("place", 0) if isinstance(player, dict) else None
    if not isinstance(scene, str) or not isinstance(place, int) or isinstance(place, bool):
        return None
    return scene, place


def preset_parts(data, name: str) -> list[str]:
    """The parts (DescriptorGroups ids) of the look ``name`` built into the game, as the
    picture set keeps it (all 70 presets); none when the set has no
    such look."""
    held = _set(data)
    if held is None or not name:
        return []
    look = (held[0].custom_data().get("presets") or {}).get(str(name).lstrip("^"))
    groups = look.get("DescriptorGroups") if isinstance(look, dict) else None
    return [str(g).lstrip("^") for g in groups if isinstance(g, str)] \
        if isinstance(groups, list) else []


def known_parts(data) -> frozenset[str]:
    """Every part (DescriptorGroups id, upper case, without ``^``) the game's customisation
    groups name, as the picture set keeps them (the table a look's parts are drawn by); empty
    when the set has none, so nothing is told unknown (an outfit's file)."""
    held = _set(data)
    groups = held[0].custom_data().get("groups") if held is not None else None
    return frozenset(str(k).upper() for k in groups) if isinstance(groups, dict) else frozenset()


def outfit_picture(data, outfit) -> bytes | None:
    """The picture of an outfit (:class:`outfits.Outfit`): its own look, or the look built into
    the game it wears; None for an empty slot or a set that draws no player."""
    found = player_scene(data)
    if found is None or outfit.empty:
        return None
    scene, place = found
    if outfit.look is not None:         # as worn: its colours snap to the player's palette
        entry = {"SelectedPreset": "^", "CustomData": outfit.look}
    else:
        entry = outfit.entry or {}
    return picture(data, scene, 0, entry=entry, place=place)
