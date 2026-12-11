"""The outfit copy and the player's look from
another save. Made-up saves in temp folders; no real dialog opens.

A copy within one save passed no source to bind, so a copy made from a change just taken
back (the game saved that save since) was held anyway: a look that is in no save.
What the player wears from a stored slot (^OUTFITn) had no name, so copying it into a
slot wrote an empty name.
A look built into the game (an Autophage preset) was never checked for unlocks.
The account's season, Twitch and platform unlocks count for a customisation part too, not
only UnlockedSpecials.
Take a look from another save copied ^OUTFITn as it was, so the target wore its own
stored outfit n, not the source's look."""
from __future__ import annotations

from types import SimpleNamespace
from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import appearance, outfits, pictures, writer
from nms_savecraft.edits import EditError
from nms_savecraft.gui import actions

from .test_gui import pump
from .test_outfits import a_save, applied, parts_of, psd_of
from .test_outfits_page import _page, window, world  # noqa: F401 - fixtures
from .test_outfits_page import a_save as page_save


def _stub(records):
    return SimpleNamespace(table=lambda name: records if name == "rules.unlocks" else {},
                           item=lambda rid: None)


def _answers(monkeypatch, save_prefix, slot_label, told):
    def choose(_p, _a, question, names, **_k):
        if question.startswith("Copy the outfit into which save"):
            return next(i for i, n in enumerate(names) if n.startswith(save_prefix))
        return names.index(slot_label)
    monkeypatch.setattr(actions, "choose", choose)
    # the slot list takes Ctrl+click: answered here, never shown
    monkeypatch.setattr(actions, "choose_many",
                        lambda _p, _a, question, names, allowed, **_k: [names.index(slot_label)])
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)   # copy only
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)


def test_a_copy_within_one_save_made_from_a_change_taken_back_is_not_held(
        window, world, monkeypatch):
    live, _data, _vault = world
    told: list = []
    page = _page(window, slot=1)
    _answers(monkeypatch, "First", "Into Outfit 3  (empty)", told)
    with testing.game_closed():
        assert actions.copy_outfit(window, page.chosen(), page.found[1]) is not None
    assert pump(window, lambda: not window.stale and not window._loading)
    page = _page(window, slot=1)
    ghost = page.found[3]                               # the copy, as held
    testing.write_steam_save(live, 1, page_save("First", stored=(("Q",),) + ((),) * 5),
                             member=1, name="First", saved_at=1_790_000_900)     # the game saved
    _answers(monkeypatch, "First", "Wear it now", told)
    with testing.game_closed():
        made = actions.copy_outfit(window, page.chosen(), ghost)
    assert made is None
    worn = outfits.outfits_of(writer.root_now(window.held, page.chosen()))[0]
    assert outfits.parts(worn.look) != ["B", "X"]


def test_what_it_wears_from_a_named_slot_keeps_that_name():
    source = a_save(wears=(), preset="^OUTFIT1", stored=(("X",),) + ((),) * 5,
                    names=["Best", "", "", "", "", ""])
    worn = outfits.outfits_of(source)[0]
    assert worn.name == "Best"
    target = a_save(stored=((),) * 6, names=["", "", "Keep me", "", "", ""])
    after = psd_of(applied(target, outfits.copy_outfit(target, worn, "Source", slot=2)))
    assert api.items(after, "OutfitNames")[2] == "Best"
    with pytest.raises(EditError, match="already"):    # into the slot it wears: the same
        outfits.copy_outfit(source, worn, "S", slot=0)


def test_a_look_built_into_the_game_is_checked_for_unlocks(monkeypatch):
    records = {"BUI_HEAD_7": {"list": "KnownSpecials",
                              "unlocks": [{"kind": "part", "group": "BHEAD_9"}]}}
    monkeypatch.setattr(pictures, "preset_parts",
                        lambda data, name: ["BHEAD_9", "FREE"] if name == "BUI_4" else [])
    preset = outfits.outfits_of(a_save(wears=(), preset="^BUI_4"))[0]
    assert [m.id for m in outfits.missing_unlocks(_stub(records), preset, a_save(), None)] == \
        ["BUI_HEAD_7"]


def test_the_account_s_reward_unlocks_count_for_a_part():
    records = {"EXPD_ATLASHELM": {"list": "KnownSpecials",
                                  "unlocks": [{"kind": "part", "group": "ATLAS_HELM"}]}}
    outfit = outfits.outfits_of(a_save(stored=(("ATLAS_HELM",),) + ((),) * 5))[1]
    for name in ("UnlockedSeasonRewards", "UnlockedTwitchRewards", "UnlockedPlatformRewards"):
        account = testing.obfuscated({"UserSettingsData": {name: ["^EXPD_ATLASHELM"]}})
        assert outfits.missing_unlocks(_stub(records), outfit, a_save(), account) == [], name


def test_take_a_look_gives_the_source_s_worn_outfit_not_the_target_s_own_slot():
    source = a_save(wears=(), preset="^OUTFIT1", stored=(("X",),) + ((),) * 5)
    target = a_save(wears=("MINE",), stored=(("Y",),) + ((),) * 5)
    after = applied(target, appearance.take_look(source, target, "Source"))
    worn = outfits.outfits_of(after)[0]
    assert outfits.parts(worn.look) == ["X"] and worn.worn_slot is None
    assert parts_of(api.items(psd_of(after), "Outfits")[0]) == ["Y"]          # its own stay
    both = applied(target, appearance.take_look(source, target, "Source", outfits=True))
    assert outfits.parts(outfits.outfits_of(both)[0].look) == ["X"]


# --- cleanups ----------------------------------------------------------------------------------

def test_the_outfits_page_draws_nothing_after_it_is_gone(window):
    page = _page(window)
    assert page._job is not None                        # pictures to come
    gen = page._gen
    page.destroy()
    assert page._job is None and page._gen > gen

def test_a_part_only_an_entitlement_unlocks_is_named_and_never_written():
    records = {"REG_HEAD_XO": {"list": "KnownSpecials", "never_write": True,
                               "unlocks": [{"kind": "part", "group": "XO_HEAD"}]}}
    outfit = outfits.outfits_of(a_save(stored=(("XO_HEAD",),) + ((),) * 5))[1]
    (missing,) = outfits.missing_unlocks(_stub(records), outfit, a_save(), None)
    assert missing.id == "REG_HEAD_XO" and not missing.writable
    target = a_save(stored=((),) * 6, names=[""] * 6)
    edit = outfits.copy_outfit(target, outfit, "S", slot=0, unlock=[missing])
    assert "unlock" not in edit.what                    # nothing it could unlock
    assert api.items(psd_of(applied(target, edit)), "KnownSpecials") == []


def test_a_look_of_another_shape_is_not_copied_into_a_slot_or_worn():
    source = a_save(stored=(("X",),) + ((),) * 5)
    look = api.items(psd_of(source), "Outfits")[0]
    look["extra"] = 1                                   # a field the target's looks lack
    outfit = outfits.outfits_of(source)[1]
    target = a_save(stored=((),) * 6, names=[""] * 6)
    with pytest.raises(EditError, match="shape"):
        outfits.copy_outfit(target, outfit, "S", slot=0)
    with pytest.raises(EditError, match="shape"):
        outfits.copy_outfit(target, outfit, "S", slot=None)
