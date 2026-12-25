"""The low findings of the Mac tester's report 0.1.3.t1 (F4 to F10, GGF 2026-12-24): what a
damaged or made-up save or file could do, and the builds' and installers' trust."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from nms_savecraft import config, copies, gamedata, rewards, share
from nms_savecraft.pictures import corvette

from .test_build_posix_kit import ROOT, _builder


@pytest.mark.parametrize("digits", ["\u00b2", "\u0663", "\uff11"])   # superscript, Arabic, wide
def test_f4_an_id_with_digits_that_are_not_ascii_is_no_seed(digits):
    assert gamedata._split(f"UP_LASER#{digits}") == ("UP_LASER", None)
    assert rewards.glyph_index(f"GLYPH{digits}") is None
    assert not copies.holds_egg({"Id": f"^EGG{digits}"})


def test_f5_a_shared_file_nested_too_deep_is_refused():
    deep = "[" * (share.MAX_DEPTH + 5) + "]" * (share.MAX_DEPTH + 5)
    with pytest.raises(ValueError):
        share._parsed(deep.encode())
    fine = "[" * 20 + "]" * 20
    assert share._parsed(fine.encode()) == eval(fine)


def test_f6_a_corvette_of_too_many_parts_gets_no_picture():
    cs = corvette.CorvetteSet.__new__(corvette.CorvetteSet)
    cs.data = {"px_per_m": 1, "view": [0, 0]}
    rgba, size = cs.render([{}] * (corvette.MAX_PARTS + 1), size=8)
    assert size == 8 and rgba == bytearray(8 * 8 * 4)


@pytest.mark.parametrize("bat", ["install.bat", "uninstall.bat"])
def test_f8_the_installers_call_windows_tools_by_their_full_paths(bat):
    text = (ROOT / "packaging" / bat).read_text(encoding="utf-8")
    code = [line for line in text.splitlines() if not line.lstrip().lower().startswith("rem")]
    for tool in ("powershell", "xcopy"):
        bare = [line for line in code if re.match(rf"\s*{tool}\b", line, re.I)]
        assert not bare, bare
    assert 'set "PS=%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"' in text


def test_f9_a_runtime_without_a_pinned_sha256_is_not_used():
    b = _builder()
    odd = b.Target("linux", "Linux", "riscv64-unknown-linux-gnu", "riscv64", bundle=False)
    with pytest.raises(SystemExit, match="no pinned SHA-256"):
        b.runtime_tarball(odd)
    assert all(b.TARGETS[k].runtime in b.RUNTIME_SHA256 for k in b.TARGETS)


def test_f10_savecrafts_own_folder_is_this_users_only(tmp_path, monkeypatch):
    home = tmp_path / "app"
    monkeypatch.setattr(config, "app_dir", lambda: home)
    assert config.private_app_dir() == home and home.is_dir()
    if os.name == "posix":
        assert home.stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(os.name != "posix", reason="the mode bits are Linux's and macOS's")
def test_f10_a_stored_file_is_this_users_only(tmp_path):
    from nms_savecraft import storage
    path = Path(tmp_path) / "item.json"
    storage._put(path, b"{}")
    assert path.stat().st_mode & 0o777 == 0o600
