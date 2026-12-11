"""The raw view (roadmap phase 12): a save's JSON as the game keeps it, read only, with the
field names the game data's ``save.keys`` gives (hashed key -> ``{"names": [...]}``; two names
when two fields hash to one key). No Tk here.

A node is named by its path from the root: the save's own keys and list indexes. Members are
given a page at a time (:data:`PAGE`). A search walks the whole save (an 18 MB save, 1.5
million members, in 0.6 s; 2026-11-10). Ownership data (the core's privacy deny list) is
never shown, copied or searched: a member of such a name is a :data:`HIDDEN` row and nothing
below it is read.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass

from . import gamedata
from .share import _PRIVATE, _PRIVATE_KEYS, _key

log = logging.getLogger(__name__)
PAGE = 500
HIDDEN = "(hidden: ownership data)"
#: The fields the Raw view hides: the same list a shared file never carries (share._PRIVATE),
#: one list, so the two cannot drift apart.
PRIVATE = frozenset(_PRIVATE)
PRIVATE_KEYS = frozenset(_PRIVATE_KEYS)
MORE = "more..."
PREVIEW = 200                           # characters of a text shown in its row
COPY_LIMIT = 10_000_000                 # characters a copied value may have
_SURROGATE = re.compile(r"[\ud800-\udfff]")


@dataclass(frozen=True)
class Row:
    key: str                            # as shown: the field's name, "[3]" in a list, MORE
    value: str                          # a preview
    kind: str                           # object, list, text, number, boolean, null; hidden; more
    path: tuple                         # the save's keys and list indexes from the root
    opens: bool = False                 # it has members to show
    more: int | None = None             # a MORE row: where the next page of ``path`` starts


class Names:
    """The readable names of a save's keys (a ``save.keys`` table, or None: every key shown as
    the save holds it), and which keys hold ownership data."""

    def __init__(self, table: dict | None = None) -> None:
        self._shown: dict[str, str] = {}
        private = set(PRIVATE_KEYS) | set(PRIVATE)          # hashed, or a tree not hashed
        for k, record in (table or {}).items():
            found = record.get("names") if isinstance(record, dict) else None
            if not (isinstance(found, list) and found and all(isinstance(n, str) for n in found)):
                continue
            self._shown[k] = " / ".join(found)
            if any(n in PRIVATE for n in found):
                private.add(k)
        self._private = frozenset(private)
        self._folded: dict[str, str] = {}
        self.known = len(self._shown)

    def of(self, key: str) -> str:
        return self._shown.get(key, key)

    def private(self, key: str) -> bool:
        return key in self._private

    def folded(self, key: str) -> str:
        found = self._folded.get(key)
        if found is None:
            found = self._folded[key] = self.of(key).casefold()
        return found


def names_of(data: gamedata.GameData | None) -> Names:
    """The names ``data`` gives; none when there is no game data or its table is damaged
    (the fields are then shown by their keys, and ownership data is still hidden)."""
    if data is None:
        return Names(None)
    try:
        return Names(data.table("save.keys"))
    except gamedata.GameDataError as exc:
        log.warning("the raw view shows keys, not names: %s", exc)
        return Names(None)


def node_at(root: object, path: tuple, names: Names) -> object:
    """The node at ``path``; LookupError when there is none or the path goes through
    ownership data."""
    node = root
    for step in path:
        if isinstance(node, dict) and isinstance(step, str) and step in node:
            if names.private(step):
                raise LookupError("ownership data")
            node = node[step]
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            raise LookupError("no such node")
    return node


def children(root: object, path: tuple, names: Names, start: int = 0) -> list[Row]:
    """The members of the node at ``path`` from ``start``, a page of them, then a MORE row
    when there are more; [] for anything else (ownership data, a value, no such node)."""
    try:
        node = node_at(root, path, names)
    except LookupError:
        return []
    if isinstance(node, dict):
        members = list(node.items())
        page = members[start:start + PAGE]
        rows = [_row(names.of(k), v, (*path, k), names.private(k)) for k, v in page]
    elif isinstance(node, list):
        members = node
        page = node[start:start + PAGE]
        rows = [_row(f"[{i}]", v, (*path, i), False) for i, v in enumerate(page, start)]
    else:
        return []
    end = start + len(page)
    if end < len(members):
        rows.append(Row(MORE, f"{len(members) - end:,} more", "more", path, more=end))
    return rows


def _row(shown: str, value: object, path: tuple, private: bool) -> Row:
    if private:
        return Row(shown, HIDDEN, "hidden", path)
    if isinstance(value, dict):
        n = len(value)
        return Row(shown, f"{{{n:,} field{'s' if n != 1 else ''}}}", "object", path, bool(n))
    if isinstance(value, list):
        n = len(value)
        return Row(shown, f"[{n:,} item{'s' if n != 1 else ''}]", "list", path, bool(n))
    if isinstance(value, str):
        text = _text(value).replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        return Row(shown, text[:PREVIEW] + ("..." if len(text) > PREVIEW else "") or '""', "text",
                   path)
    if isinstance(value, bool):
        return Row(shown, "true" if value else "false", "boolean", path)
    if value is None:
        return Row(shown, "null", "null", path)
    return Row(shown, _number(value), "number", path)


def _text(value: str) -> str:
    """A save's text as it can be shown: a hashed id's bytes that are not UTF-8 (held as lone
    surrogates) as ``\\xNN``."""
    try:
        return value.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
    except UnicodeEncodeError:
        return _SURROGATE.sub(chr(0xFFFD), value)


def _number(value: object) -> str:
    return repr(value) if isinstance(value, float) else str(value)


def path_text(path: tuple, names: Names) -> str:
    """``path`` by readable names: ``BaseContext.PlayerStateData.ShipOwnership[0].Name``."""
    out = ""
    for step in path:
        out += f"[{step}]" if isinstance(step, int) else ("." if out else "") + names.of(step)
    return out


def value_text(root: object, path: tuple, names: Names) -> str | None:
    """The value at ``path`` as text to copy: a value as shown in full, an object or a list
    as JSON with readable names and its ownership data :data:`HIDDEN`. None for ownership
    data, a node that is not there, or one too big to copy."""
    try:
        node = node_at(root, path, names)
    except LookupError:
        return None
    if isinstance(node, (dict, list)):
        text = json.dumps(_readable(node, names), ensure_ascii=False, indent=1)
    elif isinstance(node, str):
        text = _text(node)
    elif isinstance(node, bool):
        text = "true" if node else "false"
    elif node is None:
        text = "null"
    else:
        text = _number(node)
    return text if len(text) <= COPY_LIMIT else None


def _readable(node: object, names: Names) -> object:
    if isinstance(node, dict):
        return {names.of(k): HIDDEN if names.private(k) else _readable(v, names)
                for k, v in node.items()}
    if isinstance(node, list):
        return [_readable(v, names) for v in node]
    if isinstance(node, str):
        return _text(node)
    return node


def _members(root: object, names: Names) -> Iterator[tuple[tuple, str | None, object, bool]]:
    """(path, key, value, hidden) of every member below ``root`` in the order the save holds
    them (key None in a list); nothing below a hidden one, whose value is not to be read.
    Without recursion: a save is deep and long."""
    stack = [_kids((), root, names)]
    while stack:
        for path, k, value, hidden in stack[-1]:
            yield path, k, value, hidden
            if not hidden and isinstance(value, (dict, list)) and value:
                stack.append(_kids(path, value, names))
                break
        else:
            stack.pop()


def _kids(path: tuple, node: object,
          names: Names) -> Iterator[tuple[tuple, str | None, object, bool]]:
    if isinstance(node, dict):
        for k, v in node.items():
            yield (*path, k), k, v, names.private(k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield (*path, i), None, v, False


def _matches(k: str | None, value: object, query: str, names: Names) -> bool:
    if k is not None and query in names.folded(k):
        return True
    if isinstance(value, str):
        return query in value.casefold()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return query in _number(value)
    return False


def find(root: object, names: Names, query: str, after: tuple | None = None,
         backwards: bool = False) -> tuple | None:
    """The path of the next member (the one before, ``backwards``) after ``after`` whose
    field name, text or number holds ``query`` (any case); from the start (the end) when
    ``after`` is None or not there, and round again past the end. None when nothing matches.
    Ownership data is not searched, its name neither; ``after`` may be one."""
    query = query.strip().casefold()
    if not query:
        return None
    first = last = before = None
    itself = False                      # ``after`` matches too: found again when it is the only one
    passed = after is None
    for path, k, value, hidden in _members(root, names):
        here = not passed and path == after
        if here:
            passed = True
            if backwards and before is not None:
                return before
        if hidden or not _matches(k, value, query, names):
            continue
        if here:
            itself = True
        elif backwards:
            last = path
            if not passed:
                before = path
        elif passed:
            return path
        elif first is None:
            first = path
    found = last if backwards else first
    return found if found is not None else (after if itself else None)
