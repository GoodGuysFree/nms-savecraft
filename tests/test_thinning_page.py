"""Thinning the vault from Savecraft's History page, and pins there: the same action as NMS
Save Vault's thinning, showing what it is going to delete. The core's plan and run are replaced here: what they
delete is the core's own tests'. Made-up saves; no real dialog."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from nms_savecraft.gui import messagebox

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config
from nms_savecraft.gui import thinning

from .test_gui import close, open_app, pump, save

V1, V2 = "a" * 64, "b" * 64


def _plan(root, *, blocked=(), n=3):
    cands = tuple(api.ThinCandidate(
        id=f"full-steam-2026010{i}-120000", kind="full", created=f"2026-01-0{i} 12:00",
        created_utc=1_767_268_800 + i, label="", saves=(api.ThinSave(1, "First"),),
        bytes=(i + 1) * 1_000_000, reason="a newer one that week is kept") for i in range(1, n + 1))
    kept = (api.ThinKept(id="full-steam-20251201-120000", kind="full", created="2025-12-01 12:00",
                         created_utc=1_764_590_400, label="before the expedition",
                         saves=(api.ThinSave(1, "First"),), reasons=("you named it",)),)
    return api.ThinPlan(vault_root=Path(root), now=datetime(2026, 11, 20), candidates=cands,
                        kept=kept, entries=10, bytes=sum(c.bytes for c in cands),
                        blocked=tuple(blocked))


@pytest.fixture
def window(tmp_path, monkeypatch):
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, save("First"), name="First", saved_at=1_790_000_000)
    api.create_vault(tmp_path / "vault")
    told: list = []
    for name in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(messagebox, name, lambda *a, _n=name, **k: told.append((_n, a)))
    with testing.game_closed():
        win = open_app(settings=config.Settings(), folders=[live], cache_dir=tmp_path / "cache",
                       vault_root=tmp_path / "vault", history=False, watch=False)
        win.withdraw()
        assert pump(win, lambda: win.snapshot is not None)
        win.told = told
        try:
            yield win
        finally:
            close(win)


def _dialogs(win):
    return [w for w in win.winfo_children() if w.winfo_class() == "Toplevel"
            and w.title() == messagebox.window_title(thinning.TITLE)]


def test_the_list_shows_every_entry_and_deletes_only_the_ticked(window, monkeypatch):
    plan = _plan(window.vault_root)
    monkeypatch.setattr(api, "plan_thin", lambda root, **k: plan)
    ran: list = []

    def run(root, p, chosen, **k):
        ran.append(sorted(chosen))
        return api.ThinResult(thinned=tuple(sorted(chosen)), freed_bytes=5_000_000, left=(),
                              cancelled=False, message="")
    monkeypatch.setattr(api, "run_thin", run)

    def act():
        (win,) = _dialogs(window)
        rows = win.rows
        assert [win.tree.set(i, "why") for i in rows] == ["a newer one that week is kept"] * 3
        assert "Delete 3 entries" in win.go.cget("text")
        assert any("you named it" in str(win.kept.item(i, "values")) for i in win.kept.get_children())
        win.toggle(list(rows)[0])                       # untick one: it stays
        assert "Delete 2 entries" in win.go.cget("text")
        win.go.invoke()
    window.after(200, act)
    thinning.thin(window)
    assert ran == [[c.id for c in plan.candidates][1:]]
    assert window.told and "2 entries deleted" in window.told[-1][1][1]


def test_the_two_lists_are_split_by_a_line_that_can_be_dragged(window, monkeypatch):
    """The sizes of the dialog's two lists can be changed."""
    from tkinter import ttk
    monkeypatch.setattr(api, "plan_thin", lambda root, **k: _plan(window.vault_root))
    monkeypatch.setattr(api, "run_thin", lambda *a, **k: pytest.fail("deleted"))
    seen = {}

    def look():
        (win,) = _dialogs(window)
        try:
            split = win.split
            seen["orient"] = str(split.cget("orient"))
            seen["panes"] = len(split.panes())
            seen["paned"] = isinstance(split, ttk.PanedWindow)
        finally:
            win.destroy()                   # never left open, whatever it finds
    window.after(200, look)
    thinning.thin(window)
    assert seen == {"orient": "vertical", "panes": 2, "paned": True}


