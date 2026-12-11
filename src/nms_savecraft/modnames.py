"""The names the game makes for its procedural upgrade modules (``items.proctech``, a slot id with
``#seed``): the seed picks a component and adjectives, by the module's quality, as the game
does.
The same name is the module's in a technology slot and, with " Package", in a product slot.

The text ids drawn follow the game's own names (``UP_JETBOOST_COMP_7``, ``UP_NAME_FORMAT``,
...); their texts come with the game data (``text.<language>``, generator 1.8.0 on). No Tk.
"""
from __future__ import annotations

from typing import Callable

M32 = 0xFFFFFFFF
M64 = 0xFFFFFFFFFFFFFFFF
_MWC_A = 0x5A76F899
_MIX_1 = 0x64DD81482CBD31D7
_MIX_2 = 0xE36AA5C613612997

#: The adjective's word in its text id, by quality (Normal, Rare, Epic, Legendary).
_WORD = {"Normal": "COMMON", "Rare": "RARE", "Epic": "EPIC", "Legendary": "SCLASS"}
NAME_FORMAT = "UP_NAME_FORMAT"                       # "%ADJECTIVE% %COMPONENT%"


def _mix(x: int) -> int:
    x &= M64
    x ^= x >> 33
    x = (x * _MIX_1) & M64
    x ^= x >> 33
    x = (x * _MIX_2) & M64
    return x ^ (x >> 33)


class _Rng:
    """The game's multiply-with-carry generator (as pictures.colour seeds it)."""

    __slots__ = ("lo", "hi")

    def __init__(self, seed: int):
        s = seed & M64
        s32 = s & M32
        self.lo = (s32 + (1 if s32 == 0 else 0)) & M32
        self.hi = (((s32 >> 16) | (s32 << 16)) & M32) ^ (s >> 32) ^ s32

    def step(self) -> int:
        x = _MWC_A * self.lo + self.hi
        self.lo, self.hi = x & M32, x >> 32
        return self.lo

    def draw(self, n: int) -> int:
        """1..n, as the name maker draws: ((step * n) >> 32) + 1."""
        return ((self.step() * n) >> 32) + 1

    def child_seed(self) -> int:
        lo1 = self.step()
        lo2 = self.step()
        return _mix((lo2 << 32) | lo1)


def _wang32(s: int) -> int:
    """The 32-bit hash the game gives the slot's seed."""
    s &= M32
    h = ((s ^ 0x3D0000) >> 16) ^ s
    h = (h * 9) & M32
    h ^= h >> 4
    h = (h * 0x1B873593) & M32
    return h ^ (h >> 15)


def parts(stem: str, quality: object, seed: object) -> tuple[str, tuple[tuple[str, str], ...]] | None:
    """(format text id, ((placeholder, text id), ...)) of the module named ``stem`` (its
    record's ``game.Name``) of ``quality`` with ``seed``; None for a quality or seed the game
    does not make names of."""
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= M64 \
            or not isinstance(stem, str) or not stem:
        return None
    r = _Rng(_mix(_Rng(_wang32(seed)).child_seed()))
    comp = f"{stem}_COMP_{r.draw(10)}"                  # always drawn first
    if quality in _WORD:
        return NAME_FORMAT, (("%ADJECTIVE%", f"{stem}_{_WORD[quality]}_ADJ_{r.draw(5)}"),
                             ("%COMPONENT%", comp))
    if quality == "Illegal":
        adjective = f"{stem}_RARE_ADJ_{r.draw(5)}"
        return "UI_ILLEGAL_TECH_FORMAT", (("%ILLEGAL%", f"UP_TECH_ILLEGAL_ADJ_{r.draw(15)}"),
                                          ("%ADJECTIVE%", adjective), ("%COMPONENT%", comp))
    if quality == "Sentinel":
        adjective = f"UP_TECH_SENT_ADJ_{r.draw(20)}"
        return "UI_SENTINEL_TECH_FORMAT", (("%SENT_ADJ%", adjective),
                                           ("%SENT_NOUN%", f"{stem}_NOUN_{r.draw(20)}"))
    if quality == "Robot":
        adjective = f"UP_TECH_ROBO_ADJ_{r.draw(20)}"
        return "UI_BUILDER_TECH_FORMAT", (("%BUI_ADJ%", adjective),
                                          ("%BUI_NOUN%", f"UP_TECH_ROBO_NOUN_{r.draw(34)}"))
    if quality == "SeaTrash":
        return "UI_SALTY_TECH_FORMAT", (("%SALTY%", f"UP_TECH_SALTY_ADJ_{r.draw(12)}"),
                                        ("%COMPONENT%", comp))
    return None


