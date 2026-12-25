"""Update checking: version comparison, throttling and the GitHub call (as NMS Save
Vault does it). The window's side is in test_updating_window.py.

No test here touches the network -- ``urlopen`` and ``updates.check`` are always replaced.
"""
from __future__ import annotations

import json
import urllib.error
from datetime import date, timedelta

import pytest

from nms_savecraft import updates

# --- version comparison ------------------------------------------------------


def test_parse_version_ignores_a_leading_v_and_junk():
    assert updates.parse_version("v0.0.10") == (0, 0, 10)
    assert updates.parse_version("0.1.2") == (0, 1, 2)
    assert updates.parse_version("") == ()


def test_ten_is_newer_than_nine():
    """The trap: as text, "0.0.10" sorts BELOW "0.0.9"."""
    assert updates.is_newer("0.0.10", "0.0.9")
    assert not updates.is_newer("0.0.9", "0.0.10")


@pytest.mark.parametrize(
    "candidate,current,expected",
    [
        ("0.0.9", "0.0.8", True),
        ("v0.0.9", "0.0.8", True),
        ("0.0.8", "0.0.8", False),   # same version is not an update
        ("0.0.7", "0.0.8", False),
        ("0.1.0", "0.0.99", True),
        ("1.0.0", "0.9.9", True),
        ("0.1", "0.1.0", False),     # shorter is padded, not treated as greater
        ("0.1.1", "0.1", True),
    ],
)
def test_is_newer(candidate, current, expected):
    assert updates.is_newer(candidate, current) is expected


def test_unparseable_versions_never_nag():
    assert not updates.is_newer("", "0.0.8")
    assert not updates.is_newer("banana", "0.0.8")
    assert not updates.is_newer("0.0.9", "")


# --- throttling --------------------------------------------------------------


def test_check_is_due_once_a_day():
    today = date(2026, 8, 22)
    assert not updates.due(today.isoformat(), today)
    assert updates.due((today - timedelta(days=1)).isoformat(), today)


def test_never_checked_or_corrupt_date_is_due():
    assert updates.due("")
    assert updates.due("not-a-date")
    assert updates.due(None)


# --- the GitHub call ---------------------------------------------------------


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(payload: dict, captured: dict | None = None):
    def urlopen(request, timeout=None):
        if captured is not None:
            captured["headers"] = request.headers
            captured["url"] = request.full_url
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    return urlopen


def test_fetch_latest_reads_the_tag_and_page(monkeypatch):
    monkeypatch.setattr(
        updates.urllib.request,
        "urlopen",
        _fake_urlopen({"tag_name": "v0.0.9", "html_url": updates._PAGE_PREFIX + "tag/v0.0.9",
                        "name": "v0.0.9"}),
    )
    release = updates.fetch_latest()
    assert release.version == "0.0.9"  # the v is stripped
    assert release.page_url == updates._PAGE_PREFIX + "tag/v0.0.9"


def test_fetch_latest_sends_a_user_agent(monkeypatch):
    """GitHub rejects API requests that do not identify themselves."""
    captured: dict = {}
    monkeypatch.setattr(
        updates.urllib.request, "urlopen", _fake_urlopen({"tag_name": "v0.0.9"}, captured)
    )
    updates.fetch_latest()
    assert "User-agent" in captured["headers"] or "User-Agent" in captured["headers"]


def test_fetch_latest_falls_back_to_the_releases_page(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen({"tag_name": "v0.0.9"}))
    assert updates.fetch_latest().page_url == updates.RELEASES_PAGE


@pytest.mark.parametrize(
    "boom",
    [
        urllib.error.HTTPError("u", 403, "rate limited", {}, None),
        urllib.error.URLError("offline"),
        TimeoutError("slow"),
        OSError("no route"),
    ],
)
def test_network_failures_become_one_error_type(monkeypatch, boom):
    def urlopen(request, timeout=None):
        raise boom

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    with pytest.raises(updates.UpdateCheckError):
        updates.fetch_latest()


def test_garbage_response_is_an_error_not_a_crash(monkeypatch):
    def urlopen(request, timeout=None):
        return _FakeResponse(b"<html>not json</html>")

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    with pytest.raises(updates.UpdateCheckError):
        updates.fetch_latest()


def test_release_without_a_tag_is_an_error(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen({"html_url": "x"}))
    with pytest.raises(updates.UpdateCheckError):
        updates.fetch_latest()


def test_check_returns_nothing_when_current(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen({"tag_name": "v0.0.8"}))
    assert updates.check(current="0.0.8") is None
    assert updates.check(current="0.0.9") is None  # a dev build ahead of the release


def test_check_returns_the_release_when_newer(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen({"tag_name": "v0.1.0"}))
    assert updates.check(current="0.0.8").version == "0.1.0"