def test_cancel_or_esc_deletes_nothing(window, monkeypatch):
    from .test_gui import fire
    monkeypatch.setattr(api, "plan_thin", lambda root, **k: _plan(window.vault_root))
    monkeypatch.setattr(api, "run_thin", lambda *a, **k: pytest.fail("deleted"))
    window.after(200, lambda: fire(_dialogs(window)[0], "<Escape>"))
    thinning.thin(window)
    assert not _dialogs(window)


def test_a_blocked_plan_says_why_and_offers_no_delete(window, monkeypatch):
    monkeypatch.setattr(api, "plan_thin", lambda root, **k: _plan(
        window.vault_root, blocked=("NMS Save Vault is writing the vault.",)))
    monkeypatch.setattr(api, "run_thin", lambda *a, **k: pytest.fail("deleted"))
    thinning.thin(window)
    assert not _dialogs(window)
    assert "writing the vault" in window.told[-1][1][1]


def test_nothing_to_thin_says_so(window, monkeypatch):
    monkeypatch.setattr(api, "plan_thin", lambda root, **k: _plan(window.vault_root, n=0))
    thinning.thin(window)
    assert not _dialogs(window) and "Nothing" in window.told[-1][1][1]


def test_changes_not_applied_wait_first(window, monkeypatch):
    monkeypatch.setattr(api, "plan_thin", lambda *a, **k: pytest.fail("planned"))
    window.held.changes.append(object())
    try:
        thinning.thin(window)
    finally:
        window.held.changes.clear()
    assert "not applied yet" in window.told[-1][1][1]


def test_a_version_is_pinned_and_unpinned_from_the_history_list(window, monkeypatch):
    pinned: set = set()
    monkeypatch.setattr(api, "pinned_versions", lambda root: frozenset(pinned))
    monkeypatch.setattr(api, "pin_version", lambda root, vid, **k: pinned.add(vid))
    monkeypatch.setattr(api, "unpin_version", lambda root, vid: pinned.discard(vid))
    page = window.show("history")
    thinning.set_pin(window, V1, True)
    assert pinned == {V1}
    assert thinning.pinned(window) == {V1}
    thinning.set_pin(window, V1, False)
    assert pinned == set()
    assert page is not None


def test_a_pin_the_vault_refuses_says_why(window, monkeypatch):
    def refuse(root, vid, **k):
        raise api.StoreUnavailable("The vault is open read-only.")
    monkeypatch.setattr(api, "pin_version", refuse)
    thinning.set_pin(window, V2, True)
    assert "read-only" in window.told[-1][1][1]


def test_an_interrupted_run_is_finished_at_start(window, monkeypatch):
    monkeypatch.setattr(api, "finish_thinning", lambda root: api.ThinResult(
        thinned=("x",), freed_bytes=2_000_000, left=(), cancelled=False, message=""))
    thinning.finish_at_start(window)
    assert pump(window, lambda: "finished" in window.status_text.get(), seconds=10)


def test_a_window_a_test_opens_finishes_nothing_at_start(window):
    assert thinning.AT_START is False                  # the suite turns it off (conftest)


def test_the_history_list_marks_a_pinned_version(window, monkeypatch):
    import hashlib
    member = window.snapshot.live.saves[0].member
    now = hashlib.sha256(Path(member.data_path).read_bytes()).hexdigest()
    monkeypatch.setattr(api, "pinned_versions", lambda root: frozenset({now}))
    page = window.show("history")
    page._fill()
    assert page.tree.set("now", "pin") == "pinned"
    assert page._vids["now"] == now
    monkeypatch.setattr(api, "pinned_versions", lambda root: frozenset())
    page._fill()
    assert page.tree.set("now", "pin") == ""
