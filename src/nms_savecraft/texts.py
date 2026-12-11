"""Text shown to people, made safe: no file path and no platform account id in it (a core
error can carry a file error's message, path included, and a save folder's name holds the
account id). No Tk here."""
from __future__ import annotations

import re

# a path as a file error quotes it (spaces and all), or unquoted to the end of the text part
_PATH = re.compile(r"""'(?:[A-Za-z]:[\\/]|\\\\|/)[^']*'|"(?:[A-Za-z]:[\\/]|\\\\|/)[^"]*"|"""
                   r"""(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|mnt|media|run|Volumes)/)[^'"\n)]*""")
# a platform account folder: st_ and its digits, or an Xbox wgs folder - not "st_" in a word
_ACCOUNT = re.compile(r"(?<![A-Za-z0-9])(?:st_\d+|wgs[\\/][0-9A-Fa-f_]+)")


def scrub(text: str) -> str:
    """``text`` without any path or platform account id (the core's texts can carry a file
    error's message, path included)."""
    return _ACCOUNT.sub("<save folder>", _PATH.sub("<file>", text or ""))
