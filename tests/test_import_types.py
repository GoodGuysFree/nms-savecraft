"""The import file box names every editor whose files it offers (the
first entry offered NMS Model IO Tool's .nmsship without naming it)."""
from __future__ import annotations

from nms_savecraft import share
from nms_savecraft.gui import actions


def test_the_first_file_type_names_every_editor_it_offers():
    name, patterns = actions._ANY_FILES[0]
    assert name == "Savecraft, NomNom, goatfungus and NMS Model IO Tool files"
    offered = set(patterns.split())
    assert {"*" + e for e in share.FOREIGN} <= offered
    assert "*.nmsship" in offered and "*.sh0" in offered and "*.shp" in offered
    assert [n for n, _p in actions._ANY_FILES[1:]] == ["Savecraft files", "All files"]
