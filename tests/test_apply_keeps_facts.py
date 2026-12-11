"""After Apply All Changes the saves are read again; the save just written was decoded whole
for that, though what it holds was known: its held changes (responsiveness
report Tier 2.2). What it holds is now kept under the written file's version, so the read after
the write finds it. Made-up saves."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from nms_savecraft import saveindex, writer

from .test_gui import app, applied, editable, pump, world  # noqa: F401 - the fixtures


def test_the_save_written_is_known_to_the_read_after_it(editable, monkeypatch):
    app, _asked, _live = editable
    from nms_savecraft.gui import actions
    copy = next(c for c in app.pages["assets"].rows.values() if c.place.slot == 2)
    actions.rename_asset(app, copy)
    place = copy.place
    held_facts = app.held.facts(place)
    assert held_facts is not None
    decoded = []
    real = saveindex.api.decode_save
    monkeypatch.setattr(saveindex.api, "decode_save",
                        lambda data, **k: decoded.append(
                            (len(data), threading.current_thread().name)) or real(data, **k))
    applied(app)
    # every read after the write done (the Problems page's own check is not this read)
    assert pump(app, lambda: not app._loading and not app._again and not app._wanted)
    data = Path(writer.current_member(place).data_path).read_bytes()
    vid = hashlib.sha256(data).hexdigest()
    assert saveindex.cached_facts(vid, app.cache_dir) == held_facts
    read = [n for n, thread in decoded if thread in ("savecraft-read", "savecraft-overlay")]
    assert len(data) not in read                    # the read after the write did not decode it
