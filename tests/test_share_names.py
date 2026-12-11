"""A name the game wrote goes through a share file as it is: one real multi-tool's name has a
space at its end and is 31 characters long (2026-11-10). A file's name is still refused when
it is too long or holds a control character."""
from __future__ import annotations

import json

import pytest
from nms_save_vault.core import api, testing

from nms_savecraft import share
from nms_savecraft.edits import EditError


def _doc(name):
    from .test_share_frigate import frigate, save
    source = save([frigate(name)])
    asset = next(a for a in api.assets_of(source) if a.kind == "frigate")
    return json.loads(share.export_asset(source, asset, 4234))


def test_a_name_the_game_wrote_with_a_space_at_its_end_is_read_back():
    name = "Thirty characters long, nearly "              # 31, a space at its end
    assert len(name) == 31
    shared = share.read_shared(json.dumps(_doc(name)).encode("ascii"))
    assert shared.entry[next(iter(testing.obfuscated({"CustomName": 0})))] == name


@pytest.mark.parametrize("bad", ["x" * 45, "tab\tin it", " " + "y" * 45])   # a frigate: 42
def test_a_name_too_long_or_with_a_control_character_is_refused(bad):
    doc = _doc("Fine")
    doc["entry"][next(iter(testing.obfuscated({"CustomName": 0})))] = bad
    with pytest.raises(EditError, match="name"):
        share.read_shared(json.dumps(doc).encode("ascii"))
