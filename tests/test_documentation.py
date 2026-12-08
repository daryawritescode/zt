"""Docstring completeness for the package, tests and extensionless Python scripts."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "tests").rglob("*.py"))
SOURCES += [ROOT / "scripts" / name for name in ("check-contract", "configure", "test-deployment")]


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: str(path.relative_to(ROOT)))
def test_python_definitions_have_docstrings(path):
    """Require a docstring for every module, class and named function, including script helpers."""
    tree = ast.parse(path.read_text())
    missing = [] if ast.get_docstring(tree) else ["module"]
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            if not ast.get_docstring(node):
                missing.append(node.name)
    assert not missing, f"{path.relative_to(ROOT)} has undocumented definitions: {missing}"
