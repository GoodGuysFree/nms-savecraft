"""tests/test_mac_keys.py on a Mac (the macOS suite, tests/macos/conftest.py): Tk 9 lists a
binding of the - key as "<Control-Key-->", a spelling its bind command does not read back;
"Key-minus" it does. The check is the same: every Ctrl key has its Command key."""
from __future__ import annotations

from .. import test_mac_keys as main
from .mac import adapts, again

globals().update(again(main))
adapts(main, "test_every_ctrl_key_of_the_window_works_with_command_on_a_mac")


def _command(sequence: str) -> str:
    return sequence.replace("Control-", "Command-").replace("-Key-->", "-Key-minus>")


def test_every_ctrl_key_of_the_window_works_with_command_on_a_mac(mac, app):  # noqa: F811
    app.show("inventories")
    app.show("shipslots")
    app.show("assets")
    app.update()
    ctrl = [s for s in app.bind_all() if "Control-" in s]
    assert ctrl                                     # Ctrl+Z, zoom, Ctrl+C/V of the pages
    assert [s for s in ctrl if not app.bind_all(_command(s))] == []
    tree_keys = [s for s in app.bind_class("Treeview") if "Control-" in s]
    assert tree_keys and [s for s in tree_keys
                          if not app.bind_class("Treeview", _command(s))] == []
    grid = app.pages["inventories"].canvas
    assert grid.bind("<Command-space>") and grid.bind("<Command-Up>")
