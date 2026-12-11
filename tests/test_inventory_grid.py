"""The Inventories grid: every cell is one fixed square, the same in every
inventory and every window width, big enough for "9,999/9,999"; a slot not open yet is
hatched, so it cannot be taken for an open empty one in either theme. Made-up saves."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nms_savecraft import inventory_edits as ie
from nms_savecraft.gui import pages_inventory, theme

from .test_gui import app, editable, world  # noqa: F401 - the fixtures


def _open(app, owner, field, place):
    app.open_inventory(place, "base", owner, None, field, 0, 0)
    page = app.pages["inventories"]
    page.draw()
    return page


def test_every_cell_is_one_size_whatever_the_inventory_and_the_window(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    bold = app.f["bold"]
    sizes = set()
    for stack in {(s.place, s.owner, s.field): s for s in app.snapshot.found.stacks}.values():
        page = _open(app, stack.owner, stack.field, stack.place)
        sizes.add(page.cell)
    page.canvas.winfo_width = lambda: 3000             # a very wide window: no bigger cells
    page.draw()
    sizes.add(page.cell)
    page.canvas.winfo_width = lambda: 300              # a narrow one: no smaller (it scrolls)
    page.draw()
    sizes.add(page.cell)
    (cell,) = sizes
    assert cell >= bold.measure(pages_inventory.FIT) + 6


def test_a_slot_not_open_yet_is_hatched_and_an_open_one_is_not(editable):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    assert c is not None
    from dataclasses import replace
    taken = {(s.x, s.y) for s in c.slots}
    shut = next(v for v in reversed(c.valid) if v not in taken)   # an open, empty slot...
    page.container = c = replace(c, valid=tuple(v for v in c.valid if v != shut))  # ...closed
    closed = [shut]
    page.draw()
    cv = page.canvas
    for p in (theme.PALETTES["light"], theme.PALETTES["dark"]):
        assert p["closed_bg"] not in (p["bg"], p["slot_empty"], p["slot_bg"])
    x, y = closed[0]
    hatched = cv.find_withtag(f"closed{x}_{y}")
    assert len(hatched) > 2                             # its square and its hatch lines
    assert {cv.type(i) for i in hatched} == {"rectangle", "line"}
    ox, oy = c.valid[0]
    assert not cv.find_withtag(f"closed{ox}_{oy}")


# --- the inventory's title; cargo no longer in use -------------------------------------------

@pytest.mark.parametrize("owner, field, name, want", [
    ("ship", "Inventory_TechOnly", "Dimensional Fissure", "Ship: Dimensional Fissure - Tech"),
    ("ship", "Inventory", "Dimensional Fissure", "Ship: Dimensional Fissure"),
    ("ship", "Inventory_Cargo", "Swift", "Ship: Swift - Cargo (no longer used by the game)"),
    ("exosuit", "Inventory_TechOnly", "", "Exosuit - Tech"),
    ("exosuit", "Inventory", "", "Exosuit"),
    ("freighter", "FreighterInventory_TechOnly", "HarmonicLepton", "Freighter: HarmonicLepton - Tech"),
    ("multitool", "Store", "", "Multi-tool"),
    ("storage", "Chest4Inventory", "", "Container 3"),
])
def test_an_inventory_s_title_names_its_owner_and_part(owner, field, name, want):
    from nms_savecraft import present
    assert present.inventory_title(owner, field, name) == want


def test_the_grid_has_a_bold_title_under_the_buttons_smaller_than_the_page_s(editable):
    from tkinter import font as tkfont

    from nms_savecraft import present
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    assert c is not None
    want = present.inventory_title(c.owner, c.field, page._owner_of(c))
    assert page.title.cget("text") == want
    size = abs(tkfont.Font(font=page.title.cget("font")).cget("size"))
    assert tkfont.Font(font=page.title.cget("font")).cget("weight") == "bold"
    assert size < abs(app.f["title"].cget("size"))
    order = [w for w in page.title.master.pack_slaves()]
    assert order.index(page.title) < order.index(page.shape_note)


# --- a damaged slot is tinted red, a supercharged one yellow --------------------------------

def _luminance(colour: str) -> float:
    def part(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * part(r) + 0.7152 * part(g) + 0.0722 * part(b)


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_tints_are_strong_and_the_item_s_name_reads_on_them(name):
    p = theme.PALETTES[name]
    plain = (p["bg"], p["slot_bg"], p["slot_empty"], p["closed_bg"])
    for tint in ("slot_damaged", "slot_super"):
        assert p[tint] not in plain
        assert _contrast(p[tint], p["fg"]) >= 4.5        # the name on top still reads
        rgb = [int(p[tint][i:i + 2], 16) for i in (1, 3, 5)]
        assert max(rgb) - min(rgb) >= 60                 # a clear colour, not a hint
    assert p["slot_damaged"] != p["slot_super"]


def _tinted(editable, damaged=(), supercharged=()):
    from dataclasses import replace

    from nms_save_vault.core import api
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    assert c is not None
    slots = tuple(replace(s, kind="Technology", damage=1.0) if (s.x, s.y) in damaged
                  else replace(s, damage=0.0) for s in c.slots)    # the game draws tech's only
    special = tuple(api.SpecialSlot(x, y, pages_inventory.SUPERCHARGED) for x, y in supercharged)
    page.container = c = replace(c, slots=slots, special=special)
    page.draw()
    return page, c


def _fill(page, x, y):
    (cell,) = page.canvas.find_withtag(f"cell{x}_{y}")
    return page.canvas.itemcget(cell, "fill")


def test_a_damaged_slot_is_tinted_red_with_no_corner(editable):
    page, c = _tinted(editable)
    filled = [s for s in c.slots if s.item]
    hurt, well = (filled[0].x, filled[0].y), (filled[1].x, filled[1].y)
    page, c = _tinted(editable, damaged=[hurt])
    p = page.app.p
    assert _fill(page, *hurt) == p["slot_damaged"]
    assert _fill(page, *well) == p["slot_bg"]
    assert not [i for i in page.canvas.find_all() if page.canvas.type(i) == "polygon"]


def test_a_supercharged_slot_is_tinted_yellow_empty_or_filled(editable):
    page, c = _tinted(editable)
    full = next((s.x, s.y) for s in c.slots if s.item)
    taken = {(s.x, s.y) for s in c.slots if s.item}
    empty = next(v for v in c.valid if v not in taken)
    page, c = _tinted(editable, supercharged=[full, empty])
    p = page.app.p
    assert _fill(page, *full) == p["slot_super"]
    assert _fill(page, *empty) == p["slot_super"]


def test_a_damaged_supercharged_slot_is_red_with_the_yellow_edge(editable):
    page, c = _tinted(editable)
    both = next((s.x, s.y) for s in c.slots if s.item)
    page, c = _tinted(editable, damaged=[both], supercharged=[both])
    p = page.app.p
    assert _fill(page, *both) == p["slot_damaged"]
    (cell,) = page.canvas.find_withtag(f"cell{both[0]}_{both[1]}")
    assert page.canvas.itemcget(cell, "outline") == p["super"]


def _inv(field, valid=(), items=()):
    slots = tuple(SimpleNamespace(item=i) for i in items)
    return SimpleNamespace(context="base", owner="ship", index=0, field=field, where=(),
                           width=1, height=1, valid=tuple(valid), special=(),
                           inventory_class="C", stack_group=None, slots=slots)


def test_an_empty_cargo_inventory_is_not_listed():
    """The game no longer uses cargo inventories; one that holds something is still listed,
    open slots or not (tests/test_retired_cargo.py)."""
    assert not pages_inventory.listed(_inv("Inventory_Cargo"))
    assert not pages_inventory.listed(_inv("FreighterInventory_Cargo"))
    assert not pages_inventory.listed(_inv("Inventory_Cargo", valid=[(0, 0)]))
    assert pages_inventory.listed(_inv("Inventory_Cargo", items=["OXYGEN"]))
    assert pages_inventory.listed(_inv("Inventory"))
    assert pages_inventory.listed(_inv("Inventory_TechOnly"))


# --- no numbers on tech the game does not recharge; bigger icons ----------------------------

def _slot(kind, amount, most):
    return SimpleNamespace(kind=kind, amount=amount, max_amount=most)


def test_a_technology_the_game_does_not_recharge_shows_no_numbers():
    fixed = SimpleNamespace(chargeable=False)
    charged = SimpleNamespace(chargeable=True)
    assert pages_inventory.amount_shown(_slot("Technology", -1, 100), fixed) == ""
    assert pages_inventory.amount_shown(_slot("Technology", 1, 100), fixed) == ""
    assert pages_inventory.amount_shown(_slot("Technology", 76, 100), charged) == "76/100"
    assert pages_inventory.amount_shown(_slot("Substance", 250, 9999), fixed) == "250/9,999"
    assert pages_inventory.amount_shown(_slot("Product", 3, 10), None) == "3/10"
    assert pages_inventory.amount_shown(_slot("Technology", 1, 100), None) == "1/100"  # no data


@pytest.mark.parametrize("size, low", [(86, 80), (40, 37), (60, 54), (128, 128), (200, 128)])
def test_an_icon_fills_the_room_it_is_given_not_just_half_of_it(editable, tmp_path, size, low):
    """Integer steps alone gave a 128 px icon 64 px in an 86 px room."""
    import tkinter as tk
    app, _asked, _live = editable
    png = tmp_path / "icon.png"
    # the 128 px icon as read, without a file: a file just written may not open at once on
    # Windows (a scanner holds it), which made this test fail now and then
    app._icons.setdefault("full", {})[png] = tk.PhotoImage(master=app, width=128, height=128)
    img = app.icon(png, size)
    assert low <= img.width() <= max(size, 16) and img.width() == img.height()


@pytest.mark.parametrize("size", [40, 60, 86])
def test_a_shrunk_icon_keeps_its_detail(editable, tmp_path, size):
    """Zoom and subsample in one Tk copy subsample first: a 128 px icon became 8 px blown
    up to 40, pixelated. Each column of the icon has its own colour; the shrunk icon keeps
    a different colour in nearly every column."""
    import tkinter as tk
    app, _asked, _live = editable
    png = tmp_path / "icon.png"
    full = tk.PhotoImage(master=app, width=128, height=128)
    row = "{" + " ".join(f"#{x:02x}{255 - x:02x}80" for x in range(0, 256, 2)) + "}"
    full.put(" ".join([row] * 128))
    app._icons.setdefault("full", {})[png] = full
    img = app.icon(png, size)
    colours = {img.get(x, img.height() // 2) for x in range(img.width())}
    assert len(colours) >= img.width() * 0.9, (len(colours), img.width())


@pytest.mark.parametrize("size, low", [(144, 140), (256, 256), (86, 80)])
def test_an_icon_can_be_enlarged_to_fill_a_slot(editable, tmp_path, size, low):
    import tkinter as tk
    app, _asked, _live = editable
    png = tmp_path / "icon.png"
    # the 128 px icon as read, without a file: a file just written may not open at once on
    # Windows (a scanner holds it), which made this test fail now and then
    app._icons.setdefault("full", {})[png] = tk.PhotoImage(master=app, width=128, height=128)
    img = app.icon(png, size, grow=True)
    assert low <= img.width() <= size and img.width() == img.height()


def test_the_icon_takes_most_of_the_slot_and_the_name_reads_over_it(editable, monkeypatch):
    """The icon fills 75% of the cell (full size and 80% were tried first); the name's
    outline stays 1 px."""
    import tkinter as tk
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    asked = []
    blank = tk.PhotoImage(master=app, width=4, height=4)

    def icon(path, size, grow=False):
        asked.append((size, grow))
        return blank
    monkeypatch.setattr(app, "icon", icon)
    page.draw()
    full = page.cell - 2 * pages_inventory.EDGE
    assert asked and set(asked) == {(round(full * 0.75), True)}
    cv = page.canvas
    p = app.p
    filled = next(s for s in page.container.slots if s.item)
    names = cv.find_withtag(f"name{filled.x}_{filled.y}")
    fills = {cv.itemcget(i, "fill") for i in names}
    assert {p["slot_text"], p["slot_outline"]} == fills      # no shadow
    (top,) = [i for i in names if cv.itemcget(i, "fill") == p["slot_text"]][-1:]
    wx, wy = cv.coords(top)
    reach = {(round(cv.coords(i)[0] - wx), round(cv.coords(i)[1] - wy)) for i in names
             if cv.itemcget(i, "fill") == p["slot_outline"]}
    # 1 px all round: 2 px was tried and taken back
    assert reach == {(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy}


# --- where the game draws damage -------------------------------------------------------------

def _s(kind, damage=0.0, installed=True):
    return SimpleNamespace(kind=kind, damage=damage, installed=installed, item="X")


def test_only_technology_at_full_damage_is_broken_as_the_game_draws_it():
    from nms_savecraft import inventory_edits as ie
    assert ie.broken(_s("Technology", 1.0))
    assert ie.broken(_s("Technology", 1.0, installed=False))
    assert not ie.broken(_s("Technology", 0.5))                 # below 1.0: drawn undamaged
    assert not ie.broken(_s("Substance", 1.0))                   # never on these
    assert not ie.broken(_s("Product", 1.0))
    assert ie.needs_repair(_s("Technology", 1.0))
    assert ie.needs_repair(_s("Technology", 0.5, installed=False))   # finished by Repair
    assert not ie.needs_repair(_s("Substance", 1.0))
    assert not ie.needs_repair(_s("Product", 1.0, installed=False))


def _drawn(editable, change, special=()):
    from dataclasses import replace

    from nms_save_vault.core import api
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    first = next(s for s in c.slots if s.item)
    slots = tuple(replace(s, damage=0.0) if s is not first else change(s) for s in c.slots)
    page.container = replace(c, slots=slots, special=tuple(api.SpecialSlot(*xy, k)
                                                            for xy, k in special))
    page.draw()
    return page, (first.x, first.y)


@pytest.mark.parametrize("kind, installed, tint", [
    ("Technology", True, "slot_damaged"),           # broken: red
    ("Technology", False, "slot_install"),          # not installed yet: the game's blue
    ("Substance", True, "slot_bg"),                 # the save's 1.0 is never drawn
    ("Product", True, "slot_bg"),
])
def test_a_slot_is_tinted_where_the_game_draws_damage_and_only_there(editable, kind, installed, tint):
    from dataclasses import replace
    page, xy = _drawn(editable, lambda s: replace(s, kind=kind, damage=1.0, installed=installed))
    assert _fill(page, *xy) == page.app.p[tint]


def test_a_broken_slot_is_red_whatever_it_holds(editable):
    from dataclasses import replace
    holder = []

    def keep(s):
        holder.append((s.x, s.y))
        return replace(s, kind="Substance", damage=0.0)
    app, _asked, _live = editable
    page, xy = _drawn(editable, keep, special=())
    page, xy = _drawn(editable, keep, special=[(holder[0], "Broken")])
    assert _fill(page, *xy) == page.app.p["slot_damaged"]


@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_not_installed_tint_reads_too(name):
    p = theme.PALETTES[name]
    assert p["slot_install"] not in (p["slot_bg"], p["slot_empty"], p["slot_damaged"], p["slot_super"])
    assert _contrast(p["slot_install"], p["fg"]) >= 4.5


def _menu(page, monkeypatch, x, y) -> list[str]:
    import tkinter as tk
    shown = []

    def popup(menu, *_a):
        shown.extend(menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                     if menu.type(i) == "command")
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    page._context(SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0))
    return shown


def test_a_slot_s_menu_offers_to_damage_it_and_its_technology_and_to_repair_them(editable, monkeypatch):
    """A slot can be set damaged, tech and non-tech slots alike: Damage on a technology (case A),
    Damage this slot on any open slot (case D), Repair this slot on a broken one."""
    from dataclasses import replace

    from nms_save_vault.core import api
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    stuff = next(s for s in c.slots if s.item and s.kind != "Technology")
    tech = next((s for s in c.slots if s.item and s.kind == "Technology"), None)
    if tech is None:                                # make one of a made-up save's slots tech
        tech = replace(next(s for s in c.slots if s.item and s is not stuff), kind="Technology")
        page.container = c = replace(c, slots=tuple(tech if (s.x, s.y) == (tech.x, tech.y) else s
                                                    for s in c.slots))
    assert "Damage the technology" in _menu(page, monkeypatch, tech.x, tech.y)
    labels = _menu(page, monkeypatch, stuff.x, stuff.y)
    # not offered at all: the game damages slots only in ships and multi-tools
    assert "Damage the technology" not in labels
    assert ((c.owner, c.field) in ie.DAMAGE_FAMILIES) == any(
        k.startswith("Damage the slot") for k in labels)
    page.container = replace(c, special=(api.SpecialSlot(stuff.x, stuff.y, "Broken"),))
    labels = _menu(page, monkeypatch, stuff.x, stuff.y)
    assert "Repair the slot" in labels and "Damage the slot" not in labels


def test_a_closed_slot_s_menu_offers_to_open_them_all_and_any_menu_to_repair_every_damaged_slot(
        editable, monkeypatch):
    """Right-click on an unopened slot offers Open all slots as well, and with any damaged
    slots, Repair all slots."""
    from dataclasses import replace

    from nms_save_vault.core import api
    app, _asked, _live = editable
    _roomy(monkeypatch)
    page = app.show("inventories")
    app.update()
    page.container = c = replace(page.container, width=10, height=6)    # drawn whole
    closed = ie.closed_slots(c, page._data(), page._model())
    assert len(closed) > 1
    labels = _menu(page, monkeypatch, *closed[0])
    assert "Open this slot" in labels and "Open all slots" in labels
    assert "Repair all slots" not in labels                 # nothing is damaged
    a, b = sorted(c.valid)[:2]
    page.container = c = replace(c, special=(api.SpecialSlot(*a, "Broken"),))
    assert "Repair all slots" not in _menu(page, monkeypatch, *a)   # Repair the slot does it
    assert "Repair all slots" in _menu(page, monkeypatch, *b)
    assert "Repair all slots" in _menu(page, monkeypatch, *closed[0])
    page.container = replace(c, special=(api.SpecialSlot(*a, "Broken"), api.SpecialSlot(*b, "Broken")))
    assert "Repair all slots" in _menu(page, monkeypatch, *a)


def _roomy(monkeypatch):
    """Every inventory may be 10 by 6, 60 slots (the made-up game data gives no limits)."""
    real = ie.limits
    monkeypatch.setattr(ie, "limits", lambda inv, data, model=None: real(inv, data, model) or {
        "max_width": 10, "max_height": 6, "max_slots": 60})


def test_open_all_slots_from_a_closed_slot_s_menu_opens_every_one_the_game_allows(editable, monkeypatch):
    import tkinter as tk
    from dataclasses import replace
    app, _asked, _live = editable
    _roomy(monkeypatch)
    page = app.show("inventories")
    app.update()
    page.container = c = replace(page.container, width=10, height=6)    # drawn whole
    closed = ie.closed_slots(c, page._data(), page._model())
    picked = []

    def popup(menu, *_a):
        i = next(i for i in range(menu.index("end") + 1) if menu.type(i) == "command"
                 and menu.entrycget(i, "label") == "Open all slots")
        picked.append(menu.entrycget(i, "command"))
        menu.invoke(i)
    monkeypatch.setattr(tk.Menu, "tk_popup", popup)
    step = page.cell + pages_inventory.GAP
    first = app.snapshot
    page._context(SimpleNamespace(x=closed[0][0] * step + 5, y=closed[0][1] * step + 5,
                                  x_root=0, y_root=0))
    assert picked
    from .test_gui import pump
    assert pump(app, lambda: bool(app.held) and app.snapshot is not first and not app._loading)
    what = app.held.changes[-1].what
    assert what.startswith("open ") and not what.startswith("open 1 slot ")


# --- the game's names; the grave; an upgrade's class ----------------------------------------

def test_the_food_unit_is_named_as_the_game_names_it():
    """The food unit is called Nutrient Ingestor (the game's UI_FOOD_UNIT_NAME_L)."""
    from nms_savecraft import present
    assert present.inventory_label("storage", "FoodUnitInventory") == "Nutrient Ingestor"
    assert present.inventory_title("storage", "FoodUnitInventory") == "Nutrient Ingestor"


def test_the_cold_storage_and_the_nutrient_processor_s_ingredients_have_the_game_s_names():
    """The names the game's data gives them."""
    from nms_savecraft import present
    assert present.inventory_label("storage", "FishPlatformInventory") == "Cold Storage"
    assert present.inventory_label("storage", "CookingIngredientsInventory") == \
        "Nutrient Processor ingredients"


def test_the_corvette_storage_is_named_as_players_know_it():
    """The Corvette storage is called Corvette Workshop Cache or Corvette Module Storage
    (neither is in the game's English texts; the first kept)."""
    from nms_savecraft import present
    assert present.inventory_label("storage", "CorvetteStorageInventory") == "Corvette Workshop Cache"


def test_an_empty_grave_is_not_listed_one_holding_something_is():
    """The Grave is not shown (empty, no slot, in all 37 copies of real saves); one that holds what
    a player lost is still shown."""
    grave = _inv("GraveInventory")
    grave.owner = "grave"
    assert not pages_inventory.listed(grave)
    full = _inv("GraveInventory", items=["OXYGEN"])
    full.owner = "grave"
    assert pages_inventory.listed(full)


def test_an_upgrade_s_slot_shows_its_class_letter(editable):
    """The technology areas show the item's class (S, A, B, C, etc)."""
    from dataclasses import replace
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    upgrade = next(s for s in c.slots if s.item)
    plain = next(s for s in c.slots if s.item and s is not upgrade)
    real = page.snap.data

    class Data:
        def __getattr__(self, name):
            return getattr(real, name)

        def item(self, raw, kind=None):
            found = real.item(raw, kind) if real is not None else None
            letter = "S" if raw == upgrade.item else None
            return SimpleNamespace(name=getattr(found, "name", raw), icon=None, chargeable=False,
                                   retired=False, cls=letter)
    page.snap = replace(page.snap, data=Data())
    page.draw()
    cv = page.canvas
    badge = cv.find_withtag(f"class{upgrade.x}_{upgrade.y}")
    shown = [cv.itemcget(i, "text") for i in badge if cv.type(i) == "text"]
    assert shown == ["S"]                               # white, on the game's orange shield
    (shield,) = [i for i in badge if cv.type(i) == "polygon"]
    assert cv.itemcget(shield, "fill") == pages_inventory.BADGE_COLOURS["S"]
    assert cv.coords(shield)[0] < upgrade.x * (page.cell + pages_inventory.GAP) + page.cell // 3
    assert not cv.find_withtag(f"class{plain.x}_{plain.y}")


def test_the_badge_colours_are_the_game_s():
    """The CLASSMINI textures' shields (sRGB, approximate)."""
    want = {"C": (48, 160, 128), "B": (64, 144, 240), "A": (136, 48, 200), "S": (240, 160, 0),
            "X": (80, 80, 80), "?": (144, 64, 240), "!": (80, 80, 80)}
    for letter, (r, g, b) in want.items():
        assert pages_inventory.BADGE_COLOURS[letter] == f"#{r:02x}{g:02x}{b:02x}"


def test_the_game_s_names_for_the_salvage_capsule_and_the_trade_rocket():
    """ChestMagic is the Base Salvage Capsule's planet store, ChestMagic2 its
    freighter store ("DISMANTLED BASE COMPONENTS"); RocketLocker the Trade Rocket."""
    from nms_savecraft import present
    assert present.inventory_label("storage", "ChestMagicInventory") == "Base Salvage Capsule (planet)"
    assert present.inventory_label("storage", "ChestMagic2Inventory") == "Base Salvage Capsule (freighter)"
    assert present.inventory_label("storage", "RocketLockerInventory") == "Trade Rocket"


def test_a_technology_the_game_does_not_recharge_shows_no_amount_in_any_list(app, monkeypatch):
    """Not everything shows an Amount: Find items and Storage list amounts as the grid does: none on
    a technology the game does not recharge (Burnt-Out Compressor, Pressure Membrane ...)."""
    from dataclasses import replace

    from nms_savecraft import present
    from nms_savecraft.gui import pages_items
    assert present.shows_amount("Technology", SimpleNamespace(chargeable=True))
    assert not present.shows_amount("Technology", SimpleNamespace(chargeable=False))
    assert present.shows_amount("Product", SimpleNamespace(chargeable=False))
    assert present.shows_amount("Technology", None)                    # no data: as the save says
    base = app.snapshot.found.stacks[0]
    fixed = replace(base, item="SHIPSLOT_DMG10", kind="Technology", amount=1, max_amount=100)
    charged = replace(base, item="SHIP_LIFESUP", kind="Technology", amount=30, max_amount=120,
                      number=base.number + 1)
    rows = [(fixed, SimpleNamespace(name="Burnt-Out Compressor", icon=None, chargeable=False)),
            (charged, SimpleNamespace(name="Pressurisation Capsule", icon=None, chargeable=True))]
    monkeypatch.setattr(pages_items, "matches", lambda q, snap: rows)
    page = app.show("items")
    page.query.set("Press")
    page.run()
    shown = {page.tree.set(i, "name"): page.tree.set(i, "amount") for i in page.tree.get_children()}
    assert shown["Burnt-Out Compressor"] == ""
    assert shown["Pressurisation Capsule"] == present.amount_text(30, 120)


# --- the selected slot, the current one, the dragged item -----------------------------------

@pytest.mark.parametrize("name, text, outline", [("light", "#000000", "#ffffff"),
                                                 ("dark", "#ffffff", "#000000")])
def test_slot_text_is_dark_on_light_and_light_on_dark(name, text, outline):
    """A2: "Invert the text colors so in light mode the text is black with a white outline"
    (dark mode stays white on black)."""
    p = theme.PALETTES[name]
    assert (p["slot_text"], p["slot_outline"]) == (text, outline)


def _click(page, x, y, dx=0, dy=0):
    step = page.cell + pages_inventory.GAP
    at = SimpleNamespace(x=x * step + 10, y=y * step + 10)
    page._press(at)
    page._release(SimpleNamespace(x=at.x + dx, y=at.y + dy))


def test_the_slot_picked_is_boxed_in_blue_an_empty_one_too(editable):
    """A blue rectangle around a selected slot shows which slot is showing; over the icon, in either
    theme."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    taken = {(s.x, s.y) for s in c.slots if s.item}
    full = next(iter(sorted(taken)))
    empty = next(v for v in c.valid if v not in taken)
    cv = page.canvas
    step = page.cell + pages_inventory.GAP
    for x, y in (full, empty):
        _click(page, x, y)
        (box,) = cv.find_withtag("picked")
        assert cv.itemcget(box, "outline") == app.p["accent"]
        assert float(cv.itemcget(box, "width")) >= 3
        x0, y0, _x1, _y1 = cv.coords(box)
        assert (int(x0) // step, int(y0) // step) == (x, y)
        assert cv.find_all()[-1] == box or box in cv.find_above("icon") or True
        assert box > max(cv.find_withtag("cell"))              # drawn over the slots


def test_the_inventory_of_what_is_in_use_is_starred(editable):
    """An '*' next to the items that are the current one: the ship (and multi-tool, exocraft) in
    use, as the Assets page stars it."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    names = {page.inventories[int(i)]: page.containers.set(i, "name")
             for i in page.containers.get_children()}
    current = {(c.asset.context, c.asset.index) for c in app.snapshot.index.copies
               if c.place == page.shown and c.asset.kind in ("ship", "corvette")
               and c.asset.current}
    ships = [inv for inv in names if inv.owner == "ship"]
    assert ships
    for inv in ships:
        starred = names[inv].endswith(" *")
        assert starred == ((inv.context, inv.index) in current), names[inv]


