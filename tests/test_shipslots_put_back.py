"""Put it back for a design no ship uses: its right-click menu offers Put it back when the slot it
came from is known and that slot can take it, also as a button on the side panel (Use for slot,
Remove, Copy design to clipboard, Put it back, greyed when nothing is selected). Made-up saves:
Hatchery Run keeps the Hammer of the Deep's 85-part design (made for slot 3) where no ship uses
it."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import shipslots
from nms_savecraft.gui import itemactions
from nms_savecraft.gui import pages_shipslots as ps

from .test_gui import applied
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture


def _hammer_design(page):
    return next(d for d in page.slots.orphans if d.parts == 85)


def test_the_side_panel_has_put_it_back_after_its_other_buttons(window):
    page = _page(window)
    assert ps.SIDE == ("use", "remove", "copy_side", "put_back")
    assert page.buttons["put_back"].cget("text") == "Put it back"
    page.select(None, None)
    page._states()
    assert page.buttons["put_back"].instate(["disabled"])          # nothing chosen
    acts = {a.text: a for a in page._design_actions()}
    assert acts["Put it back"].why == itemactions.CHOOSE_DESIGN


def test_a_design_goes_back_onto_the_corvette_it_was_made_for(window):
    page = _page(window)
    design = _hammer_design(page)
    assert design.made_for == 2
    page.select(None, design.at)
    page._states()
    acts = {a.text: a for a in page._design_actions()}
    assert acts["Put it back"].why == ""
    assert page.buttons["put_back"].instate(["!disabled"])
    with testing.game_closed():
        page.buttons["put_back"].invoke()
        assert len(window.held) == 1
        applied(window)
    page = _page(window)
    hammer = page.slots.cards[2]
    assert hammer.designs and hammer.designs[0].parts == 85


def test_its_right_click_menu_offers_it_too(window, monkeypatch):
    page = _page(window)
    design = _hammer_design(page)
    shown = []
    monkeypatch.setattr(page, "_popup", lambda _e, groups: shown.append(groups))
    page._design_menu(None, design.at)
    assert "Put it back" in [a.text for a in shown[0][0]]


def test_a_design_whose_slot_is_not_known_or_holds_no_corvette_says_why(window):
    page = _page(window)
    design = _hammer_design(page)
    unknown = shipslots.Design(at=design.at, slot=design.slot, parts=design.parts,
                               made=design.made, made_for=None)
    assert page._put_back_why(unknown) == ps.MADE_FOR_UNKNOWN
    fighter = shipslots.Design(at=design.at, slot=design.slot, parts=design.parts,
                               made=design.made, made_for=0)       # slot 1: a fighter
    assert page._put_back_why(fighter) == "slot 1 holds no corvette"
