"""The How-To videos (GGF 2026-12-31): one long video on YouTube, one chapter per question,
listed on the How To page, offered by the search box, by each page's How To... button and
beside problems and messages that have one. Watch opens the default browser at the answer;
Savecraft itself fetches nothing.

The data is ``howto_videos.json`` beside this file: ``video_url`` (``null`` until the video is
out) and ``videos``, one row per question (``id``, ``question``, ``pages`` by their names in
the page list, ``keywords``, ``start`` in seconds or ``null``). Only that file changes when a
video moves; which problem or message shows which question is in the tables below. No Tk here.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

DATA = Path(__file__).with_name("howto_videos.json")
#: Why Watch is greyed while a question has no place in a video yet.
COMING_SOON = "Coming soon: the video is not out yet."

#: Which question each Problems page kind shows with Watch how.
PROBLEM_VIDEOS = {"orb": "H64", "egg": "H68", "auth": "H14", "damaged": "H09",
                  "corvette": "H21"}
#: Which question a message shows with Watch how: Savecraft read-only while the game runs, and
#: Steam (GOG) and Xbox changes applied apart.
MESSAGE_VIDEOS = {"read only": "H01", "one platform": "H62"}
#: The welcome window's two questions, with the words of their lines.
WELCOME_VIDEOS = (("H01", "Watch: how to make your first edit"),
                  ("H04", "Watch: how to find things"))


@dataclass(frozen=True)
class Video:
    id: str
    question: str               # "How to add units, nanites and quicksilver"
    pages: tuple[str, ...]      # the page list's names whose How To... lists it
    keywords: str
    start: int | None           # seconds into the video; None until it is cut


@dataclass(frozen=True)
class Videos:
    url: str | None             # the video's address; None until it is out
    rows: tuple[Video, ...]

    def link(self, video: Video) -> str | None:
        """The address that opens the video at ``video``'s answer; None while the video or
        its place in it is not known."""
        if not self.url or video.start is None:
            return None
        sep = "&" if "?" in self.url else "?"
        return f"{self.url}{sep}t={int(video.start)}"

    def by_id(self, vid: str) -> Video | None:
        return next((v for v in self.rows if v.id == vid), None)

    def on_page(self, name: str) -> list[Video]:
        """The questions page ``name`` (as the page list names it) lists."""
        return [v for v in self.rows if name in v.pages]

    def pages(self) -> list[str]:
        """Every page some question lists, in the order they first come."""
        out: list[str] = []
        for v in self.rows:
            out += [p for p in v.pages if p not in out]
        return out


EMPTY = Videos(None, ())


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 \
        else None


def load(path: Path | None = None) -> Videos:
    """The videos in ``path`` (default :data:`DATA`); none (an empty list) when the file is
    missing or not as expected: the page then says there are no videos yet."""
    try:
        with open(path or DATA, encoding="utf-8") as fh:
            data = json.load(fh)
        url = data.get("video_url")
        rows = []
        for r in data.get("videos") or ():
            if not isinstance(r, dict) or not isinstance(r.get("question"), str):
                continue
            pages = tuple(p for p in r.get("pages") or () if isinstance(p, str))
            rows.append(Video(str(r.get("id") or ""), r["question"].strip(), pages,
                              str(r.get("keywords") or ""), _int(r.get("start"))))
        return Videos(url if isinstance(url, str) and url.startswith("https://") else None,
                      tuple(rows))
    except (OSError, ValueError, AttributeError, TypeError):
        log.info("the How-To videos could not be read")
        return EMPTY


_cache: dict[str, Videos] = {}


def videos() -> Videos:
    """:func:`load` once a run."""
    if "v" not in _cache:
        _cache["v"] = load()
    return _cache["v"]


def message_link(key: str) -> str | None:
    """The link of the video a message shows (:data:`MESSAGE_VIDEOS`), or None."""
    data = videos()
    video = data.by_id(MESSAGE_VIDEOS.get(key, ""))
    return data.link(video) if video is not None else None


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^0-9a-z]+", text.casefold()) if w]


def matches(rows, query: str) -> list[Video]:
    """The questions with every word of ``query`` (in any order, case ignored) in their
    question or keywords; all of them for an empty query."""
    wanted = _words(query)
    out = []
    for v in rows:
        have = _words(v.question) + _words(v.keywords)
        if all(any(h.startswith(w) for h in have) for w in wanted):
            out.append(v)
    return out