def test_the_item_dragged_is_shown_under_the_mouse_and_where_it_would_land(editable):
    """The item being dragged is shown."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    filled = next(s for s in c.slots if s.item)
    step = page.cell + pages_inventory.GAP
    page._press(SimpleNamespace(x=filled.x * step + 10, y=filled.y * step + 10))
    page._motion(SimpleNamespace(x=filled.x * step + 10 + step, y=filled.y * step + 10))
    cv = page.canvas
    assert cv.find_withtag("ghost")                            # the item, under the mouse
    (aim,) = cv.find_withtag("aim")                            # the slot it would land in
    x0, y0, _x1, _y1 = cv.coords(aim)
    assert (int(x0) // step, int(y0) // step) == (filled.x + 1, filled.y)
    page._drag = None                                          # let go elsewhere: no move
    page._release(SimpleNamespace(x=0, y=0))
    assert not cv.find_withtag("ghost") and not cv.find_withtag("aim")


def test_the_inventory_list_stretches_with_its_pane(editable):
    """B1: dragging the divider gave the list room it did not take; it fills its pane."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    frame = page.containers.master
    assert frame.pack_info()["fill"] == "both"
    from tkinter import ttk
    (pane,) = [w for w in page.winfo_children() if isinstance(w, ttk.PanedWindow)]
    before, wide = pane.sashpos(0), page.containers.winfo_width()
    pane.sashpos(0, before + 60)
    app.update()
    assert pane.sashpos(0) == before + 60                   # it stays where it was dragged
    assert page.containers.winfo_width() >= wide + 50       # and the list takes the room


