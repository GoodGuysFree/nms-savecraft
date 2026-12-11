"""How long a drag's steps take, kept to measure: the change held, the saves read again, and the
drop to the grid showing it, in timings.log in Savecraft's own folder. Made-up saves."""
from __future__ import annotations

import logging
from types import SimpleNamespace

from nms_savecraft import config
from nms_savecraft.gui import pages_inventory, timing

from .test_gui import editable, pump, world  # noqa: F401 - the fixtures


def test_the_timings_go_to_a_file_in_savecraft_s_folder(tmp_path):
    path = timing.keep(tmp_path)
    try:
        timing.log.info("a step took %.2fs", 1.5)
        for handler in timing.log.handlers:
            handler.flush()
        assert path == tmp_path / "timings.log"
        assert "a step took 1.50s" in path.read_text(encoding="utf-8")
    finally:
        timing.stop()
    assert config.APP_NAME                      # the window keeps it under config.app_dir()


def test_a_drag_logs_the_change_the_read_and_the_drop_to_shown(editable, caplog):
    app, _asked, _live = editable
    page = app.show("inventories")
    app.update()
    c = page.container
    stack = next(s for s in c.slots if s.item and s.kind != "Technology")
    taken = {(s.x, s.y) for s in c.slots if s.item}
    free = next(v for v in c.valid if v not in taken)
    step = page.cell + pages_inventory.GAP
    caplog.set_level(logging.INFO, logger=timing.log.name)
    first = app.snapshot
    page._press(SimpleNamespace(x=stack.x * step + 10, y=stack.y * step + 10))
    page._release(SimpleNamespace(x=free[0] * step + 10, y=free[1] * step + 10))
    assert pump(app, lambda: app.snapshot is not first and not app._loading and not app.stale)
    app.update()
    said = [r.getMessage() for r in caplog.records if r.name == timing.log.name]
    assert any(m.startswith("change held") for m in said), said
    assert any(m.startswith("saves read (light)") for m in said), said
    assert any(m.startswith("drop to shown") for m in said), said
