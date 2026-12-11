"""A thin line between two column headings marks where a drag resizes the column, in the light
and the dark look (a tester's note: "mark the separation between columns on the title line so
it's easy to find and adjust manually"; the flat headings showed none, the dark look least of
all)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from nms_savecraft.gui import theme


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    yield r
    r.destroy()


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _line(root) -> tuple[int, int, int]:
    """The line's colour, as its picture holds it (its middle row; above and below it, none)."""
    image = root._heading_line
    middle = image.height() // 2
    assert image.transparency_get(0, 0) and image.transparency_get(0, image.height() - 1)
    assert not image.transparency_get(0, middle)
    return tuple(image.get(0, middle))


def _elements(layout) -> list[str]:
    out = []
    for name, opts in layout:
        out.append(name)
        out.extend(_elements(opts.get("children", [])))
    return out


@pytest.mark.parametrize("look", ["light", "dark"])
def test_every_list_s_headings_have_the_line_in_each_look(root, look):
    p = theme.apply(root, look)
    style = ttk.Style(root)
    for base in ("Treeview", *theme.SORTED_BASES):
        for name in (f"{base}.Heading", f"{theme.SORTED}{base}.Heading"):
            layout = style.layout(name)
            assert theme.HEADING_LINE in _elements(layout), name
            assert "Treeheading.text" in _elements(layout), name
    assert _line(root) == _rgb(p["heading_line"])
    # set apart from the headings, but no louder than a border
    assert p["heading_line"] != p["heading_bg"]


def test_a_change_of_look_repaints_the_line(root):
    theme.apply(root, "light")
    theme.apply(root, "dark")
    assert _line(root) == _rgb(theme.PALETTES["dark"]["heading_line"])
    theme.apply(root, "light")
    assert _line(root) == _rgb(theme.PALETTES["light"]["heading_line"])
