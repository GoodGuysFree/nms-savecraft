"""tools/affected_tests.py: the test files a branch's change needs before its merge, or the full
suite. A made-up repo in a temp folder (and one git repo, for the diff)."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("affected_tests",
                                              ROOT / "tools" / "affected_tests.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

FILES = {
    "src/nms_savecraft/__init__.py": "",
    "src/nms_savecraft/songs.py": "X = 1\n",
    "src/nms_savecraft/share.py": "from . import songs\n",
    "src/nms_savecraft/gui/__init__.py": "",
    "src/nms_savecraft/gui/pages.py": "from ..share import thing\n",
    "src/nms_savecraft/lonely.py": "Y = 2\n",
    "src/nms_savecraft/data.json": "{}\n",
    "tests/conftest.py": "",
    "tests/helper.py": "def make(): pass\n",
    "tests/test_songs.py": "from nms_savecraft import songs\n",
    "tests/test_share.py": "import nms_savecraft.share as s\n",
    "tests/test_pages.py": "from nms_savecraft.gui import pages\n",
    "tests/test_named.py": "MOD = 'nms_savecraft.lonely'\nNOTE = 'README.md'\n",
    "tests/test_uses_helper.py": "from .helper import make\n",
    "tests/test_other.py": "from nms_savecraft import gui\n",
}


def _repo(tmp_path: Path) -> Path:
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_a_module_maps_to_its_tests_and_its_users_tests(tmp_path):
    root = _repo(tmp_path)
    assert tool.affected(["src/nms_savecraft/songs.py"], root) == [
        "tests/test_share.py", "tests/test_songs.py"]      # share imports songs: one level
    assert tool.affected(["src/nms_savecraft/share.py"], root) == [
        "tests/test_pages.py", "tests/test_share.py"]      # pages imports share (relative)
    assert tool.affected(["src/nms_savecraft/lonely.py"], root) == ["tests/test_named.py"]


def test_a_test_file_maps_to_itself_and_its_importers(tmp_path):
    root = _repo(tmp_path)
    assert tool.affected(["tests/test_songs.py"], root) == ["tests/test_songs.py"]
    assert tool.affected(["tests/helper.py"], root) == ["tests/test_uses_helper.py"]
    assert tool.affected(["tests/test_gone.py"], root) == []        # deleted on the branch


def test_words_need_no_test_unless_a_test_names_the_file(tmp_path):
    root = _repo(tmp_path)
    assert tool.affected(["docs/notes.md", "changes.d/x.md"], root) == []
    assert tool.affected(["README.md"], root) == ["tests/test_named.py"]
    assert tool.affected([], root) == []


def test_what_everything_rests_on_means_the_full_suite(tmp_path):
    root = _repo(tmp_path)
    for path in ("tests/conftest.py", "pyproject.toml", "uv.lock", "packaging/build.ps1",
                 "tools/hidden_desktop.py", "src/nms_savecraft/__init__.py",
                 "src/nms_savecraft/gui/__init__.py", "src/nms_savecraft/data.json",
                 "NMSSavecraft.ico"):
        assert tool.affected(["src/nms_savecraft/songs.py", path], root) == [tool.FULL], path


def test_the_macos_suite_comes_with_the_tests_it_has_a_mac_side_of(tmp_path):
    root = _repo(tmp_path)
    for rel, text in {"tests/macos/__init__.py": "", "tests/macos/mac.py": "",
                      "tests/macos/conftest.py": 'LEFT = {"tests/test_pages.py::test_x"}\n',
                      "tests/macos/test_mac_songs.py": "from .. import test_songs\n"}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    # a Mac version of a test listed, or a test the Mac leaves out: the whole macOS folder
    assert tool.affected(["tests/test_songs.py"], root) == ["tests/macos", "tests/test_songs.py"]
    assert tool.affected(["src/nms_savecraft/gui/pages.py"], root) == [
        "tests/macos", "tests/test_pages.py"]
    # neither: not
    assert tool.affected(["tests/test_share.py"], root) == ["tests/test_share.py"]
    # a change in the macOS suite: the folder; its __init__.py: everything
    assert tool.affected(["tests/macos/mac.py"], root) == ["tests/macos"]
    assert tool.affected(["tests/macos/__init__.py"], root) == [tool.FULL]


def test_the_branch_s_diff_is_read_from_git(tmp_path):
    root = _repo(tmp_path / "repo")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                       cwd=root, check=True, capture_output=True)
    git("init", "-q", "-b", "history")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "wt")
    (root / "src/nms_savecraft/songs.py").write_text("X = 2\n", encoding="utf-8")
    git("commit", "-q", "-am", "change")
    assert tool.changed_files("history", root) == ["src/nms_savecraft/songs.py"]
    assert tool.affected(tool.changed_files("history", root), root) == [
        "tests/test_share.py", "tests/test_songs.py"]
