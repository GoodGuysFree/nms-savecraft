"""A copied base is a new base of the save it goes into (a beta tester's copied uploaded base
vanished from the list). The game never marks the player's own base as uploaded (uploading writes no
RID into it; RID is empty on every own base), so whether the original was uploaded cannot be told:
every copied base warns, once a session as Savecraft's warnings do. Its server id and last editor go
(the core's rehome clears them). Made-up saves only."""
from __future__ import annotations

from nms_save_vault.core import api

from nms_savecraft import copies, edits

from .test_base_copy import K, P, THEIRS, HOME_GA, applied, base, endpoint, home, save, target

SERVER = {"RID": "0x5C1A9E77D2B04F18", "LastEditedById": "1001",
          "LastEditedByUsername": "someone", "PlatformToken": "ST"}


def _source(**fields):
    record = dict(base("HomePlanetBase", THEIRS), **fields)
    return save([record], ports=[endpoint(HOME_GA, (10.0, 20.0, 30.0))])


def test_every_copied_base_warns_not_to_upload_it_too():
    src = _source()
    edit = copies.copy_asset(src, home(src), target())
    assert copies.UPLOADED_COPY_WARNING in edit.ask
    assert "don't upload this copy" in copies.UPLOADED_COPY_WARNING
    assert edit.ask.endswith("Put it in?")


def test_the_warning_is_asked_once_a_session():
    src = _source()
    edit = copies.copy_asset(src, home(src), target())
    assert edits.unwarned(edit.ask, {copies.UPLOADED_COPY_WARNING})[0] == ""


def test_a_copied_base_keeps_no_server_id_nor_last_editor():
    src, dst = _source(**SERVER), target()
    edit = copies.copy_asset(src, home(src), dst)
    copied = api.items(P(applied(dst, edit)), "PersistentPlayerBases")[-1]
    assert {name: copied[K(name)] for name in SERVER} == {
        "RID": "", "LastEditedById": "", "LastEditedByUsername": "", "PlatformToken": ""}
    assert api.items(P(src), "PersistentPlayerBases")[0][K("RID")] == SERVER["RID"]   # source kept


# --- several files ------------------------------------------------------------------------------

def test_several_files_ask_nothing_more_once_the_warning_is_agreed():
    """Each imported file's question starts with its name; with the warning
    agreed, "home.scb:  Put it in?" was still asked for every other base file."""
    from types import SimpleNamespace

    from nms_savecraft.gui import actions
    made = edits.Edit("put base 'Home' in from a file", (),
                      f"{copies.UPLOADED_COPY_WARNING} Put it in?")
    fresh = SimpleNamespace(warnings_agreed=set())
    assert actions._file_asked(fresh, "home.scb", made).ask == \
        f"home.scb: {copies.UPLOADED_COPY_WARNING} Put it in?"
    agreed = SimpleNamespace(warnings_agreed={copies.UPLOADED_COPY_WARNING})
    assert actions._file_asked(agreed, "home.scb", made).ask == ""
    other = edits.Edit("put base 'Home' in from a file", (),
                       f"Its terrain edits stay behind. {copies.UPLOADED_COPY_WARNING} Put it in?")
    assert actions._file_asked(agreed, "home.scb", other).ask == \
        "home.scb: Its terrain edits stay behind. Put it in?"


def test_a_warning_left_out_leaves_no_double_space():
    ask = f"An older file (2 fields dropped). {copies.UPLOADED_COPY_WARNING} Put it in?"
    assert edits.unwarned(ask, {copies.UPLOADED_COPY_WARNING})[0] == \
        "An older file (2 fields dropped). Put it in?"
