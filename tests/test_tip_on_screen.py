"""A tooltip is always wholly on the screen: beside the mouse when it fits, else moved left of the screen's
right edge, and above the mouse when it would pass the bottom (the taskbar's top)."""
from __future__ import annotations

from nms_savecraft.gui import widgets

AREA = (0, 0, 1920, 1040)               # a work area: the screen less a 40-pixel taskbar


def test_it_sits_below_right_of_the_mouse_when_it_fits():
    assert widgets.tip_spot(100, 100, 300, 80, AREA) == (114, 112)


def test_near_the_right_edge_it_moves_left_to_fit():
    x, _y = widgets.tip_spot(1800, 100, 300, 80, AREA)
    assert x + 300 <= 1920 and x >= 0


def test_near_the_bottom_it_goes_above_the_mouse():
    x, y = widgets.tip_spot(700, 1000, 400, 250, AREA)
    assert y + 250 <= 1040 and y >= 0 and y < 1000          # above the mouse, whole


def test_a_corner_keeps_it_whole_too():
    x, y = widgets.tip_spot(1910, 1035, 500, 300, AREA)
    assert 0 <= x and x + 500 <= 1920 and 0 <= y and y + 300 <= 1040


def test_a_second_monitor_s_area_is_kept_to():
    right = (1920, 0, 3840, 1080)
    x, y = widgets.tip_spot(3800, 50, 400, 100, right)
    assert 1920 <= x and x + 400 <= 3840
