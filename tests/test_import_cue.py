"""After an import is held, the window shows it (after the Yes,
nothing used to happen): the Assets page opens with the asset the
file put in selected, in view and marked as waiting, and the status bar says Apply All Changes
writes it. Made-up saves in temp folders; no real dialog opens."""
from __future__ import annotations

from nms_save_vault.core import testing

from nms_savecraft import config
from nms_savecraft.gui import actions

from .test_gui import close, open_app, pump, save, world  # noqa: F401 - the fixture

STORE = {"Slots": [], "ValidSlotIndices": [{"X": 0, "Y": 0}], "Width": 1, "Height": 1}
TOOL = {"Name": "Spark", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x7"]},
        "Seed": [True, "0x7"], "Store": STORE}
EMPTY = {"Name": "", "Resource": {"Filename": "", "Seed": [False, "0x0"]},
         "Seed": [False, "0x0"], "Store": STORE}


def _two_saves(live):
    for slot_no, tools in ((1, [TOOL]), (2, [EMPTY, EMPTY])):
        root = save("First" if slot_no == 1 else "Second")
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        testing.write_steam_save(live, slot_no, root, name="First" if slot_no == 1 else "Second",
                                 saved_at=1_790_000_000 + slot_no)


def _settled(window):
    assert pump(window, lambda: not window.stale and not window._loading)


def test_an_imported_asset_is_shown_selected_on_the_assets_page(world, tmp_path, monkeypatch):
    live, settings, cache = world
    _two_saves(live)
    file = tmp_path / "out" / "Spark.scm"
    file.parent.mkdir()
    monkeypatch.setattr(actions.filedialog, "asksaveasfilename", lambda **k: str(file))
    monkeypatch.setattr(actions.filedialog, "askopenfilenames", lambda **k: (str(file),))
    monkeypatch.setattr(actions.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(actions.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(actions, "choose", lambda _p, _a, question, names, **_k: next(
        i for i, n in enumerate(names) if n.startswith("Second")))
    with testing.game_closed():
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False, vault_root=tmp_path / "vault")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spark = next(c for c in window.snapshot.index.copies if c.asset.kind == "multitool")
            assert actions.export_to(window, spark) == file
            window.show("saves")                    # anywhere but the Assets page
            assert actions.import_from(window) is not None
            _settled(window)
            assert window.current == "assets"
            page = window.pages["assets"]
            (row,) = page.tree.selection()
            chosen = page.rows[row]
            assert chosen.asset.kind == "multitool" and chosen.asset.name == "Spark"
            assert chosen.place.slot == 2                       # in the save it went into
            assert page.tree.item(row, "image")                 # its dot: it waits
            assert "Apply All Changes" in window.status_text.get()
            assert "Spark" in window.status_text.get()
        finally:
            close(window)


def test_the_cue_waits_for_the_read_that_shows_the_change(world, tmp_path):
    """A read that started before the change was held does not take the cue."""
    live, settings, cache = world
    _two_saves(live)
    with testing.game_closed():
        window = open_app(settings=config.Settings(game_data=settings.game_data), folders=[live],
                          cache_dir=cache, history=False, watch=False)
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            seen = []
            window.stale = True                 # a change held, not read back yet
            window.when_shown(lambda snap: seen.append(snap) or True)
            window._show_read("done", window.snapshot)          # an older read: stale stays
            window._again = False
            assert not seen or not window.stale
            window.reload(light=True)
            _settled(window)
            assert len(seen) == 1
            window._show_read("done", window.snapshot)          # done once: not again
            assert len(seen) == 1
        finally:
            close(window)
