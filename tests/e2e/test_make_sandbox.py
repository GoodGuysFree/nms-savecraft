"""make_sandbox.py: the backup comes first and is checked; the sandbox never sits in the live
saves. On made-up folders (the live ones are only named, never read here)."""
from __future__ import annotations

import zipfile

import pytest

from . import make_sandbox


@pytest.fixture
def live(tmp_path):
    folder = tmp_path / "HelloGames" / "NMS" / "st_76561198000000001"
    folder.mkdir(parents=True)
    (folder / "save.hg").write_bytes(b"\x01" * 100)
    (folder / "mf_save.hg").write_bytes(b"\x02" * 40)
    return [folder]


def test_the_backup_holds_every_file_as_it_is(live, tmp_path):
    zipped = make_sandbox.back_up(live, tmp_path / "backups")
    with zipfile.ZipFile(zipped) as z:
        assert sorted(z.namelist()) == ["st_76561198000000001/mf_save.hg",
                                        "st_76561198000000001/save.hg"]
        assert z.read("st_76561198000000001/save.hg") == b"\x01" * 100


def test_a_backup_in_the_live_folder_is_refused(live):
    with pytest.raises(SystemExit, match="live saves"):
        make_sandbox.back_up(live, live[0].parent / "backups")


def test_the_sandbox_is_a_copy_and_never_in_the_live_folder(live, tmp_path):
    made = make_sandbox.make(tmp_path / "box", live)
    assert [p.name for p in made] == ["st_76561198000000001"]
    assert (made[0] / "save.hg").read_bytes() == b"\x01" * 100
    assert (tmp_path / "box" / "vault").is_dir()
    with pytest.raises(SystemExit, match="there already"):
        make_sandbox.make(tmp_path / "box", live)
    with pytest.raises(SystemExit, match="live saves"):
        make_sandbox.make(live[0].parent / "box", live)


def test_on_a_mac_a_sandbox_named_in_other_case_is_still_in_the_live_folder(live, monkeypatch):
    monkeypatch.setattr(make_sandbox.sys, "platform", "darwin")
    other_case = live[0].parent.parent.parent / "hellogames" / "nms" / "box"
    with pytest.raises(SystemExit, match="live saves"):
        make_sandbox.make(other_case, live)


@pytest.mark.parametrize("running", [True, None])
def test_nothing_is_read_while_the_game_runs_or_it_cannot_be_told(running, tmp_path,
                                                                  monkeypatch):
    monkeypatch.setattr(make_sandbox.api, "game_running", lambda: running)
    monkeypatch.setattr(make_sandbox.api, "live_save_dirs",
                        lambda: pytest.fail("the live saves were looked for"))
    with pytest.raises(SystemExit, match="close the game first"):
        make_sandbox.main([str(tmp_path / "box"), "--backups", str(tmp_path / "backups")])
