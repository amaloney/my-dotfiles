"""Docstring gate wiring: module/package findings block, namespace packages only warn."""

from pathlib import Path

import pytest
import style_gates
from ast_rules import check_file as check_style


def test_module_placeholder_names_the_package(tmp_path: Path) -> None:
    """The todo rule says which package's docstring still has a placeholder."""
    path = tmp_path / "shapes" / "__init__.py"
    path.parent.mkdir()
    path.write_text('"""Package `shapes`.\n\n[TODO: describe it]\n"""\n')
    [finding] = [finding for finding in check_style(path) if finding.rule == "todo"]
    assert "package `shapes`" in finding.message


def test_nested_function_placeholder_is_reported(tmp_path: Path) -> None:
    """Placeholders inside nested definitions are not missed."""
    path = tmp_path / "tool.py"
    path.write_text(
        '"""Tool."""\n\n\ndef outer() -> None:\n    """Outer."""\n\n'
        '    def inner() -> None:\n        """[TODO:description]."""\n'
    )
    assert [finding.line for finding in check_style(path) if finding.rule == "todo"] == [7]


def test_missing_package_docstring_blocks(tmp_path: Path) -> None:
    """A package without a docstring is a docstring-gate finding."""
    path = tmp_path / "shapes" / "__init__.py"
    path.parent.mkdir()
    path.write_text("")
    report = style_gates.run_gates([path], "edit")
    assert "== docstring ==" in report
    assert f"{path}:1: package `shapes` has no docstring" in report


def test_namespace_package_warns_without_blocking(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """No docstring can fix a namespace package, so it must not keep the agent looping."""
    (tmp_path / "shapes").mkdir()
    (tmp_path / "shapes" / "__init__.py").write_text('"""Shapes."""\n')
    path = tmp_path / "shapes" / "solids" / "cube.py"
    path.parent.mkdir()
    path.write_text('"""Cube."""\n')
    assert style_gates.run_gates([path], "edit") == []
    assert "namespace package" in capsys.readouterr().err
