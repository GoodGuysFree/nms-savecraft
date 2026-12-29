"""Make a release of NMS Savecraft, in stages (RELEASING.md). Each stage runs alone; in order:

    python tools/release.py prep <version>        version, CHANGELOG.md from changes.d, notes
    python tools/release.py test                  the full, slow and e2e suites
    python tools/release.py fresh-kits ...        a fresh clone's suite while the kits build
                    (or: fresh ... and kits ... one after the other)

``prep`` writes the version into pyproject.toml, src/nms_savecraft/__init__.py and README.md's
status line, the release's part of CHANGELOG.md from the fragments in changes.d (at most seven
highlights), the app's copy of it (changelog.TEXT), deletes the fragments, and writes
dist/release-notes-<version>.md from docs/release-notes-draft.md and docs/known-issues.md.

``test`` runs the suites on the checked-out tree through tools/hidden_desktop.py (4 workers)
and records the tree tested (dist/release-<version>-tested.txt): ``kits`` builds only that tree.

``fresh`` clones the branch from this checkout and the core from ../NMSVault at its tag into a
temp folder with its own user folders, and runs the suite there without game data, as a new
contributor would. ``kits`` makes the release commit on main (the checked-out branch's tree,
main as its parent), builds the kits from it, copies the Windows kit to dist/official-dev,
checks the .sha256 files, and fills the checksums into the release notes. Nothing is pushed
or published: the commands for that are printed.

Test lock: with ``--lock <script>`` (or NMSSAVECRAFT_TEST_LOCK naming one), a stage that runs
tests or builds takes that lock first (``acquire``/``wait``/``status``/``release`` with
``--who`` and ``--session``; exit 2 means queued) and releases it when done.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "GoodGuysFree/nms-savecraft"
MAX_HIGHLIGHTS = 7
MAX_HIGHLIGHT = 60                      # characters, "- " included
MAX_DETAIL = 450
KITS = ("windows.zip", "linux-x86_64.tar.gz", "macos-arm64.tar.gz")
#: the release notes' placeholders kits fills in, by kit
SUMS = {"windows.zip": "<zip sha256>", "linux-x86_64.tar.gz": "<linux sha256>",
        "macos-arm64.tar.gz": "<macos sha256>"}
WORKERS = "4"
#: The longest one test may take, in seconds: then its worker prints where every thread stands
#: and ends, and the test is reported as failed by name (one that never ended once held a
#: release for an hour).
TEST_LIMIT = 150
#: The first version whose updater takes update kits: one from an older version has no use.
FIRST_WITH_KITS = (0, 1, 2)
#: ... on macOS, whose updater came later (0.1.8): an update kit from an older Mac kit has no use.
FIRST_WITH_KITS_BY_KIT = {"macos-arm64.tar.gz": (0, 1, 8)}
#: The kits an update kit is made for.
UPDATED_KITS = ("windows.zip", "linux-x86_64.tar.gz", "macos-arm64.tar.gz")


class ReleaseError(Exception):
    """A stage cannot go on; the message says why and what to do."""


def say(text: str) -> None:
    print(text, flush=True)


def run(cmd: list, *, cwd: Path | None = None, env: dict | None = None, check: bool = True,
        capture: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, text=True, encoding="utf-8",
                          errors="replace", capture_output=capture)
    if check and done.returncode != 0:
        tail = ((done.stdout or "") + (done.stderr or "")).strip().splitlines()[-15:]
        raise ReleaseError(f"{' '.join(map(str, cmd[:4]))} ... failed ({done.returncode}):\n"
                           + "\n".join(tail))
    return done


def git(*args, root: Path = ROOT, check: bool = True) -> str:
    return run(["git", *args], cwd=root, check=check).stdout.strip()


# --- changes.d fragments ------------------------------------------------------------------

def _changelog_module():
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from nms_savecraft import changelog
    finally:
        sys.path.pop(0)
    return changelog


def fragment_problems(text: str) -> list[str]:
    """What is wrong with one fragment (changes.d/README.md): one highlight, one short line,
    with its detail under it, and nothing outside them."""
    changelog = _changelog_module()
    out = [f"a line that is neither a highlight nor its detail: {line.strip()[:50]}"
           for line in text.splitlines()
           if line.strip() and not line.startswith("- ") and not line[0].isspace()]
    release = changelog.releases("## next - soon\n\n" + text)[0]
    if len(release.highlights) != 1:
        return out + [f"{len(release.highlights)} highlights (one a fragment)"]
    (item,) = release.highlights
    if len(f"- {item.text}") > MAX_HIGHLIGHT:
        out.append(f"highlight longer than {MAX_HIGHLIGHT} characters: {item.text}")
    if not item.detail:
        out.append(f"no detail under: {item.text}")
    if any(len(p) > MAX_DETAIL for p in item.detail):
        out.append(f"a detail longer than {MAX_DETAIL} characters under: {item.text}")
    return out


def fragments(root: Path = ROOT) -> list[Path]:
    """The fragments, in the order the release lists them (by file name)."""
    return sorted(p for p in (root / "changes.d").glob("*.md") if p.name != "README.md")


def release_part(version: str, date: str, root: Path = ROOT) -> str:
    """The release's part of CHANGELOG.md, from the fragments; refused when one is wrong or
    there are more than MAX_HIGHLIGHTS."""
    found = fragments(root)
    if not found:
        raise ReleaseError("changes.d holds no fragment: nothing to release.")
    problems = [f"{p.name}: {why}" for p in found
                for why in fragment_problems(p.read_text(encoding="utf-8"))]
    if problems:
        raise ReleaseError("fix these fragments in changes.d:\n" + "\n".join(problems))
    if len(found) > MAX_HIGHLIGHTS:
        raise ReleaseError(
            f"changes.d holds {len(found)} highlights; a release shows at most "
            f"{MAX_HIGHLIGHTS}. Merge fragments (one highlight with several detail bullets "
            "under it), delete the merged ones, and run prep again.")
    body = "\n".join(p.read_text(encoding="utf-8").strip("\n") for p in found)
    return f"## {version} - {date}\n\n{body}\n"


# --- prep -----------------------------------------------------------------------------------

def _sub_once(pattern: str, repl: str, text: str, what: str) -> str:
    new, n = re.subn(pattern, repl, text, count=1, flags=re.MULTILINE)
    if n != 1:
        raise ReleaseError(f"{what}: not found")
    return new


def set_version(version: str, root: Path = ROOT) -> None:
    for rel, pattern, repl in (
            ("pyproject.toml", r'^version\s*=\s*"[^"]*"', f'version = "{version}"'),
            ("src/nms_savecraft/__init__.py", r'^__version__\s*=\s*"[^"]*"',
             f'__version__ = "{version}"'),
            ("README.md", r"^\d+\.\d+\.\d+(\S*) is the current release",
             f"{version} is the current release")):
        path = root / rel
        path.write_text(_sub_once(pattern, repl, path.read_text(encoding="utf-8"),
                                  f"the version in {rel}"), encoding="utf-8")


def released_text(changelog_md: str) -> str:
    """CHANGELOG.md from its first version heading on (what changelog.TEXT holds)."""
    start = re.search(r"^## \d", changelog_md, re.MULTILINE)
    if not start:
        raise ReleaseError("CHANGELOG.md has no release")
    return changelog_md[start.start():]


def write_changelog(part: str, root: Path = ROOT) -> None:
    path = root / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8")
    if re.search(r"^## Unreleased", text, re.MULTILINE):
        raise ReleaseError("CHANGELOG.md has an '## Unreleased' part: move it into fragments "
                           "in changes.d first.")
    start = re.search(r"^## ", text, re.MULTILINE)
    at = start.start() if start else len(text)
    text = text[:at] + part + "\n" + text[at:]
    path.write_text(text, encoding="utf-8")
    code = root / "src" / "nms_savecraft" / "changelog.py"
    source = code.read_text(encoding="utf-8")
    m = re.search(r'^TEXT = """\\\n.*?^"""\n', source, re.MULTILINE | re.DOTALL)
    if not m:
        raise ReleaseError("changelog.py holds no TEXT = \"\"\"\\ ... \"\"\"")
    body = released_text(text).replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    if not body.endswith("\n"):
        body += "\n"
    source = source[:m.start()] + 'TEXT = """\\\n' + body + '"""\n' + source[m.end():]
    code.write_text(source, encoding="utf-8")
    import ast                                              # the copy reads back word for word
    held = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "TEXT")
    if held != released_text(text):
        raise ReleaseError("changelog.TEXT does not read back as CHANGELOG.md")


def known_issue_lines(text: str) -> list[str]:
    """The bold first sentence of each issue in docs/known-issues.md, as one bullet each."""
    return [f"- {' '.join(m.group(1).split())}"
            for m in re.finditer(r"^- \*\*(.+?)\*\*", text, re.MULTILINE | re.DOTALL)]


def release_notes(version: str, part: str, root: Path = ROOT) -> str:
    """The notes from the draft: this release's highlights as What's new, the draft's own
    sections from Install on (its version replaced), and the known issues (the draft's list
    when it has one, else each issue's first sentence from docs/known-issues.md)."""
    draft = (root / "docs" / "release-notes-draft.md").read_text(encoding="utf-8")
    m = re.search(r"^# NMS Savecraft (\S+?):?\s", draft, re.MULTILINE)
    if not m:
        raise ReleaseError("docs/release-notes-draft.md: no '# NMS Savecraft <version>' title")
    old = m.group(1)
    rest = draft[draft.index("## Install"):] if "## Install" in draft else ""
    rest = rest.replace(f"NMSSavecraft-{old}", f"NMSSavecraft-{version}")
    if "## Known issues" not in rest:
        issues = known_issue_lines((root / "docs" / "known-issues.md").read_text(encoding="utf-8"))
        rest = rest.rstrip("\n") + "\n\n## Known issues\n\n" + "\n".join(issues) + "\n"
    news = part.split("\n", 2)[2].strip("\n")
    return (f"# NMS Savecraft {version}\n\n<intro: what this release is, in a line or two>\n\n"
            f"## What's new\n\n{news}\n\n{rest}")


def prep(version: str, *, date: str | None = None, root: Path = ROOT) -> Path:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError(f"{version!r} is no version (x.y.z)")
    date = date or _dt.date.today().isoformat()
    part = release_part(version, date, root)
    set_version(version, root)
    write_changelog(part, root)
    for p in fragments(root):
        p.unlink()
    notes = root / "dist" / f"release-notes-{version}.md"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text(release_notes(version, part, root), encoding="utf-8")
    issues = known_issue_lines((root / "docs" / "known-issues.md").read_text(encoding="utf-8"))
    say(f"prep {version}: version, CHANGELOG.md (highlights: {part.count(chr(10) + '- ')}), "
        f"changelog.TEXT, fragments deleted; notes: {notes}")
    say(f"  check the notes: the intro, and the Known issues against docs/known-issues.md "
        f"({len(issues)} issues there). Then commit.")
    return notes


# --- the test lock ----------------------------------------------------------------------------

class Lock:
    """The workspace test lock, when a lock script is given (else no lock)."""

    def __init__(self, script: str | None, who: str | None, session: str | None,
                 kind: str, purpose: str, minutes: int):
        self.script = script
        self.ident = ["--who", who or "", "--session", session or ""]
        self.args = [*self.ident, "--kind", kind, "--purpose", purpose, "--minutes",
                     str(minutes)]
        self.who = who
        if script and not (who and session):
            raise ReleaseError("the test lock needs --who and --session")

    def _call(self, *args) -> subprocess.CompletedProcess:
        return run([sys.executable, self.script, *args], check=False)

    def __enter__(self):
        if not self.script:
            say("no test lock given (--lock or NMSSAVECRAFT_TEST_LOCK): running without one")
            return self
        rc = self._call("acquire", *self.args).returncode
        while rc == 2:
            say("test lock busy: queued, waiting")
            rc = self._call("wait", *self.args).returncode
        if rc != 0:
            raise ReleaseError(f"the test lock was not taken (exit {rc})")
        status = self._call("status").stdout
        if f"HELD by {self.who}" not in status:      # wait can time out and still exit 0
            self._call("release", *self.ident)
            raise ReleaseError("the test lock says another holds it:\n" + status)
        say(f"test lock held by {self.who}")
        return self

    def __exit__(self, *exc):
        if not self.script:
            return False
        done = self._call("release", *self.ident)
        if done.returncode == 3:
            say("the test lock was NOT released: the shared state changed while it was held.\n"
                + done.stdout + "\nrelease it with --restore (or --accept \"why\").")
        elif done.returncode != 0:
            say(f"test lock release exit {done.returncode}: {done.stdout}{done.stderr}")
        else:
            say("test lock released")
        return False


def lock_from(args, kind: str, purpose: str, minutes: int) -> Lock:
    return Lock(args.lock or os.environ.get("NMSSAVECRAFT_TEST_LOCK"), args.who, args.session,
                kind, purpose, minutes)


# --- test ---------------------------------------------------------------------------------------

def junit_summary(path: Path) -> tuple[int, int, int, list[str]]:
    """(total, failed, skipped, the failing tests' names) of a junit XML."""
    total = failed = skipped = 0
    bad: list[str] = []
    for tc in ET.parse(path).getroot().iter("testcase"):
        total += 1
        if tc.find("skipped") is not None:
            skipped += 1
        if tc.find("failure") is not None or tc.find("error") is not None:
            failed += 1
            bad.append(f"{tc.get('classname')}::{tc.get('name')}")
    return total, failed, skipped, bad


def test_env(gamedata: str | None) -> dict:
    env = dict(os.environ)
    env.pop("NMS_SAVECRAFT_GAMEDATA", None)          # the app's: never while testing
    env.pop("VIRTUAL_ENV", None)
    if gamedata:
        env["NMS_SAVECRAFT_TEST_GAMEDATA"] = gamedata
    else:
        env.pop("NMS_SAVECRAFT_TEST_GAMEDATA", None)
    env["PYTHONUTF8"] = "1"
    return env


def venv_python(root: Path) -> Path:
    win = root / ".venv" / "Scripts" / "python.exe"
    return win if win.exists() else root / ".venv" / "bin" / "python"


def pytest_run(root: Path, name: str, extra: list[str], env: dict, out: Path) -> tuple:
    """One suite through the hidden desktop; its junit summary."""
    py = venv_python(root)
    xml = out / f"{name}.xml"
    log = out / f"{name}.log"
    cmd = [py, root / "tools" / "hidden_desktop.py", py, "-m", "pytest", "-n", WORKERS,
           "-p", "no:cacheprovider", "-q", f"--junitxml={xml}",
           "-o", f"faulthandler_timeout={TEST_LIMIT}",
           "-o", "faulthandler_exit_on_timeout=true", *extra]
    xml.unlink(missing_ok=True)         # never an earlier run's results
    started = _dt.datetime.now()
    with open(log, "w", encoding="utf-8") as fh:
        rc = subprocess.run([str(c) for c in cmd], cwd=root, env=env, stdout=fh,
                            stderr=subprocess.STDOUT).returncode
    secs = (_dt.datetime.now() - started).total_seconds()
    if not xml.exists():
        raise ReleaseError(f"{name}: pytest wrote no results (exit {rc}); see {log}")
    total, failed, skipped, bad = junit_summary(xml)
    say(f"{name}: {total} tests, {failed} failed, {skipped} skipped, {secs / 60:.1f} min"
        + (f" (exit {rc})" if rc and not failed else ""))
    for b in bad[:20]:
        say(f"  FAIL {b}")
    return rc, total, failed, skipped


def tree_of(rev: str = "HEAD", root: Path = ROOT) -> str:
    return git("rev-parse", f"{rev}^{{tree}}", root=root)


def clean(root: Path = ROOT) -> bool:
    return git("status", "--porcelain", "--untracked-files=no", root=root) == ""


def version_of(root: Path = ROOT) -> str:
    m = re.search(r'^version\s*=\s*"([^"]+)"',
                  (root / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE)
    if not m:
        raise ReleaseError("pyproject.toml names no version")
    return m.group(1)


def tested_file(version: str, root: Path = ROOT) -> Path:
    return root / "dist" / f"release-{version}-tested.txt"


def stage_test(args, root: Path = ROOT) -> int:
    if not clean(root):
        raise ReleaseError("uncommitted changes: commit them first (the kits are built from "
                           "the tree tested)")
    gamedata = args.gamedata or os.environ.get("NMS_SAVECRAFT_TEST_GAMEDATA")
    if not gamedata:
        raise ReleaseError("no game data: --gamedata or NMS_SAVECRAFT_TEST_GAMEDATA (the slow "
                           "tests need it)")
    if not os.environ.get("NMSSAVECRAFT_TEST_PROTECT"):
        say("note: NMSSAVECRAFT_TEST_PROTECT names no backup folders")
    version, tree = version_of(root), tree_of("HEAD", root)
    out = root / "dist" / "release-tests"
    out.mkdir(parents=True, exist_ok=True)
    env = test_env(gamedata)
    with lock_from(args, "suite", f"release {version}: full, slow and e2e", 50):
        full = pytest_run(root, "full", [], env, out)
        slow = pytest_run(root, "slow", ["-m", "slow"], env, out)
        # the real window driven as a person would (tests/e2e), made-up saves only
        made_up = {k: v for k, v in env.items()
                   if k not in ("NMSSAVECRAFT_E2E_SAVES", "NMSSAVECRAFT_E2E_APP",
                                "NMSSAVECRAFT_E2E_SHOW")}
        e2e = pytest_run(root, "e2e", ["-m", "e2e", "tests/e2e"], made_up, out)
    if full[0] or slow[0] or e2e[0]:
        say("NOT passed: fix, commit, and run test again")
        return 1
    if tree != tree_of("HEAD", root) or not clean(root):
        raise ReleaseError("the tree changed while the tests ran: run test again")
    tested_file(version, root).write_text(
        f"{tree}\nfull {full[1]} tests, {full[3]} skipped; slow {slow[1]} tests, "
        f"{slow[3]} skipped; e2e {e2e[1]} tests, {e2e[3]} skipped\n", encoding="utf-8")
    say(f"passed on tree {tree[:12]} (recorded in {tested_file(version, root).name})")
    return 0


# --- fresh ---------------------------------------------------------------------------------------

def remove_tree(where: Path) -> None:
    """``shutil.rmtree`` that also removes read-only files, as git leaves some in a clone's
    .git (``objects/info/commit-graphs``): without it the fresh stage stopped on the last
    run's clone with a PermissionError."""
    import stat

    def again(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    if sys.version_info >= (3, 12):
        shutil.rmtree(where, onexc=again)
    else:                                   # pragma: no cover - 3.11 and older
        shutil.rmtree(where, onerror=again)


def stage_fresh(args, root: Path = ROOT, *, locked: bool = True) -> int:
    # beside this checkout, not in the temp folder: the suite's write guard lets a test write
    # anywhere under the temp folder, so user folders made there cannot be guarded (its own
    # tests of that guard fail)
    where = Path(args.where or root.parent / f"{root.name}-fresh")
    if where.exists() and any(where.iterdir()):
        remove_tree(where)
    where.mkdir(parents=True, exist_ok=True)
    vault_repo = Path(args.vault_repo or root.parent / "NMSVault")
    if not git("rev-parse", "-q", "--verify", f"refs/tags/{args.core_tag}", root=vault_repo,
               check=False):
        # a tag made on GitHub (the core's release) is not in the checkout until fetched
        say(f"fetching the core's tag {args.core_tag} into {vault_repo}")
        git("fetch", "-q", "--no-tags", "origin", "tag", args.core_tag, root=vault_repo)
    clone, core = where / "NMSSavecraft", where / "NMSVault"
    branch = args.branch or git("rev-parse", "--abbrev-ref", "HEAD", root=root)
    run(["git", "clone", "-q", "--branch", branch, root, clone])
    run(["git", "clone", "-q", "--branch", args.core_tag, vault_repo, core])
    say(f"fresh: {branch} {git('rev-parse', '--short', 'HEAD', root=clone)}, core "
        f"{args.core_tag} {git('rev-parse', '--short', 'HEAD', root=core)}, in {where}")
    sync_env = dict(os.environ)
    sync_env.pop("VIRTUAL_ENV", None)
    run(["uv", "sync", "-q", "--extra", "dev"], cwd=clone, env=sync_env)   # the global uv cache
    home = where / "home"
    env = test_env(None)
    env.update(USERPROFILE=str(home), HOME=str(home),
               LOCALAPPDATA=str(home / "AppData" / "Local"),
               APPDATA=str(home / "AppData" / "Roaming"),
               XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local/share"),
               XDG_CACHE_HOME=str(home / ".cache"))
    for d in ("AppData/Local", "AppData/Roaming"):
        (home / d).mkdir(parents=True, exist_ok=True)
    out = root / "dist" / "release-tests"
    out.mkdir(parents=True, exist_ok=True)

    def go():
        return pytest_run(clone, "fresh", [], env, out)
    if locked:
        with lock_from(args, "suite", "release: fresh clone", 25):
            rc = go()[0]
    else:
        rc = go()[0]
    say("fresh clone: " + ("passed" if rc == 0 else "NOT passed"))
    return 1 if rc else 0


# --- kits ------------------------------------------------------------------------------------

def highlights_of(version: str, root: Path = ROOT) -> list[str]:
    changelog = _changelog_module()
    text = released_text((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    for release in changelog.releases(text):
        if release.version == version:
            return [h.text for h in release.highlights]
    raise ReleaseError(f"CHANGELOG.md has no {version}")


def main_commit(version: str, root: Path = ROOT, *, source: str = "HEAD",
                main: str = "main", co_authors: tuple[str, ...] = ()) -> str:
    """The release commit: ``source``'s tree (the development branch checked out) with ``main``
    as its only parent (main's log is the releases only), its message the release's
    highlights, the author from git config, and a ``Co-authored-by:`` trailer for each of
    ``co_authors`` ("Name <email>": a contributor whose commits on the development branch never
    reach GitHub is credited there). ``main`` is moved to it; one there already with that tree
    is kept."""
    tree = tree_of(source, root)
    if tree_of(main, root) == tree:
        say(f"{main} already holds this tree: {git('rev-parse', '--short', main, root=root)}")
        return git("rev-parse", main, root=root)
    message = f"NMS Savecraft {version}\n\n" + "\n".join(
        f"- {h}" for h in highlights_of(version, root)) + "\n"
    for who in co_authors:
        if not re.fullmatch(r"[^<>\n]+ <[^<>\s@]+@[^<>\s]+>", who):
            raise ReleaseError(f"--co-author wants 'Name <email>', not {who!r}")
    if co_authors:
        message += "\n" + "".join(f"Co-authored-by: {who}\n" for who in co_authors)
    done =subprocess.run(["git", "commit-tree", tree, "-p", main, "-F", "-"], cwd=root,
                          input=message, text=True, encoding="utf-8", capture_output=True)
    if done.returncode != 0:
        raise ReleaseError("git commit-tree failed: " + done.stderr.strip())
    commit = done.stdout.strip()
    git("update-ref", f"refs/heads/{main}", commit, git("rev-parse", main, root=root), root=root)
    say(f"{main} -> {commit[:12]}: NMS Savecraft {version}")
    return commit


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_sums(dist: Path, version: str) -> dict[str, str]:
    """Each kit's SHA-256, checked against its .sha256 file (``sha256sum -c``)."""
    out = {}
    for kit in KITS:
        path = dist / f"NMSSavecraft-{version}-{kit}"
        sums = path.with_name(path.name + ".sha256")
        if not path.is_file() or not sums.is_file():
            raise ReleaseError(f"missing: {path.name} or its .sha256")
        want, _, name = sums.read_text(encoding="utf-8").strip().partition("  ")
        got = sha256_of(path)
        if name.lstrip("*") != path.name or want.lower() != got:
            raise ReleaseError(f"{sums.name} does not match {path.name}")
        out[kit] = got
    return out


def fill_notes(notes: Path, sums: dict[str, str], core_wheel: Path) -> list[str]:
    """Put the checksums and the core's version into the notes; the placeholders left."""
    text = notes.read_text(encoding="utf-8")
    for kit, mark in SUMS.items():
        text = text.replace(mark, sums[kit])
    m = re.match(r"nms_save_vault_core-([^-]+)-", core_wheel.name)
    text = text.replace("<core version>", m.group(1) if m else core_wheel.name)
    text = text.replace("<core wheel sha256>", sha256_of(core_wheel))
    notes.write_text(text, encoding="utf-8")
    return sorted(set(re.findall(r"<[a-z][^<>\n]{0,60}>", text)))


def build_kits(version: str, commit: str, args, root: Path = ROOT) -> None:
    """The kits of ``commit``, built in a worktree beside this checkout (so ../NMSVault is
    found), into this checkout's dist/."""
    dist = root / "dist"
    wt = root.parent / f"{root.name}-release-{version}"
    if wt.exists():
        git("worktree", "remove", "--force", wt, root=root, check=False)
        shutil.rmtree(wt, ignore_errors=True)
    git("worktree", "add", "--detach", wt, commit, root=root)
    try:
        cache = root / "build" / "runtime-cache"
        if cache.is_dir():                          # downloaded once, checked by SHA-256
            shutil.copytree(cache, wt / "build" / "runtime-cache")
        logs = dist / "release-tests"
        logs.mkdir(parents=True, exist_ok=True)
        ps = ["pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        steps = [
            ("windows kit", [*ps, wt / "packaging" / "build_portable.ps1",
                             "-GameData", args.gamedata, "-CoreWheel", args.core_wheel]),
            ("windows zip", [*ps, wt / "packaging" / "make_release_zip.ps1"]),
            ("posix kits", [venv_python(root), wt / "packaging" / "build_posix_kit.py", "all"]),
        ]
        for name, cmd in steps:
            with open(logs / f"build-{name.replace(' ', '-')}.log", "w", encoding="utf-8") as fh:
                rc = subprocess.run([str(c) for c in cmd], cwd=wt, stdout=fh,
                                    stderr=subprocess.STDOUT).returncode
            if rc:
                raise ReleaseError(f"{name} failed ({rc}); see {fh.name}")
            say(f"built: {name}")
        for f in (wt / "dist").glob(f"NMSSavecraft-{version}-*"):
            shutil.copy2(f, dist / f.name)
        kit = dist / "NMSSavecraft"
        if kit.exists():
            shutil.rmtree(kit)
        shutil.copytree(wt / "dist" / "NMSSavecraft", kit)
        # official-dev is the same build: its BUILD-INFO differs only by the minute it was made
        dev = dist / "official-dev" / "NMSSavecraft"
        if dev.exists():
            shutil.rmtree(dev)
        shutil.copytree(kit, dev)
        say("copied: dist/NMSSavecraft and dist/official-dev/NMSSavecraft")
    finally:
        git("worktree", "remove", "--force", wt, root=root, check=False)


def version_before(version: str, root: Path = ROOT) -> str | None:
    """The release before ``version`` in CHANGELOG.md."""
    text = released_text((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    versions = [r.version for r in _changelog_module().releases(text)]
    at = versions.index(version) + 1 if version in versions else len(versions)
    return versions[at] if at < len(versions) else None


def update_kits(version: str, root: Path = ROOT) -> list[Path]:
    """The small updates from the release before, for Windows, Linux and macOS."""
    made = [update_kit(version, root, kit) for kit in UPDATED_KITS]
    return [path for path in made if path is not None]


def update_kit(version: str, root: Path = ROOT, kit: str = "windows.zip") -> Path | None:
    """The small update from the release before (packaging/build_update_kit.py), from the two
    kits in dist; none when that release's updater cannot use one, or it is so big that
    no updater would. No kit of the release before is an error: without its update kit, every
    user of an older version downloads the whole kit."""
    old = version_before(version, root)
    if old is None or tuple(map(int, old.split("."))) < FIRST_WITH_KITS_BY_KIT.get(
            kit, FIRST_WITH_KITS):
        say(f"no update kit: {old or 'nothing'} before {version} cannot use one")
        return None
    dist = root / "dist"
    zips = [dist / f"NMSSavecraft-{v}-{kit}" for v in (old, version)]
    for path in zips:
        if not path.is_file() or not path.with_name(path.name + ".sha256").is_file():
            raise ReleaseError(f"no {path.name} and .sha256 in dist: the update kit is made from "
                               "the two releases' kits (download it from its GitHub release)")
    sys.path[:0] = [str(ROOT / "packaging"), str(ROOT / "src")]
    try:
        import build_update_kit
        from nms_savecraft import smallupdate
    finally:
        del sys.path[:2]
    try:
        out = build_update_kit.make(*zips, dist)
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"the update kit was not made: {exc}") from exc
    size = out.stat().st_size
    if size > smallupdate.MAX_TOTAL:
        out.unlink()
        out.with_name(out.name + ".sha256").unlink()
        say(f"no update kit: {size / 1_048_576:.0f} MB, more than an update may download in kits")
        return None
    say(f"update kit: {out.name}, {size / 1_048_576:.2f} MB")
    return out


def publish_commands(version: str, kits: list[Path] = ()) -> str:
    files = " ".join(f"dist/NMSSavecraft-{version}-{k} dist/NMSSavecraft-{version}-{k}.sha256"
                     for k in KITS)
    for kit in kits:
        files += f" dist/{kit.name} dist/{kit.name}.sha256"
    tag = f"v{version}"
    return "\n".join([
        "Publish (the maintainer's go; the NMS Save Vault release first):",
        "  git push origin main",
        f"  git tag {tag} main && git push origin {tag}",
        f"  gh release create {tag} -R {REPO} --verify-tag --draft "
        f"--title \"NMS Savecraft {version}\" --notes-file dist/release-notes-{version}.md",
        f"  gh release upload {tag} -R {REPO} {files}",
        f"  gh release view {tag} -R {REPO} --json assets --jq "
        "'.assets[] | .name + \"  \" + .digest'      # each digest = its .sha256",
        f"  gh release edit {tag} -R {REPO} --draft=false --latest",
        "The Windows zip must be the only .zip in the release (the update check takes the first).",
    ])


def stage_kits(args, root: Path = ROOT, *, locked: bool = True) -> int:
    version = version_of(root)
    if not clean(root):
        raise ReleaseError("uncommitted changes: commit them first")
    recorded = tested_file(version, root)
    tested = recorded.read_text(encoding="utf-8").split()[0] if recorded.exists() else ""
    if tested != tree_of("HEAD", root):
        raise ReleaseError(f"this tree was not tested for {version}: run `test` first (no "
                           "full run is needed again when the tree is the one tested)")
    say(f"the tree tested ({tested[:12]}): no further full run needed")
    core_wheel = Path(args.core_wheel)
    if not core_wheel.is_file():
        raise ReleaseError(f"no core wheel at {core_wheel}")
    commit = main_commit(version, root, co_authors=tuple(getattr(args, "co_author", None) or ()))

    def go():
        build_kits(version, commit, args, root)
    if locked:
        with lock_from(args, "build", f"release {version}: kits", 30):
            go()
    else:
        go()
    sums = check_sums(root / "dist", version)
    say("sha256 checked: " + ", ".join(f"{k} {v[:12]}" for k, v in sums.items()))
    notes = root / "dist" / f"release-notes-{version}.md"
    if notes.exists():
        left = fill_notes(notes, sums, core_wheel)
        say(f"notes filled: {notes}" + (f"; still to write: {', '.join(left)}" if left else ""))
    else:
        say(f"no {notes.name} (from prep): write it, with the checksums above")
    say(publish_commands(version, update_kits(version, root)))
    return 0


def stage_fresh_kits(args, root: Path = ROOT) -> int:
    """The fresh clone's suite while the kits build, under one hold of the lock (a build uses
    no window, so the two do not meet)."""
    results: dict[str, object] = {}

    def fresh():
        try:
            results["fresh"] = stage_fresh(args, root, locked=False)
        except ReleaseError as exc:
            results["fresh"] = exc
    with lock_from(args, "suite", "release: fresh clone and kits", 40):
        t = threading.Thread(target=fresh)
        t.start()
        try:
            results["kits"] = stage_kits(args, root, locked=False)
        except ReleaseError as exc:
            results["kits"] = exc
        t.join()
    failed = [f"{k}: {v}" for k, v in results.items() if v != 0]
    for f in failed:
        say(f"NOT passed: {f}")
    return 1 if failed else 0


# --- the command line ----------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="stage", required=True)
    p = sub.add_parser("prep", help="version, changelog and notes")
    p.add_argument("version")
    p.add_argument("--date", help="the release date (default today)")

    def lock_args(p):
        p.add_argument("--lock", help="the test lock script (default NMSSAVECRAFT_TEST_LOCK)")
        p.add_argument("--who")
        p.add_argument("--session")

    def fresh_args(p):
        p.add_argument("--branch", help="the branch to clone (default the one checked out)")
        p.add_argument("--core-tag", required=True, help="the core's tag in ../NMSVault")
        p.add_argument("--vault-repo", help="the NMS Save Vault checkout (default ../NMSVault)")
        p.add_argument("--where", help="the folder for the clones (default <checkout>-fresh beside "
                                            "this one; emptied first)")

    def kit_args(p):
        p.add_argument("--core-wheel", required=True)
        p.add_argument("--co-author", action="append", default=[],
                       help="'Name <email>' credited on the release commit (repeatable)")
        p.add_argument("--gamedata", default=os.environ.get("NMS_SAVECRAFT_TEST_GAMEDATA"),
                       required=not os.environ.get("NMS_SAVECRAFT_TEST_GAMEDATA"))
    p = sub.add_parser("test", help="full and slow suites on this tree")
    p.add_argument("--gamedata")
    lock_args(p)
    p = sub.add_parser("fresh", help="the suite in a fresh clone")
    fresh_args(p)
    lock_args(p)
    p = sub.add_parser("kits", help="the main commit, the kits, the checksums")
    kit_args(p)
    lock_args(p)
    p = sub.add_parser("fresh-kits", help="fresh and kits at once, under one lock hold")
    fresh_args(p)
    kit_args(p)
    lock_args(p)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.stage == "prep":
            prep(args.version, date=args.date)
            return 0
        return {"test": stage_test, "fresh": stage_fresh, "kits": stage_kits,
                "fresh-kits": stage_fresh_kits}[args.stage](args)
    except ReleaseError as exc:
        say(f"release {args.stage}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
