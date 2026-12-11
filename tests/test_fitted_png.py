"""A picture is fitted to its box, shape kept, instead of a whole-number Tk subsample that halved
some and not others (the Starborn ships were much smaller than the others)."""
from __future__ import annotations

from nms_savecraft import pictures
from nms_savecraft.pictures import compose


def _png(w, h):
    return compose.png_bytes(bytes([200, 100, 50, 255]) * (w * h), w, h)


def _size(png):
    w, h, _rgba = compose.read_png_rgba(png)
    return w, h


def test_a_picture_is_enlarged_to_fill_its_box_shape_kept():
    assert _size(pictures.fitted_png(_png(100, 50), 200, 200)) == (200, 100)


def test_a_picture_is_shrunk_to_its_box_by_any_ratio_not_by_halves():
    assert _size(pictures.fitted_png(_png(402, 242), 300, 210)) == (300, 180)
    assert _size(pictures.fitted_png(_png(402, 184), 300, 210)) == (300, 137)


def test_a_tall_picture_fits_by_its_height():
    assert _size(pictures.fitted_png(_png(50, 100), 300, 60)) == (30, 60)
