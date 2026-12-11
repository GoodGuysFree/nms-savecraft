"""One privacy list: what the Raw view hides and what a shared file may never carry are the same
fields (two lists had drifted apart: the Raw view hid a song author's online id and user name,
a share file did not look for them, nor for LocalID or BlockedUserArray)."""
from __future__ import annotations

import pytest

from nms_savecraft import rawview, share

NAMES = ("AuthorOnlineID", "AuthorPlatform", "AuthorUsername", "OnlineID", "OwnerOnlineId",
         "OwnerPlatformId", "UserId", "Username", "LocalID", "BlockedUserArray", "UID", "LID")


def test_the_raw_view_hides_exactly_what_a_share_file_never_carries():
    assert rawview.PRIVATE == frozenset(share._PRIVATE)
    assert rawview.PRIVATE_KEYS == frozenset(share._PRIVATE_KEYS)


@pytest.mark.parametrize("name", NAMES)
def test_each_private_field_is_found_deep_inside_an_entry(name):
    for key in (name, share._key(name)):            # readable, and as the save names it
        assert share._private({"Inventory": {"Slots": [{"Extra": {key: "x"}}]}}), key
    assert not share._private({"Inventory": {"Slots": [{"Extra": {"Name": "x"}}]}})
