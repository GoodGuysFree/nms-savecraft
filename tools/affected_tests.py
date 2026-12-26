"""Which test files a branch's change needs: the tests to run before a merge (the full suite runs
once after a batch of merges, and for a release).

    python tools/affected_tests.py [<base>]   # default: NMSSAVECRAFT_BASE_BRANCH, else main

reads ``git diff --name-only <base>...HEAD`` and prints one test file a line, or ``tests`` alone
when the change needs the full suite. So ``pytest $(python tools/affected_tests.py)`` works.
``--files a b ...`` takes the changed paths instead of git (for a check by hand).

A changed module of ``src/nms_savecraft`` maps to the tests that import or name it, and to the
tests of the modules that import it (one level). The macOS suite, ``tests/macos``, comes too
when a test file listed has a Mac version there or a test its conftest leaves out on a Mac
(collected on a Mac only, it is what makes that file pass there), and for any change in it. A changed test file maps to itself and the
tests that import it. A file named in a test (by its file name) maps to those tests; other
Markdown needs no test. The full suite: ``tests/conftest.py``, ``pyproject.toml``, ``uv.lock``,
``packaging/``, ``tools/``, any ``__init__.py``, and anything else it cannot map.
"""
from __future__ import annotations

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "nms_savecraft"
FULL = "tests"
FULL_FILES = {"tests/conftest.py", "pyproject.toml", "uv.lock", ".python-version"}
FULL_DIRS = ("packaging/", "tools/")
#: folders whose files a test reads by globbing, not by name
DIR_TESTS = {"changes.d/": "tests/test_changelog.py"}
#: The macOS suite: a folder, listed whole (tests/macos/conftest.py).
MACOS = "tests/macos"


def changed_files(base: str, root: Path = ROOT) -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", "--no-renames", f"{base}...HEAD"],
                         cwd=root, capture_output=True, text=True, encoding="utf-8",
                         check=True).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def module_of(path: str) -> str | None:
    """``src/nms_savecraft/gui/app.py`` -> ``nms_savecraft.gui.app``."""
    p = Path(path)
    if p.suffix != ".py" or p.parts[:2] != ("src", PACKAGE):
        return None
    parts = list(p.with_suffix("").parts[1:])
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _modules(root: Path) -> dict[str, Path]:
    src = root / "src"
    out = {}
    for f in (src / PACKAGE).rglob("*.py"):
        name = module_of(f.relative_to(root).as_posix())
        if name:
            out[name] = f
    return out


def imports_of(path: Path, known: set[str], package: str | None = None) -> set[str]:
    """The modules of ``known`` a file imports (``from x import y`` counts ``x.y`` when it is a
    module); ``package`` resolves relative imports."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level and package is not None:
                parent = package.split(".")
                parent = parent[:len(parent) - (node.level - 1)] if node.level > 1 else parent
                base = ".".join(parent + ([base] if base else []))
            elif node.level:
                continue
            found.add(base)
            for alias in node.names:
                found.add(f"{base}.{alias.name}")
    return found & known


def _test_files(root: Path) -> list[Path]:
    return sorted((root / "tests").glob("*.py"))


def _local_imports(path: Path) -> set[str]:
    """The tests/ helper modules a test file imports (``from .x import``, ``from . import x``)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            if node.module:
                out.add(node.module.split(".")[0])
            else:
                out.update(a.name for a in node.names)
    return out


def _needs_macos(picked: list[str], root: Path) -> bool:
    """Whether a test file of ``picked`` has a Mac version in the macOS suite, or a test its
    conftest names (left out on a Mac)."""
    folder = root / MACOS
    if not folder.is_dir():
        return False
    conftest = folder / "conftest.py"
    named = conftest.read_text(encoding="utf-8", errors="replace") if conftest.is_file() else ""
    for rel in picked:
        name = Path(rel).name
        if (folder / f"test_mac_{name[len('test_'):]}").is_file() or f"tests/{name}::" in named:
            return True
    return False


def affected(files: list[str], root: Path = ROOT) -> list[str]:
    """The test files (repo-relative, sorted) ``files`` need, with the macOS suite's folder
    where it has a Mac side of them (:func:`_needs_macos`), or ``[FULL]``."""
    if not files:
        return []
    if any(Path(f).parts[:2] == tuple(MACOS.split("/")) and Path(f).name == "__init__.py"
           for f in files):
        return [FULL]
    macos = any(Path(f).parts[:2] == tuple(MACOS.split("/")) for f in files)
    files = [f for f in files if Path(f).parts[:2] != tuple(MACOS.split("/"))]
    out = _affected(files, root)
    if out == [FULL]:
        return out
    if macos or _needs_macos(out, root):
        out = sorted([*out, MACOS])
    return out


def _affected(files: list[str], root: Path) -> list[str]:
    if not files:
        return []
    modules = _modules(root)
    known = set(modules)
    tests = _test_files(root)
    texts = {t: t.read_text(encoding="utf-8", errors="replace") for t in tests}
    test_imports = {t: imports_of(t, known) for t in tests}
    changed_mods: set[str] = set()
    picked: set[Path] = set()
    for f in files:
        if f in FULL_FILES or f.startswith(FULL_DIRS) or Path(f).name == "__init__.py":
            return [FULL]
        mod = module_of(f)
        if mod is not None:
            changed_mods.add(mod)
            continue
        p = Path(f)
        if p.parts[:1] == ("tests",) and p.suffix == ".py":
            if (root / p).is_file() and p.name.startswith("test_"):
                picked.add(root / p)
            stem = p.stem               # the tests that import it (a helper or a test module)
            picked.update(t for t in tests if stem in _local_imports(t))
            if not p.name.startswith("test_") and not any(
                    stem in _local_imports(t) for t in tests) and (root / p).is_file():
                return [FULL]           # a helper no test imports: something else loads it
            continue
        named = {t for t in tests if p.name in texts[t]}
        named |= {root / test for prefix, test in DIR_TESTS.items()
                  if f.startswith(prefix) and (root / test).is_file()}
        if named:
            picked.update(named)
        elif p.suffix.lower() == ".md" or p.parts[:1] == ("docs",):
            continue                    # words only, no test reads them
        else:
            return [FULL]
    if changed_mods:
        # one level up: the modules that import a changed one
        users = {name for name, path in modules.items()
                 if imports_of(path, known, name if path.name == "__init__.py"
                               else name.rpartition(".")[0]) & changed_mods}
        wanted = changed_mods | users
        for t in tests:
            if test_imports[t] & wanted or any(m in texts[t] for m in changed_mods):
                picked.add(t)
    return sorted(p.relative_to(root).as_posix() for p in picked if p.name.startswith("test_"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", nargs="?",
                    default=os.environ.get("NMSSAVECRAFT_BASE_BRANCH") or "main",
                    help="the branch this one was made from")
    ap.add_argument("--files", nargs="*", help="the changed paths (instead of git diff)")
    args = ap.parse_args(argv)
    files = args.files if args.files is not None else changed_files(args.base)
    for line in affected(files):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
