"""Copy to another save offers the saves that can take it (room for it, and not the same
asset already): the others are greyed in the list, saying why. Made-up saves."""
from __future__ import annotations

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import saveindex

from .test_gui import close, open_app, pump, save, world  # noqa: F401

TOOL = {"Name": "Spark", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x7"]},
        "Seed": [True, "0x7"], "Store": {"Slots": []}}
OTHER = {"Name": "Ember", "Resource": {"Filename": "MODELS/TOOL.SCENE.MBIN", "Seed": [True, "0x9"]},
         "Seed": [True, "0x9"], "Store": {"Slots": []}}
EMPTY = {"Name": "", "Resource": {"Filename": ""}, "Store": {"Slots": []}}


def test_a_save_s_room_is_kept_with_what_it_holds():
    root = save("First")
    root["BaseContext"]["PlayerStateData"]["Multitools"] = [OTHER]
    full = saveindex.room_of(api.parse_text(api.dumps(testing.obfuscated(root))))
    root["BaseContext"]["PlayerStateData"]["Multitools"] = [OTHER, EMPTY]
    free = saveindex.room_of(api.parse_text(api.dumps(testing.obfuscated(root))))
    assert full["base"]["multitool"] is False and free["base"]["multitool"] is True


def test_the_save_list_greys_saves_without_room_or_holding_it(world, tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from nms_savecraft.gui import actions
    live, settings, cache = world
    for slot, name, tools in ((1, "First", [TOOL]), (2, "Second", [TOOL, EMPTY]),
                              (3, "Third", [OTHER]), (4, "Fourth", [OTHER, EMPTY])):
        root = save(name)
        root["BaseContext"]["PlayerStateData"]["Multitools"] = tools
        testing.write_steam_save(live, slot, root, name=name, saved_at=1_790_000_000 + slot)
    offered = {}

    def choose(app, parent, question, labels, why=None, **kw):
        offered.update(zip(labels, why or [""] * len(labels)))
        return None                                         # cancelled: nothing held
    monkeypatch.setattr(actions, "choose", choose)
    with testing.game_closed():
        try:
            window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                              watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            window.withdraw()
            assert pump(window, lambda: window.snapshot is not None)
            spark = next(c for c in window.snapshot.index.copies
                         if c.asset.kind == "multitool" and c.asset.name == "Spark"
                         and c.save_name == "First")
            assert actions.copy_to(window, spark) is None and not window.held
            by_name = {next(n for n in ("Second", "Third", "Fourth") if n in label): why
                       for label, why in offered.items()}
            assert by_name == {"Second": actions.HOLDS_IT, "Third": "it has no free multi-tool slot",
                               "Fourth": ""}
        finally:
            close(window)
