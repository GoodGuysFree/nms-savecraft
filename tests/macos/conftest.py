"""The macOS suite: collected on a Mac only (Tk's Aqua), nowhere else.

The main suite speaks Windows' input: a right-click is <Button-3>, the key that picks several
is Control (state bit 0x0004). On a Mac, Tk names the right button <Button-2> (and Control+click
is a right-click too) and Command picks several (``widgets.right_buttons``,
``widgets.MODIFIER_BITS``). Here:

- each test of the main suite that assumes Windows' input runs again in this folder with the
  Mac's (``again``: the same test, its helpers' right-click and Ctrl bit made the Mac's), or as
  a Mac version of its own where the test itself spells a Windows value;
- on a Mac those tests of the main suite are left out (deselected), with the ones that test
  something only Windows has (:data:`WINDOWS_ONLY`), so a Mac run says what a Mac does.

Nothing in the main suite's files changes: on Windows and Linux it runs as it always did.
"""
from __future__ import annotations

import sys

import pytest

ON_MAC = sys.platform == "darwin"

if not ON_MAC:
    collect_ignore_glob = ["*.py"]

#: What only Windows has: left out on a Mac, with no Mac version.
WINDOWS_ONLY = {
    # the one-at-a-time claim is a Windows mutex; elsewhere first() always lets it start
    "tests/test_single_instance.py::test_the_first_start_holds_the_claim_and_a_second_does_not",
    # the open window is found through Windows' user32
    "tests/test_short_codes_and_unnamed_assets.py::"
    "test_a_second_start_looks_for_savecraft_s_own_window_not_any_of_that_title",
    # the updater script and its console flags are Windows'
    "tests/test_ui_consistency_and_paste_versions.py::test_the_updater_runs_without_a_console_window",
    # the Windows kit's install folder and launcher
    "tests/test_packaging.py::test_an_installed_copy_updates_itself_like_an_extracted_one",
    # Tk on Windows' state bits: 0x0008 is Num Lock there, Command on a Mac
    "tests/test_shipslots_page.py::test_num_lock_is_not_alt",
    # the source-checkout words come after "no updater on this system", which a Mac says first
    "tests/test_selfupdate.py::test_running_from_source_says_so_plainly",
    # the vault is chosen in an installed NMS Save Vault's state.json: a Windows install path
    "tests/test_supercharged_slots_and_undo.py::"
    "test_a_stopped_change_through_the_chosen_vault_holds_back_an_older_undo_in_an_s16_window",
    "tests/test_supercharged_slots_and_undo.py::"
    "test_the_undo_offered_in_the_s16_window_would_put_back_what_c2_changed",
    "tests/test_moves_between_games_and_vaults.py::"
    "test_a_new_vault_in_the_default_place_is_started_for_an_unplugged_one",
}

#: The main suite's tests this folder runs again in a Mac's way (each module here names its
#: originals in ``ADAPTS``); filled as the modules are imported.
ADAPTED: set[str] = set()


def pytest_collection_modifyitems(config, items):
    """On a Mac, the main suite's tests that assume Windows are left out: their Mac versions
    run here instead (or, for what only Windows has, none)."""
    if not ON_MAC:
        return
    left_out = WINDOWS_ONLY | ADAPTED
    keep, drop = [], []
    for item in items:
        (drop if item.nodeid.split("[")[0] in left_out else keep).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


@pytest.fixture(autouse=True)
def _mac_input(monkeypatch):
    """The main suite's helpers made the Mac's for a test here: ``fire``'s right-click and the
    Ctrl bit its made-up events carry (``CTRL``), in every test module loaded."""
    from . import mac
    for module in list(sys.modules.values()):
        name = getattr(module, "__name__", "")
        if not name.startswith("tests.") or name.startswith("tests.macos"):
            continue
        if getattr(module, "fire", None) is mac.windows_fire:
            monkeypatch.setattr(module, "fire", mac.fire)
        if getattr(module, "CTRL", None) == mac.WINDOWS_CTRL:
            monkeypatch.setattr(module, "CTRL", mac.CTRL)
    yield
