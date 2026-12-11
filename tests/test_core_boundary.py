"""Savecraft uses only the core library's public API (DESIGN S3): its code imports
``nms_save_vault.core.api`` and nothing else of NMS Save Vault; its tests may also import
``nms_save_vault.core.testing``, the core's made-up saves."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
API = "nms_save_vault.core.api"
TESTING = "nms_save_vault.core.testing"


def vault_imports(path: Path) -> list[str]:
    """Every module of NMS Save Vault a file imports, by its full name."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found += [f"{node.module}.{a.name}" if node.module == "nms_save_vault.core"
                      else node.module for a in node.names]
    return [name for name in found if name.split(".")[0] == "nms_save_vault"]


def test_the_scan_sees_every_way_of_importing():
    src = ("import nms_save_vault.core.api\nfrom nms_save_vault.core import api, savedir\n"
           "from nms_save_vault.core.meta import decrypt\nimport os\n")
    path = ROOT / "tests" / "_boundary_probe.txt"
    try:
        path.write_text(src, encoding="utf-8")
    except PermissionError:
        pytest.skip("the tests folder cannot be written")
    try:
        assert vault_imports(path) == [API, API, "nms_save_vault.core.savedir",
                                       "nms_save_vault.core.meta"]
    finally:
        path.unlink()


@pytest.mark.parametrize("folder, allowed", [("src", {API}), ("tests", {API, TESTING})])
def test_only_the_public_api_is_imported(folder, allowed):
    wrong = {f"{p.relative_to(ROOT)}: {name}"
             for p in (ROOT / folder).rglob("*.py") for name in vault_imports(p)
             if name not in allowed}
    assert sorted(wrong) == []
