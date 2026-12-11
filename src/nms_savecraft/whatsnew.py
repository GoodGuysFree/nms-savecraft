"""What's new (as NMS Save Vault has one): shown once, the first time a version starts, on a
new install and after an update alike; the highlights of this version and the two before it,
each under its heading, from the changelog inside the app. No Tk here."""
from __future__ import annotations

from . import changelog

#: How many versions the notes show: this one and the ones just before it.
SHOWN = 3
#: The notes' last line.
MORE = "Every release, in detail: the Changelog page."
#: Whether a window opened with the user's own settings shows it: off in the tests (conftest).
AT_START = True


def notes_for(version: str) -> str | None:
    """The notes for ``version``, or None when the changelog has no release of it (a build
    between releases)."""
    releases = changelog.releases()
    at = next((i for i, r in enumerate(releases) if r.version == version), None)
    if at is None:
        return None
    blocks = ["\n".join([changelog.heading(r), *(f"- {h.text}" for h in r.highlights)])
              for r in releases[at:at + SHOWN]]
    return "\n\n".join([*blocks, MORE])


def to_show(seen: str, version: str) -> str | None:
    """The notes to show now, or None: once per version (``seen``: the version they were last
    shown for), and only notes written for it."""
    if seen == version:
        return None
    return notes_for(version)
