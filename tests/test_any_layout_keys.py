"""Letter shortcuts work whatever the keyboard layout. With a non-Latin layout active, Tk on
Windows names a letter key by the layout's own character, not the letter, so a binding like
<Control-c> never fired: Ctrl+C, Ctrl+V, Ctrl+A, Ctrl+Z and Shift+V did nothing.
widgets.bind_letters finds the letter by the key's Windows key code, the same in every
layout, and only when the key's name is no Latin letter, so a key never answers twice."""
from __future__ import annotations

import re
import sys
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

import pytest

from nms_savecraft.gui import widgets

from .test_dialog_titles import REAL, _with_box  # the boxes as made before tests stub them
from .test_gui import close, open_app, pump, world  # noqa: F401 - the fixture
from .test_rawview import table_of
from .test_select_text import _drag, _label, root  # noqa: F401 - the fixture

CTRL, SHIFT, ALT = 0x0004, 0x0001, 0x20000
#: what Tk names the A key (and others) with the Hebrew layout active: an example of a key
#: name that is no Latin letter
NON_LATIN = "Arabic_alefmaksura"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows key codes")


def press(widget, letter: str, state: int = CTRL, keysym: str = NON_LATIN) -> None:
    """The letter key ``letter`` pressed on ``widget`` as Tk on Windows sends it with a
    non-Latin layout: its Windows key code (65 for A), named ``keysym``. Run as Tk runs it,
    bind tag by bind tag until one breaks: no binding names that key, so in each tag the one
    for any key with the modifiers held (a test window has no keyboard focus, so a key
    generated never arrives)."""
    mods = [m for m, bit in (("Control", CTRL), ("Shift", SHIFT)) if state & bit]
    tries = ([f"<{'-'.join(mods)}-Key>"] if mods else []) + \
        [f"<{m}-Key>" for m in mods if len(mods) > 1] + ["<Key>"]
    fields = {"k": str(ord(letter.upper())), "s": str(state), "K": keysym, "W": str(widget),
              "T": "2", "A": "{}", "b": "??", "D": "0"}
    for tag in widget.bindtags():
        script = next((s for s in (str(widget.tk.call("bind", tag, t)) for t in tries) if s), "")
        if not script:
            continue
        code = int(widget.tk.call("catch", re.sub(r"%(.)", lambda m: fields.get(m.group(1), "0"),
                                                   script)))
        assert code in (0, 3), f"{tag}: Tcl error"
        if code == 3:                               # break
            return


# --- the letter found by its key code ---------------------------------------------------------

def test_a_key_named_by_another_layout_is_its_letter_by_its_key_code():
    letter = widgets.key_code_letter
    assert letter(SimpleNamespace(keysym=NON_LATIN, keycode=ord("A"), state=CTRL)) == "a"
    assert letter(SimpleNamespace(keysym="Cyrillic_es", keycode=ord("C"), state=CTRL)) == "c"
    # a Latin letter's name is left to its own binding: never twice
    assert letter(SimpleNamespace(keysym="c", keycode=ord("C"), state=CTRL)) is None
    assert letter(SimpleNamespace(keysym="C", keycode=ord("C"), state=CTRL | SHIFT)) is None
    # AltGr (Control and Alt) types a character (Polish a-ogonek is AltGr+A): no shortcut
    assert letter(SimpleNamespace(keysym="aogonek", keycode=ord("A"), state=CTRL | ALT)) is None
    # no letter key
    assert letter(SimpleNamespace(keysym="Up", keycode=38, state=CTRL)) is None


def test_off_windows_only_the_letters_names_are_bound(root, monkeypatch):  # noqa: F811
    """Linux and a Mac number their keys otherwise: no key code is taken for a letter there."""
    monkeypatch.setattr(widgets, "windowing_system", lambda w: "x11")
    frame = ttk.Frame(root)
    widgets.bind_letters(frame, frame.bind, {"<Control-c>": lambda e: None,
                                             "<Shift-V>": lambda e: None})
    assert set(frame.bind()) == {"<Control-Key-c>", "<Shift-Key-V>"}


@windows_only
def test_bind_letters_answers_once_whatever_the_layout(root):  # noqa: F811
    frame = ttk.Frame(root)
    said = []
    widgets.bind_letters(frame, frame.bind, {
        "<Control-c>": lambda e: said.append("copy"), "<Control-C>": lambda e: said.append("copy"),
        "<Control-Shift-C>": lambda e: said.append("copy rows"),
        "<Shift-V>": lambda e: said.append("paste empty")})
    press(frame, "c")
    assert said == ["copy"]
    press(frame, "c", CTRL | SHIFT)
    assert said == ["copy", "copy rows"]
    press(frame, "v", SHIFT)
    assert said == ["copy", "copy rows", "paste empty"]
    del said[:]
    press(frame, "c", keysym="c")                   # a Latin layout: its <Control-c> answers
    press(frame, "a")                               # no shortcut there
    press(frame, "c", CTRL | ALT, keysym="cacute")  # AltGr types
    press(frame, "v", 0)                            # V alone types
    assert said == []
    assert "<Control-Key-c>" in frame.bind()        # the Latin name still bound


# --- every place a letter key is bound ----------------------------------------------------------

