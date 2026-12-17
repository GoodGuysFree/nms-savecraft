"""The changelog inside the app, a page below the Credits, and a What's new pop-up after each
update, as NMS Save Vault has: CHANGELOG.md's releases, shown on the Changelog page, and the source
of What's new."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest

from nms_savecraft import __version__, changelog, config, whatsnew


def _released_part() -> str:
    """CHANGELOG.md from its first version heading on: the releases."""
    text = (Path(__file__).resolve().parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
    start = re.search(r"^## \d", text, re.MULTILINE)
    assert start, "CHANGELOG.md has no release"
    return text[start.start():]


def test_the_app_s_copy_is_the_changelog_word_for_word():
    """Every kit carries the text as code (RELEASING.md, step 5)."""
    assert changelog.TEXT.strip() == _released_part().strip()


def test_the_newest_release_is_this_version():
    assert changelog.releases()[0].version == __version__


def test_every_release_has_short_highlights():
    """As NMS Save Vault's: a few bullets, each one short line."""
    for release in changelog.releases():
        assert 1 <= len(release.highlights) <= 7, release.version
        for item in release.highlights:
            assert len(f"- {item.text}") <= 60, item.text
            assert item.detail, item.text


def fragment_problems(text: str) -> list[str]:
    """What is wrong with one changes.d fragment: tools/release.py's check, which prep runs."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "release", Path(__file__).resolve().parents[1] / "tools" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.fragment_problems(text)


def test_every_change_fragment_is_short_with_its_detail():
    """What the next release will say, one fragment a change (changes.d), kept to the same
    rule before it is released."""
    folder = Path(__file__).resolve().parents[1] / "changes.d"
    for path in sorted(folder.glob("*.md")):
        if path.name != "README.md":
            assert fragment_problems(path.read_text(encoding="utf-8")) == [], path.name


def test_no_unreleased_part_in_the_changelog():
    """A branch's change goes into a fragment in changes.d; tools/release.py prep writes the
    release's part of CHANGELOG.md from them (no edits of a shared Unreleased part to clash)."""
    text = (Path(__file__).resolve().parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## Unreleased" not in text


def test_a_fragment_is_checked():
    assert fragment_problems("- New thing.\n  - It does this.\n") == []
    assert fragment_problems("- New thing.\n") == ["no detail under: New thing."]
    assert fragment_problems("- A.\n  x\n- B.\n  y\n") == ["2 highlights (one a fragment)"]
    assert "longer than 60" in fragment_problems("- " + "x" * 59 + "\n  d\n")[0]
    assert "neither a highlight" in fragment_problems("- A.\n  d\nstray words\n")[0]


SAMPLE = """\
## 2.0.0 - 2030-02-01

- New thing.
  It does this, and
  that.
- Fixed: old thing.

## 1.0.0 - 2030-01-01

- First release.
  - One detail,
    over two lines.
  - Another detail.
"""


def test_releases_highlights_and_their_detail_are_read(monkeypatch):
    monkeypatch.setattr(changelog, "TEXT", SAMPLE)
    new, old = changelog.releases()
    assert (new.version, new.date) == ("2.0.0", "2030-02-01")
    assert [h.text for h in new.highlights] == ["New thing.", "Fixed: old thing."]
    assert new.highlights[0].detail == ("It does this, and that.",)
    assert old.highlights[0].detail == ("One detail, over two lines.", "Another detail.")
    assert changelog.heading(new) == "Version 2.0.0 (2030-02-01)"


def test_what_s_new_is_this_version_and_the_two_before_it(monkeypatch):
    monkeypatch.setattr(changelog, "TEXT", SAMPLE + "\n## 0.9.0 - 2029-12-01\n\n- Older.\n"
                                                    "  Detail.\n\n## 0.8.0 - 2029-11-01\n\n"
                                                    "- Oldest.\n  Detail.\n")
    notes = whatsnew.notes_for("2.0.0")
    assert notes.startswith("Version 2.0.0 (2030-02-01)\n- New thing.\n- Fixed: old thing.")
    assert "Version 1.0.0" in notes and "Version 0.9.0" in notes and "0.8.0" not in notes
    assert notes.endswith(whatsnew.MORE)
    assert whatsnew.notes_for("1.5.0") is None          # a build between releases: none


def test_what_s_new_shows_once_per_version(monkeypatch):
    monkeypatch.setattr(changelog, "TEXT", SAMPLE)
    assert whatsnew.to_show("", "2.0.0")                 # a new install
    assert whatsnew.to_show("1.0.0", "2.0.0")            # an update
    assert whatsnew.to_show("2.0.0", "2.0.0") is None    # shown already


# --- the window -----------------------------------------------------------------------------

def test_the_changelog_page_is_under_credits_and_lists_every_release(tmp_path):
    tk = pytest.importorskip("tkinter")

    from .test_gui import close, open_app
    try:
        window = open_app(settings=config.Settings(), folders=[], cache_dir=tmp_path / "cache",
                          history=False, watch=False, vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        keys = [k for k, _l, _c in window.page_defs]
        assert keys[-2:] == ["credits", "changelog"]
        page = window.show("changelog")
        shown = page.text.get("1.0", "end")
        for release in changelog.releases():
            assert changelog.heading(release) in shown
            assert all(h.text in shown for h in release.highlights)
        assert str(page.text.cget("state")) == "disabled"       # read only
        # not Courier, not one big blob of text: the app's own font, each detail its own bullet,
        # lines of a readable length
        from tkinter import font as tkfont

        from nms_savecraft.gui import pages_changelog as changelog_page
        used = tkfont.Font(font=page.text.cget("font")).actual("family")
        assert used == tkfont.nametofont("TkDefaultFont").actual("family")
        assert used != tkfont.nametofont("TkFixedFont").actual("family")
        details = sum(len(h.detail) for r in changelog.releases() for h in r.highlights)
        assert shown.count(changelog_page.BULLET) == details
        assert int(page.text.cget("width")) <= 100 and page.text.pack_info()["fill"] == "y"
    finally:
        close(window)


def test_each_detail_is_a_short_bullet_of_its_own():
    """Not one big blob of text: under a highlight, each thing is its own
    bullet (an indented ``- `` in CHANGELOG.md), a few lines long."""
    for release in changelog.releases():
        for item in release.highlights:
            for paragraph in item.detail:
                assert len(paragraph) <= 450, (release.version, paragraph[:60])


def test_what_s_new_pops_up_once_with_the_user_s_own_settings(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")

    from nms_savecraft.gui import app as app_mod

    from .test_gui import close, open_app
    shown, kept = [], []
    monkeypatch.setattr(app_mod.messagebox, "showinfo", lambda title, text, **k:
                        shown.append((title, text)))
    monkeypatch.setattr(config, "save", lambda settings: kept.append(settings))
    try:
        window = open_app(settings=config.Settings(), folders=[], cache_dir=tmp_path / "cache",
                          history=False, watch=False, vault_root=tmp_path / "vault")
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    try:
        window.withdraw()
        assert not window.whats_new_started               # a test's settings: never at start
        assert window.show_whats_new() is True
        assert shown and shown[0][0] == f"What's new in NMS Savecraft {__version__}"
        assert shown[0][1] == whatsnew.notes_for(__version__)
        assert kept[-1].whats_new_seen == __version__
        assert window.show_whats_new() is False           # once per version
        window.settings = replace(window.settings, whats_new_seen="0.0.0")
        assert window.show_whats_new() is True            # after an update, again
    finally:
        close(window)