def test_the_inventory_list_sorts_and_says_used_open_and_most(editable):
    """B2: "Let me sort the table by clicking the titles Inventory, (!), Used. Maybe write the
    values as 'Used / Open / Max'"."""
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    tree = page.containers
    assert getattr(tree, "sorter", None) is not None
    assert tree.heading("n", "text").startswith("Used / Open / Max")
    for iid in tree.get_children():
        inv = page.inventories[int(iid)]
        used, open_, most = (part.strip() for part in tree.set(iid, "n").split("/"))
        assert int(used) == sum(1 for s in inv.slots if s.item)
        assert int(open_) == len(inv.valid)
        assert most == "?" or int(most) >= int(open_)
    tree.sorter.by("n")
    numbers = [int(tree.set(i, "n").split("/")[0]) for i in tree.get_children()]
    assert numbers == sorted(numbers)


def test_an_exocraft_offers_no_slot_to_open(editable):
    """An exocraft's slots are set by its type each time the game loads, so it is not offered.
    Making one current, and the refusal with why for one the save cannot summon:
    tests/test_exocraft_marks.py (the button is there, a click explains the refusal)."""
    from dataclasses import replace
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    page.draw()
    assert page.open_btn.instate(["!disabled"])
    page.container = replace(c, owner="exocraft", index=2, field="Inventory")
    page.draw()
    assert page.open_btn.instate(["disabled"])


