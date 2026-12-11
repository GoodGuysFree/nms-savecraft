"""Unlocks for an Xbox (Game Pass) account (core 0.6.5.4 reads and writes its AccountData): the
Unlocks page lists Xbox saves and says what their
account unlocked, an unlock is held, applied and undone as on Steam, and the title window
colours an Xbox account's locked titles and offers their unlock. Made-up Xbox saves and
account data (core testing.write_xbox_save, write_xbox_account)."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import rewards, titles, writer
from nms_savecraft.gui import actions
from nms_savecraft.saveindex import Place

from .test_gamedata import TABLES, build_root
from .test_gui import close, open_app, pump, save
from .test_title_choice import _invoke, _row, _titles_page, asked  # noqa: F401 - a fixture

ACCOUNT = {"UserSettingsData": {"UnlockedSeasonRewards": [], "UnlockedTitles": ["^T_ONE"],
                                "UnlockedSpecials": [], "UnlockedTwitchRewards": []}}


@pytest.fixture
def xbox(tmp_path, monkeypatch):
    """An Xbox save using 'the First', unlocked for its account, with the game's second copy;
    'the Second' not unlocked."""
    from nms_savecraft import config
    monkeypatch.setitem(TABLES["rewards.titles"], "T_TWO",
                        {"game": {"ID": "T_TWO"}, "name_id": "T_TWO_NAME"})
    monkeypatch.setitem(TABLES["text.english"], "T_TWO_NAME", "the Second")
    root = save("Xbox")
    root["BaseContext"]["PlayerStateData"]["BannerTitleId"] = "^T_ONE"
    apps = tmp_path / "SystemAppData"
    testing.write_xbox_save(apps, 1, root, name="Xbox", xgs=True)
    acct = testing.write_xbox_account(apps, ACCOUNT, xgs=True)
    data = build_root(tmp_path / "nmsdata")
    api.create_vault(tmp_path / "vault")
    with testing.game_closed():
        win = open_app(settings=config.Settings(game_data=str(data)), folders=[acct],
                       cache_dir=tmp_path / "cache", history=False, watch=False,
                       vault_root=tmp_path / "vault")
        win.withdraw()
        try:
            assert pump(win, lambda: win.snapshot is not None)
            yield win, acct
        finally:
            close(win)


def _unlocked(acct):
    return api.get(api.read_account(acct), "UserSettingsData", "UnlockedTitles")


def test_the_unlocks_page_lists_an_xbox_save_and_what_its_account_unlocked(xbox):
    window, acct = xbox
    page = _titles_page(window)
    assert [s.place.platform for s in page.saves] == ["xbox"]
    page.read()
    assert page.tree.set(_row(page, "the First"), "status") == rewards.IN_USE
    second = _row(page, "the Second")
    assert page.tree.set(second, "status") == rewards.LOCKED
    assert "locked" in page.tree.item(second, "tags")


def test_an_unlock_for_an_xbox_account_is_applied_and_undone(xbox, asked):
    window, acct = xbox
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "the Second")])
    assert page._unlock() is not None
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
        assert _unlocked(acct) == ["^T_ONE", "^T_TWO"]
        change = next(c for c in writer.changes() if c.get("unlock"))
        assert change["platform"] == "xbox"
        session, plan = writer.prepare_unlock_undo(change, vault_root=window.vault_root,
                                                   live_dirs=[acct])
        assert not plan.blocked, writer.notices(plan)
        assert session.write_account(plan, plan.confirmations).status == "done"
    assert _unlocked(acct) == ["^T_ONE"]


def test_the_title_window_colours_an_xbox_account_s_locked_titles_and_unlocks_them(xbox, asked,
                                                                                  monkeypatch):
    window, acct = xbox
    got = {}

    def ask_title(_app, rows, current, known, **_k):
        got.update(known=known, locked=[r.id for r in rows if not r.unlocked])
        return next(r for r in rows if r.id == "T_TWO")
    monkeypatch.setattr(actions, "ask_title", ask_title)
    asked["answers"] = [True]                       # unlock it too
    assert actions.choose_title(window, Place(acct, "xbox", 1, "A")) is not None
    assert got == {"known": True, "locked": ["T_TWO"]} and len(asked["questions"]) == 1
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    assert _unlocked(acct) == ["^T_ONE", "^T_TWO"]
    assert titles.title_of(api.read_member(api.scan_save_dir(acct).slots[1].newest).root) \
        == "T_TWO"


# --- the Xbox account named on the Changes page ---


def test_the_changes_page_names_the_xbox_account(xbox, asked):
    window, acct = xbox
    page = _titles_page(window)
    page.tree.selection_set([_row(page, "the Second")])
    page._unlock()
    changes = window.show("changes")
    (row,) = changes.held_tree.get_children()
    assert changes.held_tree.item(row, "values")[2] == "the Xbox account (every save)"
    with testing.game_closed():
        assert actions.apply_all(window).status == "done"
    change = next(c for c in writer.changes() if c.get("unlock"))
    assert changes._saves_text(change) == "the Xbox account (every save)"


def test_the_repair_holds_nothing_for_a_save_savecraft_does_not_change(xbox,
                                                                            monkeypatch):
    window, acct = xbox
    said = []
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.writer, "changed_place", lambda place: False)
    monkeypatch.setattr(actions.writer, "place_why", lambda place: "Savecraft only reads it.")
    title = rewards.Reward("titles", "T_ONE", "the First", True, None)
    assert actions.give_title_items(window, Place(acct, "xbox", 1, "A"), [title]) is None
    assert not window.held.changes and said == ["Savecraft only reads it."]
