"""Every keyboard shortcut in one list, shown by the Keyboard shortcuts button (a
dialog showing all keyboard shortcuts). The list is the one source: a
key the windows' code binds without a row in it fails here."""
from __future__ import annotations

import re
from pathlib import Path

from nms_savecraft.gui import finder, shortcuts

from .test_gui import app, world  # noqa: F401 - the fixtures

GUI = Path(shortcuts.__file__).parent
SEQUENCE = re.compile(r"""(?<![\w])["'](<[A-Za-z0-9_-]+>)["']""")


def _bound_keys() -> dict[str, str]:
    """Every key name written in the windows' code (a bind, a loop of them), where first."""
    found: dict[str, str] = {}
    for path in sorted(GUI.glob("*.py")):
        if path.name == "shortcuts.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for seq in SEQUENCE.findall(line):
                if seq.startswith("<<") or any(word in seq for word in shortcuts.NOT_KEYS):
                    continue
                found.setdefault(seq, f"{path.name}:{n}")
    return found


def test_every_key_the_code_binds_has_its_row():
    covered = shortcuts.keys_covered()
    missing = {seq: where for seq, where in _bound_keys().items() if seq not in covered}
    assert missing == {}


def test_the_list_finds_the_keys_it_should():
    keys = _bound_keys()
    for seq in ("<Control-z>", "<Shift-F10>", "<Control-Shift-C>", "<Shift-V>", "<Alt-Left>"):
        assert seq in keys


def test_rows_are_short_and_grouped():
    groups = shortcuts.groups()
    assert [g for g, _r in groups][0] == shortcuts.EVERYWHERE
    for _where, rows in groups:
        for keys, what in rows:
            assert keys and what and len(what) <= 120


def test_the_button_opens_the_window_of_every_shortcut(app):  # noqa: F811
    assert str(app.keys_btn.cget("text")) == "Keyboard shortcuts"
    app.keys_btn.invoke()
    win = app._keys_win
    try:
        app.update()
        assert win.title() == "NMS Savecraft - Keyboard shortcuts"
        rows = [win.tree.set(k, "keys") for g in win.tree.get_children()
                for k in win.tree.get_children(g)]
        assert len(rows) == len(shortcuts.SHORTCUTS)
        app.keys_btn.invoke()                       # again: the same window
        assert app._keys_win is win
    finally:
        win.destroy()


def test_the_search_box_finds_it():
    assert any(s.name == "Keyboard shortcuts" and s.find == "^keys_btn" for s in finder.SPOTS)