@pytest.fixture
def spied(world, monkeypatch):  # noqa: F811
    """The window, its pages' letter keys counted where they are bound to the whole app:
    Ctrl+Z, and Ctrl+C, Ctrl+V and Shift+V of Assets, Inventories and Ship slots."""
    from nms_savecraft.gui.app import App
    from nms_savecraft.gui.pages_assets import AssetsPage
    from nms_savecraft.gui.pages_inventory import InventoriesPage
    from nms_savecraft.gui.pages_shipslots import ShipSlotsPage
    said = []
    for cls, names in ((App, ("undo_key",)), (AssetsPage, ("key_copy", "key_paste")),
                       (InventoriesPage, ("key_copy", "key_paste", "key_paste_empty")),
                       (ShipSlotsPage, ("key_copy", "key_paste"))):
        for name in names:
            monkeypatch.setattr(cls, name, lambda self, e=None, n=f"{cls.__name__}.{name}":
                                said.append(n))
    live, settings, cache = world
    try:
        window = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                          watch=False)
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    window.withdraw()
    assert pump(window, lambda: window.snapshot is not None), window.status_text.get()
    for key in ("assets", "inventories", "shipslots"):
        window.page(key)
    window.said = said
    yield window
    close(window)


@windows_only
def test_ctrl_z_ctrl_c_ctrl_v_and_shift_v_of_the_pages(spied):
    said = spied.said
    press(spied, "z")
    assert said == ["App.undo_key"]
    del said[:]
    press(spied, "c")
    assert sorted(said) == ["AssetsPage.key_copy", "InventoriesPage.key_copy",
                            "ShipSlotsPage.key_copy"]
    del said[:]
    press(spied, "v")
    assert sorted(said) == ["AssetsPage.key_paste", "InventoriesPage.key_paste",
                            "ShipSlotsPage.key_paste"]
    del said[:]
    press(spied, "v", SHIFT)
    assert said == ["InventoriesPage.key_paste_empty"]
    del said[:]
    press(spied, "q")
    assert said == []


@windows_only
def test_unlocks_ctrl_a_and_a_list_s_ctrl_shift_c(spied, monkeypatch):
    page = spied.page("rewards")
    picked = []
    monkeypatch.setattr(page, "_select_all", lambda: picked.append("all") or "break")
    press(page.tree, "a")
    assert picked == ["all"]
    copied = []
    monkeypatch.setattr(widgets, "copy_rows", lambda tree: copied.append(tree))
    press(page.tree, "c", CTRL | SHIFT)
    assert copied == [page.tree]


@windows_only
def test_a_list_s_ctrl_c(root, monkeypatch):  # noqa: F811
    frame, tree = widgets.scrolled_tree(root, [("name", "Name", 80)])
    copied = []
    monkeypatch.setattr(widgets, "copy_rows", lambda t: copied.append(t))
    press(tree, "c")
    assert copied == [tree]


@windows_only
def test_the_raw_view_s_ctrl_c(spied):
    from nms_savecraft import rawview as raw
    from nms_savecraft.gui import rawview as view_mod
    view = view_mod.RawView(spied, {"x": 1}, raw.Names(table_of("x")), "raw")
    view.win.withdraw()
    try:
        copied = []
        view.copy_value = lambda: copied.append("value")
        press(view.tree, "c")
        assert copied == ["value"]
        assert spied.said == []                     # the page's Ctrl+C is not reached
    finally:
        view.win.destroy()


@windows_only
def test_a_label_s_words_ctrl_c_and_ctrl_a(root, monkeypatch):  # noqa: F811
    label = _label(root)
    words = _drag(label, 2, 40)
    copied = []
    monkeypatch.setattr(widgets, "_copy_cover", lambda w: copied.append(w))
    press(words, "c")
    assert copied == [words]
    words.tag_remove("sel", "1.0", "end")
    press(words, "a")
    assert words.get("sel.first", "sel.last") == words.get("1.0", "end-1c")


@windows_only
def test_a_message_box_s_ctrl_c(spied, monkeypatch):
    copied = []
    monkeypatch.setattr(tk.Misc, "clipboard_append", lambda self, text, **kw: copied.append(text))

    def act(win):
        press(win, "c")
        win.buttons["ok"].invoke()
    _with_box(spied, lambda: REAL["showinfo"]("Copied", "The words.", parent=spied), act)
    assert copied == ["Copied\n\nThe words."]


@windows_only
def test_a_text_box_keeps_tk_s_own_keys(root):  # noqa: F811
    widgets.text_boxes_any_layout(root)
    widgets.text_boxes_any_layout(root)             # again: still once
    box = ttk.Entry(root)
    box.pack()
    box.insert(0, "words")
    pasted = []
    box.bind("<<Paste>>", lambda e: pasted.append(1) or "break")
    press(box, "a")
    assert box.selection_present() and (box.index("sel.first"), box.index("sel.last")) == (0, 5)
    root.clipboard_clear()
    press(box, "c")
    assert root.clipboard_get() == "words"
    press(box, "v")
    assert pasted == [1]
    text = tk.Text(root)
    text.pack()
    text.insert("1.0", "more words")
    press(text, "a")
    assert text.get("sel.first", "sel.last") == "more words\n"   # Tk selects the last newline too
