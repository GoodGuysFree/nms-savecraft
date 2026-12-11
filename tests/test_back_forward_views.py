"""Back and Forward return to exactly where the user was (need 29), also after a jump changed the
page, the save, the version or the inventory selected. Ship slots and History keep their save,
version and choice; picking another save or version there is a step Back returns from. Made-up
saves."""
from __future__ import annotations

from types import SimpleNamespace

from .test_gui import app, save, world  # noqa: F401 - the fixtures
from .test_history_page import _two_versions
from .test_shipslots_page import _page
from .test_shipslots_page import window  # noqa: F401 - the fixture


def _pick_save(page, slot):
    at = next(i for i, s in enumerate(page.saves) if s.place.slot == slot)
    page.save_box.current(at)
    page.save_box.event_generate("<<ComboboxSelected>>")
    page.update()


def test_ship_slots_keeps_its_save_and_choice_for_back(window):
    page = _page(window)                        # Hatchery Run, live
    place = page.chosen()
    page.select(3)
    assert page.view() == (place, None, 3, None, "base")
    window.show("assets")
    window.go_back()
    page = window.pages["shipslots"]
    assert window.current == "shipslots" and page.chosen() == place and page.selected == 3


def test_picking_another_save_on_ship_slots_is_a_step(window):
    page = _page(window)
    first = page.chosen()
    page.select(3)
    _pick_save(page, 2)                         # Other
    assert page.chosen() != first
    window.go_back()
    assert page.chosen() == first and page.selected == 3
    window.go_forward()
    assert page.chosen() != first


def test_a_version_gone_from_the_vault_leaves_the_page_as_it_is(window):
    page = _page(window)
    place = page.chosen()
    page.restore((place, "no-such-version", 0, None))
    assert "not in the vault" in window.status_text.get()


def test_history_keeps_the_two_versions_compared_for_back(app, tmp_path, monkeypatch):
    page = _two_versions(app, tmp_path, monkeypatch)
    page.tree.selection_set(["now", "v0"])
    app.update()
    assert page.changes.get_children()              # compared at once
    app.show("assets")
    app.go_back()
    page = app.pages["history"]
    assert app.current == "history"
    assert set(page.tree.selection()) == {"now", "v0"} and page.changes.get_children()


def test_picking_another_save_on_history_is_a_step(app):
    page = app.show("history")
    app.update()
    labels = list(page.places)
    if len(labels) < 2:
        import pytest
        pytest.skip("one save with a playthrough here")
    first = page.save.get()
    other = next(label for label in labels if label != first)
    page.save.set(other)
    page.box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert page.save.get() == other
    app.go_back()
    assert page.save.get() == first


def test_views_are_plain_values():
    from nms_savecraft.gui.pages_shipslots import ShipSlotsPage
    fake = SimpleNamespace(_read_for=(None, 0), _shown_vid=None, selected=None, design=None,
                           context="base")
    assert ShipSlotsPage.view(fake) == (None, None, None, None, "base")