# --- the settings -------------------------------------------------------------


def test_the_choice_and_the_last_check_are_kept(tmp_path, monkeypatch):
    from nms_savecraft import config
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    config.save(config.Settings(update_check=updates.ON, update_last_check="2026-11-20"))
    kept = config.load()
    assert (kept.update_check, kept.update_last_check) == (updates.ON, "2026-11-20")


def test_settings_from_before_have_not_been_asked_yet(tmp_path, monkeypatch):
    """A Savecraft that kept its settings before the check existed asks, never checks
    quietly."""
    from nms_savecraft import config
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    (tmp_path / "settings.json").write_text('{"theme": "dark"}', encoding="utf-8")
    assert config.load().update_check == updates.ASK


def test_the_check_asks_savecrafts_own_releases():
    assert updates.API_LATEST == "https://api.github.com/repos/GoodGuysFree/nms-savecraft/releases/latest"
    assert updates.LAUNCHER.removesuffix(".exe") == "NMSSavecraft" and updates.APP_FOLDER == "NMSSavecraft"


# --- the release notes (What's new on the bar) --------------------------------


def _release(tag, body="", *, prerelease=False, draft=False, published="2026-12-01T10:00:00Z"):
    return {"tag_name": tag, "body": body, "prerelease": prerelease, "draft": draft,
            "published_at": published, "html_url": f"https://example/rel/{tag}"}


RELEASES = [
    _release("v0.4.0", "## Four\n- d"),
    _release("core-v0.7.1.2", "core only"),         # a core-only wheel: never the app
    _release("v0.3.1", "beta", prerelease=True),    # a pre-release
    _release("v0.3.5", "draft", draft=True),        # a draft
    _release("v0.3.0", "Three"),
    _release("v0.2.0", "Two"),
    _release("v0.1.0", "One"),
    _release("v0.5.0", "Five, newer than offered"),
]


def test_the_notes_are_the_app_releases_after_mine_up_to_the_offered_one_newest_first():
    notes = updates.select_notes(RELEASES, current="0.1.0", offered="0.4.0")
    assert [n.version for n in notes] == ["0.4.0", "0.3.0", "0.2.0"]
    assert notes[0].body == "## Four\n- d" and notes[0].date == "2026-12-01"


@pytest.mark.parametrize("tag,app", [("v0.1.0", True), ("v1", True), ("V1.2.3", True), ("0.2", False),
                                     ("core-v0.7.1.2", False), ("beta-before-search", False),
                                     ("", False), (None, False), ("v0.0.2-rc", False)])
def test_only_a_savecraft_version_tag_is_an_app_release(tag, app):
    assert updates.is_app_tag(tag) is app


def test_a_malformed_release_in_the_list_is_skipped():
    notes = updates.select_notes(["junk", {"tag_name": 5}, {"tag_name": "v0.2.0", "body": None},
                                  _release("v0.3.0", "Three")], current="0.1.0", offered="0.3.0")
    assert [(n.version, n.body) for n in notes] == [("0.3.0", "Three"), ("0.2.0", "")]


def test_fetch_notes_asks_the_release_list_of_savecrafts_own_repo(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen(RELEASES, captured))
    notes = updates.fetch_notes(current="0.2.0", offered="0.4.0")
    assert [n.version for n in notes] == ["0.4.0", "0.3.0"]
    assert captured["url"].startswith(
        "https://api.github.com/repos/GoodGuysFree/nms-savecraft/releases")
    assert "User-agent" in captured["headers"] or "User-Agent" in captured["headers"]


@pytest.mark.parametrize("answer", [{"message": "Not Found"}, "text", 5])
def test_notes_of_another_shape_are_an_error(monkeypatch, answer):
    monkeypatch.setattr(updates.urllib.request, "urlopen", _fake_urlopen(answer))
    with pytest.raises(updates.UpdateCheckError):
        updates.fetch_notes(current="0.1.0", offered="0.2.0")


def test_notes_that_cannot_be_reached_are_an_error(monkeypatch):
    def urlopen(request, timeout=None):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    with pytest.raises(updates.UpdateCheckError):
        updates.fetch_notes(current="0.1.0", offered="0.2.0")


@pytest.mark.parametrize("url", ["https://example/rel/9", "http://github.com/GoodGuysFree/nms-savecraft/releases/x",
                                 "https://github.com/someone/else/releases/x", None, 7,
                                 "https://github.com/GoodGuysFree/nms-savecraft/releases/x\" onclick"])
def test_a_page_not_of_savecrafts_releases_is_never_opened(url):
    """Report 0.1.3.t1 F7: the browser opens Savecraft's own releases page instead."""
    assert updates.release_page(url) == updates.RELEASES_PAGE