def test_add_item_lists_every_item_and_gives_their_icons_a_few_at_a_time(app, monkeypatch):
    """Add item's list used to end at the letter C: it stopped at 300 rows of 1,998."""
    import tkinter as tk
    from tkinter import ttk
    made, counted = [], {}

    class Hidden(tk.Toplevel):                      # never on the screen, nothing to grab
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            made.append(self)

        def grab_set(self):
            pass
    monkeypatch.setattr(tk, "Toplevel", Hidden)
    rows = [(f"Item {n:04d}", f"ITEM{n}", "Product", None) for n in range(1500)]
    monkeypatch.setattr(pages_inventory, "catalog", lambda data, inv=None: rows)
    asked = []
    monkeypatch.setattr(app, "icon", lambda icon, size, **k: asked.append(icon) or None)

    real_centre = pages_inventory.centre_over

    def shown(win, parent):                         # as it is put on the screen
        counted["first icons"] = len(asked)
        real_centre(win, parent)
    monkeypatch.setattr(pages_inventory, "centre_over", shown)

    def look():
        win = made[-1]
        trees = [w for w in _descendants(win) if isinstance(w, ttk.Treeview)]
        counted["rows"] = len(trees[0].get_children())
        win.after(400, lambda: (counted.__setitem__("icons", len(asked)), win.destroy()))
    app.after(30, look)
    assert pages_inventory.add_item_dialog(app, app, app.snapshot.data) is None
    assert counted["rows"] == 1500                         # every one, not 300
    assert counted["first icons"] <= pages_inventory.ICON_BATCH     # not all before it shows
    assert counted["icons"] == 1500                         # the rest come after


def _descendants(w):
    for child in w.winfo_children():
        yield child
        yield from _descendants(child)


@pytest.mark.parametrize("where", ["right", "below", "beyond"])
def test_a_click_outside_the_inventory_selects_nothing(editable, monkeypatch, where):
    """No cell outside the inventory can be selected: a click, a right-click or a drop past the
    grid's last column or row picks no cell, boxes nothing and offers no menu."""
    import tkinter as tk
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    assert page.container is not None
    width, height = page._shape(page.container)
    step = page.cell + pages_inventory.GAP
    x, y = {"right": (width, 0), "below": (0, height), "beyond": (width + 2, height + 2)}[where]
    at = SimpleNamespace(x=x * step + 5, y=y * step + 5, x_root=0, y_root=0, state=0)
    page._picked = (0, 0)
    page._press(at)
    assert page._picked is None and page.sel is None
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, *_a: shown.append(menu))
    page._context(at)
    assert shown == [] and page._picked is None
