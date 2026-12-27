"""tools/release.py, the release in stages (RELEASING.md): prep's version, changelog and notes
from changes.d, the test lock's turn, the release commit on main, the checksums. Made-up repos
in temp folders; nothing here builds a kit, runs a suite or touches dist/ or GitHub."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _tool():
    spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = _tool()

FRAGMENT = "- {title}\n  - What it does,\n    in detail.\n"


def _fake_repo(root: Path, fragments: dict[str, str] | None = None) -> Path:
    """The files prep reads and writes: a copy of this repo's, at version 0.1.1."""
    (root / "src" / "nms_savecraft").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "changes.d").mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0.1.1"\n',
                                         encoding="utf-8")
    (root / "src" / "nms_savecraft" / "__init__.py").write_text(
        '"""x"""\n__version__ = "0.1.1"\n', encoding="utf-8")
    (root / "README.md").write_text("# X\n\n## Status\n\n0.1.1 is the current release, for "
                                    "No Man's Sky 7.16.\n", encoding="utf-8")
    for rel in ("CHANGELOG.md", "src/nms_savecraft/changelog.py",
                "docs/release-notes-draft.md", "docs/known-issues.md", "changes.d/README.md"):
        (root / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    for name, title in (fragments if fragments is not None else
                        {"a-first.md": "First thing.", "b-second.md": "Second thing."}).items():
        (root / "changes.d" / name).write_text(FRAGMENT.format(title=title), encoding="utf-8")
    return root


def test_prep_writes_the_version_the_changelog_and_the_notes(tmp_path):
    root = _fake_repo(tmp_path)
    old_changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = release.prep("0.2.0", date="2030-01-02", root=root)
    assert 'version = "0.2.0"' in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "0.2.0"' in (
        root / "src/nms_savecraft/__init__.py").read_text(encoding="utf-8")
    assert "0.2.0 is the current release, for No Man's Sky 7.16." in (
        root / "README.md").read_text(encoding="utf-8")
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.2.0 - 2030-01-02\n\n- First thing.\n  - What it does,\n    in detail.\n" \
           "- Second thing.\n" in text
    assert text.index("## 0.2.0") < text.index("## 0.1.1")
    assert text.replace(release.released_text(text), "") == old_changelog.replace(
        release.released_text(old_changelog), "")          # the intro untouched
    # the app's copy is the changelog word for word, and reads as two releases' highlights
    import ast
    source = (root / "src/nms_savecraft/changelog.py").read_text(encoding="utf-8")
    copy = next(ast.literal_eval(n.value) for n in ast.parse(source).body
                if isinstance(n, ast.Assign) and n.targets[0].id == "TEXT")
    assert copy == release.released_text(text)
    from nms_savecraft import changelog
    newest = changelog.releases(copy)[0]
    assert (newest.version, [h.text for h in newest.highlights]) == (
        "0.2.0", ["First thing.", "Second thing."])
    assert [p.name for p in (root / "changes.d").iterdir()] == ["README.md"]
    shown = notes.read_text(encoding="utf-8")
    assert notes == root / "dist" / "release-notes-0.2.0.md"
    assert shown.startswith("# NMS Savecraft 0.2.0\n")
    assert "## What's new\n\n- First thing." in shown
    assert "NMSSavecraft-0.2.0-windows.zip" in shown and "NMSSavecraft-0.1.0" not in shown
    for mark in (*release.SUMS.values(), "<core wheel sha256>"):
        assert mark in shown
    assert "## Known issues" in shown


def test_prep_takes_at_most_seven_highlights(tmp_path):
    root = _fake_repo(tmp_path, {f"{n}.md": f"Thing {n}." for n in range(8)})
    with pytest.raises(release.ReleaseError, match="8 highlights.*at most 7.*Merge"):
        release.prep("0.2.0", root=root)
    assert 'version = "0.1.1"' in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert len(list((root / "changes.d").glob("*.md"))) == 9     # nothing changed


def test_prep_names_a_wrong_fragment_and_refuses_an_unreleased_part(tmp_path):
    root = _fake_repo(tmp_path / "a")
    (root / "changes.d" / "long.md").write_text("- " + "x" * 70 + "\n  d\n", encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="long.md: highlight longer than 60"):
        release.prep("0.2.0", root=root)
    root = _fake_repo(tmp_path / "b")
    path = root / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("## 0.1.1", "## Unreleased\n\n- X.\n  y\n\n## 0.1.1", 1),
                    encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="Unreleased"):
        release.prep("0.2.0", root=root)
    with pytest.raises(release.ReleaseError, match="no fragment"):
        release.release_part("0.2.0", "2030-01-02", _fake_repo(tmp_path / "c", {}))


# --- the test lock ---------------------------------------------------------------------------

