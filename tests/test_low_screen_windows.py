"""Edit frigate, Traits, Add item and Keyboard shortcuts on a screen lower than they are (a
1080-px screen at 150% scaling): they open no taller than it, their buttons in view. The screen
is made up."""
from __future__ import annotations

import pytest

from nms_savecraft.gui import scrolling, widgets
from nms_savecraft.gui.widgets import px

from .test_edit_frigate import save
from .test_frigate_traits import _open, data, frigate, the_frigate, window_world  # noqa: F401
from .test_window_fits_screen import BIG, _all, _screen


def _placed(module, opens, app, monkeypatch, area):
    """The window ``opens`` makes, as it is when it is placed: its height, and whether its
    buttons are inside it; closed at once."""
    seen = {}
    real = widgets.centre_over

    def centre(win, parent):
        real(win, parent)
        win.update()
        seen["win"], seen["height"] = win, win.winfo_reqheight()
        bottom = win.winfo_rooty() + win.winfo_height()
        seen["buttons"] = [b.winfo_ismapped() and b.winfo_rooty() + b.winfo_height() <= bottom
                           for b in _all(win) if b.winfo_class() == "TButton"]
        app.after(50, win.destroy)
    monkeypatch.setattr(module, "centre_over", centre)
    _screen(monkeypatch, area)
    app.deiconify()                 # its window shown, so is the one over it
    app.update()
    opens()
    if seen["win"].winfo_exists():
        app.wait_window(seen["win"])
    monkeypatch.setattr(module, "centre_over", real)
    return seen


@pytest.fixture
def frigate_window(window_world):  # noqa: F811
    from nms_save_vault.core import testing

    from .test_gui import close
    with testing.game_closed():
        app = _open(*window_world)
        try:
            yield app
        finally:
            close(app)


@pytest.mark.parametrize("which", ["Edit frigate", "Traits", "Add item", "Keyboard shortcuts"])
def test_a_window_taller_than_the_screen_is_made_to_fit(frigate_window, monkeypatch, which):
    from nms_savecraft import edits, frigates
    from nms_savecraft.gui import actions, editfrigate, pages_inventory, shortcuts

    app = frigate_window
    data = app.snapshot.data
    root = save(frigate(["COMBAT_PRI", "COMBAT_SEC_1"]))
    f = frigates.read(root, the_frigate(root), data)
    traits = {"Helpfulness": 0.25, "Aggression": -0.5, "Independence": 1.0, edits.SIZE: 1.0}
    module, opens = {
        "Edit frigate": (editfrigate, lambda: editfrigate.dialog(app, f, "", data)),
        "Traits": (actions, lambda: actions.traits_dialog(app, traits, normal=(0.5, 1.5))),
        "Add item": (pages_inventory,
                     lambda: pages_inventory.add_item_dialog(app, app, data, None)),
        "Keyboard shortcuts": (widgets, lambda: shortcuts.show(app)),
    }[which]
    whole = _placed(module, opens, app, monkeypatch, BIG)
    low = (0, 0, 1366, whole["height"] + px(app, scrolling.SCREEN_MARGIN) - px(app, 40))
    seen = _placed(module, opens, app, monkeypatch, low)
    assert whole["buttons"] and all(whole["buttons"])
    assert seen["height"] + px(app, widgets.TITLE_BAR) <= low[3] and all(seen["buttons"]), seen
    assert seen["height"] < whole["height"]
