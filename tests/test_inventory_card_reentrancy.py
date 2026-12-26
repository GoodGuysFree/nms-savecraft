"""The Inventories page's asset card filled again while it is being filled. The card measures
its rows (update_idletasks), which runs the idle jobs queued meanwhile: a second fill queued
while the first builds the card (a jump that shows the inventory again, a quick change of save
or inventory) rebuilt the card under the first, and the first then measured rows that no
longer existed: "bad window path name" (a tester's errors.log, 0.1.5, after a Ship slots card's
action jumped to Inventories). Two fills queued before either starts never nest: Tcl runs an
idle job queued earlier than the update_idletasks only after it."""
from __future__ import annotations

import pytest

from nms_savecraft.gui import pages_assets

from .test_gui import app, world  # noqa: F401 - the fixtures


@pytest.mark.xfail(strict=True, reason="0.1.5: AssetsPage.card measures its rows after "
                   "update_idletasks, which runs a fill queued meanwhile; that fill rebuilds the "
                   "card under it (TclError: bad window path name). Strict: once fixed, this "
                   "passes and the mark must go")
def test_a_fill_queued_while_the_card_is_built_breaks_nothing(app, monkeypatch):  # noqa: F811
    errors = []
    monkeypatch.setattr(app, "report_callback_exception",
                        lambda kind, value, tb: errors.append(f"{kind.__name__}: {value}"))
    swift = next(c for c in app.snapshot.index.copies if c.asset.name == "Swift")
    app.open_inventory(swift.place, swift.asset.context, "ship", swift.asset.index)
    app.update()
    page = app.pages["inventories"]
    assert page.container is not None and errors == []
    drawn = pages_assets.AssetsPage._picture
    queued = []

    def picture(self, c, into):
        # while the first fill builds the card, a second is asked for (once)
        if not queued:
            queued.append(page.after_idle(page._fill_asset))
        return drawn(self, c, into)
    monkeypatch.setattr(pages_assets.AssetsPage, "_picture", picture)
    page.after_idle(page._fill_asset)
    app.update_idletasks()
    app.update()
    assert queued, "the second fill was asked for"
    assert errors == []
    assert page.asset_body.winfo_children(), "the card is there"