LOCK = '''import json, sys
from pathlib import Path
here = Path(__file__).parent
calls = here / "calls.txt"
with open(calls, "a", encoding="utf-8") as fh:
    fh.write(sys.argv[1] + "\\n")
plan = json.loads((here / "plan.json").read_text(encoding="utf-8"))
step = plan[sys.argv[1]]
answer = step.pop(0) if len(step) > 1 else step[0]
(here / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
print(answer[1])
sys.exit(answer[0])
'''


def _lock(tmp_path, plan: dict) -> tuple[object, Path]:
    import json
    script = tmp_path / "lock.py"
    script.write_text(LOCK, encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return release.Lock(str(script), "Me@here", "s1", "suite", "p", 5), tmp_path / "calls.txt"


def test_the_lock_is_waited_for_checked_and_released(tmp_path):
    lock, calls = _lock(tmp_path, {"acquire": [[2, "queued"]], "wait": [[2, ""], [0, ""]],
                                   "status": [[0, "HELD by Me@here [session s1]"]],
                                   "release": [[0, "released"]]})
    ran = []
    with lock:
        ran.append(calls.read_text(encoding="utf-8").split())
    assert ran == [["acquire", "wait", "wait", "status"]]
    assert calls.read_text(encoding="utf-8").split()[-1] == "release"


def test_a_lock_another_holds_is_never_run_under(tmp_path):
    lock, calls = _lock(tmp_path, {"acquire": [[0, ""]],
                                   "status": [[0, "HELD by Other@there [session x]"]],
                                   "release": [[4, "not the holder"]]})
    with pytest.raises(release.ReleaseError, match="another holds it"):
        with lock:
            pytest.fail("ran without the lock")
    assert release.Lock(None, None, None, "suite", "p", 5).__enter__() is not None
    with pytest.raises(release.ReleaseError, match="--who and --session"):
        release.Lock(str(tmp_path / "lock.py"), None, None, "suite", "p", 5)


def test_the_lock_is_released_when_the_work_fails(tmp_path):
    lock, calls = _lock(tmp_path, {"acquire": [[0, ""]], "status": [[0, "HELD by Me@here"]],
                                   "release": [[0, ""]]})
    with pytest.raises(RuntimeError):
        with lock:
            raise RuntimeError("a suite crashed")
    assert calls.read_text(encoding="utf-8").split() == ["acquire", "status", "release"]


# --- the release commit, the checksums ------------------------------------------------------

def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Tester", "-c", "user.email=t@example.com",
                           *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


def _two_branches(root: Path) -> Path:
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.name", "Tester")
    _git(root, "config", "user.email", "t@example.com")
    (root / "a.txt").write_text("old\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "0.1.0")
    _git(root, "checkout", "-q", "--orphan", "history")
    (root / "a.txt").write_text("new\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text("# C\n\n## 0.2.0 - 2030-01-02\n\n- First thing.\n  d\n"
                                       "- Second thing.\n  d\n", encoding="utf-8")
    (root / "pyproject.toml").write_text('version = "0.2.0"\n', encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "work")
    return root


def test_the_release_commit_is_history_s_tree_on_main(tmp_path):
    root = _two_branches(tmp_path / "repo")
    old_main = _git(root, "rev-parse", "main")
    commit = release.main_commit("0.2.0", root)
    assert _git(root, "rev-parse", "main") == commit
    assert _git(root, "rev-parse", f"{commit}^{{tree}}") == _git(root, "rev-parse",
                                                                  "history^{tree}")
    assert _git(root, "rev-list", "--parents", "-n", "1", commit).split()[1:] == [old_main]
    message = _git(root, "log", "-1", "--format=%B", commit)
    assert message.splitlines()[0] == "NMS Savecraft 0.2.0"
    assert "- First thing." in message and "- Second thing." in message
    assert _git(root, "log", "-1", "--format=%an", commit) == "Tester"
    assert _git(root, "rev-parse", "--abbrev-ref", "HEAD") == "history"    # not checked out
    assert release.main_commit("0.2.0", root) == commit                    # again: the same


def test_a_contributor_is_credited_on_the_release_commit(tmp_path):
    root = _two_branches(tmp_path / "repo")
    commit = release.main_commit("0.2.0", root, co_authors=("Someone <1+someone@users.noreply.github.com>",))
    message = _git(root, "log", "-1", "--format=%B", commit)
    assert "Co-authored-by: Someone <1+someone@users.noreply.github.com>" in message.splitlines()
    with pytest.raises(release.ReleaseError, match="Name <email>"):
        release.main_commit("0.2.0", _two_branches(tmp_path / "other"), co_authors=("no email",))


def test_kits_build_only_the_tree_tested(tmp_path):
    root = _two_branches(tmp_path / "repo")
    args = type("A", (), {"core_wheel": str(tmp_path / "w.whl"), "lock": None, "who": None,
                          "session": None, "gamedata": "x"})()
    with pytest.raises(release.ReleaseError, match="not tested"):
        release.stage_kits(args, root)
    release.tested_file("0.2.0", root).parent.mkdir()
    release.tested_file("0.2.0", root).write_text("0" * 40 + "\n", encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="not tested"):
        release.stage_kits(args, root)
    release.tested_file("0.2.0", root).write_text(release.tree_of("HEAD", root) + "\n",
                                                  encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="no core wheel"):     # past the tree check
        release.stage_kits(args, root)
    assert _git(root, "log", "-1", "--format=%s", "main") == "0.1.0"     # main unchanged


def test_the_checksums_are_checked_and_go_into_the_notes(tmp_path):
    import hashlib
    sums = {}
    for kit in release.KITS:
        path = tmp_path / f"NMSSavecraft-0.2.0-{kit}"
        path.write_bytes(kit.encode())
        sums[kit] = hashlib.sha256(kit.encode()).hexdigest()
        (tmp_path / f"{path.name}.sha256").write_text(f"{sums[kit]}  {path.name}\n",
                                                      encoding="utf-8")
    assert release.check_sums(tmp_path, "0.2.0") == sums
    wheel = tmp_path / "nms_save_vault_core-0.7.3.1-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    notes = tmp_path / "notes.md"
    notes.write_text("<intro: x>\nzip `<zip sha256>` linux `<linux sha256>` mac "
                     "`<macos sha256>`\ncore `<core version>` `<core wheel sha256>`\n",
                     encoding="utf-8")
    left = release.fill_notes(notes, sums, wheel)
    text = notes.read_text(encoding="utf-8")
    assert sums["windows.zip"] in text and sums["macos-arm64.tar.gz"] in text
    assert "core `0.7.3.1`" in text and hashlib.sha256(b"wheel").hexdigest() in text
    assert left == ["<intro: x>"]
    (tmp_path / "NMSSavecraft-0.2.0-windows.zip").write_bytes(b"changed")
    with pytest.raises(release.ReleaseError, match="does not match"):
        release.check_sums(tmp_path, "0.2.0")


def test_publishing_stays_by_hand_through_a_draft():
    text = release.publish_commands("0.2.0")
    assert "--verify-tag --draft" in text and "--draft=false --latest" in text
    assert text.index("--draft ") < text.index("release upload") < text.index("--draft=false")
    assert "NMSSavecraft-0.2.0-windows.zip.sha256" in text


def test_a_junit_summary_counts_and_names_the_failures(tmp_path):
    xml = tmp_path / "r.xml"
    xml.write_text('<testsuites><testsuite><testcase classname="t.a" name="ok"/>'
                   '<testcase classname="t.a" name="bad"><failure message="x"/></testcase>'
                   '<testcase classname="t.b" name="skip"><skipped/></testcase>'
                   '</testsuite></testsuites>', encoding="utf-8")
    assert release.junit_summary(xml) == (3, 1, 1, ["t.a::bad"])


def test_tests_never_get_the_app_s_game_data(monkeypatch):
    monkeypatch.setenv("NMS_SAVECRAFT_GAMEDATA", "app")
    monkeypatch.setenv("NMS_SAVECRAFT_TEST_GAMEDATA", "old")
    env = release.test_env("tests")
    assert "NMS_SAVECRAFT_GAMEDATA" not in env and env["NMS_SAVECRAFT_TEST_GAMEDATA"] == "tests"
    assert "NMS_SAVECRAFT_TEST_GAMEDATA" not in release.test_env(None)


def test_the_command_line_names_every_stage():
    out = subprocess.run([sys.executable, ROOT / "tools" / "release.py", "--help"],
                         capture_output=True, text=True, encoding="utf-8").stdout
    for stage in ("prep", "test", "fresh", "kits", "fresh-kits"):
        assert stage in out


def test_a_known_issue_s_bold_first_sentence_is_its_line_in_the_notes():
    text = "# K\n\n- **One line.** More.\n- **Over\n  two lines.** More.\nNot one: **x**\n"
    assert release.known_issue_lines(text) == ["- One line.", "- Over two lines."]


def test_the_fresh_clone_of_a_last_run_goes_with_its_read_only_files(tmp_path):
    """The fresh stage stopped on a read-only file git leaves in a clone's .git."""
    import os
    import stat
    where = tmp_path / "fresh"
    (where / ".git" / "objects").mkdir(parents=True)
    locked = where / ".git" / "objects" / "commit-graph-chain"
    locked.write_text("x", encoding="utf-8")
    os.chmod(locked, stat.S_IREAD)
    release.remove_tree(where)
    assert not where.exists()
