"""The History page's list of versions opens wide enough for its columns (every column used to open
cut off, too narrow): its panel starts as wide as the columns ask, so the dates, names and game
versions show whole. Made-up saves."""
from __future__ import annotations

from .test_gui import app, world  # noqa: F401 - the fixtures


def test_the_list_of_versions_opens_as_wide_as_its_columns(app):  # noqa: F811
    page = app.show("history")
    app.update()
    wanted = sum(page.tree.col_weights.values())
    assert int(page.left.cget("width")) >= wanted
