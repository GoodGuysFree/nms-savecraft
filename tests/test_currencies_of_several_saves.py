"""Currencies of several saves at once, each a test that failed before its fix. Made-up saves only; no real Tk dialog (messagebox patched)."""
from __future__ import annotations

from nms_save_vault.core import api, testing
from nms_save_vault.core import testing as core_testing

from nms_savecraft import edits
from nms_savecraft.gui import actions

from .test_gui import applied, close, open_app, pump, save, world  # noqa: F401


def _patch(monkeypatch):
    asked, infos = [], []
    monkeypatch.setattr(actions.messagebox, "askyesno",
                        lambda *a, **k: asked.append(a[1]) or True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: infos.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: infos.append(a[1]))
    return asked, infos


def test_over_limit_is_refused_before_the_question(world, tmp_path, monkeypatch):
    """Units 4,294,967,296 (one above the most): the single-save window refuses it once; with
    several saves the question is asked first ('Set Units 4,294,967,296 in 2 of the 2
    saves?'), then each save says its own refusal."""
    live, settings, cache = world
    asked, infos = _patch(monkeypatch)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            held_ = actions.currencies_for(window, places, {"Units": 0x1_0000_0000})
            assert held_ == 0
            assert asked == [], f"asked an impossible change: {asked}"
            assert len(infos) <= 1, f"one refusal per save: {infos}"
        finally:
            close(window)


def test_a_very_long_number_is_said_not_raised(world, tmp_path, monkeypatch):
    """4,301 digits: int() raises ValueError (Python's digit limit); the single-save window
    catches it, the several-saves one does not (a traceback, no message)."""
    live, settings, cache = world
    asked, infos = _patch(monkeypatch)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        errors = []
        window.report_callback_exception = lambda *a: errors.append(a[1])
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            actions.set_currencies_many(window, places)
            top = [w for w in window.winfo_children() if w.winfo_class() == "Toplevel"][-1]
            frm = top.winfo_children()[0]
            entry = [w for w in frm.winfo_children() if w.winfo_class() == "TEntry"][0]
            entry.insert(0, "9" * 4301)
            buttons = [w for w in frm.winfo_children() if w.winfo_class() == "TFrame"][0]
            change = [b for b in buttons.winfo_children() if b.cget("text") == "Change"][0]
            change.invoke()
            assert errors == [], f"raised in the callback: {errors!r}"
            assert any("whole number" in i for i in infos), infos
            if top.winfo_exists():
                top.destroy()
        finally:
            close(window)


def test_question_says_main_game_for_a_save_in_an_expedition(world, tmp_path,
                                                                     monkeypatch):
    """A save in an expedition (ActiveContext Season): the change sets the main game's Units,
    the expedition's (the ones the game shows when loaded) stay; the question does not say
    which."""
    live, settings, cache = world
    root = save("Trip")
    root["BaseContext"]["PlayerStateData"]["Units"] = 1
    expedition = save("Trip")["BaseContext"]
    expedition["PlayerStateData"]["Units"] = 7
    root.update({"ActiveContext": "Season", "ExpeditionContext": expedition})
    testing.write_steam_save(live, 3, root, name="Trip", saved_at=1_790_000_200)
    asked, infos = _patch(monkeypatch)
    with core_testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            places = sorted((s.place for s in window.snapshot.live.saves), key=lambda p: p.slot)
            assert actions.currencies_for(window, places, {"Units": 500}) == 3
            applied(window)
            r = api.read_member(api.scan_save_dir(live).slots[3].newest).root
            assert edits.currencies(r, "base")["Units"] == 500
            assert edits.currencies(r, "expedition")["Units"] == 7     # what the game shows
            assert "main game" in asked[0].lower(), asked[0]
        finally:
            close(window)
