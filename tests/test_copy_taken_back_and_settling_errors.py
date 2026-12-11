"""A copy whose source change is taken back, and settling that fails, each a test that
failed before its fix. Made-up saves
in temp folders only; no real Tk dialog opens (every one is patched)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import config

from .test_gamedata import build_root
from .test_gui import app, close, open_app, pump, world  # noqa: F401 - fixtures

SHIP = "MODELS/COMMON/SPACECRAFT/FIGHTERS/FIGHTER_PROC.SCENE.MBIN"
TOOL = "MODELS/COMMON/WEAPONS/MULTITOOL/MULTITOOL.SCENE.MBIN"


def _save(name, tool_names):
    tools = [{"Name": n, "Resource": {"Filename": TOOL if n else "", "Seed": [True, f"0x{i + 1}"]},
              "Seed": [True, f"0x{i + 1}"], "Store": {"Slots": []}}
             for i, n in enumerate(tool_names)]
    return {"CommonStateData": {"SaveName": name}, "BaseContext": {"PlayerStateData": {
        "UniverseAddress": {"RealityIndex": 0}, "Units": 5, "PrimaryShip": 0, "PrimaryWeapon": 0,
        "ActiveMultioolIndex": 0,
        "ShipOwnership": [{"Name": "Swift", "Resource": {"Filename": SHIP, "Seed": [True, "0x51"]}}],
        "Multitools": tools}}}


def _tools(root):
    return sorted(a.name for a in api.assets_of(root) if a.kind == "multitool" and a.name)


def test_a_copy_made_while_its_source_change_is_taken_back_goes_too(tmp_path, monkeypatch):
    """A copy made from a save's held change is taken back with
    it. copy_to reads its source as held (actions.py:853) BEFORE run_edit; _hold_change then
    finds the source saved since and drops its rename (actions.py:288-290), and the copy built
    from the dropped state is held untied (held.py:301 ties only saves still held): save 2
    gets 'Ghost', a name that is in no save and was just 'taken back'."""
    tk = pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions
    live = tmp_path / "st_76561198000000001"
    testing.write_steam_save(live, 1, _save("One", ["Keep1", "Alpha"]), name="One",
                             saved_at=1_790_000_000)
    testing.write_steam_save(live, 2, _save("Two", ["Keep2", ""]), name="Two",
                             saved_at=1_790_000_100)
    settings = config.Settings(game_data=str(build_root(tmp_path / "nmsdata")))
    api.create_vault(tmp_path / "vault")
    told = []
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: told.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "askstring", lambda *a, **k: "Ghost")
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)          # save 2
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=tmp_path / "cache",
                              history=False, watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            alpha = next(c for c in window.snapshot.index.copies
                         if c.asset.kind == "multitool" and c.asset.name == "Alpha")
            actions.rename_asset(window, alpha)                      # held: Alpha -> Ghost in 1
            assert len(window.held) == 1
            assert pump(window, lambda: not window.stale and not window._loading)
            ghost = next(c for c in window.snapshot.index.copies
                         if c.asset.kind == "multitool" and c.asset.name == "Ghost")
            # the game (or NMS Save Vault) saves save 1 before the window read it again
            testing.write_steam_save(live, 1, _save("One", ["Keep1", "Alpha"]), member=1,
                                     name="One", saved_at=1_790_000_900)
            actions.copy_to(window, ghost)
            assert any("saved since" in t for t in told), told          # the rename went back
            two = next(p for p in window.held.places() if p.slot == 2) \
                if window.held.places() else None
            got = _tools(window.held.root(two)) if two is not None else []
            assert "Ghost" not in got, (
                f"save 1's rename was taken back, yet the copy made from it is held into save "
                f"2: {got}; held: {[c.what for c in window.held.changes]}")
        finally:
            close(window)


# The Settings page's game-data folder box is gone (S48: the game data is the app's own,
# test_main_window_order_and_placement.py tests that).


def test_settling_that_fails_after_its_question_is_said_not_raised(monkeypatch):
    """actions.py:53-59: the second resolve (after the user agreed to a confirmation) is
    outside the try; a vault/live error there escapes settle(). From _offer_stopped
    (app.py:321-325) it reaches Tk's callback as a traceback, nothing said."""
    from nms_savecraft import writer as w
    from nms_savecraft.gui import actions
    item = SimpleNamespace(op_id="op1", text="It stopped.", recommended="forward",
                           choices=("forward", "back"))
    calls, said = [], []

    def resolve(session, op, choice, confirmed=()):
        calls.append(tuple(confirmed))
        if len(calls) == 1:
            raise api.ConfirmationRequired({"SOME_CODE"})
        raise api.StoreError("the vault is busy")
    monkeypatch.setattr(w, "resolve", resolve)
    monkeypatch.setattr(actions, "choose", lambda *a, **k: 0)
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showerror", lambda *a, **k: said.append(a[1]))
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: said.append(a[1]))
    try:
        settled = actions.settle(None, w.Interrupted(object(), [item]))
    except api.StoreError as exc:
        pytest.fail(f"settle raised after the confirmation was agreed: {exc!r}")
    assert settled is False and said