def shared_end(names: list[str]) -> str:
    """The last words every one of ``names`` ends with ("Cockpit" of "Titan-Class Cockpit" and
    "Viper Cockpit"); "" when they share none."""
    split = [n.split() for n in names]
    out: list[str] = []
    for words in zip(*(reversed(s) for s in split)):
        if len(set(words)) != 1:
            break
        out.insert(0, words[0])
    return " ".join(out)


def freighter_name(formats: list, seed: object, text: Callable[[str], str | None],
                   gen) -> str | None:
    """A freighter module's name (as the game makes it): "<module> from <a ghost ship's name>",
    ``formats`` its stem's five (``freighter_formats``), ``gen`` the name generators
    (:func:`namegen.of`; their made-up words). None without them or the texts."""
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= M64 \
            or len(formats) < 5 or gen is None:
        return None
    from .namegen import Rng, cap, fill, mix64, roman
    r = Rng(_wang32(seed))
    a = r.next()
    b = r.next()
    child = mix64((b << 32) | a)
    fmt = text(str(formats[r.below(5)]))            # the same generator's third draw
    if not isinstance(fmt, str):
        return None
    g = Rng(mix64(child))
    ship_fmt = "GHOSTSHIP_NAME_STANDARD"
    if g.next() & 1:
        ship_fmt = f"GHOSTSHIP_NAME_{g.below(21) + 1}"
    code = f"GHOSTSHIP_CODE_{(g.next() >> 30) + 1}"
    longest = (g.next() >> 30) + 5
    proc = cap(gen.word(g, 5, 5, longest))
    num = roman(g.below(18) + 2)
    ship = fill(gen.t(ship_fmt), [("%PROCNAME%", proc), ("%NUM%", num),
                                  ("%CODE%", gen.t(code))])
    return " ".join(fill(fmt, [("%NAME%", ship)]).split())


def name(stem: str, quality: object, seed: object,
         text: Callable[[str], str | None]) -> str | None:
    """The module's name, its texts from ``text`` (an id's text, None when the data has none);
    None when the game data does not carry its format (older data: the caller keeps the
    group's name). A part the data lacks shows as its bare id, as the game shows it."""
    made = parts(stem, quality, seed)
    if made is None:
        return None
    form, drawn = made
    outer = text(form)
    if not isinstance(outer, str):
        return None
    got = {place: text(text_id) or text_id for place, text_id in drawn}
    inner = None
    if form in ("UI_ILLEGAL_TECH_FORMAT", "UI_SALTY_TECH_FORMAT"):
        # %TECHNAME%: the plain name (illegal) or the component (salvaged)
        if form == "UI_ILLEGAL_TECH_FORMAT":
            plain = text(NAME_FORMAT)
            if not isinstance(plain, str):
                return None
            inner = plain.replace("%ADJECTIVE%", got["%ADJECTIVE%"]).replace(
                "%COMPONENT%", got["%COMPONENT%"])
        else:
            inner = got["%COMPONENT%"]
        outer = outer.replace("%TECHNAME%", inner)
    for place, value in got.items():
        outer = outer.replace(place, value)
    return " ".join(outer.split())
