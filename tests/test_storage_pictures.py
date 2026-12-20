"""The Storage page's card shows a picture of what is parked, from its own file: an asset drawn
from the same model, seed and look as in its save, an egg or a stack by its icon. Made-up saves
and a temp vault only."""
from __future__ import annotations

import struct
import zlib
from types import SimpleNamespace

import pytest
from nms_save_vault.core import api

from nms_savecraft import parkedpics, pictures, saveindex, share, storage

from .test_gui import applied, pump, world  # noqa: F401 - the fixtures
from .test_storage_page import _copy, _fresh, parking  # noqa: F401 - the fixture


def _asked(monkeypatch):
    asked = []
    monkeypatch.setattr(pictures, "picture",
                        lambda data, scene, seed, **k: asked.append((scene, seed, k)) or b"png")
    return asked


def test_a_ship_is_drawn_from_its_file_as_from_its_save(monkeypatch):
    from .test_ship_type import built_hauler
    asked = _asked(monkeypatch)
    root = built_hauler()
    ship = next(a for a in api.assets_of(root) if a.kind == "ship")
    looks = saveindex.looks_of(root, [ship])
    assert pictures.of_asset(object(), ship, looks.get(saveindex.name_key(ship)))
    assert parkedpics.picture(object(), share.read_shared(share.export_asset(root, ship, 4233)))
    assert asked[0] == asked[1] and asked[0][0] and asked[0][2]["custom"]


def test_a_stack_and_an_egg_show_their_items():
    def named(**fields):
        return parkedpics._named(fields)
    data = SimpleNamespace(item=lambda raw, kind: ("item", raw, kind),
                           egg_item=lambda raw, creature: ("egg", raw, creature))
    stack = SimpleNamespace(kind="stack", entry=named(
        Id="^OXYGEN", Type={"InventoryType": "Substance"}))
    egg = SimpleNamespace(kind="egg", entry=named(CreatureID="^QUAD"), item=named(Id="^EGG3"))
    assert parkedpics.item(data, stack) == ("item", "OXYGEN", "Substance")
    assert parkedpics.item(data, egg) == ("egg", "EGG3", "^QUAD")
    base = SimpleNamespace(kind="base", entry={})
    assert parkedpics.picture(data, base) is None and parkedpics.item(data, base) is None
    assert parkedpics.picture(None, stack) is None and parkedpics.item(None, stack) is None


def test_a_damaged_file_holds_nothing_to_draw():
    assert storage.shared_in(b"{") is None and storage.shared_in(b"\xff") is None
    assert storage.shared_in(b"[]") is None


def test_the_card_shows_it_waiting_and_parked(parking, monkeypatch):
    from nms_savecraft.gui import actions
    window, _live, _vault, _notes = parking
    png = _png()
    asked = []
    monkeypatch.setattr(parkedpics, "picture",
                        lambda data, shared: asked.append((shared.kind, shared.name)) or png)

    def shown():
        page = window.show("storage")
        page.tree.selection_set(next(iter(page.rows)))
        page._show_card()
        return page
    assert actions.park(window, _copy(window, "Spare")) is not None
    pump(window, lambda: not window.stale)
    page = shown()                                      # waiting to be parked
    assert page.picture is not None and page.picture.winfo_exists()
    applied(window)
    _fresh(window)
    page = shown()
    assert page.picture is not None and set(asked) == {("multitool", "Spare")}

    def fails(data, shared):
        raise ValueError("no picture")
    monkeypatch.setattr(parkedpics, "picture", fails)   # extra: the card is whole all the same
    page = shown()
    assert page.picture is None and "Fetch back..." in page.buttons


def _png() -> bytes:
    """A red square of 8 pixels."""
    def part(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(
            ">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress((b"\0" + b"\xff\0\0" * 8) * 8)) + part(b"IEND", b""))
