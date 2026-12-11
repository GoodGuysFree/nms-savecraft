"""Move or copy to another inventory lists a full inventory too, marked "(full)", instead of
leaving it out (a full freighter used to be missing from the list)."""
from __future__ import annotations

from types import SimpleNamespace

from nms_savecraft.gui import pages_inventory as pi


def _inv(owner, free, tech=False):
    return SimpleNamespace(owner=owner, field="FreighterInventory_TechOnly" if tech else "X",
                           free=free)


def test_a_full_inventory_is_listed_and_marked(monkeypatch):
    monkeypatch.setattr(pi.ie, "tech_only", lambda inv: inv.field.endswith("_TechOnly"))
    monkeypatch.setattr(pi.ie, "free_slots", lambda inv: [(0, 0)] if inv.free else [])
    full, room, tech, grave = (_inv("freighter", False), _inv("ship", True),
                               _inv("freighter", True, tech=True), _inv("grave", True))
    assert [pi._listed(i) for i in (full, room, tech, grave)] == [True, True, False, False]
    assert pi.target_name("Freighter", full) == "Freighter (full)"
    assert pi.target_name("Ship: Swift", room) == "Ship: Swift"
